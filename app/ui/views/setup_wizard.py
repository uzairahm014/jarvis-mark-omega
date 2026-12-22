"""First-run setup wizard."""
from __future__ import annotations

import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QPushButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from ...core.permissions import ALL_PERMISSIONS
from ...voice.audio_engine import list_input_devices, list_output_devices


class SetupWizard(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.settings = ctx.settings
        self.setWindowTitle("J.A.R.V.I.S. MARK OMEGA — Setup")
        self.setMinimumSize(760, 560)
        self.resize(820, 600)
        self._results: list = []
        self.page_index = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(28, 22, 28, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        logo = QLabel("Ω")
        logo.setStyleSheet("font-size: 30px; color: #00d4ff; font-weight: 700;")
        title_box = QVBoxLayout()
        title = QLabel("J.A.R.V.I.S. MARK Ω — INITIAL SETUP")
        title.setObjectName("Title")
        title.setStyleSheet("font-size: 16px; letter-spacing: 3px;")
        subtitle = QLabel("YOUR PERSONAL INTELLIGENCE. YOUR ENTIRE DIGITAL WORLD.")
        subtitle.setObjectName("Subtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addWidget(logo)
        header.addSpacing(10)
        header.addLayout(title_box)
        header.addStretch(1)
        self.step_label = QLabel("")
        self.step_label.setObjectName("Dim")
        header.addWidget(self.step_label)
        root.addLayout(header)

        self.stack = QStackedWidget()
        self.pages = [self._page_welcome(), self._page_ai(), self._page_voice(), self._page_vision(), self._page_permissions(), self._page_finish()]
        for page in self.pages:
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)

        nav = QHBoxLayout()
        self.skip_btn = QPushButton("SKIP WIZARD")
        self.skip_btn.setToolTip("Close setup. You can change everything later in Settings.")
        self.skip_btn.clicked.connect(self._skip)
        self.back_btn = QPushButton("BACK")
        self.back_btn.clicked.connect(self._back)
        self.next_btn = QPushButton("NEXT")
        self.next_btn.setObjectName("Primary")
        self.next_btn.clicked.connect(self._next)
        nav.addWidget(self.skip_btn)
        nav.addStretch(1)
        nav.addWidget(self.back_btn)
        nav.addWidget(self.next_btn)
        root.addLayout(nav)

        self._poll = QTimer(self)
        self._poll.setInterval(250)
        self._poll.timeout.connect(self._drain)
        self._poll.start()
        self._sync()

    # ------------------------------------------------------------------
    def _page(self, title: str, body: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(10)
        heading = QLabel(title)
        heading.setStyleSheet("font-size: 18px; font-weight: 600; color: #eaf8ff;")
        layout.addWidget(heading)
        text = QLabel(body)
        text.setWordWrap(True)
        text.setStyleSheet("color: #9fc0d6; font-size: 13px; line-height: 1.5;")
        layout.addWidget(text)
        return page, layout

    def _page_welcome(self) -> QWidget:
        page, layout = self._page("Welcome, sir.",
            "This short wizard connects JARVIS to an AI provider and sets up voice, vision and permissions.\n\n"
            "Everything stays on this PC unless you connect a cloud provider. Sensitive actions (deleting files, running commands, "
            "installing software) always ask for your approval first.\n\nYou can change every option later in Settings.")
        info = QFrame()
        info.setObjectName("PanelPlain")
        il = QVBoxLayout(info)
        for line in (
            "• AI brain — OpenAI, Gemini, Anthropic, OpenRouter, Groq, DeepSeek, or local Ollama / LM Studio / llama.cpp",
            "• Voice — wake word, push-to-talk, real speech recognition and neural/local speech synthesis",
            "• Computer control — apps, files, mouse, keyboard, browser, PowerShell, system volume and media",
            "• Vision — screen understanding, webcam, face enrolment, hand gestures",
            "• Intelligence — persistent memory, background agent tasks, deep research, routines, plugins",
            "• Remote — private phone dashboard (pairing code + tokens, localhost by default)",
        ):
            lbl = QLabel(line)
            lbl.setWordWrap(True)
            lbl.setStyleSheet("color: #bfeaff; font-size: 12px;")
            il.addWidget(lbl)
        layout.addWidget(info)
        layout.addStretch(1)
        return page

    def _page_ai(self) -> QWidget:
        page, layout = self._page("Connect an AI provider",
            "Pick a provider and paste its API key. No key? Choose a local provider (Ollama, LM Studio, llama.cpp) that is already running, "
            "or skip and add one later in Settings → AI Providers. Cloud providers bill per use; free tiers have limits.")
        box = QFrame()
        box.setObjectName("PanelPlain")
        form = QVBoxLayout(box)
        self.ai_provider = QComboBox()
        self.ai_provider.addItem("— choose —", "")
        for name, cfg in (self.settings.get("ai.providers", {}) or {}).items():
            self.ai_provider.addItem(f"{cfg.get('label', name)}{'' if cfg.get('needs_key', True) else '  (local, no key)'}", name)
        self.ai_provider.currentIndexChanged.connect(self._ai_provider_changed)
        form.addWidget(QLabel("Provider"))
        form.addWidget(self.ai_provider)
        form.addWidget(QLabel("API key (not needed for local providers)"))
        self.ai_key = QLineEdit()
        self.ai_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ai_key.setPlaceholderText("Paste your API key here")
        form.addWidget(self.ai_key)
        form.addWidget(QLabel("Model"))
        self.ai_model = QLineEdit()
        self.ai_model.setPlaceholderText("e.g. gpt-4o-mini, llama-3.3-70b-versatile, llama3.2")
        form.addWidget(self.ai_model)
        row = QHBoxLayout()
        self.ai_test_btn = QPushButton("TEST CONNECTION")
        self.ai_test_btn.clicked.connect(self._test_ai)
        row.addWidget(self.ai_test_btn)
        row.addStretch(1)
        form.addLayout(row)
        self.ai_status = QLabel("")
        self.ai_status.setWordWrap(True)
        self.ai_status.setObjectName("Dim")
        form.addWidget(self.ai_status)
        layout.addWidget(box)
        layout.addStretch(1)
        return page

    def _ai_provider_changed(self) -> None:
        name = self.ai_provider.currentData()
        if not name:
            return
        cfg = self.settings.get(f"ai.providers.{name}", {}) or {}
        self.ai_model.setText(cfg.get("model", ""))
        needs_key = bool(cfg.get("needs_key", True))
        self.ai_key.setEnabled(needs_key)
        self.ai_key.setPlaceholderText("Paste your API key here" if needs_key else "Not needed for local endpoints")
        self.ai_status.setText("")
        self.ai_status.setStyleSheet("")

    def _test_ai(self) -> None:
        name = self.ai_provider.currentData()
        if not name:
            self.ai_status.setText("Choose a provider first.")
            return
        self.ai_status.setStyleSheet("color:#8fe9ff;")
        self.ai_status.setText("Testing connection…")
        key = self.ai_key.text().strip()
        model = self.ai_model.text().strip()
        self.ctx.settings.set_api_key(name, key) if key else None
        if model:
            self.ctx.settings.set(f"ai.providers.{name}.model", model)
        self.ctx.reload_ai()

        def job():
            ok, message = self.ctx.router.health(name)
            self._results.append(("ai", ok, message))

        threading.Thread(target=job, daemon=True).start()

    def _page_voice(self) -> QWidget:
        page, layout = self._page("Voice and wake word",
            "Choose your microphone and how JARVIS should listen. Speech recognition runs locally with faster-whisper when installed, "
            "or through a Groq/OpenAI key. Speech output uses a calm neural voice (edge-tts) when installed, or built-in Windows voices.")
        box = QFrame()
        box.setObjectName("PanelPlain")
        form = QVBoxLayout(box)
        self.voice_enable = QCheckBox("Enable voice interaction (wake word + push-to-talk)")
        self.voice_enable.setChecked(True)
        form.addWidget(self.voice_enable)
        self.wake_check = QCheckBox("Wake word mode — say “Hey JARVIS” to start (otherwise hold the push-to-talk button or click the mic)")
        self.wake_check.setChecked(True)
        form.addWidget(self.wake_check)
        form.addWidget(QLabel("Microphone"))
        self.mic_combo = QComboBox()
        self.mic_combo.addItem("System default", "")
        for description in list_input_devices():
            self.mic_combo.addItem(description, description)
        form.addWidget(self.mic_combo)
        form.addWidget(QLabel("Speakers"))
        self.spk_combo = QComboBox()
        self.spk_combo.addItem("System default", "")
        for description in list_output_devices():
            self.spk_combo.addItem(description, description)
        form.addWidget(self.spk_combo)
        self.voice_note = QLabel("")
        self.voice_note.setWordWrap(True)
        self.voice_note.setObjectName("Dim")
        if self.ctx.voice is not None:
            stt = self.ctx.voice.recognizer.status()
            self.voice_note.setText(("Speech recognition: " + stt["detail"]) + "\nYou can test the microphone later with the round mic button at the bottom of the main window.")
        form.addWidget(self.voice_note)
        layout.addWidget(box)
        layout.addStretch(1)
        return page

    def _page_vision(self) -> QWidget:
        page, layout = self._page("Camera and vision",
            "JARVIS can see your screen and webcam when you ask it to. Face recognition is opt-in: nothing is identified until you enrol a face yourself, "
            "and templates stay on this PC. Press START CAMERA on the Vision page later to test.")
        box = QFrame()
        box.setObjectName("PanelPlain")
        form = QVBoxLayout(box)
        row = QHBoxLayout()
        row.addWidget(QLabel("Camera index"))
        self.cam_spin = QSpinBox()
        self.cam_spin.setRange(0, 9)
        row.addWidget(self.cam_spin)
        row.addStretch(1)
        form.addLayout(row)
        self.gestures_check = QCheckBox("Enable hand gesture recognition")
        self.gestures_check.setChecked(True)
        form.addWidget(self.gestures_check)
        self.face_check = QCheckBox("Allow face recognition (still requires explicit enrolment)")
        self.face_check.setChecked(False)
        form.addWidget(self.face_check)
        try:
            import cv2
            info = f"OpenCV {cv2.__version__} is installed."
            backend = self.ctx.gestures.backend
        except Exception:
            info = "OpenCV is not installed. Webcam vision is disabled until you run: pip install opencv-python"
            backend = "none"
        lbl = QLabel(f"{info}\nHand tracking backend: {backend}.")
        lbl.setObjectName("Dim")
        lbl.setWordWrap(True)
        form.addWidget(lbl)
        layout.addWidget(box)
        layout.addStretch(1)
        return page

    def _page_permissions(self) -> QWidget:
        page, layout = self._page("Permissions",
            "These rules decide what JARVIS can do without asking. Sensitive actions ask for approval by default and are logged in Settings → Security.")
        box = QFrame()
        box.setObjectName("PanelPlain")
        bl = QVBoxLayout(box)
        for permission in ("app.launch", "files.read", "files.write", "files.delete", "terminal.execute", "mouse_keyboard",
                           "browser.open", "screen.capture", "webcam", "system.volume", "plugin.install", "remote.files"):
            rule = self.ctx.permissions.rule(permission)
            lbl = QLabel(f"• {ALL_PERMISSIONS.get(permission, permission)}: {rule.upper()}")
            lbl.setStyleSheet("color:#bfeaff; font-size: 12px;")
            bl.addWidget(lbl)
        self.consent = QCheckBox("I understand that JARVIS acts on my computer and that I can review every action in the audit log.")
        self.consent.setChecked(True)
        bl.addWidget(self.consent)
        layout.addWidget(box)
        layout.addStretch(1)
        return page

    def _page_finish(self) -> QWidget:
        page, layout = self._page("Test and finish",
            "Run a quick system test, then finish setup. The main command centre opens next. "
            "Open Settings at any time to add providers, voices, routines and remote access.")
        row = QHBoxLayout()
        self.test_btn = QPushButton("RUN SYSTEM TEST")
        self.test_btn.setObjectName("Primary")
        self.test_btn.clicked.connect(self._run_test)
        row.addWidget(self.test_btn)
        row.addStretch(1)
        layout.addLayout(row)
        self.test_output = QLabel("Press RUN SYSTEM TEST to check providers, microphone, camera backend and telemetry.")
        self.test_output.setWordWrap(True)
        self.test_output.setStyleSheet("color:#bfeaff; font-size: 12px; line-height: 1.5;")
        layout.addWidget(self.test_output)
        layout.addStretch(1)
        return page

    # ------------------------------------------------------------------
    def _run_test(self) -> None:
        self.test_output.setText("Running system test…")
        lines = [f"✓ System telemetry: CPU {self.ctx.monitor.sample().get('cpu')}% — live readings working"]
        status = self.ctx.router.status()
        if status["ready"]:
            lines.append(f"✓ AI provider ready: {', '.join(status['ready'])} (will use {status['active']} / {status['model']})")
        else:
            lines.append("✕ No AI provider ready yet — add a key in Settings → AI Providers or start a local server")
        if self.ctx.voice is not None:
            stt = self.ctx.voice.recognizer.status()
            lines.append(("✓ " if stt["available"] else "✕ ") + stt["detail"])
            voices = self.ctx.voice.synth.all_voices()
            lines.append(("✓ " if voices else "✕ ") + f"{len(voices)} speech voices available" if voices else "✕ No speech voices available (install edge-tts)")
            mics = list_input_devices()
            lines.append(("✓ " if mics else "✕ ") + (f"{len(mics)} microphone(s) found: {', '.join(mics[:3])}" if mics else "No microphone detected"))
        try:
            import cv2  # noqa: F401
            lines.append(f"✓ Webcam engine: OpenCV installed; gesture backend {self.ctx.gestures.backend}")
        except Exception:
            lines.append("✕ Webcam engine: OpenCV missing (optional)")
        lines.append(f"✓ Database and memory: {self.ctx.memory.count()} memories stored, plugins: {', '.join(p['name'] for p in self.ctx.plugins.list()) or 'none'}")
        lines.append(f"✓ Remote dashboard: {self.ctx.remote.url} (disabled; enable in Settings → Remote Access)")
        self.test_output.setText("\n".join(lines))

    def _drain(self) -> None:
        while self._results:
            kind, ok, message = self._results.pop(0)
            if kind == "ai":
                self.ai_status.setStyleSheet("color:#37e6a2;" if ok else "color:#ff8a92;")
                self.ai_status.setText(("✓ " if ok else "✕ ") + message)

    def _next(self) -> None:
        if self.page_index == 1:
            name = self.ai_provider.currentData()
            if name:
                key = self.ai_key.text().strip()
                if key:
                    self.settings.set_api_key(name, key)
                model = self.ai_model.text().strip()
                if model:
                    self.settings.set(f"ai.providers.{name}.model", model)
                if self.settings.get(f"ai.providers.{name}.enabled", True) and (key or not self.settings.get(f"ai.providers.{name}.needs_key", True)):
                    self.settings.set("ai.active_provider", name)
                self.ctx.reload_ai()
        elif self.page_index == 2:
            self.settings.set("voice.enabled", bool(self.voice_enable.isChecked()), save=False)
            self.settings.set("voice.wake_enabled", bool(self.wake_check.isChecked()), save=False)
            self.settings.set("voice.input_device", self.mic_combo.currentData() or "", save=False)
            self.settings.set("voice.output_device", self.spk_combo.currentData() or "", save=True)
        elif self.page_index == 3:
            self.settings.set("vision.webcam_index", int(self.cam_spin.value()), save=False)
            self.settings.set("vision.gestures", bool(self.gestures_check.isChecked()), save=False)
            self.settings.set("vision.face_recognition", bool(self.face_check.isChecked()), save=True)
            self.ctx.face.set_recognition(bool(self.face_check.isChecked()))
            self.ctx.webcam_stream.index = int(self.cam_spin.value())
        elif self.page_index == 4:
            if not self.consent.isChecked():
                self.consent.setStyleSheet("color:#ff8a92;")
                return
        if self.page_index >= len(self.pages) - 1:
            self._finish()
            return
        self.page_index += 1
        self._sync()

    def _back(self) -> None:
        if self.page_index > 0:
            self.page_index -= 1
            self._sync()

    def _sync(self) -> None:
        self.stack.setCurrentIndex(self.page_index)
        self.step_label.setText(f"STEP {self.page_index + 1} / {len(self.pages)}")
        self.back_btn.setEnabled(self.page_index > 0)
        self.next_btn.setText("FINISH" if self.page_index == len(self.pages) - 1 else "NEXT")

    def _finish(self) -> None:
        if self.ctx.voice is not None and self.settings.get("voice.enabled", False):
            self.ctx.attach_voice(self.ctx.voice)
        self.settings.set("app.first_run", False)
        self.accept()

    def _skip(self) -> None:
        self.settings.set("app.first_run", False)
        self.reject()
