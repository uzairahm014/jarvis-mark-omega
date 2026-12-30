"""Watching programs, browser history, approvals from the phone, phone linking and the on-device agent."""
import json
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core import autonomy
from app.core.permissions import PermissionDenied
from app.core.tools import run_tool_loop, select_tools
from app.ai.providers import ChatMessage
from conftest import FakeRouter, tool_call

ROOT = Path(__file__).resolve().parents[1]


def _pair(ctx):
    client = TestClient(ctx.remote.app)
    token = client.post("/api/pair", json={"code": ctx.remote.pairing_code, "name": "iPhone"}).json()["token"]
    return client, {"Authorization": f"Bearer {token}"}


def _wait(check, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        if check():
            return True
        time.sleep(0.05)
    return False


def test_watcher_reports_a_program_that_really_exits(monkeypatch):
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(1.5)"])
    import psutil
    monkeypatch.setattr(autonomy.Watcher, "find", staticmethod(lambda name: [psutil.Process(proc.pid)]))
    said = []
    watcher = autonomy.Watcher(said.append, poll=0.2)
    assert watcher.add("render", "exit")["ok"] and len(watcher.list()) == 1
    assert _wait(lambda: said) and "render has finished and closed" in said[0]
    proc.wait()
    assert _wait(lambda: not watcher.list())


def test_watcher_reports_when_real_work_stops_but_not_before(monkeypatch):
    code = "import time\ne=time.time()+3\nwhile time.time()<e: pass\ntime.sleep(20)"
    proc = subprocess.Popen([sys.executable, "-c", code])
    import psutil
    monkeypatch.setattr(autonomy.Watcher, "find", staticmethod(lambda name: [psutil.Process(proc.pid)]))
    said, began = [], time.time()
    autonomy.Watcher(said.append, poll=0.3).add("blender", idle_seconds=1.2)
    try:
        assert _wait(lambda: said) and "finished working" in said[0]
        assert time.time() - began > 3
    finally:
        proc.kill()
        proc.wait()


def test_watching_something_that_is_not_running_says_so():
    result = autonomy.Watcher(lambda m: None).add("no-such-program-xyz")
    assert not result["ok"] and "is running" in result["message"]


def test_browser_history_finds_last_weeks_video(tmp_path):
    path = tmp_path / "History"
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE urls(url TEXT, title TEXT, last_visit_time INTEGER)")
    stamp = lambda days: int((time.time() - days * 86400 + 11644473600) * 1e6)
    con.executemany("INSERT INTO urls VALUES(?,?,?)", [
        ("https://www.youtube.com/watch?v=abc", "Building an arc reactor", stamp(7)),
        ("https://www.youtube.com/watch?v=old", "Building an arc reactor part 0", stamp(40)),
        ("https://example.com/reactor", "Reactor article", stamp(2))])
    con.commit()
    con.close()
    found = autonomy.browser_history("the reactor video I watched", 10, True, sources=[("Chrome", path)])
    assert [i["url"] for i in found["items"]] == ["https://www.youtube.com/watch?v=abc"]
    assert not autonomy.browser_history("gardening", 10, sources=[("Chrome", path)])["ok"]


def test_phone_can_approve_or_refuse_and_a_stale_answer_does_nothing(ctx):
    client, auth = _pair(ctx)
    release = threading.Event()
    ctx.permissions.set_rule("files.delete", "ask")
    ctx.permissions.set_confirm_callback(lambda request: release.wait(10) and False)
    try:
        for ok in (True, False):
            result = {}

            def ask():
                try:
                    result["v"] = ctx.permissions.check("files.delete", "Delete a file", "old.txt")
                except PermissionDenied:
                    result["v"] = False

            worker = threading.Thread(target=ask)
            worker.start()
            assert _wait(ctx.permissions.pending)
            question = client.get("/api/status", headers=auth).json()["confirm"]
            assert question["text"] == "Delete a file: old.txt"
            assert client.post("/api/confirm", json={"id": question["id"], "ok": ok}).status_code == 401
            assert client.post("/api/confirm", headers=auth, json={"id": question["id"], "ok": ok}).json() == {"ok": True}
            worker.join(5)
            assert result["v"] is ok
            assert client.post("/api/confirm", headers=auth, json={"id": question["id"], "ok": True}).json() == {"ok": False}
    finally:
        release.set()


def test_pairing_code_dies_after_five_wrong_guesses(ctx):
    client = TestClient(ctx.remote.app)
    wrong = "000000" if ctx.remote.pairing_code != "000000" else "111111"
    for _ in range(5):
        assert client.post("/api/pair", json={"code": wrong}).status_code == 403
    assert client.post("/api/pair", json={"code": ctx.remote.pairing_code}).status_code == 403
    assert client.get("/api/hello").json()["app"] == "jarvis"


def test_finished_background_task_rings_the_phone(ctx):
    client, auth = _pair(ctx)
    client.get("/api/status", headers=auth)
    ctx.db.execute("INSERT INTO tasks(id,title,objective,status,plan,current_step,result,error,logs,created_at,updated_at)"
                   " VALUES('t1','Render','x','running','[]',0,'','','[]',1,1)")
    ctx.agent._update("t1", status="completed")
    commands = client.get("/api/phone/poll", params={"after": 0}, headers=auth).json()["commands"]
    assert commands[-1]["cmd"] == "call" and "Render" in commands[-1]["args"]["text"]


@pytest.mark.parametrize("request_text, wanted", [
    ("call me when the rams are done", "watch_program"),
    ("find me the video I watched a week ago", "browser_history"),
    ("make a game for me using Claude", "build_with_claude"),
    ("create me a csv of my expenses", "write_document"),
    ("check my running tasks", "list_tasks"),
    ("How hard is my computer working right now? Check it.", "get_system_status"),
    ("turn the music down a bit", "media_control"),
    ("connect to my phone", "link_phone"),
    ("order food from the place I normally use", "memory_search"),
])
def test_small_models_get_the_right_tools_within_budget(ctx, request_text, wanted):
    chosen = select_tools(ctx.registry.schemas(), request_text, 7500)
    assert wanted in [t["name"] for t in chosen]
    assert len(json.dumps(chosen)) <= 7500


def test_free_model_does_not_spend_a_second_reply_on_a_finished_action(ctx, monkeypatch):
    router = FakeRouter([tool_call("watch_program", name="blender")])
    router.resolve = lambda role: (type("P", (), {"max_request_chars": 15000})(), "openai")
    monkeypatch.setattr(autonomy.Watcher, "add", lambda self, name, until="auto": {"ok": True, "message": f"Watching {name}."})
    text, _ = run_tool_loop(router, ctx.registry, "chat", [ChatMessage("user", "call me when blender is done")])
    assert text == "Watching blender." and len(router.calls) == 1 and len(router.calls[0]["tools"]) < len(ctx.registry.schemas())


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js is not installed")
def test_on_device_agent():
    done = subprocess.run(["node", str(ROOT / "tests" / "agent_check.js")], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
