"""Direct Gemini API provider with Google Search grounding (REST, no SDK)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import aiohttp
from homeassistant.const import CONF_API_KEY
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from ..const import CONF_MODEL
from . import Citation, DiscoveryResult, ProviderAuthError, ProviderError

API_BASE = "https://generativelanguage.googleapis.com/v1beta"
TIMEOUT = aiohttp.ClientTimeout(total=180)


async def async_list_models(hass: HomeAssistant, api_key: str) -> list[str]:
    """Validate the key and return model IDs that support generateContent."""
    session = async_get_clientsession(hass)
    try:
        async with session.get(
            f"{API_BASE}/models",
            params={"pageSize": "200"},
            headers={"x-goog-api-key": api_key},
            timeout=aiohttp.ClientTimeout(total=20),
        ) as resp:
            if resp.status in (400, 401, 403):
                raise ProviderAuthError("API key rejected")
            if resp.status != 200:
                raise ProviderError(f"Gemini returned HTTP {resp.status}")
            payload = await resp.json()
    except (aiohttp.ClientError, TimeoutError) as err:
        raise ProviderError("Could not reach the Gemini API") from err
    models = []
    for model in payload.get("models", []):
        name = str(model.get("name", "")).removeprefix("models/")
        methods = model.get("supportedGenerationMethods") or []
        if not name.startswith("gemini") or "generateContent" not in methods:
            continue
        if any(x in name for x in ("embedding", "image", "tts", "audio", "live", "vision")):
            continue
        models.append(name)
    return sorted(models, reverse=True)


def pick_default_model(models: list[str]) -> str | None:
    """Prefer a current, cost-conscious flash model."""
    for wanted in ("flash",):
        stable = [m for m in models if wanted in m and "lite" not in m and "preview" not in m and "exp" not in m]
        if stable:
            return stable[0]
    return models[0] if models else None


class GeminiProvider:
    """Gemini with the google_search tool enabled."""

    has_citations = True

    def __init__(self, hass: HomeAssistant, data: Mapping[str, Any]) -> None:
        """Initialise."""
        self._hass = hass
        self._api_key: str = data[CONF_API_KEY]
        self._model: str = data[CONF_MODEL]
        self.label = f"Gemini API ({self._model})"

    async def discover(self, system_prompt: str, user_prompt: str) -> DiscoveryResult:
        """Run one grounded generateContent request."""
        body = {
            "systemInstruction": {"parts": [{"text": system_prompt}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "tools": [{"google_search": {}}],
            "generationConfig": {"temperature": 0.2},
        }
        session = async_get_clientsession(self._hass)
        try:
            async with session.post(
                f"{API_BASE}/models/{self._model}:generateContent",
                json=body,
                headers={"x-goog-api-key": self._api_key},
                timeout=TIMEOUT,
            ) as resp:
                if resp.status in (401, 403):
                    raise ProviderAuthError("Gemini API key was rejected")
                if resp.status == 429:
                    raise ProviderError("Gemini rate limit or quota exceeded (HTTP 429)")
                if resp.status != 200:
                    detail = ""
                    try:
                        detail = (await resp.json()).get("error", {}).get("message", "")
                    except (aiohttp.ClientError, ValueError):
                        pass
                    if resp.status == 400 and "API key" in detail:
                        raise ProviderAuthError("Gemini API key was rejected")
                    raise ProviderError(f"Gemini returned HTTP {resp.status} {detail[:200]}".strip())
                payload = await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise ProviderError("Could not reach the Gemini API") from err

        candidates = payload.get("candidates") or []
        if not candidates:
            raise ProviderError("Gemini returned no candidates")
        cand = candidates[0]
        parts = (cand.get("content") or {}).get("parts") or []
        text = "".join(p.get("text", "") for p in parts if isinstance(p, dict) and not p.get("thought"))
        grounding = cand.get("groundingMetadata") or {}
        citations = [
            Citation(uri=web["uri"], title=str(web.get("title", "")))
            for chunk in grounding.get("groundingChunks") or []
            if isinstance(web := chunk.get("web"), dict) and isinstance(web.get("uri"), str)
        ]
        usage_meta = payload.get("usageMetadata") or {}
        return DiscoveryResult(
            text=text,
            citations=citations,
            usage={
                "total_tokens": usage_meta.get("totalTokenCount"),
                "search_queries": len(grounding.get("webSearchQueries") or []),
                "grounded": bool(citations),
            },
        )
