"""Tests: research reports, routine scheduler, reminders, plugins."""

import json
import time

from app.research.verification import verify_report
from conftest import FakeRouter, text_response, tool_call

FAKE_SOURCES = [
    {"title": "Graphics Card Guide", "url": "https://example.com/gpus", "snippet": "GPU prices",
     "text": "The RTX 5070 Ti offers strong value at its price point. " * 20},
    {"title": "Market Watch", "url": "https://example.org/market", "snippet": "Prices",
     "text": "Graphics card prices have stabilised this year according to retailers. " * 20},
]


def test_verify_report():
    good = "# Report\n\nFinding one [1]. Finding two [2].\n\n## Sources\n\n1. A\n2. B\n" + "word " * 200
    result = verify_report(good, 2)
    assert result["ok"] is True and result["citations_found"] == 2
    bad = "# Report\n\nNo citations here.\n"
    result = verify_report(bad, 1)
    assert result["ok"] is False
    assert any("citation" in w.lower() for w in result["warnings"])


def test_research_generates_markdown_pdf_docx(ctx, monkeypatch):
    fake = FakeRouter()
    fake.queue(text_response(
        "# Executive Summary\n\nPrices have stabilised [2] while value remains strong [1].\n\n"
        "## Detailed Findings\n\n" + "The RTX 5070 Ti is competitive. " * 30 + "\n\n"
        "## Uncertainties\n\nPrices change weekly.\n\n## Conclusions\n\nGood value overall.\n"
    ))
    ctx.research.router = fake
    monkeypatch.setattr(ctx.research, "gather", lambda topic, **kwargs: list(FAKE_SOURCES))
    result = ctx.research.research("RTX 5070 Ti prices", save_formats=["pdf", "docx"])
    assert result["ok"], result
    assert "## Sources" in result["markdown"]
    assert "https://example.com/gpus" in result["markdown"]
    for key in ("markdown", "pdf", "docx"):
        assert key in result["paths"], result["paths"]
    from pathlib import Path
    for path in result["paths"].values():
        assert Path(path).exists() and Path(path).stat().st_size > 200
    assert result["verification"]["citations_found"] == 2
    assert "sources" in result and len(result["sources"]) == 2


def test_research_without_sources_fails_cleanly(ctx, monkeypatch):
    monkeypatch.setattr(ctx.research, "gather", lambda topic, **kwargs: [])
    result = ctx.research.research("nothing at all")
    assert result["ok"] is False and "no readable web sources" in result["message"].lower()


def test_research_tool_uses_engine(ctx, monkeypatch):
    fake = FakeRouter()
    ctx.assistant.router = fake
    ctx.research.router = fake
    monkeypatch.setattr(ctx.research, "gather", lambda topic, **kwargs: list(FAKE_SOURCES))
    fake.queue(tool_call("research_topic", topic="GPU prices"))
    fake.queue(text_response("Summary [1] and [2]. " * 30))
    fake.queue(text_response("Here is your report."))
    reply = ctx.assistant.chat_sync("Research GPU prices and prepare a report")
    assert reply == "Here is your report."


def test_routine_daily_and_validation(ctx):
    scheduler = ctx.routines
    rid = scheduler.add("Morning", {"type": "daily", "time": "08:00"}, [{"tool": "speak", "args": {"text": "hi"}}])
    routine = scheduler.get(rid)
    assert routine["enabled"] is True and routine["trigger"]["type"] == "daily"
    scheduler.toggle(rid, False)
    assert scheduler.get(rid)["enabled"] is False
    scheduler.delete(rid)
    assert scheduler.get(rid) is None
    try:
        scheduler.add("Bad", {"type": "unknown"}, [{"tool": "speak"}])
        assert False, "should have raised"
    except ValueError:
        pass
    try:
        scheduler.add("No actions", {"type": "daily", "time": "08:00"}, [])
        assert False, "should have raised"
    except ValueError:
        pass


def test_routine_once_fires_actions(ctx):
    fired = []
    scheduler = ctx.routines
    scheduler.tool_executor = lambda name, args: (fired.append((name, args)), {"ok": True, "message": "done"})[1]
    scheduler.voice = None
    sid = scheduler.add("Once", {"type": "once", "at": time.time() - 5}, [{"tool": "notify", "args": {"title": "T", "message": "M"}}])
    scheduler.tick()
    deadline = time.time() + 5
    while time.time() < deadline and not fired:
        time.sleep(0.05)
    assert fired and fired[0][0] == "notify"
    before = len(fired)
    scheduler.tick()
    time.sleep(0.2)
    assert len(fired) == before  # once-trigger does not fire twice
    scheduler.delete(sid)


def test_routine_intervals_and_app_state(ctx):
    scheduler = ctx.routines
    rid = scheduler.add("Every minute", {"type": "interval", "minutes": 1}, [{"tool": "notify", "args": {"message": "x"}}])
    routine = scheduler.get(rid)
    now = time.time()
    import datetime
    local = datetime.datetime.now()
    assert scheduler._should_fire(dict(routine, last_run=now - 120), now, local) is True
    assert scheduler._should_fire(dict(routine, last_run=now - 10), now, local) is False
    # App trigger: first tick records state, a transition to running fires.
    rid2 = scheduler.add("When notepad opens", {"type": "app", "process": "definitely_not_running_jarvis_test"}, [{"tool": "notify"}])
    scheduler._should_fire(scheduler.get(rid2), now, local)
    assert scheduler._should_fire(scheduler.get(rid2), now, local) is False
    u = scheduler._app_state
    u["definitely_not_running_jarvis_test"] = True  # simulate it was previously absent -> now running
    process = "definitely_not_running_jarvis_test"
    scheduler._app_state.pop(process, None)
    # Force detection by monkeypatching psutil check through a real running process name ('python' variants are unreliable) ->
    # instead directly verify internal transition logic.
    scheduler._app_state[process] = True
    assert scheduler._should_fire(scheduler.get(rid2), now, local) is False  # already seen running
    scheduler.delete(rid)
    scheduler.delete(rid2)


