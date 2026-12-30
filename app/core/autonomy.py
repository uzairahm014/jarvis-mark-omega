"""Jobs JARVIS can take over: watch a program and ring the phone when it finishes, find something in
the browser history, and hand work to Claude Code, Blender or a running Unreal Editor."""
from __future__ import annotations

import datetime
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

import httpx
import psutil

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------- browser history
def _history_files() -> list[tuple[str, Path]]:
    local, roaming = Path(os.environ.get("LOCALAPPDATA", "")), Path(os.environ.get("APPDATA", ""))
    out: list[tuple[str, Path]] = []
    for name, root in (("Chrome", local / "Google/Chrome/User Data"), ("Edge", local / "Microsoft/Edge/User Data"),
                       ("Brave", local / "BraveSoftware/Brave-Browser/User Data")):
        out += [(name, p) for p in root.glob("*/History") if p.is_file()]
    out += [("Firefox", p) for p in (roaming / "Mozilla/Firefox/Profiles").glob("*/places.sqlite")]
    return out


def browser_history(query: str = "", days: float = 14, videos_only: bool = False, limit: int = 12,
                    sources: list[tuple[str, Path]] | None = None) -> dict[str, Any]:
    """Search visited pages. Works on a temporary copy, because browsers lock the live file."""
    since = time.time() - max(0.1, float(days)) * 86400
    terms = [w for w in re.findall(r"\w{2,}", query.lower()) if w not in ("the", "video", "watched", "page", "site")]
    video = re.compile(r"youtube\.com/(watch|shorts)|youtu\.be/|vimeo\.com/\d|twitch\.tv/videos|netflix\.com/watch|tiktok\.com/.+/video", re.I)
    rows: dict[str, dict[str, Any]] = {}
    for browser, path in (_history_files() if sources is None else sources):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            copy = Path(tmp) / "h.sqlite"
            try:
                shutil.copy2(path, copy)
                wal = path.with_name(path.name + "-wal")
                if wal.exists():
                    shutil.copy2(wal, copy.with_name(copy.name + "-wal"))
                con = sqlite3.connect(copy)
                try:
                    if browser == "Firefox":
                        found = con.execute("SELECT url, title, last_visit_date/1e6 FROM moz_places WHERE last_visit_date/1e6>?", (since,)).fetchall()
                    else:   # Chromium counts microseconds from 1601
                        found = con.execute("SELECT url, title, last_visit_time/1e6-11644473600 FROM urls WHERE last_visit_time/1e6-11644473600>?", (since,)).fetchall()
                finally:
                    con.close()
            except (OSError, sqlite3.Error):
                continue
        for url, title, when in found:
            if videos_only and not video.search(url):
                continue
            text = f"{title or ''} {url}".lower()
            score = sum(t in text for t in terms)
            if terms and not score:
                continue
            key = url.split("&")[0]
            if key not in rows or rows[key]["when"] < when:
                rows[key] = {"title": title or url, "url": url, "when": when, "score": score, "browser": browser}
    best = sorted(rows.values(), key=lambda r: (r["score"], r["when"]), reverse=True)[:limit]
    if not best:
        return {"ok": False, "message": "Nothing in the browser history matches that."}
    lines = [f"{datetime.datetime.fromtimestamp(r['when']):%a %d %b %H:%M} | {r['title'][:90]} | {r['url'][:160]}" for r in best]
    return {"ok": True, "message": "\n".join(lines), "items": best}


