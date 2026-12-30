"""Reads and operates other Windows programs by the names of their buttons and fields.

Uses Windows UI Automation (the accessibility interface), so it needs no picture and no guessing of
coordinates. Password fields are never read or filled, and buttons that spend, send or delete always ask.
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import subprocess
import time
from typing import Any

from . import applications

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
RISKY = re.compile(r"\b(pay|buy|order|checkout|check out|purchase|subscribe|send|post|publish|transfer|withdraw|delete|remove|erase|"
                   r"confirm|submit|place|book|trade|sell|accept|agree|allow|install|uninstall|format|reset|sign out|log out)\b", re.I)

# Values travel in environment variables, so nothing the user or a web page says can become a command.
_SCRIPT = r"""
$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8
Add-Type -AssemblyName UIAutomationClient,UIAutomationTypes
$A=[Windows.Automation.AutomationElement]; $root=$A::FromHandle([IntPtr][int64]$env:JV_HWND)
$cond=New-Object Windows.Automation.AndCondition((New-Object Windows.Automation.PropertyCondition($A::IsOffscreenProperty,$false)),(New-Object Windows.Automation.PropertyCondition($A::IsControlElementProperty,$true)))
$req=New-Object Windows.Automation.CacheRequest; foreach($p in $A::NameProperty,$A::ControlTypeProperty,$A::IsPasswordProperty,$A::IsEnabledProperty){$req.Add($p)}
$on=$req.Activate(); try{ $all=$root.FindAll([Windows.Automation.TreeScope]::Descendants,$cond) } finally { $on.Dispose() }
$items=@(); $i=0; foreach($e in $all){ if($i -ge 700){break}; $i++; if($e.Cached.IsPassword){continue}; $items+=[pscustomobject]@{e=$e;name=[string]$e.Cached.Name;type=$e.Cached.ControlType.ProgrammaticName.Replace('ControlType.','');on=$e.Cached.IsEnabled} }
if($env:JV_DO -eq 'read'){ $items | Select-Object name,type,on | ConvertTo-Json -Compress; exit }
$want=$env:JV_TARGET.ToLower().Trim(); $kinds=if($env:JV_DO -eq 'type'){@('Edit','Document','ComboBox')}else{@('Button','MenuItem','Hyperlink','TabItem','ListItem','CheckBox','RadioButton','TreeItem','SplitButton','ComboBox','Edit','DataItem','Text','Image','Custom','Group')}
$best=$null;$top=0; foreach($x in $items){ $k=[array]::IndexOf($kinds,$x.type); if($k -lt 0 -or -not $x.on){continue}; $n=$x.name.ToLower().Trim()
 $s=if($want -and $n -eq $want){300}elseif($want -and $n.StartsWith($want)){200}elseif($want -and $n.Contains($want)){100}elseif(-not $want -and $env:JV_DO -eq 'type'){50}else{0}; if($s){$s-=$k; if($s -gt $top){$top=$s;$best=$x}} }