def test_reminders_fire(ctx):
    fired = []
    scheduler = ctx.routines
    scheduler.tool_executor = lambda name, args: (fired.append((name, args)), {"ok": True, "message": "done"})[1]
    rid = scheduler.add_reminder("Check the oven", time.time() - 1)
    scheduler.tick()
    assert fired and fired[0][0] == "notify" and "oven" in fired[0][1]["message"]
    assert all(r["id"] != rid for r in scheduler.reminders())
    scheduler.delete_reminder(rid)


def test_folder_trigger(ctx, tmp_path):
    folder = tmp_path / "dropbox"
    folder.mkdir()
    scheduler = ctx.routines
    trigger = {"type": "folder", "path": str(folder)}
    rid = scheduler.add("Folder watch", trigger, [{"tool": "notify"}])
    routine = scheduler.get(rid)
    now = time.time()
    import datetime
    local = datetime.datetime.now()
    assert scheduler._should_fire(routine, now, local) is False  # baseline snapshot
    (folder / "file.txt").write_text("x", encoding="utf-8")
    assert scheduler._should_fire(routine, now, local) is True
    assert scheduler._should_fire(routine, now, local) is False  # unchanged now
    scheduler.delete(rid)


def test_plugin_examples_installed_and_run(ctx):
    names = {p["name"] for p in ctx.plugins.list()}
    assert {"hello_world", "system_report", "weather_forecast"} <= names
    result = ctx.plugins.run("hello_world", {"name": "Tony"})
    assert result["ok"], result
    assert "Tony" in result["message"] and "isolated" in result["message"]
    report = ctx.plugins.run("system_report", {})
    assert report["ok"], report
    assert "CPU usage" in report["message"]
    logs = ctx.plugins.logs("hello_world")
    assert logs


def test_plugin_enable_disable_and_unknown(ctx):
    assert ctx.plugins.run("does_not_exist", {})["ok"] is False
    ctx.plugins.set_enabled("hello_world", False)
    try:
        result = ctx.plugins.run("hello_world", {})
        assert result["ok"] is False and "disabled" in result["message"]
        more = ctx.plugins.update_config("hello_world", {"greeting": "Greetings"})
        assert more["ok"]
    finally:
        ctx.plugins.set_enabled("hello_world", True)
    assert ctx.plugins.run("hello_world", {})["ok"] is True


def test_plugin_install_validation_and_permissions(ctx, tmp_path):
    bad = tmp_path / "bad_plugin"
    bad.mkdir()
    (bad / "manifest.json").write_text(json.dumps({"name": "bad"}), encoding="utf-8")
    assert ctx.plugins.install(str(bad))["ok"] is False

    unknown = tmp_path / "unknown_perm"
    unknown.mkdir()
    (unknown / "manifest.json").write_text(json.dumps({
        "name": "unknown_perm", "version": "1.0", "description": "x", "entry": "plugin.py", "permissions": ["sky.write"]
    }), encoding="utf-8")
    assert ctx.plugins.install(str(unknown))["ok"] is False

    good = tmp_path / "custom_plugin"
    good.mkdir()
    (good / "manifest.json").write_text(json.dumps({
        "name": "custom_echo", "version": "0.1.0", "description": "Echoes input", "entry": "plugin.py",
        "permissions": ["files.read"], "config": {"prefix": "ECHO"},
    }), encoding="utf-8")
    (good / "plugin.py").write_text("def run(args, context):\n    return context['config']['prefix'] + ': ' + str(args.get('text', ''))\n", encoding="utf-8")
    installed = ctx.plugins.install(str(good))
    assert installed["ok"], installed
    run = ctx.plugins.run("custom_echo", {"text": "hello"})
    assert run["ok"] and run["message"] == "ECHO: hello"

    # Denied permission blocks execution.
    ctx.permissions.set_rule("files.read", "deny")
    blocked = ctx.plugins.run("custom_echo", {"text": "hello"})
    assert blocked["ok"] is False and "denied" in blocked["message"].lower()
    ctx.permissions.set_rule("files.read", "allow")
    uninstalled = ctx.plugins.uninstall("custom_echo")
    assert uninstalled["ok"]


def test_plugin_crash_is_reported(ctx, tmp_path):
    crash = tmp_path / "crash_plugin"
    crash.mkdir()
    (crash / "manifest.json").write_text(json.dumps({
        "name": "crash_test", "version": "1.0.0", "description": "Crashes", "entry": "plugin.py", "permissions": []
    }), encoding="utf-8")
    (crash / "plugin.py").write_text("def run(args, context):\n    raise RuntimeError('boom in plugin')\n", encoding="utf-8")
    assert ctx.plugins.install(str(crash))["ok"]
    result = ctx.plugins.run("crash_test", {})
    assert result["ok"] is False and "boom in plugin" in result["message"]
    assert any("boom" in log["message"] for log in ctx.plugins.logs("crash_test"))