# ---------------------------------------------------------------- "call me when it is done"
class Watcher:
    """Watches running programs and reports once when one closes or stops working hard."""

    def __init__(self, notify: Callable[[str], None], poll: float = 5.0):
        self.notify, self.poll = notify, poll
        self.jobs: dict[int, dict[str, Any]] = {}
        self._next = 0
        self._lock = threading.Lock()

    @staticmethod
    def find(name: str) -> list[psutil.Process]:
        want = re.sub(r"\.exe$", "", name.lower().strip())
        me = os.getpid()
        return [p for p in psutil.process_iter(["name"]) if want and p.pid != me and want in (p.info["name"] or "").lower()]

    def add(self, name: str, until: str = "auto", idle_seconds: float = 60, idle_cpu: float = 5.0) -> dict[str, Any]:
        procs = self.find(name)
        if not procs:
            return {"ok": False, "message": f"Nothing called {name} is running."}
        if until not in ("auto", "exit", "idle"):
            until = "auto"
        with self._lock:
            self._next += 1
            job = {"id": self._next, "name": name, "until": until, "stop": threading.Event()}
            self.jobs[job["id"]] = job
        threading.Thread(target=self._run, args=(job, procs, idle_seconds, idle_cpu), daemon=True, name=f"watch-{name}").start()
        return {"ok": True, "message": f"I am watching {name} and will ring you when it is done.", "id": job["id"]}

    def list(self) -> list[dict[str, Any]]:
        return [{"id": j["id"], "name": j["name"], "until": j["until"]} for j in self.jobs.values()]

    def cancel(self, job_id: int | None = None) -> int:
        chosen = [j for j in self.jobs.values() if job_id in (None, j["id"])]
        for job in chosen:
            job["stop"].set()
        return len(chosen)

    def _load(self, procs: list[psutil.Process]) -> float:
        """CPU use of the programs and their children, in percent of one core."""
        total, seen = 0.0, set()
        for proc in procs:
            try:
                for p in [proc, *proc.children(recursive=True)]:
                    if p.pid not in seen:
                        seen.add(p.pid)
                        total += self._cpu(p)
            except psutil.Error:
                continue
        return total

    def _cpu(self, p: psutil.Process) -> float:
        cached = self._procs.setdefault(p.pid, p)      # psutil measures between calls on the same object
        try:
            return cached.cpu_percent(None)
        except psutil.Error:
            return 0.0

    def _run(self, job: dict[str, Any], procs: list[psutil.Process], idle_seconds: float, idle_cpu: float) -> None:
        self._procs: dict[int, psutil.Process] = getattr(self, "_procs", {})
        began, worked, quiet = time.time(), job["until"] == "idle", 0.0
        self._load(procs)
        try:
            while not job["stop"].wait(self.poll):
                procs = [p for p in procs if p.is_running() and p.status() != psutil.STATUS_ZOMBIE]
                if not procs:
                    return self.notify(f"Sir, {job['name']} has finished and closed after {self._span(began)}.")
                if job["until"] == "exit":
                    continue
                load = self._load(procs)
                # "idle" only means finished once the program has actually been busy
                if load > max(25.0, idle_cpu * 3):
                    worked = True
                quiet = quiet + self.poll if load < idle_cpu else 0.0
                if worked and quiet >= idle_seconds:
                    return self.notify(f"Sir, {job['name']} has finished working after {self._span(began)}. It is still open.")
        except psutil.NoSuchProcess:
            self.notify(f"Sir, {job['name']} has finished and closed.")
        finally:
            self.jobs.pop(job["id"], None)

    @staticmethod
    def _span(began: float) -> str:
        minutes = round((time.time() - began) / 60)
        return "less than a minute" if minutes < 1 else f"{minutes} minute{'s' if minutes != 1 else ''}"


# ---------------------------------------------------------------- creative programs
def _first(paths) -> str | None:
    found = sorted((str(p) for p in paths if Path(p).is_file()), reverse=True)
    return found[0] if found else None


def claude_path() -> str | None:
    home = Path.home()
    return shutil.which("claude") or _first([home / ".local/bin/claude.exe", Path(os.environ.get("APPDATA", "")) / "npm/claude.cmd"])


