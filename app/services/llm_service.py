"""
OpenRouter client.

Streams tokens as they arrive from the provider rather than buffering the
full completion -- this keeps time-to-first-byte low for the caller. On
timeout or any upstream error, we stream back a short, user-friendly
fallback message instead of a stack trace or a hung connection.
"""
from __future__ import annotations

import json
from collections.abc import AsyncIterator

import httpx

from app.config import Settings
from app.utils.logger import get_logger

logger = get_logger(__name__)

FALLBACK_MESSAGE = (
    "Sorry, I'm having trouble reaching the assistant right now. "
    "Please try again in a moment."
)


class LLMService:
    """Thin async wrapper around the OpenRouter chat-completions API."""

    def __init__(self, settings: Settings):
        self._settings = settings

    async def stream_chat(self, user_id: str, message: str, request_id: str) -> AsyncIterator[str]:
        """Yield response text chunks for `message`, streaming from OpenRouter.

        Guarantees:
        - Never raises to the caller -- all failure paths yield the
          fallback message instead.
        - Bounded by settings.request_timeout end to end.
        """
        payload = {
            "model": self._settings.openrouter_model,
            "messages": [{"role": "user", "content": message}],
            "stream": True,
        }
        headers = {
            "Authorization": f"Bearer {self._settings.openrouter_api_key}",
            "Content-Type": "application/json",
            "HTTP-Referer": self._settings.openrouter_referer,
            "X-Title": self._settings.openrouter_title,
        }

        timeout = httpx.Timeout(self._settings.request_timeout)

        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream(
                    "POST", self._settings.openrouter_base_url, json=payload, headers=headers
                ) as response:
                    if response.status_code != 200:
                        body = await response.aread()
                        logger.warning(
                            "openrouter returned non-200",
                            extra={
                                "request_id": request_id,
                                "user_id": user_id,
                                "status_code": response.status_code,
                                "body": body[:500].decode(errors="replace"),
                            },
                        )
                        async for chunk in self._fallback():
                            yield chunk
                        return

                    async for line in response.aiter_lines():
                        chunk = self._parse_sse_line(line)
                        if chunk is not None:
                            yield chunk

        except httpx.TimeoutException:
            logger.warning(
                "openrouter request timed out",
                extra={"request_id": request_id, "user_id": user_id, "timeout": self._settings.request_timeout},
            )
            async for chunk in self._fallback():
                yield chunk

        except httpx.HTTPError as exc:
            logger.warning(
                "openrouter request failed",
                extra={"request_id": request_id, "user_id": user_id, "error": str(exc)},
            )
            async for chunk in self._fallback():
                yield chunk

    @staticmethod
    def _parse_sse_line(line: str) -> str | None:
        """Extract a text delta from a single OpenRouter/OpenAI-style SSE line.

        Returns None for lines that carry no text (keep-alives, [DONE], etc).
        """
        if not line or not line.startswith("data:"):
            return None

        data = line[len("data:"):].strip()
        if data == "[DONE]":
            return None

        try:
            event = json.loads(data)
        except json.JSONDecodeError:
            return None

        choices = event.get("choices") or []
        if not choices:
            return None

        delta = choices[0].get("delta") or {}
        return delta.get("content")

    @staticmethod
    async def _fallback() -> AsyncIterator[str]:
        """A single-chunk async generator carrying the fallback message."""
        yield FALLBACK_MESSAGE


def estimate_tokens(text: str) -> int:
    """Very rough token estimate for logging purposes only (~4 chars/token).

    This is intentionally not exact -- it's a cheap heuristic for log
    dashboards, not a billing calculation.
    """
    return max(len(text) // 4, 1)
