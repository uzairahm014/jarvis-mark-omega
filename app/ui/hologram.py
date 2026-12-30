"""Full-screen hologram mode for the PC.

Loads the same local page that the phone apps use (mobile/web) inside QtWebEngine and
connects it to the real PC services with a QWebChannel bridge: speech input and output,
the full assistant (tools included), the camera hand gestures, and app launching.
"""
from __future__ import annotations

import logging
import socket
import threading
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QFile, QObject, Qt, QUrl, Signal, Slot
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWebChannel import QWebChannel
from PySide6.QtWebEngineCore import QWebEngineScript, QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QVBoxLayout, QWidget

from ..core.events import TRANSCRIPT, bus

log = logging.getLogger("jarvis.hologram")


def web_dir() -> Path:
    """Folder with index.html, style.css, holo.js and brain.js (works frozen or from source)."""
    import sys
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[2]))
    return base / "mobile" / "web"


def _bridge_js() -> str:
    """qwebchannel.js plus a small adapter that gives the page its window.JarvisNative bridge."""
    handle = QFile(":/qtwebchannel/qwebchannel.js")
    source = ""
    if handle.open(QFile.OpenModeFlag.ReadOnly):
        source = bytes(handle.readAll()).decode("utf-8", "replace")
        handle.close()
    adapter = r"""
(function(){
  if (window.__jarvisPcSetup) return;
  window.__jarvisPcSetup = true;
  var queue = [], bridge = null;
  function flush(){
    if (!bridge) return;
    while (queue.length){ try { bridge.post(queue.shift()); } catch (e) { break; } }
  }
  window.JarvisNative = { post: function(s){
    s = String(s);
    if (bridge){ try { bridge.post(s); } catch (e) {} } else { queue.push(s); }
  }};
  function connect(){
    if (!(window.qt && window.qt.webChannelTransport)) { setTimeout(connect, 40); return; }
    try {
      new QWebChannel(window.qt.webChannelTransport, function(ch){
        bridge = ch.objects.jarvis;
        bridge.event.connect(function(s){ try { window.jarvisNative(String(s)); } catch (e) {} });
        flush();
      });
    } catch (e) { setTimeout(connect, 120); }
  }
  connect();
})();
"""
    return source + "\n" + adapter


