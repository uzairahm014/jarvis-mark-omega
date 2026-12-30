"""Long-running autonomous agent engine with persistent tasks."""
from __future__ import annotations

import datetime
import json
import re
import threading
import time
import traceback
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from ..ai.prompts.system import AGENT_EXECUTOR, AGENT_PLANNER, now_line
from ..ai.providers import ChatMessage
from ..core.events import ACTIVITY, NOTIFY, STATE_CHANGED, TASK_UPDATED, bus
from .tools import ToolRegistry, run_tool_loop


class AgentEngine:
    def __init__(self, settings, db, router, registry: ToolRegistry, memory=None):
        self.settings = settings
        self.db = db
        self.router = router
        self.registry = registry
        self.memory = memory
        self._executor = ThreadPoolExecutor(max_workers=3, thread_name_prefix="agent")
        self._controls: dict[str, dict[str, threading.Event]] = {}
        self._workers: set[str] = set()
        self._lock = threading.RLock()
        self.active_count = 0
        self.recover_interrupted()

    # -- persistence helpers -----------------------------------------
    def _row_to_task(self, row: dict[str, Any]) -> dict[str, Any]:
        task = dict(row)
        try:
            task["plan"] = json.loads(task.get("plan") or "[]")
        except Exception:
            task["plan"] = []
        try:
            task["logs"] = json.loads(task.get("logs") or "[]")
        except Exception:
            task["logs"] = []
        total = len(task["plan"])
        done = sum(1 for s in task["plan"] if isinstance(s, dict) and s.get("status") == "done")
        task["progress"] = round(100.0 * done / total, 1) if total else 0.0
        task["total_steps"] = total
        return task

    def list_tasks(self, limit: int = 50) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM tasks ORDER BY created_at DESC LIMIT ?", (limit,))
        return [self._row_to_task(r) for r in rows]

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM tasks WHERE id=?", (task_id,))
        return self._row_to_task(row) if row else None

    def _update(self, task_id: str, **fields: Any) -> dict[str, Any] | None:
        if not fields:
            return self.get_task(task_id)
        for key in ("plan", "logs"):
            if key in fields and not isinstance(fields[key], str):
                fields[key] = json.dumps(fields[key], default=str)
        fields["updated_at"] = time.time()
        columns = ", ".join(f"{key}=?" for key in fields)
        self.db.execute(f"UPDATE tasks SET {columns} WHERE id=?", (*fields.values(), task_id))
        task = self.get_task(task_id)
        if task:
            bus.emit(TASK_UPDATED, task)
            if fields.get("status") in ("completed", "failed", "cancelled"):
                if fields["status"] != "cancelled" and hasattr(self.registry, "ring_phone"):
                    outcome = "is complete" if fields["status"] == "completed" else "has failed"
                    self.registry.ring_phone(f"Sir, your task {outcome}: {task.get('title', '')}.")
                try:  # optional phone call when call alerts are set up
                    from .phone_call import task_done_call
                    task_done_call(self.settings, task.get("title", ""), fields["status"])
                except Exception:
                    pass
        return task

    def _log(self, task_id: str, message: str) -> None:
        task = self.get_task(task_id)
        logs = (task or {}).get("logs", [])
        logs.append({"time": time.time(), "text": message[:1000]})
        logs = logs[-200:]
        self._update(task_id, logs=logs)
        bus.emit(ACTIVITY, f"Task: {message[:120]}")

    def recover_interrupted(self) -> None:
        rows = self.db.query("SELECT id FROM tasks WHERE status IN ('pending','running')")
        for row in rows:
            self.db.execute("UPDATE tasks SET status='paused', error='Interrupted by application restart. Press Resume to continue.' WHERE id=?", (row["id"],))

    # -- public control ----------------------------------------------
    def create_task(self, objective: str, title: str = "") -> dict[str, Any]:
        objective = objective.strip()
        if not objective:
            raise ValueError("Objective cannot be empty.")
        task_id = uuid.uuid4().hex[:8]
        now = time.time()
        short_title = title.strip() or (objective[:60] + ("..." if len(objective) > 60 else ""))
        self.db.execute(
            "INSERT INTO tasks(id, title, objective, status, plan, current_step, result, error, logs, created_at, updated_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (task_id, short_title, objective, "pending", "[]", 0, "", "", "[]", now, now),
        )
        controls = {"cancel": threading.Event(), "pause": threading.Event()}
        self._controls[task_id] = controls
        task = self.get_task(task_id)
        bus.emit(TASK_UPDATED, task)
        self._executor.submit(self._safe_run, task_id)
        return task

    def pause(self, task_id: str) -> dict[str, Any]:
        task = self.get_task(task_id)
        if not task:
            return {"ok": False, "message": f"No task with ID {task_id}."}
        if task["status"] not in ("running", "pending"):
            return {"ok": False, "message": f"Task is {task['status']}; only running tasks can be paused."}
        controls = self._controls.setdefault(task_id, {"cancel": threading.Event(), "pause": threading.Event()})
        # Set the paused status at once, under the same lock the worker uses before it
        # marks itself running. The worker then stops at its next checkpoint.
        with self._lock:
            controls["pause"].set()
            self._update(task_id, status="paused")
        self._log(task_id, "Paused.")
        return {"ok": True, "message": f"Paused task '{task['title']}'."}

    def resume(self, task_id: str) -> dict[str, Any]:
        task = self.get_task(task_id)
        if not task:
            return {"ok": False, "message": f"No task with ID {task_id}."}
        if task["status"] == "paused":
            controls = self._controls.setdefault(task_id, {"cancel": threading.Event(), "pause": threading.Event()})
            controls["pause"].clear()
            controls["cancel"].clear()
            self._update(task_id, status="running", error="")
            self._log(task_id, "Resumed.")
            # If no worker is alive (after a restart), start one from the saved step.
            if task_id not in self._workers:
                self._executor.submit(self._safe_run, task_id, True)
            return {"ok": True, "message": f"Resumed task '{task['title']}'."}
        return {"ok": False, "message": f"Task is {task['status']}, not paused."}

    def cancel(self, task_id: str) -> dict[str, Any]:
        task = self.get_task(task_id)
        if not task:
            return {"ok": False, "message": f"No task with ID {task_id}."}
        if task["status"] in ("completed", "cancelled", "failed"):
            return {"ok": False, "message": f"Task is already {task['status']}."}
        controls = self._controls.setdefault(task_id, {"cancel": threading.Event(), "pause": threading.Event()})
        controls["cancel"].set()
        controls["pause"].clear()
        self._log(task_id, "Cancel requested.")
        self._update(task_id, status="cancelled", error="Cancelled by user.")
        return {"ok": True, "message": f"Cancelled task '{task['title']}'."}

    def delete(self, task_id: str) -> None:
        self._controls.pop(task_id, None)
        self.db.execute("DELETE FROM tasks WHERE id=?", (task_id,))

    # -- worker ------------------------------------------------------
    def _safe_run(self, task_id: str, resume: bool = False) -> None:
        self._workers.add(task_id)
        try:
            self._run(task_id, resume)
        except Exception as exc:
            traceback.print_exc()
            self._update(task_id, status="failed", error=f"{exc}")
            self._log(task_id, f"Task failed: {exc}")
        finally:
            self._workers.discard(task_id)

    def _check_control(self, task_id: str, controls: dict[str, threading.Event], mark_running: bool = False) -> str | None:
        """Wait while a pause is requested. Returns 'cancel' if cancelled, else None.

        With mark_running=True the worker also sets status='running' here, atomically with the
        pause/cancel check, so a pause requested at any moment can never be overwritten.
        """
        while True:
            if controls["cancel"].is_set():
                return "cancel"
            if controls["pause"].is_set():
                with self._lock:
                    current = self.get_task(task_id)
                    if current and current["status"] not in ("paused", "cancelled"):
                        self._update(task_id, status="paused")
                while controls["pause"].is_set() and not controls["cancel"].is_set():
                    time.sleep(0.1)
                continue
            if not mark_running:
                return None
            with self._lock:
                if controls["pause"].is_set() or controls["cancel"].is_set():
                    continue
                current = self.get_task(task_id)
                if current and current["status"] == "cancelled":
                    return "cancel"
                self._update(task_id, status="running")
                return None

    def _plan(self, objective: str, fallback_title: str) -> tuple[str, list[str]]:
        try:
            response = self.router.complete(
                "reasoning",
                [ChatMessage("system", AGENT_PLANNER + "\n" + now_line()), ChatMessage("user", objective)],
                temperature=0.3, max_tokens=700,
            )
            text = response.content.strip()
            match = re.search(r"\{.*\}", text, re.S)
            if match:
                data = json.loads(match.group(0))
                steps = [str(s).strip() for s in data.get("steps", []) if str(s).strip()]
                title = str(data.get("title") or fallback_title).strip()[:80]
                if steps:
                    return title, steps[:12]
        except Exception:
            pass
        return fallback_title, [f"Complete the objective: {objective}", "Verify the result and summarise what was done."]

    def _run(self, task_id: str, resume: bool = False) -> None:
        task = self.get_task(task_id)
        if not task:
            return
        controls = self._controls.setdefault(task_id, {"cancel": threading.Event(), "pause": threading.Event()})
        with self._lock:
            if controls["cancel"].is_set():
                return
            # A pause may have been requested before this worker started. Keep the paused
            # status in that case; the loop below waits at its first checkpoint.
            if not controls["pause"].is_set():
                self._update(task_id, status="running", error="")
        objective = task["objective"]
        steps_data: list[dict[str, Any]] = task["plan"] if resume and task["plan"] else []

        if not steps_data:
            self._log(task_id, "Building a plan...")
            title, steps = self._plan(objective, task["title"])
            steps_data = [{"step": step, "status": "pending", "output": ""} for step in steps]
            self._update(task_id, title=title, plan=steps_data, current_step=0)
            self._log(task_id, f"Plan ready: {len(steps_data)} step(s).")
            task = self.get_task(task_id) or task

        plan_text = "\n".join(f"{i + 1}. {s['step']}" for i, s in enumerate(steps_data))
        for index, step in enumerate(steps_data):
            if step.get("status") == "done":
                continue
            state = self._check_control(task_id, controls, mark_running=True)
            if state == "cancel":
                self._update(task_id, status="cancelled", error="Cancelled by user.")
                return
            self._update(task_id, current_step=index)
            step["status"] = "running"
            self._update(task_id, plan=steps_data)
            self._log(task_id, f"Step {index + 1}/{len(steps_data)}: {step['step']}")
            messages = [
                ChatMessage("system", AGENT_EXECUTOR + "\n" + now_line()),
                ChatMessage("user", f"Overall objective: {objective}\n\nFull plan:\n{plan_text}\n\n"
                                    f"Current step ({index + 1} of {len(steps_data)}): {step['step']}\n"
                                    f"Work only on this step now. Use tools as needed."),
            ]
            try:
                output, _ = run_tool_loop(
                    self.router, self.registry, "chat", messages,
                    max_iterations=int(self.settings.get("ai.max_tool_iterations", 8)),
                    activity=lambda msg: self._log(task_id, msg), tools_enabled=True,
                )
            except Exception as exc:
                output = ""
                step["status"] = "failed"
                step["output"] = f"Error: {exc}"
                self._update(task_id, plan=steps_data)
                self._log(task_id, f"Step failed: {exc}")
                # Retry once before giving up on the step.
                try:
                    self._log(task_id, "Retrying the step...")
                    output, _ = run_tool_loop(
                        self.router, self.registry, "chat",
                        messages + [ChatMessage("user", f"The previous attempt failed: {exc}. Try a different approach.")],
                        max_iterations=4, activity=lambda msg: self._log(task_id, msg), tools_enabled=True,
                    )
                    step["status"] = "done"
                except Exception as exc2:
                    self._update(task_id, status="failed", error=f"Step {index + 1} failed: {exc2}")
                    return
            step["status"] = "done"
            step["output"] = output[:6000]
            self._update(task_id, plan=steps_data)
            self._log(task_id, f"Step {index + 1} done.")
            state = self._check_control(task_id, controls)
            if state == "cancel":
                self._update(task_id, status="cancelled", error="Cancelled by user.")
                return

        # Build the final deliverable.
        lines = [f"# {task['title']}", "", f"Objective: {objective}", "", f"Completed: {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}", ""]
        for index, step in enumerate(steps_data, 1):
            lines.append(f"## Step {index}: {step['step']}")
            lines.append("")
            lines.append(step.get("output") or "(no output recorded)")
            lines.append("")
        result = "\n".join(lines)
        out_dir = self.settings.home / "tasks"
        out_dir.mkdir(parents=True, exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", task["title"].lower()).strip("-")[:40] or "task"
        out_path = out_dir / f"{task_id}_{slug}.md"
        saved_paths = []
        try:
            out_path.write_text(result, encoding="utf-8")
            saved_paths.append(str(out_path))
        except Exception as exc:
            self._log(task_id, f"Could not save task output: {exc}")
        self._update(task_id, status="completed", result=result, current_step=len(steps_data), plan=steps_data, error="")
        self._log(task_id, "Task completed." + (f" Output saved to {out_path}." if saved_paths else ""))
        bus.emit(NOTIFY, {"title": "Task completed", "message": f"{task['title']} — saved to {out_path.name}"})
        if self.memory is not None:
            try:
                self.memory.save(f"Completed background task '{task['title']}': {objective}. Output: {out_path}", "task", 4, "agent")
            except Exception:
                pass
        bus.emit(STATE_CHANGED, "idle")

    def shutdown(self) -> None:
        for controls in self._controls.values():
            controls["cancel"].set()
            controls["pause"].clear()
        self._executor.shutdown(wait=False, cancel_futures=True)
