"""Refresh button for each feed."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.util import slugify

from .const import DOMAIN
from .coordinator import CuratorConfigEntry, FeedCoordinator
from .entity import FeedEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: CuratorConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Create one refresh button per feed."""
    for feed_id, coordinator in entry.runtime_data.coordinators.items():
        async_add_entities([RefreshButton(coordinator)], config_subentry_id=feed_id)


class RefreshButton(FeedEntity, ButtonEntity):
    """Refresh a feed now (uses AI quota; works while paused)."""

    _attr_translation_key = "refresh"
    _attr_icon = "mdi:refresh"

    def __init__(self, coordinator: FeedCoordinator) -> None:
        """Initialise."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.feed_id}_refresh"
        self.entity_id = f"button.{DOMAIN}_{slugify(coordinator.subentry.title)}_refresh"

    @property
    def available(self) -> bool:
        """Always available."""
        return True

    async def async_press(self) -> None:
        """Start a refresh in the background."""
        self.coordinator.config_entry.async_create_background_task(
            self.hass, self.coordinator.async_refresh_feed(), f"{DOMAIN}_button_{self.coordinator.feed_id}"
        )