if(-not $best){ '{"ok":false,"why":"missing"}'; exit }
$name=$best.name; if($env:JV_DO -eq 'find'){ @{ok=$true;name=$name}|ConvertTo-Json -Compress; exit }
$e=$best.e; $o=$null
if($env:JV_DO -eq 'type'){ if($e.TryGetCurrentPattern([Windows.Automation.ValuePattern]::Pattern,[ref]$o) -and -not $o.Current.IsReadOnly){ $o.SetValue($env:JV_TEXT); $how='value' } else { $e.SetFocus(); $how='focus' } }
elseif($e.TryGetCurrentPattern([Windows.Automation.InvokePattern]::Pattern,[ref]$o)){ $o.Invoke(); $how='invoke' }
elseif($e.TryGetCurrentPattern([Windows.Automation.SelectionItemPattern]::Pattern,[ref]$o)){ $o.Select(); $how='select' }
elseif($e.TryGetCurrentPattern([Windows.Automation.TogglePattern]::Pattern,[ref]$o)){ $o.Toggle(); $how='toggle' }
elseif($e.TryGetCurrentPattern([Windows.Automation.ExpandCollapsePattern]::Pattern,[ref]$o)){ $o.Expand(); $how='expand' }
else{ $r=$e.Current.BoundingRectangle; @{ok=$true;name=$name;how='point';x=[int]($r.X+$r.Width/2);y=[int]($r.Y+$r.Height/2)}|ConvertTo-Json -Compress; exit }
@{ok=$true;name=$name;how=$how}|ConvertTo-Json -Compress
"""


def _real(window: dict[str, Any]) -> bool:
    """False for popups, overlays and windows Windows keeps hidden."""
    user32, hwnd = ctypes.windll.user32, ctypes.c_void_p(window["hwnd"])
    cloaked, box = ctypes.c_int(0), (ctypes.c_long * 4)()
    ctypes.windll.dwmapi.DwmGetWindowAttribute(hwnd, 14, ctypes.byref(cloaked), 4)
    user32.GetWindowRect(hwnd, ctypes.byref(box))
    tool = user32.GetWindowLongW(hwnd, -20) & 0x80
    minimised = bool(user32.IsIconic(hwnd))
    return not cloaked.value and not tool and (minimised or (box[2] - box[0] > 250 and box[3] - box[1] > 150))


def target_window(query: str = "") -> dict[str, Any] | None:
    """The named window, or the one the user was in before JARVIS. Windows are listed front to back."""
    me, words = os.getpid(), query.lower().strip()
    windows = [w for w in applications.list_windows() if w["pid"] != me and w["process"].lower() != "jarvis-mark-omega.exe" and _real(w)]
    if words:
        return next((w for w in windows if words in w["title"].lower() or words in w["process"].lower()), None)
    return next((w for w in windows if not ctypes.windll.user32.IsIconic(w["hwnd"])), None)


def _call(window: dict[str, Any], do: str, target: str = "", text: str = "") -> Any:
    env = dict(os.environ, JV_HWND=str(window["hwnd"]), JV_DO=do, JV_TARGET=target, JV_TEXT=text)
    done = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", _SCRIPT], env=env, capture_output=True,
                          text=True, encoding="utf-8", errors="replace", timeout=25, creationflags=_NO_WINDOW)
    if done.returncode or not done.stdout.strip():
        raise RuntimeError((done.stderr.strip().splitlines() or ["that window does not allow it"])[0][:200])
    return json.loads(done.stdout)


def read_window(query: str = "") -> dict[str, Any]:
    window = target_window(query)
    if window is None:
        return {"ok": False, "message": f"I cannot see a window{' called ' + query if query else ''}, sir."}
    try:
        items = _call(window, "read")
    except (RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "message": f"I could not read {window['title'][:60]}: {exc}"}
    seen, lines = set(), []
    for item in items if isinstance(items, list) else [items]:
        name = " ".join((item.get("name") or "").split())[:140]
        if (name or item["type"] == "Edit") and (name, item["type"]) not in seen:
            seen.add((name, item["type"]))
            lines.append(name if item["type"] == "Text" else f"[{item['type']}{'' if item.get('on') else ', off'}] {name}")
    return {"ok": True, "message": f"Window: {window['title']} ({window['process']})\n" + "\n".join(lines)[:3500]}


def act(action: str, target: str = "", text: str = "", window: str = "", permissions=None) -> dict[str, Any]:
    """action: click | type. target is the visible name of the button or field."""
    if action not in ("click", "type"):
        return {"ok": False, "message": "action must be click or type."}
    if action == "click" and not target.strip():
        return {"ok": False, "message": "Name the button to click."}
    win = target_window(window)
    if win is None:
        return {"ok": False, "message": "I cannot see that window, sir."}
    try:
        if permissions is not None:
            permissions.check("mouse_keyboard", f"{action} {target or 'text'}", win["title"])
        found = _call(win, "find" if action == "click" else "type", target, text)
        if not found.get("ok"):
            return {"ok": False, "message": f"I cannot find {target or 'a text field'} in {win['title'][:60]}, sir."}
        name = found["name"] or target
        if action == "click":
            if RISKY.search(name) and permissions is not None:      # judged by the real button, not by what was asked for
                permissions.check("ui.commit", f"Press {name}", win["title"][:80])
            found = _call(win, "click", name)
        if found.get("how") == "point":
            from . import mouse
            applications.focus_window(win["title"])
            time.sleep(0.3)
            return mouse.click(found["x"], found["y"], "left", 1, permissions)
        if found.get("how") == "focus":
            from . import keyboard
            applications.focus_window(win["title"])
            time.sleep(0.3)
            return keyboard.type_text(text, permissions=permissions)
    except (RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "message": f"{win['title'][:60]} did not allow that: {exc}"}
    return {"ok": True, "message": f"Pressed {name}." if action == "click" else f"Typed into {name or 'the field'}."}


def arrange(action: str, query: str = "") -> dict[str, Any]:
    """Minimise, maximise, restore, or put a window on the left or right half of its screen."""
    window = target_window(query)
    if window is None:
        return {"ok": False, "message": "I cannot see that window, sir."}
    user32, hwnd = ctypes.windll.user32, window["hwnd"]
    codes = {"minimise": 6, "minimize": 6, "maximise": 3, "maximize": 3, "restore": 9}
    if action in codes:
        user32.ShowWindow(hwnd, codes[action])
    elif action in ("left", "right"):
        class Rect(ctypes.Structure):
            _fields_ = [(n, ctypes.c_long) for n in ("l", "t", "r", "b")]

        class Info(ctypes.Structure):
            _fields_ = [("size", ctypes.c_ulong), ("full", Rect), ("work", Rect), ("flags", ctypes.c_ulong)]
        info = Info(size=ctypes.sizeof(Info))
        user32.MonitorFromWindow.restype = ctypes.c_void_p
        user32.GetMonitorInfoW(ctypes.c_void_p(user32.MonitorFromWindow(ctypes.c_void_p(hwnd), 2)), ctypes.byref(info))
        half = (info.work.r - info.work.l) // 2
        user32.ShowWindow(hwnd, 9)
        user32.MoveWindow(ctypes.c_void_p(hwnd), info.work.l + (half if action == "right" else 0), info.work.t, half, info.work.b - info.work.t, True)
    else:
        return {"ok": False, "message": "Use minimise, maximise, restore, left or right."}
    return {"ok": True, "message": f"Done, sir. {window['title'][:50]}."}
