"""Application launching, window management and process discovery on Windows."""
from __future__ import annotations

import ctypes
import difflib
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

import psutil

_IS_WIN = os.name == "nt"
if _IS_WIN:
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
else:  # pragma: no cover - non-Windows fallback
    user32 = None
    kernel32 = None


def _start_menu_dirs() -> list[Path]:
    dirs: list[Path] = []
    for env in ("APPDATA", "PROGRAMDATA"):
        base = os.environ.get(env)
        if base:
            p = Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
            if p.exists():
                dirs.append(p)
    return dirs


def list_installed() -> list[dict[str, str]]:
    """Scan Start Menu shortcuts. Returns [{'name', 'path'}]."""
    apps: list[dict[str, str]] = []
    seen: set[str] = set()
    for base in _start_menu_dirs():
        for path in base.rglob("*"):
            if path.suffix.lower() in (".lnk", ".url") and path.is_file():
                name = path.stem.strip()
                if name and name.lower() not in seen:
                    seen.add(name.lower())
                    apps.append({"name": name, "path": str(path)})
    apps.sort(key=lambda a: a["name"].lower())
    return apps


def find_installed(query: str, limit: int = 8) -> list[dict[str, Any]]:
    q = query.lower().strip()
    if not q:
        return []
    scored: list[tuple[float, dict]] = []
    for app in list_installed():
        name = app["name"].lower()
        score = 0.0
        if name == q:
            score = 1.0
        elif name.startswith(q):
            score = 0.9
        elif q in name:
            score = 0.75
        else:
            score = difflib.SequenceMatcher(None, q, name).ratio() * 0.7
        if score >= 0.45:
            scored.append((score, app))
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [dict(app, score=round(score, 2)) for score, app in scored[:limit]]


def list_windows() -> list[dict[str, Any]]:
    if not _IS_WIN:
        return []
    windows: list[dict[str, Any]] = []
    EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        length = user32.GetWindowTextLengthW(hwnd)
        if length == 0:
            return True
        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title:
            return True
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        exe = ""
        try:
            exe = psutil.Process(pid.value).name()
        except Exception:
            pass
        if title not in ("Program Manager", "Windows Input Experience", "Settings"):
            windows.append({"hwnd": int(hwnd), "title": title, "pid": int(pid.value), "process": exe})
        return True

    try:
        user32.EnumWindows(EnumWindowsProc(callback), 0)
    except Exception:
        return []
    return windows


def active_window() -> dict[str, Any]:
    if not _IS_WIN:
        return {"title": "", "process": "", "hwnd": 0}
    hwnd = user32.GetForegroundWindow()
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    pid = ctypes.c_ulong()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    exe = ""
    try:
        exe = psutil.Process(pid.value).name()
    except Exception:
        pass
    return {"title": buf.value.strip(), "process": exe, "pid": int(pid.value), "hwnd": int(hwnd or 0)}


def running_apps() -> list[dict[str, Any]]:
    seen: dict[str, dict[str, Any]] = {}
    for proc in psutil.process_iter(["pid", "name", "exe", "memory_info", "cpu_percent"]):
        try:
            info = proc.info
            name = info.get("name") or ""
            if not name:
                continue
            key = name.lower()
            mem = info.get("memory_info").rss if info.get("memory_info") else 0
            entry = seen.setdefault(key, {"name": name, "pids": [], "memory_mb": 0.0, "exe": info.get("exe") or ""})
            entry["pids"].append(info["pid"])
            entry["memory_mb"] += mem / (1024 * 1024)
        except Exception:
            continue
    apps = sorted(seen.values(), key=lambda a: a["memory_mb"], reverse=True)
    for app in apps:
        app["memory_mb"] = round(app["memory_mb"], 1)
    return apps


