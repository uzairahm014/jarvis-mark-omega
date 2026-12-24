"""Command Centre view: reactor, state, activity and conversation."""
from __future__ import annotations

import html as _html
import time

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (QApplication, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from ..widgets import AudioVisualizer, HudFrame, ReactorStage, render_markdown

STATE_COLORS = {
    "idle": "#6d8ba1", "listening": "#38d9ff", "thinking": "#9feaff", "speaking": "#38d9ff",
    "executing": "#35e6a8", "warning": "#ffb454", "critical": "#ff5563", "sleep": "#4d6b80",
}

SUGGESTIONS = (
    "What is my system status?",
    "Open my browser",
    "Organise my downloads folder",
    "Research AI agent frameworks and write a report",
)


class CommandView(QWidget):
    regenerate_requested = Signal()
    stop_requested = Signal()
    prompt_requested = Signal(str)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.blocks: list[dict] = []      # [{"role": "user"|"assistant", "text": str, "error": bool}]
        self._streaming = False
        self._state = "idle"
        self._bubble_widgets: list[QWidget] = []
        self._stream_label: QLabel | None = None
        self._stream_bubble: QFrame | None = None
        self._stream_header: QLabel | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        # --- reactor stage (floats on the HUD background, no box) ---
        stage = HudFrame(bracket_size=18)
        stage.setObjectName("OpenPanel")
        stage.setMinimumHeight(330)
        stage_layout = QVBoxLayout(stage)
        stage_layout.setContentsMargins(16, 10, 16, 8)
        stage_layout.setSpacing(4)

        top_row = QHBoxLayout()
        top_row.setSpacing(8)
        self.state_chip = QLabel("● STANDBY")
        self.state_chip.setObjectName("StateChip")
        top_row.addWidget(self.state_chip)
        top_row.addStretch(1)
        self.model_label = QLabel("")
        self.model_label.setObjectName("ModelChip")
        top_row.addWidget(self.model_label)
        stage_layout.addLayout(top_row)

        self.reactor = ReactorStage()
        self.reactor.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        stage_layout.addWidget(self.reactor, 1)

        bottom_row = QHBoxLayout()
        bottom_row.setSpacing(14)
        activity_col = QVBoxLayout()
        activity_col.setSpacing(2)
        activity_caption = QLabel("SYSTEM ACTIVITY")
        activity_caption.setObjectName("KeyLabel")
        activity_col.addWidget(activity_caption)
        self.activity_label = QLabel("Systems nominal. Awaiting your command.")
        self.activity_label.setObjectName("ActivityText")
        self.activity_label.setWordWrap(True)
        activity_col.addWidget(self.activity_label)
        bottom_row.addLayout(activity_col, 1)
        self.viz = AudioVisualizer(bars=28)
        self.viz.setFixedWidth(220)
        bottom_row.addWidget(self.viz, 0, Qt.AlignmentFlag.AlignBottom)
        stage_layout.addLayout(bottom_row)
        layout.addWidget(stage, 6)

        # --- conversation (open HUD list, no box) ---
        convo = HudFrame(bracket_size=18)
        convo.setObjectName("OpenPanel")
        convo.setMinimumHeight(220)
        convo_layout = QVBoxLayout(convo)
        convo_layout.setContentsMargins(14, 10, 10, 6)
        convo_layout.setSpacing(8)
        bar = QHBoxLayout()
        bar.setSpacing(6)
        title = QLabel("CONVERSATION")
        title.setObjectName("SectionLabel")
        bar.addWidget(title)
        bar.addStretch(1)
        self.tools_btn = QPushButton("TOOLS: ON")
        self.tools_btn.setObjectName("Mini")
        self.tools_btn.setCheckable(True)
        self.tools_btn.setChecked(True)
        self.tools_btn.setToolTip("Tool calling lets JARVIS control the computer. Turn off for fast plain chat with streaming.")
        self.tools_btn.toggled.connect(self._toggle_tools)
        bar.addWidget(self.tools_btn)
        self.copy_btn = QPushButton("COPY")
        self.copy_btn.setObjectName("Mini")
        self.copy_btn.setToolTip("Copy the last JARVIS reply")
        self.copy_btn.clicked.connect(self.copy_last)
        bar.addWidget(self.copy_btn)
        self.regen_btn = QPushButton("REGENERATE")
        self.regen_btn.setObjectName("Mini")
        self.regen_btn.setToolTip("Ask JARVIS to answer the last message again")
        self.regen_btn.clicked.connect(self.regenerate_requested.emit)
        bar.addWidget(self.regen_btn)
        convo_layout.addLayout(bar)

        self.chat_scroll = QScrollArea()
        self.chat_scroll.setObjectName("ChatScroll")
        self.chat_scroll.setWidgetResizable(True)
        self.chat_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.chat_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.chat_scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        self.chat_container = QWidget()
        self.chat_container.setStyleSheet("background: transparent;")
        self._chat_layout = QVBoxLayout(self.chat_container)
        self._chat_layout.setContentsMargins(2, 4, 8, 4)
        self._chat_layout.setSpacing(12)

        # empty state with real quick-command buttons
        self.empty_state = QWidget()
        self.empty_state.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        empty_layout = QVBoxLayout(self.empty_state)
        empty_layout.setContentsMargins(12, 6, 12, 6)
        empty_layout.setSpacing(5)
        empty_title = QLabel("JARVIS IS STANDING BY")
        empty_title.setObjectName("EmptyTitle")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(empty_title)
        empty_text = QLabel("Type a command below, press the microphone button, or hold push-to-talk.\nOr start with one of these:")
        empty_text.setObjectName("EmptyText")
        empty_text.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_text.setWordWrap(True)
        empty_layout.addWidget(empty_text)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(0, 1)
        grid.setColumnStretch(1, 1)
        for index, prompt in enumerate(SUGGESTIONS):
            btn = QPushButton(prompt)
            btn.setObjectName("Suggestion")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setMinimumWidth(140)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
            btn.setToolTip("Send this command to JARVIS")
            btn.clicked.connect(lambda _=False, text=prompt: self.prompt_requested.emit(text))
            grid.addWidget(btn, index // 2, index % 2)
        empty_layout.addLayout(grid)
        self._chat_layout.addWidget(self.empty_state)
        self._chat_layout.addStretch(1)
        self.chat_scroll.setWidget(self.chat_container)
        self.chat_scroll.verticalScrollBar().rangeChanged.connect(self._keep_empty_at_top)
        convo_layout.addWidget(self.chat_scroll, 1)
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

    # -- chat rendering ----------------------------------------------
    def _at_bottom(self) -> bool:
        bar = self.chat_scroll.verticalScrollBar()
        return bar.value() >= bar.maximum() - 40

    def _scroll_to_bottom(self) -> None:
        def go():
            bar = self.chat_scroll.verticalScrollBar()
            bar.setValue(bar.maximum())
        QTimer.singleShot(0, go)

    @staticmethod
    def _stamp(block: dict) -> str:
        return time.strftime("%H:%M", time.localtime(block.get("time", time.time())))

    def _make_user_bubble(self, block: dict) -> QWidget:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(0)
        h.addStretch(1)
        col = QVBoxLayout()
        col.setSpacing(3)
        bubble = QFrame()
        bubble.setObjectName("UserBubble")
        bubble.setMaximumWidth(640)
        bl = QVBoxLayout(bubble)
        bl.setContentsMargins(14, 10, 14, 10)
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.LinksAccessibleByMouse)
        label.setOpenExternalLinks(True)
        label.setStyleSheet("background: transparent; color: #f2fbff; font-size: 13px;")
        label.setText(_html.escape(block["text"]).replace("\n", "<br>"))
        bl.addWidget(label)
        col.addWidget(bubble, 0, Qt.AlignmentFlag.AlignRight)
        meta = QLabel(f"YOU · {self._stamp(block)}")
        meta.setObjectName("ChatMeta")
        meta.setAlignment(Qt.AlignmentFlag.AlignRight)
        col.addWidget(meta, 0, Qt.AlignmentFlag.AlignRight)
        h.addLayout(col)
        return row

    def _make_assistant_bubble(self, block: dict) -> tuple[QWidget, QLabel, QFrame, QLabel]:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        h = QHBoxLayout(row)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(10)
        avatar = QLabel("Ω")
        avatar.setObjectName("Avatar")
        avatar.setFixedSize(30, 30)
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        h.addWidget(avatar, 0, Qt.AlignmentFlag.AlignTop)
        col = QVBoxLayout()
        col.setSpacing(3)
        streaming = bool(block.get("streaming"))
        header = QLabel("J.A.R.V.I.S. · RESPONDING" if streaming else f"J.A.R.V.I.S. · {self._stamp(block)}")
        header.setObjectName("ChatName")
        col.addWidget(header)
        bubble = QFrame()
        bubble.setObjectName("AssistantBubble")
        bubble.setMaximumWidth(740)
        bubble.setProperty("error", bool(block.get("error")))
        bubble.setProperty("streaming", streaming)
        bl = QVBoxLayout(bubble)
        bl.setContentsMargins(14, 10, 14, 10)
        label = QLabel()
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setWordWrap(True)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.LinksAccessibleByMouse)
        label.setOpenExternalLinks(True)
        label.setStyleSheet("background: transparent; color: #dcefff; font-size: 13px;")
        label.setText(self._assistant_html(block))
        bl.addWidget(label)
        col.addWidget(bubble, 0, Qt.AlignmentFlag.AlignLeft)
        h.addLayout(col, 1)
        return row, label, bubble, header

    @staticmethod
    def _assistant_html(block: dict) -> str:
        text = block.get("text", "")
        if not text and block.get("streaming"):
            return "<span style='color:#73899d'>Thinking…</span>"
        body = render_markdown(text)
        if block.get("streaming"):
            body += "<span style='color:#35dcff'>▍</span>"
        return body

    def _clear_bubbles(self) -> None:
        for widget in self._bubble_widgets:
            self._chat_layout.removeWidget(widget)
            widget.deleteLater()
        self._bubble_widgets = []
        self._stream_label = None
        self._stream_bubble = None
        self._stream_header = None

    def _keep_empty_at_top(self) -> None:
        if not self.blocks:
            self.chat_scroll.verticalScrollBar().setValue(0)

    def _rerender(self) -> None:
        at_bottom = self._at_bottom()
        self._clear_bubbles()
        if not self.blocks:
            self._chat_layout.insertWidget(0, self.empty_state)
            self.empty_state.show()
            self._keep_empty_at_top()
            return
        self._chat_layout.removeWidget(self.empty_state)
        self.empty_state.hide()
        row_index = 0
        for block in self.blocks:
            if block["role"] == "user":
                widget = self._make_user_bubble(block)
            else:
                widget, label, bubble, header = self._make_assistant_bubble(block)
                if block is self.blocks[-1]:
                    self._stream_label = label
                    self._stream_bubble = bubble
                    self._stream_header = header
            self._chat_layout.insertWidget(row_index, widget)
            self._bubble_widgets.append(widget)
            row_index += 1
        if at_bottom:
            self._scroll_to_bottom()

    def _update_streaming_bubble(self) -> None:
        if not self.blocks or self._stream_label is None:
            return
        at_bottom = self._at_bottom()
        block = self.blocks[-1]
        self._stream_label.setText(self._assistant_html(block))
        if at_bottom:
            self._scroll_to_bottom()

    # -- events from main window -------------------------------------
    def add_user(self, text: str) -> None:
        self.blocks.append({"role": "user", "text": text, "time": time.time()})
        self._streaming = False
        self._rerender()
        self._scroll_to_bottom()

    def start_stream(self) -> None:
        if self.blocks and self.blocks[-1]["role"] == "assistant" and self.blocks[-1].get("streaming"):
            return
        self.blocks.append({"role": "assistant", "text": "", "streaming": True, "time": time.time()})
        self._streaming = True
        self._rerender()
        self._scroll_to_bottom()

    def append_delta(self, chunk: str) -> None:
        if not self._streaming:
            self.start_stream()
        self.blocks[-1]["text"] += chunk
        if self._stream_label is not None:
            self._update_streaming_bubble()
        else:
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
        self._scroll_to_bottom()

    def load_history(self, messages: list[dict]) -> None:
        self.blocks = [{"role": "user" if m["role"] == "user" else "assistant", "text": m["content"], "time": m.get("created_at", time.time())}
                       for m in messages if m.get("role") in ("user", "assistant")]
        self._streaming = False
        self._rerender()
        self._scroll_to_bottom()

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
        color = STATE_COLORS.get(state, "#73899d")
        label = {"idle": "STANDBY", "listening": "LISTENING", "thinking": "THINKING", "speaking": "SPEAKING",
                 "executing": "EXECUTING", "warning": "WARNING", "critical": "CRITICAL", "sleep": "SLEEP"}.get(state, state.upper())
        self.state_chip.setText(f"● {label}")
        self.state_chip.setStyleSheet(
            f"QLabel#StateChip{{border:1px solid {color};border-left:3px solid {color};border-radius:0px;padding:4px 12px;"
            f"font-family:'Cascadia Mono','Consolas',monospace;font-size:9px;font-weight:700;letter-spacing:2px;color:{color};background:rgba(56,217,255,0.07);}}"
        )
        self.reactor.set_state(state)

    def set_activity(self, text: str) -> None:
        self.activity_label.setText(text[:140])

    def set_audio(self, level: float, source: str = "input") -> None:
        self.viz.push_level(level)
        if source == "output" or self._state == "listening":
            self.reactor.set_audio(level)

    def set_progress(self, progress: float | None) -> None:
        self.reactor.set_progress(progress)
