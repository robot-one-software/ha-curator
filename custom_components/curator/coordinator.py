"""Per-feed refresh coordinator: discover -> verify -> images -> publish."""

from __future__ import annotations

import asyncio
import logging
import uuid
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import async_call_later, async_track_point_in_time
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ACTIVE_END,
    CONF_ACTIVE_START,
    CONF_CATEGORIES,
    CONF_CONNECTION,
    CONF_DAILY_LIMIT,
    CONF_ENABLED,
    CONF_EXCLUDED_SOURCES,
    CONF_IMAGE_MODE,
    CONF_INTERESTS,
    CONF_INTERVAL,
    CONF_LANGUAGE,
    CONF_PREFERRED_SOURCES,
    CONF_REGION,
    CONF_STORY_COUNT,
    CONF_STRICT_DATES,
    CONF_STRICT_SOURCES,
    CONF_THOROUGH,
    CONF_WINDOW_HOURS,
    DEFAULT_DAILY_LIMIT,
    DEFAULT_STORY_COUNT,
    DEFAULT_WINDOW_HOURS,
    DOMAIN,
    IMAGE_MODE_ARTICLE_ONLY,
    IMAGE_MODE_AUTO,
    IMAGE_MODE_INHERIT,
    IMAGE_MODE_NONE,
    INTERVAL_MANUAL,
    MAX_CANDIDATES,
    MAX_HTML_BYTES,
    MAX_STORIES,
    MAX_THOROUGH_PASSES,
    OVER_ASK,
    STATUS_ERROR,
    STATUS_NOT_READY,
    STATUS_OK,
    STATUS_PARTIAL,
    STATUS_PAUSED,
    STATUS_REFRESHING,
    STATUS_STALE,
    SUBENTRY_CONNECTION,
)
from .discovery import (
    SEARCH_PLAN_ALL,
    SEARCH_PLAN_PASS,
    USER_PROMPT,
    Candidate,
    ParseError,
    canonical_url,
    extract_json,
    merge_usage,
    near_duplicate,
    per_pass_target,
    render_prompt,
    story_id,
    thorough_passes,
    titles_align,
    validate_candidates,
)
from .html_meta import ArticleMeta, extract_article_meta
from .images import ImageManager, category_asset_file, local_path
from .providers import Citation, ProviderAuthError, ProviderError, create_provider
from .safe_fetch import FetchError, FetchResult, SafeFetcher, validate_public_url
from .schedule import next_run, parse_time
from .store import CuratorStore

_LOGGER = logging.getLogger(__name__)

FUTURE_TOLERANCE = timedelta(minutes=15)
WINDOW_TOLERANCE = timedelta(hours=1)
MAX_CITATIONS_RESOLVED = 15


@dataclass(slots=True)
class CuratorData:
    """Runtime data shared by all feeds."""

    store: CuratorStore
    fetcher: SafeFetcher
    images: ImageManager
    coordinators: dict[str, FeedCoordinator] = field(default_factory=dict)
    refresh_slots: asyncio.Semaphore = field(default_factory=lambda: asyncio.Semaphore(2))
    io_lock: asyncio.Lock = field(default_factory=asyncio.Lock)


type CuratorConfigEntry = ConfigEntry[CuratorData]


def _split_sources(entries: list[str]) -> tuple[list[str], list[str]]:
    """Split user source entries into (domains, publication names)."""
    domains, names = [], []
    for raw in entries:
        item = raw.strip().lower()
        if not item:
            continue
        if "." in item and " " not in item:
            domains.append(item.removeprefix("https://").removeprefix("http://").removeprefix("www.").strip("/"))
        else:
            names.append(item)
    return domains, names


class _Rejected(Exception):
    """A candidate failed verification. `reason` is a short stable code; the message is the detail."""

    def __init__(self, reason: str, detail: str = "") -> None:
        super().__init__(detail or reason)
        self.reason = reason


def source_matches(host: str, source: str, entries: list[str]) -> bool:
    """Whether a story's host or publication name matches a source list."""
    domains, names = _split_sources(entries)
    host = host.lower().removeprefix("www.")
    if any(host == d or host.endswith("." + d) for d in domains):
        return True
    src = source.lower()
    return any(n in src for n in names)


