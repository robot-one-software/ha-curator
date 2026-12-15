"""Config, options and subentry flows for Curator."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigSubentryFlow,
    OptionsFlow,
)
from homeassistant.const import CONF_API_KEY, CONF_NAME
from homeassistant.core import callback
from homeassistant.helpers import selector as sel

from .const import (
    CONF_ACTIVE_END,
    CONF_ACTIVE_START,
    CONF_AGENT_ID,
    CONF_BASE_URL,
    CONF_CATEGORIES,
    CONF_CONNECTION,
    CONF_CONNECTION_TYPE,
    CONF_DAILY_LIMIT,
    CONF_ENABLED,
    CONF_EXCLUDED_SOURCES,
    CONF_IMAGE_MODE,
    CONF_INTERESTS,
    CONF_INTERVAL,
    CONF_LANGUAGE,
    CONF_MODEL,
    CONF_PREFERRED_SOURCES,
    CONF_PRESET,
    CONF_REGION,
    CONF_SEARCH_CONFIRMED,
    CONF_STORY_COUNT,
    CONF_STRICT_DATES,
    CONF_STRICT_SOURCES,
    CONF_THOROUGH,
    CONF_WINDOW_HOURS,
    CONNECTION_GEMINI,
    CONNECTION_HA_AGENT,
    DEFAULT_DAILY_LIMIT,
    DEFAULT_STORY_COUNT,
    DEFAULT_WINDOW_HOURS,
    DOMAIN,
    IMAGE_MODE_ARTICLE_ONLY,
    IMAGE_MODE_AUTO,
    IMAGE_MODE_INHERIT,
    IMAGE_MODE_NONE,
    INTERVAL_OPTIONS,
    MAX_STORIES,
    PRESETS,
    SUBENTRY_CONNECTION,
    SUBENTRY_FEED,
    WINDOW_OPTIONS,
)
from .providers import ProviderAuthError, ProviderError
from .providers.gemini import async_list_models, pick_default_model
from .providers.ha_agent import agent_has_home_control

_LIMIT_SELECTOR = sel.NumberSelector(sel.NumberSelectorConfig(min=0, max=2000, step=1, mode=sel.NumberSelectorMode.BOX))


def _select(options: list[str], key: str, **kwargs: Any) -> sel.SelectSelector:
    return sel.SelectSelector(
        sel.SelectSelectorConfig(options=options, translation_key=key, mode=sel.SelectSelectorMode.DROPDOWN, **kwargs)
    )


class ConnectionStepsMixin:
    """Steps shared by first-time setup and the AI connection subentry flow.

    Credentials are entered by each user in their own Home Assistant and are
    stored only in its config-entry storage (or stay inside the HA agent's
    own integration when an existing agent is used).
    """

    _conn: dict[str, Any]
    _models: list[str]
    _existing: dict[str, Any] | None = None

    def _finish_connection(self, title: str, data: dict[str, Any]) -> Any:
        raise NotImplementedError

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> Any:
        """Choose how to connect to an AI."""
        return self.async_show_menu(step_id="user", menu_options=[CONNECTION_HA_AGENT, CONNECTION_GEMINI])

    async def async_step_gemini_api(self, user_input: dict[str, Any] | None = None) -> Any:
        """Enter a Gemini API key."""
        errors: dict[str, str] = {}
        existing = self._existing or {}
        if user_input is not None:
            key = user_input.get(CONF_API_KEY) or existing.get(CONF_API_KEY, "")
            try:
                self._models = await async_list_models(self.hass, key)
            except ProviderAuthError:
                errors["base"] = "invalid_auth"
            except ProviderError:
                errors["base"] = "cannot_connect"
            else:
                if not self._models:
                    errors["base"] = "no_models"
                else:
                    self._conn = {CONF_CONNECTION_TYPE: CONNECTION_GEMINI, CONF_API_KEY: key}
                    return await self.async_step_gemini_model()
        key_field = vol.Optional(CONF_API_KEY) if existing else vol.Required(CONF_API_KEY)
        return self.async_show_form(
            step_id="gemini_api",
            data_schema=vol.Schema(
                {key_field: sel.TextSelector(sel.TextSelectorConfig(type=sel.TextSelectorType.PASSWORD))}
            ),
            errors=errors,
            description_placeholders={
                "key_url": "https://aistudio.google.com/apikey",
                "pricing_url": "https://ai.google.dev/gemini-api/docs/pricing",
            },
        )

    async def async_step_gemini_model(self, user_input: dict[str, Any] | None = None) -> Any:
        """Pick the model and request cap."""
        existing = self._existing or {}
        if user_input is not None:
            data = {
                **self._conn,
                CONF_MODEL: user_input[CONF_MODEL],
                CONF_DAILY_LIMIT: int(user_input[CONF_DAILY_LIMIT]),
            }
            return self._finish_connection(user_input[CONF_NAME], data)
        default_model = existing.get(CONF_MODEL)
        if default_model not in self._models:
            default_model = pick_default_model(self._models)
        return self.async_show_form(
            step_id="gemini_model",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME, default=existing.get(CONF_NAME, "Gemini API")): sel.TextSelector(),
                    vol.Required(CONF_MODEL, default=default_model): sel.SelectSelector(
                        sel.SelectSelectorConfig(
                            options=self._models, custom_value=True, mode=sel.SelectSelectorMode.DROPDOWN
                        )
                    ),
                    vol.Required(
                        CONF_DAILY_LIMIT, default=existing.get(CONF_DAILY_LIMIT, DEFAULT_DAILY_LIMIT)
                    ): _LIMIT_SELECTOR,
                }
            ),
        )

    async def async_step_ha_agent(self, user_input: dict[str, Any] | None = None) -> Any:
        """Use an existing Home Assistant conversation agent."""
        errors: dict[str, str] = {}
        existing = self._existing or {}
        if user_input is not None:
            agent_id = user_input[CONF_AGENT_ID]
            if self.hass.states.get(agent_id) is None:
                errors[CONF_AGENT_ID] = "agent_unavailable"
            elif agent_has_home_control(self.hass, agent_id):
                errors[CONF_AGENT_ID] = "agent_has_control"
            elif not user_input.get(CONF_SEARCH_CONFIRMED):
                errors[CONF_SEARCH_CONFIRMED] = "search_not_confirmed"
            else:
                data = {
                    CONF_CONNECTION_TYPE: CONNECTION_HA_AGENT,
                    CONF_AGENT_ID: agent_id,
                    CONF_SEARCH_CONFIRMED: True,
                    CONF_DAILY_LIMIT: int(user_input[CONF_DAILY_LIMIT]),
                }
                return self._finish_connection(user_input[CONF_NAME], data)
        schema = vol.Schema(
            {
                vol.Required(CONF_NAME, default=existing.get(CONF_NAME, "Home Assistant AI agent")): sel.TextSelector(),
                vol.Required(CONF_AGENT_ID): sel.EntitySelector(sel.EntitySelectorConfig(domain="conversation")),
                vol.Required(CONF_SEARCH_CONFIRMED, default=False): sel.BooleanSelector(),
                vol.Required(
                    CONF_DAILY_LIMIT, default=existing.get(CONF_DAILY_LIMIT, DEFAULT_DAILY_LIMIT)
                ): _LIMIT_SELECTOR,
            }
        )
        suggested = user_input or ({CONF_AGENT_ID: existing[CONF_AGENT_ID]} if existing.get(CONF_AGENT_ID) else {})
        return self.async_show_form(
            step_id="ha_agent",
            data_schema=self.add_suggested_values_to_schema(schema, suggested),
            errors=errors,
        )


class CuratorConfigFlow(ConnectionStepsMixin, ConfigFlow, domain=DOMAIN):
    """First-time setup: create the integration with its first AI connection."""

    VERSION = 1

    def _finish_connection(self, title: str, data: dict[str, Any]) -> Any:
        return self.async_create_entry(
            title="Curator",
            data={},
            options={CONF_IMAGE_MODE: IMAGE_MODE_AUTO},
            subentries=[
                {"subentry_type": SUBENTRY_CONNECTION, "title": title, "data": data, "unique_id": None}
            ],
        )

    @classmethod
    @callback
    def async_get_supported_subentry_types(cls, config_entry: ConfigEntry) -> dict[str, type[ConfigSubentryFlow]]:
        """Feeds and AI connections are managed as subentries."""
        return {SUBENTRY_FEED: FeedSubentryFlow, SUBENTRY_CONNECTION: ConnectionSubentryFlow}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Global options."""
        return CuratorOptionsFlow()


