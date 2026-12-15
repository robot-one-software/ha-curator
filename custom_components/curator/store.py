"""Persistent, non-public storage for snapshots, image index and usage."""

from __future__ import annotations

from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import DOMAIN, STORAGE_VERSION

MAX_URL_INDEX = 1500


class CuratorStore:
    """Wrapper around HA storage (kept under .storage, never under /local)."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Initialise."""
        self._store: Store[dict[str, Any]] = Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}")
        self.data: dict[str, Any] = {}

    async def async_load(self) -> None:
        """Load from disk."""
        data = await self._store.async_load() or {}
        data.setdefault("snapshots", {})
        data.setdefault("url_index", {})
        data.setdefault("unreferenced", {})
        data.setdefault("usage", {})
        self.data = data

    async def async_save(self) -> None:
        """Persist now (atomic write handled by HA)."""
        await self._store.async_save(self.data)

    async def async_remove(self) -> None:
        """Delete the storage file."""
        await self._store.async_remove()

    # --- snapshots -------------------------------------------------------
    def snapshot(self, feed_id: str) -> dict[str, Any] | None:
        """Return the last successful snapshot for a feed."""
        return self.data["snapshots"].get(feed_id)

    def set_snapshot(self, feed_id: str, snapshot: dict[str, Any]) -> None:
        """Replace a feed snapshot."""
        self.data["snapshots"][feed_id] = snapshot

    def prune_feeds(self, valid_ids: set[str]) -> None:
        """Drop snapshots of deleted feeds."""
        for feed_id in list(self.data["snapshots"]):
            if feed_id not in valid_ids:
                del self.data["snapshots"][feed_id]

    def referenced_files(self) -> set[str]:
        """All image file names referenced by any feed snapshot."""
        files: set[str] = set()
        for snap in self.data["snapshots"].values():
            for story in snap.get("stories", []):
                for key in ("image_local_path", "image_fallback_local_path"):
                    if path := story.get(key):
                        files.add(path.rsplit("/", 1)[-1])
        return files

    # --- image index -----------------------------------------------------
    def cached_image(self, canonical: str) -> dict[str, Any] | None:
        """Look up a cached image for a canonical article URL."""
        return self.data["url_index"].get(canonical)

    def remember_image(self, canonical: str, record: dict[str, Any]) -> None:
        """Index a validated image for an article."""
        index = self.data["url_index"]
        index.pop(canonical, None)
        index[canonical] = record
        while len(index) > MAX_URL_INDEX:
            index.pop(next(iter(index)))

    def forget_files(self, files: set[str]) -> None:
        """Remove index entries whose files were deleted."""
        index = self.data["url_index"]
        for key in [k for k, v in index.items() if v.get("file") in files]:
            del index[key]

    # --- usage -----------------------------------------------------------
    def usage_today(self, connection_id: str) -> int:
        """Requests made today (HA local date) on a connection."""
        usage = self.data["usage"].get(connection_id) or {}
        return usage.get("count", 0) if usage.get("date") == dt_util.now().date().isoformat() else 0

    def record_request(self, connection_id: str) -> None:
        """Count one attempted provider request."""
        today = dt_util.now().date().isoformat()
        usage = self.data["usage"].setdefault(connection_id, {"total": 0})
        if usage.get("date") != today:
            usage["date"] = today
            usage["count"] = 0
        usage["count"] = usage.get("count", 0) + 1
        usage["total"] = usage.get("total", 0) + 1
