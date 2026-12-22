"""Tests: AI provider routing, fallback, health checks and OpenAI-compatible HTTP adapter."""

import json

import httpx
import pytest

from app.ai.model_router import ModelRouter, NoProviderError
from app.ai.providers import BaseProvider, ChatMessage, OpenAICompatProvider, ProviderError, ProviderResponse
from app.config.settings import Settings
from app.memory.database import Database

from conftest import FakeRouter  # noqa: F401


class StubProvider(BaseProvider):
    def __init__(self, name, fail=False, retryable=True):
        super().__init__(name, {"label": name, "model": f"{name}-model", "needs_key": False, "base_url": "http://stub"}, "", 5)
        self.fail = fail
        self.retryable = retryable
        self.calls = 0

    def complete(self, model, messages, tools=None, temperature=0.6, max_tokens=2048):
        self.calls += 1
        if self.fail:
            raise ProviderError(f"{self.name} exploded", retryable=self.retryable)
        return ProviderResponse(content=f"answer from {self.name}", provider=self.name, model=model,
                                prompt_tokens=10, completion_tokens=5)

    def stream(self, model, messages, temperature=0.6, max_tokens=2048):
        if self.fail:
            raise ProviderError(f"{self.name} stream exploded")
        yield f"stream from {self.name}"

    def health(self, model=None):
        return (not self.fail), ("ok" if not self.fail else "down")


def make_router(tmp_path, monkeypatch):
    settings = Settings(home=tmp_path)
    db = Database(tmp_path / "router.db")
    router = ModelRouter(settings, db)
    return router, db


def install_stubs(router, stubs):
    """Replace the real HTTP providers with in-process stubs for routing tests."""
    router._providers = dict(stubs)
    router.provider = lambda name: stubs[name]
    router.provider_config = lambda name: {"enabled": True, "model": f"{name}-model", "needs_key": False, "label": name}


def test_no_provider_raises_helpful_error(tmp_path, monkeypatch):
    router, db = make_router(tmp_path, monkeypatch)
    # No keys exist and default providers with needs_key=True are unavailable; local ones are "ready" but
    # simulate none by disabling all providers.
    for name in router._providers:
        router._providers[name].config["enabled"] = False
    router.configured_providers = lambda require_vision=False: []  # type: ignore[method-assign]
    original_resolve = router.resolve

    # resolve() reads settings; disable via settings as well.
    for name in list(settings_providers(router)):
        router.settings.set(f"ai.providers.{name}.enabled", False, save=False)
    router.settings.set("ai.active_provider", "", save=False)
    router.settings.set("ai.fallback_order", [], save=False)
    router.rebuild()
    with pytest.raises(NoProviderError) as info:
        router.resolve("chat")
    assert "Settings" in str(info.value)
    db.close()


def settings_providers(router):
    return (router.settings.get("ai.providers", {}) or {}).keys()


def test_primary_and_fallback(tmp_path, monkeypatch):
    router, db = make_router(tmp_path, monkeypatch)
    primary = StubProvider("primary")
    backup = StubProvider("backup")
    install_stubs(router, {"primary": primary, "backup": backup})
    router.settings.set("ai.active_provider", "primary", save=False)
    router.settings.set("ai.fallback_order", ["primary", "backup"], save=False)

    response = router.complete("chat", [ChatMessage("user", "hi")])
    assert response.provider == "primary" and response.content == "answer from primary"

    primary.fail = True
    response = router.complete("chat", [ChatMessage("user", "hi")])
    assert response.provider == "backup"
    assert primary.calls == 2

    usage = router.usage_summary()
    assert usage["totals"]["calls"] >= 3
    assert usage["totals"]["errors"] >= 1
    db.close()


def test_stream_fallback(tmp_path, monkeypatch):
    router, db = make_router(tmp_path, monkeypatch)
    primary = StubProvider("primary", fail=True)
    backup = StubProvider("backup")
    install_stubs(router, {"primary": primary, "backup": backup})
    router.settings.set("ai.active_provider", "primary", save=False)
    router.settings.set("ai.fallback_order", ["primary", "backup"], save=False)
    chunks = list(router.stream("chat", [ChatMessage("user", "hi")]))
    assert chunks == ["stream from backup"]
    db.close()


def test_openai_compat_parses_tool_calls_and_errors(monkeypatch):
    provider = OpenAICompatProvider("openai", {"label": "OpenAI", "base_url": "https://api.example.test/v1", "model": "m"}, "key")

    class FakeResponse:
        status_code = 200
        text = ""

        def json(self):
            return {
                "choices": [{"message": {"content": None, "tool_calls": [
                    {"id": "call_1", "function": {"name": "open_app", "arguments": json.dumps({"query": "notepad"})}}
                ]}}],
                "usage": {"prompt_tokens": 12, "completion_tokens": 3},
            }

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, url, headers=None, json=None):
            assert url == "https://api.example.test/v1/chat/completions"
            assert headers["Authorization"] == "Bearer key"
            assert json["tools"][0]["function"]["name"] == "open_app"
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    response = provider.complete("m", [ChatMessage("user", "open notepad")], tools=[{"name": "open_app", "description": "x", "parameters": {"type": "object", "properties": {}}}])
    assert response.tool_calls and response.tool_calls[0].name == "open_app"
    assert response.tool_calls[0].arguments == {"query": "notepad"}
    assert response.prompt_tokens == 12


def test_openai_compat_http_error_message(monkeypatch):
    provider = OpenAICompatProvider("openai", {"label": "OpenAI", "base_url": "https://api.example.test/v1", "model": "m"}, "bad-key")

    class FakeResponse:
        status_code = 401
        text = "unauthorized"

        def json(self):
            return {"error": {"message": "Incorrect API key provided"}}

    class FakeClient:
        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def post(self, *a, **k):
            return FakeResponse()

    monkeypatch.setattr(httpx, "Client", FakeClient)
    with pytest.raises(ProviderError) as info:
        provider.complete("m", [ChatMessage("user", "hi")])
    assert "401" in str(info.value) and "Incorrect API key" in str(info.value)


def test_health_check_stub(tmp_path, monkeypatch):
    router, db = make_router(tmp_path, monkeypatch)
    install_stubs(router, {"primary": StubProvider("primary"), "broken": StubProvider("broken", fail=True)})
    ok, message = router.health("primary")
    assert ok and message == "ok"
    ok, message = router.health("broken")
    assert not ok and message == "down"
    db.close()
