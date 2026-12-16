"""Constants for the Curator integration."""

from __future__ import annotations

DOMAIN = "curator"
SCHEMA_VERSION = 1
STORAGE_VERSION = 1

SUBENTRY_CONNECTION = "ai_connection"
SUBENTRY_FEED = "feed"

# AI connection
CONF_CONNECTION_TYPE = "connection_type"
CONNECTION_GEMINI = "gemini_api"
CONNECTION_HA_AGENT = "ha_agent"
CONF_MODEL = "model"
CONF_AGENT_ID = "agent_id"
CONF_SEARCH_CONFIRMED = "search_confirmed"
CONF_DAILY_LIMIT = "daily_request_limit"
DEFAULT_DAILY_LIMIT = 60

# Global options
CONF_IMAGE_MODE = "image_mode"
IMAGE_MODE_AUTO = "auto"
IMAGE_MODE_ARTICLE_ONLY = "article_only"
IMAGE_MODE_NONE = "none"
IMAGE_MODE_INHERIT = "inherit"
CONF_BASE_URL = "base_url"

# Feed
CONF_CONNECTION = "connection"
CONF_PRESET = "preset"
CONF_INTERESTS = "interests"
CONF_REGION = "region"
CONF_LANGUAGE = "language"
CONF_PREFERRED_SOURCES = "preferred_sources"
CONF_EXCLUDED_SOURCES = "excluded_sources"
CONF_STRICT_SOURCES = "strict_sources"
CONF_CATEGORIES = "categories"
CONF_WINDOW_HOURS = "window_hours"
CONF_STORY_COUNT = "story_count"
CONF_INTERVAL = "refresh_interval"
CONF_ACTIVE_START = "active_start"
CONF_ACTIVE_END = "active_end"
CONF_STRICT_DATES = "strict_dates"
CONF_ENABLED = "enabled"

INTERVAL_MANUAL = "manual"
INTERVAL_OPTIONS = [INTERVAL_MANUAL, "1", "2", "3", "4", "6", "12", "24"]
WINDOW_OPTIONS = ["6", "12", "24", "48", "72", "168"]
DEFAULT_WINDOW_HOURS = 24
DEFAULT_STORY_COUNT = 10
MAX_STORIES = 20
# Ask the AI for more than the feed shows, so verification and
# de-duplication trim the surplus instead of the feed.
OVER_ASK = 5
# Thorough discovery: one request per category group, at most this many.
CONF_THOROUGH = "thorough"
MAX_THOROUGH_PASSES = 4
MAX_CANDIDATES = 80

STATUS_OK = "ok"
STATUS_PARTIAL = "partial"
STATUS_REFRESHING = "refreshing"
STATUS_STALE = "stale"
STATUS_ERROR = "error"
STATUS_PAUSED = "paused"
STATUS_NOT_READY = "not_ready"

IMAGE_DIR = "curator"  # under <config>/www
LOCAL_URL_PREFIX = "/local/curator"
MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_IMAGE_PIXELS = 12_000_000
MAX_HTML_BYTES = 1_500_000
MAX_AI_RESPONSE_CHARS = 200_000
GC_GRACE_SECONDS = 24 * 3600
# A browser-style user agent: publishers routinely answer self-declared bots with 403 or a
# challenge page, which would reject every real story from those sources.
# Bundled dashboard card, served by the integration and auto-loaded by the frontend.
CARD_URL_PREFIX = "/curator-card"
CARD_FILE = "curator-card.js"

USER_AGENT = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

# Bundled category artwork: asset slug -> keywords matched against the category label.
CATEGORY_ASSETS: dict[str, tuple[str, ...]] = {
    "ai": ("ai", "artificial", "machine learning"),
    "security": ("security", "cyber", "privacy"),
    "ev": ("ev", "electric", "tesla", "auto", "car"),
    "smart-home": ("smart home", "home automation", "iot"),
    "technology": ("tech", "gadget", "software", "apple", "google", "microsoft"),
    "business": ("business", "finance", "bank", "market", "econom", "money"),
    "sports": ("sport", "score", "league", "team"),
    "entertainment": ("entertain", "movie", "film", "music", "tv", "celebrity", "gaming"),
    "science": ("science", "space", "research", "climate"),
    "health": ("health", "medic", "wellness"),
    "world": ("world", "international", "global", "politic"),
    "local": ("local", "city", "regional", "national", "community"),
    "news": (),
}

PRESETS: dict[str, dict] = {
    "custom": {"interests": "", "categories": ["News"]},
    "local": {
        "interests": "Significant local and regional news for my area: government, "
        "transit, weather impacts, public safety, community and business.",
        "categories": ["Local", "Politics", "Business", "Weather", "Community"],
    },
    "national": {
        "interests": "Major national news for my country: politics, economy, "
        "public policy and significant events.",
        "categories": ["National", "Politics", "Business", "Society"],
    },
    "world": {
        "interests": "Major international news and world events.",
        "categories": ["World", "Politics", "Conflict", "Business", "Science"],
    },
    "business": {
        "interests": "Business, markets, economy, banking and corporate news.",
        "categories": ["Business", "Markets", "Banking", "Economy"],
    },
    "technology": {
        "interests": "Consumer and enterprise technology news, major product "
        "launches and industry developments.",
        "categories": ["Technology", "AI", "Gadgets", "Security"],
    },
    "ai": {
        "interests": "Artificial intelligence: model releases, research, "
        "products, regulation and industry news.",
        "categories": ["AI", "Research", "Products", "Policy"],
    },
    "cybersecurity": {
        "interests": "Cybersecurity: breaches, vulnerabilities, threat research "
        "and security policy.",
        "categories": ["Security", "Breach", "Vulnerability", "Policy"],
    },
    "ev": {
        "interests": "Electric vehicles, charging, batteries and automakers.",
        "categories": ["EV", "Business", "Technology"],
    },
    "smart_home": {
        "interests": "Smart home and home automation: Home Assistant, Matter, "
        "Thread, new devices and platform news.",
        "categories": ["Smart Home", "Technology", "Products"],
    },
    "sports": {
        "interests": "Sports news and confirmed scores for the teams and "
        "leagues I follow.",
        "categories": ["Sports", "Scores", "Trades"],
    },
    "entertainment": {
        "interests": "Entertainment news: film, television, music, streaming "
        "and gaming.",
        "categories": ["Entertainment", "Film", "TV", "Music", "Gaming"],
    },
}
