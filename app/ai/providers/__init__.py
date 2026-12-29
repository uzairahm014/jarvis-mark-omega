from .anthropic import AnthropicProvider
from .base import BaseProvider, ChatMessage, ProviderError, ProviderResponse, ToolCall
from .free import FreeAIProvider
from .gemini import GeminiProvider
from .openai_compat import OpenAICompatProvider


def build_provider(name: str, config: dict, api_key: str = "", timeout: float = 90.0) -> BaseProvider:
    kind = config.get("kind", "openai_compat")
    if kind == "anthropic":
        return AnthropicProvider(name, config, api_key, timeout)
    if kind == "gemini":
        return GeminiProvider(name, config, api_key, timeout)
    if kind == "free":
        return FreeAIProvider(name, config, api_key, timeout)
    return OpenAICompatProvider(name, config, api_key, timeout)


__all__ = ["BaseProvider", "ChatMessage", "ProviderError", "ProviderResponse", "ToolCall",
           "AnthropicProvider", "FreeAIProvider", "GeminiProvider", "OpenAICompatProvider", "build_provider"]
