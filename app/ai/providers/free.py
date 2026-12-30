"""Free AI that needs no account and no API key, with real tool calling.

Uses the public OpenAI-style endpoint of Pollinations. Measured limits (December 2026): one reply
every 45 seconds per network and 16,000 characters per request, tools included. The provider waits
out the pause itself, and `max_request_chars` tells the tool loop to send only the relevant tools.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any

import httpx

from .base import ChatMessage, ProviderError, ProviderResponse
from .openai_compat import OpenAICompatProvider

ENDPOINT = "https://text.pollinations.ai"


class FreeAIProvider(OpenAICompatProvider):
    kind = "free"
    max_request_chars = 15000
    max_wait = 150.0            # longest total time one request may wait for its turn

    def __init__(self, name: str, config: dict[str, Any], api_key: str = "", timeout: float = 90.0):
        super().__init__(name, config, api_key, timeout)
        self.base_url = (self.base_url or ENDPOINT).removesuffix("/openai")

    def _url(self, path: str) -> str:
        return f"{self.base_url}/models" if path.strip("/") == "models" else f"{self.base_url}/openai"

    def available(self) -> bool:
        return True

    def supports_vision(self) -> bool:
        return False

    def _payload(self, model, messages, tools, temperature, max_tokens, stream) -> dict[str, Any]:
        # The anonymous tier has one model and rejects tuning options it does not know.
        payload = super()._payload(model or "openai", messages, tools, temperature, max_tokens, stream)
        payload = {k: payload[k] for k in ("model", "messages", "tools") if k in payload}
        return self._fit(payload)

    def _fit(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Shorten the conversation, oldest first, until it is under the size limit."""
        def size() -> int:
            return len(json.dumps(payload, ensure_ascii=False))

        messages = payload["messages"] = [dict(m) for m in payload["messages"]]
        while size() > self.max_request_chars:
            users = [i for i, m in enumerate(messages) if m["role"] == "user"]
            if len(users) > 1:          # drop everything between the system prompt and the next request
                start = 1 if messages[0]["role"] == "system" else 0
                del messages[start:users[1]]
                continue
            longest = max(messages, key=lambda m: len(m.get("content") or ""))
            text = longest.get("content") or ""
            if len(text) < 400:
                break
            longest["content"] = text[:int(len(text) * 0.7)]
        return payload

    def complete(self, model: str, messages: list[ChatMessage], tools: list[dict] | None = None,
                 temperature: float = 0.6, max_tokens: int = 2048) -> ProviderResponse:
        deadline = time.monotonic() + self.max_wait
        while True:
            try:
                response = super().complete(model, messages, tools, temperature, max_tokens)
            except ProviderError as exc:
                if exc.status not in (402, 429, 503):
                    raise
                found = re.search(r"(?:after|wait) (\d+)\s*s", str(exc))
                wait = float(found.group(1)) + 1 if found else 15.0
                if time.monotonic() + wait > deadline:
                    raise ProviderError(f"Free AI is busy: it allows one reply every 45 seconds. Try again in about {wait:.0f} seconds.",
                                        status=exc.status, retryable=True) from exc
                time.sleep(wait)
                continue
            if not response.content.strip() and not response.tool_calls:
                raise ProviderError(f"{self.label}: empty reply from the free endpoint", retryable=True)
            return response

    def stream(self, model, messages, temperature=0.6, max_tokens=2048):
        yield self.complete(model, messages, None, temperature, max_tokens).content

    def list_models(self) -> list[str]:
        return [self.default_model or "openai"]

    def health(self, model: str | None = None) -> tuple[bool, str]:
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.get(self._url("models"))
            if resp.status_code < 400:
                return True, "Free AI is reachable (no key needed, one reply every 45 seconds)."
            return False, f"Free AI answered HTTP {resp.status_code}."
        except Exception as exc:
            return False, f"Free AI is unreachable: {exc}"
