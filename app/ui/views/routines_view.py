"""Visual routine builder, scheduler control and reminders."""
from __future__ import annotations

import datetime
import json
import threading

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QDoubleSpinBox, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from ...automation.routines import ACTION_TOOLS, TRIGGER_TYPES

ACTION_EXAMPLE = json.dumps([
    {"tool": "speak", "args": {"text": "Good morning, sir. Your systems are online."}},
    {"tool": "notify", "args": {"title": "JARVIS", "message": "Morning briefing is ready."}},
    {"tool": "open_url", "args": {"url": "https://news.ycombinator.com"}},
], indent=2)


class RoutinesView(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        left = QFrame()
        left.setObjectName("Panel")
        left.setMinimumWidth(320)
        left.setMaximumWidth(420)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)
        ll.addWidget(self._label("ROUTINES"))
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._selection_changed)
        ll.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.toggle_btn = QPushButton("ENABLE / DISABLE")
        self.toggle_btn.clicked.connect(self._toggle)
        self.run_btn = QPushButton("RUN NOW")
        self.run_btn.clicked.connect(self._run_now)
        self.delete_btn = QPushButton("DELETE")
        self.delete_btn.setObjectName("Danger")
        self.delete_btn.clicked.connect(self._delete)
        for btn in (self.toggle_btn, self.run_btn, self.delete_btn):
            btn.setEnabled(False)
            row.addWidget(btn)
        ll.addLayout(row)

        ll.addWidget(self._label("REMINDERS"))
        self.reminder_list = QListWidget()
        self.reminder_list.setMaximumHeight(130)
        ll.addWidget(self.reminder_list)
        rem_row = QHBoxLayout()
        self.reminder_text = QLineEdit()
        self.reminder_text.setPlaceholderText("Remind me to…")
        rem_row.addWidget(self.reminder_text, 1)
        self.reminder_minutes = QSpinBox()
        self.reminder_minutes.setRange(1, 10080)
        self.reminder_minutes.setValue(30)
        self.reminder_minutes.setSuffix(" min")
        rem_row.addWidget(self.reminder_minutes)
        add_rem = QPushButton("ADD")
        add_rem.clicked.connect(self._add_reminder)
        rem_row.addWidget(add_rem)
        ll.addLayout(rem_row)
        layout.addWidget(left, 2)

        right = QFrame()
        right.setObjectName("Panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(14, 12, 14, 12)
        rl.setSpacing(7)
        rl.addWidget(self._label("BUILD A NEW ROUTINE"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("Routine name (e.g. Morning briefing)")
        rl.addWidget(self.name)

        rl.addWidget(self._label("TRIGGER"))
        self.trigger_type = QComboBox()
        for key, text in TRIGGER_TYPES.items():
            self.trigger_type.addItem(text, key)
        self.trigger_type.currentIndexChanged.connect(self._sync_fields)
        rl.addWidget(self.trigger_type)

        grid1 = QHBoxLayout()
        self.time_edit = QLineEdit("08:00")
        self.time_edit.setPlaceholderText("HH:MM")
        self.at_edit = QLineEdit((datetime.datetime.now() + datetime.timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"))
        self.minutes_spin = QSpinBox()
        self.minutes_spin.setRange(1, 10080)
        self.minutes_spin.setValue(60)
        self.minutes_spin.setSuffix(" min")
        grid1.addWidget(QLabel("Daily time"))
        grid1.addWidget(self.time_edit)
        grid1.addWidget(QLabel("Once at"))
        grid1.addWidget(self.at_edit)
        grid1.addWidget(QLabel("Every"))
        grid1.addWidget(self.minutes_spin)
        rl.addLayout(grid1)

        grid2 = QHBoxLayout()
        self.process_edit = QLineEdit("chrome")
        self.process_edit.setPlaceholderText("chrome / notepad / discord")
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("Folder path to watch")
        self.metric_combo = QComboBox()
        self.metric_combo.addItems(["cpu", "ram", "temp"])
        self.above_spin = QDoubleSpinBox()
        self.above_spin.setRange(1, 100)
        self.above_spin.setValue(90)
        self.above_spin.setSuffix(" %")
        grid2.addWidget(QLabel("App process"))
        grid2.addWidget(self.process_edit)
        grid2.addWidget(QLabel("Folder"))
        grid2.addWidget(self.path_edit, 1)
        grid2.addWidget(QLabel("System"))
        grid2.addWidget(self.metric_combo)
        grid2.addWidget(QLabel("above"))
        grid2.addWidget(self.above_spin)
        rl.addLayout(grid2)

        rl.addWidget(self._label("ACTIONS (JSON list — tools: " + ", ".join(ACTION_TOOLS) + ")"))
        self.actions_edit = QPlainTextEdit()
        self.actions_edit.setPlainText(ACTION_EXAMPLE)
        self.actions_edit.setMinimumHeight(140)
        rl.addWidget(self.actions_edit, 1)
        self.error_label = QLabel("")
        self.error_label.setStyleSheet("color:#ff8a92;")
        self.error_label.setWordWrap(True)
        rl.addWidget(self.error_label)
        create_btn = QPushButton("CREATE ROUTINE")
        create_btn.setObjectName("Primary")
        create_btn.clicked.connect(self._create)
        rl.addWidget(create_btn)
        layout.addWidget(right, 3)
        self._sync_fields()
        self.refresh()

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        return label

    def _sync_fields(self) -> None:
        kind = self.trigger_type.currentData()
        self.time_edit.setEnabled(kind == "daily")
        self.at_edit.setEnabled(kind == "once")
        self.minutes_spin.setEnabled(kind == "interval")
        self.process_edit.setEnabled(kind == "app")
        self.path_edit.setEnabled(kind == "folder")
        self.metric_combo.setEnabled(kind == "system")
        self.above_spin.setEnabled(kind == "system")

    def refresh(self) -> None:
        current = self.list.currentItem().data(Qt.ItemDataRole.UserRole) if self.list.currentItem() else None
        self.list.blockSignals(True)
        self.list.clear()
        for routine in self.ctx.routines.list():
            mark = "●" if routine["enabled"] else "○"
            item = QListWidgetItem(f"{mark} #{routine['id']}  {self.ctx.routines.describe(routine)}")
            item.setData(Qt.ItemDataRole.UserRole, routine["id"])
            self.list.addItem(item)
            if routine["id"] == current:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        has_selection = self.list.currentItem() is not None
        for btn in (self.toggle_btn, self.run_btn, self.delete_btn):
            btn.setEnabled(has_selection)
        self.reminder_list.clear()
        for reminder in self.ctx.routines.reminders():
            due = datetime.datetime.fromtimestamp(reminder["due_at"]).strftime("%Y-%m-%d %H:%M")
            self.reminder_list.addItem(f"#{reminder['id']}  {due} — {reminder['text']}")

    def _selection_changed(self, *_args) -> None:
        has_selection = self.list.currentItem() is not None
        for btn in (self.toggle_btn, self.run_btn, self.delete_btn):
            btn.setEnabled(has_selection)

    def _current_id(self) -> int | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _create(self) -> None:
        self.error_label.setText("")
        kind = self.trigger_type.currentData()
        trigger: dict = {"type": kind}
        if kind == "daily":
            trigger["time"] = self.time_edit.text().strip()
            try:
                hour, minute = trigger["time"].split(":")
                int(hour); int(minute)
            except Exception:
                self.error_label.setText("Daily time must be HH:MM, e.g. 08:00.")
                return
        elif kind == "once":
            trigger["at"] = self.at_edit.text().strip()
            try:
                datetime.datetime.fromisoformat(trigger["at"])
            except Exception:
                self.error_label.setText("One-time trigger must be an ISO date-time, e.g. 2026-12-31T18:00.")
                return
        elif kind == "interval":
            trigger["minutes"] = self.minutes_spin.value()
        elif kind == "app":
            trigger["process"] = self.process_edit.text().strip()
            if not trigger["process"]:
                self.error_label.setText("Give an application process name, e.g. chrome.")
                return
        elif kind == "folder":
            trigger["path"] = self.path_edit.text().strip()
            if not trigger["path"]:
                self.error_label.setText("Give a folder path to watch.")
                return
        elif kind == "system":
            trigger["metric"] = self.metric_combo.currentText()
            trigger["above"] = self.above_spin.value()
        try:
            actions = json.loads(self.actions_edit.toPlainText())
            if not isinstance(actions, list):
                raise ValueError("Actions must be a JSON list.")
        except Exception as exc:
            self.error_label.setText(f"Actions JSON is invalid: {exc}")
            return
        try:
            routine_id = self.ctx.routines.add(self.name.text() or f"Routine {kind}", trigger, actions)
        except Exception as exc:
            self.error_label.setText(str(exc))
            return
        self.name.clear()
        self.refresh()
        self.error_label.setStyleSheet("color:#37e6a2;")
        self.error_label.setText(f"Routine #{routine_id} created and active.")
        from PySide6.QtCore import QTimer
        QTimer.singleShot(3000, lambda: self.error_label.setStyleSheet("color:#ff8a92;"))

    def _toggle(self) -> None:
        routine_id = self._current_id()
        routine = self.ctx.routines.get(routine_id) if routine_id else None
        if routine:
            self.ctx.routines.toggle(routine_id, not routine["enabled"])
            self.refresh()

    def _run_now(self) -> None:
        routine_id = self._current_id()
        routine = self.ctx.routines.get(routine_id) if routine_id else None
        if routine:
            threading.Thread(target=self.ctx.routines._run_routine, args=(routine,), daemon=True).start()
            self.error_label.setStyleSheet("color:#37e6a2;")
            self.error_label.setText(f"Running '{routine['name']}' now…")

    def _delete(self) -> None:
        routine_id = self._current_id()
        if routine_id is None:
            return
        if QMessageBox.question(self, "Delete routine", "Delete this routine?") != QMessageBox.StandardButton.Yes:
            return
        self.ctx.routines.delete(routine_id)
        self.refresh()

    def _add_reminder(self) -> None:
        text = self.reminder_text.text().strip()
        if not text:
            return
        due = datetime.datetime.now() + datetime.timedelta(minutes=self.reminder_minutes.value())
        self.ctx.routines.add_reminder(text, due.timestamp())
        self.reminder_text.clear()
        self.refresh()
