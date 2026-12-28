"""Hand gesture link: read hand signs from the webcam and drive the mouse.

Point with one finger to move the mouse cursor. Close your hand to click.
The picture is analysed with OpenCV (skin colour, hand contour, finger gaps);
no model download is needed. The camera picture is mirrored like a selfie view.
"""
from __future__ import annotations

import threading
import time
from typing import Any

from ..core.events import GESTURE, bus

SKIN_LOW = (0, 133, 77)      # YCrCb skin range
SKIN_HIGH = (255, 173, 127)
FRAME_W, FRAME_H = 320, 240


def detect_hand(frame_bgr) -> dict[str, Any]:
    """Classify a BGR webcam frame.

    Returns ``{"found", "gesture", "defects", "fingers", "x", "y"}`` where gesture is
    ``"open"`` (many finger gaps), ``"point"`` (one or two gaps) or ``"fist"`` (none),
    and x / y are the hand centre inside the picture (0..1, already mirrored).
    """
    import cv2

    empty = {"found": False, "gesture": "", "defects": 0, "fingers": 0, "x": 0.0, "y": 0.0}
    frame = cv2.flip(frame_bgr, 1)
    frame = cv2.resize(frame, (FRAME_W, FRAME_H))
    ycrcb = cv2.cvtColor(frame, cv2.COLOR_BGR2YCrCb)
    mask = cv2.inRange(ycrcb, SKIN_LOW, SKIN_HIGH)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return empty
    contour = max(contours, key=cv2.contourArea)
    area = float(cv2.contourArea(contour))
    if area < 4000.0:
        return empty
    x, y, w, h = cv2.boundingRect(contour)
    defects_count = 0
    hull = cv2.convexHull(contour, returnPoints=False)
    if hull is not None and len(hull) > 3:
        try:
            defects = cv2.convexityDefects(contour, hull)
        except Exception:
            defects = None
        if defects is not None:
            for row in defects.reshape(-1, 4):
                if float(row[3]) / 256.0 > max(8.0, 0.08 * min(w, h)):
                    defects_count += 1
    if defects_count >= 3:
        gesture, fingers = "open", min(5, defects_count + 1)
    elif defects_count >= 1:
        gesture, fingers = "point", min(3, defects_count + 1)
    else:
        gesture, fingers = "fist", 0
    return {
        "found": True, "gesture": gesture, "defects": defects_count, "fingers": fingers,
        "x": round((x + w / 2.0) / FRAME_W, 3), "y": round((y + h / 2.0) / FRAME_H, 3),
    }