class HologramBridge(QObject):
    """Handles commands from the page and sends events back to it."""

    event = Signal(str)
    _synth_done = Signal(int, int, str, str, str)   # generation, request id, path, engine, error
    _ask_done = Signal(int, str, str)               # request id, reply, error
    _open_done = Signal(int, bool, str)
    _frame_ready = Signal(object, int, int)
    _confirm_asked = Signal(object)
    _announced = Signal(str)

    def __init__(self, ctx, window: "HologramWindow"):
        super().__init__(window)
        self.ctx = ctx
        self.window = window
        self.settings = ctx.settings
        self.voice = ctx.voice
        self._speak_generation = 0
        self._pending_speak: tuple[int, int] | None = None
        self._prev_on_frame = None
        self._last_gesture_at = 0.0
        self._last_level = 0.0
        self._voice_started = False
        self._unsubscribers: list[Any] = []
        self._synth_done.connect(self._play_synth)
        self._ask_done.connect(self._on_ask_done)
        self._open_done.connect(self._on_open_done)
        self._frame_ready.connect(self._on_frame_ready)
        if self.voice is not None:
            self.voice.player.finished.connect(self._on_play_finished)
        self._confirm_asked.connect(self._on_confirm_asked)
        self._announced.connect(lambda text: self._send({"type": "announce", "text": text}))
        self._confirm: dict | None = None
        self._old_confirm = ctx.permissions.confirm_callback
        ctx.permissions.set_confirm_callback(self._confirm_from_worker)
        # The page passes commands to the assistant itself. Without this, every sentence ran twice.
        self._old_on_text = getattr(self.voice, "on_text", None)
        if self.voice is not None:
            self.voice.on_text = None
        self._unsubscribers.append(bus.on("jarvis.announce", lambda text: self._announced.emit(str(text))))
        self._unsubscribers.append(bus.on(TRANSCRIPT, self._on_transcript))
        self._unsubscribers.append(bus.on("audio.level", self._on_level))

    # -- helpers -----------------------------------------------------
    def _send(self, payload: dict) -> None:
        import json
        self.event.emit(json.dumps(payload))

    def _reply(self, request_id: int, ok: bool, data: Any = None, error: str = "") -> None:
        self._send({"type": "reply", "id": request_id, "ok": bool(ok),
                    "data": data if data is not None else {}, "error": error})

    # -- approvals by voice or thumb, never a dialog -----------------
    def _confirm_from_worker(self, request: dict) -> bool:
        box = {"id": request["id"], "text": f"{request['action']}" + (f": {str(request['detail'])[:160]}" if request.get("detail") else ""),
               "event": threading.Event(), "ok": False}
        self._confirm = box
        self._confirm_asked.emit(box)
        elsewhere = request.get("done")             # set when the linked phone answers first
        end = time.monotonic() + 60
        while time.monotonic() < end and not box["event"].wait(0.2):
            if elsewhere is not None and elsewhere.is_set():
                break
        if self._confirm is box:
            self._confirm = None
            self._announced.emit("")                 # an empty announcement closes the question on screen
        return box["ok"]

    @Slot(object)
    def _on_confirm_asked(self, box: dict) -> None:
        if self.voice is not None:
            self.voice.set_busy(False)              # the assistant is waiting, so the microphone must work
        self._send({"type": "confirm", "id": box["id"], "text": box["text"]})

    def _cmd_hearAnswer(self, msg: dict, request_id: int) -> None:
        """Accept the next sentence without the wake word."""
        if self.voice is not None:
            self.voice.open_followup(float(msg.get("seconds") or 25))
        self._reply(request_id, True)

    def _cmd_confirmReply(self, msg: dict, request_id: int) -> None:
        box = self._confirm
        if box is not None and box["id"] == msg.get("confirm"):
            self._confirm = None
            box["ok"] = msg.get("ok") is True
            if self.voice is not None:
                self.voice.set_busy(True)
            box["event"].set()
        self._reply(request_id, True)

    # -- incoming commands -------------------------------------------
    @Slot(str)
    def post(self, message: str) -> None:
        import json
        try:
            msg = json.loads(message)
        except Exception:
            return
        if not isinstance(msg, dict):
            return
        cmd = str(msg.get("cmd", ""))
        request_id = int(msg.get("id") or 0)
        handler = getattr(self, f"_cmd_{cmd}", None)
        if handler is None:
            self._reply(request_id, False, error=f"Unknown command '{cmd}'.")
            return
        try:
            handler(msg, request_id)
        except Exception as exc:
            log.exception("Hologram command %s failed", cmd)
            self._reply(request_id, False, error=str(exc))

    def _cmd_hello(self, msg: dict, request_id: int) -> None:
        recognizer = getattr(self.voice, "recognizer", None) if self.voice is not None else None
        can_listen = bool(recognizer is not None and recognizer.backend() != "none")
        self._reply(request_id, True, {
            "platform": "windows",
            "device": socket.gethostname()[:40],
            "canListen": can_listen,
            "canSpeak": True,
            "canAsk": True,
            "canScan": False,
            "canGestures": True,
        })

    def _cmd_listen(self, msg: dict, request_id: int) -> None:
        if self.voice is None:
            self._reply(request_id, False, error="Voice is not available.")
            return
        if msg.get("on"):
            ok, detail = self.voice.start("wake")
            self._voice_started = bool(ok)
            self._reply(request_id, ok, error="" if ok else str(detail))
        else:
            self.voice.stop()
            self._voice_started = False
            self._reply(request_id, True)

    def _cmd_speak(self, msg: dict, request_id: int) -> None:
        text = str(msg.get("text") or "").strip()
        if not text or self.voice is None:
            self._reply(request_id, False, error="No text to speak.")
            return
        self._speak_generation += 1
        generation = self._speak_generation
        self._pending_speak = (generation, request_id)
        engine = str(self.settings.get("voice.tts_backend", "auto"))
        voice = str(self.settings.get("voice.tts_voice", ""))
        threading.Thread(target=self._synth_worker, args=(generation, request_id, text, engine, voice),
                         name="hologram-tts", daemon=True).start()

    def _synth_worker(self, generation: int, request_id: int, text: str, engine: str, voice: str) -> None:
        try:
            result = self.voice.synth.synthesize(text, engine, voice)
        except Exception as exc:
            result = {"ok": False, "message": str(exc)}
        if not result.get("ok"):
            self._synth_done.emit(generation, request_id, "", "", str(result.get("message", "Speech failed.")))
        else:
            self._synth_done.emit(generation, request_id, str(result.get("path", "")),
                                  str(result.get("engine", "sapi")), "")

    @Slot(int, int, str, str, str)
    def _play_synth(self, generation: int, request_id: int, path: str, engine: str, error: str) -> None:
        if generation != self._speak_generation or self._pending_speak != (generation, request_id):
            return
        if error or not path:
            self._pending_speak = None
            self._reply(request_id, False, error=error or "Speech is not available.")
            return
        volume = int(self.settings.get("voice.tts_volume", 100) or 100)
        if engine == "sapi":
            ok = self.voice.player.play_wav(path, volume)
        else:
            ok = self.voice.player.play_media(path, volume)
        if not ok:
            self._pending_speak = None
            self._reply(request_id, False, error="The audio output device did not play the voice.")

    def _on_play_finished(self) -> None:
        pending = self._pending_speak
        if pending is None:
            return
        self._pending_speak = None
        generation, request_id = pending
        if generation == self._speak_generation:
            self._reply(request_id, True, {"spoken": True})

    def _cmd_stopSpeak(self, msg: dict, request_id: int) -> None:
        self._speak_generation += 1
        pending = self._pending_speak
        self._pending_speak = None
        if self.voice is not None:
            try:
                self.voice.player.stop()
            except Exception:
                pass
        if pending is not None:
            self._reply(pending[1], True, {"stopped": True})
        self._reply(request_id, True)

    def _cmd_ask(self, msg: dict, request_id: int) -> None:
        text = str(msg.get("text") or "").strip()
        if not text:
            self._reply(request_id, False, error="No question.")
            return
        threading.Thread(target=self._ask_worker, args=(request_id, text),
                         name="hologram-ask", daemon=True).start()

    def _ask_worker(self, request_id: int, text: str) -> None:
        try:
            reply = self.ctx.assistant.chat_sync(text, "phone")
            self._ask_done.emit(request_id, str(reply or ""), "")
        except Exception as exc:
            self._ask_done.emit(request_id, "", str(exc))

    @Slot(int, str, str)
    def _on_ask_done(self, request_id: int, reply: str, error: str) -> None:
        if error or not reply:
            self._reply(request_id, False, error=error or "I did not get an answer, sir.")
        else:
            self._reply(request_id, True, {"reply": reply})

    def _cmd_openApp(self, msg: dict, request_id: int) -> None:
        name = str(msg.get("name") or "").strip()
        if not name:
            self._reply(request_id, False, error="No app name.")
            return
        threading.Thread(target=self._open_worker, args=(request_id, name),
                         name="hologram-open", daemon=True).start()

    def _open_worker(self, request_id: int, name: str) -> None:
        try:
            result = self.ctx.registry.execute("open_app", {"query": name})
            self._open_done.emit(request_id, bool(result.get("ok")), str(result.get("message", "")))
        except Exception as exc:
            self._open_done.emit(request_id, False, str(exc))

    @Slot(int, bool, str)
    def _on_open_done(self, request_id: int, ok: bool, message: str) -> None:
        if ok:
            self._reply(request_id, True, {"message": message or "Opened."})
        else:
            self._reply(request_id, False, error=message or "I could not open that app, sir.")

    def _cmd_battery(self, msg: dict, request_id: int) -> None:
        try:
            import psutil
            battery = psutil.sensors_battery()
        except Exception:
            battery = None
        if battery is None:
            self._reply(request_id, False, error="This computer has no battery.")
        else:
            self._reply(request_id, True, {"level": int(battery.percent), "charging": bool(battery.power_plugged)})

    def _cmd_haptic(self, msg: dict, request_id: int) -> None:
        self._reply(request_id, True)

    def _cmd_scanQr(self, msg: dict, request_id: int) -> None:
        self._reply(request_id, False, error="Scanning is not available on the computer.")

    def _cmd_dial(self, msg: dict, request_id: int) -> None:
        self._reply(request_id, False, error="Calls are only on the phone app, sir.")

    def _cmd_sms(self, msg: dict, request_id: int) -> None:
        self._reply(request_id, False, error="Messages are only on the phone app, sir.")

    def _cmd_torch(self, msg: dict, request_id: int) -> None:
        self._reply(request_id, False, error="The torch is only on the phone app, sir.")

    def _cmd_volume(self, msg: dict, request_id: int) -> None:
        action = {"unmute": "mute"}.get(str(msg.get("action")), str(msg.get("action") or "up"))
        result = self.ctx.registry.execute("system_volume", {"action": action})
        self._reply(request_id, bool(result.get("ok")), {"message": result.get("message", "")}, str(result.get("message", "")))

    def _cmd_shortcut(self, msg: dict, request_id: int) -> None:
        self._reply(request_id, False, error="Shortcuts are only on the iPhone, iPad and Mac, sir.")

    # -- camera hand gestures ----------------------------------------
    def _cmd_gestures(self, msg: dict, request_id: int) -> None:
        if not msg.get("on"):
            self._stop_camera()
            self._reply(request_id, True)
            return
        try:
            self.ctx.permissions.check("webcam", "Hand gestures", "camera.start")
        except Exception as exc:
            self._reply(request_id, False, error=str(exc))
            return
        self.settings.set("vision.gestures", True, save=False)
        if self.ctx.webcam_stream.on_frame is not self._on_camera_frame:
            self._prev_on_frame = self.ctx.webcam_stream.on_frame
            self.ctx.webcam_stream.on_frame = self._on_camera_frame
        if not self.ctx.webcam_stream.start():
            self._stop_camera()
            self._reply(request_id, False, error=self.ctx.webcam_stream.error or "The camera did not start.")
            return
        self._reply(request_id, True)

    def _stop_camera(self) -> None:
        try:
            self.settings.set("vision.gestures", False, save=False)
            self.ctx.webcam_stream.stop()
        except Exception:
            pass
        if self._prev_on_frame is not None:
            self.ctx.webcam_stream.on_frame = self._prev_on_frame
            self._prev_on_frame = None

    def _on_camera_frame(self, frame) -> None:
        try:
            result = self.ctx.process_camera_frame(frame) or {}
            height, width = getattr(frame, "shape", (0, 0))[:2]
        except Exception:
            return
        if not width or not height:
            return
        self._frame_ready.emit(result, int(width), int(height))

    @Slot(object, int, int)
    def _on_frame_ready(self, result: dict, width: int, height: int) -> None:
        import time
        gesture = str((result or {}).get("gesture") or "")
        landmarks = (result or {}).get("landmarks") or []
        hand = None
        try:
            if landmarks:
                first = landmarks[0]
                point = first[8] if len(first) > 8 else None
                if point is not None:
                    x = float(point[0]) / max(1, width)
                    y = float(point[1]) / max(1, height)
                    hand = {"x": max(0.0, min(1.0, 1.0 - x)), "y": max(0.0, min(1.0, y))}
        except Exception:
            hand = None
        if hand is not None:
            self._send({"type": "hand", "x": round(hand["x"], 3), "y": round(hand["y"], 3)})
        else:
            self._send({"type": "hand"})
        now = time.time()
        if gesture and now - self._last_gesture_at > 1.2:
            self._last_gesture_at = now
            self._send({"type": "gesture", "name": gesture})

    # -- live voice events -------------------------------------------
    def _on_transcript(self, event: str, payload: Any) -> None:
        if not isinstance(payload, dict):
            return
        command = str(payload.get("command") or "").strip()
        if not command:
            return
        self._send({"type": "stt", "text": "jarvis " + command, "final": True})

    def _on_level(self, event: str, payload: Any) -> None:
        if isinstance(payload, dict) and payload.get("source") == "input":
            try:
                level = max(0.0, min(1.0, float(payload.get("level") or 0.0)))
            except Exception:
                return
            now = time.monotonic()
            if now - self._last_level >= 0.066:
                self._last_level = now
                self._send({"type": "level", "v": round(level, 3)})

    # -- cleanup -----------------------------------------------------
    def shutdown(self) -> None:
        self._speak_generation += 1
        self._pending_speak = None
        if self._confirm is not None:
            self._confirm["event"].set()
        self.ctx.permissions.set_confirm_callback(self._old_confirm)
        if self.voice is not None:
            self.voice.on_text = self._old_on_text
        self._stop_camera()
        if self._voice_started and self.voice is not None:
            self._voice_started = False
            try:
                self.voice.stop()
            except Exception:
                pass
        for unsubscribe in self._unsubscribers:
            try:
                unsubscribe()
            except Exception:
                pass
        self._unsubscribers.clear()


