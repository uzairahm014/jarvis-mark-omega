"""Webcam vision: live preview, face detection/enrolment, gesture recognition."""
from __future__ import annotations

from collections import deque

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QCheckBox, QFrame, QHBoxLayout, QInputDialog, QLabel, QListWidget,
                               QPushButton, QVBoxLayout, QWidget)

from ..widgets import HudFrame, frame_to_pixmap


class VisionView(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.frames: deque = deque(maxlen=40)
        self._last_gesture = ""
        self._gesture_cooldown = 0.0

        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # --- preview panel ---
        preview_panel = HudFrame()
        preview_panel.setObjectName("Panel")
        pv = QVBoxLayout(preview_panel)
        pv.setContentsMargins(12, 12, 12, 12)
        header = QHBoxLayout()
        title = QLabel("LIVE FEED")
        title.setObjectName("SectionLabel")
        header.addWidget(title)
        header.addStretch(1)
        self.cam_state = QLabel("● CAMERA OFF")
        self.cam_state.setObjectName("StateChip")
        header.addWidget(self.cam_state)
        pv.addLayout(header)

        self.preview = QLabel("Camera is off.\nPress START CAMERA to open the webcam.\nJARVIS will ask for permission the first time.")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(480, 360)
        self.preview.setStyleSheet("QLabel{background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 rgba(6,20,32,0.96), stop:1 rgba(2,8,14,0.98)); border:1px solid rgba(56,217,255,0.22); border-left:2px solid rgba(56,217,255,0.45); border-radius:0px; color:#93b4c9; font-size:12.5px;}")
        pv.addWidget(self.preview, 1)

        controls = QHBoxLayout()
        self.start_btn = QPushButton("START CAMERA")
        self.start_btn.setObjectName("Primary")
        self.start_btn.clicked.connect(lambda: self.ctx.bus.emit("camera.start"))
        self.stop_btn = QPushButton("STOP")
        self.stop_btn.clicked.connect(lambda: self.ctx.bus.emit("camera.stop"))
        self.ask_btn = QPushButton("ASK JARVIS WHAT IT SEES")
        self.ask_btn.clicked.connect(self._ask_see)
        controls.addWidget(self.start_btn)
        controls.addWidget(self.stop_btn)
        controls.addWidget(self.ask_btn)
        controls.addStretch(1)
        pv.addLayout(controls)

        self.status_line = QLabel("")
        self.status_line.setObjectName("Dim")
        self.status_line.setWordWrap(True)
        pv.addWidget(self.status_line)
        layout.addWidget(preview_panel, 3)

        # --- side panel ---
        side = HudFrame()
        side.setObjectName("Panel")
        side.setMinimumWidth(290)
        side.setMaximumWidth(340)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(12, 12, 12, 12)
        sv.setSpacing(8)

        cap_title = QLabel("RECOGNITION")
        cap_title.setObjectName("SectionLabel")
        sv.addWidget(cap_title)

        readout = HudFrame()
        readout.setObjectName("MetricCard")
        rl = QVBoxLayout(readout)
        rl.setContentsMargins(12, 10, 12, 10)
        rl.setSpacing(4)
        self.gesture_label = QLabel("Gesture: —")
        self.gesture_label.setStyleSheet("font-size: 15px; font-weight: 600; color:#8fe9ff;")
        rl.addWidget(self.gesture_label)
        self.gesture_conf = QLabel("Confidence: —")
        self.gesture_conf.setObjectName("Dim")
        rl.addWidget(self.gesture_conf)
        self.faces_label = QLabel("Faces detected: —")
        self.faces_label.setObjectName("Dim")
        self.faces_label.setWordWrap(True)
        rl.addWidget(self.faces_label)
        sv.addWidget(readout)

        self.gesture_check = QCheckBox("Enable gesture recognition")
        self.gesture_check.setChecked(bool(ctx.settings.get("vision.gestures", False)))
        self.gesture_check.toggled.connect(self._toggle_gestures)
        sv.addWidget(self.gesture_check)

        self.face_check = QCheckBox("Enable face recognition (opt-in)")
        self.face_check.setChecked(bool(ctx.settings.get("vision.face_recognition", False)))
        self.face_check.toggled.connect(self._toggle_face)
        sv.addWidget(self.face_check)

        self.backend_label = QLabel("")
        self.backend_label.setObjectName("Dim")
        self.backend_label.setWordWrap(True)
        self.backend_label.setStyleSheet("font-size: 11px; color: #7fa3ba;")
        sv.addWidget(self.backend_label)
        self._update_backend_label()

        enrol_title = QLabel("FACE ENROLMENT")
        enrol_title.setObjectName("SectionLabel")
        sv.addWidget(enrol_title)
        note = QLabel("Enrolment stores face templates only on this PC. Press ENROL, look at the camera, then type a name. No images leave your computer.")
        note.setObjectName("Dim")
        note.setWordWrap(True)
        note.setStyleSheet("font-size: 11px; color: #7fa3ba;")
        sv.addWidget(note)
        self.enrol_btn = QPushButton("ENROL FACE FROM CAMERA")
        self.enrol_btn.clicked.connect(self._enrol)
        sv.addWidget(self.enrol_btn)

        people_title = QLabel("ENROLLED PEOPLE")
        people_title.setObjectName("SectionLabel")
        sv.addWidget(people_title)
        self.people_hint = QLabel("No one enrolled yet. Press ENROL FACE FROM CAMERA to add a person.")
        self.people_hint.setObjectName("Dim")
        self.people_hint.setWordWrap(True)
        self.people_hint.setStyleSheet("font-size: 11px; color: #7fa3ba;")
        sv.addWidget(self.people_hint)
        self.people_list = QListWidget()
        self.people_list.setMaximumHeight(110)
        sv.addWidget(self.people_list)
        self.delete_person_btn = QPushButton("DELETE SELECTED PERSON")
        self.delete_person_btn.setObjectName("Danger")
        self.delete_person_btn.clicked.connect(self._delete_person)
        sv.addWidget(self.delete_person_btn)

        gesture_title = QLabel("GESTURE ACTIONS")
        gesture_title.setObjectName("SectionLabel")
        sv.addWidget(gesture_title)
        gnote = QLabel("Open palm → wake voice listening · Swipe left/right → change panel · Thumb up → approve prompt · "
                       "Fist → stop JARVIS speaking · Two fingers → toggle mini overlay")
        gnote.setObjectName("Dim")
        gnote.setWordWrap(True)
        gnote.setStyleSheet("font-size: 11px; color: #7fa3ba;")
        sv.addWidget(gnote)
        sv.addStretch(1)
        layout.addWidget(side, 1)

        self.refresh_people()
        self._decay_timer = QTimer(self)
        self._decay_timer.setInterval(1200)
        self._decay_timer.timeout.connect(self._reset_gesture_display)
        self._decay_timer.start()

    # -- configuration toggles ---------------------------------------
    def _toggle_gestures(self, checked: bool) -> None:
        self.ctx.settings.set("vision.gestures", bool(checked))

    def _toggle_face(self, checked: bool) -> None:
        self.ctx.face.set_recognition(bool(checked))
        self.status_line.setText("Face recognition enabled. Only enrolled people are named." if checked else "Face recognition disabled. Faces are only counted.")

    def _update_backend_label(self) -> None:
        backend = self.ctx.gestures.backend
        if backend == "mediapipe":
            text = "Hand tracking backend: MediaPipe (21 landmarks)."
        elif backend == "opencv":
            text = "Hand tracking backend: OpenCV contour fallback (palm/fist/swipe only). Install mediapipe for full gestures."
        else:
            text = "Hand tracking backend: unavailable. Install opencv-python (and mediapipe for full gestures)."
        self.backend_label.setText(text)

    # -- frame pipeline ----------------------------------------------
    def camera_state(self, running: bool, error: str = "") -> None:
        if running:
            self.cam_state.setText("● CAMERA LIVE")
            self.cam_state.setStyleSheet("QLabel#StateChip{border:1px solid #35e6a8;border-left:3px solid #35e6a8;border-radius:0px;padding:3px 12px;font-family:'Cascadia Mono','Consolas',monospace;font-size:10px;letter-spacing:2px;color:#35e6a8;}")
            self.status_line.setText(f"Camera index {self.ctx.settings.get('vision.webcam_index', 0)} streaming.")
        else:
            self.cam_state.setText("● CAMERA OFF")
            self.cam_state.setStyleSheet("QLabel#StateChip{border:1px solid rgba(255,85,99,0.5);border-left:3px solid #ff5563;border-radius:0px;padding:3px 12px;font-family:'Cascadia Mono','Consolas',monospace;font-size:10px;letter-spacing:2px;color:#ff5563;}")
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Camera is off.\nPress START CAMERA to open the webcam.\nJARVIS will ask for permission the first time.")
            if error:
                self.status_line.setText(error)

    def on_frame(self, frame, result: dict) -> None:
        self.frames.append(frame)
        pixmap = frame_to_pixmap(frame, 960)
        if result:
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            sx = pixmap.width() / frame.shape[1]
            sy = pixmap.height() / frame.shape[0]
            for face in result.get("faces", []):
                x, y, w, h = face["box"]
                known = face.get("name") and face["name"] != "unknown"
                color = QColor("#37e6a2") if known else QColor("#00d4ff")
                painter.setPen(QPen(color, 2))
                painter.drawRect(int(x * sx), int(y * sy), int(w * sx), int(h * sy))
                label = face["name"] if known else "face"
                if known:
                    label += f" {int(face.get('confidence', 0) * 100)}%"
                painter.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
                painter.fillRect(int(x * sx), int(y * sy) - 18, painter.fontMetrics().horizontalAdvance(label) + 10, 18, QColor(3, 12, 20, 200))
                painter.setPen(color)
                painter.drawText(int(x * sx) + 5, int(y * sy) - 5, label)
            for hand in result.get("landmarks", []):
                painter.setPen(QPen(QColor("#ffb020"), 2))
                points = hand[:5] if len(hand) <= 5 else hand
                for px, py in points:
                    painter.drawEllipse(int(px * sx) - 3, int(py * sy) - 3, 6, 6)
            if result.get("gesture"):
                g = result["gesture"].replace("_", " ").upper()
                painter.setFont(QFont("Segoe UI", 12, QFont.Weight.Bold))
                painter.setPen(QColor("#ffb020"))
                painter.drawText(14, 26, f"{g}  {int(result.get('confidence', 0) * 100)}%")
            painter.end()
        self.preview.setPixmap(pixmap)
        faces = result.get("faces", []) if result else []
        if faces:
            names = [f"{f['name']} ({int(f.get('confidence', 0) * 100)}%)" if f["name"] != "unknown" else "unknown" for f in faces]
            self.faces_label.setText(f"Faces detected: {len(faces)} — " + ", ".join(names))
        else:
            self.faces_label.setText("Faces detected: 0")
        gesture = (result or {}).get("gesture", "")
        if gesture:
            self._last_gesture = gesture
            self.gesture_label.setText("Gesture: " + gesture.replace("_", " ").title())
            self.gesture_conf.setText(f"Confidence: {int(result.get('confidence', 0) * 100)}%")

    def _reset_gesture_display(self) -> None:
        if self._last_gesture:
            self._last_gesture = ""
            self.gesture_label.setText("Gesture: —")
            self.gesture_conf.setText("Confidence: —")

    # -- actions -----------------------------------------------------
    def _ask_see(self) -> None:
        self.ctx.assistant.submit("Look through my webcam and tell me what is in front of me.", source="ui")

    def _enrol(self) -> None:
        if not self.ctx.webcam_stream.running:
            self.status_line.setText("Start the camera first, then enrol.")
            return
        name, ok = QInputDialog.getText(self, "Enrol face", "Name for this person:")
        if not ok or not name.strip():
            return
        frames = list(self.frames)[-25:]
        if len(frames) < 3:
            self.status_line.setText("Not enough camera frames yet. Wait a moment and try again.")
            return
        result = self.ctx.face.enrol(name.strip(), frames, self.ctx.permissions)
        self.status_line.setText(result.get("message", ""))
        if result.get("ok"):
            self.face_check.blockSignals(True)
            self.face_check.setChecked(True)
            self.face_check.blockSignals(False)
            self.refresh_people()

    def refresh_people(self) -> None:
        self.people_list.clear()
        people = self.ctx.face.people()
        for person in people:
            self.people_list.addItem(f"{person['name']}  ({person['samples']} samples)")
        self.people_hint.setVisible(not people)
        self.people_list.setVisible(bool(people))

    def _delete_person(self) -> None:
        item = self.people_list.currentItem()
        if not item:
            self.status_line.setText("Select a person to delete.")
            return
        name = item.text().split("  (")[0]
        result = self.ctx.face.delete_person(name)
        self.status_line.setText(result.get("message", ""))
        self.refresh_people()