class GestureController:
    """Runs the webcam in a background thread and maps gestures to mouse control."""

    def __init__(self, settings=None):
        self.settings = settings
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.RLock()
        self._last_emit = 0.0
        self.state: dict[str, Any] = {"running": False, "error": "", "gesture": "", "fingers": 0,
                                      "x": 0.0, "y": 0.0, "clicks": 0, "frames": 0}

    def _camera_index(self) -> int:
        try:
            return int(self.settings.get("vision.webcam_index", 0)) if self.settings is not None else 0
        except Exception:
            return 0

    def start(self) -> dict[str, Any]:
        with self._lock:
            if self.state["running"]:
                return {"ok": True, "message": "Hand gesture link is already running."}
        try:
            import cv2
        except Exception as exc:
            return {"ok": False, "message": f"OpenCV is not installed: {exc}"}
        cap = cv2.VideoCapture(self._camera_index())
        if not cap or not cap.isOpened():
            try:
                if cap:
                    cap.release()
            except Exception:
                pass
            return {"ok": False, "message": "No webcam could be opened. Check the camera and Settings -> Webcam index."}
        self._stop.clear()
        with self._lock:
            self.state.update({"running": True, "error": "", "frames": 0, "clicks": 0})
        self._thread = threading.Thread(target=self._loop, args=(cap,), name="jarvis-gestures", daemon=True)
        self._thread.start()
        return {"ok": True, "message": ("Hand gesture link is ON. Point with one finger to move the mouse cursor. "
                                        "Close your hand to click. Open your hand for a neutral pause. Stop it from chat or the tool.")}

    def _publish(self, info: dict[str, Any]) -> None:
        with self._lock:
            self.state["gesture"] = info.get("gesture", "")
            self.state["fingers"] = info.get("fingers", 0)
            self.state["x"], self.state["y"] = info.get("x", 0.0), info.get("y", 0.0)
            self.state["frames"] += 1
        now = time.time()
        if now - self._last_emit >= 0.1:
            self._last_emit = now
            try:
                bus.emit(GESTURE, info)
            except Exception:
                pass

    def _loop(self, cap) -> None:
        from . import mouse as mouse_tools

        prev_gesture = ""
        last_click = 0.0
        try:
            while not self._stop.is_set():
                ok, frame = cap.read()
                if not ok or frame is None:
                    with self._lock:
                        self.state["error"] = "The webcam did not return a frame."
                    time.sleep(0.2)
                    continue
                try:
                    info = detect_hand(frame)
                except Exception as exc:
                    with self._lock:
                        self.state["error"] = f"Hand detection failed: {exc}"
                    time.sleep(0.2)
                    continue
                self._publish(info)
                if not info["found"]:
                    prev_gesture = ""
                    time.sleep(0.02)
                    continue
                gesture = info["gesture"]
                if gesture == "point":
                    try:
                        gui = mouse_tools._pyautogui()
                        width, height = gui.size()
                        margin = 0.05
                        tx = min(1.0, max(0.0, (info["x"] - margin) / (1.0 - 2 * margin))) * (width - 1)
                        ty = min(1.0, max(0.0, (info["y"] - margin) / (1.0 - 2 * margin))) * (height - 1)
                        gui.moveTo(int(tx), int(ty), duration=0.05, _pause=False)
                    except Exception as exc:
                        with self._lock:
                            self.state["error"] = f"Mouse control failed: {exc}"
                elif gesture == "fist" and prev_gesture in ("open", "point"):
                    now = time.time()
                    if now - last_click > 0.6:
                        try:
                            mouse_tools.click()
                            last_click = now
                            with self._lock:
                                self.state["clicks"] += 1
                        except Exception as exc:
                            with self._lock:
                                self.state["error"] = f"Click failed: {exc}"
                prev_gesture = gesture
                time.sleep(0.02)
        finally:
            try:
                cap.release()
            except Exception:
                pass
            with self._lock:
                self.state["running"] = False

    def scan(self) -> dict[str, Any]:
        """Read one webcam frame and report the hand gesture (the mouse is not moved)."""
        try:
            import cv2
            cap = cv2.VideoCapture(self._camera_index())
            if not cap or not cap.isOpened():
                try:
                    if cap:
                        cap.release()
                except Exception:
                    pass
                return {"ok": False, "message": "No webcam could be opened."}
            ok, frame = False, None
            try:
                for _ in range(6):
                    ok, frame = cap.read()
                    if ok and frame is not None:
                        break
                    time.sleep(0.05)
            finally:
                cap.release()
            if not ok or frame is None:
                return {"ok": False, "message": "The webcam did not return a frame."}
            info = detect_hand(frame)
            if not info["found"]:
                return {"ok": True, "message": "No hand is visible in the webcam picture.", "hand": info}
            return {"ok": True, "hand": info,
                    "message": f"Hand gesture: {info['gesture']} (finger gaps {info['defects']}) at {info['x']:.2f}, {info['y']:.2f} of the picture."}
        except Exception as exc:
            return {"ok": False, "message": str(exc)}

    def stop(self) -> dict[str, Any]:
        with self._lock:
            was = self.state["running"]
        self._stop.set()
        thread = self._thread
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=3)
        with self._lock:
            self.state["running"] = False
        return {"ok": True, "message": "Hand gesture link stopped." if was else "Hand gesture link was not running."}

    def status(self) -> dict[str, Any]:
        with self._lock:
            st = dict(self.state)
        st["ok"] = True
        if st["running"]:
            st["message"] = (f"Hand gesture link is ON. Last gesture: {st['gesture'] or 'none'} at "
                             f"({st['x']:.2f}, {st['y']:.2f}). Clicks: {st['clicks']}." + (f" Error: {st['error']}" if st["error"] else ""))
        else:
            st["message"] = "Hand gesture link is off." + (f" Last error: {st['error']}" if st["error"] else "")
        return st


_controller: GestureController | None = None
_controller_lock = threading.RLock()


def get_controller(settings=None) -> GestureController:
    global _controller
    with _controller_lock:
        if _controller is None:
            _controller = GestureController(settings)
        elif settings is not None:
            _controller.settings = settings
    return _controller
