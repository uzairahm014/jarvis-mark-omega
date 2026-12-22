"""Tests: assistant tool loop, streaming, regenerate, and the background agent engine."""

import time

from conftest import FakeRouter, text_response, tool_call


def test_assistant_tool_loop_and_persistence(ctx):
    fake = FakeRouter()
    ctx.assistant.router = fake
    fake.queue(tool_call("get_system_status"), text_response("All systems nominal, sir."))
    reply = ctx.assistant.chat_sync("Give me a status report")
    assert reply == "All systems nominal, sir."
    chat_calls = [c for c in fake.calls if c["role"] == "chat"]
    assert len(chat_calls) == 2
    # First call offered tools; second call included the tool result.
    assert chat_calls[0]["tools"] and any(t["name"] == "get_system_status" for t in chat_calls[0]["tools"])
    tool_messages = [m for m in chat_calls[1]["messages"] if m.role == "tool"]
    assert tool_messages and "CPU:" in tool_messages[0].text()
    rows = ctx.memory.messages(ctx.assistant.conversation_id)
    assert [r["role"] for r in rows] == ["user", "assistant"]
    assert rows[1]["content"] == "All systems nominal, sir."


def test_assistant_saves_memory_through_tool(ctx):
    fake = FakeRouter()
    ctx.assistant.router = fake
    fake.queue(tool_call("memory_save", content="The user prefers dark themes", category="preference"), text_response("Noted."))
    reply = ctx.assistant.chat_sync("Remember that I prefer dark themes")
    assert reply == "Noted."
    memories = ctx.memory.list("preference")
    assert any("dark themes" in m["content"] for m in memories)


def test_assistant_streaming_mode(ctx):
    fake = FakeRouter()
    ctx.assistant.router = fake
    ctx.assistant.tools_enabled = False
    deltas = []
    from app.core.events import bus
    unsubscribe = bus.on("assistant.delta", lambda payload: deltas.append(payload))
    try:
        reply = ctx.assistant.chat_sync("hello")
    finally:
        unsubscribe()
    assert reply == "Hello from the fake stream."
    assert "".join(deltas) == reply


def test_assistant_handles_provider_errors(ctx):
    fake = FakeRouter()
    ctx.assistant.router = fake
    fake.queue(RuntimeError("network down"))
    reply = ctx.assistant.chat_sync("hello")
    assert "error" in reply.lower()


def test_assistant_regenerate(ctx):
    fake = FakeRouter()
    ctx.assistant.router = fake
    fake.queue(text_response("First answer"))
    assert ctx.assistant.chat_sync("Question?") == "First answer"
    fake.queue(text_response("Second answer"))
    assert ctx.assistant.regenerate() == "Second answer"
    rows = ctx.memory.messages(ctx.assistant.conversation_id)
    assert [r["role"] for r in rows] == ["user", "assistant"]
    assert rows[1]["content"] == "Second answer"


def test_assistant_conversations_isolation(ctx):
    fake = FakeRouter()
    ctx.assistant.router = fake
    fake.queue(text_response("In conversation one"))
    ctx.assistant.chat_sync("hello one")
    first = ctx.assistant.conversation_id
    ctx.assistant.new_conversation()
    fake.queue(text_response("In conversation two"))
    ctx.assistant.chat_sync("hello two")
    second = ctx.assistant.conversation_id
    assert first != second
    ctx.assistant.switch_conversation(first)
    assert [m["content"] for m in ctx.memory.messages(first) if m["role"] == "assistant"] == ["In conversation one"]
    assert len(ctx.memory.conversations()) == 2


