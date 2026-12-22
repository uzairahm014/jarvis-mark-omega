"""Small thread-safe event bus shared by backend services and the UI."""
from __future__ import annotations

import threading
from collections import defaultdict
from typing import Any, Callable


class EventBus:
    def __init__(self) -> None:
        self._subs: dict[str, list[Callable[[Any], None]]] = defaultdict(list)
        self._lock = threading.RLock()

    def on(self, event: str, handler: Callable[[Any], None]) -> Callable[[], None]:
        with self._lock:
            self._subs[event].append(handler)

        def unsubscribe() -> None:
            with self._lock:
                if handler in self._subs[event]:
                    self._subs[event].remove(handler)

        return unsubscribe

    def off(self, event: str, handler: Callable[[Any], None]) -> None:
        with self._lock:
            if handler in self._subs.get(event, []):
                self._subs[event].remove(handler)

    def emit(self, event: str, payload: Any = None) -> None:
        with self._lock:
            handlers = list(self._subs.get(event, [])) + list(self._subs.get("*", []))
        for handler in handlers:
            try:
                if handler.__code__.co_argcount >= 2:
                    handler(event, payload)
                else:
                    handler(payload)
            except Exception:
                # An event handler must never break the emitter.
                import logging
                logging.getLogger(__name__).exception("Event handler failed for %s", event)

    def clear(self) -> None:
        with self._lock:
            self._subs.clear()


# Standard event names
STATE_CHANGED = "state.changed"          # idle|listening|thinking|speaking|executing|warning|critical|sleep
ASSISTANT_DELTA = "assistant.delta"      # streamed text chunk
ASSISTANT_MESSAGE = "assistant.message"  # {"role","content",...}
USER_MESSAGE = "user.message"
TASK_UPDATED = "task.updated"
ACTIVITY = "activity"                    # {"text": ...} progress line
CONFIRM_REQUEST = "confirm.request"      # permission dialog request
CONFIRM_RESULT = "confirm.result"
AUDIO_LEVEL = "audio.level"
TRANSCRIPT = "voice.transcript"
MONITOR_SAMPLE = "monitor.sample"
SYSTEM_ALERT = "system.alert"
NOTIFY = "notify"
GESTURE = "vision.gesture"
FACE_EVENT = "vision.face"
CAMERA_FRAME = "vision.frame"
ROUTINE_FIRED = "routine.fired"
PLUGIN_LOG = "plugin.log"
REMOTE_CHAT = "remote.chat"

bus = EventBus()
