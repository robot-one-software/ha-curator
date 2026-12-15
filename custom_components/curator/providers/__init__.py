"""AI provider adapters for Curator."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant

from ..const import CONF_CONNECTION_TYPE, CONNECTION_GEMINI, CONNECTION_HA_AGENT


class ProviderError(Exception):
    """The provider could not produce a response."""


class ProviderAuthError(ProviderError):
    """Credentials were rejected."""


@dataclass(slots=True)
class Citation:
    """A source reference returned by the provider's search grounding."""

    uri: str
    title: str = ""


@dataclass(slots=True)
class DiscoveryResult:
    """Raw provider output for one discovery request."""

    text: str
    citations: list[Citation] = field(default_factory=list)
    usage: dict[str, Any] = field(default_factory=dict)


class Provider(Protocol):
    """Capability-based provider interface."""

    label: str
    has_citations: bool

    async def discover(self, system_prompt: str, user_prompt: str) -> DiscoveryResult:
        """Run one live-search discovery request."""


def create_provider(hass: HomeAssistant, subentry: ConfigSubentry) -> Provider:
    """Build the provider for an AI connection subentry."""
    kind = subentry.data.get(CONF_CONNECTION_TYPE)
    if kind == CONNECTION_GEMINI:
        from .gemini import GeminiProvider

        return GeminiProvider(hass, subentry.data)
    if kind == CONNECTION_HA_AGENT:
        from .ha_agent import HAAgentProvider

        return HAAgentProvider(hass, subentry.data)
    raise ProviderError(f"Unknown AI connection type: {kind}")
