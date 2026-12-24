"""Compact floating assistant and a transparent mini overlay for gaming/working."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout, QWidget)

from .widgets import HudFrame, ReactorView, draw_hud_brackets


class _FloatingBase(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.ctx = ctx
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._drag = None
        self.state = "idle"

    def set_reactor_state(self, state: str) -> None:
        self.state = state
        try:
            self.reactor.set_state(state)
        except Exception:
            pass

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        self._drag = None


class CompactWindow(_FloatingBase):
    def __init__(self, ctx, open_main, parent=None):
        super().__init__(ctx, parent)
        self.open_main = open_main
        self.setFixedSize(500, 262)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = HudFrame(bracket_size=12)
        panel.setObjectName("Panel")
        panel.setStyleSheet("QFrame#Panel{background-color: rgba(4,13,23,0.95); border: 1px solid rgba(56,217,255,0.42); border-radius: 0px;}")
        outer.addWidget(panel)
        lay = QHBoxLayout(panel)
        lay.setContentsMargins(10, 10, 12, 10)
        self.reactor = ReactorView(min_size=(220, 220))
        self.reactor.setFixedSize(226, 226)
        lay.addWidget(self.reactor)
        right = QVBoxLayout()
        right.setSpacing(6)
        header = QHBoxLayout()
        header.setSpacing(6)
        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        title = QLabel("J.A.R.V.I.S.")
        title.setStyleSheet("font-family:'Bahnschrift','Segoe UI',sans-serif; font-size: 15px; font-weight: 700; letter-spacing: 4px; color: #f4fcff;")
        subtitle = QLabel("MARK Ω // COMPACT")
        subtitle.setStyleSheet("font-family:'Cascadia Mono','Consolas',monospace; font-size: 8px; letter-spacing: 1.5px; color: #5f86a0;")
        title_box.addWidget(title)
        title_box.addWidget(subtitle)
        header.addLayout(title_box)
        header.addStretch(1)
        open_btn = QPushButton("OPEN")
        open_btn.setObjectName("HeaderBtn")
        open_btn.setToolTip("Open the main command centre")
        open_btn.clicked.connect(self.open_main)
        close_btn = QPushButton("×")
        close_btn.setObjectName("HeaderBtn")
        close_btn.setToolTip("Hide the compact window")
        close_btn.clicked.connect(self.hide)
        header.addWidget(open_btn)
        header.addWidget(close_btn)
        right.addLayout(header)
        header_rule = QFrame()
        header_rule.setObjectName("Divider")
        right.addWidget(header_rule)
        self.state_label = QLabel("● STANDBY")
        self.state_label.setObjectName("StateChip")
        self.state_label.setMaximumWidth(130)
        right.addWidget(self.state_label)
        self.activity = QLabel("Awaiting your command.")
        self.activity.setWordWrap(True)
        self.activity.setStyleSheet("color:#8fe9ff; font-size: 11px;")
        right.addWidget(self.activity, 1)
        self.reply = QLabel("")
        self.reply.setWordWrap(True)
        self.reply.setMaximumHeight(70)
        self.reply.setStyleSheet("color:#dcefff; font-size: 11px;")
        right.addWidget(self.reply)
        self.input = QLineEdit()
        self.input.setObjectName("ChatInput")
        self.input.setPlaceholderText("Command JARVIS…")
        self.input.setStyleSheet("QLineEdit{font-size:12px;padding:6px 12px;border-radius:0px;}")
        self.input.returnPressed.connect(self._send)
        right.addWidget(self.input)
        lay.addLayout(right, 1)

    def _send(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        self.input.clear()
        self.reply.setText("Thinking…")
        self.ctx.assistant.submit(text, source="ui")

    def on_state(self, state: str) -> None:
        self.set_reactor_state(state)
        labels = {"idle": "STANDBY", "listening": "LISTENING", "thinking": "THINKING", "speaking": "SPEAKING",
                  "executing": "EXECUTING", "warning": "WARNING", "critical": "CRITICAL", "sleep": "SLEEP"}
        self.state_label.setText("● " + labels.get(state, state.upper()))

    def on_activity(self, text: str) -> None:
        self.activity.setText(text[:140])

    def on_reply(self, text: str) -> None:
        clean = " ".join(text.split())
        self.reply.setText(clean[:260] + ("…" if len(clean) > 260 else ""))


class MiniOverlay(_FloatingBase):
    """Transparent, small, always-on-top overlay for gaming or focused work."""

    def __init__(self, ctx, open_main, parent=None):
        super().__init__(ctx, parent)
        self.open_main = open_main
        self.setFixedSize(390, 250)
        self.opacity_value = float(ctx.settings.get("ui.overlay_opacity", 0.88))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(2)
        header = QHBoxLayout()
        self.state_label = QLabel("Ω STANDBY")
        self.state_label.setStyleSheet("font-family:'Cascadia Mono','Consolas',monospace; font-size: 9px; letter-spacing: 2px; color: #9feaff; background: transparent;")
        header.addWidget(self.state_label)
        header.addStretch(1)
        open_btn = QPushButton("OPEN")
        open_btn.setStyleSheet("QPushButton{font-size:8px;padding:2px 6px;background:rgba(56,217,255,0.15);border:1px solid rgba(56,217,255,0.45);color:#9feaff;border-radius:0px;}")
        open_btn.clicked.connect(self.open_main)
        close_btn = QPushButton("×")
        close_btn.setStyleSheet("QPushButton{font-size:11px;padding:0px 6px;background:rgba(56,217,255,0.15);border:1px solid rgba(56,217,255,0.45);color:#9feaff;border-radius:0px;}")
        close_btn.clicked.connect(self.hide)
        header.addWidget(open_btn)
        header.addWidget(close_btn)
        lay.addLayout(header)
        self.reactor = ReactorView(min_size=(180, 150))
        self.reactor.setStyleSheet("background: transparent;")
        lay.addWidget(self.reactor, 1)
        self.reply = QLabel("Say or type a command.")
        self.reply.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.reply.setWordWrap(True)
        self.reply.setStyleSheet("color:#dcefff; font-size: 11px; background: transparent;")
        self.reply.setMaximumHeight(46)
        lay.addWidget(self.reply)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        alpha = int(232 * max(0.2, min(1.0, self.opacity_value)))
        r = self.rect().adjusted(1, 1, -1, -1)
        cut = 16
        path = QPainterPath()
        path.moveTo(r.left() + cut, r.top())
        path.lineTo(r.right(), r.top())
        path.lineTo(r.right(), r.bottom() - cut)
        path.lineTo(r.right() - cut, r.bottom())
        path.lineTo(r.left(), r.bottom())
        path.lineTo(r.left(), r.top() + cut)
        path.closeSubpath()
        painter.fillPath(path, QColor(3, 11, 19, alpha))
        painter.setPen(QPen(QColor(56, 217, 255, 130), 1))
        painter.drawPath(path)
        draw_hud_brackets(painter, self.rect().adjusted(4, 4, -4, -4), QColor(56, 217, 255, 200), 12, 1.6)
        painter.end()

    def on_state(self, state: str) -> None:
        self.set_reactor_state(state)
        self.state_label.setText("Ω " + state.upper())

    def on_reply(self, text: str) -> None:
        clean = " ".join(text.split())
        self.reply.setText(clean[:120] + ("…" if len(clean) > 120 else ""))
