"""First-run setup wizard."""
from __future__ import annotations

import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QPushButton, QSpinBox, QStackedWidget, QVBoxLayout, QWidget)

from ...core.permissions import ALL_PERMISSIONS
from ...voice.audio_engine import list_input_devices, list_output_devices
from ..widgets import apply_dark_titlebar, draw_hud_brackets


class _StepRail(QWidget):
    """Six-segment HUD progress rail for the setup wizard."""

    def __init__(self, steps: int = 6, parent=None):
        super().__init__(parent)
        self.steps = max(1, steps)
        self.current = 0
        self.setFixedHeight(14)
        self.setMinimumWidth(180)

    def set_step(self, index: int) -> None:
        self.current = max(0, min(self.steps - 1, index))
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        w, h = self.width(), self.height()
        gap = 5
        seg = (w - gap * (self.steps - 1)) / self.steps
        y = (h - 4) // 2
        for i in range(self.steps):
            x0 = int(i * (seg + gap))
            x1 = int(x0 + seg)
            if i < self.current:
                painter.fillRect(x0, y, x1 - x0, 4, QColor(56, 217, 255, 150))
            elif i == self.current:
                painter.fillRect(x0, y, x1 - x0, 4, QColor("#38d9ff"))
                painter.fillRect(x0, y - 2, 3, 8, QColor("#eafcff"))
            else:
                painter.fillRect(x0, y, x1 - x0, 4, QColor(56, 217, 255, 42))
        painter.end()


class SetupWizard(QDialog):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.settings = ctx.settings
        self.setWindowTitle("J.A.R.V.I.S. MARK OMEGA — Setup")
        self.setMinimumSize(820, 600)
        self.resize(900, 660)
        self._results: list = []
        self.page_index = 0

        root = QVBoxLayout(self)
        root.setContentsMargins(32, 22, 32, 20)
        root.setSpacing(14)

        header = QHBoxLayout()
        header.setSpacing(14)
        logo = QLabel("Ω")
        logo.setObjectName("LogoChip")
        logo.setFixedSize(48, 48)
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(logo)
        title_box = QVBoxLayout()
        title_box.setSpacing(2)
        title = QLabel("J.A.R.V.I.S.")
        title.setObjectName("Title")
        title.setStyleSheet("font-size: 23px; letter-spacing: 6px;")
        subtitle = QLabel("MARK Ω  //  INITIAL SETUP  //  PERSONAL INTELLIGENCE")
        subtitle.setObjectName("Subtitle")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)
        step_box = QVBoxLayout()
        step_box.setSpacing(6)
        self.step_label = QLabel("STEP 1 / 6")
        self.step_label.setObjectName("SectionLabel")
        self.step_label.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.step_label.setStyleSheet("border-left: none; padding: 2px 0 2px 0;")
        self.step_rail = _StepRail(6, self)
        step_box.addWidget(self.step_label, 0, Qt.AlignmentFlag.AlignRight)
        step_box.addWidget(self.step_rail)
        header.addLayout(step_box)
        root.addLayout(header)
        header_rule = QFrame()
        header_rule.setObjectName("Divider")
        root.addWidget(header_rule)

        self.stack = QStackedWidget()
        self.pages = [self._page_welcome(), self._page_ai(), self._page_voice(), self._page_vision(), self._page_permissions(), self._page_finish()]
        for page in self.pages:
            self.stack.addWidget(page)
        root.addWidget(self.stack, 1)

        nav_rule = QFrame()
        nav_rule.setObjectName("Divider")
        root.addWidget(nav_rule)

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
    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_dark_title_done", False):
            self._dark_title_done = True
            apply_dark_titlebar(self)

    def paintEvent(self, event) -> None:
        """HUD backdrop: glow, grid and corner brackets behind the wizard pages."""
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        glow = QRadialGradient(w * 0.5, -h * 0.15, max(w, h) * 1.05)
        glow.setColorAt(0.0, QColor(14, 76, 112, 150))
        glow.setColorAt(0.4, QColor(6, 28, 46, 90))
        glow.setColorAt(1.0, QColor(2, 6, 12, 0))
        painter.fillRect(self.rect(), glow)
        painter.setPen(QPen(QColor(90, 180, 230, 13), 1))
        for x in range(0, w, 56):
            painter.drawLine(x, 0, x, h)
        for y in range(0, h, 56):
            painter.drawLine(0, y, w, y)
        painter.setPen(QPen(QColor(56, 217, 255, 70), 1))
        for x in range(28, w, 112):
            painter.drawLine(x, 0, x, 7)
            painter.drawLine(x, h - 1, x, h - 8)
        draw_hud_brackets(painter, self.rect(), QColor(56, 217, 255, 130), 24, 2, inset=8)
        painter.end()

    def _field_label(self, text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("FieldLabel")
        return label

    # ------------------------------------------------------------------
    def _page(self, title: str, body: str) -> tuple[QWidget, QVBoxLayout]:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(2, 6, 2, 2)
        layout.setSpacing(10)
        heading = QLabel(title.upper())
        heading.setObjectName("PageHeading")
        layout.addWidget(heading)
        text = QLabel(body)
        text.setObjectName("WizardText")
        text.setWordWrap(True)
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
            lbl.setStyleSheet("color: #bfeaff; font-size: 12px; font-family: 'Cascadia Mono', 'Consolas', monospace;")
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
        form.addWidget(self._field_label("PROVIDER"))
        form.addWidget(self.ai_provider)
        form.addWidget(self._field_label("API KEY (NOT NEEDED FOR LOCAL PROVIDERS)"))
        self.ai_key = QLineEdit()
        self.ai_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.ai_key.setPlaceholderText("Paste your API key here")
        form.addWidget(self.ai_key)
        form.addWidget(self._field_label("MODEL"))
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
        form.addWidget(self._field_label("MICROPHONE"))
        self.mic_combo = QComboBox()
        self.mic_combo.addItem("System default", "")
        for description in list_input_devices():
            self.mic_combo.addItem(description, description)
        form.addWidget(self.mic_combo)
        form.addWidget(self._field_label("SPEAKERS"))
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
        row.addWidget(self._field_label("CAMERA INDEX"))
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
            lbl.setStyleSheet("color:#bfeaff; font-size: 11.5px; font-family: 'Cascadia Mono', 'Consolas', monospace;")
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
        self.step_rail.set_step(self.page_index)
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
