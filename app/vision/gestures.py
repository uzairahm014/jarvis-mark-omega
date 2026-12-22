"""Hand gesture recognition.

Uses MediaPipe Hands when available (21 landmarks, accurate). Otherwise falls back
to an OpenCV skin-contour classifier that can distinguish open palm / fist / no hand.
"""
from __future__ import annotations

import math
import time
from collections import deque
from typing import Any


def _cv2():
    try:
        import cv2
        return cv2
    except Exception:
        return None


def mediapipe_available() -> bool:
    try:
        import mediapipe  # noqa: F401
        return True
    except Exception:
        return False


class GestureEngine:
    def __init__(self, min_confidence: float = 0.7):
        self.min_confidence = min_confidence
        self.backend = "none"
        self._hands = None
        self._history: deque = deque(maxlen=8)
        self._last_gesture = ""
        self._last_emit = 0.0
        self._init_backend()

    def _init_backend(self) -> None:
        if mediapipe_available():
            try:
                import mediapipe as mp
                self._mp_hands = mp.solutions.hands
                self._mp_draw = mp.solutions.drawing_utils
                self._hands = self._mp_hands.Hands(static_image_mode=False, max_num_hands=2,
                                                   min_detection_confidence=0.6, min_tracking_confidence=0.5)
                self.backend = "mediapipe"
                return
            except Exception:
                self._hands = None
        if _cv2() is not None:
            self.backend = "opencv"
        else:
            self.backend = "none"

    # -- MediaPipe path ---------------------------------------------
    @staticmethod
    def _classify_landmarks(points: list[tuple[float, float]]) -> tuple[str, float]:
        """points: 21 (x, y) normalized landmark positions for one hand."""
        wrist = points[0]
        tips = {"thumb": points[4], "index": points[8], "middle": points[12], "ring": points[16], "pinky": points[20]}
        pips = {"thumb": points[3], "index": points[6], "middle": points[10], "ring": points[14], "pinky": points[18]}
        # A finger is extended when its tip is farther from the wrist than its PIP joint.
        extended = {}
        for name in tips:
            d_tip = math.dist(tips[name], wrist)
            d_pip = math.dist(pips[name], wrist)
            extended[name] = d_tip > d_pip * 1.08
        count = sum(extended.values())
        thumb_tip, index_tip = points[4], points[8]
        pinch_dist = math.dist(thumb_tip, index_tip)
        hand_size = max(1e-6, math.dist(wrist, points[9]))
        pinch_ratio = pinch_dist / hand_size
        if pinch_ratio < 0.32 and extended["middle"] and not extended["ring"]:
            return "pinch", 0.85
        if extended["thumb"] and not extended["index"] and not extended["middle"] and not extended["ring"] and not extended["pinky"]:
            if tips["thumb"][1] < points[2][1] and tips["thumb"][1] < wrist[1]:
                return "thumb_up", 0.9
            if tips["thumb"][1] > points[2][1] and tips["thumb"][1] > wrist[1]:
                return "thumb_down", 0.9
        if count == 5:
            return "open_palm", 0.92
        if count == 0:
            return "fist", 0.9
        if extended["index"] and not extended["middle"] and not extended["ring"] and not extended["pinky"]:
            if extended["thumb"]:
                return "finger_gun", 0.7
            return "point", 0.88
        if extended["index"] and extended["middle"] and not extended["ring"] and not extended["pinky"]:
            return "two_fingers", 0.88
        if not extended["index"] and not extended["middle"] and not extended["ring"] and extended["pinky"]:
            return "pinky", 0.75
        return "unknown", 0.4

    def _process_mediapipe(self, frame) -> dict[str, Any]:
        rgb = frame if frame.shape[-1] == 3 else frame
        result = self._hands.process(rgb)
        out: dict[str, Any] = {"gesture": "", "confidence": 0.0, "landmarks": [], "hands": 0, "backend": "mediapipe"}
        if not result.multi_hand_landmarks:
            return out
        h, w = rgb.shape[:2]
        all_landmarks = []
        best = ("", 0.0)
        for hand in result.multi_hand_landmarks:
            pts = [(lm.x, lm.y) for lm in hand.landmark]
            gesture, conf = self._classify_landmarks([(x * w, y * h) for x, y in pts])
            all_landmarks.append([(int(x * w), int(y * h)) for x, y in pts])
            if conf > best[1]:
                best = (gesture, conf)
            # Swipe = wrist moved quickly horizontally across recent frames.
            self._history.append(pts[0][0])
            if len(self._history) >= 5:
                delta = self._history[-1] - self._history[0]
                if abs(delta) > 0.22:
                    best = ("swipe_right" if delta > 0 else "swipe_left", 0.8)
                    self._history.clear()
        out.update({"gesture": best[0], "confidence": round(best[1], 2), "landmarks": all_landmarks, "hands": len(all_landmarks)})
        return out

    # -- OpenCV fallback --------------------------------------------
    def _process_opencv(self, frame) -> dict[str, Any]:
        cv2 = _cv2()
        out: dict[str, Any] = {"gesture": "", "confidence": 0.0, "landmarks": [], "hands": 0, "backend": "opencv"}
        small = cv2.resize(frame, (320, 180))
        ycrcb = cv2.cvtColor(small, cv2.COLOR_RGB2YCrCb)
        mask = cv2.inRange(ycrcb, (0, 133, 77), (255, 173, 127))
        mask = cv2.GaussianBlur(mask, (5, 5), 0)
        kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        if not contours:
            return out
        contour = max(contours, key=cv2.contourArea)
        area = cv2.contourArea(contour)
        if area < 1500:
            return out
        hull = cv2.convexHull(contour, returnPoints=False)
        hull_idx = cv2.convexHull(contour)
        defects = cv2.convexityDefects(contour, hull)
        deep = 0
        if defects is not None:
            for i in range(defects.shape[0]):
                _, _, far, dist = defects[i, 0]
                if dist / 256.0 > 0.18 * math.sqrt(area):
                    deep += 1
        # aspect ratio of the hull: tall + narrow with few deep defects -> fist; many defects -> open hand
        x, y, w, h = cv2.boundingRect(hull_idx)
        aspect = h / max(1, w)
        if deep >= 3:
            gesture, conf = "open_palm", min(0.8, 0.5 + deep * 0.05)
        elif aspect > 1.25 and deep <= 1:
            gesture, conf = "fist", 0.6
        else:
            gesture, conf = "", 0.0
        if gesture:
            cx, cy = x / 320.0, y / 180.0
            self._history.append(cx)
            if len(self._history) >= 6:
                delta = self._history[-1] - self._history[0]
                if abs(delta) > 0.25:
                    gesture, conf = ("swipe_right" if delta > 0 else "swipe_left"), 0.65
                    self._history.clear()
            out.update({"gesture": gesture, "confidence": round(conf, 2), "hands": 1,
                        "landmarks": [[(x + w // 2, y + h // 2), (x, y), (x + w, y + h)]]})
        return out

    def process_frame(self, frame) -> dict[str, Any]:
        if self.backend == "none":
            return {"gesture": "", "confidence": 0.0, "landmarks": [], "hands": 0, "backend": "none"}
        try:
            if self.backend == "mediapipe":
                result = self._process_mediapipe(frame)
            else:
                result = self._process_opencv(frame)
        except Exception:
            return {"gesture": "", "confidence": 0.0, "landmarks": [], "hands": 0, "backend": self.backend}
        # Simple temporal smoothing: require the same gesture twice before confirming.
        gesture = result.get("gesture", "")
        if gesture and gesture != self._last_gesture:
            self._history.append(gesture)
            if len(self._history) >= 2 and self._history[-1] == self._history[-2]:
                self._last_gesture = gesture
            else:
                result["gesture"] = ""
        elif gesture == self._last_gesture:
            result["gesture"] = gesture
        if result.get("gesture") and result.get("confidence", 0) < self.min_confidence:
            result["gesture"] = ""
        return result

    def reset(self) -> None:
        self._history.clear()
        self._last_gesture = ""
