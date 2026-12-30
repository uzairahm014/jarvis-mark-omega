"""PowerShell execution with permission gating and output capture."""
from __future__ import annotations

import os
import subprocess
from typing import Any

import psutil


def _is_admin_command(command: str) -> bool:
    lowered = command.lower()
    markers = ["start-process -verb runas", "runas", "reg add", "reg delete", "net user", "takeown", "icacls",
               "set-executionpolicy", "disable-", "restart-computer", "stop-computer", "format-volume", "bcdedit", "sc "]
    return any(marker in lowered for marker in markers)


DESTRUCTIVE_MARKERS = ["remove-item", "rm ", "del ", "rmdir", "rd ", "format", "shutdown", "restart-computer",
                       "stop-computer", "clear-disk", "cipher /w", "vssadmin delete", "reg delete"]


def run_command(command: str, cwd: str | None = None, timeout: int = 60, permissions=None) -> dict[str, Any]:
    command = command.strip()
    if not command:
        return {"ok": False, "message": "Empty command."}
    lowered = command.lower()
    admin = _is_admin_command(lowered)
    if permissions:
        permissions.check("terminal.admin" if admin else "terminal.execute",
                          "Run PowerShell command" + (" (may need admin rights)" if admin else ""), command)
    workdir = os.path.expanduser(cwd) if cwd else None
    if workdir and not os.path.isdir(workdir):
        return {"ok": False, "message": f"Working folder not found: {workdir}"}
    try:
        completed = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", command],
            capture_output=True, text=True, timeout=timeout, cwd=workdir, errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "message": f"Command timed out after {timeout}s: {command}"}
    except Exception as exc:
        return {"ok": False, "message": f"Could not start PowerShell: {exc}"}
    stdout = (completed.stdout or "").strip()
    stderr = (completed.stderr or "").strip()
    ok = completed.returncode == 0
    output = stdout if len(stdout) <= 3000 else stdout[:3000] + "\n... (truncated)"
    if not ok:
        detail = stderr or stdout or "no error output"
        return {"ok": False, "exit_code": completed.returncode, "stdout": stdout, "stderr": stderr,
                "message": f"Command failed (exit {completed.returncode}): {detail[:1500]}"}
    return {"ok": True, "exit_code": 0, "stdout": stdout, "stderr": stderr,
            "message": f"Command succeeded (exit 0)." + (f" Output:\n{output}" if output else " No output.")}


def check_result_success(result: dict[str, Any]) -> bool:
    return bool(result.get("ok")) and result.get("exit_code", 0) == 0


def system_uptime() -> str:
    import time
    seconds = int(time.time() - psutil.boot_time())
    hours, rem = divmod(seconds, 3600)
    minutes = rem // 60
    return f"{hours}h {minutes}m"
