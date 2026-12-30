"""Shared test fixtures."""
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ai.providers import ProviderError, ProviderResponse, ToolCall  # noqa: E402
from app.bootstrap import JarvisContext  # noqa: E402
from app.config.settings import Settings  # noqa: E402


class FakeRouter:
    """Scripted router used to test assistant/agent logic without network calls."""

    def __init__(self, responses=None, delay: float = 0.0):
        self.responses = list(responses or [])
        self.calls = []
        self.delay = delay

    def queue(self, *responses):
        self.responses.extend(responses)

    def complete(self, role, messages, tools=None, temperature=None, max_tokens=None,
                 require_vision=False, allow_fallback=True):
        self.calls.append({"role": role, "messages": list(messages), "tools": tools})
        if self.delay:
            time.sleep(self.delay)
        if not self.responses:
            raise ProviderError("FakeRouter: no scripted response left")
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        if isinstance(response, str):
            return ProviderResponse(content=response, provider="fake", model="fake-1")
        return response

    def stream(self, role, messages, temperature=None, max_tokens=None, require_vision=False):
        for chunk in ("Hello ", "from ", "the ", "fake stream."):
            yield chunk

    def status(self):
        return {"ready": ["fake"], "active": "fake", "model": "fake-1"}

    def health(self, name):
        return True, "ok"

    def list_models(self, name):
        return ["fake-1"]

    def usage_summary(self):
        return {"totals": {}, "by_provider": [], "recent": []}


def tool_call(name, /, **arguments):
    return ProviderResponse(content="", tool_calls=[ToolCall(id=f"call_{name}", name=name, arguments=arguments)],
                             provider="fake", model="fake-1")


def text_response(content):
    return ProviderResponse(content=content, provider="fake", model="fake-1")


@pytest.fixture()
def ctx(tmp_path):
    settings = Settings(home=tmp_path / "home")
    # Auto-approve everything for deterministic tests, except where a test overrides it.
    rules = dict(settings.get("permissions.rules", {}) or {})
    for permission in list(rules.keys()):
        rules[permission] = "allow"
    settings.set("permissions.rules", rules, save=False)
    settings.set("app.desktop_notifications", False, save=False)
    settings.save()
    context = JarvisContext(settings)
    yield context
    try:
        context.shutdown()
    except Exception:
        pass


@pytest.fixture()
def router():
    return FakeRouter()
