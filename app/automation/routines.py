"""Routines, reminders and the scheduler loop."""
from __future__ import annotations

import datetime
import json
import threading
import time
from typing import Any, Callable

from ..computer.files import snapshot_folder
from ..core.events import ACTIVITY, ROUTINE_FIRED, SYSTEM_ALERT, bus

TRIGGER_TYPES = {
    "daily": "Every day at a time (HH:MM)",
    "once": "One time at a date and time",
    "interval": "Every N minutes while JARVIS runs",
    "app": "When an application starts running",
    "folder": "When a folder changes",
    "system": "When a system metric crosses a limit",
}

ACTION_TOOLS = ["speak", "notify", "open_app", "open_url", "run_routine", "start_task", "memory_save", "lock_screen"]


def _parse_hhmm(value: str) -> tuple[int, int]:
    hour, minute = value.split(":")
    return int(hour), int(minute)


class RoutineScheduler:
    def __init__(self, settings, db, tool_executor: Callable[[str, dict], dict], voice=None, monitor=None):
        self.settings = settings
        self.db = db
        self.tool_executor = tool_executor
        self.voice = voice
        self.monitor = monitor
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._running_routines: set[int] = set()
        self._app_state: dict[str, bool] = {}
        self._folder_state: dict[str, dict[str, float]] = {}

    # -- CRUD --------------------------------------------------------
    def add(self, name: str, trigger: dict[str, Any], actions: list[dict[str, Any]], enabled: bool = True) -> int:
        if not name.strip():
            raise ValueError("Routine name is required.")
        if trigger.get("type") not in TRIGGER_TYPES:
            raise ValueError("Unknown trigger type: " + str(trigger.get("type")))
        if not actions:
            raise ValueError("A routine needs at least one action.")
        cur = self.db.execute(
            "INSERT INTO routines(name, trigger, actions, enabled, created_at) VALUES(?,?,?,?,?)",
            (name.strip(), json.dumps(trigger), json.dumps(actions), 1 if enabled else 0, time.time()),
        )
        return int(cur.lastrowid)

    def list(self) -> list[dict[str, Any]]:
        rows = self.db.query("SELECT * FROM routines ORDER BY id DESC")
        for row in rows:
            try:
                row["trigger"] = json.loads(row["trigger"])
            except Exception:
                row["trigger"] = {}
            try:
                row["actions"] = json.loads(row["actions"])
            except Exception:
                row["actions"] = []
            row["enabled"] = bool(row["enabled"])
        return rows

    def get(self, routine_id: int) -> dict[str, Any] | None:
        for row in self.list():
            if row["id"] == routine_id:
                return row
        return None

    def toggle(self, routine_id: int, enabled: bool) -> None:
        self.db.execute("UPDATE routines SET enabled=? WHERE id=?", (1 if enabled else 0, routine_id))

    def delete(self, routine_id: int) -> None:
        self.db.execute("DELETE FROM routines WHERE id=?", (routine_id,))

    def describe(self, routine: dict[str, Any]) -> str:
        return f"{routine['name']}: {TRIGGER_TYPES.get(routine['trigger'].get('type'), '?')} -> {len(routine['actions'])} action(s)"

    # -- reminders ---------------------------------------------------
    def add_reminder(self, text: str, due_at: float) -> int:
        cur = self.db.execute("INSERT INTO reminders(text, due_at, created_at) VALUES(?,?,?)", (text, due_at, time.time()))
        return int(cur.lastrowid)

    def reminders(self, include_fired: bool = False) -> list[dict[str, Any]]:
        if include_fired:
            return self.db.query("SELECT * FROM reminders ORDER BY due_at")
        return self.db.query("SELECT * FROM reminders WHERE fired=0 ORDER BY due_at")

    def delete_reminder(self, reminder_id: int) -> None:
        self.db.execute("DELETE FROM reminders WHERE id=?", (reminder_id,))

    # -- scheduler loop ----------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="routine-scheduler", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def _loop(self) -> None:
        while not self._stop.is_set():
            if self.settings.get("automation.enabled", True):
                try:
                    self.tick()
                except Exception as exc:
                    bus.emit(ACTIVITY, f"Routine scheduler error: {exc}")
            self._stop.wait(1.0)

    def tick(self) -> None:
        now = time.time()
        local = datetime.datetime.now()
        # reminders
        for reminder in self.db.query("SELECT * FROM reminders WHERE fired=0 AND due_at<=?", (now,)):
            self.db.execute("UPDATE reminders SET fired=1 WHERE id=?", (reminder["id"],))
            self._notify_and_speak("Reminder", reminder["text"])
            bus.emit(SYSTEM_ALERT, {"key": "reminder", "text": reminder["text"], "time": now, "level": "info"})
        for routine in self.list():
            if not routine["enabled"] or routine["id"] in self._running_routines:
                continue
            if self._should_fire(routine, now, local):
                self.db.execute("UPDATE routines SET last_run=? WHERE id=?", (now, routine["id"]))
                self._running_routines.add(routine["id"])
                threading.Thread(target=self._run_routine, args=(routine,), name=f"routine-{routine['id']}", daemon=True).start()

    def _should_fire(self, routine: dict[str, Any], now: float, local: datetime.datetime) -> bool:
        trigger = routine["trigger"]
        last_run = float(routine.get("last_run") or 0)
        kind = trigger.get("type")
        if kind == "daily":
            try:
                hour, minute = _parse_hhmm(trigger.get("time", "08:00"))
            except Exception:
                return False
            if local.hour == hour and local.minute == minute:
                return now - last_run > 90
            return False
        if kind == "once":
            at = trigger.get("at")
            if isinstance(at, str):
                try:
                    at = datetime.datetime.fromisoformat(at).timestamp()
                except Exception:
                    return False
            return bool(at) and now >= float(at) and last_run == 0
        if kind == "interval":
            minutes = max(1.0, float(trigger.get("minutes", 60)))
            return now - last_run >= minutes * 60
        if kind == "app":
            process = str(trigger.get("process", "")).lower().replace(".exe", "")
            if not process:
                return False
            try:
                import psutil
                running = any((p.info.get("name") or "").lower().replace(".exe", "") == process for p in psutil.process_iter(["name"]))
            except Exception:
                running = False
            was = self._app_state.get(process, False)
            self._app_state[process] = running
            return running and not was
        if kind == "folder":
            path = trigger.get("path", "")
            if not path:
                return False
            current = snapshot_folder(path)
            previous = self._folder_state.get(path)
            self._folder_state[path] = current
            if previous is None:
                return False
            return current != previous
        if kind == "system":
            if self.monitor is None:
                return False
            sample = self.monitor.snapshot()
            metric = trigger.get("metric", "cpu")
            value = sample.get(metric)
            limit = float(trigger.get("above", 90))
            if value is None:
                gpu = sample.get("gpu") or {}
                value = gpu.get(metric.replace("gpu_", ""))
            above = value is not None and float(value) >= limit
            key = f"sys_{routine['id']}"
            was = self._app_state.get(key, False)
            self._app_state[key] = above
            return above and not was and now - last_run > 300
        return False

    def _run_routine(self, routine: dict[str, Any]) -> None:
        results: list[dict[str, Any]] = []
        try:
            bus.emit(ROUTINE_FIRED, {"id": routine["id"], "name": routine["name"]})
            for action in routine["actions"]:
                tool = action.get("tool", "")
                args = action.get("args", {}) or {}
                try:
                    if tool == "speak":
                        if self.voice is not None:
                            spoken = self.voice.speak(str(args.get("text", routine["name"])))
                            results.append({"tool": tool, "ok": spoken, "note": "" if spoken else "skipped (quiet hours or voice off)"})
                        else:
                            results.append({"tool": tool, "ok": False, "note": "voice unavailable"})
                    elif tool == "notify":
                        if self.voice is not None and self.voice.in_quiet_hours() and not args.get("urgent"):
                            results.append({"tool": tool, "ok": False, "note": "quiet hours"})
                            continue
                        results.append({"tool": tool, "result": self.tool_executor(tool, args)})
                    else:
                        results.append({"tool": tool, "result": self.tool_executor(tool, args)})
                except Exception as exc:
                    results.append({"tool": tool, "ok": False, "error": str(exc)})
        finally:
            self._running_routines.discard(routine["id"])
        bus.emit(ACTIVITY, f"Routine '{routine['name']}' finished: {len(results)} action(s).")

    def _notify_and_speak(self, title: str, text: str) -> None:
        try:
            self.tool_executor("notify", {"title": title, "message": text})
        except Exception:
            pass
        if self.voice is not None:
            self.voice.speak(text)
