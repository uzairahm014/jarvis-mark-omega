"""Plugin manager interface with isolated execution and logs."""
from __future__ import annotations

import json
import os
import subprocess

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMessageBox, QPushButton, QTextBrowser, QVBoxLayout, QWidget)

from ..widgets import HudFrame


class PluginsView(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        left = HudFrame()
        left.setObjectName("Panel")
        left.setMinimumWidth(290)
        left.setMaximumWidth(360)
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)
        title = QLabel("PLUGIN MARKETPLACE")
        title.setObjectName("SectionLabel")
        ll.addWidget(title)
        note = QLabel("Plugins run in an isolated process. Declared permissions are checked before every run. Example plugins are installed on first start.")
        note.setObjectName("Dim")
        note.setWordWrap(True)
        note.setStyleSheet("font-size: 10px;")
        ll.addWidget(note)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._show_selected)
        ll.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.enable_btn = QPushButton("ENABLE / DISABLE")
        self.enable_btn.clicked.connect(self._toggle)
        self.uninstall_btn = QPushButton("UNINSTALL")
        self.uninstall_btn.setObjectName("Danger")
        self.uninstall_btn.clicked.connect(self._uninstall)
        row.addWidget(self.enable_btn)
        row.addWidget(self.uninstall_btn)
        ll.addLayout(row)
        row2 = QHBoxLayout()
        install_btn = QPushButton("INSTALL FROM FOLDER…")
        install_btn.clicked.connect(self._install)
        refresh_btn = QPushButton("REFRESH")
        refresh_btn.clicked.connect(self.refresh)
        row2.addWidget(install_btn)
        row2.addWidget(refresh_btn)
        ll.addLayout(row2)
        open_btn = QPushButton("OPEN PLUGINS FOLDER")
        open_btn.clicked.connect(lambda: os.startfile(str(self.ctx.plugins.plugins_dir)) if hasattr(os, "startfile") else None)
        ll.addWidget(open_btn)
        layout.addWidget(left, 2)

        right = HudFrame()
        right.setObjectName("Panel")
        rl = QVBoxLayout(right)
        rl.setContentsMargins(14, 12, 14, 12)
        rl.setSpacing(8)
        self.title = QLabel("PLUGIN DETAILS")
        self.title.setObjectName("SectionLabel")
        rl.addWidget(self.title)
        self.detail = QTextBrowser()
        self.detail.setMinimumHeight(150)
        rl.addWidget(self.detail, 1)
        rl.addWidget(self._label("RUN PLUGIN WITH ARGUMENTS (JSON)"))
        self.args = QLineEdit("{}")
        rl.addWidget(self.args)
        self.run_btn = QPushButton("RUN PLUGIN")
        self.run_btn.setObjectName("Primary")
        self.run_btn.clicked.connect(self._run)
        rl.addWidget(self.run_btn)
        self.result = QTextBrowser()
        self.result.setMaximumHeight(120)
        self.result.setHtml("<div style='color:#7fa3ba;font-size:11.5px;padding:2px 4px'>The plugin result appears here after you press RUN PLUGIN.</div>")
        rl.addWidget(self.result)
        rl.addWidget(self._label("PLUGIN LOGS"))
        self.logs = QTextBrowser()
        rl.addWidget(self.logs, 1)
        layout.addWidget(right, 3)
        self.current: dict | None = None
        self.refresh()

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        return label

    def refresh(self) -> None:
        current_name = self.current["name"] if self.current else None
        self.list.blockSignals(True)
        self.list.clear()
        self.plugins = self.ctx.plugins.list()
        for plugin in self.plugins:
            mark = "●" if plugin["enabled"] else "○"
            item = QListWidgetItem(f"{mark} {plugin['name']}  v{plugin['version']}")
            item.setData(Qt.ItemDataRole.UserRole, plugin["name"])
            self.list.addItem(item)
            if plugin["name"] == current_name:
                self.list.setCurrentItem(item)
        self.list.blockSignals(False)
        if not self.plugins:
            self._set_empty_detail("NO PLUGINS INSTALLED", "Install a plugin folder that contains a manifest.json, or press REFRESH.")
        elif self.list.currentItem() is None:
            self.list.setCurrentRow(0)
        else:
            self._show_selected()
        self._load_logs()

    def _set_empty_detail(self, title: str, body: str) -> None:
        self.title.setText("PLUGIN DETAILS")
        self.detail.setHtml(
            f"<div style='padding:22px 18px'>"
            f"<div style='color:#8fe9ff;font-size:12px;font-weight:700;letter-spacing:2px'>{title}</div>"
            f"<div style='color:#8aa7bd;font-size:12px;margin-top:8px;line-height:1.5'>{body}</div></div>")

    def _name(self) -> str | None:
        item = self.list.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else None

    def _show_selected(self, *_args) -> None:
        name = self._name()
        plugin = self.ctx.plugins.get(name) if name else None
        self.current = plugin
        if not plugin:
            self._set_empty_detail("NO PLUGIN SELECTED", "Pick a plugin on the left to see its permissions, config and logs.")
            return
        import html
        self.title.setText(f"PLUGIN · {plugin['name'].upper()}")
        perms = ", ".join(plugin["permissions"]) or "none"
        config = html.escape(json.dumps(plugin.get("config", {}), indent=2))
        result = (f"<div style='color:#bfeaff'>{html.escape(plugin['description'])}</div>"
                  f"<div style='color:#6f8da3;font-size:11px;margin-top:8px'>Version {html.escape(plugin['version'])} · "
                  f"{'enabled' if plugin['enabled'] else 'disabled'} · entry {html.escape(plugin.get('entry', 'plugin.py'))}</div>"
                  f"<div style='margin-top:8px'><span style='color:#8fe9ff'>Permissions:</span> {html.escape(perms)}</div>"
                  f"<pre style='color:#8fe9ff;font-family:Consolas,monospace;font-size:11px;background:rgba(0,20,32,0.5);padding:8px;border-left:2px solid rgba(56,217,255,0.5);border-radius:0px'>{config}</pre>")
        if plugin["permissions"] and not plugin["permissions_ok"]:
            result += "<div style='color:#ff8a92'>This plugin requests unknown permissions and will be blocked.</div>"
        self.detail.setHtml(result)
        self._load_logs()

    def _load_logs(self) -> None:
        name = self._name()
        logs = self.ctx.plugins.logs(name, 30) if name else []
        import html
        import time
        self.logs.setHtml("".join(
            f"<div style='font-size:11px;color:{'#ff8a92' if log['level'] == 'error' else '#a9c6da'}'>{time.strftime('%H:%M:%S', time.localtime(log['created_at']))} — {html.escape(log['message'])}</div>"
            for log in logs) or "<div style='color:#6f8da3;font-size:11px'>No logs yet.</div>")

    def _toggle(self) -> None:
        name = self._name()
        plugin = self.ctx.plugins.get(name) if name else None
        if plugin:
            self.ctx.plugins.set_enabled(plugin["name"], not plugin["enabled"])
            self.refresh()
            self._show_selected()

    def _uninstall(self) -> None:
        name = self._name()
        if not name:
            return
        if QMessageBox.question(self, "Uninstall plugin", f"Remove plugin '{name}'?") != QMessageBox.StandardButton.Yes:
            return
        result = self.ctx.plugins.uninstall(name)
        self.result.setHtml(f"<div style='color:#bfeaff'>{result.get('message', '')}</div>")
        self.current = None
        self.refresh()

    def _install(self) -> None:
        folder = QFileDialog.getExistingDirectory(self, "Choose a plugin folder (contains manifest.json)")
        if not folder:
            return
        result = self.ctx.plugins.install(folder)
        self.result.setHtml(f"<div style='color:{'#37e6a2' if result.get('ok') else '#ff8a92'}'>{result.get('message', '')}</div>")
        self.refresh()

    def _run(self) -> None:
        name = self._name()
        if not name:
            self.result.setHtml("<div style='color:#ff8a92'>Select a plugin first.</div>")
            return
        try:
            args = json.loads(self.args.text() or "{}")
        except Exception as exc:
            self.result.setHtml(f"<div style='color:#ff8a92'>Arguments must be valid JSON: {exc}</div>")
            return
        result = self.ctx.plugins.run(name, args)
        import html
        self.result.setHtml(f"<pre style='white-space:pre-wrap;color:{'#bfeaff' if result.get('ok') else '#ff8a92'};font-size:12px'>{html.escape(result.get('message', ''))}</pre>")
        self._load_logs()
