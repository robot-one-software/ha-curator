"""Shared entity base and URL helpers."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.network import NoURLAvailableError, get_url
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_BASE_URL, DOMAIN
from .coordinator import CuratorConfigEntry, FeedCoordinator


def resolve_base_url(hass: HomeAssistant, entry: CuratorConfigEntry) -> str:
    """Current HA base URL for display consumers ('' = use relative paths).

    Recomputed on every read so a changed external/cloud URL is picked up.
    """
    if override := entry.options.get(CONF_BASE_URL):
        return str(override).rstrip("/")
    try:
        return get_url(hass, prefer_external=True, allow_cloud=True).rstrip("/")
    except NoURLAvailableError:
        return ""


class FeedEntity(CoordinatorEntity[FeedCoordinator]):
    """Base for entities that belong to one feed."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: FeedCoordinator) -> None:
        """Initialise."""
        super().__init__(coordinator)
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.feed_id)},
            name=coordinator.subentry.title,
            manufacturer="Curator",
            model="Curated feed",
            entry_type=DeviceEntryType.SERVICE,
        )
