"""Command Centre view: reactor, state, activity and conversation."""
from __future__ import annotations

import html as _html
import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QTextBrowser,
                               QVBoxLayout, QWidget)

from ..widgets import AudioVisualizer, ReactorView, render_markdown

STATE_COLORS = {
    "idle": "#6f8da3", "listening": "#00d4ff", "thinking": "#8fe9ff", "speaking": "#00d4ff",
    "executing": "#37e6a2", "warning": "#ffb020", "critical": "#ff4d5a", "sleep": "#4d6b80",
}


class CommandView(QWidget):
    regenerate_requested = Signal()
    stop_requested = Signal()

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.blocks: list[dict] = []      # [{"role": "user"|"assistant", "text": str, "error": bool}]
        self._streaming = False
        self._state = "idle"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # --- reactor stage ---
        stage = QFrame()
        stage.setObjectName("Panel")
        stage.setMinimumHeight(320)
        stage_layout = QVBoxLayout(stage)
        stage_layout.setContentsMargins(14, 10, 14, 8)
        stage_layout.setSpacing(4)

        top_row = QHBoxLayout()
        self.state_chip = QLabel("● STANDBY")
        self.state_chip.setObjectName("StateChip")
        top_row.addWidget(self.state_chip)
        top_row.addStretch(1)
        self.model_label = QLabel("")
        self.model_label.setObjectName("Dim")
        self.model_label.setStyleSheet("font-size: 10px; letter-spacing: 1px;")
        top_row.addWidget(self.model_label)
        stage_layout.addLayout(top_row)

        self.reactor = ReactorView(min_size=(240, 240))
        self.reactor.setSizePolicy(self.reactor.sizePolicy().horizontalPolicy(), self.reactor.sizePolicy().verticalPolicy())
        stage_layout.addWidget(self.reactor, 1)

        bottom_row = QHBoxLayout()
        self.activity_label = QLabel("Systems nominal. Awaiting your command.")
        self.activity_label.setStyleSheet("color:#8fe9ff; font-size: 11px;")
        self.activity_label.setWordWrap(False)
        bottom_row.addWidget(self.activity_label, 1)
        self.viz = AudioVisualizer(bars=26)
        self.viz.setFixedWidth(220)
        bottom_row.addWidget(self.viz)
        stage_layout.addLayout(bottom_row)
        layout.addWidget(stage, 5)

        # --- conversation ---
        convo = QFrame()
        convo.setObjectName("Panel")
        convo_layout = QVBoxLayout(convo)
        convo_layout.setContentsMargins(12, 10, 12, 8)
        convo_layout.setSpacing(6)
        bar = QHBoxLayout()
        title = QLabel("CONVERSATION")
        title.setObjectName("SectionLabel")
        bar.addWidget(title)
        bar.addStretch(1)
        self.tools_btn = QPushButton("TOOLS: ON")
        self.tools_btn.setCheckable(True)
        self.tools_btn.setChecked(True)
        self.tools_btn.setToolTip("Tool calling lets JARVIS control the computer. Turn off for fast plain chat with streaming.")
        self.tools_btn.setStyleSheet("QPushButton{font-size:9px;letter-spacing:1px;padding:3px 9px;} QPushButton:checked{color:#8fe9ff;border-color:rgba(0,212,255,0.6)}")
        self.tools_btn.toggled.connect(self._toggle_tools)
        bar.addWidget(self.tools_btn)
        self.copy_btn = QPushButton("COPY")
        self.copy_btn.setStyleSheet("QPushButton{font-size:9px;letter-spacing:1px;padding:3px 9px;}")
        self.copy_btn.setToolTip("Copy the last JARVIS reply")
        self.copy_btn.clicked.connect(self.copy_last)
        bar.addWidget(self.copy_btn)
        self.regen_btn = QPushButton("REGENERATE")
        self.regen_btn.setStyleSheet("QPushButton{font-size:9px;letter-spacing:1px;padding:3px 9px;}")
        self.regen_btn.clicked.connect(self.regenerate_requested.emit)
        bar.addWidget(self.regen_btn)
        convo_layout.addLayout(bar)

        self.transcript = QTextBrowser()
        self.transcript.setOpenExternalLinks(True)
        self.transcript.setFont(QFont("Segoe UI", 10))
        self.transcript.setStyleSheet("QTextBrowser{background: transparent; border: none;}")
        self.transcript.setHtml(self._render())
        convo_layout.addWidget(self.transcript, 1)
        layout.addWidget(convo, 5)

        self._refresh_model()

    # -- helpers -----------------------------------------------------
    def _toggle_tools(self, checked: bool) -> None:
        self.ctx.assistant.tools_enabled = bool(checked)
        self.tools_btn.setText("TOOLS: ON" if checked else "TOOLS: OFF (STREAM)")

    def _refresh_model(self) -> None:
        status = self.ctx.router.status()
        if status.get("active"):
            self.model_label.setText(f"{str(status['active']).upper()} · {status.get('model', '')}")
        else:
            self.model_label.setText("NO AI PROVIDER READY")

    # -- rendering ---------------------------------------------------
    def _render(self) -> str:
        if not self.blocks:
            return ("<div style='color:#6f8da3;padding:18px 8px;font-size:12px;line-height:1.6'>"
                    "No messages yet. Type a command below, press the microphone button, or hold the push-to-talk button.<br><br>"
                    "<span style='color:#8fe9ff'>Try:</span> “What is my system status?” · “Open my browser” · “Organise my downloads folder” · "
                    "“Look at my screen and explain it” · “Research the latest AI agent frameworks and prepare a report”</div>")
        out: list[str] = []
        for block in self.blocks:
            if block["role"] == "user":
                stamp = time.strftime("%H:%M", time.localtime(block.get("time", time.time())))
                out.append(
                    "<table width='100%' cellspacing='0' cellpadding='0' style='margin:6px 0'><tr><td align='right'>"
                    "<table cellpadding='8' cellspacing='0' style='background:rgba(0,120,165,0.22);border:1px solid rgba(0,212,255,0.3);border-radius:8px'>"
                    f"<tr><td style='color:#eaf8ff;font-size:13px'>{_html.escape(block['text']).replace(chr(10), '<br>')}</td></tr></table>"
                    f"<div style='color:#6f8da3;font-size:9px;margin-top:2px'>YOU · {stamp}</div></td></tr></table>"
                )
            else:
                border = "rgba(255,77,90,0.5)" if block.get("error") else "rgba(0,212,255,0.18)"
                body = render_markdown(block["text"])
                out.append(
                    f"<div style='margin:6px 0;padding:9px 12px;background:rgba(7,22,34,0.65);border:1px solid {border};border-left:2px solid #00d4ff;border-radius:8px'>"
                    f"<div style='color:#00d4ff;font-size:9px;letter-spacing:1.5px;margin-bottom:4px'>J.A.R.V.I.S.</div>"
                    f"<div style='color:#dcefff;font-size:13px'>{body}</div></div>"
                )
        return "".join(out)

    def _rerender(self) -> None:
        bar = self.transcript.verticalScrollBar()
        at_bottom = bar.value() >= bar.maximum() - 30
        self.transcript.setHtml(self._render())
        if at_bottom:
            bar.setValue(bar.maximum())

    # -- events from main window -------------------------------------
    def add_user(self, text: str) -> None:
        self.blocks.append({"role": "user", "text": text, "time": time.time()})
        self._streaming = False
        self._rerender()
        self.transcript.verticalScrollBar().setValue(self.transcript.verticalScrollBar().maximum())

    def start_stream(self) -> None:
        if self.blocks and self.blocks[-1]["role"] == "assistant" and self.blocks[-1].get("streaming"):
            return
        self.blocks.append({"role": "assistant", "text": "", "streaming": True, "time": time.time()})
        self._streaming = True
        self._rerender()

    def append_delta(self, chunk: str) -> None:
        if not self._streaming:
            self.start_stream()
        self.blocks[-1]["text"] += chunk
        self._rerender()

    def finish_message(self, text: str, error: bool = False) -> None:
        if self._streaming and self.blocks and self.blocks[-1]["role"] == "assistant":
            self.blocks[-1]["text"] = text
            self.blocks[-1]["error"] = error
            self.blocks[-1]["streaming"] = False
        else:
            self.blocks.append({"role": "assistant", "text": text, "error": error, "time": time.time()})
        self._streaming = False
        self._rerender()
        self.transcript.verticalScrollBar().setValue(self.transcript.verticalScrollBar().maximum())

    def load_history(self, messages: list[dict]) -> None:
        self.blocks = [{"role": "user" if m["role"] == "user" else "assistant", "text": m["content"], "time": m.get("created_at", time.time())}
                       for m in messages if m.get("role") in ("user", "assistant")]
        self._streaming = False
        self._rerender()
        self.transcript.verticalScrollBar().setValue(self.transcript.verticalScrollBar().maximum())

    def clear(self) -> None:
        self.blocks = []
        self._streaming = False
        self._rerender()

    def copy_last(self) -> None:
        for block in reversed(self.blocks):
            if block["role"] == "assistant" and block["text"]:
                QApplication.clipboard().setText(block["text"])
                self.activity_label.setText("Last reply copied to clipboard.")
                return
        self.activity_label.setText("Nothing to copy yet.")

    # -- state -------------------------------------------------------
    def set_state(self, state: str) -> None:
        self._state = state
        color = STATE_COLORS.get(state, "#6f8da3")
        label = {"idle": "STANDBY", "listening": "LISTENING", "thinking": "THINKING", "speaking": "SPEAKING",
                 "executing": "EXECUTING", "warning": "WARNING", "critical": "CRITICAL", "sleep": "SLEEP"}.get(state, state.upper())
        self.state_chip.setText(f"● {label}")
        self.state_chip.setStyleSheet(f"QLabel#StateChip{{border:1px solid {color};border-radius:10px;padding:3px 12px;font-size:10px;letter-spacing:2px;color:{color};background:rgba(0,212,255,0.06);}}")
        self.reactor.set_state(state)

    def set_activity(self, text: str) -> None:
        self.activity_label.setText(text[:140])

    def set_audio(self, level: float, source: str = "input") -> None:
        self.viz.push_level(level)
        if source == "output" or self._state == "listening":
            self.reactor.set_audio(level)

    def set_progress(self, progress: float | None) -> None:
        self.reactor.set_progress(progress)
