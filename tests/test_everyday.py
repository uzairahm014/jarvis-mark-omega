"""Instant commands, the JARVIS voice, silent helper programs, operating other windows, and closing the app."""
import ast
import os
import time
from pathlib import Path

import numpy as np
import pytest

from app.computer import ui_control
from app.core import everyday
from app.core.permissions import PermissionDenied
from app.voice import character
from conftest import FakeRouter

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("said, tool, args", [
    ("What's the weather like in Leeds?", "weather", {"place": "Leeds"}),
    ("Hey Jarvis, weather today", "weather", {"place": ""}),
    ("give me the latest news about space", "news", {"topic": "space"}),
    ("Good morning, Jarvis.", "briefing", {}),
    ("play back in black on youtube", "play", {"query": "back in black"}),
    ("pause the music", "media_control", {"action": "play_pause"}),
    ("set the volume to 30 percent", "system_volume", {"action": "set", "level": 30}),
    ("turn it down", "system_volume", {"action": "down"}),
    ("check my running tasks on my PC", "list_tasks", {}),
    ("remind me in half an hour to stretch", "set_reminder", {"text": "stretch", "minutes": 30}),
    ("call me when Blender is done", "watch_program", {"name": "Blender"}),
    ("change your voice", "set_voice", {"name": ""}),
    ("hide yourself", "jarvis_window", {"action": "hide"}),
    ("close yourself", "jarvis_window", {"action": "quit"}),
    ("put chrome on the left", "arrange_window", {"action": "left", "window": "chrome"}),
    ("shut down the computer", "computer_power", {"action": "shutdown"}),
])
def test_clear_requests_are_understood_instantly(ctx, said, tool, args):
    assert everyday.instant(said) == (tool, args)
    assert tool in ctx.registry.tools


@pytest.mark.parametrize("said", [
    "make a game for me using Claude", "play the video and then email it to Sam", "why is the weather so odd this year",
    "write a report about the news business", "order food from the usual place", "how do I shut down a power station",
])
def test_requests_that_need_thinking_are_left_to_the_ai(said):
    assert everyday.instant(said) is None


def test_instant_command_uses_no_ai(ctx):
    ctx.assistant.router = FakeRouter()
    ctx.monitor.latest = {"cpu": 12.0, "ram": 40.0, "gpu": {}}
    assert ctx.assistant.chat_sync("how is my computer", "voice") == "The processor is at 12 percent and memory at 40, sir."
    assert ctx.assistant.router.calls == []


def test_power_needs_a_yes(ctx, monkeypatch):
    ran = []
    monkeypatch.setattr(everyday.subprocess, "run", lambda *a, **k: ran.append(a))
    ctx.permissions.set_rule("system.power", "ask")
    ctx.permissions.set_confirm_callback(lambda request: False)
    assert not ctx.registry.execute("computer_power", {"action": "shutdown"})["ok"] and not ran


def test_copied_key_is_stored_locally_and_never_shown(ctx, monkeypatch):
    from app.computer import keyboard
    key, cleared = "gsk_" + "a1B2" * 10, []
    monkeypatch.setattr(keyboard, "get_clipboard", lambda: {"ok": True, "text": key})
    monkeypatch.setattr(keyboard, "set_clipboard", lambda text: cleared.append(text))
    monkeypatch.setattr(ctx.router, "health", lambda name: (True, "ok"))
    ctx.permissions.set_rule("security.key", "allow")
    result = ctx.registry.execute("save_copied_key")
    assert result["ok"] and key not in str(result) and cleared == [""]
    assert ctx.settings.get_api_key("groq") == key and ctx.settings.get("ai.active_provider") == "groq"


def test_risky_buttons_ask_by_their_real_name(ctx, monkeypatch):
    pressed = []

    def call(window, do, target="", text=""):
        pressed.append(do)
        return {"ok": True, "name": "Place order", "how": "invoke"}

    monkeypatch.setattr(ui_control, "target_window", lambda q="": {"title": "Shop", "hwnd": 1, "pid": 1, "process": "x"})
    monkeypatch.setattr(ui_control, "_call", call)
    ctx.permissions.set_rule("ui.commit", "ask")
    ctx.permissions.set_confirm_callback(lambda request: False)
    with pytest.raises(PermissionDenied):
        ui_control.act("click", "Place", permissions=ctx.permissions)      # asked for vaguely, judged by the button
    assert pressed == ["find"]
    ctx.permissions.set_confirm_callback(lambda request: True)
    assert ui_control.act("click", "Place", permissions=ctx.permissions)["ok"] and pressed[-1] == "click"
    ctx.permissions.set_rule("mouse_keyboard", "deny")
    pressed.clear()
    with pytest.raises(PermissionDenied):
        ui_control.act("type", "Name", "x", permissions=ctx.permissions)
    assert pressed == []


