"""Extract article metadata (title, dates, images) from untrusted HTML."""

from __future__ import annotations

import contextlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urljoin

from homeassistant.util import dt as dt_util

_IMAGE_META = ("og:image:secure_url", "og:image", "og:image:url", "twitter:image", "twitter:image:src")
_DATE_META = (
    "article:published_time",
    "og:article:published_time",
    "datepublished",
    "parsely-pub-date",
    "sailthru.date",
    "pubdate",
    "publish-date",
    "dc.date.issued",
    "date",
)
_ARTICLE_TYPES = {"newsarticle", "article", "reportagenewsarticle", "blogposting", "liveblogposting", "webpage", "videoobject"}


@dataclass(slots=True)
class ArticleMeta:
    """Metadata found on an article page."""

    title: str = ""
    description: str = ""
    published: datetime | None = None
    images: list[str] = field(default_factory=list)


class _Parser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title_parts: list[str] = []
        self.ld_json: list[str] = []
        self._in_title = False
        self._in_ld = False
        self._ld_buf: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "meta":
            a = {k.lower(): (v or "") for k, v in attrs}
            key = (a.get("property") or a.get("name") or a.get("itemprop") or "").strip().lower()
            content = a.get("content", "").strip()
            if key and content and key not in self.meta:
                self.meta[key] = content
        elif tag == "title" and not self.title_parts:
            self._in_title = True
        elif tag == "script":
            a = {k.lower(): (v or "") for k, v in attrs}
            if a.get("type", "").lower() == "application/ld+json" and len(self.ld_json) < 8:
                self._in_ld = True
                self._ld_buf = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._in_ld:
            self._in_ld = False
            self.ld_json.append("".join(self._ld_buf))

    def handle_data(self, data: str) -> None:
        if self._in_title:
            self.title_parts.append(data)
        elif self._in_ld and sum(map(len, self._ld_buf)) < 200_000:
            self._ld_buf.append(data)


def parse_timestamp(value: Any) -> datetime | None:
    """Parse an ISO-like timestamp into an aware datetime (naive = UTC)."""
    if not isinstance(value, str) or not value.strip():
        return None
    parsed = dt_util.parse_datetime(value.strip())
    if parsed is None:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt_util.UTC)
    return parsed


def _ld_nodes(obj: Any, depth: int = 0):
    if depth > 4:
        return
    if isinstance(obj, list):
        for item in obj[:30]:
            yield from _ld_nodes(item, depth + 1)
    elif isinstance(obj, dict):
        yield obj
        if "@graph" in obj:
            yield from _ld_nodes(obj["@graph"], depth + 1)


def _ld_images(value: Any) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        url = value.get("url") or value.get("contentUrl")
        return [url] if isinstance(url, str) else []
    if isinstance(value, list):
        out: list[str] = []
        for item in value[:5]:
            out.extend(_ld_images(item))
        return out
    return []


def extract_article_meta(body: bytes, base_url: str) -> ArticleMeta:
    """Parse HTML bytes (blocking; run in an executor)."""
    text = body.decode("utf-8", errors="replace")
    parser = _Parser()
    with contextlib.suppress(Exception):  # malformed untrusted HTML
        parser.feed(text)
    meta = parser.meta
    result = ArticleMeta(
        title=(meta.get("og:title") or " ".join("".join(parser.title_parts).split()))[:300],
        description=(meta.get("og:description") or meta.get("description") or "")[:600],
    )
    images: list[str] = [meta[k] for k in _IMAGE_META if k in meta]
    published = None
    for key in _DATE_META:
        if (published := parse_timestamp(meta.get(key))) is not None:
            break
    for raw in parser.ld_json:
        try:
            data = json.loads(raw)
        except (ValueError, RecursionError):
            continue
        for node in _ld_nodes(data):
            types = node.get("@type")
            types = types if isinstance(types, list) else [types]
            if not any(isinstance(t, str) and t.lower() in _ARTICLE_TYPES for t in types):
                continue
            if published is None:
                published = parse_timestamp(node.get("datePublished"))
            if not result.title and isinstance(node.get("headline"), str):
                result.title = node["headline"][:300]
            images.extend(_ld_images(node.get("image")))
    seen: set[str] = set()
    for img in images:
        if not isinstance(img, str) or not img.strip():
            continue
        absolute = urljoin(base_url, img.strip())
        if absolute not in seen:
            seen.add(absolute)
            result.images.append(absolute)
    result.images = result.images[:6]
    result.published = published
    return result
