"""Background task command centre."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPushButton, QTextBrowser, QVBoxLayout, QWidget)

from ...core.events import STATE_CHANGED, bus
from ..widgets import HudFrame


class TasksView(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.selected_id: str | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        top = HudFrame()
        top.setObjectName("Panel")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(12, 10, 12, 10)
        title = QLabel("TASK COMMAND CENTRE")
        title.setObjectName("SectionLabel")
        tl.addWidget(title)
        self.input = QLineEdit()
        self.input.setPlaceholderText("Describe a complex job for JARVIS (it runs in the background)…")
        self.input.returnPressed.connect(self._create)
        tl.addWidget(self.input, 1)
        create_btn = QPushButton("START TASK")
        create_btn.setObjectName("Primary")
        create_btn.clicked.connect(self._create)
        tl.addWidget(create_btn)
        refresh_btn = QPushButton("REFRESH")
        refresh_btn.clicked.connect(self.refresh)
        tl.addWidget(refresh_btn)
        layout.addWidget(top)

        body = QHBoxLayout()
        body.setSpacing(10)
        left = HudFrame()
        left.setObjectName("Panel")
        left.setMinimumWidth(270)
        left.setMaximumWidth(330)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 10, 10, 10)
        ll.addWidget(self._label("TASKS"))
        self.empty_hint = QLabel("No tasks yet. Describe a job above and press START TASK.")
        self.empty_hint.setObjectName("Dim")
        self.empty_hint.setWordWrap(True)
        self.empty_hint.setStyleSheet("font-size: 11px; padding: 4px 2px;")
        ll.addWidget(self.empty_hint)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._on_select)
        ll.addWidget(self.list, 1)
        body.addWidget(left)

        right = HudFrame()
        right.setObjectName("Panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 10, 12, 10)
        self.buttons_row = QHBoxLayout()
        for text, method, obj in (("PAUSE", self.pause_task, "PAUSE"), ("RESUME", self.resume_task, "RESUME"),
                                   ("CANCEL", self.cancel_task, "CANCEL"), ("DELETE", self.delete_task, "DELETE")):
            btn = QPushButton(text)
            if obj in ("CANCEL", "DELETE"):
                btn.setObjectName("Danger")
            btn.setEnabled(False)
            btn.clicked.connect(method)
            self.buttons_row.addWidget(btn)
            setattr(self, f"btn_{obj.lower()}", btn)
        self.buttons_row.addStretch(1)
        rl.addLayout(self.buttons_row)
        self.detail = QTextBrowser()
        self.detail.setOpenExternalLinks(True)
        self.detail.setHtml(self._placeholder("NO TASK SELECTED", "Select a task to see its plan, progress and logs.",
                                               "Example: “Research the latest graphics cards, compare prices, prepare a report and save it to my documents.”"))
        rl.addWidget(self.detail, 1)
        body.addWidget(right, 1)
        layout.addLayout(body, 1)
        self.refresh()

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        return label

    @staticmethod
    def _placeholder(title: str, body: str, hint: str = "") -> str:
        html = [f"<div style='padding:26px 22px'>",
                f"<div style='color:#8fe9ff;font-size:12px;font-weight:700;letter-spacing:2px'>{title}</div>",
                f"<div style='color:#9dbacd;font-size:12.5px;margin-top:8px;line-height:1.5'>{body}</div>"]
        if hint:
            html.append(f"<div style='color:#8fb3c9;font-size:11.5px;margin-top:12px;padding:10px 12px;background:rgba(4,14,24,0.7);border-left:2px solid rgba(56,217,255,0.55);border-radius:0px'>{hint}</div>")
        html.append("</div>")
        return "".join(html)

    # -- actions -----------------------------------------------------
    def _create(self) -> None:
        objective = self.input.text().strip()
        if not objective:
            return
        self.input.clear()
        try:
            task = self.ctx.agent.create_task(objective)
            self.selected_id = task["id"]
            bus.emit(STATE_CHANGED, "executing")
            self.refresh()
        except Exception as exc:
            self.detail.setHtml(f"<div style='color:#ff8a92'>Could not start the task: {exc}</div>")

    def refresh(self, *_args) -> None:
        tasks = self.ctx.agent.list_tasks()
        self.list.blockSignals(True)
        self.list.clear()
        for task in tasks:
            icon = {"running": "▶", "paused": "⏸", "completed": "✓", "failed": "✕", "cancelled": "⊘", "pending": "…"}.get(task["status"], "•")
            text = f"{icon}  {task['title']}  [{task['status']}]  {task['progress']:.0f}%"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, task["id"])
            self.list.addItem(item)
            if task["id"] == self.selected_id:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        self.empty_hint.setVisible(not tasks)
        if not tasks:
            self.selected_id = None
            self.detail.setHtml(self._placeholder("NO TASKS YET", "Describe a complex job above and press START TASK.",
                                                   "JARVIS builds a plan, runs the steps in the background and writes the result here."))
        elif self.selected_id is None:
            self.selected_id = tasks[0]["id"]
            self.list.setCurrentRow(0)
        self._show_task(self.ctx.agent.get_task(self.selected_id) if self.selected_id else None)

    def _on_select(self, current, _previous=None) -> None:
        if current is None:
            return
        self.selected_id = current.data(Qt.ItemDataRole.UserRole)
        self._show_task(self.ctx.agent.get_task(self.selected_id))

    def _show_task(self, task: dict | None) -> None:
        for name in ("pause", "resume", "cancel", "delete"):
            getattr(self, f"btn_{name}").setEnabled(False)
        if not task:
            self.detail.setHtml(self._placeholder("NO TASK SELECTED", "Select a task to see its plan, progress and logs."))
            return
        status = task["status"]
        self.btn_pause.setEnabled(status in ("running", "pending"))
        self.btn_resume.setEnabled(status == "paused")
        self.btn_cancel.setEnabled(status in ("running", "pending", "paused"))
        self.btn_delete.setEnabled(status not in ("running", "pending"))
        rows = []
        for index, step in enumerate(task["plan"], 1):
            mark = {"done": "✓", "running": "▶", "failed": "✕", "pending": "·"}.get(step.get("status", "pending"), "·")
            color = "#37e6a2" if step.get("status") == "done" else "#ffb020" if step.get("status") == "running" else "#ff4d5a" if step.get("status") == "failed" else "#6f8da3"
            rows.append(f"<div style='margin:3px 0;color:{color}'>{mark} Step {index}: {self._esc(step.get('step', ''))}</div>")
        logs = "".join(
            f"<div style='color:#6f8da3;font-size:11px'>{self._time(entry.get('time', 0))} — {self._esc(entry.get('text', ''))}</div>"
            for entry in task.get("logs", [])[-30:]
        )
        result = self._esc(task.get("result", ""))[:6000]
        error = self._esc(task.get("error", ""))
        html = [
            f"<div style='font-size:16px;font-weight:600;color:#eaf8ff'>{self._esc(task['title'])}</div>",
            f"<div style='color:#6f8da3;font-size:11px;margin:4px 0 10px'>ID {task['id']} · status <b style='color:#8fe9ff'>{status.upper()}</b> · progress {task['progress']:.0f}% ({task['total_steps']} steps)</div>",
            f"<div style='color:#bfeaff;margin-bottom:10px'>{self._esc(task['objective'])}</div>",
        ]
        if error:
            html.append(f"<div style='color:#ff8a92;border:1px solid rgba(255,77,90,0.4);border-radius:0px;padding:8px;margin-bottom:8px'>{error}</div>")
        html.append("<div style='color:#8fe9ff;font-size:11px;letter-spacing:1.5px;margin:8px 0 4px'>PLAN & PROGRESS</div>")
        html.append("".join(rows) or "<div style='color:#6f8da3'>Plan not built yet.</div>")
        if result:
            html.append("<div style='color:#8fe9ff;font-size:11px;letter-spacing:1.5px;margin:10px 0 4px'>RESULT</div>")
            html.append(f"<pre style='white-space:pre-wrap;color:#dcefff;font-family:Consolas,monospace;font-size:11px;background:rgba(0,20,32,0.5);padding:8px;border-left:2px solid rgba(56,217,255,0.5);border-radius:0px'>{result}</pre>")
        if logs:
            html.append("<div style='color:#8fe9ff;font-size:11px;letter-spacing:1.5px;margin:10px 0 4px'>LOG</div>")
            html.append(logs)
        self.detail.setHtml("".join(html))

    @staticmethod
    def _esc(text: str) -> str:
        import html
        return html.escape(str(text))

    @staticmethod
    def _time(value: float) -> str:
        import time
        return time.strftime("%H:%M:%S", time.localtime(value)) if value else "—"

    def pause_task(self) -> None:
        if self.selected_id:
            self._report(self.ctx.agent.pause(self.selected_id))

    def resume_task(self) -> None:
        if self.selected_id:
            self._report(self.ctx.agent.resume(self.selected_id))

    def cancel_task(self) -> None:
        if self.selected_id:
            self._report(self.ctx.agent.cancel(self.selected_id))

    def delete_task(self) -> None:
        if self.selected_id:
            self.ctx.agent.delete(self.selected_id)
            self.selected_id = None
            self.refresh()

    def _report(self, result: dict) -> None:
        if not result.get("ok"):
            self.detail.setHtml(f"<div style='color:#ff8a92;padding:8px'>{result.get('message', '')}</div>")
        self.refresh()
