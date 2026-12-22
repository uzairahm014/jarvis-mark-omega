"""Face detection and opt-in face recognition with local templates (OpenCV Haar + LBPH)."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

from ..core.events import FACE_EVENT, bus


def _cv2():
    try:
        import cv2
        return cv2
    except Exception:
        return None


class FaceEngine:
    """Detects faces for every frame. Recognition only runs after explicit enrolment
    and only when the user enables it in settings."""

    def __init__(self, settings, db):
        self.settings = settings
        self.db = db
        self.enabled_recognition = bool(settings.get("vision.face_recognition", False))
        self._cascade = None
        self._recognizer = None
        self._labels: list[str] = []
        self._last_emit = 0.0
        self.data_dir = Path(settings.home) / "faces"
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._load_recognizer()

    def _load_cascade(self):
        if self._cascade is not None:
            return self._cascade
        cv2 = _cv2()
        if cv2 is None:
            return None
        path = Path(cv2.data.haarcascades) / "haarcascade_frontalface_default.xml"
        cascade = cv2.CascadeClassifier(str(path))
        self._cascade = cascade if not cascade.empty() else None
        return self._cascade

    def _labels_path(self) -> Path:
        return self.data_dir / "labels.json"

    def _model_path(self) -> Path:
        return self.data_dir / "lbph.yml"

    def _load_recognizer(self) -> None:
        cv2 = _cv2()
        if cv2 is None or not self._model_path().exists() or not self._labels_path().exists():
            return
        try:
            self._recognizer = cv2.face.LBPHFaceRecognizer_create()
            self._recognizer.read(str(self._model_path()))
            self._labels = json.loads(self._labels_path().read_text(encoding="utf-8"))
        except Exception:
            self._recognizer = None
            self._labels = []

    def _detect(self, frame) -> list[tuple[int, int, int, int]]:
        cv2 = _cv2()
        cascade = self._load_cascade()
        if cv2 is None or cascade is None:
            return []
        gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY) if frame.ndim == 3 else frame
        min_size = (max(40, frame.shape[1] // 12), max(40, frame.shape[0] // 12))
        faces = cascade.detectMultiScale(gray, scaleFactor=1.15, minNeighbors=5, minSize=min_size)
        return [(int(x), int(y), int(w), int(h)) for x, y, w, h in faces]

    def process_frame(self, frame) -> dict[str, Any]:
        """Detect faces and optionally recognise them. Returns labels for drawing."""
        boxes = self._detect(frame)
        results: list[dict[str, Any]] = []
        cv2 = _cv2()
        for (x, y, w, h) in boxes:
            label, confidence = "", 0.0
            if self.enabled_recognition and self._recognizer is not None and self._labels:
                try:
                    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
                    roi = cv2.resize(gray[y:y + h, x:x + w], (160, 160))
                    index, distance = self._recognizer.predict(roi)
                    # LBPH distance: lower is better. < 70 is a reasonable match.
                    if 0 <= index < len(self._labels) and distance < 70:
                        label = self._labels[index]
                        confidence = round(max(0.0, 1.0 - distance / 100.0), 2)
                except Exception:
                    pass
            results.append({"box": [x, y, w, h], "name": label or "unknown", "confidence": confidence})
        now = time.time()
        if results and now - self._last_emit > 1.0:
            self._last_emit = now
            named = sorted({r["name"] for r in results if r["name"] != "unknown"})
            if named and self.enabled_recognition:
                bus.emit(FACE_EVENT, {"faces": results, "known": named})
        return {"faces": results, "count": len(results)}

    # -- enrolment ---------------------------------------------------
    def enrol(self, name: str, frames: list, permissions=None) -> dict[str, Any]:
        if permissions:
            permissions.check("webcam", "Enrol face", name)
        cv2 = _cv2()
        if cv2 is None:
            return {"ok": False, "message": "OpenCV is not installed (pip install opencv-python)."}
        name = name.strip()
        if not name:
            return {"ok": False, "message": "Give the person a name."}
        samples = []
        for frame in frames:
            gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
            for (x, y, w, h) in self._detect(frame):
                samples.append(cv2.resize(gray[y:y + h, x:x + w], (160, 160)))
                if len(samples) >= 30:
                    break
            if len(samples) >= 30:
                break
        if len(samples) < 3:
            return {"ok": False, "message": f"Only {len(samples)} face sample(s) found. Look at the camera in good light and try again."}
        # Load all stored templates and retrain, so old faces stay known.
        stored = self._load_all_samples()
        stored[name] = samples
        train_images, train_labels = [], []
        labels: list[str] = []
        for label, imgs in stored.items():
            index = len(labels)
            labels.append(label)
            import numpy as np
            for img in imgs:
                train_images.append(img)
                train_labels.append(index)
        recognizer = cv2.face.LBPHFaceRecognizer_create()
        recognizer.train(train_images, np.array(train_labels))
        recognizer.write(str(self._model_path()))
        self._labels_path().write_text(json.dumps(labels), encoding="utf-8")
        # Persist templates as npz for retraining.
        import numpy as np
        bundle = {f"{label}__{i}": img for label, imgs in stored.items() for i, img in enumerate(imgs)}
        np.savez_compressed(self.data_dir / "templates.npz", **bundle)
        self._recognizer = recognizer
        self._labels = labels
        self.enabled_recognition = True
        self.settings.set("vision.face_recognition", True)
        self.db.execute("DELETE FROM faces WHERE name=?", (name,))
        self.db.execute("INSERT INTO faces(name, samples, created_at) VALUES(?,?,?)", (name, len(samples), time.time()))
        return {"ok": True, "message": f"Enrolled '{name}' with {len(samples)} face sample(s). Recognition is now on."}

    def _load_all_samples(self) -> dict[str, list]:
        path = self.data_dir / "templates.npz"
        if not path.exists():
            return {}
        import numpy as np
        out: dict[str, list] = {}
        try:
            data = np.load(path)
            for key in data.files:
                label = key.rsplit("__", 1)[0]
                out.setdefault(label, []).append(data[key])
        except Exception:
            return {}
        return out

    def people(self) -> list[dict[str, Any]]:
        return self.db.query("SELECT * FROM faces ORDER BY name")

    def delete_person(self, name: str) -> dict[str, Any]:
        stored = self._load_all_samples()
        if name not in stored:
            return {"ok": False, "message": f"No enrolled face named '{name}'."}
        stored.pop(name, None)
        import numpy as np
        bundle = {f"{label}__{i}": img for label, imgs in stored.items() for i, img in enumerate(imgs)}
        if bundle:
            np.savez_compressed(self.data_dir / "templates.npz", **bundle)
        elif (self.data_dir / "templates.npz").exists():
            (self.data_dir / "templates.npz").unlink()
        labels = list(stored.keys())
        if bundle:
            cv2 = _cv2()
            recognizer = cv2.face.LBPHFaceRecognizer_create()
            images, ids = [], []
            for index, label in enumerate(labels):
                for img in stored[label]:
                    images.append(img)
                    ids.append(index)
            recognizer.train(images, np.array(ids))
            recognizer.write(str(self._model_path()))
            self._recognizer = recognizer
            self._labels = labels
            self._labels_path().write_text(json.dumps(labels), encoding="utf-8")
        else:
            for path in (self._model_path(), self._labels_path()):
                if path.exists():
                    path.unlink()
            self._recognizer = None
            self._labels = []
        self.db.execute("DELETE FROM faces WHERE name=?", (name,))
        return {"ok": True, "message": f"Deleted face templates for '{name}'."}

    def set_recognition(self, enabled: bool) -> None:
        self.enabled_recognition = bool(enabled)
        self.settings.set("vision.face_recognition", bool(enabled))
