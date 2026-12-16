"""End-to-end tests with a mocked AI provider and mocked network."""

from datetime import timedelta
import io
import json
from unittest.mock import AsyncMock, patch

from PIL import Image
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from homeassistant.components.frontend import DATA_EXTRA_MODULE_URL
from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.loader import async_get_integration
from homeassistant.util import dt as dt_util

from custom_components.curator.const import DOMAIN
from custom_components.curator.providers import DiscoveryResult, ProviderError
from custom_components.curator.safe_fetch import FetchError, FetchResult

CONN_A = {"connection_type": "gemini_api", "api_key": "secret-key", "model": "gemini-x-flash", "daily_request_limit": 3}
CONN_B = {"connection_type": "ha_agent", "agent_id": "conversation.search", "search_confirmed": True, "daily_request_limit": 0}
FEED = {
    "interests": "AI news", "categories": ["AI", "Tech"], "window_hours": "24", "story_count": 10,
    "refresh_interval": "manual", "strict_sources": False, "strict_dates": False, "image_mode": "inherit",
    "enabled": True, "preferred_sources": [], "excluded_sources": ["blocked.example"],
}


def _jpeg():
    buf = io.BytesIO()
    Image.new("RGB", (1200, 630), (30, 90, 200)).save(buf, "JPEG")
    return buf.getvalue()


def _page(title, published, image="/img/hero.jpg"):
    img = f'<meta property="og:image" content="{image}">' if image else ""
    return (
        f'<html><head><meta property="og:title" content="{title}">{img}'
        f'<meta property="article:published_time" content="{published}"></head></html>'
    ).encode()


