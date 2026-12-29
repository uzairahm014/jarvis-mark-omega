"""Free AI fallback that needs no account and no API key.

Uses the public text endpoint of Pollinations (https://text.pollinations.ai): a plain GET
returns the model's answer as text. The free tier allows about one answer every 45 seconds
per network. It is a general chat model (it does not call tools), so JARVIS uses it as the
last fallback when no other provider is configured or reachable.
"""
from __future__ import annotations

import re
import time
import urllib.parse
from typing import Iterator

import httpx

from .base import BaseProvider, ChatMessage, ProviderError, ProviderResponse

ENDPOINT = "https://text.pollinations.ai"


class FreeAIProvider(BaseProvider):
    kind = "free"

    @property
    def base_url(self) -> str:
        return str(self.config.get("base_url") or ENDPOINT).rstrip("/")

    def _prompt(self, messages: list[ChatMessage]) -> tuple[str, str]:
        system = "\n".join(m.text() for m in messages if m.role == "system" and m.text()).strip()
        if not system:
            system = "You are JARVIS, a helpful British AI butler. Answer briefly and accurately."
        dialog: list[str] = []
        for m in messages:
            if m.role == "system":
                continue
            if m.role == "tool":
                dialog.append("Tool result: " + m.text()[:800])
            elif m.role == "assistant":
                dialog.append("Jarvis: " + m.text())
            else:
                dialog.append("User: " + m.text())
        history = "\n".join(dialog[-10:]) or "Hello"
        return system[:1500], history[-4000:]

    @staticmethod
    def _raised(resp: httpx.Response, text: str) -> ProviderError:
        if resp.status_code in (402, 429):
            wait = str(resp.headers.get("Retry-After", "")).strip()
            found = re.search(r"wait (\d+) seconds?", text)
            if found:
                wait = found.group(1)
            extra = f" Try again in about {wait} seconds." if wait else ""
            return ProviderError(
                "Free AI is cooling down: the public free service allows one answer about every 45 seconds." + extra,
                status=resp.status_code, retryable=True,
            )
        detail = " ".join((text or "").split())[:200]
        return ProviderError(f"Free AI returned HTTP {resp.status_code}: {detail}", status=resp.status_code,
                             retryable=resp.status_code >= 500 or resp.status_code == 408)

    def complete(self, model: str, messages: list[ChatMessage], tools: list[dict] | None = None,
                 temperature: float = 0.6, max_tokens: int = 2048) -> ProviderResponse:
        system, convo = self._prompt(messages)
        use_model = model or self.default_model or "openai"
        url = f"{self.base_url}/{urllib.parse.quote(convo, safe='')}"
        params = {"model": use_model, "system": system}
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.get(url, params=params, headers={"Accept": "text/plain", "User-Agent": "JARVIS MARK OMEGA"})
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.label}: request timed out after {self.timeout:.0f}s", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.label}: cannot connect ({exc})", retryable=True) from exc
        text = resp.text or ""
        if resp.status_code >= 400:
            raise self._raised(resp, text)
        content = text.strip()
        low = content.lower()
        if not content or low.startswith("<!doctype") or low.startswith("<html"):
            raise ProviderError(f"{self.label}: unexpected response from the free endpoint", retryable=True)
        return ProviderResponse(
            content=content,
            prompt_tokens=max(1, (len(system) + len(convo)) // 4),
            completion_tokens=max(1, len(content) // 4),
            provider=self.name,
            model=use_model,
            raw={"status": resp.status_code},
        )

    def stream(self, model: str, messages: list[ChatMessage], temperature: float = 0.6,
               max_tokens: int = 2048) -> Iterator[str]:
        response = self.complete(model, messages, None, temperature, max_tokens)
        if response.content:
            yield response.content

    def list_models(self) -> list[str]:
        return [self.default_model or "openai"]

    def health(self, model: str | None = None) -> tuple[bool, str]:
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.get(self.base_url + "/", headers={"User-Agent": "JARVIS MARK OMEGA"})
            if resp.status_code < 500:
                return True, "Free AI endpoint is reachable (public, no key; about one answer every 45 seconds)."
            return False, f"Free AI endpoint answered HTTP {resp.status_code}."
        except Exception as exc:
            return False, f"Free AI endpoint unreachable: {exc}"