class HologramWindow(QWidget):
    """Frameless full-screen hologram: the only window JARVIS has. Escape closes it."""

    exit_requested = Signal()
    closed = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setWindowTitle("J.A.R.V.I.S. MARK OMEGA")
        self.setStyleSheet("background:#01060f;")
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QWebEngineView(self)
        settings = self.view.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessFileUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        self.view.page().setBackgroundColor(QColor("#01060f"))
        layout.addWidget(self.view)

        self.bridge = HologramBridge(ctx, self)
        channel = QWebChannel(self.view.page())
        channel.registerObject("jarvis", self.bridge)
        self.view.page().setWebChannel(channel)

        script = QWebEngineScript()
        script.setName("jarvis-pc-bridge")
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(False)
        script.setSourceCode(_bridge_js())
        self.view.page().scripts().insert(script)

        page = web_dir() / "index.html"
        self.view.load(QUrl.fromLocalFile(str(page)))
        log.info("Hologram page: %s", page)

        self._escape = QShortcut(QKeySequence("Escape"), self)
        self._escape.activated.connect(self.exit_requested.emit)

    def show_fullscreen(self) -> None:
        screen = self.screen()
        if screen is not None:
            self.setGeometry(screen.geometry())
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.view.setFocus()

    def closeEvent(self, event) -> None:
        try:
            self.bridge.shutdown()
        except Exception:
            log.exception("Hologram shutdown failed")
        self.closed.emit()
        super().closeEvent(event)