class ConnectionSubentryFlow(ConnectionStepsMixin, ConfigSubentryFlow):
    """Add or reconfigure an AI connection."""

    def _finish_connection(self, title: str, data: dict[str, Any]) -> Any:
        if self._existing is not None:
            return self.async_update_and_abort(
                self._get_entry(), self._get_reconfigure_subentry(), title=title, data=data
            )
        return self.async_create_entry(title=title, data=data)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> Any:
        """Change key/model/agent without changing the connection's identity."""
        subentry = self._get_reconfigure_subentry()
        self._existing = {**subentry.data, CONF_NAME: subentry.title}
        if subentry.data.get(CONF_CONNECTION_TYPE) == CONNECTION_GEMINI:
            return await self.async_step_gemini_api()
        return await self.async_step_ha_agent()


class CuratorOptionsFlow(OptionsFlow):
    """Global image and URL options."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> Any:
        """Manage options."""
        errors: dict[str, str] = {}
        if user_input is not None:
            base = (user_input.get(CONF_BASE_URL) or "").strip().rstrip("/")
            if base and (
                not base.startswith(("http://", "https://")) or any(c in base for c in "?#@") or " " in base
            ):
                errors[CONF_BASE_URL] = "invalid_base_url"
            else:
                options = {CONF_IMAGE_MODE: user_input[CONF_IMAGE_MODE]}
                if base:
                    options[CONF_BASE_URL] = base
                return self.async_create_entry(data=options)
        schema = vol.Schema(
            {
                vol.Required(CONF_IMAGE_MODE, default=IMAGE_MODE_AUTO): _select(
                    [IMAGE_MODE_AUTO, IMAGE_MODE_ARTICLE_ONLY, IMAGE_MODE_NONE], "image_mode"
                ),
                vol.Optional(CONF_BASE_URL): sel.TextSelector(sel.TextSelectorConfig(type=sel.TextSelectorType.URL)),
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or self.config_entry.options),
            errors=errors,
        )


def _to_list(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    return [part.strip() for part in str(value or "").replace("\n", ",").split(",") if part.strip()]


class FeedSubentryFlow(ConfigSubentryFlow):
    """Add or reconfigure a feed."""

    _preset: str = "custom"
    _name: str = ""
    _connection: str = ""

    def _connections(self) -> list[sel.SelectOptionDict]:
        return [
            sel.SelectOptionDict(value=s.subentry_id, label=s.title)
            for s in self._get_entry().subentries.values()
            if s.subentry_type == SUBENTRY_CONNECTION
        ]

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> Any:
        """Name the feed, pick its AI connection and a preset."""
        connections = self._connections()
        if not connections:
            return self.async_abort(reason="no_connection")
        if user_input is not None:
            self._name = user_input[CONF_NAME].strip()
            self._connection = user_input[CONF_CONNECTION]
            self._preset = user_input[CONF_PRESET]
            return await self.async_step_details()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_NAME): sel.TextSelector(),
                    vol.Required(CONF_CONNECTION, default=connections[0]["value"]): sel.SelectSelector(
                        sel.SelectSelectorConfig(options=connections, mode=sel.SelectSelectorMode.DROPDOWN)
                    ),
                    vol.Required(CONF_PRESET, default="custom"): _select(list(PRESETS), "preset"),
                }
            ),
        )

    def _details_schema(self, defaults: dict[str, Any], *, reconfigure: bool) -> vol.Schema:
        fields: dict[Any, Any] = {}
        if reconfigure:
            fields[vol.Required(CONF_NAME)] = sel.TextSelector()
            fields[vol.Required(CONF_CONNECTION)] = sel.SelectSelector(
                sel.SelectSelectorConfig(options=self._connections(), mode=sel.SelectSelectorMode.DROPDOWN)
            )
        category_options = sorted({*defaults.get(CONF_CATEGORIES, []), *(c for p in PRESETS.values() for c in p["categories"])})
        fields.update(
            {
                vol.Required(CONF_INTERESTS): sel.TextSelector(sel.TextSelectorConfig(multiline=True)),
                vol.Optional(CONF_REGION): sel.TextSelector(),
                vol.Optional(CONF_LANGUAGE): sel.TextSelector(),
                vol.Required(CONF_CATEGORIES): sel.SelectSelector(
                    sel.SelectSelectorConfig(options=category_options, multiple=True, custom_value=True)
                ),
                vol.Optional(CONF_PREFERRED_SOURCES): sel.TextSelector(),
                vol.Optional(CONF_EXCLUDED_SOURCES): sel.TextSelector(),
                vol.Required(CONF_STRICT_SOURCES): sel.BooleanSelector(),
                vol.Required(CONF_WINDOW_HOURS): _select(WINDOW_OPTIONS, "window_hours"),
                vol.Required(CONF_STORY_COUNT): sel.NumberSelector(
                    sel.NumberSelectorConfig(min=1, max=MAX_STORIES, step=1, mode=sel.NumberSelectorMode.SLIDER)
                ),
                vol.Optional(CONF_THOROUGH, default=False): sel.BooleanSelector(),
                vol.Required(CONF_INTERVAL): _select(INTERVAL_OPTIONS, "refresh_interval"),
                vol.Optional(CONF_ACTIVE_START): sel.TimeSelector(),
                vol.Optional(CONF_ACTIVE_END): sel.TimeSelector(),
                vol.Required(CONF_STRICT_DATES): sel.BooleanSelector(),
                vol.Required(CONF_IMAGE_MODE): _select(
                    [IMAGE_MODE_INHERIT, IMAGE_MODE_AUTO, IMAGE_MODE_ARTICLE_ONLY, IMAGE_MODE_NONE], "feed_image_mode"
                ),
                vol.Required(CONF_ENABLED): sel.BooleanSelector(),
            }
        )
        return self.add_suggested_values_to_schema(vol.Schema(fields), defaults)

    def _defaults(self) -> dict[str, Any]:
        preset = PRESETS[self._preset]
        hass = self.hass
        return {
            CONF_INTERESTS: preset["interests"],
            CONF_REGION: hass.config.country or "",
            CONF_LANGUAGE: hass.config.language,
            CONF_CATEGORIES: preset["categories"],
            CONF_STRICT_SOURCES: False,
            CONF_WINDOW_HOURS: str(DEFAULT_WINDOW_HOURS),
            CONF_STORY_COUNT: DEFAULT_STORY_COUNT,
            CONF_THOROUGH: False,
            CONF_INTERVAL: "1",
            CONF_STRICT_DATES: False,
            CONF_IMAGE_MODE: IMAGE_MODE_INHERIT,
            CONF_ENABLED: True,
        }

    def _validate(self, user_input: dict[str, Any], errors: dict[str, str]) -> dict[str, Any]:
        data = dict(user_input)
        data[CONF_PREFERRED_SOURCES] = _to_list(data.get(CONF_PREFERRED_SOURCES))
        data[CONF_EXCLUDED_SOURCES] = _to_list(data.get(CONF_EXCLUDED_SOURCES))
        data[CONF_CATEGORIES] = _to_list(data.get(CONF_CATEGORIES))[:20]
        data[CONF_STORY_COUNT] = int(data[CONF_STORY_COUNT])
        if not data[CONF_CATEGORIES]:
            errors[CONF_CATEGORIES] = "categories_required"
        if not str(data.get(CONF_INTERESTS, "")).strip():
            errors[CONF_INTERESTS] = "interests_required"
        if bool(data.get(CONF_ACTIVE_START)) != bool(data.get(CONF_ACTIVE_END)):
            errors[CONF_ACTIVE_END] = "active_hours_incomplete"
        if data.get(CONF_STRICT_SOURCES) and not data[CONF_PREFERRED_SOURCES]:
            errors[CONF_PREFERRED_SOURCES] = "strict_needs_sources"
        return data

    async def async_step_details(self, user_input: dict[str, Any] | None = None) -> Any:
        """Feed criteria for a new feed."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = self._validate(user_input, errors)
            if not errors:
                data[CONF_CONNECTION] = self._connection
                data[CONF_PRESET] = self._preset
                return self.async_create_entry(title=self._name, data=data)
        return self.async_show_form(
            step_id="details",
            data_schema=self._details_schema(user_input or self._defaults(), reconfigure=False),
            errors=errors,
        )

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> Any:
        """Edit a feed; its ID, entity and cached data are preserved."""
        subentry = self._get_reconfigure_subentry()
        errors: dict[str, str] = {}
        if user_input is not None:
            data = self._validate(user_input, errors)
            if not errors:
                title = data.pop(CONF_NAME).strip() or subentry.title
                data[CONF_PRESET] = subentry.data.get(CONF_PRESET, "custom")
                return self.async_update_and_abort(self._get_entry(), subentry, title=title, data=data)
        defaults = user_input or {
            **subentry.data,
            CONF_NAME: subentry.title,
            CONF_PREFERRED_SOURCES: ", ".join(subentry.data.get(CONF_PREFERRED_SOURCES, [])),
            CONF_EXCLUDED_SOURCES: ", ".join(subentry.data.get(CONF_EXCLUDED_SOURCES, [])),
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self._details_schema(defaults, reconfigure=True),
            errors=errors,
        )
