"""Webcam streaming using OpenCV. Runs in its own thread and hands RGB frames to a callback."""
from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any, Callable


def cv2_available() -> bool:
    try:
        import cv2  # noqa: F401
        return True
    except Exception:
        return False


def list_cameras(max_index: int = 5) -> list[dict[str, Any]]:
    """Probe camera indices. On Windows the default backend opens quickly when a camera exists."""
    if not cv2_available():
        return []
    import cv2
    found: list[dict[str, Any]] = []
    for index in range(max_index):
        cap = None
        try:
            cap = cv2.VideoCapture(index, cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") else cv2.CAP_ANY)
            if cap.isOpened():
                ok, _ = cap.read()
                if ok:
                    found.append({"index": index, "name": f"Camera {index}"})
        except Exception:
            pass
        finally:
            if cap is not None:
                cap.release()
    return found


class WebcamStream:
    def __init__(self, index: int = 0, on_frame: Callable[[Any], None] | None = None, target_fps: float = 20.0):
        self.index = index
        self.on_frame = on_frame
        self.target_fps = target_fps
        self._cap = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.latest = None
        self.running = False
        self.error = ""

    def start(self) -> bool:
        if self.running:
            return True
        if not cv2_available():
            self.error = "OpenCV is not installed. Run: pip install opencv-python"
            return False
        import cv2
        cap = cv2.VideoCapture(self.index, cv2.CAP_DSHOW if hasattr(cv2, "CAP_DSHOW") else cv2.CAP_ANY)
        if not cap.isOpened():
            cap.release()
            self.error = f"Could not open camera index {self.index}. Check that it is connected and not used by another app."
            return False
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 960)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 540)
        self._cap = cap
        self._stop.clear()
        self.running = True
        self.error = ""
        self._thread = threading.Thread(target=self._loop, name="webcam-stream", daemon=True)
        self._thread.start()
        return True

    def _loop(self) -> None:
        interval = 1.0 / max(1.0, self.target_fps)
        while not self._stop.is_set():
            started = time.time()
            import cv2
            ok, frame = self._cap.read() if self._cap is not None else (False, None)
            if not ok or frame is None:
                time.sleep(0.05)
                continue
            rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            with self._lock:
                self.latest = rgb
            if self.on_frame:
                try:
                    self.on_frame(rgb)
                except Exception:
                    pass
            remaining = interval - (time.time() - started)
            if remaining > 0:
                time.sleep(remaining)
        self.running = False

    def read(self):
        with self._lock:
            return None if self.latest is None else self.latest.copy()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        if self._cap is not None:
            try:
                self._cap.release()
            except Exception:
                pass
            self._cap = None
        self.running = False

    def capture_image(self, settings, permissions=None) -> dict[str, Any]:
        if permissions:
            permissions.check("webcam", "Capture webcam image", "webcam frame")
        frame = self.read()
        if frame is None:
            return {"ok": False, "message": "No webcam frame yet. Start the camera first."}
        from PIL import Image
        out = Path(settings.home) / "screenshots"
        out.mkdir(parents=True, exist_ok=True)
        path = out / f"webcam_{time.strftime('%Y%m%d_%H%M%S')}.jpg"
        Image.fromarray(frame).save(path, "JPEG", quality=88)
        return {"ok": True, "path": str(path), "message": f"Captured webcam image: {path}"}
