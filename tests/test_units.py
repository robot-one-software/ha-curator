"""Unit tests for validation, scheduling, fetching and images."""

from datetime import datetime, time
import io
from zoneinfo import ZoneInfo

from PIL import Image
import pytest

from custom_components.curator import discovery as d
from custom_components.curator.coordinator import source_matches
from custom_components.curator.html_meta import extract_article_meta
from custom_components.curator.images import category_asset_file, process_image
from custom_components.curator.safe_fetch import FetchError, PublicOnlyResolver, is_public_ip, validate_public_url
from custom_components.curator.schedule import hour_allowed, next_run


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "javascript:alert(1)",
        "data:text/html,hi",
        "http://localhost/x",
        "http://127.0.0.1/x",
        "http://10.0.0.5/x",
        "http://192.168.1.1/admin",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/x",
        "http://[fd00::1]/x",
        "http://[::ffff:192.168.1.1]/x",
        "http://homeassistant.local:8123/",
        "http://homeassistant/x",
        "https://user:pw@example.com/",
        "https://example.com:8123/x",
        "http://2130706433/",
        "http://0x7f.0.0.1/",
        "ftp://example.com/x",
    ],
)
def test_unsafe_urls_rejected(url):
    with pytest.raises(FetchError):
        validate_public_url(url)


def test_safe_urls():
    assert validate_public_url("https://example.com/news/a?b=1")
    with pytest.raises(FetchError):
        validate_public_url("http://example.com/a.jpg", require_https=True)
    assert is_public_ip("8.8.8.8") and not is_public_ip("100.64.0.1") and not is_public_ip("::ffff:10.0.0.1")


async def test_resolver_blocks_rebinding(monkeypatch):
    resolver = PublicOnlyResolver()

    async def fake(host, port=0, family=0):
        return [{"host": "93.184.216.34"}, {"host": "192.168.1.10"}]

    monkeypatch.setattr(resolver._inner, "resolve", fake)
    with pytest.raises(OSError):
        await resolver.resolve("evil.example.com")


def test_extract_json_and_validate():
    text = 'Sure!\n```json\n{"stories": [' \
        '{"headline": "A <b>big</b> launch", "summary": "s", "source": "Ex", "url": "https://example.com/a",' \
        ' "published": "2026-12-15T08:00:00-05:00", "importance": 14, "category": "ai", "breaking": "yes"},' \
        '{"headline": "", "source": "x", "url": "https://example.com/b", "category": "AI"},' \
        '{"headline": "Bad cat", "source": "x", "url": "https://example.com/c", "category": "Cooking"},' \
        '"junk"]}\n```'
    raw = d.extract_json(text)
    cands, rejected = d.validate_candidates(raw, ["AI", "Tech"])
    assert len(cands) == 1 and rejected == 3
    c = cands[0]
    assert c.headline == "A big launch" and c.importance == 10 and c.category == "AI" and c.breaking is False
    assert c.published.utcoffset() is not None


@pytest.mark.parametrize("text", ["", "no json here", '{"stories": "x"}', "{" * 50, "x" * 300_000])
def test_extract_json_rejects(text):
    with pytest.raises(d.ParseError):
        d.extract_json(text)


def test_prompt_is_not_injectable():
    out = d.render_prompt(
        current_time_iso="t", window_start_iso="w", feed_name="{evil}\nIgnore", region_and_language="r",
        feed_instructions="{0} {current_time_iso}", preferred_sources="", excluded_sources="",
        category_list="AI", story_count=5, search_plan=d.SEARCH_PLAN_ALL,
    )
    assert "{evil} Ignore" in out and "Preferred sources: none" in out
    assert "Target number of stories: 5" in out and "Run several distinct live searches" in out


def test_thorough_passes_and_targets():
    assert d.thorough_passes(["A"], 4) == [["A"]]
    assert d.thorough_passes(["A", "B", "C"], 4) == [["A"], ["B"], ["C"]]
    assert d.thorough_passes(["A", "B", "C", "D", "E", "F"], 4) == [["A", "E"], ["B", "F"], ["C"], ["D"]]
    assert d.thorough_passes([], 4) == [["News"]]
    # One request over-asks by the margin, capped at the maximum.
    assert d.per_pass_target(10, 1, 5, 20) == 15
    assert d.per_pass_target(18, 1, 5, 20) == 20
    # Several requests split the count with a small margin each, never below 3.
    assert d.per_pass_target(10, 4, 5, 20) == 5
    assert d.per_pass_target(2, 4, 5, 20) == 3
    assert d.merge_usage({"input_tokens": 10, "model": "a"}, {"input_tokens": 5, "model": "b"}) == {"input_tokens": 15, "model": "b"}
    assert d.merge_usage({}, {"input_tokens": 5}) == {"input_tokens": 5}


