"""Optional Google Gemini API free-tier gateway with cache, token cap, and fallback."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import httpx

from app.config import Settings


class GeminiGateway:
    """Thin optional client for Google Gemini REST API with deterministic safety."""

    def __init__(self, settings: Settings, *, max_session_tokens: int = 15_000) -> None:
        self.settings = settings
        self.max_session_tokens = max_session_tokens
        self.tokens_used = 0
        self.consecutive_failures = 0
        self._cache: dict[str, dict[str, Any]] = {}

    @property
    def is_ready(self) -> bool:
        """True only if configured, under token budget, and circuit is closed."""
        return (
            self.settings.gemini_available
            and self.tokens_used < self.max_session_tokens
            and self.consecutive_failures < 3
        )

    async def generate_json(
        self,
        *,
        system_instruction: str,
        user_content: str,
        scenario_llm_mode: str,
    ) -> tuple[dict[str, Any] | None, int]:
        """Call Gemini for structured JSON; returns (parsed_json_or_none, tokens_used)."""
        if scenario_llm_mode != "gemini" or not self.is_ready:
            return None, 0

        cache_key = hashlib.sha256(
            f"{self.settings.gemini_model}:{system_instruction}:{user_content}".encode()
        ).hexdigest()
        if cache_key in self._cache:
            return self._cache[cache_key], 0

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.gemini_model}:generateContent"
        )
        body = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"parts": [{"text": user_content}]}],
            "generationConfig": {
                "temperature": 0.1,
                "maxOutputTokens": 300,
                "responseMimeType": "application/json",
            },
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    url,
                    params={"key": self.settings.gemini_api_key},
                    json=body,
                )
                resp.raise_for_status()
                data = resp.json()

            text = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
            )
            parsed = json.loads(text)
            usage = data.get("usageMetadata", {})
            tokens = int(usage.get("totalTokenCount", 0))
            self.tokens_used += tokens
            self.consecutive_failures = 0
            self._cache[cache_key] = parsed
            return parsed, tokens
        except Exception:
            self.consecutive_failures += 1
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

        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{self.settings.gemini_model}:generateContent"
        )
        body = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"parts": [{"text": user_content}]}],
            "generationConfig": {"temperature": 0.2, "maxOutputTokens": 220},
        }
        try:
            async with httpx.AsyncClient(timeout=8.0) as client:
                resp = await client.post(
                    url,
                    params={"key": self.settings.gemini_api_key},
                    json=body,
                )
                resp.raise_for_status()
                data = resp.json()

            text = (
                data.get("candidates", [{}])[0]
                .get("content", {})
                .get("parts", [{}])[0]
                .get("text", "")
                .strip()
            )
            if not text:
                return None, 0
            tokens = int(data.get("usageMetadata", {}).get("totalTokenCount", 0))
            self.tokens_used += tokens
            self.consecutive_failures = 0
            self._cache[cache_key] = {"text": text}
            return text, tokens
        except Exception:
            self.consecutive_failures += 1
            return None, 0
