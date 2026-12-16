"""Curator: AI-curated news and information feeds for Home Assistant."""

from __future__ import annotations

import logging
import os

import voluptuous as vol
from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.const import ATTR_ENTITY_ID, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from .const import CARD_FILE, CARD_URL_PREFIX, DOMAIN, LOCAL_URL_PREFIX, SUBENTRY_FEED
from .coordinator import CuratorConfigEntry, CuratorData, FeedCoordinator
from .images import ImageManager
from .safe_fetch import SafeFetcher
from .store import CuratorStore

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR, Platform.BUTTON]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
SERVICE_REFRESH = "refresh"
_STATIC_KEY = f"{DOMAIN}_static_registered"


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register services and the bundled dashboard card."""
    await _async_register_card(hass)

    async def handle_refresh(call: ServiceCall) -> None:
        entries: list[CuratorConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
        coordinators = [c for e in entries for c in e.runtime_data.coordinators.values()]
        if entity_ids := call.data.get(ATTR_ENTITY_ID):
            registry = er.async_get(hass)
            wanted = {
                ent.config_subentry_id
                for eid in entity_ids
                if (ent := registry.async_get(eid)) is not None and ent.platform == DOMAIN
            }
            coordinators = [c for c in coordinators if c.feed_id in wanted]
            if not coordinators:
                raise ServiceValidationError("No Curator feed matches the given entities")
        else:
            coordinators = [c for c in coordinators if c.enabled]
        for coordinator in coordinators:
            coordinator.config_entry.async_create_background_task(
                hass, coordinator.async_refresh_feed(), f"{DOMAIN}_manual_{coordinator.feed_id}"
            )

    hass.services.async_register(
        DOMAIN,
        SERVICE_REFRESH,
        handle_refresh,
        schema=vol.Schema({vol.Optional(ATTR_ENTITY_ID): cv.entity_ids}),
    )
    return True


async def _async_register_card(hass: HomeAssistant) -> None:
    """Serve the bundled Lovelace card and load it on every dashboard.

    The version query string makes browsers fetch the new file after an update.
    """
    integration = await async_get_integration(hass, DOMAIN)
    www = os.path.join(os.path.dirname(__file__), "www")
    await hass.http.async_register_static_paths([StaticPathConfig(CARD_URL_PREFIX, www, cache_headers=True)])
    add_extra_js_url(hass, f"{CARD_URL_PREFIX}/{CARD_FILE}?v={integration.version}")


async def async_setup_entry(hass: HomeAssistant, entry: CuratorConfigEntry) -> bool:
    """Set up Curator from its config entry."""
    store = CuratorStore(hass, entry.entry_id)
    await store.async_load()
    fetcher = SafeFetcher()
    images = ImageManager(hass, store, fetcher)

    # Home Assistant only serves /local when <config>/www existed at startup.
    www_existed = await hass.async_add_executor_job(os.path.isdir, hass.config.path("www"))
    await hass.async_add_executor_job(images.setup_blocking)
    if not www_existed and not hass.data.get(_STATIC_KEY):
        await hass.http.async_register_static_paths(
            [StaticPathConfig(LOCAL_URL_PREFIX, str(images.directory), cache_headers=False)]
        )
        hass.data[_STATIC_KEY] = True

    data = entry.runtime_data = CuratorData(store=store, fetcher=fetcher, images=images)
    feeds = [s for s in entry.subentries.values() if s.subentry_type == SUBENTRY_FEED]
    store.prune_feeds({s.subentry_id for s in feeds})
    await hass.async_add_executor_job(_reconcile_missing_files, data)
    for index, subentry in enumerate(feeds):
        data.coordinators[subentry.subentry_id] = FeedCoordinator(hass, entry, subentry, index)

    for coordinator in data.coordinators.values():
        coordinator.async_start()
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


def _reconcile_missing_files(data: CuratorData) -> None:
    """After a restart, fall back safely when a referenced file is gone."""
    for snap in data.store.data["snapshots"].values():
        for story in snap.get("stories", []):
            fallback = story.get("image_fallback_local_path")
            if fallback and not data.images.file_exists(fallback.rsplit("/", 1)[-1]):
                fallback = story["image_fallback_local_path"] = None
            path = story.get("image_local_path")
            if path and not data.images.file_exists(path.rsplit("/", 1)[-1]):
                story["image_local_path"] = fallback
                story["image_fallback_local_path"] = None
                story["image_type"] = "representative" if fallback else "none"
                story["image_local"] = bool(fallback)
                story["image_alt"] = f"Illustration representing {story.get('category')}" if fallback else None
                story["image_original_url"] = story["image_original_type"] = story["image_source_url"] = None


async def _async_reload(hass: HomeAssistant, entry: CuratorConfigEntry) -> None:
    """Reload when options, connections or feeds change."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: CuratorConfigEntry) -> bool:
    """Unload: stop timers, cancel work, close the fetch session."""
    unloaded = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unloaded:
        for coordinator in entry.runtime_data.coordinators.values():
            coordinator.async_stop()
        await entry.runtime_data.fetcher.close()
    return unloaded


async def async_remove_entry(hass: HomeAssistant, entry: CuratorConfigEntry) -> None:
    """Remove stored data and owned image files when the integration is deleted."""
    store = CuratorStore(hass, entry.entry_id)
    await store.async_remove()
    images = ImageManager(hass, store, SafeFetcher())
    await hass.async_add_executor_job(images.remove_all_blocking)