def build_with_claude(objective: str, name: str, permissions, on_done: Callable[[str], None], root: Path | None = None) -> dict[str, Any]:
    """Let Claude Code build a game, website or program in its own new folder."""
    exe = claude_path()
    if not exe:
        return {"ok": False, "message": "Claude Code is not installed on this computer. Install it from claude.com/claude-code and sign in once, then ask me again."}
    slug = re.sub(r"[^a-z0-9]+", "-", (name or objective).lower()).strip("-")[:40] or "project"
    folder = (root or Path.home() / "Documents" / "JARVIS Projects") / f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}"
    permissions.check("terminal.execute", "Let Claude Code build a project", f"{objective[:200]} (in {folder})")
    folder.mkdir(parents=True)
    log = (folder / "claude-log.txt").open("w", encoding="utf-8")
    try:    # edits are limited to the new folder; Claude Code refuses other commands without a person present
        proc = subprocess.Popen([exe, "-p", "--permission-mode", "acceptEdits"], cwd=folder, stdin=subprocess.PIPE,
                                stdout=log, stderr=subprocess.STDOUT, text=True, encoding="utf-8", creationflags=_NO_WINDOW)
        proc.stdin.write(objective + "\n\nBuild it completely in the current folder, so it runs by opening index.html or one clear start file.")
        proc.stdin.close()
    except OSError as exc:
        log.close()
        return {"ok": False, "message": f"Claude Code did not start: {exc}"}

    def wait() -> None:
        code = proc.wait()
        log.close()
        made = [p for p in folder.rglob("*") if p.is_file() and p.name != "claude-log.txt"]
        if code == 0 and made:
            on_done(f"Sir, {name or 'your project'} is built: {len(made)} files in {folder.name}.")
        else:
            on_done(f"Sir, Claude stopped without finishing {name or 'the project'}. The reason is in claude-log.txt in {folder.name}.")

    threading.Thread(target=wait, daemon=True, name="claude-build").start()
    return {"ok": True, "message": f"Claude is building it in {folder}. I will ring you when it is done.", "folder": str(folder)}


def blender_path() -> str | None:
    return shutil.which("blender") or _first(Path(os.environ.get("PROGRAMFILES", "C:/Program Files")).glob("Blender Foundation/Blender */blender.exe"))


def run_blender(script: str, blend_file: str, permissions, timeout: float = 600) -> dict[str, Any]:
    """Run a Python script in Blender without a window, optionally on an existing .blend file."""
    exe = blender_path()
    if not exe:
        return {"ok": False, "message": "I cannot find Blender on this computer."}
    permissions.check("terminal.execute", "Run a script in Blender", script[:400])
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        path = Path(tmp) / "jarvis_blender.py"
        path.write_text(script, encoding="utf-8")
        cmd = [exe, "--background", *([blend_file] if blend_file else []), "--python-exit-code", "3", "--python", str(path)]
        try:
            done = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, creationflags=_NO_WINDOW)
        except subprocess.TimeoutExpired:
            return {"ok": False, "message": f"Blender was still working after {timeout:.0f} seconds, so I stopped it."}
    tail = (done.stdout + "\n" + done.stderr).strip()[-1500:]
    return {"ok": done.returncode == 0, "message": ("Blender finished.\n" if done.returncode == 0 else "Blender reported an error.\n") + tail}


def run_unreal(script: str, permissions, port: int = 30010) -> dict[str, Any]:
    """Run Python in the open Unreal Editor through its Remote Control API."""
    base = f"http://127.0.0.1:{port}"
    try:
        httpx.get(base + "/remote/info", timeout=2).raise_for_status()
    except httpx.HTTPError:
        return {"ok": False, "message": "Unreal Editor is not reachable. Open the project, turn on the Remote Control API and Python Editor Script plugins, and run WebControl.StartServer in its console."}
    permissions.check("terminal.execute", "Run a script in Unreal Editor", script[:400])
    try:
        res = httpx.put(base + "/remote/object/call", timeout=120, json={
            "objectPath": "/Script/PythonScriptPlugin.Default__PythonScriptLibrary", "functionName": "ExecutePythonCommandEx",
            "parameters": {"PythonCommand": script, "ExecutionMode": "ExecuteFile", "FileExecutionScope": "Private"}})
        data = res.json()
    except (httpx.HTTPError, json.JSONDecodeError) as exc:
        return {"ok": False, "message": f"Unreal did not run the script: {exc}"}
    output = "\n".join(str(e.get("Output", "")) for e in data.get("LogOutput") or [])[-1500:]
    ok = res.status_code < 400 and bool(data.get("ReturnValue"))
    return {"ok": ok, "message": output or ("Unreal ran the script." if ok else str(data.get("errorMessage") or "Unreal refused the script."))}
