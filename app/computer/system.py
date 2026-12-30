"""Windows system control: volume, media keys, brightness, notifications, startup apps."""
from __future__ import annotations

import ctypes
import os
import subprocess
import time
from typing import Any

_IS_WIN = os.name == "nt"
if _IS_WIN:
    _user32 = ctypes.windll.user32
    VK_VOLUME_MUTE = 0xAD
    VK_VOLUME_DOWN = 0xAE
    VK_VOLUME_UP = 0xAF
    VK_MEDIA_NEXT = 0xB0
    VK_MEDIA_PREV = 0xB1
    VK_MEDIA_STOP = 0xB2
    VK_MEDIA_PLAY_PAUSE = 0xB3
    KEYEVENTF_KEYUP = 0x0002


def _tap(vk: int, times: int = 1) -> None:
    if not _IS_WIN:
        raise RuntimeError("Volume/media keys are supported on Windows only.")
    for _ in range(times):
        _user32.keybd_event(vk, 0, 0, 0)
        _user32.keybd_event(vk, 0, KEYEVENTF_KEYUP, 0)
        time.sleep(0.02)


def _run_powershell(script: str, timeout: int = 20) -> tuple[int, str, str]:
    result = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-Command", script],
        capture_output=True, text=True, timeout=timeout,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    return result.returncode, result.stdout.strip(), result.stderr.strip()


def volume(action: str, steps: int = 5, permissions=None) -> dict[str, Any]:
    """action: up | down | mute | set. steps: 1-50 (each step = 2%)."""
    if permissions:
        permissions.check("system.volume", f"Volume {action}", f"steps={steps}")
    if not _IS_WIN:
        return {"ok": False, "message": "System volume control is Windows-only."}
    action = action.lower()
    steps = max(1, min(50, int(steps)))
    if action == "mute":
        _tap(VK_VOLUME_MUTE, 1)
        return {"ok": True, "message": "Toggled system mute."}
    if action == "up":
        _tap(VK_VOLUME_UP, steps)
        return {"ok": True, "message": f"Volume up by about {steps * 2}%."}
    if action == "down":
        _tap(VK_VOLUME_DOWN, steps)
        return {"ok": True, "message": f"Volume down by about {steps * 2}%."}
    if action == "set":
        # Windows volume keys step in 2% units. Go down fully, then up to target.
        target = max(0, min(100, int(steps)))
        _tap(VK_VOLUME_DOWN, 50)
        time.sleep(0.2)
        _tap(VK_VOLUME_UP, round(target / 2))
        return {"ok": True, "message": f"Set volume to about {target}%."}
    return {"ok": False, "message": f"Unknown volume action '{action}'. Use up, down, mute or set."}


def media(action: str, permissions=None) -> dict[str, Any]:
    if permissions:
        permissions.check("system.media", f"Media {action}", action)
    if not _IS_WIN:
        return {"ok": False, "message": "Media keys are Windows-only."}
    mapping = {"play_pause": VK_MEDIA_PLAY_PAUSE, "next": VK_MEDIA_NEXT, "previous": VK_MEDIA_PREV, "stop": VK_MEDIA_STOP}
    key = mapping.get(action.lower())
    if key is None:
        return {"ok": False, "message": "Use play_pause, next, previous or stop."}
    _tap(key, 1)
    return {"ok": True, "message": f"Media {action.replace('_', ' ')} sent."}


def brightness(level: int | None = None, permissions=None) -> dict[str, Any]:
    """Get (level=None) or set display brightness on laptops that support WMI brightness."""
    if permissions and level is not None:
        permissions.check("system.volume", "Change brightness", f"level={level}")
    namespace = r"root/WMI"
    if level is None:
        script = f"(Get-CimInstance -Namespace {namespace} -ClassName WmiMonitorBrightness | Select-Object -First 1).CurrentBrightness"
        code, out, err = _run_powershell(script)
        if code == 0 and out.isdigit():
            return {"ok": True, "level": int(out), "message": f"Brightness is {out}%."}
        return {"ok": False, "message": "This display does not report a controllable brightness (common on desktop monitors)."}
    level = max(0, min(100, int(level)))
    script = (
        f"$m = Get-CimInstance -Namespace {namespace} -ClassName WmiMonitorBrightnessMethods | Select-Object -First 1; "
        f"if ($m) {{ $m | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{{Timeout=1; Brightness={level}}} | Out-Null; 'OK' }} else {{ 'NONE' }}"
    )
    try:
        code, out, err = _run_powershell(script)
    except Exception as exc:
        return {"ok": False, "message": f"Brightness control failed: {exc}"}
    if "OK" in out:
        return {"ok": True, "message": f"Brightness set to {level}%."}
    return {"ok": False, "message": "This display does not support software brightness control."}


def notify(title: str, message: str, permissions=None) -> dict[str, Any]:
    if permissions:
        permissions.check("system.notification", "Show notification", title)
    if not _IS_WIN:
        return {"ok": False, "message": "Windows notifications only."}
    # Windows toast via WinRT from PowerShell. Falls back to a message box token on failure.
    safe_title = title.replace("'", "''")
    safe_msg = message.replace("'", "''")
    script = (
        "[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] > $null; "
        "$template = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); "
        "$texts = $template.GetElementsByTagName('text'); "
        f"$texts.Item(0).AppendChild($template.CreateTextNode('{safe_title}')) > $null; "
        f"$texts.Item(1).AppendChild($template.CreateTextNode('{safe_msg}')) > $null; "
        "$toast = [Windows.UI.Notifications.ToastNotification]::new($template); "
        "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier('JARVIS MARK OMEGA').Show($toast); 'OK'"
    )
    try:
        code, out, err = _run_powershell(script, timeout=15)
        if "OK" in out:
            return {"ok": True, "message": "Notification sent."}
        return {"ok": False, "message": f"Windows did not show the notification: {err[:200] or 'unknown error'}"}
    except Exception as exc:
        return {"ok": False, "message": f"Notification failed: {exc}"}


def _run_key() -> str:
    return r"Software\Microsoft\Windows\CurrentVersion\Run"


def startup_apps() -> dict[str, Any]:
    if not _IS_WIN:
        return {"ok": False, "message": "Windows only."}
    import winreg
    out: list[dict[str, str]] = []
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _run_key()) as key:
            index = 0
            while True:
                try:
                    name, value, _ = winreg.EnumValue(key, index)
                    out.append({"name": name, "command": str(value)})
                    index += 1
                except OSError:
                    break
    except FileNotFoundError:
        pass
    lines = [f"{a['name']}: {a['command']}" for a in out] or ["(none)"]
    return {"ok": True, "apps": out, "message": "Startup apps (current user):\n" + "\n".join(lines)}


def set_startup(name: str, command: str | None, permissions=None) -> dict[str, Any]:
    """Add (command given) or remove (command None) a startup entry for the current user."""
    if not _IS_WIN:
        return {"ok": False, "message": "Windows only."}
    import winreg
    if permissions:
        permissions.check("system.startup", "Add startup app" if command else "Remove startup app", name)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _run_key()) as key:
        if command:
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, command)
            return {"ok": True, "message": f"'{name}' will start with Windows."}
        try:
            winreg.DeleteValue(key, name)
            return {"ok": True, "message": f"Removed '{name}' from startup."}
        except FileNotFoundError:
            return {"ok": False, "message": f"No startup entry named '{name}'."}


def lock_screen() -> dict[str, Any]:
    if not _IS_WIN:
        return {"ok": False, "message": "Windows only."}
    ctypes.windll.user32.LockWorkStation()
    return {"ok": True, "message": "Workstation locked."}