@pytest.fixture
async def setup(hass: HomeAssistant, tmp_path):
    hass.config.config_dir = str(tmp_path)
    hass.config.internal_url = "http://ha.test:8123"
    entry = MockConfigEntry(
        domain=DOMAIN, title="Curator", data={}, options={"image_mode": "auto"},
        subentries_data=[
            {"subentry_id": "conn_a", "subentry_type": "ai_connection", "title": "Gemini", "data": CONN_A, "unique_id": None},
            {"subentry_id": "conn_b", "subentry_type": "ai_connection", "title": "Agent", "data": CONN_B, "unique_id": None},
            {"subentry_id": "feed_ai", "subentry_type": "feed", "title": "AI News", "data": {**FEED, "connection": "conn_a"}, "unique_id": None},
            {"subentry_id": "feed_2", "subentry_type": "feed", "title": "Second", "data": {**FEED, "connection": "conn_b"}, "unique_id": None},
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _mock_world(now):
    recent = (now - timedelta(hours=2)).isoformat(timespec="seconds")
    old = (now - timedelta(days=9)).isoformat(timespec="seconds")
    future = (now + timedelta(days=2)).isoformat(timespec="seconds")
    stories = [
        {"headline": "Acme releases new reasoning model", "summary": "Acme shipped it.", "source": "Example News",
         "url": "https://example.com/ai/acme-model?utm_source=x", "published": recent, "importance": 9, "category": "AI", "breaking": True,
         "image_search_query": "acme model"},
        {"headline": "Acme releases a new reasoning model", "summary": "dup", "source": "Other",
         "url": "https://other.example.org/acme", "published": recent, "importance": 5, "category": "AI"},
        {"headline": "Invented story about robots", "summary": "x", "source": "Fake", "url": "https://fake.example.net/robots",
         "published": recent, "importance": 8, "category": "AI"},
        {"headline": "Old chip announcement resurfaces", "summary": "x", "source": "Example News",
         "url": "https://example.com/old-chip", "published": recent, "importance": 7, "category": "Tech"},
        {"headline": "Internal router admin page", "summary": "x", "source": "LAN", "url": "http://192.168.1.1/admin",
         "published": recent, "importance": 7, "category": "Tech"},
        {"headline": "Blocked outlet covers chips", "summary": "x", "source": "Blocked", "url": "https://blocked.example/chips",
         "published": recent, "importance": 7, "category": "Tech"},
        {"headline": "Startup funding round for chips announced", "summary": "x", "source": "Example News",
         "url": "https://example.com/funding", "published": future, "importance": 4, "category": "Tech"},
        {"headline": "Homepage only", "summary": "x", "source": "Example News", "url": "https://example.com/",
         "published": recent, "importance": 4, "category": "Tech"},
    ]
    pages = {
        "https://example.com/ai/acme-model?utm_source=x": _page("Acme releases new reasoning model", recent),
        "https://other.example.org/acme": _page("Acme releases a new reasoning model today", recent, image=None),
        "https://example.com/old-chip": _page("Old chip announcement resurfaces", old),
        "https://blocked.example/chips": _page("Blocked outlet covers chips", recent),
        "https://example.com/funding": _page("Startup funding round for chips announced", recent, image="https://cdn.example.com/broken.jpg"),
        "https://example.com/": _page("Homepage only", recent),
    }
    fetched = []

    async def fetch(url, *, max_bytes, accept="*/*", require_https=False, truncate=False):
        fetched.append(url)
        if url in pages:
            return FetchResult(200, url, "text/html", pages[url])
        if url == "https://example.com/img/hero.jpg":
            return FetchResult(200, url, "image/jpeg", _jpeg())
        if url == "https://cdn.example.com/broken.jpg":
            return FetchResult(200, url, "image/jpeg", b"<html>hotlink denied</html>")
        raise FetchError("not found")

    return json.dumps({"stories": stories}), fetch, fetched


async def _refresh(hass, entry, feed_id="feed_ai"):
    await entry.runtime_data.coordinators[feed_id].async_refresh_feed()
    await hass.async_block_till_done()


async def test_refresh_pipeline(hass: HomeAssistant, setup, tmp_path):
    entry = setup
    state = hass.states.get("sensor.curator_ai_news")
    assert state.state == "unknown" and state.attributes["status"] == "not_ready" and state.attributes["stories"] == []
    assert hass.states.get("button.curator_ai_news_refresh") is not None
    text, fetch, fetched = _mock_world(dt_util.now())
    discover = AsyncMock(return_value=DiscoveryResult(text=f"Here you go:\n```json\n{text}\n```"))
    with patch("custom_components.curator.providers.gemini.GeminiProvider.discover", discover), \
         patch.object(entry.runtime_data.fetcher, "fetch", side_effect=fetch):
        await _refresh(hass, entry)

    state = hass.states.get("sensor.curator_ai_news")
    attrs = state.attributes
    stories = attrs["stories"]
    # Accepted: the real Acme story (duplicate collapsed) and the funding story (AI's future date
    # replaced by the article's real date). Rejected: fabricated, old, private URL, excluded, homepage.
    assert [s["headline"] for s in stories] == ["Acme releases new reasoning model", "Startup funding round for chips announced"]
    assert state.state == "2" and attrs["story_count"] == 2 and attrs["headlines"] == [s["headline"] for s in stories]
    assert "http://192.168.1.1/admin" not in fetched
    assert attrs["status"] == "partial" and attrs["discovered_count"] == 8 and attrs["stale"] is False
    assert attrs["rejected_count"] == 6 and attrs["rejection_reasons"] == {
        "fetch_failed": 1, "too_old": 1, "unsafe_url": 1, "excluded_source": 1, "homepage": 1, "duplicate": 1,
    }

    top = stories[0]
    assert top["url"] == "https://example.com/ai/acme-model?utm_source=x"
    assert top["importance"] == 9 and top["breaking"] is True and top["category"] == "AI"
    assert top["image_type"] == "article" and top["image_local"] is True
    assert top["image_url"].startswith("http://ha.test:8123/local/curator/") and top["image_url"].endswith(".jpg")
    assert top["image_fallback_url"] == "http://ha.test:8123/local/curator/category-ai.webp"
    assert top["image_credit"] is None and top["image_license"] is None
    assert dt_util.parse_datetime(top["published"]).utcoffset() is not None
    assert (tmp_path / "www" / "curator" / top["image_local_path"].rsplit("/", 1)[-1]).is_file()

    second = stories[1]  # broken image -> category artwork promoted, no redundant fallback
    assert second["image_type"] == "representative" and second["image_fallback_url"] is None
    assert second["image_url"].endswith("/category-news.webp") or second["image_url"].endswith("/category-technology.webp")
    assert "secret-key" not in json.dumps(dict(attrs), default=str)

    # Failed refresh keeps the previous snapshot and marks it stale.
    with patch("custom_components.curator.providers.gemini.GeminiProvider.discover", AsyncMock(side_effect=ProviderError("boom"))):
        await _refresh(hass, entry)
    state = hass.states.get("sensor.curator_ai_news")
    assert state.state == "2" and state.attributes["status"] == "stale" and state.attributes["stale"] is True

    # Malformed output is also a retained-data failure.
    with patch("custom_components.curator.providers.gemini.GeminiProvider.discover", AsyncMock(return_value=DiscoveryResult(text="I cannot help"))):
        await _refresh(hass, entry)
    assert hass.states.get("sensor.curator_ai_news").state == "2"

    # Daily limit of 3 reached: no further provider call.
    discover.reset_mock()
    with patch("custom_components.curator.providers.gemini.GeminiProvider.discover", discover):
        await _refresh(hass, entry)
    discover.assert_not_called()
    assert "limit" in hass.states.get("sensor.curator_ai_news").attributes["last_error"]


async def test_restart_gc_and_feed_isolation(hass: HomeAssistant, setup, tmp_path):
    entry = setup
    text, fetch, _ = _mock_world(dt_util.now())
    with patch("custom_components.curator.providers.gemini.GeminiProvider.discover", AsyncMock(return_value=DiscoveryResult(text=text))), \
         patch("custom_components.curator.providers.ha_agent.HAAgentProvider.discover", AsyncMock(return_value=DiscoveryResult(text=text))), \
         patch.object(entry.runtime_data.fetcher, "fetch", side_effect=fetch):
        await _refresh(hass, entry, "feed_ai")
        await _refresh(hass, entry, "feed_2")
    image = hass.states.get("sensor.curator_ai_news").attributes["stories"][0]["image_local_path"].rsplit("/", 1)[-1]
    assert hass.states.get("sensor.curator_second").attributes["stories"][0]["image_local_path"].endswith(image)
    directory = tmp_path / "www" / "curator"

    # A verified empty result on one feed must not delete the image the other feed still uses.
    with patch("custom_components.curator.providers.gemini.GeminiProvider.discover", AsyncMock(return_value=DiscoveryResult(text='{"stories": []}'))):
        await _refresh(hass, entry, "feed_ai")
    state = hass.states.get("sensor.curator_ai_news")
    assert state.state == "0" and state.attributes["status"] == "ok"
    assert (directory / image).is_file()

    # Unreferenced files survive the grace period, then are collected; category art and foreign files never are.
    data = entry.runtime_data
    (directory / "keep-me.txt").write_text("user file")
    orphan = "ab" * 10 + ".jpg"
    (directory / orphan).write_bytes(b"x")
    await data.images.async_gc()
    assert (directory / orphan).is_file()
    data.store.data["unreferenced"][orphan] -= 25 * 3600
    await data.images.async_gc()
    assert not (directory / orphan).exists()
    assert (directory / image).is_file() and (directory / "keep-me.txt").is_file() and (directory / "category-ai.webp").is_file()

    # Restart: snapshot is restored from storage with no AI call; a missing file falls back safely.
    (directory / image).unlink()
    await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get("sensor.curator_second")
    assert state.state == "2"
    top = state.attributes["stories"][0]
    assert top["image_type"] == "representative" and top["image_url"].endswith("category-ai.webp")

    # Removing a feed leaves the other intact.
    hass.config_entries.async_remove_subentry(entry, "feed_ai")
    await hass.async_block_till_done()
    assert hass.states.get("sensor.curator_ai_news") is None
    assert hass.states.get("sensor.curator_second").state == "2"


async def test_card_is_served_and_auto_loaded(hass: HomeAssistant, setup, hass_client):
    """The bundled dashboard card is served by the integration and registered with the frontend."""
    version = (await async_get_integration(hass, DOMAIN)).version
    assert f"/curator-card/curator-card.js?v={version}" in hass.data[DATA_EXTRA_MODULE_URL].urls
    client = await hass_client()
    resp = await client.get("/curator-card/curator-card.js")
    body = await resp.read()
    assert resp.status == 200
    assert b'customElements.define(CARD_TYPE, CuratorCard)' in body and b'"curator-card"' in body


async def test_no_images_mode_fetches_no_images(hass: HomeAssistant, setup):
    entry = setup
    hass.config_entries.async_update_entry(entry, options={"image_mode": "none"})
    await hass.async_block_till_done()
    text, fetch, fetched = _mock_world(dt_util.now())
    with patch("custom_components.curator.providers.gemini.GeminiProvider.discover", AsyncMock(return_value=DiscoveryResult(text=text))), \
         patch.object(entry.runtime_data.fetcher, "fetch", side_effect=fetch):
        await _refresh(hass, entry)
    story = hass.states.get("sensor.curator_ai_news").attributes["stories"][0]
    assert story["image_url"] is None and story["image_type"] == "none"
    assert not any("img" in u or "cdn" in u for u in fetched)


async def test_config_and_subentry_flows(hass: HomeAssistant, tmp_path):
    hass.config.config_dir = str(tmp_path)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.MENU
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"next_step_id": "gemini_api"})
    with patch("custom_components.curator.config_flow.async_list_models", AsyncMock(return_value=["gemini-9-flash", "gemini-9-pro"])):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"api_key": "k"})
    assert result["step_id"] == "gemini_model"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"name": "My Gemini", "model": "gemini-9-flash", "daily_request_limit": 40}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    (conn,) = entry.subentries.values()
    assert conn.title == "My Gemini" and conn.data["model"] == "gemini-9-flash"

    # Second connection: an HA agent with home control is refused.
    hass.states.async_set("conversation.assist_llm", "unknown", {"supported_features": 1})
    hass.states.async_set("conversation.search", "unknown", {"supported_features": 0})
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "ai_connection"), context={"source": SOURCE_USER})
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {"next_step_id": "ha_agent"})
    form = {"name": "Agent", "agent_id": "conversation.assist_llm", "search_confirmed": True, "daily_request_limit": 10}
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], form)
    assert result["errors"] == {"agent_id": "agent_has_control"}
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], {**form, "agent_id": "conversation.search"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    agent_id = next(s.subentry_id for s in entry.subentries.values() if s.title == "Agent")

    # Feed on the second connection.
    result = await hass.config_entries.subentries.async_init((entry.entry_id, "feed"), context={"source": SOURCE_USER})
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {"name": "Tech Daily", "connection": agent_id, "preset": "technology"}
    )
    assert result["step_id"] == "details"
    details = {
        "interests": "Tech", "categories": ["Technology", "AI"], "strict_sources": False, "window_hours": "24",
        "story_count": 8, "refresh_interval": "1", "active_start": "08:00:00", "active_end": "20:00:00",
        "strict_dates": False, "image_mode": "inherit", "enabled": True, "preferred_sources": "example.com, Example Times",
    }
    result = await hass.config_entries.subentries.async_configure(result["flow_id"], details)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    feed = next(s for s in entry.subentries.values() if s.subentry_type == "feed")
    assert feed.data["connection"] == agent_id and feed.data["preferred_sources"] == ["example.com", "Example Times"]
    state = hass.states.get("sensor.curator_tech_daily")
    assert state is not None and state.attributes["next_update"] is not None and state.attributes["ai_connection"] == "Agent"

    # Reconfigure: switch AI connection and rename; entity identity is preserved.
    result = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "feed"), context={"source": "reconfigure", "subentry_id": feed.subentry_id}
    )
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.subentries.async_configure(
        result["flow_id"], {**details, "name": "Tech Daily 2", "connection": conn.subentry_id, "enabled": False}
    )
    assert result["type"] is FlowResultType.ABORT
    await hass.async_block_till_done()
    state = hass.states.get("sensor.curator_tech_daily")
    assert state.attributes["ai_connection"] == "My Gemini" and state.attributes["status"] == "paused"
    await hass.config_entries.async_unload(entry.entry_id)