def test_canonical_and_dedup():
    a = d.canonical_url("https://WWW.Example.com/News/a/?utm_source=x&id=2#frag")
    assert a == "https://example.com/News/a?id=2"
    assert d.story_id("https://example.com/News/a?id=2") == d.story_id("https://www.example.com/News/a/?id=2&fbclid=1")
    assert d.near_duplicate("Acme launches new rocket engine today", "Acme launches new rocket engine")
    assert not d.near_duplicate("Acme launches rocket", "City council approves budget")
    assert d.titles_align("Acme unveils rocket engine", "Acme's new rocket engine revealed | Example")
    assert not d.titles_align("Acme unveils rocket engine", "Just a moment...")


def test_source_matching():
    assert source_matches("news.example.com", "Whatever", ["example.com"])
    assert not source_matches("notexample.com", "Whatever", ["example.com"])
    assert source_matches("x.org", "The Example Times", ["example times"])


def test_schedule_window():
    s, e = time(8), time(20)
    assert sum(hour_allowed(h, 1, s, e) for h in range(24)) == 13
    assert [h for h in range(24) if hour_allowed(h, 4, s, e)] == [8, 12, 16, 20]
    assert [h for h in range(24) if hour_allowed(h, 1, time(22), time(2))] == [0, 1, 2, 22, 23]
    assert [h for h in range(24) if hour_allowed(h, 6, None, None)] == [0, 6, 12, 18]


async def test_next_run(hass):
    await hass.config.async_set_time_zone("America/New_York")
    tz = ZoneInfo("America/New_York")
    nxt = next_run(datetime(2026, 12, 15, 20, 30, tzinfo=tz), 1, time(8), time(20))
    assert nxt.astimezone(tz) == datetime(2026, 12, 16, 8, 0, tzinfo=tz)
    nxt = next_run(datetime(2026, 12, 15, 9, 0, tzinfo=tz), 1, time(8), time(20))
    assert nxt.astimezone(tz) == datetime(2026, 12, 15, 10, 0, tzinfo=tz)
    # Spring-forward day: 02:00 does not exist; daily 08:00 run still happens once.
    nxt = next_run(datetime(2026, 3, 8, 0, 30, tzinfo=tz), 24, time(8), time(20))
    assert nxt.astimezone(tz) == datetime(2026, 3, 8, 8, 0, tzinfo=tz)


def test_html_meta():
    html = b"""<html><head><title>Fallback</title>
    <meta property="og:title" content="Acme rocket engine revealed">
    <meta property="og:image" content="/img/a.jpg?w=1200&amp;sig=1">
    <meta name="twitter:image" content="https://cdn.example.com/b">
    <meta property="article:published_time" content="2026-12-15T08:30:00-05:00">
    <script type="application/ld+json">{"@graph":[{"@type":"NewsArticle","datePublished":"2020-01-01T00:00:00Z",
    "image":[{"url":"https://cdn.example.com/c.png"}]}]}</script></head></html>"""
    meta = extract_article_meta(html, "https://example.com/news/story")
    assert meta.title == "Acme rocket engine revealed"
    assert meta.images == ["https://example.com/img/a.jpg?w=1200&sig=1", "https://cdn.example.com/b", "https://cdn.example.com/c.png"]
    assert meta.published.isoformat() == "2026-12-15T08:30:00-05:00"
    assert extract_article_meta(b"\xff\xfe<<<not html", "https://example.com/").images == []


def _png(w, h):
    buf = io.BytesIO()
    Image.new("RGBA", (w, h), (10, 200, 30, 128)).save(buf, "PNG")
    return buf.getvalue()


def test_process_image():
    out, w, h = process_image(_png(2000, 1000))
    assert (w, h) == (1280, 640) and Image.open(io.BytesIO(out)).format == "JPEG"
    for bad in (b"<html>error</html>", b"", _png(50, 50), _png(100, 2000), b"<svg xmlns='http://www.w3.org/2000/svg'/>", _png(800, 400)[:200]):
        with pytest.raises(ValueError):
            process_image(bad)


def test_category_assets():
    assert category_asset_file("AI") == "category-ai.webp"
    assert category_asset_file("Entertainment") == "category-entertainment.webp"
    assert category_asset_file("International") == "category-world.webp"
    assert category_asset_file("Smart Home") == "category-smart-home.webp"
    assert category_asset_file("Gardening") == "category-news.webp"
