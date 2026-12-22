"""Google Gemini (Generative Language API) provider."""
from __future__ import annotations

import json
from typing import Any, Iterator

import httpx

from .base import BaseProvider, ChatMessage, ProviderError, ProviderResponse, ToolCall


def _clean_schema(schema: Any) -> Any:
    """Gemini accepts a subset of JSON schema. Drop unsupported keywords."""
    if isinstance(schema, dict):
        out = {}
        for key, value in schema.items():
            if key in ("additionalProperties", "$schema", "default", "title"):
                continue
            if key == "type" and isinstance(value, (list, tuple)):
                value = next((v for v in value if v != "null"), "string")
            out[key] = _clean_schema(value)
        return out
    if isinstance(schema, list):
        return [_clean_schema(v) for v in schema]
    return schema


class GeminiProvider(BaseProvider):
    kind = "gemini"

    def __init__(self, name: str, config: dict[str, Any], api_key: str = "", timeout: float = 90.0):
        super().__init__(name, config, api_key, timeout)
        self.base_url = str(config.get("base_url", "https://generativelanguage.googleapis.com")).rstrip("/")

    def _convert(self, messages: list[ChatMessage]) -> tuple[dict | None, list[dict]]:
        system_parts: list[str] = []
        contents: list[dict] = []
        tool_names: dict[str, str] = {}
        for m in messages:
            if m.role == "system":
                system_parts.append(m.text())
                continue
            if m.role == "tool":
                name = tool_names.get(m.tool_call_id or "", m.name or "tool")
                contents.append({"role": "user", "parts": [{"functionResponse": {"name": name, "response": {"result": m.text()}}}]})
                continue
            parts: list[dict] = []
            content = m.content
            if isinstance(content, str):
                if content:
                    parts.append({"text": content})
            elif isinstance(content, list):
                for part in content:
                    if not isinstance(part, dict):
                        continue
                    if part.get("type") == "text" and part.get("text"):
                        parts.append({"text": part["text"]})
                    elif part.get("type") == "image_url":
                        url = (part.get("image_url") or {}).get("url", "")
                        if url.startswith("data:"):
                            header, _, data = url.partition(",")
                            mime = header[5:].split(";")[0] or "image/png"
                            parts.append({"inlineData": {"mimeType": mime, "data": data}})
            if m.role == "assistant" and m.tool_calls:
                for tc in m.tool_calls:
                    tool_names[tc["id"]] = tc["name"]
                    parts.append({"functionCall": {"name": tc["name"], "args": tc.get("arguments", {})}})
            contents.append({"role": "model" if m.role == "assistant" else "user", "parts": parts})
        system = {"parts": [{"text": "\n\n".join(system_parts)}]} if system_parts else None
        return system, contents

    def _raise_for(self, resp: httpx.Response) -> None:
        if resp.status_code < 400:
            return
        try:
            detail = resp.json().get("error", {}).get("message", resp.text[:300])
        except Exception:
            detail = resp.text[:300]
        raise ProviderError(f"{self.label} returned HTTP {resp.status_code}: {detail}", status=resp.status_code,
                            retryable=resp.status_code in (429, 500, 502, 503, 504))

    def complete(self, model: str, messages: list[ChatMessage], tools: list[dict] | None = None,
                 temperature: float = 0.6, max_tokens: int = 2048) -> ProviderResponse:
        model_name = model or self.default_model
        system, contents = self._convert(messages)
        payload: dict[str, Any] = {
            "contents": contents,
            "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens},
        }
        if system:
            payload["systemInstruction"] = system
        if tools:
            payload["tools"] = [{"functionDeclarations": [
                {"name": t["name"], "description": t["description"], "parameters": _clean_schema(t.get("parameters", {"type": "object", "properties": {}}))}
                for t in tools
            ]}]
        url = f"{self.base_url}/v1beta/models/{model_name}:generateContent"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                resp = client.post(url, headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"}, json=payload)
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.label}: request timed out", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.label}: cannot connect ({exc})", retryable=True) from exc
        self._raise_for(resp)
        data = resp.json()
        candidates = data.get("candidates") or []
        if not candidates:
            feedback = data.get("promptFeedback") or {}
            raise ProviderError(f"{self.label}: no answer returned ({feedback.get('blockReason', 'unknown reason')})")
        parts = (candidates[0].get("content") or {}).get("parts") or []
        text_parts: list[str] = []
        calls: list[ToolCall] = []
        for part in parts:
            if "text" in part:
                text_parts.append(part["text"])
            elif "functionCall" in part:
                fc = part["functionCall"]
                calls.append(ToolCall(id=f"call_{len(calls)}_{fc.get('name', '')}", name=fc.get("name", ""), arguments=fc.get("args") or {}))
        usage = data.get("usageMetadata") or {}
        return ProviderResponse("".join(text_parts), calls, int(usage.get("promptTokenCount") or 0),
                                int(usage.get("candidatesTokenCount") or 0), self.name, model_name, data)

    def stream(self, model: str, messages: list[ChatMessage], temperature: float = 0.6,
               max_tokens: int = 2048) -> Iterator[str]:
        model_name = model or self.default_model
        system, contents = self._convert(messages)
        payload: dict[str, Any] = {"contents": contents, "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens}}
        if system:
            payload["systemInstruction"] = system
        url = f"{self.base_url}/v1beta/models/{model_name}:streamGenerateContent?alt=sse"
        try:
            with httpx.Client(timeout=httpx.Timeout(self.timeout, connect=15.0)) as client:
                with client.stream("POST", url, headers={"x-goog-api-key": self.api_key, "Content-Type": "application/json"}, json=payload) as resp:
                    if resp.status_code >= 400:
                        resp.read()
                        self._raise_for(resp)
                    for line in resp.iter_lines():
                        line = line.strip()
                        if not line.startswith("data:"):
                            continue
                        try:
                            chunk = json.loads(line[5:].strip())
                        except json.JSONDecodeError:
                            continue
                        for cand in chunk.get("candidates") or []:
                            for part in (cand.get("content") or {}).get("parts") or []:
                                if part.get("text"):
                                    yield part["text"]
        except httpx.TimeoutException as exc:
            raise ProviderError(f"{self.label}: stream timed out", retryable=True) from exc
        except httpx.HTTPError as exc:
            raise ProviderError(f"{self.label}: cannot connect ({exc})", retryable=True) from exc

    def list_models(self) -> list[str]:
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.get(f"{self.base_url}/v1beta/models", headers={"x-goog-api-key": self.api_key})
            if resp.status_code >= 400:
                return []
            return sorted(m.get("name", "").split("/")[-1] for m in resp.json().get("models", []) if "generateContent" in (m.get("supportedGenerationMethods") or []))
        except Exception:
            return []

    def health(self, model: str | None = None) -> tuple[bool, str]:
        if not self.api_key:
            return False, "No API key set."
        try:
            with httpx.Client(timeout=10.0) as client:
                resp = client.get(f"{self.base_url}/v1beta/models", headers={"x-goog-api-key": self.api_key})
            if resp.status_code >= 400:
                self._raise_for(resp)
            return True, f"Connected. {len(resp.json().get('models', []))} models available."
        except ProviderError as exc:
            return False, str(exc)
        except Exception as exc:
            return False, f"Connection failed: {exc}"
