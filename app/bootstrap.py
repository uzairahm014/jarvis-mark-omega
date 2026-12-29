"""Application bootstrap: builds and wires all services, independent of the UI."""
from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

from .ai.model_router import ModelRouter
from .automation.routines import RoutineScheduler
from .config.settings import Settings, get_settings
from .core.agent import AgentEngine
from .core.assistant import Assistant
from .core.events import NOTIFY, SYSTEM_ALERT, bus
from .core.permissions import PermissionManager
from .core.tools import ToolRegistry
from .memory.database import Database
from .memory.long_term import MemoryStore
from .monitoring.monitor import SystemMonitor
from .plugins.manager import PluginManager
from .remote.server import RemoteServer
from .research.search import ResearchEngine
from .vision.face import FaceEngine
from .vision.gestures import GestureEngine
from .vision.webcam import WebcamStream


class JarvisContext:
    """Service container. Headless: the UI attaches on top of this."""

    def __init__(self, settings: Settings | None = None, voice: Any = None):
        self.settings = settings or get_settings()
        self.log = logging.getLogger("jarvis")
        if not self.log.handlers:
            logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
        self.db = Database(self.settings.home / "jarvis.db")
        self.memory = MemoryStore(self.db)
        self.permissions = PermissionManager(self.settings, self.db, confirm_callback=None)
        self.router = ModelRouter(self.settings, self.db)
        self.monitor = SystemMonitor(self.settings)
        self.voice = voice
        self.webcam_stream = WebcamStream(int(self.settings.get("vision.webcam_index", 0)))
        self.face = FaceEngine(self.settings, self.db)
        self.gestures = GestureEngine(float(self.settings.get("vision.gesture_confidence", 0.7)))
        self.research = ResearchEngine(self.router, self.settings)

        self.services: dict[str, Any] = {
            "settings": self.settings,
            "db": self.db,
            "memory": self.memory,
            "permissions": self.permissions,
            "router": self.router,
            "monitor": self.monitor,
            "voice": self.voice,
            "webcam_stream": self.webcam_stream,
            "face": self.face,
            "gestures": self.gestures,
            "research": self.research,
            "bus": bus,
        }
        self.plugins = PluginManager(self.settings, self.db, self.permissions)
        self.routines = RoutineScheduler(
            self.settings, self.db,
            tool_executor=lambda name, args: self.registry.execute(name, args) if name in self.registry.tools else self._routine_tool(name, args),
            voice=self.voice, monitor=self.monitor,
        )
        self.services["plugins"] = self.plugins
        self.services["routines"] = self.routines

        self.registry = ToolRegistry(self.services)
        self.services["registry"] = self.registry
        self.agent = AgentEngine(self.settings, self.db, self.router, self.registry, self.memory)
        self.services["agent"] = self.agent
        self.assistant = Assistant(self.settings, self.db, self.router, self.registry, self.memory, self.voice)
        self.services["assistant"] = self.assistant
        self.remote = RemoteServer(self.services)
        self.services["remote"] = self.remote
        if self.voice is not None:
            self.voice.on_text = lambda text, source: self.assistant.submit(text, source="voice")

        self._unsubscribers: list[Any] = []
        self._wire_events()
        self._background_started = False

    def attach_voice(self, voice: Any) -> None:
        """Attach a VoiceService created after Qt is ready."""
        self.voice = voice
        self.services["voice"] = voice
        self.routines.voice = voice
        self.assistant.voice = voice
        voice.on_text = lambda text, source: self.assistant.submit(text, source="voice")

    # -- action tools used only by routines --------------------------
    def _routine_tool(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        if name == "open_app":
            from .computer import applications
            return applications.launch(str(args.get("query") or args.get("name") or ""), self.permissions)
        if name == "open_url":
            from .computer import browser
            return browser.open_url(str(args.get("url", "")), self.permissions)
        if name == "lock_screen":
            from .computer import system
            return system.lock_screen()
        if name == "start_task":
            self.agent.create_task(str(args.get("objective", "")))
            return {"ok": True, "message": "Task started."}
        return {"ok": False, "message": f"Unknown routine action '{name}'."}

    # -- per-frame vision work (called by the camera pipeline) --------
    def process_camera_frame(self, frame) -> dict[str, Any]:
        result: dict[str, Any] = {"faces": [], "gesture": "", "confidence": 0.0, "landmarks": [], "backend": self.gestures.backend}
        try:
            face_result = self.face.process_frame(frame)
            result["faces"] = face_result["faces"]
        except Exception:
            pass
        if self.settings.get("vision.gestures", False):
            try:
                gesture = self.gestures.process_frame(frame)
                result.update({"gesture": gesture.get("gesture", ""), "confidence": gesture.get("confidence", 0.0),
                               "landmarks": gesture.get("landmarks", []), "backend": gesture.get("backend", "")})
            except Exception:
                pass
        return result

    # -- events ------------------------------------------------------
    def _wire_events(self) -> None:
        def on_notify(payload: Any) -> None:
            if self.settings.get("monitoring.gaming_mode", False):
                return
            if not self.settings.get("app.desktop_notifications", True):
                return
            if isinstance(payload, dict) and payload.get("message"):
                from .computer import system
                system.notify(str(payload.get("title", "JARVIS")), str(payload["message"]), self.permissions)

        self._unsubscribers.append(bus.on(NOTIFY, on_notify))

        def on_camera_start(_payload: Any = None) -> None:
            try:
                self.permissions.check("webcam", "Turn on camera", "camera.start")
            except Exception as exc:
                bus.emit("camera.error", str(exc))
                return
            if not self.webcam_stream.start():
                bus.emit("camera.error", self.webcam_stream.error or "Camera failed to start.")
                return
            bus.emit("camera.state", {"running": True})

        def on_camera_stop(_payload: Any = None) -> None:
            self.webcam_stream.stop()
            bus.emit("camera.state", {"running": False})

        def on_camera_status(_payload: Any = None) -> None:
            bus.emit("camera.state", {"running": self.webcam_stream.running, "error": self.webcam_stream.error})

        self._unsubscribers.append(bus.on("camera.start", on_camera_start))
        self._unsubscribers.append(bus.on("camera.stop", on_camera_stop))
        self._unsubscribers.append(bus.on("camera.status", on_camera_status))

    # -- lifecycle ---------------------------------------------------
    def start_background(self) -> None:
        if self._background_started:
            return
        self._background_started = True
        self.monitor.start()
        self.routines.start()
        if self.settings.get("remote.enabled", False):
            self.remote.start()

    def restart_remote(self) -> tuple[bool, str]:
        self.remote.stop()
        if self.settings.get("remote.enabled", False):
            return self.remote.start()
        return True, "Remote access disabled."

    def reload_ai(self) -> None:
        self.router.rebuild()

    def shutdown(self) -> None:
        for unsubscribe in self._unsubscribers:
            try:
                unsubscribe()
            except Exception:
                pass
        self._unsubscribers.clear()
        try:
            self.webcam_stream.stop()
        except Exception:
            pass
        self.routines.stop()
        self.monitor.stop()
        self.remote.stop()
        self.agent.shutdown()
        self.assistant.shutdown()
        if self.voice is not None:
            self.voice.shutdown()
        self.db.close()
