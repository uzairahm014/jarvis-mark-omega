"""Motion detection and optical-flow point tracking."""
from __future__ import annotations

from typing import Any

import numpy as np


def _cv2():
    try:
        import cv2
        return cv2
    except Exception:
        return None


def motion_level(prev_gray, cur_gray) -> dict[str, Any]:
    """Return the fraction of pixels that changed significantly and the changed box."""
    if prev_gray is None or cur_gray is None:
        return {"level": 0.0, "moving": False}
    cv2 = _cv2()
    if cv2 is None:
        diff = np.abs(cur_gray.astype(np.int16) - prev_gray.astype(np.int16)).mean()
        return {"level": round(float(diff) / 255.0, 4), "moving": bool(diff > 12)}
    diff = cv2.absdiff(prev_gray, cur_gray)
    _, thresh = cv2.threshold(diff, 25, 255, cv2.THRESH_BINARY)
    level = float(np.count_nonzero(thresh)) / thresh.size
    return {"level": round(level, 4), "moving": level > 0.02}


class PointTracker:
    """Tracks a set of image points between frames with Lucas-Kanade optical flow."""

    def __init__(self) -> None:
        self.points: np.ndarray | None = None
        self.prev_gray = None

    def update(self, gray) -> np.ndarray | None:
        cv2 = _cv2()
        if cv2 is None:
            return None
        if self.prev_gray is None or self.points is None or len(self.points) < 4:
            self.prev_gray = gray
            self.seed(gray)
            return self.points
        next_points, status, _ = cv2.calcOpticalFlowPyrLK(self.prev_gray, gray, self.points.astype(np.float32), None,
                                                          winSize=(21, 21), maxLevel=3)
        if next_points is None or status is None:
            self.prev_gray = gray
            return self.points
        good_new = next_points[status.flatten() == 1]
        if len(good_new) < 4:
            self.seed(gray)
        else:
            self.points = good_new.reshape(-1, 1, 2)
        self.prev_gray = gray
        return self.points

    def seed(self, gray) -> None:
        cv2 = _cv2()
        if cv2 is None:
            return
        pts = cv2.goodFeaturesToTrack(gray, maxCorners=60, qualityLevel=0.02, minDistance=20)
        self.points = pts

    def reset(self) -> None:
        self.points = None
        self.prev_gray = None