def test_agent_task_runs_plan_and_saves_output(ctx):
    fake = FakeRouter()
    ctx.agent.router = fake
    fake.queue('{"title": "Summarise the machine", "steps": ["Check system status", "Write a summary"]}')
    fake.queue(tool_call("get_system_status"))
    fake.queue(text_response("Checked the CPU and memory. Everything is healthy."))
    fake.queue(text_response("Wrote a short summary of the system."))
    task = ctx.agent.create_task("Summarise this machine and save a report")
    task_id = task["id"]
    deadline = time.time() + 15
    while time.time() < deadline:
        current = ctx.agent.get_task(task_id)
        if current["status"] in ("completed", "failed", "cancelled"):
            break
        time.sleep(0.1)
    current = ctx.agent.get_task(task_id)
    assert current["status"] == "completed", current.get("error")
    assert current["title"] == "Summarise the machine"
    assert len(current["plan"]) == 2
    assert all(step["status"] == "done" for step in current["plan"])
    assert current["progress"] == 100.0
    assert "Checked the CPU" in current["result"]
    files = list((ctx.settings.home / "tasks").glob(f"{task_id}_*.md"))
    assert files and "Check system status" in files[0].read_text(encoding="utf-8")
    deadline = time.time() + 5
    while time.time() < deadline and not any("Summarise this machine" in m["content"] for m in ctx.memory.list("task")):
        time.sleep(0.1)
    assert any("Summarise this machine" in m["content"] for m in ctx.memory.list("task"))


def test_agent_cancel_and_pause_resume(ctx):
    fake = FakeRouter(delay=0.25)
    ctx.agent.router = fake
    # Plan with two steps; script slow-ish responses so there is time to cancel.
    fake.queue('{"title": "Long job", "steps": ["Step one", "Step two"]}')
    fake.queue(text_response("Step one done"))
    fake.queue(text_response("Step two done"))
    task = ctx.agent.create_task("Long objective")
    task_id = task["id"]
    time.sleep(0.05)
    result = ctx.agent.cancel(task_id)
    assert result["ok"], result
    deadline = time.time() + 10
    while time.time() < deadline:
        current = ctx.agent.get_task(task_id)
        if current["status"] in ("cancelled", "completed", "failed"):
            break
        time.sleep(0.1)
    assert ctx.agent.get_task(task_id)["status"] == "cancelled"

    # Pause and resume on a fresh task.
    fake2 = FakeRouter(delay=0.25)
    ctx.agent.router = fake2
    fake2.queue('{"title": "Pausable", "steps": ["Step one", "Step two"]}')
    fake2.queue(text_response("Work part one"))
    fake2.queue(text_response("Work part two"))
    task2 = ctx.agent.create_task("Pause me")
    tid = task2["id"]
    time.sleep(0.08)
    paused = ctx.agent.pause(tid)
    assert paused["ok"], paused
    time.sleep(0.6)
    assert ctx.agent.get_task(tid)["status"] == "paused"
    resumed = ctx.agent.resume(tid)
    assert resumed["ok"], resumed
    deadline = time.time() + 15
    while time.time() < deadline:
        current = ctx.agent.get_task(tid)
        if current["status"] in ("completed", "failed"):
            break
        time.sleep(0.1)
    final = ctx.agent.get_task(tid)
    assert final["status"] == "completed", final.get("error")
    assert "Work part one" in final["result"] and "Work part two" in final["result"]
    # Only one worker may have run the task (no duplicate execution after resume).
    step_calls = [c for c in fake2.calls if c["role"] == "chat"]
    assert len(step_calls) == 2


def test_agent_tools_create_start_task(ctx):
    fake_agent = FakeRouter()
    fake_assistant = FakeRouter()
    ctx.agent.router = fake_agent
    ctx.assistant.router = fake_assistant
    fake_assistant.queue(tool_call("start_agent_task", objective="Do background work", title="BG"), text_response("Started it."))
    fake_agent.queue('{"title": "BG", "steps": ["Do the work"]}')
    fake_agent.queue(text_response("Background work finished"))
    reply = ctx.assistant.chat_sync("Start a background task")
    assert reply == "Started it."
    deadline = time.time() + 10
    while time.time() < deadline:
        tasks = ctx.agent.list_tasks()
        if tasks and tasks[0]["status"] == "completed":
            break
        time.sleep(0.1)
    tasks = ctx.agent.list_tasks()
    assert tasks and tasks[0]["status"] == "completed"


def test_tool_loop_respects_iteration_limit(ctx):
    fake = FakeRouter()
    ctx.assistant.router = fake
    fake.queue(tool_call("get_system_status"))
    fake.queue(tool_call("list_windows"))
    fake.queue(text_response("Final answer after limit"))
    ctx.assistant.settings.set("ai.max_tool_iterations", 2)
    reply = ctx.assistant.chat_sync("loop forever")
    assert reply == "Final answer after limit"
    # Only two tool-calling rounds are allowed.
    assert len([c for c in fake.calls if c["role"] == "chat"]) == 3