class FeedCoordinator(DataUpdateCoordinator[dict[str, Any] | None]):
    """Owns one feed: schedule, refresh, and its last good snapshot."""

    config_entry: CuratorConfigEntry

    def __init__(self, hass: HomeAssistant, entry: CuratorConfigEntry, subentry: ConfigSubentry, index: int) -> None:
        """Initialise."""
        super().__init__(hass, _LOGGER, config_entry=entry, name=f"{DOMAIN} {subentry.title}", update_interval=None)
        self.subentry = subentry
        self.feed_id = subentry.subentry_id
        self.conf = subentry.data
        self._runtime = entry.runtime_data
        self._index = index
        self._lock = asyncio.Lock()
        self._unsub: CALLBACK_TYPE | None = None
        self.refreshing = False
        self.last_attempt: datetime | None = None
        self.last_error: str | None = None
        self.next_update: datetime | None = None
        self.data = self._runtime.store.snapshot(self.feed_id)

    # --- properties ------------------------------------------------------
    @property
    def enabled(self) -> bool:
        """Whether scheduled refreshes are active."""
        return bool(self.conf.get(CONF_ENABLED, True))

    @property
    def connection(self) -> ConfigSubentry | None:
        """The AI connection this feed uses."""
        sub = self.config_entry.subentries.get(self.conf.get(CONF_CONNECTION, ""))
        return sub if sub is not None and sub.subentry_type == SUBENTRY_CONNECTION else None

    @property
    def status(self) -> str:
        """Current feed status."""
        if self.refreshing:
            return STATUS_REFRESHING
        if not self.enabled:
            return STATUS_PAUSED
        if self.data is None:
            return STATUS_ERROR if self.last_error else STATUS_NOT_READY
        if self.last_error:
            return STATUS_STALE
        return STATUS_PARTIAL if self.data.get("partial") else STATUS_OK

    @property
    def image_mode(self) -> str:
        """Effective image mode for this feed."""
        mode = self.conf.get(CONF_IMAGE_MODE, IMAGE_MODE_INHERIT)
        if mode == IMAGE_MODE_INHERIT:
            mode = self.config_entry.options.get(CONF_IMAGE_MODE, IMAGE_MODE_AUTO)
        return mode

    # --- scheduling ------------------------------------------------------
    @callback
    def async_start(self) -> None:
        """Begin scheduling. Missed runs are never replayed."""
        if not self.enabled:
            return
        if self.data is None and self.connection is not None:
            self.config_entry.async_on_unload(
                async_call_later(self.hass, 15 + self._stagger(), self._handle_timer)
            )
        self._schedule_next()

    def _stagger(self) -> int:
        return min(self._index * 20, 300)

    @callback
    def _schedule_next(self) -> None:
        if self._unsub is not None:
            self._unsub()
            self._unsub = None
        self.next_update = None
        interval = self.conf.get(CONF_INTERVAL, "1")
        if not self.enabled or interval == INTERVAL_MANUAL:
            return
        when = next_run(
            dt_util.utcnow(),
            int(interval),
            parse_time(self.conf.get(CONF_ACTIVE_START)),
            parse_time(self.conf.get(CONF_ACTIVE_END)),
        )
        if when is None:
            return
        self.next_update = when
        self._unsub = async_track_point_in_time(
            self.hass, self._handle_timer, when + timedelta(seconds=self._stagger())
        )

    @callback
    def _handle_timer(self, _now: Any) -> None:
        self.config_entry.async_create_background_task(
            self.hass, self.async_refresh_feed(), f"{DOMAIN}_refresh_{self.feed_id}"
        )
        if self.next_update is not None and self.next_update <= dt_util.utcnow():
            self._unsub = None
            self._schedule_next()

    @callback
    def async_stop(self) -> None:
        """Cancel timers."""
        if self._unsub is not None:
            self._unsub()
            self._unsub = None

    # --- refresh ---------------------------------------------------------
    async def async_refresh_feed(self) -> None:
        """Run one refresh. Overlapping triggers collapse into one."""
        if self._lock.locked():
            return
        async with self._lock, self._runtime.refresh_slots:
            self.refreshing = True
            self.last_attempt = dt_util.utcnow()
            self.async_update_listeners()
            try:
                snapshot = await self._build_snapshot()
            except ProviderAuthError as err:
                self._fail(f"Authentication failed: {err}. Reconfigure the AI connection.")
            except (ProviderError, ParseError) as err:
                self._fail(str(err))
            except Exception:
                _LOGGER.exception("Unexpected error refreshing feed %s", self.subentry.title)
                self._fail("Unexpected error; see the Home Assistant log")
            else:
                store = self._runtime.store
                async with self._runtime.io_lock:
                    store.set_snapshot(self.feed_id, snapshot)
                    await store.async_save()
                self.last_error = None
                self.refreshing = False
                self.async_set_updated_data(snapshot)
                # Cleanup happens only after the new snapshot is published.
                async with self._runtime.io_lock:
                    await self._runtime.images.async_gc()
                    await store.async_save()
            finally:
                if self.refreshing:
                    self.refreshing = False
                    self.async_update_listeners()

    def _fail(self, message: str) -> None:
        """Record a failure; the previous snapshot stays published."""
        self.last_error = message[:300]
        self.refreshing = False
        _LOGGER.warning("Feed '%s' refresh failed: %s", self.subentry.title, self.last_error)
        self.async_update_listeners()

    async def _build_snapshot(self) -> dict[str, Any]:
        connection = self.connection
        if connection is None:
            raise ProviderError("This feed's AI connection no longer exists. Reconfigure the feed.")
        store = self._runtime.store
        limit = int(connection.data.get(CONF_DAILY_LIMIT, DEFAULT_DAILY_LIMIT))

        conf = self.conf
        now = dt_util.now()
        window_start = now - timedelta(hours=int(conf.get(CONF_WINDOW_HOURS, DEFAULT_WINDOW_HOURS)))
        categories = [c for c in conf.get(CONF_CATEGORIES, []) if c] or ["News"]
        count = max(1, min(MAX_STORIES, int(conf.get(CONF_STORY_COUNT, DEFAULT_STORY_COUNT))))
        # Thorough discovery runs one request per category group and merges;
        # the default is one request that over-asks so rejections cost nothing.
        passes = thorough_passes(categories, MAX_THOROUGH_PASSES) if conf.get(CONF_THOROUGH) else [categories]
        target = per_pass_target(count, len(passes), OVER_ASK, MAX_STORIES)
        provider = create_provider(self.hass, connection)

        raw: list[Any] = []
        citations: list[Citation] = []
        usage: dict[str, Any] = {}
        failures: list[str] = []
        attempted = 0
        for pass_categories in passes:
            if limit and store.usage_today(connection.subentry_id) >= limit:
                message = f"Daily request limit ({limit}) reached for '{connection.title}'"
                if not raw:
                    raise ProviderError(message)
                failures.append(message)
                break
            prompt = render_prompt(
                current_time_iso=now.isoformat(timespec="seconds"),
                window_start_iso=window_start.isoformat(timespec="seconds"),
                feed_name=self.subentry.title,
                region_and_language=f"{conf.get(CONF_REGION) or 'any'}; {conf.get(CONF_LANGUAGE) or 'en'}",
                feed_instructions=conf.get(CONF_INTERESTS, ""),
                preferred_sources=", ".join(conf.get(CONF_PREFERRED_SOURCES, [])),
                excluded_sources=", ".join(conf.get(CONF_EXCLUDED_SOURCES, [])),
                category_list=", ".join(pass_categories),
                story_count=target,
                search_plan=SEARCH_PLAN_PASS if len(passes) > 1 else SEARCH_PLAN_ALL,
            )
            store.record_request(connection.subentry_id)
            attempted += 1
            try:
                result = await provider.discover(prompt, USER_PROMPT)
                raw.extend(extract_json(result.text))
            except ProviderAuthError:
                raise
            except (ProviderError, ParseError) as err:
                if len(passes) == 1:
                    raise
                # One failed group must not empty the feed; the others still count.
                _LOGGER.warning("Feed '%s': request for %s failed: %s", self.subentry.title, ", ".join(pass_categories), err)
                failures.append(str(err))
                continue
            citations.extend(result.citations)
            usage = merge_usage(usage, result.usage)
        if not raw and failures:
            raise ProviderError("; ".join(failures)[:300])
        raw = raw[:MAX_CANDIDATES]
        candidates, invalid = validate_candidates(raw, categories)
        rejections: Counter[str] = Counter()
        if invalid:
            rejections["invalid_fields"] = invalid

        resolver = _CitationResolver(self._runtime.fetcher, citations)
        sem = asyncio.Semaphore(4)

        async def run(cand: Candidate) -> dict[str, Any] | None:
            async with sem:
                try:
                    return await self._verify(cand, resolver, window_start, now)
                except _Rejected as err:
                    rejections[err.reason] += 1
                    _LOGGER.debug(
                        "Feed '%s' rejected '%s' <%s>: %s (%s)", self.subentry.title, cand.headline, cand.url, err.reason, err
                    )
                    return None

        verified = [s for s in await asyncio.gather(*(run(c) for c in candidates)) if s]
        verified.sort(key=lambda s: s["published"], reverse=True)
        verified.sort(key=lambda s: s["importance"], reverse=True)
        kept: list[dict[str, Any]] = []
        for story in verified:
            if any(s["id"] == story["id"] or near_duplicate(s["headline"], story["headline"]) for s in kept):
                rejections["duplicate"] += 1
                continue
            kept.append(story)
        stories = kept[:count]
        reasons = dict(rejections.most_common())
        _LOGGER.debug(
            "Feed '%s': %d discovered, %d verified, %d shown; rejections %s",
            self.subentry.title, len(raw), len(kept), len(stories), reasons,
        )

        if raw and not stories:
            summary = ", ".join(f"{k} {v}" for k, v in reasons.items())
            raise ProviderError(
                f"The AI returned {len(raw)} stories but none could be verified against a real, "
                f"recent article ({summary})"
            )
        # Surplus from over-asking is trimmed, not rejected.
        rejected = len(raw) - len(kept)
        return {
            "stories": stories,
            "last_updated": dt_util.utcnow().isoformat(timespec="seconds"),
            "batch_id": uuid.uuid4().hex[:12],
            "discovered": len(raw),
            "rejected": rejected,
            "rejections": reasons,
            "partial": bool(stories) and rejected > len(stories),
            "requests": attempted,
            "provider": provider.label,
            "usage": usage,
        }

    async def _verify(
        self, cand: Candidate, resolver: _CitationResolver, window_start: datetime, now: datetime
    ) -> dict[str, Any]:
        """Verify one AI candidate against the real article; raises _Rejected with a reason code."""
        conf = self.conf
        try:
            url = validate_public_url(cand.url)
        except FetchError as err:
            raise _Rejected("unsafe_url", str(err)) from None
        fetcher = self._runtime.fetcher

        meta: ArticleMeta | None = None
        final_url = url
        page: FetchResult | None = None
        problem = ("fetch_failed", "")
        try:
            page = await fetcher.fetch(
                url, max_bytes=MAX_HTML_BYTES, accept="text/html,application/xhtml+xml", truncate=True
            )
        except FetchError as err:
            problem = ("fetch_failed", str(err))
        if page is not None:
            if page.status in (404, 410):
                problem = ("not_found", f"HTTP {page.status}")
            elif page.status in (401, 403, 429):
                problem = ("blocked", f"HTTP {page.status}")
            elif page.status != 200:
                problem = ("fetch_failed", f"HTTP {page.status}")
            elif "html" not in page.content_type:
                problem = ("not_html", page.content_type)
            else:
                parsed = await self.hass.async_add_executor_job(extract_article_meta, page.body, page.final_url)
                if titles_align(cand.headline, f"{parsed.title} {parsed.description}"):
                    meta, final_url = parsed, page.final_url
                else:
                    problem = ("title_mismatch", f"page title {parsed.title!r}")
        if meta is not None:
            verification = "retrieved"
        elif await resolver.is_cited(url):
            verification = "grounded"  # search-grounded, but the page itself was not readable
        else:
            raise _Rejected(*problem)

        parts = urlsplit(final_url)
        host = (parts.hostname or "").lower()
        if not parts.path.strip("/") and not parts.query:
            raise _Rejected("homepage", final_url)  # a homepage is not an article
        if source_matches(host, cand.source, conf.get(CONF_EXCLUDED_SOURCES, [])):
            raise _Rejected("excluded_source", host)
        if conf.get(CONF_STRICT_SOURCES) and not source_matches(host, cand.source, conf.get(CONF_PREFERRED_SOURCES, [])):
            raise _Rejected("not_preferred_source", host)

        published = meta.published if meta else None
        if published is not None and published > now + FUTURE_TOLERANCE:
            published = None  # implausible page metadata
        date_verified = published is not None
        if published is None:
            if conf.get(CONF_STRICT_DATES):
                raise _Rejected("no_date", "the page carries no publication date")
            published = cand.published
            if published is None:
                raise _Rejected("bad_date", "no publication date on the page or from the AI")
            if published > now + FUTURE_TOLERANCE:
                raise _Rejected("bad_date", f"AI date {published.isoformat(timespec='seconds')} is in the future")
        if published < window_start - WINDOW_TOLERANCE:
            raise _Rejected("too_old", f"published {published.isoformat(timespec='seconds')}")

        story: dict[str, Any] = {
            "id": story_id(final_url),
            "headline": cand.headline,
            "summary": cand.summary,
            "source": cand.source,
            "url": final_url,
            "published": dt_util.as_local(published).isoformat(timespec="seconds"),
            "importance": cand.importance,
            "category": cand.category,
            "breaking": cand.breaking,
            "verification": verification,
            "date_verified": date_verified,
        }
        story.update(await self._resolve_image(cand, final_url, meta))
        return story

    async def _resolve_image(self, cand: Candidate, final_url: str, meta: ArticleMeta | None) -> dict[str, Any]:
        """Run the enabled image stages; a failure never drops the story."""
        fields: dict[str, Any] = dict.fromkeys(
            (
                "image_url", "image_fallback_url", "image_alt", "image_credit", "image_local_path",
                "image_original_url", "image_original_credit", "image_original_type", "image_source_url",
                "image_license", "image_fallback_provider", "image_fallback_source",
                "image_fallback_source_url", "image_fallback_type", "image_fallback_credit",
                "image_fallback_local_path",
            )
        )
        fields.update(image_type="none", image_search_query=cand.image_search_query, image_local=False)
        mode = self.image_mode
        if mode == IMAGE_MODE_NONE:
            return fields
        images = self._runtime.images
        record = None
        if meta is not None and meta.images:
            try:
                record = await images.async_article_image(canonical_url(final_url), meta.images)
            except Exception:
                _LOGGER.debug("Image stage failed for %s", final_url, exc_info=True)
        category_file = category_asset_file(cand.category)
        has_category = mode != IMAGE_MODE_ARTICLE_ONLY and await self.hass.async_add_executor_job(
            images.file_exists, category_file
        )
        category_alt = f"Illustration representing {cand.category}"
        if record is not None:
            fields.update(
                image_type="article",
                image_local=True,
                image_local_path=local_path(record["file"]),
                image_alt=f"Image from the {cand.source} article: {cand.headline}",
                image_original_url=record.get("original_url"),
                image_original_type="article",
                image_source_url=final_url,
            )
            if has_category:
                fields.update(
                    image_fallback_local_path=local_path(category_file),
                    image_fallback_provider="local_category",
                    image_fallback_source="Curator assets",
                    image_fallback_type="representative",
                    image_fallback_credit="Curator",
                )
        elif has_category:
            fields.update(
                image_type="representative",
                image_local=True,
                image_local_path=local_path(category_file),
                image_alt=category_alt,
                image_credit="Curator",
            )
        return fields


class _CitationResolver:
    """Lazily resolve provider grounding links to publisher URLs."""

    def __init__(self, fetcher: SafeFetcher, citations: list[Citation]) -> None:
        self._fetcher = fetcher
        self._citations = citations[:MAX_CITATIONS_RESOLVED]
        self._resolved: set[str] | None = None
        self._lock = asyncio.Lock()

    async def is_cited(self, url: str) -> bool:
        """Whether the URL is one of the provider's grounded sources."""
        if not self._citations:
            return False
        async with self._lock:
            if self._resolved is None:
                self._resolved = set()
                for final in await asyncio.gather(*(self._resolve(c.uri) for c in self._citations)):
                    if final:
                        self._resolved.add(canonical_url(final))
        return canonical_url(url) in self._resolved

    async def _resolve(self, uri: str) -> str | None:
        try:
            result = await self._fetcher.fetch(uri, max_bytes=4096, truncate=True)
        except FetchError:
            return uri
        return result.final_url
