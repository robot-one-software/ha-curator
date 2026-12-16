"""Diagnostics with secrets and story payloads removed."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant

from .coordinator import CuratorConfigEntry
from .entity import resolve_base_url

TO_REDACT = {CONF_API_KEY}


async def async_get_config_entry_diagnostics(hass: HomeAssistant, entry: CuratorConfigEntry) -> dict[str, Any]:
    """Return diagnostics for the integration."""
    data = entry.runtime_data
    feeds = {}
    for feed_id, coordinator in data.coordinators.items():
        snap = coordinator.data or {}
        feeds[feed_id] = {
            "title": coordinator.subentry.title,
            "status": coordinator.status,
            "last_error": coordinator.last_error,
            "last_attempt": coordinator.last_attempt,
            "next_update": coordinator.next_update,
            "last_updated": snap.get("last_updated"),
            "story_count": len(snap.get("stories", [])),
            "discovered": snap.get("discovered"),
            "rejected": snap.get("rejected"),
            "rejections": snap.get("rejections"),
            "requests": snap.get("requests"),
            "provider": snap.get("provider"),
            "usage": snap.get("usage"),
        }
    return {
        "options": dict(entry.options),
        "subentries": [
            {"type": s.subentry_type, "title": s.title, "data": async_redact_data(dict(s.data), TO_REDACT)}
            for s in entry.subentries.values()
        ],
        "feeds": feeds,
        "usage": data.store.data.get("usage"),
        "cached_images": len(data.store.data.get("url_index", {})),
        "base_url_available": bool(resolve_base_url(hass, entry)),
    }
