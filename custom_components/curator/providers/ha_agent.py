"""Provider that uses an existing Home Assistant conversation agent.

The user's API key stays inside that agent's own integration; Curator never
reads it. The conversation interface does not expose grounding metadata, so
stories from this path are verified only by fetching the article itself.
"""

from __future__ import annotations

import asyncio
from collections.abc import Mapping
from typing import Any

from homeassistant.core import Context, HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from ..const import CONF_AGENT_ID
from . import DiscoveryResult, ProviderError

TIMEOUT = 240
# conversation.ConversationEntityFeature.CONTROL
_FEATURE_CONTROL = 1


def agent_has_home_control(hass: HomeAssistant, agent_id: str) -> bool:
    """Return True if the agent exposes home-control tools."""
    state = hass.states.get(agent_id)
    if state is None:
        return False
    features = state.attributes.get("supported_features") or 0
    return bool(int(features) & _FEATURE_CONTROL)


class HAAgentProvider:
    """Ask a dedicated, search-enabled conversation agent."""

    has_citations = False

    def __init__(self, hass: HomeAssistant, data: Mapping[str, Any]) -> None:
        """Initialise."""
        self._hass = hass
        self._agent_id: str = data[CONF_AGENT_ID]
        self.label = f"Home Assistant agent ({self._agent_id})"

    async def discover(self, system_prompt: str, user_prompt: str) -> DiscoveryResult:
        """Send one fresh-context request to the agent."""
        if self._hass.states.get(self._agent_id) is None:
            raise ProviderError(f"Conversation agent {self._agent_id} is not available")
        if agent_has_home_control(self._hass, self._agent_id):
            raise ProviderError(
                f"{self._agent_id} can control your home. Use a dedicated agent with "
                "web search enabled and Assist/device control disabled."
            )
        # Imported lazily so Curator loads even when no conversation agent is in use.
        from homeassistant.components import conversation

        try:
            async with asyncio.timeout(TIMEOUT):
                result = await conversation.async_converse(
                    self._hass,
                    text=f"{system_prompt}\n\n{user_prompt}",
                    conversation_id=None,
                    context=Context(),
                    language=self._hass.config.language,
                    agent_id=self._agent_id,
                )
        except TimeoutError as err:
            raise ProviderError("The conversation agent timed out") from err
        except (HomeAssistantError, ValueError) as err:
            raise ProviderError(f"The conversation agent failed: {err}") from err
        response = result.response
        speech = (response.speech.get("plain") or {}).get("speech") or ""
        if response.response_type == "error" or not speech:
            raise ProviderError(f"The conversation agent returned an error: {speech[:200]}")
        return DiscoveryResult(text=speech)