def launch(query: str, permissions=None) -> dict[str, Any]:
    """Launch by installed-app name, executable, file path or URL."""
    if permissions is not None:
        permissions.check("app.launch", f"Launch '{query}'", query)
    q = query.strip().strip('"')
    if not q:
        return {"ok": False, "message": "No application name given."}

    # Direct path
    expanded = os.path.expandvars(os.path.expanduser(q))
    if os.path.isfile(expanded):
        os.startfile(expanded)  # type: ignore[attr-defined]
        return {"ok": True, "message": f"Launched file: {expanded}", "method": "path"}
    if os.path.isdir(expanded):
        os.startfile(expanded)  # type: ignore[attr-defined]
        return {"ok": True, "message": f"Opened folder in Explorer: {expanded}", "method": "explorer"}

    # URL / protocol
    if "://" in q and not q.startswith("file:"):
        import webbrowser
        webbrowser.open(q)
        return {"ok": True, "message": f"Opened URL: {q}", "method": "url"}

    # Installed app shortcut
    matches = find_installed(q)
    if matches:
        best = matches[0]
        os.startfile(best["path"])  # type: ignore[attr-defined]
        return {"ok": True, "message": f"Launched {best['name']} (match score {best['score']}).", "method": "start_menu"}

    # Executable on PATH
    exe = shutil.which(q)
    if exe:
        subprocess.Popen([exe], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))   # the user asked to see this program
        return {"ok": True, "message": f"Started executable: {exe}", "method": "path_exe"}

    # Last resort: shell start (handles registered App Paths such as notepad)
    try:
        result = subprocess.run(["cmd", "/c", "start", "", q], capture_output=True, text=True, timeout=10,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if result.returncode == 0:
            time.sleep(1.0)
            return {"ok": True, "message": f"Asked Windows to start '{q}'.", "method": "shell"}
        return {"ok": False, "message": f"Could not launch '{q}'. Windows said: {result.stderr.strip() or 'not found'}"}
    except Exception as exc:
        return {"ok": False, "message": f"Could not launch '{q}': {exc}"}


def close_app(query: str, permissions=None) -> dict[str, Any]:
    q = query.lower().strip()
    targets: list[psutil.Process] = []
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            name = (proc.info.get("name") or "").lower()
            if name == q or name == f"{q}.exe" or q in name or difflib.SequenceMatcher(None, q, name.replace(".exe", "")).ratio() > 0.85:
                targets.append(proc)
        except Exception:
            continue
    if not targets:
        return {"ok": False, "message": f"No running process matches '{query}'."}
    names = sorted({t.info.get("name", "?") for t in targets})
    if permissions is not None:
        permissions.check("app.close", f"Close application '{query}'", f"Processes: {', '.join(names)}")
    closed, failed = 0, []
    for proc in targets:
        try:
            proc.terminate()
            closed += 1
        except Exception as exc:
            failed.append(f"{proc.info.get('name')}: {exc}")
    gone, _, _ = psutil.wait_procs(targets, timeout=4)
    msg = f"Closed {closed} process(es): {', '.join(names)}."
    if gone:
        msg += f" {len(gone)} still exiting."
    if failed:
        msg += " Failed: " + "; ".join(failed[:3])
    return {"ok": closed > 0, "message": msg}


def focus_window(query: str) -> dict[str, Any]:
    q = query.lower().strip()
    windows = list_windows()
    matches = [w for w in windows if q in w["title"].lower() or q in w["process"].lower()]
    if not matches:
        matches = sorted(windows, key=lambda w: difflib.SequenceMatcher(None, q, w["title"].lower()).ratio(), reverse=True)
        matches = [w for w in matches if difflib.SequenceMatcher(None, q, w["title"].lower()).ratio() > 0.5]
    if not matches:
        return {"ok": False, "message": f"No open window matches '{query}'."}
    target = matches[0]
    if _IS_WIN:
        user32.ShowWindow(target["hwnd"], 9)   # SW_RESTORE
        user32.SetForegroundWindow(target["hwnd"])
    time.sleep(0.3)
    now = active_window()
    ok = target["title"].split(" - ")[0].lower()[:12] in now["title"].lower() or now["pid"] == target["pid"]
    return {"ok": ok, "message": f"Focused window '{target['title']}'." if ok else f"Tried to focus '{target['title']}', but the active window is '{now['title']}'."}
