"""Main command-centre window for J.A.R.V.I.S. MARK OMEGA."""
from __future__ import annotations

import logging
import sys
import threading
import time
from typing import Any

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMainWindow, QMenu, QMessageBox, QPushButton, QSplitter,
                               QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget)

from .. import __version__
from ..core.events import (ACTIVITY, ASSISTANT_DELTA, ASSISTANT_MESSAGE, FACE_EVENT, MONITOR_SAMPLE, NOTIFY,
                           ROUTINE_FIRED, STATE_CHANGED, SYSTEM_ALERT, TASK_UPDATED, TRANSCRIPT, USER_MESSAGE)
from ..core.updater import apply_update, check_for_update, download_update, is_frozen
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
from .widgets import BusBridge, HudFrame, HudRoot, apply_dark_titlebar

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
    # Self-update results, sent from worker threads to the UI thread.
    update_available = Signal(dict)
    update_progress = Signal(int, int)
    update_failed = Signal(str)
    update_ready = Signal(str)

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
        self._update_info: dict | None = None
        self._update_busy = False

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
        self.update_available.connect(self._on_update_available)
        self.update_progress.connect(self._on_update_progress)
        self.update_failed.connect(self._on_update_failed)
        self.update_ready.connect(self._on_update_ready)
        self.settings_view.update_requested.connect(self._manual_check_updates)
        self.settings_view.update_install_requested.connect(self._start_install)

    # =================================================================
    # Windows title bar
    # =================================================================
    def showEvent(self, event) -> None:
        super().showEvent(event)
        if not getattr(self, "_dark_title_done", False):
            self._dark_title_done = True
            self._apply_dark_titlebar()

    def _apply_dark_titlebar(self) -> None:
        apply_dark_titlebar(self)

    # =================================================================
    # UI construction
    # =================================================================
    def _build_ui(self) -> None:
        central = HudRoot()
        central.setObjectName("Root")
        self.setCentralWidget(central)
        main = QVBoxLayout(central)
        main.setContentsMargins(12, 10, 12, 10)
        main.setSpacing(8)

        # ---- header strip ----
        header = HudFrame()
        header.setObjectName("HeaderStrip")
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 8, 12, 8)
        hl.setSpacing(10)
        self.omega = QLabel("Ω")
        self.omega.setObjectName("LogoChip")
        self.omega.setFixedSize(34, 34)
        self.omega.setAlignment(Qt.AlignmentFlag.AlignCenter)
        hl.addWidget(self.omega)
        title_box = QVBoxLayout()
        title_box.setSpacing(1)
        self.page_title = QLabel("COMMAND CENTRE")
        self.page_title.setObjectName("PageTitle")
        self.page_sub = QLabel("J.A.R.V.I.S. MARK Ω · YOUR PERSONAL INTELLIGENCE")
        self.page_sub.setObjectName("Subtitle")
        title_box.addWidget(self.page_title)
        title_box.addWidget(self.page_sub)
        hl.addLayout(title_box)
        hl.addStretch(1)
        self.clock_label = QLabel("")
        self.clock_label.setObjectName("Clock")
        hl.addWidget(self.clock_label)
        hl.addSpacing(12)
        self.update_btn = QPushButton("UPDATE")
        self.update_btn.setObjectName("HeaderBtn")
        self.update_btn.setProperty("tone", "update")
        self.update_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_btn.setToolTip("Download the new version and restart JARVIS")
        self.update_btn.setVisible(False)
        self.update_btn.clicked.connect(self._start_install)
        hl.addWidget(self.update_btn)
        self.gaming_header_btn = QPushButton("GAMING")
        self.gaming_header_btn.setObjectName("HeaderBtn")
        self.gaming_header_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gaming_header_btn.setCheckable(True)
        self.gaming_header_btn.setToolTip("Gaming mode: low monitoring overhead, no notifications or overlays")
        self.gaming_header_btn.toggled.connect(self._set_gaming)
        hl.addWidget(self.gaming_header_btn)
        for text, slot, tip in (("COMPACT", self._show_compact, "Compact floating assistant window"),
                                ("OVERLAY", self._show_overlay, "Transparent mini overlay for gaming or focused work"),
                                ("FULL", self._toggle_fullscreen, "Full-screen command centre (F11)")):
            btn = QPushButton(text)
            btn.setObjectName("HeaderBtn")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.setToolTip(tip)
            btn.clicked.connect(slot)
            hl.addWidget(btn)
        main.addWidget(header)

        # ---- splitter: left / centre / right ----
        self.splitter = QSplitter(Qt.Orientation.Horizontal)
        self.splitter.setHandleWidth(6)
        self.splitter.setChildrenCollapsible(False)
        main.addWidget(self.splitter, 1)

        # LEFT
        self.left_panel = HudFrame()
        self.left_panel.setObjectName("Sidebar")
        self.left_panel.setMinimumWidth(224)
        ll = QVBoxLayout(self.left_panel)
        ll.setContentsMargins(12, 14, 12, 12)
        ll.setSpacing(5)
        brand_row = QHBoxLayout()
        brand_row.setSpacing(9)
        brand_chip = QLabel("Ω")
        brand_chip.setObjectName("LogoChip")
        brand_chip.setFixedSize(32, 32)
        brand_chip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_row.addWidget(brand_chip)
        brand_box = QVBoxLayout()
        brand_box.setSpacing(0)
        brand = QLabel("J.A.R.V.I.S.")
        brand.setObjectName("Title")
        brand_box.addWidget(brand)
        sub = QLabel("MARK Ω · COMMAND CENTRE")
        sub.setObjectName("Subtitle")
        brand_box.addWidget(sub)
        brand_row.addLayout(brand_box, 1)
        ll.addLayout(brand_row)
        ll.addSpacing(4)
        divider_top = QFrame()
        divider_top.setObjectName("Divider")
        ll.addWidget(divider_top)
        ll.addSpacing(4)

        self.nav_buttons: dict[str, QPushButton] = {}
        for index, (key, label, tip) in enumerate((("command", "COMMAND CENTRE", "Reactor, conversation and voice"),
                                ("earth", "EARTH", "Interactive 3D Earth with live weather"),
                                ("vision", "VISION", "Webcam, faces and hand gestures"),
                                ("tasks", "TASKS", "Background agent tasks"),
                                ("memory", "MEMORY", "Long-term memory and knowledge"),
                                ("routines", "ROUTINES", "Automations, schedules and reminders"),
                                ("plugins", "PLUGINS", "Plugin marketplace and logs"),
                                ("settings", "SETTINGS", "Providers, voice, security and system")), start=1):
            btn = QPushButton(f"{index:02d}   {label}")
            btn.setObjectName("Nav")
            btn.setToolTip(tip)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _=False, k=key: self._navigate(k))
            ll.addWidget(btn)
            self.nav_buttons[key] = btn

        ll.addSpacing(4)
        divider_mid = QFrame()
        divider_mid.setObjectName("Divider")
        ll.addWidget(divider_mid)
        ll.addSpacing(2)
        row = QHBoxLayout()
        conv_label = QLabel("CONVERSATIONS")
        conv_label.setObjectName("SectionLabel")
        row.addWidget(conv_label)
        row.addStretch(1)
        new_btn = QPushButton("+ NEW")
        new_btn.setObjectName("Mini")
        new_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        new_btn.setToolTip("Start a new conversation")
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
        self.quick_tasks.setStyleSheet("QListWidget::item{padding:4px 8px;font-size:11px;color:#a9c6da;}")
        ll.addWidget(self.quick_tasks)
        self.splitter.addWidget(self.left_panel)

        # CENTRE
        self.stack = QStackedWidget()
        self.command = CommandView(self.ctx)
        self.command.regenerate_requested.connect(self._regenerate)
        self.command.stop_requested.connect(self.ctx.assistant.cancel)
        self.command.prompt_requested.connect(self._send)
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

        # ---- bottom dock ----
        bottom = HudFrame()
        bottom.setObjectName("Dock")
        dock_layout = QVBoxLayout(bottom)
        dock_layout.setContentsMargins(12, 9, 12, 8)
        dock_layout.setSpacing(7)
        bl = QHBoxLayout()
        bl.setContentsMargins(0, 0, 0, 0)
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
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.clicked.connect(self._send_text)
        bl.addWidget(self.send_btn)
        self.stop_btn = QPushButton("STOP")
        self.stop_btn.setObjectName("Danger")
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.setToolTip("Stop the current answer and stop speaking")
        self.stop_btn.clicked.connect(self._stop_all)
        bl.addWidget(self.stop_btn)
        self.cam_btn = QPushButton("CAMERA")
        self.cam_btn.setObjectName("HeaderBtn")
        self.cam_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.cam_btn.setCheckable(True)
        self.cam_btn.setToolTip("Toggle webcam")
        self.cam_btn.toggled.connect(self._toggle_camera)
        bl.addWidget(self.cam_btn)
        dock_layout.addLayout(bl)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(6, 0, 6, 0)
        status_row.setSpacing(18)
        self.mic_status = QLabel("● MIC OFF")
        self.cam_status = QLabel("● CAM OFF")
        self.model_status = QLabel("AI · —")
        self.exec_status = QLabel("EXEC · IDLE")
        for label in (self.mic_status, self.cam_status, self.model_status, self.exec_status):
            label.setObjectName("StatusChip")
            label.setStyleSheet("color: #6f8da3;")
            status_row.addWidget(label)
        status_row.addStretch(1)
        self.version_status = QLabel(f"BUILD {__version__}")
        self.version_status.setObjectName("StatusChip")
        self.version_status.setStyleSheet("color: #4f7388;")
        self.version_status.setToolTip("Installed JARVIS build. Updates replace these files in place.")
        status_row.addWidget(self.version_status)
        dock_layout.addLayout(status_row)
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
            self.model_status.setStyleSheet("color: #8fe9ff;")
        else:
            text = "AI · NO PROVIDER READY"
            self.model_status.setStyleSheet("color: #ffb020;")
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
            self.exec_status.setStyleSheet("color: #37e6a2;")
        else:
            self.exec_status.setText("EXEC · IDLE")
            self.exec_status.setStyleSheet("color: #6f8da3;")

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
            self.mic_status.setStyleSheet("color: #37e6a2;")
            self.mic_btn.blockSignals(True)
            self.mic_btn.setChecked(True)
            self.mic_btn.blockSignals(False)
            self.mic_btn.setProperty("on", True)
        else:
            self.mic_status.setText("● MIC OFF")
            self.mic_status.setStyleSheet("color: #6f8da3;")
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
            self.cam_status.setStyleSheet("color: #37e6a2;")
        else:
            self.cam_status.setText("● CAM OFF")
            self.cam_status.setStyleSheet("color: #6f8da3;")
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

    # =================================================================
    # Self-update
    # =================================================================
    def auto_check_updates(self) -> None:
        """Silent update check at startup. Only the installed Windows build can update itself."""
        if self._update_busy or not is_frozen():
            return
        self._spawn_update_check(manual=False)

    def _manual_check_updates(self) -> None:
        if self._update_busy:
            return
        if not is_frozen():
            self.settings_view.set_update_status(
                f"Installed version {__version__}. This copy runs from source, so it does not update itself. Install the Windows setup to get automatic updates.")
            return
        self.settings_view.set_update_status("Checking GitHub for a new version…")
        self._spawn_update_check(manual=True)

    def _spawn_update_check(self, manual: bool) -> None:
        def work() -> None:
            info = None
            error = None
            for attempt in range(2):
                try:
                    info = check_for_update(__version__)
                    error = None
                    break
                except Exception as exc:
                    error = exc
                    log.info("Update check attempt %s failed: %s", attempt + 1, exc)
                    time.sleep(2)
            if error is not None:
                if manual:
                    self.update_failed.emit(f"Could not check for updates: {error}")
                return
            if info:
                self.update_available.emit(info)
            elif manual:
                self.update_available.emit({"manual": True, "version": ""})
        threading.Thread(target=work, daemon=True, name="jarvis-update-check").start()

    def _on_update_available(self, info: dict) -> None:
        version = str(info.get("version") or "")
        if not version:
            self._update_info = None
            self.settings_view.set_update_status(f"You have the latest version ({__version__}).")
            return
        self._update_info = info
        self.update_btn.setText(f"UPDATE v{version}")
        self.update_btn.setEnabled(True)
        self.update_btn.setVisible(True)
        self.settings_view.set_update_status(
            f"Version {version} is available. Installed version: {__version__}. Press INSTALL UPDATE NOW to download it and restart JARVIS.")
        self.settings_view.set_update_ready(True)
        if self.tray and not self.isVisible():
            self.tray.showMessage("JARVIS update ready", f"Version {version} is available. Open JARVIS and press UPDATE.",
                                  QSystemTrayIcon.MessageIcon.Information, 6000)

    def _start_install(self) -> None:
        if self._update_busy:
            return
        info = self._update_info
        if not info or not info.get("zip_url"):
            self.settings_view.set_update_status(f"You have the latest version ({__version__})." if not info else "This release has no update file yet. Try again in a few minutes.")
            return
        if not is_frozen():
            self.settings_view.set_update_status("Only the installed Windows setup can update itself.")
            return
        version = info["version"]
        self._update_busy = True
        self.update_btn.setEnabled(False)
        self.update_btn.setText("UPDATING…")
        self.settings_view.set_update_ready(False)
        self.settings_view.set_update_status(f"Downloading version {version}… 0%")

        def work() -> None:
            try:
                archive = download_update(info, progress=lambda done, total: self.update_progress.emit(done, total))
                script = apply_update(archive)
                self.update_ready.emit(str(script))
            except Exception as exc:
                log.exception("Update failed")
                self.update_failed.emit(str(exc))
        threading.Thread(target=work, daemon=True, name="jarvis-update-install").start()

    def _on_update_progress(self, done: int, total: int) -> None:
        if not self._update_info:
            return
        percent = int(done * 100 / total) if total else 0
        self.settings_view.set_update_status(f"Downloading version {self._update_info['version']}… {percent}%")

    def _on_update_failed(self, message: str) -> None:
        self._update_busy = False
        if self._update_info:
            self.update_btn.setText(f"UPDATE v{self._update_info['version']}")
        self.update_btn.setEnabled(True)
        self.settings_view.set_update_status(f"Update failed: {message}")
        self.settings_view.set_update_ready(bool(self._update_info))

    def _on_update_ready(self, _script: str) -> None:
        self._update_busy = False
        version = self._update_info["version"] if self._update_info else "new"
        self.update_btn.setText("RESTARTING…")
        self.settings_view.set_update_status(f"Update ready. JARVIS is restarting as version {version}…")
        QTimer.singleShot(900, self.close)