def test_voice_shaping_is_clean():
    rate = 24000
    t = np.arange(rate) / rate
    speech = 0.4 * np.sin(2 * np.pi * 140 * t) * (np.sin(2 * np.pi * 3 * t) > 0) + 0.1 * np.sin(2 * np.pi * 2500 * t)
    out = character.shape(speech, rate, 1.0)
    assert np.isfinite(out).all() and 0.5 < np.abs(out).max() <= 0.93
    assert rate <= out.size <= rate * 1.3 and np.abs(out[-200:]).max() < 0.05
    assert np.array_equal(character.shape(speech, rate, 0.0), speech)


def test_finished_voice_plays_to_the_end_without_errors(ctx, tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import sys
    import wave
    from PySide6.QtCore import QCoreApplication, Qt
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    from PySide6.QtMultimedia import QMediaDevices
    from PySide6.QtWidgets import QApplication
    from app.voice.audio_engine import SpeechPlayer
    app = QApplication.instance() or QApplication([])
    if QMediaDevices.defaultAudioOutput().isNull():
        pytest.skip("no audio output")
    path = tmp_path / "line.wav"
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(24000)
        out.writeframes((np.sin(np.arange(14400) / 20) * 9000).astype("<i2").tobytes())
    errors, ends, levels = [], [], []
    monkeypatch.setattr(sys, "excepthook", lambda *e: errors.append(e[1]))     # errors inside Qt callbacks land here
    player = SpeechPlayer(ctx.settings)
    player.finished.connect(lambda: ends.append(time.time()))
    player.level.connect(levels.append)
    began = time.time()
    assert player.play_wav(str(path), 0)
    while not ends and time.time() - began < 4:
        app.processEvents()
        time.sleep(0.01)
    assert not errors and len(ends) == 1 and ends[0] - began > 0.5 and max(levels) > 0.3


def test_helper_programs_never_open_a_window():
    """Every program JARVIS starts says how its window behaves; a forgotten one flashes on screen."""
    missing = []
    for path in (ROOT / "app").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "subprocess" and node.func.attr in ("run", "Popen", "call", "check_output", "check_call")
                    and not any(k.arg == "creationflags" for k in node.keywords)):
                missing.append(f"{path.name}:{node.lineno}")
    assert not missing


def test_monitoring_starts_no_programs(ctx, monkeypatch):
    import subprocess
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("the monitor started a program"))
    sample = ctx.monitor.sample()
    assert 0 <= sample["ram"] <= 100 and "util" in sample["gpu"]


def test_closing_the_hologram_ends_jarvis_and_opens_nothing(ctx, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QCoreApplication, QObject, Qt, Signal
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
    from PySide6.QtWidgets import QApplication, QWidget
    app = QApplication.instance() or QApplication([])
    from app.ui import shell as shell_module

    class Page(QWidget):
        exit_requested, closed = Signal(), Signal()

        def __init__(self, ctx):
            super().__init__()

        def show_fullscreen(self):
            self.show()

        def closeEvent(self, event):
            self.closed.emit()

    ended = []
    monkeypatch.setattr(shell_module, "HologramWindow", Page)
    monkeypatch.setattr(ctx, "shutdown", lambda: ended.append("services"))
    monkeypatch.setattr(QApplication, "quit", staticmethod(lambda: ended.append("app")))
    shell = shell_module.JarvisShell(ctx)
    shell.show()
    shell.hologram.close()
    app.processEvents()
    assert ended == ["services", "app"]
    assert not [w for w in app.topLevelWidgets() if w.isVisible()]
    assert not (ROOT / "app/ui/main_window.py").exists() and not (ROOT / "app/ui/views").exists()
