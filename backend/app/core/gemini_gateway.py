"""Optional Google Gemini API free-tier gateway with header auth, cache, and safe fallback."""

from __future__ import annotations

import hashlib
import json
import logging
from typing import Any

import httpx

from app.config import Settings

logger = logging.getLogger("flood_swarm.gemini")


class GeminiGateway:
    """Thin optional client for Google Gemini REST API with deterministic safety."""

    def __init__(self, settings: Settings, *, max_session_tokens: int = 15_000) -> None:
        self.settings = settings
        self.max_session_tokens = max_session_tokens
        self.tokens_used = 0
        self.consecutive_failures = 0
        self.last_error: str | None = None
        self._cache: dict[str, dict[str, Any]] = {}

    @property
    def is_ready(self) -> bool:
        """True only if configured, under token budget, and circuit is closed."""
        return (
            self.settings.gemini_available
            and self.tokens_used < self.max_session_tokens
            and self.consecutive_failures < 3
        )

    async def _post_generate_content(
        self,
        *,
        system_instruction: str,
        user_content: str,
        generation_config: dict[str, Any],
    ) -> tuple[str | None, int]:
        """Execute a single-shot Gemini generateContent call without exposing keys in URLs."""
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.gemini_model}:generateContent"
        )
        body = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"parts": [{"text": user_content}]}],
            "generationConfig": generation_config,
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    url,
                    headers={"x-goog-api-key": self.settings.gemini_api_key},
                    json=body,
                )
                resp.raise_for_status()
                data = resp.json()

            if not isinstance(data, dict):
                raise ValueError("Unexpected non-object Gemini response")

            candidates = data.get("candidates")
            if not isinstance(candidates, list) or not candidates:
                raise ValueError("Missing candidates in Gemini response")

            parts = candidates[0].get("content", {}).get("parts", [])
            if not isinstance(parts, list) or not parts:
                raise ValueError("Missing content parts in Gemini response")

            text = str(parts[0].get("text", "")).strip()
            if not text:
                raise ValueError("Empty text in Gemini response")

            tokens = int(data.get("usageMetadata", {}).get("totalTokenCount", 0))
            self.tokens_used += max(0, tokens)
            self.consecutive_failures = 0
            self.last_error = None
            return text, max(0, tokens)
        except httpx.HTTPStatusError as exc:
            self.consecutive_failures += 1
            self.last_error = f"HTTP_{exc.response.status_code}"
            logger.warning("Gemini request failed with status=%s", exc.response.status_code)
            return None, 0
        except Exception as exc:
            self.consecutive_failures += 1
            self.last_error = type(exc).__name__
            logger.warning("Gemini request failed with %s", self.last_error)
            return None, 0

    async def generate_json(
        self,
        *,
        system_instruction: str,
        user_content: str,
        scenario_llm_mode: str,
    ) -> tuple[dict[str, Any] | None, int]:
        """Call Gemini for structured JSON; returns (parsed_dict_or_none, tokens_used)."""
        if scenario_llm_mode != "gemini" or not self.is_ready:
            return None, 0

        cache_key = hashlib.sha256(
            f"{self.settings.gemini_model}:{system_instruction}:{user_content}".encode()
        ).hexdigest()
        if cache_key in self._cache:
            return self._cache[cache_key], 0

        text, tokens = await self._post_generate_content(
            system_instruction=system_instruction,
            user_content=user_content,
            generation_config={
                "temperature": 0.1,
                "maxOutputTokens": 300,
                "responseMimeType": "application/json",
            },
        )
        if text is None:
            return None, 0

        try:
            parsed = json.loads(text)
            if not isinstance(parsed, dict):
                raise ValueError("Expected JSON object from Gemini")
            self._cache[cache_key] = parsed
            return parsed, tokens
        except Exception as exc:
            self.consecutive_failures += 1
            self.last_error = type(exc).__name__
            logger.warning("Gemini JSON parsing failed: %s", self.last_error)
            return None, 0

    async def generate_text(
        self,
        *,
        system_instruction: str,
        user_content: str,
        scenario_llm_mode: str,
    ) -> tuple[str | None, int]:
        """Call Gemini for a concise plain-text brief; returns (text_or_none, tokens_used)."""
        if scenario_llm_mode != "gemini" or not self.is_ready:
            return None, 0

        cache_key = hashlib.sha256(
            f"text:{self.settings.gemini_model}:{system_instruction}:{user_content}".encode()
        ).hexdigest()
        if cache_key in self._cache:
            return self._cache[cache_key].get("text"), 0

        text, tokens = await self._post_generate_content(
            system_instruction=system_instruction,
            user_content=user_content,
            generation_config={"temperature": 0.2, "maxOutputTokens": 220},
        )
        if text is None:
            return None, 0

        self._cache[cache_key] = {"text": text}
        return text, tokens
