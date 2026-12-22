"""Anthropic Messages API provider."""
from __future__ import annotations

import json
from typing import Any, Iterator

import httpx

from .base import BaseProvider, ChatMessage, ProviderError, ProviderResponse, ToolCall


class AnthropicProvider(BaseProvider):
    kind = "anthropic"

    def __init__(self, name: str, config: dict[str, Any], api_key: str = "", timeout: float = 90.0):
        super().__init__(name, config, api_key, timeout)
        self.base_url = str(config.get("base_url", "https://api.anthropic.com")).rstrip("/")

    def _headers(self) -> dict[str, str]:
        return {
            "x-api-key": self.api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json",
        }

    @staticmethod
    def _content_blocks(content: Any) -> list[dict]:
        if isinstance(content, str):
            return [{"type": "text", "text": content}] if content else []
        blocks: list[dict] = []
        if isinstance(content, list):
            for part in content:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "text":
                    blocks.append({"type": "text", "text": part.get("text", "")})
                elif part.get("type") == "image_url":
                    url = (part.get("image_url") or {}).get("url", "")
                    if url.startswith("data:"):
                        header, _, data = url.partition(",")
                        mime = header[5:].split(";")[0] or "image/png"
                        blocks.append({"type": "image", "source": {"type": "base64", "media_type": mime, "data": data}})
        return blocks

    def _convert(self, messages: list[ChatMessage]) -> tuple[str, list[dict]]:
        system_parts: list[str] = []
        out: list[dict] = []
        for m in messages:
            if m.role == "system":
                system_parts.append(m.text())
            elif m.role == "tool":
                out.append({"role": "user", "content": [{"type": "tool_result", "tool_use_id": m.tool_call_id or "call", "content": m.text()}]})
            elif m.role == "assistant" and m.tool_calls:
                blocks = self._content_blocks(m.content)
                for tc in m.tool_calls:
                    blocks.append({"type": "tool_use", "id": tc["id"], "name": tc["name"], "input": tc.get("arguments", {})})
                out.append({"role": "assistant", "content": blocks})
            else:
                out.append({"role": "assistant" if m.role == "assistant" else "user", "content": self._content_blocks(m.content)})
        return "\n\n".join(p for p in system_parts if p), out

    def _raise_for(self, resp: httpx.Response) -> None:
        if resp.status_code < 400:
            return
        try:
            detail = resp.json().get("error", {}).get("message", resp.text[:300])
        except Exception:
            detail = resp.text[:300]
        raise ProviderError(f"{self.label} returned HTTP {resp.status_code}: {detail}", status=resp.status_code,
                            retryable=resp.status_code in (429, 500, 502, 503, 529))

    def complete(self, model: str, messages: list[ChatMessage], tools: list[dict] | None = None,
                 temperature: float = 0.6, max_tokens: int = 2048) -> ProviderResponse:
        system, converted = self._convert(messages)
        payload: dict[str, Any] = {
            "model": model or self.default_model,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "messages": converted,
        }
        if system:
            payload["system"] = system
        if tools:
            payload["tools"] = [
                {"name": t["name"], "description": t["description"], "input_schema": t.get("parameters", {"type": "object", "properties": {}})}
                for t in tools
            ]
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(f"{self.base_url}/v1/messages", headers=self._headers(), json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.label}: request timed out", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.label}: cannot connect ({exc})", retryable=True) from exc
        self._raise_for(resp)
        data = resp.json()
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        for block in data.get("content", []):
            if block.get("type") == "text":
                text_parts.append(block.get("text", ""))
            elif block.get("type") == "tool_use":
                calls.append(ToolCall(id=block.get("id", f"call_{len(calls)}"), name=block.get("name", ""), arguments=block.get("input") or {}))
        usage = data.get("usage") or {}
        return ProviderResponse("".join(text_parts), calls, int(usage.get("input_tokens") or 0),
                                int(usage.get("output_tokens") or 0), self.name, payload["model"], data)

    def stream(self, model: str, messages: list[ChatMessage], temperature: float = 0.6,
               max_tokens: int = 2048) -> Iterator[str]:
        system, converted = self._convert(messages)
        payload: dict[str, Any] = {"model": model or self.default_model, "max_tokens": max_tokens,
                                   "temperature": temperature, "messages": converted, "stream": True}
        if system:
            payload["system"] = system
        try:
            with httpx.Client(timeout=httpx.Timeout(self.timeout, connect=15.0)) as client:
                with client.stream("POST", f"{self.base_url}/v1/messages", headers=self._headers(), json=payload) as resp:
                    if resp.status_code >= 400:
                        resp.read()
                        self._raise_for(resp)
                    for line in resp.iter_lines():
                        line = line.strip()
                        if not line.startswith("data:"):
                            continue
                        try:
                            event = json.loads(line[5:].strip())
                        except json.JSONDecodeError:
                            continue
                        if event.get("type") == "content_block_delta":
                            text = (event.get("delta") or {}).get("text")
                            if text:
                                yield text
                        elif event.get("type") == "error":
                            raise ProviderError(f"{self.label}: {event.get('error', {}).get('message', 'stream error')}", retryable=True)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.label}: stream timed out", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.label}: cannot connect ({exc})", retryable=True) from exc

    def health(self, model: str | None = None) -> tuple[bool, str]:
        if not self.api_key:
            return False, "No API key set."
        try:
            payload = {"model": model or self.default_model, "max_tokens": 1, "messages": [{"role": "user", "content": "ping"}]}
            with httpx.Client(timeout=15.0) as client:
                resp = client.post(f"{self.base_url}/v1/messages", headers=self._headers(), json=payload)
            if resp.status_code >= 400:
                self._raise_for(resp)
            return True, "Connected and key accepted."
        except ProviderError as exc:
            return False, str(exc)
        except Exception as exc:
            return False, f"Connection failed: {exc}"