async def test_thorough_mode_merges_one_request_per_category(hass: HomeAssistant, tmp_path):
    hass.config.config_dir = str(tmp_path)
    hass.config.internal_url = "http://ha.test:8123"
    feed = {**FEED, "categories": ["AI", "Tech", "Business"], "thorough": True, "connection": "conn_b", "image_mode": "none"}
    entry = MockConfigEntry(
        domain=DOMAIN, title="Curator", data={}, options={"image_mode": "auto"},
        subentries_data=[
            {"subentry_id": "conn_b", "subentry_type": "ai_connection", "title": "Agent", "data": CONN_B, "unique_id": None},
            {"subentry_id": "feed_t", "subentry_type": "feed", "title": "Thorough", "data": feed, "unique_id": None},
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    now = dt_util.now()
    published = (now - timedelta(hours=2)).isoformat()

    headlines = {1: "Acme ships a new reasoning model", 2: "Chip startup raises large funding round", 5: "Bank shares fall after inflation data"}

    def story(n, category):
        return {"headline": headlines[n], "summary": "s", "source": "Example",
                "url": f"https://example.com/{category.lower()}/{n}", "published": published, "importance": 5, "category": category}

    pages = {}
    for cat, n in (("AI", 1), ("AI", 2), ("Business", 5)):
        pages[f"https://example.com/{cat.lower()}/{n}"] = _page(headlines[n], published, image=None)

    async def fetch(url, **kwargs):
        if url in pages:
            return FetchResult(200, url, "text/html", pages[url])
        raise FetchError("not found")

    prompts = []

    async def discover(prompt, user_prompt):
        prompts.append(prompt)
        if "Allowed categories: AI" in prompt:
            return DiscoveryResult(text=json.dumps({"stories": [story(1, "AI"), story(2, "AI")]}))
        if "Allowed categories: Tech" in prompt:
            raise ProviderError("agent hiccup")
        # Business: one new story and a duplicate of an AI story from another request.
        return DiscoveryResult(text=json.dumps({"stories": [story(5, "Business"), story(1, "AI")]}))

    with patch("custom_components.curator.providers.ha_agent.HAAgentProvider.discover", side_effect=discover), \
         patch.object(entry.runtime_data.fetcher, "fetch", side_effect=fetch):
        hass.states.async_set("conversation.search", "unknown", {"supported_features": 0})
        await _refresh(hass, entry, "feed_t")

    attrs = hass.states.get("sensor.curator_thorough").attributes
    assert len(prompts) == 3
    assert all("Target number of stories: 6" in p and "handled by separate requests" in p for p in prompts)
    assert sorted(s["headline"] for s in attrs["stories"]) == sorted(headlines.values())
    assert attrs["status"] == "ok" and attrs["discovered_count"] == 4 and attrs["rejected_count"] == 1
    assert entry.runtime_data.store.usage_today("conn_b") == 3
    await hass.config_entries.async_unload(entry.entry_id)
