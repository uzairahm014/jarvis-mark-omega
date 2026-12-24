"""Memory manager: view, add, edit, delete, search, import and export."""
from __future__ import annotations

import json
import time

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from ...memory.long_term import CATEGORIES
from ..widgets import HudFrame


class MemoryView(QWidget):
    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.items: list[dict] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)

        top = HudFrame()
        top.setObjectName("Panel")
        tl = QHBoxLayout(top)
        tl.setContentsMargins(12, 10, 12, 10)
        title = QLabel("SEARCH & FILTER")
        title.setObjectName("SectionLabel")
        tl.addWidget(title)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Semantic search…")
        self.search.textChanged.connect(self.refresh)
        tl.addWidget(self.search, 1)
        self.filter = QComboBox()
        self.filter.addItem("All categories", "")
        for cat in CATEGORIES:
            self.filter.addItem(cat, cat)
        self.filter.currentIndexChanged.connect(self.refresh)
        tl.addWidget(self.filter)
        layout.addWidget(top)

        body = QHBoxLayout()
        body.setSpacing(10)
        left = HudFrame()
        left.setObjectName("Panel")
        ll = QVBoxLayout(left)
        ll.setContentsMargins(12, 12, 12, 12)
        ll.setSpacing(8)
        ll.addWidget(self._label("STORED MEMORIES"))
        self.empty_hint = QLabel("No memories yet. Add one with the form on the right, or just tell JARVIS: “Remember that…”")
        self.empty_hint.setObjectName("Dim")
        self.empty_hint.setWordWrap(True)
        self.empty_hint.setStyleSheet("font-size: 11px; padding: 4px 2px;")
        ll.addWidget(self.empty_hint)
        self.list = QListWidget()
        self.list.currentItemChanged.connect(self._on_select)
        ll.addWidget(self.list, 1)
        row = QHBoxLayout()
        export_btn = QPushButton("EXPORT JSON")
        export_btn.clicked.connect(self._export)
        import_btn = QPushButton("IMPORT JSON")
        import_btn.clicked.connect(self._import)
        row.addWidget(export_btn)
        row.addWidget(import_btn)
        ll.addLayout(row)
        body.addWidget(left, 3)

        right = HudFrame()
        right.setObjectName("Panel")
        right.setMinimumWidth(300)
        right.setMaximumWidth(380)
        rl = QVBoxLayout(right)
        rl.setContentsMargins(12, 12, 12, 12)
        rl.setSpacing(8)
        rl.addWidget(self._label("EDIT MEMORY"))
        self.id_label = QLabel("New memory")
        self.id_label.setObjectName("Dim")
        rl.addWidget(self.id_label)
        self.category = QComboBox()
        for cat in CATEGORIES:
            self.category.addItem(cat)
        rl.addWidget(self._label("CATEGORY"))
        rl.addWidget(self.category)
        rl.addWidget(self._label("IMPORTANCE (1–5)"))
        self.importance = QSpinBox()
        self.importance.setRange(1, 5)
        self.importance.setValue(3)
        rl.addWidget(self.importance)
        rl.addWidget(self._label("CONTENT"))
        self.content = QPlainTextEdit()
        self.content.setPlaceholderText("What should JARVIS remember?")
        self.content.setMaximumHeight(140)
        rl.addWidget(self.content)
        save_btn = QPushButton("SAVE MEMORY")
        save_btn.setObjectName("Primary")
        save_btn.clicked.connect(self._save)
        rl.addWidget(save_btn)
        self.delete_btn = QPushButton("DELETE MEMORY")
        self.delete_btn.setObjectName("Danger")
        self.delete_btn.clicked.connect(self._delete)
        self.delete_btn.setEnabled(False)
        rl.addWidget(self.delete_btn)
        new_btn = QPushButton("NEW (CLEAR FORM)")
        new_btn.clicked.connect(self._clear_form)
        rl.addWidget(new_btn)
        self.count_label = QLabel("")
        self.count_label.setObjectName("Dim")
        rl.addWidget(self.count_label)
        rl.addStretch(1)
        body.addWidget(right, 1)
        layout.addLayout(body, 1)
        self.current_id: int | None = None
        self.refresh()

    @staticmethod
    def _label(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("SectionLabel")
        return label

    def refresh(self) -> None:
        query = self.search.text().strip()
        category = self.filter.currentData() or None
        if query:
            self.items = self.ctx.memory.search(query, limit=60)
        else:
            self.items = self.ctx.memory.list(category)
        if query and category:
            self.items = [m for m in self.items if m["category"] == category]
        self.list.blockSignals(True)
        self.list.clear()
        for item in self.items:
            score = f"  ·  match {int(item['score'] * 100)}%" if item.get("score") else ""
            entry = QListWidgetItem(f"[{item['category']}] {item['content'][:110]}{score}")
            entry.setData(Qt.ItemDataRole.UserRole, item["id"])
            self.list.addItem(entry)
        self.list.blockSignals(False)
        self.empty_hint.setVisible(not self.items)
        self.count_label.setText(f"{self.ctx.memory.count()} memories stored locally in SQLite.")

    def _on_select(self, current, _prev=None) -> None:
        if current is None:
            return
        memory_id = current.data(Qt.ItemDataRole.UserRole)
        item = next((m for m in self.items if m["id"] == memory_id), None)
        if not item:
            return
        self.current_id = item["id"]
        self.id_label.setText(f"Editing memory #{item['id']}")
        self.category.setCurrentText(item["category"])
        self.importance.setValue(int(item["importance"]))
        self.content.setPlainText(item["content"])
        self.delete_btn.setEnabled(True)

    def _clear_form(self) -> None:
        self.current_id = None
        self.id_label.setText("New memory")
        self.content.clear()
        self.importance.setValue(3)
        self.delete_btn.setEnabled(False)
        self.list.clearSelection()

    def _save(self) -> None:
        text = self.content.toPlainText().strip()
        if not text:
            self.id_label.setText("Content cannot be empty.")
            return
        if self.current_id is None:
            self.current_id = self.ctx.memory.save(text, self.category.currentText(), self.importance.value())
            self.id_label.setText(f"Saved as memory #{self.current_id}")
        else:
            self.ctx.memory.update(self.current_id, text, self.category.currentText(), self.importance.value())
            self.id_label.setText(f"Updated memory #{self.current_id}")
        self.delete_btn.setEnabled(True)
        self.refresh()

    def _delete(self) -> None:
        if self.current_id is None:
            return
        answer = QMessageBox.question(self, "Delete memory", "Delete this memory permanently?")
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.ctx.memory.delete(self.current_id)
        self._clear_form()
        self.refresh()

    def _export(self) -> None:
        path, _ = QFileDialog.getSaveFileName(self, "Export memories", f"jarvis_memories_{time.strftime('%Y%m%d')}.json", "JSON (*.json)")
        if not path:
            return
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(self.ctx.memory.export(), handle, indent=2)
        self.count_label.setText(f"Exported to {path}")

    def _import(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Import memories", "", "JSON (*.json)")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as handle:
                payload = json.load(handle)
            added = self.ctx.memory.import_data(payload, merge=True)
            self.count_label.setText(f"Imported {added} memories.")
            self.refresh()
        except Exception as exc:
            QMessageBox.warning(self, "Import failed", str(exc))
