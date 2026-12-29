"""Settings centre: AI providers, voice, vision, appearance, security, remote access, system."""
from __future__ import annotations

import sys
import threading
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QFrame, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit,
                               QPushButton, QScrollArea, QSlider, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from ... import __version__
from ...core.permissions import ALL_PERMISSIONS
from ...remote.server import qr_png
from ...voice.audio_engine import list_input_devices, list_output_devices


def _scroll(widget: QWidget) -> QScrollArea:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setWidget(widget)
    return area


def _group(title: str) -> tuple[QGroupBox, QFormLayout]:
    box = QGroupBox(title)
    form = QFormLayout(box)
    form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
    form.setHorizontalSpacing(14)
    form.setVerticalSpacing(8)
    return box, form


class SettingsView(QWidget):
    update_requested = Signal()
    update_install_requested = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.settings = ctx.settings
        self._health_results: list[tuple] = []
        self._voice_choices: list[dict] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        self.tabs = QTabWidget()
        root.addWidget(self.tabs)
        self.tabs.addTab(self._build_ai(), "AI PROVIDERS")
        self.tabs.addTab(self._build_voice(), "VOICE")
        self.tabs.addTab(self._build_vision(), "VISION")
        self.tabs.addTab(self._build_security(), "SECURITY")
        self.tabs.addTab(self._build_remote(), "REMOTE ACCESS")
        self.tabs.addTab(self._build_system(), "SYSTEM / APPEARANCE")

        self._poll = QTimer(self)
        self._poll.setInterval(250)
        self._poll.timeout.connect(self._drain_health)
        self._poll.start()
        self._voice_poll = QTimer(self)
        self._voice_poll.setSingleShot(True)
        self._voice_poll.timeout.connect(self._drain_voices)
        self._voice_poll.start(300)

    # =====================================================================
    # AI PROVIDERS
    # =====================================================================
    def _build_ai(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        # --- general ---
        general_box, form = _group("GENERAL")
        self.active_provider = QComboBox()
        self.provider_keys = list((self.settings.get("ai.providers", {}) or {}).keys())
        for name in self.provider_keys:
            self.active_provider.addItem(f"{self.settings.get(f'ai.providers.{name}.label', name)} ({name})", name)
        current_active = self.settings.get("ai.active_provider", "")
        if current_active in self.provider_keys:
            self.active_provider.setCurrentIndex(self.provider_keys.index(current_active))
        form.addRow("Active provider", self.active_provider)
        self.temperature = QDoubleSpinBox()
        self.temperature.setRange(0.0, 2.0)
        self.temperature.setSingleStep(0.1)
        self.temperature.setValue(float(self.settings.get("ai.temperature", 0.6)))
        form.addRow("Temperature", self.temperature)
        self.max_tokens = QSpinBox()
        self.max_tokens.setRange(256, 32000)
        self.max_tokens.setSingleStep(256)
        self.max_tokens.setValue(int(self.settings.get("ai.max_tokens", 2048)))
        form.addRow("Max answer tokens", self.max_tokens)
        self.max_iters = QSpinBox()
        self.max_iters.setRange(1, 20)
        self.max_iters.setValue(int(self.settings.get("ai.max_tool_iterations", 8)))
        form.addRow("Max tool steps per request", self.max_iters)
        self.timeout_spin = QSpinBox()
        self.timeout_spin.setRange(10, 600)
        self.timeout_spin.setValue(int(self.settings.get("ai.timeout", 90)))
        self.timeout_spin.setSuffix(" s")
        form.addRow("Request timeout", self.timeout_spin)
        layout.addWidget(general_box)

        # --- roles ---
        roles_box, role_form = _group("MODEL ROLES (leave blank to use the active provider's default model)")
        self.role_provider_combos: dict[str, QComboBox] = {}
        self.role_model_edits: dict[str, QLineEdit] = {}
        for role in ("chat", "fast", "reasoning", "vision", "coding", "research"):
            row = QHBoxLayout()
            combo = QComboBox()
            combo.addItem("(use active provider)", "")
            for name in self.provider_keys:
                combo.addItem(self.settings.get(f"ai.providers.{name}.label", name), name)
            cfg = self.settings.get(f"ai.roles.{role}", {}) or {}
            if cfg.get("provider") in self.provider_keys:
                combo.setCurrentIndex(self.provider_keys.index(cfg["provider"]) + 1)
            edit = QLineEdit(cfg.get("model", ""))
            edit.setPlaceholderText("default model")
            row.addWidget(combo, 1)
            row.addWidget(edit, 1)
            self.role_provider_combos[role] = combo
            self.role_model_edits[role] = edit
            role_form.addRow(role.capitalize(), row)
        layout.addWidget(roles_box)

        # --- providers ---
        self.provider_widgets: dict[str, dict] = {}
        providers = self.settings.get("ai.providers", {}) or {}
        for name, cfg in providers.items():
            box, form_p = _group(f"{cfg.get('label', name).upper()}  ·  {cfg.get('kind', 'openai_compat')}")
            key_edit = QLineEdit()
            key_edit.setEchoMode(QLineEdit.EchoMode.Password)
            masked = self.settings.masked_key(name)
            key_edit.setPlaceholderText("API key saved: " + masked if masked else ("Not needed for local endpoints" if not cfg.get("needs_key", True) else "Paste API key"))
            if not cfg.get("needs_key", True):
                key_edit.setEnabled(False)
            url_edit = QLineEdit(cfg.get("base_url", ""))
            model_edit = QLineEdit(cfg.get("model", ""))
            vision_edit = QLineEdit(cfg.get("vision_model", ""))
            vision_edit.setPlaceholderText("vision-capable model (optional)")
            enabled = QCheckBox("Enabled")
            enabled.setChecked(bool(cfg.get("enabled", True)))
            row = QHBoxLayout()
            test_btn = QPushButton("TEST CONNECTION")
            test_btn.clicked.connect(lambda _=False, n=name: self._test_provider(n))
            models_btn = QPushButton("LIST MODELS")
            models_btn.clicked.connect(lambda _=False, n=name: self._list_models(n))
            status = QLabel("")
            status.setObjectName("Dim")
            status.setWordWrap(True)
            row.addWidget(test_btn)
            row.addWidget(models_btn)
            row.addWidget(enabled)
            row.addStretch(1)
            form_p.addRow("API key", key_edit)
            form_p.addRow("Base URL", url_edit)
            form_p.addRow("Model", model_edit)
            form_p.addRow("Vision model", vision_edit)
            form_p.addRow(row)
            form_p.addRow(status)
            layout.addWidget(box)
            self.provider_widgets[name] = {"key": key_edit, "url": url_edit, "model": model_edit,
                                           "vision": vision_edit, "enabled": enabled, "status": status, "box": box}

        save_row = QHBoxLayout()
        save_btn = QPushButton("SAVE & RELOAD AI SETTINGS")
        save_btn.setObjectName("Primary")
        save_btn.clicked.connect(self._save_ai)
        self.ai_status = QLabel("")
        self.ai_status.setObjectName("Dim")
        save_row.addWidget(save_btn)
        save_row.addWidget(self.ai_status, 1)
        layout.addLayout(save_row)
        hint = QLabel("Free/local options: Ollama, LM Studio and llama.cpp run on this PC without an API key. Cloud keys are billed by their provider; free tiers have limits.")
        hint.setObjectName("Dim")
        hint.setWordWrap(True)
        hint.setStyleSheet("font-size: 10px;")
        layout.addWidget(hint)
        layout.addStretch(1)
        return _scroll(page)

    def _save_ai(self) -> None:
        for name, widgets in self.provider_widgets.items():
            base = f"ai.providers.{name}"
            self.settings.set(f"{base}.base_url", widgets["url"].text().strip(), save=False)
            self.settings.set(f"{base}.model", widgets["model"].text().strip(), save=False)
            self.settings.set(f"{base}.vision_model", widgets["vision"].text().strip(), save=False)
            self.settings.set(f"{base}.enabled", bool(widgets["enabled"].isChecked()), save=False)
            if widgets["key"].isEnabled() and widgets["key"].text().strip():
                self.settings.set_api_key(name, widgets["key"].text().strip())
                widgets["key"].clear()
                widgets["key"].setPlaceholderText("API key saved: " + self.settings.masked_key(name))
            elif widgets["key"].isEnabled() and widgets["key"].placeholderText().startswith("API key saved:") is False:
                pass
        self.settings.set("ai.active_provider", self.active_provider.currentData(), save=False)
        self.settings.set("ai.temperature", float(self.temperature.value()), save=False)
        self.settings.set("ai.max_tokens", int(self.max_tokens.value()), save=False)
        self.settings.set("ai.max_tool_iterations", int(self.max_iters.value()), save=False)
        self.settings.set("ai.timeout", int(self.timeout_spin.value()), save=True)
        for role in self.role_provider_combos:
            self.settings.set(f"ai.roles.{role}", {"provider": self.role_provider_combos[role].currentData() or "",
                                                    "model": self.role_model_edits[role].text().strip()}, save=False)
        self.settings.save()
        self.ctx.reload_ai()
        status = self.ctx.router.status()
        self.ai_status.setText(f"Saved. Ready providers: {', '.join(status['ready']) or 'none'} · active: {status['active'] or '—'} ({status['model'] or '—'})")

    def _test_provider(self, name: str) -> None:
        widgets = self.provider_widgets[name]
        widgets["status"].setText("Testing connection…")
        if widgets["key"].isEnabled() and widgets["key"].text().strip():
            self.settings.set_api_key(name, widgets["key"].text().strip())
            widgets["key"].clear()
            widgets["key"].setPlaceholderText("API key saved: " + self.settings.masked_key(name))
        self.settings.set(f"ai.providers.{name}.base_url", widgets["url"].text().strip())
        self.ctx.reload_ai()

        def job():
            ok, message = self.ctx.router.health(name)
            self._health_results.append((name, ok, message))

        threading.Thread(target=job, daemon=True).start()

    def _drain_health(self) -> None:
        while self._health_results:
            name, ok, message = self._health_results.pop(0)
            if name in self.provider_widgets:
                label = self.provider_widgets[name]["status"]
                label.setStyleSheet("color:#37e6a2;" if ok else "color:#ff8a92;")
                label.setText(("✓ " if ok else "✕ ") + message)

    def _list_models(self, name: str) -> None:
        widgets = self.provider_widgets[name]
        widgets["status"].setText("Fetching model list…")
        self.ctx.reload_ai()

        def job():
            models = self.ctx.router.list_models(name)
            self._health_results.append((name, bool(models), ("Models: " + ", ".join(models[:25]) + ("…" if len(models) > 25 else "")) if models else "No models returned. Set the key / start the server and try again."))

        threading.Thread(target=job, daemon=True).start()

    # =====================================================================
    # VOICE
    # =====================================================================
    def _build_voice(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)

        listening_box, form = _group("LISTENING (use the microphone button at the bottom to enable voice)")
        self.wake_enabled = QCheckBox("Wake word mode ('Hey JARVIS' starts listening, with follow-up window)")
        self.wake_enabled.setChecked(bool(self.settings.get("voice.wake_enabled", False)))
        form.addRow(self.wake_enabled)
        self.wake_word = QLineEdit(self.settings.get("voice.wake_word", "jarvis"))
        form.addRow("Wake word", self.wake_word)
        self.stt_backend = QComboBox()
        for key, label in (("auto", "Auto (local if installed, else cloud)"), ("faster_whisper", "Local faster-whisper"), ("cloud", "Cloud (Groq / OpenAI Whisper)")):
            self.stt_backend.addItem(label, key)
        self.stt_backend.setCurrentIndex(max(0, self.stt_backend.findData(self.settings.get("voice.stt_backend", "auto"))))
        form.addRow("Speech recognition", self.stt_backend)
        self.whisper_model = QComboBox()
        self.whisper_model.addItems(["tiny.en", "base.en", "small.en", "medium.en", "large-v3", "tiny", "base", "small"])
        self.whisper_model.setCurrentText(self.settings.get("voice.whisper_model", "base.en"))
        form.addRow("Local Whisper model", self.whisper_model)
        self.language = QLineEdit(self.settings.get("voice.language", "en"))
        form.addRow("Language code", self.language)
        self.stt_info = QLabel("")
        self.stt_info.setObjectName("Dim")
        self.stt_info.setWordWrap(True)
        form.addRow(self.stt_info)
        self.input_device = QComboBox()
        self.input_device.addItem("System default", "")
        for description in list_input_devices():
            self.input_device.addItem(description, description)
        wanted = self.settings.get("voice.input_device", "")
        idx = self.input_device.findData(wanted)
        self.input_device.setCurrentIndex(idx if idx >= 0 else 0)
        form.addRow("Microphone", self.input_device)
        self.vad = QDoubleSpinBox()
        self.vad.setRange(0.003, 0.2)
        self.vad.setSingleStep(0.003)
        self.vad.setDecimals(3)
        self.vad.setValue(float(self.settings.get("voice.vad_threshold", 0.015)))
        form.addRow("Voice activity threshold", self.vad)
        self.silence = QSpinBox()
        self.silence.setRange(300, 3000)
        self.silence.setSingleStep(100)
        self.silence.setValue(int(self.settings.get("voice.silence_ms", 900)))
        self.silence.setSuffix(" ms")
        form.addRow("Pause that ends speech", self.silence)
        self.followup = QSpinBox()
        self.followup.setRange(2, 60)
        self.followup.setValue(int(self.settings.get("voice.followup_seconds", 8)))
        self.followup.setSuffix(" s")
        form.addRow("Follow-up window (wake mode)", self.followup)
        self.barge_in = QCheckBox("Allow interrupting JARVIS while it speaks (barge-in)")
        self.barge_in.setChecked(bool(self.settings.get("voice.barge_in", True)))
        form.addRow(self.barge_in)
        layout.addWidget(listening_box)

        speaking_box, form2 = _group("SPEAKING")
        self.tts_backend = QComboBox()
        for key, label in (("auto", "Auto (neural edge-tts if installed, else Windows SAPI)"), ("edge", "Neural voice (edge-tts, internet)"), ("sapi", "Windows local voices (SAPI)")):
            self.tts_backend.addItem(label, key)
        self.tts_backend.setCurrentIndex(max(0, self.tts_backend.findData(self.settings.get("voice.tts_backend", "auto"))))
        form2.addRow("Voice engine", self.tts_backend)
        self.tts_voice = QComboBox()
        self.tts_voice.setEditable(True)
        self.tts_voice.addItem("(engine default)", "")
        self.tts_voice.setCurrentText(self.settings.get("voice.tts_voice", "") or "(engine default)")
        self.tts_voice.currentTextChanged.connect(lambda _t: self._update_rate_label())
        form2.addRow("Voice", self.tts_voice)
        self.tts_info = QLabel("Loading available voices…")
        self.tts_info.setObjectName("Dim")
        self.tts_info.setWordWrap(True)
        form2.addRow(self.tts_info)
        rate_row = QHBoxLayout()
        self.tts_rate = QSlider(Qt.Orientation.Horizontal)
        self.tts_rate.setRange(-10, 10)
        self.tts_rate.setValue(int(self.settings.get("voice.tts_rate", 0)))
        self.tts_rate_label = QLabel("0")
        self.tts_rate.valueChanged.connect(self._update_rate_label)
        rate_row.addWidget(self.tts_rate, 1)
        rate_row.addWidget(self.tts_rate_label)
        form2.addRow("Speech rate", rate_row)
        vol_row = QHBoxLayout()
        self.tts_volume = QSlider(Qt.Orientation.Horizontal)
        self.tts_volume.setRange(0, 100)
        self.tts_volume.setValue(int(self.settings.get("voice.tts_volume", 100)))
        self.tts_volume_label = QLabel(f"{self.tts_volume.value()}%")
        self.tts_volume.valueChanged.connect(lambda v: self.tts_volume_label.setText(f"{v}%"))
        vol_row.addWidget(self.tts_volume, 1)
        vol_row.addWidget(self.tts_volume_label)
        form2.addRow("Volume", vol_row)
        self.output_device = QComboBox()
        self.output_device.addItem("System default", "")
        for description in list_output_devices():
            self.output_device.addItem(description, description)
        wanted_out = self.settings.get("voice.output_device", "")
        idx_out = self.output_device.findData(wanted_out)
        self.output_device.setCurrentIndex(idx_out if idx_out >= 0 else 0)
        form2.addRow("Speakers", self.output_device)
        layout.addWidget(speaking_box)

        quiet_box, form3 = _group("QUIET HOURS")
        self.quiet_enabled = QCheckBox("Do not speak or notify during quiet hours (urgent alerts still pass)")
        self.quiet_enabled.setChecked(bool(self.settings.get("app.quiet_hours.enabled", False)))
        form3.addRow(self.quiet_enabled)
        times = QHBoxLayout()
        self.quiet_start = QLineEdit(self.settings.get("app.quiet_hours.start", "22:00"))
        self.quiet_end = QLineEdit(self.settings.get("app.quiet_hours.end", "07:00"))
        times.addWidget(QLabel("From")); times.addWidget(self.quiet_start)
        times.addWidget(QLabel("to")); times.addWidget(self.quiet_end)
        form3.addRow("Quiet window (HH:MM)", times)
        layout.addWidget(quiet_box)

        row = QHBoxLayout()
        save_btn = QPushButton("SAVE VOICE SETTINGS")
        save_btn.setObjectName("Primary")
        save_btn.clicked.connect(self._save_voice)
        test_btn = QPushButton("TEST VOICE")
        test_btn.setToolTip("Enable the microphone first, then press to hear JARVIS speak.")
        test_btn.clicked.connect(self._test_voice)
        self.voice_status = QLabel("")
        self.voice_status.setObjectName("Dim")
        self.voice_status.setWordWrap(True)
        row.addWidget(save_btn); row.addWidget(test_btn); row.addWidget(self.voice_status, 1)
        layout.addLayout(row)
        layout.addStretch(1)
        self._refresh_stt_info()
        return _scroll(page)

    def _update_rate_label(self) -> None:
        value = self.tts_rate.value()
        self.tts_rate_label.setText("normal" if value == 0 else (f"+{value}" if value > 0 else str(value)))

    def _refresh_stt_info(self) -> None:
        if self.ctx.voice is not None:
            info = self.ctx.voice.recognizer.status()
            self.stt_info.setText(("✓ " if info["available"] else "✕ ") + info["detail"])
            self.stt_info.setStyleSheet("color:#37e6a2;" if info["available"] else "color:#ff8a92;")

    def _drain_voices(self) -> None:
        if self.ctx.voice is None:
            self.tts_info.setText("Voice service not available.")
            return
        voices = self.ctx.voice.synth.all_voices()
        self._voice_choices = voices
        current = self.tts_voice.currentText()
        self.tts_voice.blockSignals(True)
        self.tts_voice.clear()
        self.tts_voice.addItem("(engine default)", "")
        for voice in voices:
            label = f"{voice['name']}  [{voice['engine']}]"
            self.tts_voice.addItem(label, voice["name"])
            if voice["name"] == self.settings.get("voice.tts_voice", ""):
                self.tts_voice.setCurrentIndex(self.tts_voice.count() - 1)
        self.tts_voice.setEditText(current if current != "" or not self.settings.get("voice.tts_voice") else self.settings.get("voice.tts_voice", ""))
        self.tts_voice.blockSignals(False)
        edge = sum(1 for v in voices if v["engine"] == "edge")
        sapi = sum(1 for v in voices if v["engine"] == "sapi")
        self.tts_info.setText(f"{edge} neural voices (edge-tts) and {sapi} Windows voices found." if voices else "No speech voices found. Install edge-tts or Windows speech voices.")

    def _save_voice(self) -> None:
        s = self.settings
        s.set("voice.wake_enabled", bool(self.wake_enabled.isChecked()), save=False)
        s.set("voice.wake_word", self.wake_word.text().strip() or "jarvis", save=False)
        s.set("voice.stt_backend", self.stt_backend.currentData(), save=False)
        s.set("voice.whisper_model", self.whisper_model.currentText(), save=False)
        s.set("voice.language", self.language.text().strip() or "en", save=False)
        s.set("voice.input_device", self.input_device.currentData() or "", save=False)
        s.set("voice.vad_threshold", float(self.vad.value()), save=False)
        s.set("voice.silence_ms", int(self.silence.value()), save=False)
        s.set("voice.followup_seconds", int(self.followup.value()), save=False)
        s.set("voice.barge_in", bool(self.barge_in.isChecked()), save=False)
        s.set("voice.tts_backend", self.tts_backend.currentData(), save=False)
        text = self.tts_voice.currentText()
        if text.startswith("(engine default)"):
            voice = ""
        else:
            voice = self.tts_voice.currentData() or text.split("  [")[0].strip()
        s.set("voice.tts_voice", voice, save=False)
        s.set("voice.tts_rate", int(self.tts_rate.value()), save=False)
        s.set("voice.tts_volume", int(self.tts_volume.value()), save=False)
        s.set("voice.output_device", self.output_device.currentData() or "", save=False)
        s.set("app.quiet_hours", {"enabled": bool(self.quiet_enabled.isChecked()), "start": self.quiet_start.text().strip() or "22:00", "end": self.quiet_end.text().strip() or "07:00"}, save=True)
        if self.ctx.voice is not None:
            self.ctx.voice.wake = type(self.ctx.voice.wake)(s.get("voice.wake_word", "jarvis"))
            if s.get("voice.enabled", False) and self.ctx.voice.engine.capturing:
                self.ctx.voice.set_mode("wake" if self.wake_enabled.isChecked() else "ptt")
            self._refresh_stt_info()
        self.voice_status.setText("Voice settings saved.")
        self.voice_status.setStyleSheet("color:#37e6a2;")

    def _test_voice(self) -> None:
        if self.ctx.voice is None:
            self.voice_status.setText("Voice service unavailable.")
            return
        if not self.settings.get("voice.enabled", False):
            self.voice_status.setText("Enable the microphone first (microphone button at the bottom), then test.")
            return
        ok = self.ctx.voice.speak("Systems online. JARVIS is ready, sir.", urgent=True)
        self.voice_status.setText("Speaking test phrase…" if ok else "Could not start speech synthesis. Check the activity line.")

    # =====================================================================
    # VISION
    # =====================================================================
    def _build_vision(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)
        box, form = _group("CAMERA / VISION")
        self.cam_index = QSpinBox()
        self.cam_index.setRange(0, 9)
        self.cam_index.setValue(int(self.settings.get("vision.webcam_index", 0)))
        form.addRow("Camera index", self.cam_index)
        self.face_rec = QCheckBox("Face recognition (opt-in, templates stored locally on this PC)")
        self.face_rec.setChecked(bool(self.settings.get("vision.face_recognition", False)))
        form.addRow(self.face_rec)
        self.gestures_on = QCheckBox("Gesture recognition")
        self.gestures_on.setChecked(bool(self.settings.get("vision.gestures", False)))
        form.addRow(self.gestures_on)
        self.screen_allowed = QCheckBox("Allow screen capture for 'look at my screen'")
        self.screen_allowed.setChecked(bool(self.settings.get("vision.screen_allowed", True)))
        form.addRow(self.screen_allowed)
        self.gesture_conf = QDoubleSpinBox()
        self.gesture_conf.setRange(0.3, 0.99)
        self.gesture_conf.setSingleStep(0.05)
        self.gesture_conf.setValue(float(self.settings.get("vision.gesture_confidence", 0.7)))
        form.addRow("Gesture confidence threshold", self.gesture_conf)
        self.vision_info = QLabel("")
        self.vision_info.setObjectName("Dim")
        self.vision_info.setWordWrap(True)
        form.addRow(self.vision_info)
        layout.addWidget(box)
        save_btn = QPushButton("SAVE VISION SETTINGS")
        save_btn.setObjectName("Primary")
        save_btn.clicked.connect(self._save_vision)
        layout.addWidget(save_btn)
        note = QLabel("Face enrolment and gesture calibration live on the VISION page. Face recognition never runs unless you enable it and enrol people yourself.")
        note.setObjectName("Dim")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        self._refresh_vision_info()
        return _scroll(page)

    def _refresh_vision_info(self) -> None:
        try:
            import cv2
            cv_text = f"OpenCV {cv2.__version__} installed"
        except Exception:
            cv_text = "OpenCV is NOT installed (webcam vision disabled). Run: pip install opencv-python"
        backend = self.ctx.gestures.backend
        self.vision_info.setText(f"{cv_text} · Hand tracking backend: {backend}")

    def _save_vision(self) -> None:
        s = self.settings
        s.set("vision.webcam_index", int(self.cam_index.value()), save=False)
        s.set("vision.face_recognition", bool(self.face_rec.isChecked()), save=False)
        s.set("vision.gestures", bool(self.gestures_on.isChecked()), save=False)
        s.set("vision.screen_allowed", bool(self.screen_allowed.isChecked()), save=False)
        s.set("vision.gesture_confidence", float(self.gesture_conf.value()), save=True)
        self.ctx.face.set_recognition(bool(self.face_rec.isChecked()))
        self.ctx.gestures.min_confidence = float(self.gesture_conf.value())
        self.ctx.webcam_stream.index = int(self.cam_index.value())

    # =====================================================================
    # SECURITY
    # =====================================================================
    def _build_security(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)
        box, form = _group("PERMISSION RULES")
        self.perm_combos: dict[str, QComboBox] = {}
        for permission, description in ALL_PERMISSIONS.items():
            combo = QComboBox()
            combo.setMinimumWidth(96)
            combo.addItem("Allow", "allow")
            combo.addItem("Ask first", "ask")
            combo.addItem("Deny", "deny")
            combo.setCurrentIndex(max(0, combo.findData(self.ctx.permissions.rule(permission))))
            self.perm_combos[permission] = combo
            row = QHBoxLayout()
            row.addWidget(QLabel(description), 1)
            row.addWidget(combo)
            form.addRow(f"{permission}", row)
        layout.addWidget(box)
        save_btn = QPushButton("APPLY PERMISSION RULES")
        save_btn.setObjectName("Primary")
        save_btn.clicked.connect(self._save_permissions)
        layout.addWidget(save_btn)

        audit_box, audit_layout = _group("AUDIT LOG / EXECUTION HISTORY")
        self.audit_view = QPlainTextEdit()
        self.audit_view.setReadOnly(True)
        self.audit_view.setMinimumHeight(220)
        audit_layout.addRow(self.audit_view)
        refresh_btn = QPushButton("REFRESH AUDIT LOG")
        refresh_btn.clicked.connect(self._refresh_audit)
        audit_layout.addRow(refresh_btn)
        layout.addWidget(audit_box)
        layout.addStretch(1)
        self._refresh_audit()
        return _scroll(page)

    def _save_permissions(self) -> None:
        for permission, combo in self.perm_combos.items():
            self.ctx.permissions.set_rule(permission, combo.currentData())
        QMessageBox.information(self, "Permissions", "Permission rules saved and active immediately.")

    def _refresh_audit(self) -> None:
        audit = self.ctx.permissions.audit(120)
        actions = self.ctx.db.query("SELECT * FROM action_history ORDER BY id DESC LIMIT 60")
        self.audit_view.setPlainText("\n".join(
            f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(entry['created_at']))}  {entry['decision']:<10} {entry['permission']:<22} {entry['action']} {entry['detail'][:80]}"
            for entry in audit))

    # =====================================================================
    # REMOTE
    # =====================================================================
    def _build_remote(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)
        box, form = _group("PRIVATE PHONE DASHBOARD")
        info = QLabel("Use JARVIS on your iPhone or Android phone as an installable web app (PWA). Serve the phone dashboard on your private network: "
                      "bind to 0.0.0.0 — private LAN for home Wi-Fi, or bind to 127.0.0.1 and let Tailscale Serve forward to it. Never expose this port to the public internet.")
        info.setWordWrap(True)
        info.setObjectName("Dim")
        form.addRow(info)
        self.remote_enabled = QCheckBox("Enable remote dashboard")
        self.remote_enabled.setChecked(bool(self.settings.get("remote.enabled", False)))
        form.addRow(self.remote_enabled)
        self.remote_host = QComboBox()
        self.remote_host.addItem("127.0.0.1 — this PC only (use with Tailscale Serve)", "127.0.0.1")
        self.remote_host.addItem("0.0.0.0 — private LAN / Tailscale interface", "0.0.0.0")
        self.remote_host.setCurrentIndex(1 if self.settings.get("remote.host", "127.0.0.1") == "0.0.0.0" else 0)
        form.addRow("Bind address", self.remote_host)
        self.remote_port = QSpinBox()
        self.remote_port.setRange(1024, 65535)
        self.remote_port.setValue(int(self.settings.get("remote.port", 8765)))
        form.addRow("Port", self.remote_port)
        row = QHBoxLayout()
        apply_btn = QPushButton("SAVE & START / STOP SERVER")
        apply_btn.setObjectName("Primary")
        apply_btn.clicked.connect(self._apply_remote)
        self.remote_url = QLabel("")
        self.remote_url.setObjectName("Dim")
        row.addWidget(apply_btn)
        row.addWidget(self.remote_url, 1)
        form.addRow(row)
        layout.addWidget(box)

        pair_box, pair_form = _group("PAIRING")
        code_row = QHBoxLayout()
        self.pair_code = QLabel("------")
        self.pair_code.setStyleSheet("font-size: 26px; font-weight: 700; letter-spacing: 8px; color: #8fe9ff;")
        new_btn = QPushButton("NEW CODE")
        new_btn.clicked.connect(self._new_pair_code)
        code_row.addWidget(self.pair_code)
        code_row.addWidget(new_btn)
        code_row.addStretch(1)
        pair_form.addRow(code_row)
        pair_note = QLabel("In the JARVIS app (Android, iPhone or Mac) say \"pair my PC\" or open Pairing, then scan the QR code below or type the phone link and this 6-digit code within 10 minutes. Codes work once. The phone browser (Safari / Chrome) can also open the link directly.")
        pair_note.setWordWrap(True)
        pair_note.setObjectName("Dim")
        pair_form.addRow(pair_note)
        layout.addWidget(pair_box)

        phone_box, phone_form = _group("OPEN ON YOUR PHONE (iOS / ANDROID)")
        self.phone_qr = QLabel()
        self.phone_qr.setFixedSize(208, 208)
        self.phone_qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.phone_qr.setStyleSheet("background:#03070c; border:1px solid rgba(0,212,255,.25);")
        self.phone_qr.setToolTip("Scan this code in the JARVIS app (say: pair my PC) or with the phone camera to open the phone page.")
        self.remote_phone_url = QLabel("")
        self.remote_phone_url.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.remote_phone_url.setStyleSheet("color:#8fe9ff; font-size: 15px; font-weight: 600;")
        self.remote_phone_hint = QLabel("")
        self.remote_phone_hint.setWordWrap(True)
        self.remote_phone_hint.setObjectName("Dim")
        phone_row = QHBoxLayout()
        phone_row.setSpacing(14)
        phone_row.addWidget(self.phone_qr)
        phone_col = QVBoxLayout()
        phone_col.setSpacing(8)
        phone_col.addWidget(self.remote_phone_url)
        phone_col.addWidget(self.remote_phone_hint)
        phone_col.addStretch(1)
        phone_row.addLayout(phone_col, 1)
        phone_form.addRow(phone_row)
        layout.addWidget(phone_box)

        devices_box, dev_layout = _group("PAIRED DEVICES")
        self.device_list = QListWidget()
        self.device_list.setMaximumHeight(120)
        dev_layout.addRow(self.device_list)
        unpair_btn = QPushButton("REVOKE SELECTED DEVICE")
        unpair_btn.setObjectName("Danger")
        unpair_btn.clicked.connect(self._revoke_device)
        dev_layout.addRow(unpair_btn)
        layout.addWidget(devices_box)

        log_box, log_layout = _group("REMOTE ACCESS LOG")
        self.remote_log = QPlainTextEdit()
        self.remote_log.setReadOnly(True)
        self.remote_log.setMaximumHeight(140)
        log_layout.addRow(self.remote_log)
        layout.addWidget(log_box)
        layout.addStretch(1)
        self._refresh_remote_panel()
        return _scroll(page)

    def _apply_remote(self) -> None:
        s = self.settings
        s.set("remote.enabled", bool(self.remote_enabled.isChecked()), save=False)
        s.set("remote.host", self.remote_host.currentData(), save=False)
        s.set("remote.port", int(self.remote_port.value()), save=True)
        ok, message = self.ctx.restart_remote()
        self.remote_url.setText(message)
        self.remote_url.setStyleSheet("color:#37e6a2;" if ok else "color:#ff8a92;")
        self._refresh_remote_panel()

    def _new_pair_code(self) -> None:
        code = self.ctx.remote.rotate_pairing_code()
        self.pair_code.setText(code)

    def _refresh_remote_panel(self) -> None:
        remote = self.ctx.remote
        if remote.running:
            self.pair_code.setText(remote.pairing_code)
            self.remote_url.setText(f"Running at {remote.url}")
            self.remote_url.setStyleSheet("color:#37e6a2;")
        else:
            self.pair_code.setText("------")
            if not self.remote_url.text():
                self.remote_url.setText("Remote server stopped." if not self.settings.get("remote.enabled", False) else (remote.error or "Not running."))
        self._refresh_phone_box()
        self.device_list.clear()
        for device in self.ctx.db.query("SELECT * FROM remote_devices ORDER BY created_at DESC"):
            last = time.strftime("%Y-%m-%d %H:%M", time.localtime(device["last_seen"])) if device["last_seen"] else "never"
            expires = time.strftime("%Y-%m-%d", time.localtime(device["expires_at"])) if device["expires_at"] else "—"
            self.device_list.addItem(f"#{device['id']}  {device['name']}  · last seen {last} · expires {expires}")
        self.remote_log.setPlainText("\n".join(
            f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(entry['created_at']))}  {entry['device'] or '—':<14} {entry['action']:<14} {entry['detail'][:70]}"
            for entry in self.ctx.db.query("SELECT * FROM remote_log ORDER BY id DESC LIMIT 40")))

    def refresh_remote(self) -> None:
        self._refresh_remote_panel()

    def _refresh_phone_box(self) -> None:
        """Show the phone link and a scan-able QR code when the server accepts phone connections."""
        from PySide6.QtGui import QPixmap

        remote = self.ctx.remote
        if remote.phone_ready:
            url = remote.phone_url
            self.remote_phone_url.setText(url)
            png = qr_png(url, 380)
            pixmap = QPixmap()
            if png and pixmap.loadFromData(png, "PNG"):
                self.phone_qr.setPixmap(pixmap.scaled(200, 200, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            else:
                self.phone_qr.clear()
            self.remote_phone_hint.setText(
                "In the JARVIS app say \"pair my PC\", then scan this QR code or type this link and the 6-digit code (same Wi-Fi or Tailscale network). "
                "The native apps run their own voice, hologram and gestures on the phone. No app installed yet? Download it from the release page.")
        elif remote.running:
            self.remote_phone_url.setText(remote.url + "  (this PC only)")
            self.phone_qr.clear()
            self.phone_qr.setText("PC only")
            self.remote_phone_hint.setText(
                "The server listens on this PC only, so phones cannot open it yet. Set Bind address to 0.0.0.0 — private LAN / Tailscale interface "
                "and press SAVE & START, or forward it with Tailscale Serve and use that HTTPS address on the phone.")
        else:
            self.remote_phone_url.setText("")
            self.phone_qr.clear()
            self.phone_qr.setText("—")
            self.remote_phone_hint.setText(
                "Enable the remote dashboard and press SAVE & START. The phone link and QR code for iPhone and Android appear here.")

    def _revoke_device(self) -> None:
        item = self.device_list.currentItem()
        if not item:
            return
        try:
            device_id = int(item.text().split(" ", 1)[0].lstrip("#"))
        except Exception:
            return
        self.ctx.db.execute("DELETE FROM remote_devices WHERE id=?", (device_id,))
        self.ctx.db.execute("INSERT INTO remote_log(device, action, detail, created_at) VALUES(?,?,?,?)",
                            ("PC", "revoked", f"device {device_id}", time.time()))
        self._refresh_remote_panel()

    # =====================================================================
    # SYSTEM & APPEARANCE
    # =====================================================================
    def _build_system(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)
        box, form = _group("APPEARANCE")
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(40, 100)
        self.opacity.setValue(int(float(self.settings.get("ui.overlay_opacity", 0.88)) * 100))
        form.addRow("Overlay / panel opacity", self.opacity)
        self.always_top = QCheckBox("Keep main window on top")
        self.always_top.setChecked(bool(self.settings.get("app.always_on_top", False)))
        form.addRow(self.always_top)
        self.fs_check = QCheckBox("Start in full-screen command centre")
        self.fs_check.setChecked(bool(self.settings.get("app.fullscreen", False)))
        form.addRow(self.fs_check)
        self.gaming_check = QCheckBox("Gaming mode (low monitoring overhead, no notifications or overlays)")
        self.gaming_check.setChecked(bool(self.settings.get("monitoring.gaming_mode", False)))
        form.addRow(self.gaming_check)
        save_btn = QPushButton("SAVE APPEARANCE")
        save_btn.setObjectName("Primary")
        save_btn.clicked.connect(self._save_system)
        form.addRow(save_btn)
        layout.addWidget(box)

        start_box, start_form = _group("WINDOWS STARTUP")
        start_note = QLabel("Start JARVIS automatically when you sign in to Windows. This adds a single entry to your user startup list.")
        start_note.setWordWrap(True)
        start_note.setObjectName("Dim")
        start_form.addRow(start_note)
        srow = QHBoxLayout()
        add_startup = QPushButton("ADD TO STARTUP")
        add_startup.clicked.connect(self._add_startup)
        remove_startup = QPushButton("REMOVE FROM STARTUP")
        remove_startup.clicked.connect(self._remove_startup)
        srow.addWidget(add_startup)
        srow.addWidget(remove_startup)
        srow.addStretch(1)
        start_form.addRow(srow)
        layout.addWidget(start_box)

        upd_box, upd_layout = _group("UPDATES")
        self.update_status = QLabel(
            f"Installed version {__version__}. JARVIS checks GitHub for a new build when it starts and shows an UPDATE button in the header.")
        self.update_status.setObjectName("Dim")
        self.update_status.setWordWrap(True)
        upd_layout.addRow(self.update_status)
        urow = QHBoxLayout()
        self.check_update_btn = QPushButton("CHECK FOR UPDATES")
        self.check_update_btn.clicked.connect(self.update_requested.emit)
        self.install_update_btn = QPushButton("INSTALL UPDATE NOW")
        self.install_update_btn.setObjectName("Primary")
        self.install_update_btn.setEnabled(False)
        self.install_update_btn.clicked.connect(self.update_install_requested.emit)
        urow.addWidget(self.check_update_btn)
        urow.addWidget(self.install_update_btn)
        urow.addStretch(1)
        upd_layout.addRow(urow)
        layout.addWidget(upd_box)

        diag_box, diag_layout = _group("DIAGNOSTICS / LOGS")
        self.diag_view = QPlainTextEdit()
        self.diag_view.setReadOnly(True)
        self.diag_view.setMinimumHeight(200)
        diag_layout.addRow(self.diag_view)
        drow = QHBoxLayout()
        run_diag = QPushButton("RUN DIAGNOSTICS")
        run_diag.clicked.connect(self._run_diagnostics)
        open_data = QPushButton("OPEN DATA FOLDER")
        open_data.clicked.connect(self._open_data_folder)
        drow.addWidget(run_diag)
        drow.addWidget(open_data)
        drow.addStretch(1)
        diag_layout.addRow(drow)
        layout.addWidget(diag_box)
        layout.addStretch(1)
        return _scroll(page)

    def _save_system(self) -> None:
        s = self.settings
        s.set("ui.overlay_opacity", self.opacity.value() / 100.0, save=False)
        s.set("app.always_on_top", bool(self.always_top.isChecked()), save=False)
        s.set("app.fullscreen", bool(self.fs_check.isChecked()), save=False)
        s.set("monitoring.gaming_mode", bool(self.gaming_check.isChecked()), save=True)

    def _startup_command(self) -> str:
        from pathlib import Path
        if getattr(sys, "frozen", False):
            return f'"{sys.executable}"'
        project = Path(__file__).resolve().parents[3]
        pythonw = Path(sys.executable)
        if pythonw.name.lower() == "python.exe":
            candidate = pythonw.with_name("pythonw.exe")
            if candidate.exists():
                pythonw = candidate
        launcher = project / "run_jarvis.pyw"
        return f'"{pythonw}" "{launcher}"'

    def _add_startup(self) -> None:
        try:
            result = self.ctx.registry.execute("startup_apps", {}) if False else None
            from ...computer import system
            result = system.set_startup("JARVIS MARK OMEGA", self._startup_command(), self.ctx.permissions)
            QMessageBox.information(self, "Startup", result.get("message", ""))
        except Exception as exc:
            QMessageBox.warning(self, "Startup", str(exc))

    def _remove_startup(self) -> None:
        try:
            from ...computer import system
            result = system.set_startup("JARVIS MARK OMEGA", None, self.ctx.permissions)
            QMessageBox.information(self, "Startup", result.get("message", ""))
        except Exception as exc:
            QMessageBox.warning(self, "Startup", str(exc))

    def _run_diagnostics(self) -> None:
        lines = [f"JARVIS MARK OMEGA diagnostics — {time.strftime('%Y-%m-%d %H:%M:%S')}",
                 f"Python: {sys.version.split()[0]} ({sys.executable})",
                 f"Platform: {sys.platform}",
                 f"Data folder: {self.settings.home}"]
        for module, label in (("PySide6", "UI toolkit"), ("cv2", "OpenCV (webcam)"), ("faster_whisper", "Local speech recognition"),
                              ("edge_tts", "Neural voices"), ("pyautogui", "Mouse/keyboard"), ("fastapi", "Remote dashboard")):
            try:
                mod = __import__(module)
                lines.append(f"✓ {label}: {getattr(mod, '__version__', 'installed')}")
            except Exception as exc:
                lines.append(f"✕ {label}: not available ({exc})")
        status = self.ctx.router.status()
        lines.append(f"AI providers ready: {', '.join(status['ready']) or 'none'} | active: {status['active'] or '—'} / {status['model'] or '—'}")
        sample = self.ctx.monitor.snapshot()
        lines.append(f"CPU: {sample.get('cpu')}% | RAM: {sample.get('ram')}% | GPU: {(sample.get('gpu') or {}).get('name') or 'not detected'}")
        if self.ctx.voice is not None:
            lines.append(f"Speech recognition: {self.ctx.voice.recognizer.status()['detail']}")
            lines.append(f"Speech synthesis voices: {len(self.ctx.voice.synth.all_voices())}")
        lines.append(f"Webcam backend: {'OpenCV installed' if self.ctx.webcam_stream else 'unavailable'} | gestures: {self.ctx.gestures.backend}")
        lines.append(f"Permissions: " + ", ".join(f"{p}={self.ctx.permissions.rule(p)}" for p in ("files.delete", "terminal.execute", "webcam", "screen.capture")))
        lines.append(f"Memory items: {self.ctx.memory.count()} | Tasks: {len(self.ctx.agent.list_tasks())} | Routines: {len(self.ctx.routines.list())} | Plugins: {len(self.ctx.plugins.list())}")
        self.diag_view.setPlainText("\n".join(lines))

    def set_update_status(self, text: str) -> None:
        self.update_status.setText(text)

    def set_update_ready(self, ready: bool) -> None:
        self.install_update_btn.setEnabled(bool(ready))

    def _open_data_folder(self) -> None:
        import os
        try:
            os.startfile(str(self.settings.home))  # type: ignore[attr-defined]
        except Exception as exc:
            QMessageBox.information(self, "Data folder", f"{self.settings.home}\n{exc}")
