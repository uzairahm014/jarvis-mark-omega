"""OpenAI-compatible provider: OpenAI, OpenRouter, Groq, DeepSeek, Ollama, LM Studio, llama.cpp."""
from __future__ import annotations

import json
import time
from typing import Any, Iterator

import httpx

from .base import BaseProvider, ChatMessage, ProviderError, ProviderResponse, ToolCall, openai_messages


class OpenAICompatProvider(BaseProvider):
    kind = "openai_compat"

    def __init__(self, name: str, config: dict[str, Any], api_key: str = "", timeout: float = 90.0):
        super().__init__(name, config, api_key, timeout)
        self.base_url = str(config.get("base_url", "")).rstrip("/")
        self._probed_at = float("-inf")
        self._local_models: list[str] = []

    @property
    def is_local(self) -> bool:
        return not self.needs_key and any(h in self.base_url for h in ("127.0.0.1", "localhost"))

    def available(self) -> bool:
        """A local server is ready only when it answers with a model list (checked every 20 seconds)."""
        if not self.is_local:
            return super().available()
        if time.monotonic() - self._probed_at > 20:
            self._probed_at = time.monotonic()
            try:
                resp = httpx.get(self._url("/models"), timeout=httpx.Timeout(1.5, connect=0.25))
                self._local_models = [str(m["id"]) for m in resp.json().get("data", [])] if resp.status_code == 200 else []
            except Exception:
                self._local_models = []
        return bool(self._local_models)

    def _installed(self, model: str) -> str:
        """The wanted model, or the best tool-calling one that is installed."""
        have = self._local_models
        if not have or model in have or f"{model}:latest" in have:
            return model
        for family in ("gpt-oss", "qwen3", "qwen", "llama3", "mistral"):
            for name in have:
                if family in name.lower():
                    return name
        return have[0]

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if self.name == "openrouter":
            headers["HTTP-Referer"] = "http://localhost/jarvis-mark-omega"
            headers["X-Title"] = "JARVIS MARK OMEGA"
        return headers

    def _url(self, path: str) -> str:
        return f"{self.base_url}/{path.lstrip('/')}"

    @staticmethod
    def _raise_for(response: httpx.Response, label: str) -> None:
        if response.status_code < 400:
            return
        detail = ""
        try:
            body = response.json()
            err = body.get("error", body)
            detail = err.get("message", str(err)) if isinstance(err, dict) else str(err)
        except Exception:
            detail = response.text[:300]
        raise ProviderError(
            f"{label} returned HTTP {response.status_code}: {detail}",
            status=response.status_code,
            retryable=response.status_code in (408, 409, 429, 500, 502, 503, 504),
        )

    def _payload(self, model: str, messages: list[ChatMessage], tools: list[dict] | None,
                 temperature: float, max_tokens: int, stream: bool) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "model": self._installed(model or self.default_model),
            "messages": openai_messages(messages),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "stream": stream,
        }
        if tools:
            payload["tools"] = [
                {"type": "function",
                 "function": {"name": t["name"], "description": t["description"], "parameters": t.get("parameters", {"type": "object", "properties": {}})}}
                for t in tools
            ]
            payload["tool_choice"] = "auto"
        return payload

    def complete(self, model: str, messages: list[ChatMessage], tools: list[dict] | None = None,
                 temperature: float = 0.6, max_tokens: int = 2048) -> ProviderResponse:
        payload = self._payload(model, messages, tools, temperature, max_tokens, False)
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(self._url("/chat/completions"), headers=self._headers(), json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.label}: request timed out after {self.timeout:.0f}s", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.label}: cannot connect ({exc}). Is the endpoint running?", retryable=True) from exc
        self._raise_for(resp, self.label)
        try:
            data = resp.json()
            choice = data["choices"][0]
            message = choice.get("message", {})
        except Exception as exc:
            raise ProviderError(f"{self.label}: unexpected response format") from exc
        calls: list[ToolCall] = []
        for raw in message.get("tool_calls") or []:
            fn = raw.get("function", {})
            args = fn.get("arguments", "{}")
            if isinstance(args, str):
                try:
                    args = json.loads(args or "{}")
                except json.JSONDecodeError:
                    args = {"_raw": args}
            calls.append(ToolCall(id=raw.get("id") or f"call_{len(calls)}", name=fn.get("name", ""), arguments=args if isinstance(args, dict) else {}))
        usage = data.get("usage") or {}
        return ProviderResponse(
            content=message.get("content") or "",
            tool_calls=calls,
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            provider=self.name,
            model=payload["model"],
            raw=data,
        )

    def stream(self, model: str, messages: list[ChatMessage], temperature: float = 0.6,
               max_tokens: int = 2048) -> Iterator[str]:
        payload = self._payload(model, messages, None, temperature, max_tokens, True)
        payload["stream_options"] = {"include_usage": True}
        try:
            with httpx.Client(timeout=httpx.Timeout(self.timeout, connect=15.0)) as client:
                with client.stream("POST", self._url("/chat/completions"), headers=self._headers(), json=payload) as resp:
                    if resp.status_code >= 400:
                        resp.read()
                        self._raise_for(resp, self.label)
                    for line in resp.iter_lines():
                        if not line:
                            continue
                        line = line.strip()
                        if line.startswith("data:"):
                            line = line[5:].strip()
                        if line == "[DONE]":
                            break
                        try:
                            chunk = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        if chunk.get("error"):
                            err = chunk["error"]
                            raise ProviderError(f"{self.label}: {err.get('message', err) if isinstance(err, dict) else err}", retryable=True)
                        for choice in chunk.get("choices") or []:
                            delta = choice.get("delta") or {}
                            text = delta.get("content")
                            if text:
                                yield text
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.label}: stream timed out", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.label}: cannot connect ({exc})", retryable=True) from exc

    def list_models(self) -> list[str]:
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.get(self._url("/models"), headers=self._headers())
            if resp.status_code >= 400:
                return []
            data = resp.json().get("data", [])
            return sorted(str(m.get("id")) for m in data if isinstance(m, dict) and m.get("id"))
        except Exception:
            return []

    def health(self, model: str | None = None) -> tuple[bool, str]:
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.get(self._url("/models"), headers=self._headers())
            if resp.status_code >= 400:
                self._raise_for(resp, self.label)
            models = [m.get("id") for m in resp.json().get("data", []) if isinstance(m, dict)]
            target = model or self.default_model
            if models and target and target not in models and self.name in ("openai", "ollama"):
                return True, f"Connected. Note: model '{target}' is not listed. Available: {', '.join(models[:6])}"
            return True, f"Connected. {len(models)} models available."
        except ProviderError as exc:
            return False, str(exc)
        except Exception as exc:
            return False, f"Connection failed: {exc}"
