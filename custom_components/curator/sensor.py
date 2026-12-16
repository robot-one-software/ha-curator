"""Feed sensors: state = story count, stories as native attributes."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from .const import DOMAIN, SCHEMA_VERSION
from .coordinator import CuratorConfigEntry, FeedCoordinator
from .entity import FeedEntity, resolve_base_url

# Internal bookkeeping that is not part of the public story contract.
_PRIVATE_STORY_KEYS = ("date_verified",)


async def async_setup_entry(
    hass: HomeAssistant, entry: CuratorConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Create one sensor per feed."""
    for feed_id, coordinator in entry.runtime_data.coordinators.items():
        async_add_entities([FeedSensor(coordinator)], config_subentry_id=feed_id)


class FeedSensor(FeedEntity, SensorEntity):
    """A curated feed."""

    _attr_name = None
    _attr_icon = "mdi:newspaper-variant-multiple-outline"
    _attr_native_unit_of_measurement = "stories"
    # Story payloads are large; keep them out of Recorder (16 KB attribute limit).
    _unrecorded_attributes = frozenset({"stories", "headlines"})

    def __init__(self, coordinator: FeedCoordinator) -> None:
        """Initialise."""
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.feed_id
        self.entity_id = f"sensor.{DOMAIN}_{slugify(coordinator.subentry.title)}"

    @property
    def available(self) -> bool:
        """Always available so status and errors are visible before the first success.

        The state is unknown until the first successful refresh.
        """
        return True

    @property
    def native_value(self) -> int | None:
        """Number of stories in the last good snapshot."""
        data = self.coordinator.data
        return len(data["stories"]) if data else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Feed attributes (Dashable-compatible story contract)."""
        coordinator = self.coordinator
        data = coordinator.data or {}
        base = resolve_base_url(self.hass, coordinator.config_entry)
        stories = []
        for stored in data.get("stories", []):
            story = {k: v for k, v in stored.items() if k not in _PRIVATE_STORY_KEYS}
            path, fallback = story.get("image_local_path"), story.get("image_fallback_local_path")
            story["image_url"] = f"{base}{path}" if path else None
            story["image_fallback_url"] = f"{base}{fallback}" if fallback else None
            stories.append(story)
        connection = coordinator.connection
        return {
            "stories": stories,
            "headlines": [s["headline"] for s in stories],
            "last_updated": data.get("last_updated"),
            "last_attempt": coordinator.last_attempt.isoformat(timespec="seconds") if coordinator.last_attempt else None,
            "next_update": coordinator.next_update.isoformat(timespec="seconds") if coordinator.next_update else None,
            "status": coordinator.status,
            "stale": bool(coordinator.last_error) and bool(data),
            "story_count": len(stories),
            "feed_name": coordinator.subentry.title,
            "feed_id": coordinator.feed_id,
            "schema_version": SCHEMA_VERSION,
            "batch_id": data.get("batch_id"),
            "image_count": sum(1 for s in stories if s["image_url"]),
            "article_image_count": sum(1 for s in stories if s.get("image_type") == "article"),
            "discovered_count": data.get("discovered"),
            "rejected_count": data.get("rejected"),
            "rejection_reasons": data.get("rejections"),
            "ai_connection": connection.title if connection else None,
            "last_error": coordinator.last_error,
        }
