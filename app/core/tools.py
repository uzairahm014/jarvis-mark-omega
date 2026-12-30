"""Tool registry: every real capability the assistant can call."""
from __future__ import annotations

import datetime
import json
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from ..ai.providers import ChatMessage, ToolCall
from ..computer import applications, browser, files, gestures, keyboard, mouse, system, terminal, trading
from ..core.events import ACTIVITY, bus
from ..core.permissions import PermissionDenied
from . import autonomy, everyday, phone_call


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., dict[str, Any]]
    category: str = "general"

    def schema(self) -> dict[str, Any]:
        return {"name": self.name, "description": self.description, "parameters": self.parameters}


def _obj(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or []}


class ToolRegistry:
    def __init__(self, services: dict[str, Any]):
        self.services = services
        self.tools: dict[str, Tool] = {}
        self._register_all()

    # -- registration helpers ---------------------------------------
    def add(self, name: str, description: str, parameters: dict[str, Any], handler: Callable[..., dict], category: str = "general") -> None:
        self.tools[name] = Tool(name, description, parameters, handler, category)

    def schemas(self) -> list[dict[str, Any]]:
        return [tool.schema() for tool in self.tools.values()]

    def execute(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        args = dict(args or {})
        tool = self.tools.get(name)
        if tool is None:
            return {"ok": False, "message": f"Unknown tool '{name}'."}
        try:
            result = tool.handler(**args)
            if not isinstance(result, dict):
                result = {"ok": True, "message": str(result)}
        except PermissionDenied as exc:
            result = {"ok": False, "denied": True, "message": str(exc)}
        except TypeError as exc:
            result = {"ok": False, "message": f"Wrong or missing arguments for {name}: {exc}"}
        except Exception as exc:
            result = {"ok": False, "message": f"{name} failed: {exc}"}
        result.setdefault("ok", False)
        result.setdefault("message", "")
        try:
            self.services["db"].record_action(name, args, result.get("message", ""))
            self.services["db"].log_audit("tool", name, "run", json.dumps(args, default=str)[:500])
        except Exception:
            pass
        return result

    # -- registration ------------------------------------------------
    def _register_all(self) -> None:
        s = self.services
        perms = s.get("permissions")
        settings = s["settings"]
        memory = s["memory"]
        router = s["router"]
        monitor = s.get("monitor")
        voice = s.get("voice")
        routines = s.get("routines")
        plugins = s.get("plugins")
        db = s["db"]
        self.perms = perms

        # ---------- applications ----------
        self.add("open_app", "Launch an application, file, folder or URL by name/path.",
                 _obj({"query": {"type": "string", "description": "Application name, file path, folder path or URL"}}, ["query"]),
                 lambda query: applications.launch(query, perms), "apps")
        self.add("close_app", "Close a running application by name (asks for confirmation).",
                 _obj({"query": {"type": "string"}}, ["query"]),
                 lambda query: applications.close_app(query, perms), "apps")
        self.add("focus_window", "Bring an open window to the front by title or process name.",
                 _obj({"query": {"type": "string"}}, ["query"]),
                 lambda query: applications.focus_window(query), "apps")
        self.add("list_windows", "List open windows with their titles and processes.",
                 _obj({}), lambda: {"ok": True, "message": "\n".join(f"{w['title']} [{w['process']}]" for w in applications.list_windows()[:30]) or "No visible windows.", "windows": applications.list_windows()}, "apps")
        self.add("list_installed_apps", "Search installed applications by name.",
                 _obj({"query": {"type": "string"}}),
                 lambda query="": {"ok": True, "message": "\n".join(f"{m['name']} ({m['score']})" for m in applications.find_installed(query)) or "No matching installed application.", "apps": applications.find_installed(query)}, "apps")
        self.add("list_running_apps", "List running applications with memory use.",
                 _obj({}),
                 lambda: {"ok": True, "message": "\n".join(f"{a['name']} — {a['memory_mb']} MB" for a in applications.running_apps()[:25]) or "No processes found."}, "apps")

        # ---------- web ----------
        self.add("open_url", "Open a website URL in the default browser.",
                 _obj({"url": {"type": "string"}}, ["url"]),
                 lambda url: browser.open_url(url, perms), "web")
        self.add("web_search", "Search the web in the user's browser (opens results page).",
                 _obj({"query": {"type": "string"}}, ["query"]),
                 lambda query: browser.search_web(query, perms), "web")
        self.add("read_webpage", "Download a webpage and return its readable text, title and links.",
                 _obj({"url": {"type": "string"}}, ["url"]),
                 lambda url: browser.fetch_page(url), "web")
        self.add("download_file", "Download a file from a URL to the Downloads folder.",
                 _obj({"url": {"type": "string"}, "dest_dir": {"type": "string"}}, ["url"]),
                 lambda url, dest_dir=None: browser.download_file(url, dest_dir, perms), "web")
        self.add("browser_tab", "Control browser tabs on the active window: new, close, reopen, next, previous, refresh, back, forward, address, bookmark, find.",
                 _obj({"action": {"type": "string"}}, ["action"]),
                 lambda action: browser.tab_shortcut(action, perms), "web")

        # ---------- mouse / keyboard ----------
        self.add("mouse_move", "Move the mouse cursor to screen coordinates.",
                 _obj({"x": {"type": "number"}, "y": {"type": "number"}}, ["x", "y"]),
                 lambda x, y: mouse.move(x, y, permissions=perms), "input")
        self.add("mouse_click", "Click the mouse. Optional coordinates; button left/right/middle; clicks 1 or 2.",
                 _obj({"x": {"type": "number"}, "y": {"type": "number"}, "button": {"type": "string"}, "clicks": {"type": "integer"}}),
                 lambda x=None, y=None, button="left", clicks=1: mouse.click(x, y, button, clicks, perms), "input")
        self.add("mouse_scroll", "Scroll the mouse wheel. Positive scrolls up, negative down.",
                 _obj({"amount": {"type": "integer"}}, ["amount"]),
                 lambda amount: mouse.scroll(amount, perms), "input")
        self.add("mouse_drag", "Drag the mouse from one point to another.",
                 _obj({"x1": {"type": "number"}, "y1": {"type": "number"}, "x2": {"type": "number"}, "y2": {"type": "number"}}, ["x1", "y1", "x2", "y2"]),
                 lambda x1, y1, x2, y2: mouse.drag(x1, y1, x2, y2, permissions=perms), "input")
        self.add("type_text", "Type text into the currently focused window.",
                 _obj({"text": {"type": "string"}}, ["text"]),
                 lambda text: keyboard.type_text(text, permissions=perms), "input")
        self.add("press_key", "Press a keyboard key (for example enter, tab, esc, backspace, f5).",
                 _obj({"key": {"type": "string"}, "presses": {"type": "integer"}}, ["key"]),
                 lambda key, presses=1: keyboard.press(key, presses, permissions=perms), "input")
        self.add("hotkey", "Press a keyboard shortcut combination, e.g. ['ctrl','c'].",
                 _obj({"keys": {"type": "array", "items": {"type": "string"}}}, ["keys"]),
                 lambda keys: keyboard.hotkey(list(keys), permissions=perms), "input")
        self.add("clipboard", "Read, write, copy selection, or paste using the clipboard. action: get|set|copy_selection|paste.",
                 _obj({"action": {"type": "string"}, "text": {"type": "string"}}, ["action"]),
                 lambda action, text="": {
                     "get": lambda: keyboard.get_clipboard(),
                     "set": lambda: keyboard.set_clipboard(text),
                     "copy_selection": lambda: keyboard.copy_selection(perms),
                     "paste": lambda: keyboard.paste_text(perms),
                 }.get(action, lambda: {"ok": False, "message": "action must be get, set, copy_selection or paste"})(), "input")

        # ---------- files ----------
        self.add("search_files", "Search for files by name under a folder (default: home folder).",
                 _obj({"query": {"type": "string"}, "root": {"type": "string"}}, ["query"]),
                 lambda query, root=None: files.search_files(query, root), "files")
        self.add("recent_files", "List recently modified files in Desktop, Documents and Downloads.",
                 _obj({"days": {"type": "number"}}),
                 lambda days=2: files.recent_files(days), "files")
        self.add("read_file", "Read a document: text, code, PDF, DOCX, XLSX or CSV.",
                 _obj({"path": {"type": "string"}}, ["path"]),
                 lambda path: files.read_document(path, permissions=perms), "files")
        self.add("write_file", "Create or overwrite a text file.",
                 _obj({"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
                 lambda path, content: files.write_file(path, content, perms), "files")
        self.add("write_document", "Create a formatted document. Extension decides the format: .md, .txt, .docx or .pdf.",
                 _obj({"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
                 lambda path, content: files.write_document(path, content, perms), "files")
        self.add("create_folder", "Create a folder (including parents).",
                 _obj({"path": {"type": "string"}}, ["path"]),
                 lambda path: files.create_folder(path, perms), "files")
        self.add("move_file", "Move a file or folder into a destination folder.",
                 _obj({"source": {"type": "string"}, "dest_dir": {"type": "string"}}, ["source", "dest_dir"]),
                 lambda source, dest_dir: files.move_path(source, dest_dir, perms), "files")
        self.add("copy_file", "Copy a file or folder into a destination folder.",
                 _obj({"source": {"type": "string"}, "dest_dir": {"type": "string"}}, ["source", "dest_dir"]),
                 lambda source, dest_dir: files.copy_path(source, dest_dir, perms), "files")
        self.add("rename_file", "Rename a file or folder in place.",
                 _obj({"path": {"type": "string"}, "new_name": {"type": "string"}}, ["path", "new_name"]),
                 lambda path, new_name: files.rename_path(path, new_name, perms), "files")
        self.add("delete_file", "Delete a file or folder (always asks for confirmation).",
                 _obj({"path": {"type": "string"}}, ["path"]),
                 lambda path: files.delete_path(path, perms), "files")
        self.add("organise_downloads", "Sort files in the Downloads folder (or given folder) into category subfolders. Use dry_run=true to preview.",
                 _obj({"folder": {"type": "string"}, "dry_run": {"type": "boolean"}}),
                 lambda folder=None, dry_run=False: files.organise_folder(folder, dry_run, perms), "files")
        self.add("find_duplicates", "Find duplicate files in a folder by content hash.",
                 _obj({"folder": {"type": "string"}}),
                 lambda folder=None: files.find_duplicates(folder, perms), "files")

        # ---------- system ----------
        self.add("system_volume", "Control volume. action: up|down|mute|set. For set, level is 0-100.",
                 _obj({"action": {"type": "string"}, "level": {"type": "integer"}}, ["action"]),
                 lambda action, level=5: system.volume("set" if action == "set" else action, level, perms), "system")
        self.add("media_control", "Control media playback: play_pause, next, previous, stop.",
                 _obj({"action": {"type": "string"}}, ["action"]),
                 lambda action: system.media(action, perms), "system")
        self.add("brightness", "Get or set display brightness (laptops / supported displays). Omit level to read it.",
                 _obj({"level": {"type": "integer"}}),
                 lambda level=None: system.brightness(level, perms), "system")
        self.add("notify", "Show a Windows notification.",
                 _obj({"title": {"type": "string"}, "message": {"type": "string"}}, ["title", "message"]),
                 lambda title, message: system.notify(title, message, perms), "system")
        self.add("startup_apps", "List, add or remove startup applications. action: list|add|remove.",
                 _obj({"action": {"type": "string"}, "name": {"type": "string"}, "command": {"type": "string"}}, ["action"]),
                 lambda action, name="", command="": system.startup_apps() if action == "list" else system.set_startup(name, command if action == "add" else None, perms), "system")
        self.add("lock_screen", "Lock the Windows workstation.",
                 _obj({}), lambda: system.lock_screen(), "system")
        self.add("run_command", "Run a PowerShell command and read its output. Use for diagnostics, scripts and automation.",
                 _obj({"command": {"type": "string"}, "cwd": {"type": "string"}}, ["command"]),
                 lambda command, cwd=None: terminal.run_command(command, cwd, permissions=perms), "system")
        self.add("get_system_status", "Get live CPU, RAM, GPU, disk, network values and the active window.",
                 _obj({}), lambda: self._system_status(), "system")
        self.add("stock_price", "Get the current price and daily change of a stock, ETF or index by ticker symbol (for example AAPL, TSLA, MSFT, ^GSPC).",
                 _obj({"symbol": {"type": "string", "description": "Ticker symbol, for example AAPL"}}, ["symbol"]),
                 lambda symbol: self._stock_price(symbol), "research")

        # ---------- trading (MetaTrader 5) ----------
        self.add("mt5_status", "Check the MetaTrader 5 terminal: connection, account, demo or live mode, balance, and the algorithmic trading switch.",
                 _obj({}), lambda: trading.status(settings), "trading")
        self.add("mt5_quote", "Read the live bid and ask price and the spread of a symbol in MetaTrader 5 (for example XAUUSD for gold).",
                 _obj({"symbol": {"type": "string"}}), lambda symbol="": trading.quote(settings, symbol), "trading")
        self.add("mt5_positions", "List open MetaTrader 5 positions with profit, stop loss and take profit.",
                 _obj({"symbol": {"type": "string"}}), lambda symbol="": trading.positions(settings, symbol), "trading")
        self.add("mt5_order", "Place a market order in MetaTrader 5 with a mandatory stop loss and take profit. side: buy|sell. sl_usd and tp_usd are price distances in USD (gold: 1.00 = 1 USD per ounce). Needs trading turned on in Settings -> Trading.",
                 _obj({"side": {"type": "string"}, "symbol": {"type": "string"}, "volume": {"type": "number"},
                       "sl_usd": {"type": "number"}, "tp_usd": {"type": "number"}}, ["side"]),
                 lambda side, symbol="", volume=0.0, sl_usd=0.0, tp_usd=0.0: trading.order(settings, perms, side, symbol, volume, sl_usd, tp_usd), "trading")
        self.add("mt5_close_all", "Close every open MetaTrader 5 position (for one symbol, or all symbols).",
                 _obj({"symbol": {"type": "string"}}), lambda symbol="": trading.close_all(settings, perms, symbol), "trading")
        self.add("mt5_autotrade", "Start, stop or check the autonomous MetaTrader 5 trader: EMA fast/slow cross on closed bars (default XAUUSD M5), one position at a time, mandatory stop loss and take profit. action: start|stop|status.",
                 _obj({"action": {"type": "string"}, "symbol": {"type": "string"}}, ["action"]),
                 lambda action, symbol="": self._autotrade(action, symbol), "trading")

        # ---------- hand gestures + phone call ----------
        self.add("hand_gestures", "Webcam hand gesture link: point with one finger to move the mouse cursor, close the hand to click. action: start|stop|status|scan (scan only reads one picture and reports the hand).",
                 _obj({"action": {"type": "string"}}, ["action"]), lambda action: self._hand_gestures(action), "system")
        self.add("call_me", "Call your phone and speak a message (needs Twilio call alerts set up in config.json and secrets.json).",
                 _obj({"message": {"type": "string"}}, ["message"]),
                 lambda message: phone_call.place_call(settings, message, perms), "system")
        self.add("phone_control", "Control the paired JARVIS phone app (Android / iPhone): make the phone speak text, show a notification, vibrate, open a web address or an app on the phone, open a call or a message, switch the torch, or set a timer. action: say|call (ring the phone like an incoming call and speak)|notify|vibrate|open_url|open_app|dial|sms|flashlight|timer. value: text, URL, app name, phone number or timer seconds. body: message text for sms. on: true/false for flashlight. kind: soft|double|success for vibrate.",
                 _obj({"action": {"type": "string"}, "value": {"type": "string"}, "body": {"type": "string"},
                       "on": {"type": "boolean"}, "kind": {"type": "string"}}, ["action"]),
                 lambda action, value="", body="", on=True, kind="double": self._phone_control(action, value, body, on, kind), "system")

        # ---------- memory ----------
        self.add("memory_save", "Save a durable fact, preference, project detail or instruction about the user.",
                 _obj({"content": {"type": "string"}, "category": {"type": "string"}, "importance": {"type": "integer"}}, ["content"]),
                 lambda content, category="general", importance=3: self._memory_save(content, category, importance), "memory")
        self.add("memory_search", "Search saved memories by meaning.",
                 _obj({"query": {"type": "string"}}, ["query"]),
                 lambda query: {"ok": True, "message": "\n".join(f"[{m['id']}] ({m['category']}) {m['content']}" for m in memory.search(query)) or "No matching memories."}, "memory")
        self.add("memory_list", "List saved memories, optionally filtered by category.",
                 _obj({"category": {"type": "string"}}),
                 lambda category=None: {"ok": True, "message": "\n".join(f"[{m['id']}] ({m['category']}) {m['content']}" for m in memory.list(category)[:40]) or "No memories saved yet."}, "memory")
        self.add("memory_delete", "Delete one saved memory by ID.",
                 _obj({"id": {"type": "integer"}}, ["id"]),
                 lambda id: {"ok": memory.delete(int(id)), "message": f"Deleted memory {id}." if memory.delete(int(id)) else f"No memory with id {id}."}, "memory")

        # ---------- vision ----------
        self.add("look_at_screen", "Capture the user's screen and analyse it with the vision model. Use for 'what am I looking at', errors, explaining the current app.",
                 _obj({"question": {"type": "string"}}),
                 lambda question="What am I looking at?": self._look_screen(question), "vision")
        self.add("look_through_webcam", "Capture a webcam image and describe what is in front of the camera using the vision model.",
                 _obj({"question": {"type": "string"}}),
                 lambda question="What is in front of me?": self._look_webcam(question), "vision")
        self.add("camera_control", "Start, stop or check the webcam stream. action: start|stop|status.",
                 _obj({"action": {"type": "string"}}, ["action"]),
                 lambda action: self._camera_control(action), "vision")

        # ---------- agent / research ----------
        self.add("start_agent_task", "Start a long-running background task for complex multi-step jobs (research reports, organising many files, building things). Returns immediately with a task ID.",
                 _obj({"objective": {"type": "string"}, "title": {"type": "string"}}, ["objective"]),
                 lambda objective, title="": self._start_task(objective, title), "agent")
        self.add("research_topic", "Research a topic on the live web and produce a cited report saved as Markdown, PDF and DOCX.",
                 _obj({"topic": {"type": "string"}}, ["topic"]),
                 lambda topic: self._research(topic), "agent")

        # ---------- routines ----------
        self.add("create_routine", "Create an automation routine. trigger examples: {\"type\":\"daily\",\"time\":\"08:00\"}, {\"type\":\"once\",\"at\":\"2026-01-01T09:00\"}, {\"type\":\"interval\",\"minutes\":60}, {\"type\":\"app\",\"process\":\"chrome.exe\"}, {\"type\":\"folder\",\"path\":\"C:/Users/me/Downloads\"}. actions: list of {\"tool\":\"speak|notify|open_app|open_url|start_task|memory_save|lock_screen\",\"args\":{...}}.",
                 _obj({"name": {"type": "string"}, "trigger": {"type": "object"}, "actions": {"type": "array", "items": {"type": "object"}}}, ["name", "trigger", "actions"]),
                 lambda name, trigger, actions: self._create_routine(name, trigger, actions), "automation")
        self.add("list_routines", "List automation routines and reminders.",
                 _obj({}), lambda: self._list_routines(), "automation")
        self.add("set_reminder", "Set a reminder. Give either 'minutes' from now or an ISO date-time in 'at'.",
                 _obj({"text": {"type": "string"}, "minutes": {"type": "number"}, "at": {"type": "string"}}, ["text"]),
                 lambda text, minutes=None, at=None: self._set_reminder(text, minutes, at), "automation")

        # ---------- plugins ----------
        self.add("plugin_list", "List available plugins.",
                 _obj({}),
                 lambda: {"ok": True, "message": "\n".join(f"{p['name']} v{p['version']} — {p['description']} ({'enabled' if p['enabled'] else 'disabled'})" for p in plugins.list()) or "No plugins installed."} if plugins else {"ok": False, "message": "Plugins unavailable."}, "plugins")
        self.add("plugin_run", "Run an installed plugin with optional JSON arguments.",
                 _obj({"name": {"type": "string"}, "args": {"type": "object"}}, ["name"]),
                 lambda name, args=None: plugins.run(name, args or {}) if plugins else {"ok": False, "message": "Plugins unavailable."}, "plugins")

        # ---------- jobs JARVIS takes over ----------
        self.watcher = autonomy.Watcher(self.ring_phone)
        self.add("watch_program", "Watch a running program (render, build, download, game, export) and ring the user's phone when it finishes. Use for 'call me when X is done'. until: auto|exit|idle.",
                 _obj({"name": {"type": "string", "description": "process or program name"}, "until": {"type": "string"}}, ["name"]),
                 lambda name, until="auto": self.watcher.add(name, until), "jobs")
        self.add("watch_list", "List or cancel the programs being watched. action: list|cancel.",
                 _obj({"action": {"type": "string"}}),
                 lambda action="list": {"ok": True, "message": f"Stopped watching {self.watcher.cancel()} program(s)."} if action == "cancel" else
                 {"ok": True, "message": "\n".join(f"{j['name']} ({j['until']})" for j in self.watcher.list()) or "I am not watching anything."}, "jobs")
        self.add("browser_history", "Find a web page or video the user visited before, by words and age in days. Set videos_only for 'the video I watched'.",
                 _obj({"query": {"type": "string"}, "days": {"type": "number"}, "videos_only": {"type": "boolean"}}),
                 lambda query="", days=14, videos_only=False: self._browser_history(query, days, videos_only), "web")
        self.add("build_with_claude", "Have Claude Code build a game, website or program in a new folder, in the background. Rings the user when done.",
                 _obj({"objective": {"type": "string", "description": "complete description of what to build"}, "name": {"type": "string"}}, ["objective"]),
                 lambda objective, name="": autonomy.build_with_claude(objective, name, perms, self.ring_phone), "jobs")
        self.add("blender_script", "Run a Blender Python (bpy) script without a window, to model, render or export. Save results with an absolute path in the script.",
                 _obj({"script": {"type": "string"}, "blend_file": {"type": "string"}}, ["script"]),
                 lambda script, blend_file="": autonomy.run_blender(script, blend_file, perms), "creative")
        self.add("unreal_script", "Run a Python script in the open Unreal Editor.",
                 _obj({"script": {"type": "string"}}, ["script"]),
                 lambda script: autonomy.run_unreal(script, perms), "creative")
        self.add("link_phone", "Let the user's phone connect to this computer over the home network: opens the link and gives the pairing code to say aloud.",
                 _obj({}), lambda: self._link_phone(), "phone")

        everyday.register(self, _obj)

        # ---------- task control ----------
        self.add("list_tasks", "List background agent tasks and their status.",
                 _obj({}),
                 lambda: self._list_tasks(), "agent")
        self.add("control_task", "Pause, resume or cancel a background task by ID. action: pause|resume|cancel.",
                 _obj({"task_id": {"type": "string"}, "action": {"type": "string"}}, ["task_id", "action"]),
                 lambda task_id, action: self._control_task(task_id, action), "agent")

    # -- handlers needing extra logic ---------------------------------
    def ring_phone(self, message: str) -> None:
        """Tell the user something finished: ring the phone, and say it on this computer too."""
        remote = self.services.get("remote")
        if remote is not None:
            remote.push_phone_command("call", text=message[:400])
        bus.emit(ACTIVITY, message)
        bus.emit("jarvis.announce", message)
        bus.emit("notify", {"title": "J.A.R.V.I.S.", "message": message})

    def _browser_history(self, query: str, days: float, videos_only: bool) -> dict[str, Any]:
        self.perms.check("files.read", "Search the browser history", query)
        return autonomy.browser_history(query, days, videos_only)

    def _link_phone(self) -> dict[str, Any]:
        remote, settings = self.services.get("remote"), self.services["settings"]
        if remote is None:
            return {"ok": False, "message": "The phone link is unavailable."}
        if not remote.phone_ready:
            self.perms.check("security.link", "Open this computer to your phone on the home network", "Only devices with the pairing code can connect.")
            settings.set("remote.enabled", True)
            settings.set("remote.host", "0.0.0.0")
            remote.stop()
            ok, message = remote.start()
            if not ok:
                return {"ok": False, "message": message}
        code = remote.rotate_pairing_code()
        return {"ok": True, "message": f"The code is {', '.join(code)}. On the phone say: Jarvis, link my computer. The code works for ten minutes.", "code": code}

    def _system_status(self) -> dict[str, Any]:
        monitor = self.services.get("monitor")
        if monitor is None:
            return {"ok": False, "message": "Monitor is not running."}
        sample = monitor.snapshot()
        gpu = sample.get("gpu") or {}
        lines = [
            f"CPU: {sample.get('cpu')}% ({sample.get('cpu_count')} threads)",
            f"RAM: {sample.get('ram')}% ({sample.get('ram_used_gb')} / {sample.get('ram_total_gb')} GB)",
        ]
        if gpu.get("available"):
            lines.append(f"GPU: {gpu.get('name')} — {gpu.get('util')}% util, {gpu.get('temp')}°C, VRAM {gpu.get('mem_used_mb')}/{gpu.get('mem_total_mb')} MB")
        else:
            lines.append("GPU: no NVIDIA GPU data available")
        disk = sample.get("disk") or {}
        lines.append(f"Disk: {disk.get('percent')}% used ({disk.get('used_gb')} / {disk.get('total_gb')} GB)")
        lines.append(f"Network: {sample.get('net_down_kbps')} KB/s down, {sample.get('net_up_kbps')} KB/s up")
        window = sample.get("active_window") or {}
        lines.append(f"Active window: {window.get('title')} ({window.get('process')})")
        spoken = f"The processor is at {sample.get('cpu') or 0:.0f} percent and memory at {sample.get('ram') or 0:.0f}"
        if gpu.get("available"):
            spoken += f", with the graphics card at {gpu.get('util') or 0:.0f} percent and {gpu.get('temp') or 0:.0f} degrees"
        return {"ok": True, "message": "\n".join(lines), "spoken": spoken + ", sir."}

    def _stock_price(self, symbol: str) -> dict[str, Any]:
        import httpx

        sym = "".join(ch for ch in str(symbol).upper().strip() if ch.isalnum() or ch in ".-^=")[:16]
        if not sym:
            return {"ok": False, "message": "Give a stock symbol, for example AAPL."}
        try:
            res = httpx.get(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}",
                params={"range": "1d", "interval": "1d"},
                headers={"User-Agent": "Mozilla/5.0 (JARVIS MARK OMEGA)"}, timeout=12.0,
            )
            res.raise_for_status()
            meta = res.json()["chart"]["result"][0]["meta"]
            price = meta.get("regularMarketPrice")
            prev = meta.get("chartPreviousClose") or meta.get("previousClose")
            currency = meta.get("currency", "")
            if price is None:
                raise ValueError("no price in the reply")
            price = float(price)
            change = (price - float(prev)) if prev else None
            pct = (change / float(prev) * 100.0) if prev else None
            arrow = "▲" if (change or 0) > 0 else ("▼" if (change or 0) < 0 else "■")
            message = f"{sym}: {price:,.2f} {currency}".strip()
            if change is not None:
                message += f"  {arrow} {change:+,.2f} ({pct:+.2f}%)"
            return {"ok": True, "message": message, "symbol": sym, "price": price, "currency": currency,
                    "change": change, "change_percent": pct}
        except Exception as exc:
            return {"ok": False, "message": f"Could not read the price for {sym}: {exc}"}

    def _autotrade(self, action: str, symbol: str = "") -> dict[str, Any]:
        trader = trading.get_autotrader(self.services["settings"], self.perms)
        action = str(action).strip().lower()
        if action == "start":
            return trader.start(symbol)
        if action == "stop":
            return trader.stop()
        if action == "status":
            return trader.status()
        return {"ok": False, "message": "action must be start, stop or status."}

    def _hand_gestures(self, action: str) -> dict[str, Any]:
        ctl = gestures.get_controller(self.services["settings"])
        action = str(action).strip().lower()
        if action == "start":
            self.perms.check("gestures.control", "Start hand gesture mouse control", "webcam")
            return ctl.start()
        if action == "stop":
            return ctl.stop()
        if action == "status":
            return ctl.status()
        if action == "scan":
            self.perms.check("webcam", "Read a hand gesture from the webcam", "")
            return ctl.scan()
        return {"ok": False, "message": "action must be start, stop, status or scan."}

    def _phone_control(self, action: str, value: str = "", body: str = "", on: bool = True, kind: str = "double") -> dict[str, Any]:
        remote = self.services.get("remote")
        if remote is None:
            return {"ok": False, "message": "Remote service unavailable."}
        act = str(action or "").strip().lower()
        text = str(value or "").strip()
        if act in ("say", "notify") and not text:
            return {"ok": False, "message": f"Give the text for phone action '{act}'."}
        if act == "say":
            return remote.push_phone_command("say", text=text[:500])
        if act == "notify":
            return remote.push_phone_command("notify", text=text[:300])
        if act == "call":
            return remote.push_phone_command("call", text=(text or "This is Jarvis, sir.")[:400])
        if act == "vibrate":
            return remote.push_phone_command("vibrate", kind=str(kind or "double")[:20])
        if act == "open_url":
            if not text:
                return {"ok": False, "message": "Give the web address to open on the phone."}
            return remote.push_phone_command("open_url", url=text[:500])
        if act == "open_app":
            if not text:
                return {"ok": False, "message": "Give the app name to open on the phone."}
            return remote.push_phone_command("open_app", name=text[:120])
        if act == "dial":
            if not text:
                return {"ok": False, "message": "Give the phone number to call."}
            return remote.push_phone_command("dial", number=text[:40])
        if act == "sms":
            if not text:
                return {"ok": False, "message": "Give the phone number to message."}
            return remote.push_phone_command("sms", number=text[:40], body=str(body or "")[:500])
        if act == "flashlight":
            return remote.push_phone_command("flashlight", on=bool(on))
        if act == "timer":
            try:
                seconds = max(1, int(float(text or 60)))
            except Exception:
                return {"ok": False, "message": "Give the timer length in seconds."}
            return remote.push_phone_command("timer", seconds=seconds)
        return {"ok": False, "message": "action must be one of: say, notify, vibrate, open_url, open_app, dial, sms, flashlight, timer."}

    def _memory_save(self, content: str, category: str = "general", importance: int = 3) -> dict[str, Any]:
        memory = self.services["memory"]
        existing = memory.search(content, limit=1)
        if existing and existing[0].get("score", 0) > 0.85 and existing[0]["content"].strip().lower() == content.strip().lower():
            return {"ok": True, "message": "Already remembered."}
        new_id = memory.save(content, category, importance, source="assistant")
        return {"ok": True, "message": f"Saved to memory (#{new_id}, {category}).", "id": new_id}

    def _look_screen(self, question: str) -> dict[str, Any]:
        from ..vision import screen
        settings = self.services["settings"]
        perms = self.services["permissions"]
        capture = screen.capture(settings=settings, permissions=perms)
        if not capture.get("ok"):
            return capture
        # Automatic "what am I looking at" prefers the cheap vision path.
        question = question or "What am I looking at?"
        return screen.analyze(capture["path"], question, self.services["router"])

    def _look_webcam(self, question: str) -> dict[str, Any]:
        from ..vision import screen
        webcam = self.services.get("webcam_stream")
        perms = self.services["permissions"]
        settings = self.services["settings"]
        if webcam is None:
            return {"ok": False, "message": "Webcam service unavailable."}
        was_running = webcam.running
        if not was_running:
            perms.check("webcam", "Open webcam for a photo", question)
            if not webcam.start():
                return {"ok": False, "message": webcam.error or "Webcam could not start."}
            time.sleep(1.5)
        try:
            captured = webcam.capture_image(settings, None if was_running else None)
            if not captured.get("ok"):
                return captured
            return screen.analyze(captured["path"], question, self.services["router"])
        finally:
            if not was_running:
                webcam.stop()

    def _camera_control(self, action: str) -> dict[str, Any]:
        from ..core.events import bus
        action = action.lower()
        target = "camera.start" if action == "start" else "camera.stop" if action == "stop" else "camera.status"
        bus.emit(target, None)
        return {"ok": True, "message": f"Camera {action} requested."}

    def _start_task(self, objective: str, title: str = "") -> dict[str, Any]:
        agent = self.services.get("agent")
        if agent is None:
            return {"ok": False, "message": "Agent engine unavailable."}
        task = agent.create_task(objective, title)
        return {"ok": True, "task_id": task["id"], "message": f"Background task started: '{task['title']}' (ID {task['id']}). Track it in the Tasks panel."}

    def _research(self, topic: str) -> dict[str, Any]:
        engine = self.services.get("research")
        if engine is None:
            return {"ok": False, "message": "Research engine unavailable."}
        result = engine.research(topic, progress=lambda text: bus.emit(ACTIVITY, text))
        if not result.get("ok"):
            return result
        return {"ok": True, "message": result["message"], "report": result["markdown"], "paths": result["paths"],
                "sources": result["sources"], "verification": result["verification"]}

    def _create_routine(self, name: str, trigger: Any, actions: Any) -> dict[str, Any]:
        routines = self.services.get("routines")
        if routines is None:
            return {"ok": False, "message": "Automation unavailable."}
        if isinstance(trigger, str):
            trigger = json.loads(trigger)
        if isinstance(actions, str):
            actions = json.loads(actions)
        try:
            routine_id = routines.add(name, trigger, actions)
        except Exception as exc:
            return {"ok": False, "message": str(exc)}
        return {"ok": True, "message": f"Routine '{name}' created (#{routine_id})."}

    def _list_routines(self) -> dict[str, Any]:
        routines = self.services.get("routines")
        if routines is None:
            return {"ok": False, "message": "Automation unavailable."}
        items = routines.list()
        lines = [f"#{r['id']} {routines.describe(r)}" + ("" if r["enabled"] else " [disabled]") for r in items]
        reminders = routines.reminders()
        for rem in reminders:
            due = datetime.datetime.fromtimestamp(rem["due_at"]).strftime("%Y-%m-%d %H:%M")
            lines.append(f"Reminder: {rem['text']} at {due}")
        return {"ok": True, "message": "\n".join(lines) or "No routines or reminders."}

    def _set_reminder(self, text: str, minutes: Any = None, at: Any = None) -> dict[str, Any]:
        routines = self.services.get("routines")
        if routines is None:
            return {"ok": False, "message": "Automation unavailable."}
        due: float | None = None
        if minutes is not None:
            try:
                due = time.time() + float(minutes) * 60
            except Exception:
                due = None
        elif at:
            try:
                due = datetime.datetime.fromisoformat(str(at)).timestamp()
            except Exception:
                return {"ok": False, "message": "Use ISO format for 'at', e.g. 2026-01-31T18:00."}
        if due is None:
            return {"ok": False, "message": "Give 'minutes' or 'at'."}
        rid = routines.add_reminder(text, due)
        when = datetime.datetime.fromtimestamp(due).strftime("%Y-%m-%d %H:%M")
        return {"ok": True, "message": f"Reminder set for {when}: {text}", "id": rid}

    def _list_tasks(self) -> dict[str, Any]:
        agent = self.services.get("agent")
        if agent is None:
            return {"ok": False, "message": "Agent engine unavailable."}
        tasks = agent.list_tasks()
        if not tasks:
            return {"ok": True, "message": "No background tasks yet, sir."}
        return {"ok": True, "message": "\n".join(f"[{t['id']}] {t['status']}: {t['title']} (step {t['current_step']}/{max(1, len(t['plan']))})" for t in tasks)}

    def _control_task(self, task_id: str, action: str) -> dict[str, Any]:
        agent = self.services.get("agent")
        if agent is None:
            return {"ok": False, "message": "Agent engine unavailable."}
        action = action.lower()
        if action == "pause":
            return agent.pause(task_id)
        if action == "resume":
            return agent.resume(task_id)
        if action == "cancel":
            return agent.cancel(task_id)
        return {"ok": False, "message": "action must be pause, resume or cancel."}


# Results of these tools are already complete spoken answers, so a slow free model need not repeat them.
SPOKEN_RESULTS = {"open_app", "open_url", "web_search", "system_volume", "media_control", "brightness", "notify", "lock_screen",
                  "set_reminder", "memory_save", "get_system_status", "mt5_status", "mt5_quote", "mt5_positions", "start_agent_task", "watch_program", "watch_list", "build_with_claude", "link_phone",
                  "phone_control", "stock_price", "focus_window", "control_task", "create_routine", "list_tasks", "close_app", "weather", "set_town", "news", "briefing", "play",
                  "arrange_window", "computer_power", "set_voice", "jarvis_window", "save_copied_key", "update_self"}
# Always offered to a model with a small request limit; the rest are added by relevance.
CORE_TOOLS = ["open_app", "open_url", "read_webpage", "search_files", "read_file", "write_file", "run_command", "list_tasks", "start_agent_task"]
_HINTS = {"window_act": "click press button tap fill type field form menu app window select", "window_read": "read window button app what says click press fill order",
          "play": "play song music video listen youtube", "weather": "weather rain cold hot temperature forecast", "news": "news headlines happening",
          "watch_program": "call me when done finished finish ready rams render rendering ring tell notify download export",
          "browser_history": "video watched visited page site week ago yesterday history article saw",
          "build_with_claude": "make build create game website app program code claude", "write_document": "csv report document spreadsheet pdf word",
          "phone_control": "phone message text call love torch", "blender_script": "blender model render 3d", "unreal_script": "unreal engine level editor",
          "stock_price": "stock stocks share shares price", "look_at_screen": "screen looking see error", "link_phone": "link pair connect phone",
          "system_volume": "volume louder quieter sound mute", "media_control": "music song pause play skip next", "research_topic": "research investigate report compare",
          "set_reminder": "remind reminder later", "get_system_status": "cpu gpu ram memory temperature status running hard busy slow working hot load performance", "list_running_apps": "running open programs apps tasks",
          "memory_save": "remember usual always prefer", "memory_search": "usual normally favourite remember place order"}


def select_tools(schemas: list[dict[str, Any]], text: str, budget: int) -> list[dict[str, Any]]:
    """Choose the most relevant tools whose descriptions fit in `budget` characters."""
    asked = set(re.findall(r"[a-z0-9]{3,}", text.lower()))

    described = {t["name"]: set(re.findall(r"[a-z0-9]{4,}", t["description"].lower())) for t in schemas}
    # a word found in many descriptions ("computer", "user") says little; a rare one says a lot
    spread = {w: sum(w in words for words in described.values()) for w in asked}

    def score(tool: dict[str, Any]) -> float:
        name = set(tool["name"].split("_"))
        hints = set(_HINTS.get(tool["name"], "").split())
        rare = sum(2 / spread[w] for w in asked & described[tool["name"]])
        return 4 * len(asked & hints) + 3 * len(asked & name) + rare + (2.5 if tool["name"] in CORE_TOOLS else 0)

    chosen, used = [], 0
    for tool in sorted(schemas, key=score, reverse=True):
        size = len(json.dumps(tool)) + 45
        if used + size <= budget:
            chosen.append(tool)
            used += size
    return chosen


# ---------------------------------------------------------------------------
def run_tool_loop(router, registry: ToolRegistry, role: str, messages: list[ChatMessage],
                  max_iterations: int = 8, activity: Callable[[str], None] | None = None,
                  tools_enabled: bool = True, temperature: float | None = None,
                  cancel_event: Any = None) -> tuple[str, list[ChatMessage]]:
    """Run an LLM <-> tool loop. Returns (final_text, full message list)."""
    working = list(messages)
    schemas = registry.schemas() if tools_enabled else None
    final_text = ""
    small = 0
    if schemas and hasattr(router, "resolve"):
        try:
            small = int(getattr(router.resolve(role)[0], "max_request_chars", 0) or 0)
        except Exception:
            small = 0
    if small:
        request = " ".join(m.text() for m in working if m.role == "user")[-1500:]
        schemas = select_tools(schemas, request, small // 2)
    for iteration in range(max_iterations):
        if cancel_event is not None and cancel_event.is_set():
            final_text = "Stopped at your request."
            break
        response = router.complete(role, working, tools=schemas, temperature=temperature)
        if response.tool_calls:
            working.append(ChatMessage("assistant", response.content or "", tool_calls=[
                {"id": tc.id, "name": tc.name, "arguments": tc.arguments} for tc in response.tool_calls
            ]))
            spoken: list[str] = []
            for call in response.tool_calls:
                if cancel_event is not None and cancel_event.is_set():
                    break
                if activity:
                    activity(f"Using {call.name.replace('_', ' ')}...")
                result = registry.execute(call.name, call.arguments)
                message_text = str(result.get("message", ""))
                if len(message_text) > 4000:
                    message_text = message_text[:4000] + "\n... (truncated)"
                payload = {"ok": result.get("ok", False), "message": message_text}
                if call.name in SPOKEN_RESULTS:
                    spoken.append(str(result.get("spoken") or message_text))
                working.append(ChatMessage("tool", json.dumps(payload, default=str)[:6000], tool_call_id=call.id, name=call.name))
                if activity:
                    activity(f"{call.name.replace('_', ' ')}: {'done' if result.get('ok') else 'failed'}")
            if small and spoken and len(spoken) == len(response.tool_calls):
                final_text = " ".join(spoken)
                working.append(ChatMessage("assistant", final_text))
                break
            if iteration == max_iterations - 1:
                # Force a final answer with no more tools.
                final = router.complete(role, working + [ChatMessage("user", "Stop using tools and give the final answer now.")], tools=None, temperature=temperature)
                final_text = final.content.strip() or "I reached the step limit before finishing. Check the activity log for what was completed."
                working.append(ChatMessage("assistant", final_text))
            continue
        final_text = response.content or ""
        working.append(ChatMessage("assistant", final_text))
        break
    if not final_text and working and working[-1].role == "tool":
        final_text = "I could not complete that within the step limit. Check the activity log for details."
    return final_text, working
