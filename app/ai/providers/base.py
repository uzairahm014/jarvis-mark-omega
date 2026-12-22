"""Common provider types."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterator


class ProviderError(Exception):
    """Raised when a provider call fails. Message is always human readable."""

    def __init__(self, message: str, status: int | None = None, retryable: bool = False):
        super().__init__(message)
        self.status = status
        self.retryable = retryable


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict[str, Any]


@dataclass
class ChatMessage:
    role: str                      # system | user | assistant | tool
    content: Any = ""              # str, or list of {"type":"text","text":...} / {"type":"image_url",...}
    tool_calls: list[dict] | None = None   # [{"id","name","arguments"}] (arguments = dict)
    tool_call_id: str | None = None
    name: str | None = None

    def text(self) -> str:
        if isinstance(self.content, str):
            return self.content
        if isinstance(self.content, list):
            return "\n".join(p.get("text", "") for p in self.content if isinstance(p, dict) and p.get("type") == "text")
        return str(self.content or "")

    def images(self) -> list[str]:
        """Return data URLs of attached images."""
        out: list[str] = []
        if isinstance(self.content, list):
            for part in self.content:
                if isinstance(part, dict) and part.get("type") == "image_url":
                    url = part.get("image_url", {})
                    if isinstance(url, dict) and url.get("url"):
                        out.append(url["url"])
        return out


@dataclass
class ProviderResponse:
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    prompt_tokens: int = 0
    completion_tokens: int = 0
    provider: str = ""
    model: str = ""
    raw: Any = None


def openai_messages(messages: list[ChatMessage]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for m in messages:
        if m.role == "tool":
            out.append({"role": "tool", "tool_call_id": m.tool_call_id or "call", "content": m.text()})
        elif m.role == "assistant" and m.tool_calls:
            out.append({
                "role": "assistant",
                "content": m.text() or None,
                "tool_calls": [
                    {"id": tc["id"], "type": "function",
                     "function": {"name": tc["name"], "arguments": _json_args(tc.get("arguments", {}))}}
                    for tc in m.tool_calls
                ],
            })
        else:
            out.append({"role": m.role, "content": m.content})
    return out


def _json_args(args: Any) -> str:
    import json
    if isinstance(args, str):
        return args
    return json.dumps(args, default=str)


class BaseProvider:
    kind = "base"

    def __init__(self, name: str, config: dict[str, Any], api_key: str = "", timeout: float = 90.0):
        self.name = name
        self.config = dict(config)
        self.api_key = api_key
        self.timeout = float(timeout or 90.0)

    @property
    def label(self) -> str:
        return self.config.get("label", self.name)

    @property
    def default_model(self) -> str:
        return self.config.get("model", "")

    @property
    def vision_model(self) -> str:
        return self.config.get("vision_model", "") or self.config.get("model", "")

    @property
    def needs_key(self) -> bool:
        return bool(self.config.get("needs_key", True))

    def available(self) -> bool:
        return (not self.needs_key) or bool(self.api_key)

    def complete(self, model: str, messages: list[ChatMessage], tools: list[dict] | None = None,
                 temperature: float = 0.6, max_tokens: int = 2048) -> ProviderResponse:
        raise NotImplementedError

    def stream(self, model: str, messages: list[ChatMessage], temperature: float = 0.6,
               max_tokens: int = 2048) -> Iterator[str]:
        response = self.complete(model, messages, None, temperature, max_tokens)
        if response.content:
            yield response.content

    def list_models(self) -> list[str]:
        return []

    def health(self, model: str | None = None) -> tuple[bool, str]:
        raise NotImplementedError

    def supports_vision(self) -> bool:
        return bool(self.vision_model)
