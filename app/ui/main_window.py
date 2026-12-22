"""Main command-centre window for J.A.R.V.I.S. MARK OMEGA."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter,
                               QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

from ..core.events import (ACTIVITY, ASSISTANT_DELTA, ASSISTANT_MESSAGE, FACE_EVENT, MONITOR_SAMPLE, NOTIFY,
                           ROUTINE_FIRED, STATE_CHANGED, SYSTEM_ALERT, TASK_UPDATED, TRANSCRIPT, USER_MESSAGE)
from .overlay import CompactWindow, MiniOverlay
from .panels.monitor_panel import MonitorPanel
from .views.command_view import CommandView
from .views.earth_page import EarthPage
from .views.memory_view import MemoryView
from .views.plugins_view import PluginsView
from .views.routines_view import RoutinesView
from .views.settings_view import SettingsView
from .views.tasks_view import TasksView
from .views.vision_view import VisionView
from .widgets import BusBridge

log = logging.getLogger("jarvis.ui")


def _make_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(QColor(3, 12, 20))
    painter.setPen(QPen(QColor("#00d4ff"), 3))
    painter.drawEllipse(4, 4, 56, 56)
    painter.setPen(QPen(QColor("#8fe9ff"), 2))
    painter.drawEllipse(13, 13, 38, 38)
    painter.setFont(QFont("Segoe UI", 20, QFont.Weight.Bold))
    painter.setPen(QColor("#00d4ff"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "Ω")
    painter.end()
    return QIcon(pixmap)


class MainWindow(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.settings = ctx.settings
        self._state = "idle"
        self._last_gesture_at = 0.0
        self._pending_confirm: dict | None = None
        self._confirm_box: dict | None = None
        self._last_face_alert = 0.0
        self._compact: CompactWindow | None = None
        self._overlay: MiniOverlay | None = None
        self._closing = False

        self.setWindowTitle("J.A.R.V.I.S. MARK OMEGA")
        self.setWindowIcon(_make_icon())
        self.resize(1500, 930)
        self.setMinimumSize(1120, 720)

        self.bridge = BusBridge(self)
        self.bridge.event.connect(self._on_event)
        self.bridge.ask_user.connect(self._show_confirm)
        self.bridge.frame_ready.connect(self._on_frame_ui)
        self.ctx.permissions.set_confirm_callback(self._confirm_from_worker)
        self.ctx.webcam_stream.on_frame = self._on_camera_frame_thread

        self._build_ui()
        self._build_tray()
        self._restore_state()
        self._connect_local_timers()

    # =================================================================
    # UI construction
    # =================================================================
    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("Root")
        self.setCentralWidget(central)
        main = QVBoxLayout(central)
        main.setContentsMargins(12, 10, 12, 10)
        main.setSpacing(8)

        # ---- header strip ----
        header = QFrame()
        header.setObjectName("HeaderStrip")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 8, 12, 8)
        hl.setSpacing(10)
        self.omega = QLabel("Ω")
        self.omega.setStyleSheet("font-size: 20px; font-weight: 700; color: #00d4ff;")
        hl.addWidget(self.omega)
        title_box = QVBoxLayout()
        title_box.setSpacing(0)
        self.page_title = QLabel("COMMAND CENTRE")
        self.page_title.setStyleSheet("font-size: 13px; font-weight: 600; letter-spacing: 3px; color: #eaf8ff;")
        self.page_sub = QLabel("J.A.R.V.I.S. MARK Ω · YOUR PERSONAL INTELLIGENCE")
        self.page_sub.setObjectName("Subtitle")
        title_box.addWidget(self.page_title)
        title_box.addWidget(self.page_sub)
        hl.addLayout(title_box)
        hl.addStretch(1)
        self.clock_label = QLabel("")
        self.clock_label.setStyleSheet("color: #bfeaff; font-size: 12px; letter-spacing: 1px;")
        hl.addWidget(self.clock_label)
        hl.addSpacing(8)
        self.gaming_header_btn = QPushButton("GAMING")
        self.gaming_header_btn.setCheckable(True)
        self.gaming_header_btn.setToolTip("Gaming mode: low monitoring overhead, no notifications or overlays")
        self.gaming_header_btn.setStyleSheet("QPushButton{font-size:9px;letter-spacing:1px;padding:4px 9px;} QPushButton:checked{background:rgba(255,176,32,0.25);border-color:#ffb020;color:#ffd58a;}")
        self.gaming_header_btn.toggled.connect(self._set_gaming)
        hl.addWidget(self.gaming_header_btn)
        for text, slot, tip in (("COMPACT", self._show_compact, "Compact floating assistant window"),
                                ("OVERLAY", self._show_overlay, "Transparent mini overlay for gaming or focused work"),
                                ("FULL", self._toggle_fullscreen, "Full-screen command centre (F11)")):
            btn = QPushButton(text)
            btn.setToolTip(tip)
            btn.setStyleSheet("QPushButton{font-size:9px;letter-spacing:1px;padding:4px 9px;}")
            btn.clicked.connect(slot)
            hl.addWidget(btn)
        main.addWidget(header)

        # ---- splitter: left / centre / right ----
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(6)
        self.splitter.setChildrenCollapsible(False)
        main.addWidget(self.splitter, 1)

        # LEFT
        self.left_panel = QFrame()
        self.left_panel.setObjectName("Panel")
        self.left_panel.setMinimumWidth(210)
        ll = QVBoxLayout(self.left_panel)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(6)
        brand = QLabel("J.A.R.V.I.S.")
        brand.setObjectName("Title")
        ll.addWidget(brand)
        sub = QLabel("MARK Ω  ·  COMMAND CENTRE")
        sub.setObjectName("Subtitle")
        ll.addWidget(sub)
        ll.addSpacing(8)

        self.nav_buttons: dict[str, QPushButton] = {}
        for key, label, tip in (("command", "⬡  COMMAND CENTRE", "Reactor, conversation and voice"),
                                ("earth", "◍  EARTH", "Interactive 3D Earth with live weather"),
                                ("vision", "◉  VISION", "Webcam, faces and hand gestures"),
                                ("tasks", "▤  TASKS", "Background agent tasks"),
                                ("memory", "◇  MEMORY", "Long-term memory and knowledge"),
                                ("routines", "◷  ROUTINES", "Automations, schedules and reminders"),
                                ("plugins", "⬢  PLUGINS", "Plugin marketplace and logs"),
                                ("settings", "⚙  SETTINGS", "Providers, voice, security and system")):
            btn = QPushButton(label)
            btn.setObjectName("Nav")
            btn.setToolTip(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self._navigate(k))
            ll.addWidget(btn)
            self.nav_buttons[key] = btn

        ll.addSpacing(8)
        row = QHBoxLayout()
        conv_label = QLabel("CONVERSATIONS")
        conv_label.setObjectName("SectionLabel")
        row.addWidget(conv_label)
        row.addStretch(1)
        new_btn = QPushButton("+ NEW")
        new_btn.setStyleSheet("QPushButton{font-size:9px;letter-spacing:1px;padding:3px 8px;}")
        new_btn.clicked.connect(self._new_conversation)
        row.addWidget(new_btn)
        ll.addLayout(row)
        self.conv_list = QListWidget()
        self.conv_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.conv_list.customContextMenuRequested.connect(self._conv_context_menu)
        self.conv_list.itemClicked.connect(self._conv_clicked)
        ll.addWidget(self.conv_list, 2)

        task_label = QLabel("RECENT TASKS")
        task_label.setObjectName("SectionLabel")
        ll.addWidget(task_label)
        self.quick_tasks = QListWidget()
        self.quick_tasks.setMaximumHeight(120)
        self.quick_tasks.itemClicked.connect(lambda _i: self._navigate("tasks"))
        self.quick_tasks.setStyleSheet("QListWidget::item{padding:4px 6px;font-size:11px;color:#a9c6da;}")
        ll.addWidget(self.quick_tasks)
        self.splitter.addWidget(self.left_panel)

        # CENTRE
        self.stack = QStackedWidget()
        self.command = CommandView(self.ctx)
        self.command.regenerate_requested.connect(self._regenerate)
        self.command.stop_requested.connect(self.ctx.assistant.cancel)
        self.earth_page = EarthPage(self.ctx)
        self.vision_view = VisionView(self.ctx)
        self.tasks_view = TasksView(self.ctx)
        self.memory_view = MemoryView(self.ctx)
        self.routines_view = RoutinesView(self.ctx)
        self.plugins_view = PluginsView(self.ctx)
        self.settings_view = SettingsView(self.ctx)
        self.pages = {
            "command": self.command, "earth": self.earth_page, "vision": self.vision_view,
            "tasks": self.tasks_view, "memory": self.memory_view, "routines": self.routines_view,
            "plugins": self.plugins_view, "settings": self.settings_view,
        }
        self.page_titles = {
            "command": ("COMMAND CENTRE", "J.A.R.V.I.S. MARK Ω · YOUR PERSONAL INTELLIGENCE"),
            "earth": ("GLOBAL OVERVIEW", "LIVE 3D EARTH · WEATHER · GEOGRAPHY"),
            "vision": ("OPTICAL SENSOR", "WEBCAM · FACE ENROLMENT · HAND GESTURES"),
            "tasks": ("TASK COMMAND CENTRE", "AUTONOMOUS BACKGROUND AGENT"),
            "memory": ("MEMORY BANK", "PERSISTENT PERSONAL KNOWLEDGE"),
            "routines": ("AUTOMATION", "ROUTINES · TRIGGERS · REMINDERS"),
            "plugins": ("PLUGINS & SKILLS", "ISOLATED EXTENSIONS · PERMISSION CONTROLLED"),
            "settings": ("SETTINGS", "AI · VOICE · VISION · SECURITY · SYSTEM"),
        }
        for page in self.pages.values():
            self.stack.addWidget(page)
        self.splitter.addWidget(self.stack)

        # RIGHT
        self.monitor_panel = MonitorPanel(self.ctx)
        self.monitor_panel.gaming_toggled.connect(self._set_gaming)
        self.splitter.addWidget(self.monitor_panel)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setStretchFactor(2, 0)
        self.splitter.setSizes([270, 900, 310])

        # ---- bottom bar ----
        bottom = QFrame()
        bottom.setObjectName("Panel")
        bl = QHBoxLayout(bottom)
        bl.setContentsMargins(12, 8, 12, 8)
        bl.setSpacing(8)
        self.mic_btn = QPushButton("🎙")
        self.mic_btn.setObjectName("MicButton")
        self.mic_btn.setCheckable(True)
        self.mic_btn.setToolTip("Toggle microphone: wake word / push-to-talk (asks permission once)")
        self.mic_btn.toggled.connect(self._toggle_mic)
        bl.addWidget(self.mic_btn)
        self.ptt_btn = QPushButton("⏺")
        self.ptt_btn.setObjectName("PTT")
        self.ptt_btn.setToolTip("Hold to talk (push-to-talk)")
        self.ptt_btn.pressed.connect(self._ptt_down)
        self.ptt_btn.released.connect(self._ptt_up)
        bl.addWidget(self.ptt_btn)
        self.input = QLineEdit()
        self.input.setObjectName("ChatInput")
        self.input.setPlaceholderText("Command JARVIS — ask, control, research, remember…")
        self.input.returnPressed.connect(self._send_text)
        bl.addWidget(self.input, 1)
        self.send_btn = QPushButton("SEND")
        self.send_btn.setObjectName("Primary")
        self.send_btn.clicked.connect(self._send_text)
        bl.addWidget(self.send_btn)
        self.stop_btn = QPushButton("STOP")
        self.stop_btn.setToolTip("Stop the current answer and stop speaking")
        self.stop_btn.clicked.connect(self._stop_all)
        bl.addWidget(self.stop_btn)
        self.cam_btn = QPushButton("CAMERA")
        self.cam_btn.setCheckable(True)
        self.cam_btn.setToolTip("Toggle webcam")
        self.cam_btn.toggled.connect(self._toggle_camera)
        bl.addWidget(self.cam_btn)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(0, 0, 0, 0)
        self.mic_status = QLabel("● MIC OFF")
        self.mic_status.setStyleSheet("color:#6f8da3; font-size:10px; letter-spacing:1px;")
        self.cam_status = QLabel("● CAM OFF")
        self.cam_status.setStyleSheet("color:#6f8da3; font-size:10px; letter-spacing:1px;")
        self.model_status = QLabel("AI · —")
        self.model_status.setStyleSheet("color:#6f8da3; font-size:10px; letter-spacing:1px;")
        self.exec_status = QLabel("EXEC · IDLE")
        self.exec_status.setStyleSheet("color:#6f8da3; font-size:10px; letter-spacing:1px;")
        for label in (self.mic_status, self.cam_status, self.model_status, self.exec_status):
            status_row.addWidget(label)
            status_row.addSpacing(10)
        status_row.addStretch(1)

        # Put the status row inside the same panel
        bl.addSpacing(6)
        bl.addLayout(status_row, 0)
        main.addWidget(bottom)
        self.bottom_bar = bottom

        self._refresh_conversations()
        self._refresh_quick_tasks()
        self._refresh_model_status()
        self._navigate("command")
        self._update_clock()
        self._update_mic_status()
        if self.ctx.assistant.conversation_id is not None:
            self.command.load_history(self.ctx.memory.messages(self.ctx.assistant.conversation_id, limit=60))

    def _build_tray(self) -> None:
        self.tray: QSystemTrayIcon | None = None
        try:
            if not QSystemTrayIcon.isSystemTrayAvailable():
                return
            tray = QSystemTrayIcon(_make_icon(), self)
            tray.setToolTip("J.A.R.V.I.S. MARK OMEGA")
            menu = QMenu()
            menu.addAction("Open command centre", self.show_main)
            menu.addAction("New conversation", self._new_conversation)
            menu.addSeparator()
            menu.addAction("Quit JARVIS", self.close)
            tray.setContextMenu(menu)
            tray.activated.connect(lambda reason: self.show_main() if reason == QSystemTrayIcon.ActivationReason.Trigger else None)
            tray.show()
            self.tray = tray
        except Exception:
            self.tray = None

    def _restore_state(self) -> None:
        sizes = self.settings.get("ui.panel_sizes", [270, 900, 310])
        if isinstance(sizes, list) and len(sizes) == 3 and all(isinstance(v, int) and v > 50 for v in sizes):
            QTimer.singleShot(50, lambda: self.splitter.setSizes(sizes))
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(self.settings.get("app.always_on_top", False)))
        if self.settings.get("app.fullscreen", False):
            self.showFullScreen()
        self.gaming_header_btn.blockSignals(True)
        gaming = bool(self.settings.get("monitoring.gaming_mode", False))
        self.gaming_header_btn.setChecked(gaming)
        self.gaming_header_btn.blockSignals(False)
        self.monitor_panel.set_gaming(gaming)

    def _connect_local_timers(self) -> None:
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(1000)
        self._clock_timer.timeout.connect(self._update_clock)
        self._clock_timer.start()
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(4000)
        self._status_timer.timeout.connect(self._refresh_model_status)
        self._status_timer.start()
        self._viz_timer = QTimer(self)
        self._viz_timer.setInterval(110)
        self._viz_timer.timeout.connect(self._decay_viz)
        self._viz_timer.start()
        self._chat_scroll_timer = QTimer(self)
        self._chat_scroll_timer.setInterval(1200)
        self._chat_scroll_timer.timeout.connect(self._refresh_task_status_label)
        self._chat_scroll_timer.start()
        shortcut = QShortcut(QKeySequence("F11"), self)
        shortcut.activated.connect(self._toggle_fullscreen)
        shortcut2 = QShortcut(QKeySequence("Ctrl+Shift+J"), self)
        shortcut2.activated.connect(self.show_main)

    # =================================================================
    # Navigation and refresh helpers
    # =================================================================
    def _navigate(self, key: str) -> None:
        page = self.pages.get(key)
        if page is None:
            return
        self.stack.setCurrentWidget(page)
        for nav_key, btn in self.nav_buttons.items():
            btn.setProperty("active", nav_key == key)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
        title, sub = self.page_titles[key]
        self.page_title.setText(title)
        self.page_sub.setText(sub)
        if key == "command":
            self._refresh_model_status()
        elif key == "tasks":
            self.tasks_view.refresh()
        elif key == "memory":
            self.memory_view.refresh()
        elif key == "routines":
            self.routines_view.refresh()
        elif key == "plugins":
            self.plugins_view.refresh()
        elif key == "settings":
            self.settings_view.refresh_remote()

    def _update_clock(self) -> None:
        self.clock_label.setText(time.strftime("%A · %d %B %Y · %H:%M:%S"))

    def _refresh_model_status(self) -> None:
        status = self.ctx.router.status()
        if status.get("active"):
            text = f"AI · {str(status['active']).upper()} / {status.get('model') or '—'}"
            self.model_status.setStyleSheet("color:#8fe9ff; font-size:10px; letter-spacing:1px;")
        else:
            text = "AI · NO PROVIDER READY"
            self.model_status.setStyleSheet("color:#ffb020; font-size:10px; letter-spacing:1px;")
        self.model_status.setText(text)
        self.command._refresh_model()

    def _refresh_conversations(self) -> None:
        self.conv_list.blockSignals(True)
        self.conv_list.clear()
        for conv in self.ctx.memory.conversations(60):
            item = QListWidgetItem(conv["title"][:38] or "New conversation")
            item.setData(Qt.ItemDataRole.UserRole, conv["id"])
            item.setToolTip(conv["title"])
            self.conv_list.addItem(item)
            if conv["id"] == self.ctx.assistant.conversation_id:
                self.conv_list.setCurrentItem(item)
        self.conv_list.blockSignals(False)

    def _refresh_quick_tasks(self) -> None:
        self.quick_tasks.clear()
        tasks = self.ctx.agent.list_tasks(6)
        if not tasks:
            self.quick_tasks.addItem("No background tasks yet")
            return
        for task in tasks:
            icon = {"running": "▶", "paused": "⏸", "completed": "✓", "failed": "✕", "cancelled": "⊘"}.get(task["status"], "•")
            self.quick_tasks.addItem(f"{icon} {task['title'][:26]}  {task['progress']:.0f}%")

    def _refresh_task_status_label(self) -> None:
        # Reflect running tasks in the execution status chip.
        tasks = self.ctx.agent.list_tasks(10)
        running = [t for t in tasks if t["status"] == "running"]
        if running:
            self.exec_status.setText(f"EXEC · {len(running)} TASK(S) RUNNING")
            self.exec_status.setStyleSheet("color:#37e6a2; font-size:10px; letter-spacing:1px;")
        else:
            self.exec_status.setText("EXEC · IDLE")
            self.exec_status.setStyleSheet("color:#6f8da3; font-size:10px; letter-spacing:1px;")

    def _new_conversation(self) -> None:
        self.ctx.assistant.new_conversation()
        self.command.clear()

    def _conv_clicked(self, item: QListWidgetItem) -> None:
        conv_id = item.data(Qt.ItemDataRole.UserRole)
        if conv_id is not None:
            self.ctx.assistant.switch_conversation(int(conv_id))

    def _conv_context_menu(self, pos) -> None:
        item = self.conv_list.itemAt(pos)
        if item is None:
            return
        conv_id = int(item.data(Qt.ItemDataRole.UserRole))
        menu = QMenu(self)
        delete_action = menu.addAction("Delete conversation")
        chosen = menu.exec(self.conv_list.mapToGlobal(pos))
        if chosen == delete_action:
            self.ctx.assistant.delete_conversation(conv_id)

    # =================================================================
    # Bottom bar actions
    # =================================================================
    def _send_text(self) -> None:
        text = self.input.text().strip()
        if not text:
            return
        self.input.clear()
        self._send(text)

    def _send(self, text: str) -> None:
        self.ctx.assistant.submit(text, source="ui")

    def _regenerate(self) -> None:
        if self.ctx.assistant.last_user_text:
            self.command._streaming = False
            # Remove the last assistant bubble from the view; the new one replaces it.
            if self.command.blocks and self.command.blocks[-1]["role"] == "assistant":
                self.command.blocks.pop()
                self.command._rerender()
            self.ctx.assistant._executor.submit(self.ctx.assistant.regenerate, "ui")

    def _stop_all(self) -> None:
        self.ctx.assistant.cancel()
        self.command.set_activity("Stopped.")

    def _toggle_mic(self, checked: bool) -> None:
        voice = self.ctx.voice
        if voice is None:
            self.mic_btn.setChecked(False)
            return
        if checked:
            if not self.mic_btn.isEnabled():
                return
            mode_value = self.settings.get("voice.wake_enabled", False)
            ok, message = voice.start("wake" if mode_value else "ptt")
            if not ok:
                self.mic_btn.blockSignals(True)
                self.mic_btn.setChecked(False)
                self.mic_btn.blockSignals(False)
                self.command.set_activity(message)
                if self.tray:
                    self.tray.showMessage("Microphone", message, QSystemTrayIcon.MessageIcon.Warning, 4000)
                return
            self.command.set_activity(message)
            self._set_state("listening" if voice.mode == "wake" else "idle")
        else:
            voice.stop()
            self._set_state("idle")
            self.command.set_activity("Voice offline.")
        self._update_mic_status()

    def _update_mic_status(self) -> None:
        voice = self.ctx.voice
        if voice is not None and voice.engine.capturing:
            if voice.mode == "wake":
                self.mic_status.setText(f"● MIC LIVE · WAKE '{voice.wake.wake_word.upper()}'")
            else:
                self.mic_status.setText("● MIC LIVE · PUSH-TO-TALK")
            self.mic_status.setStyleSheet("color:#37e6a2; font-size:10px; letter-spacing:1px;")
            self.mic_btn.blockSignals(True)
            self.mic_btn.setChecked(True)
            self.mic_btn.blockSignals(False)
            self.mic_btn.setProperty("on", True)
        else:
            self.mic_status.setText("● MIC OFF")
            self.mic_status.setStyleSheet("color:#6f8da3; font-size:10px; letter-spacing:1px;")
            self.mic_btn.blockSignals(True)
            self.mic_btn.setChecked(False)
            self.mic_btn.blockSignals(False)
            self.mic_btn.setProperty("on", False)
        self.mic_btn.style().unpolish(self.mic_btn)
        self.mic_btn.style().polish(self.mic_btn)

    def _ptt_down(self) -> None:
        if self.ctx.voice is None:
            return
        self.ctx.voice.ptt_down()
        self._update_mic_status()

    def _ptt_up(self) -> None:
        if self.ctx.voice is None:
            return
        self.ctx.voice.ptt_up()
        self._update_mic_status()

    def _toggle_camera(self, checked: bool) -> None:
        if checked:
            self.ctx.bus.emit("camera.start")
        else:
            self.ctx.bus.emit("camera.stop")

    def _camera_ui(self, running: bool, error: str = "") -> None:
        self.cam_btn.blockSignals(True)
        self.cam_btn.setChecked(running)
        self.cam_btn.blockSignals(False)
        if running:
            self.cam_status.setText("● CAM LIVE")
            self.cam_status.setStyleSheet("color:#37e6a2; font-size:10px; letter-spacing:1px;")
        else:
            self.cam_status.setText("● CAM OFF")
            self.cam_status.setStyleSheet("color:#6f8da3; font-size:10px; letter-spacing:1px;")
        self.vision_view.camera_state(running, error)
        if error:
            self.command.set_activity(error)

    def _set_gaming(self, checked: bool) -> None:
        self.settings.set("monitoring.gaming_mode", bool(checked))
        for widget in (self.gaming_header_btn, self.monitor_panel.gaming_btn, self.settings_view.gaming_check):
            widget.blockSignals(True)
            widget.setChecked(bool(checked))
            widget.blockSignals(False)
        if checked:
            if self._compact:
                self._compact.hide()
            if self._overlay:
                self._overlay.hide()
            self.command.set_activity("Gaming mode on: slower monitoring, notifications and overlays off. Voice stays available.")
        else:
            self.command.set_activity("Gaming mode off.")

    # =================================================================
    # Main window modes
    # =================================================================
    def show_main(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _toggle_fullscreen(self) -> None:
        if self.isFullScreen():
            self.showNormal()
        else:
            self.showFullScreen()

    def _show_compact(self) -> None:
        if self._compact is None:
            self._compact = CompactWindow(self.ctx, self.show_main)
            self._compact.on_state(self._state)
        self._compact.show()
        self._compact.raise_()

    def _show_overlay(self) -> None:
        if self._overlay is None:
            self._overlay = MiniOverlay(self.ctx, self.show_main)
            self._overlay.on_state(self._state)
        self._overlay.show()
        self._overlay.raise_()

    # =================================================================
    # Confirmation dialogs (called from worker threads)
    # =================================================================
    def _confirm_from_worker(self, request: dict) -> bool:
        box = {"event": threading.Event(), "approved": False}
        self._confirm_box = box
        self.bridge.ask_user.emit(request, box)
        finished = box["event"].wait(timeout=180)
        if self._confirm_box is box:
            self._confirm_box = None
        return bool(box["approved"]) if finished else False

    @Slot(dict, object)
    def _show_confirm(self, request: dict, box: dict) -> None:
        dialog = QMessageBox(self)
        dialog.setWindowTitle("J.A.R.V.I.S. needs your approval")
        dialog.setIcon(QMessageBox.Icon.Question)
        dialog.setText(f"Allow: {request.get('title', request.get('permission', 'action'))}")
        dialog.setInformativeText(f"Action: {request.get('action', '')}\n\n{request.get('detail', '')}\n\nAllow this action?")
        dialog.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        dialog.setDefaultButton(QMessageBox.StandardButton.No)
        dialog.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        result = dialog.exec()
        box["approved"] = result == QMessageBox.StandardButton.Yes
        box["event"].set()

    # =================================================================
    # Camera pipeline
    # =================================================================
    def _on_camera_frame_thread(self, frame) -> None:
        try:
            result = self.ctx.process_camera_frame(frame)
        except Exception:
            result = {}
        self.bridge.frame_ready.emit(frame, result)

    @Slot(object, object)
    def _on_frame_ui(self, frame, result) -> None:
        self.vision_view.on_frame(frame, result or {})
        gesture = (result or {}).get("gesture", "")
        now = time.time()
        if gesture and now - self._last_gesture_at > 1.6:
            self._last_gesture_at = now
            self._handle_gesture(gesture, float((result or {}).get("confidence", 0)))

    def _handle_gesture(self, gesture: str, confidence: float) -> None:
        voice = self.ctx.voice
        if gesture == "open_palm":
            if voice is not None:
                if not voice.engine.capturing:
                    self.mic_btn.setChecked(True)
                voice.set_mode("wake")
                self._update_mic_status()
                self._set_state("listening")
                QTimer.singleShot(2500, lambda: self._set_state("idle") if self._state == "listening" else None)
                self.command.set_activity("Open palm: voice listening activated.")
        elif gesture == "swipe_left":
            self._cycle_page(-1)
        elif gesture == "swipe_right":
            self._cycle_page(1)
        elif gesture == "thumb_up":
            box = self._confirm_box
            if box is not None and not box["event"].is_set():
                box["approved"] = True
                box["event"].set()
                self.command.set_activity("Thumb up: action approved.")
            else:
                self.command.set_activity("Thumb up detected.")
        elif gesture == "fist":
            self.ctx.assistant.cancel()
            self.command.set_activity("Closed fist: stopped JARVIS speaking.")
        elif gesture == "two_fingers":
            if self._overlay is not None and self._overlay.isVisible():
                self._overlay.hide()
            else:
                self._show_overlay()
        elif gesture == "pinch":
            self.command.set_activity("Pinch detected.")

    def _cycle_page(self, step: int) -> None:
        keys = list(self.pages.keys())
        current = self.stack.currentWidget()
        index = 0
        for i, key in enumerate(keys):
            if self.pages[key] is current:
                index = i
                break
        self._navigate(keys[(index + step) % len(keys)])

    # =================================================================
    # Bus events
    # =================================================================
    def _set_state(self, state: str) -> None:
        self._state = state
        self.command.set_state(state)
        self.monitor_panel.set_gaming(bool(self.settings.get("monitoring.gaming_mode", False))) if state in ("idle", "sleep") else None
        if self._compact:
            self._compact.on_state(state)
        if self._overlay:
            self._overlay.on_state(state)

    def _on_event(self, event: str, payload: Any) -> None:
        try:
            self._dispatch(event, payload)
        except Exception:
            log.exception("UI event handling failed for %s", event)

    def _dispatch(self, event: str, payload: Any) -> None:
        if event == STATE_CHANGED:
            state = str(payload or "idle")
            self._set_state(state)
            self._refresh_model_status()
            if state in ("idle", "sleep"):
                self.command.set_progress(None)
        elif event == USER_MESSAGE:
            text = (payload or {}).get("content", "")
            if text:
                self.command.add_user(text)
                if self._compact:
                    self._compact.on_activity("Working…")
        elif event == ASSISTANT_DELTA:
            self.command.append_delta(str(payload or ""))
        elif event == ASSISTANT_MESSAGE:
            content = (payload or {}).get("content", "")
            self.command.finish_message(content, bool((payload or {}).get("error")))
            if self._compact:
                self._compact.on_reply(content)
            if self._overlay:
                self._overlay.on_reply(content)
            self._refresh_conversations()
        elif event == ACTIVITY:
            text = str(payload or "")
            self.command.set_activity(text)
            if self._compact:
                self._compact.on_activity(text)
        elif event == "audio.level":
            data = payload or {}
            self.command.set_audio(float(data.get("level", 0.0)), data.get("source", "input"))
        elif event == MONITOR_SAMPLE:
            self.monitor_panel.update_sample(payload or {})
        elif event == SYSTEM_ALERT:
            self.monitor_panel.add_alert(payload or {})
            alert = payload or {}
            if alert.get("level") == "critical":
                self._set_state("critical")
                QTimer.singleShot(4000, lambda: self._set_state("idle") if self._state == "critical" else None)
        elif event == TASK_UPDATED:
            task = payload or {}
            self._refresh_quick_tasks()
            if self.stack.currentWidget() is self.tasks_view:
                self.tasks_view.refresh()
            if task.get("status") in ("running", "pending"):
                self.command.set_progress(float(task.get("progress", 0)) / 100.0)
                if self._state in ("idle", "speaking"):
                    self._set_state("executing")
            elif task.get("status") in ("completed", "cancelled", "failed"):
                running = [t for t in self.ctx.agent.list_tasks(10) if t["status"] == "running"]
                if not running:
                    self.command.set_progress(None)
                    if self._state == "executing":
                        self._set_state("idle")
                elif running:
                    self.command.set_progress(float(running[0].get("progress", 0)) / 100.0)
        elif event in ("conversation.changed", "conversation.updated"):
            self._refresh_conversations()
            if event == "conversation.changed":
                conv_id = self.ctx.assistant.conversation_id
                if conv_id is not None:
                    self.command.load_history(self.ctx.memory.messages(conv_id, limit=60))
        elif event == "camera.state":
            data = payload or {}
            self._camera_ui(bool(data.get("running")), data.get("error", ""))
        elif event == "camera.error":
            self._camera_ui(False, str(payload or ""))
        elif event == TRANSCRIPT:
            data = payload or {}
            if data.get("wake") and data.get("command"):
                self.command.set_activity(f"Heard: {data['command'][:90]}")
        elif event == FACE_EVENT:
            data = payload or {}
            known = data.get("known") or []
            if known:
                now = time.time()
                if now - self._last_face_alert > 120:
                    self._last_face_alert = now
                    self.command.set_activity(f"Recognised: {', '.join(known)}")
        elif event == ROUTINE_FIRED:
            data = payload or {}
            self.command.set_activity(f"Routine fired: {data.get('name', '')}")
        elif event == NOTIFY:
            data = payload or {}
            if self.tray and data.get("message"):
                self.tray.showMessage(str(data.get("title", "JARVIS")), str(data["message"]), QSystemTrayIcon.MessageIcon.Information, 5000)
        elif event == "provider.health":
            pass

    def _decay_viz(self) -> None:
        self.command.viz.decay()

    # =================================================================
    # Shutdown
    # =================================================================
    def closeEvent(self, event) -> None:
        if self._closing:
            event.accept()
            return
        self._closing = True
        try:
            self.settings.set("ui.panel_sizes", list(self.splitter.sizes()))
        except Exception:
            pass
        for widget in (self._compact, self._overlay):
            if widget is not None:
                widget.close()
        if self._confirm_box is not None and not self._confirm_box["event"].is_set():
            self._confirm_box["approved"] = False
            self._confirm_box["event"].set()
        if self.tray:
            self.tray.hide()
        try:
            self.ctx.shutdown()
        except Exception:
            log.exception("Shutdown error")
        event.accept()
