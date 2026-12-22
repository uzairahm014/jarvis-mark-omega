"""Persistent memory and conversation storage."""
from __future__ import annotations

import json
import time
from typing import Any

from .semantic_search import rank

CATEGORIES = ["general", "preference", "project", "person", "file", "instruction", "routine", "workflow", "task"]


class MemoryStore:
    def __init__(self, db):
        self.db = db

    # -- memories ----------------------------------------------------
    def save(self, content: str, category: str = "general", importance: int = 3, source: str = "user") -> int:
        content = content.strip()
        if not content:
            raise ValueError("Memory content cannot be empty.")
        if category not in CATEGORIES:
            category = "general"
        now = time.time()
        cur = self.db.execute(
            "INSERT INTO memories(category, content, importance, source, created_at, updated_at) VALUES(?,?,?,?,?,?)",
            (category, content, max(1, min(5, int(importance))), source, now, now),
        )
        return int(cur.lastrowid)

    def update(self, memory_id: int, content: str | None = None, category: str | None = None, importance: int | None = None) -> bool:
        existing = self.db.query_one("SELECT * FROM memories WHERE id=?", (memory_id,))
        if not existing:
            return False
        self.db.execute(
            "UPDATE memories SET content=?, category=?, importance=?, updated_at=? WHERE id=?",
            (content if content is not None else existing["content"],
             category if category in CATEGORIES else existing["category"],
             int(importance) if importance is not None else existing["importance"],
             time.time(), memory_id),
        )
        return True

    def delete(self, memory_id: int) -> bool:
        cur = self.db.execute("DELETE FROM memories WHERE id=?", (memory_id,))
        return cur.rowcount > 0

    def list(self, category: str | None = None, limit: int = 500) -> list[dict]:
        if category:
            return self.db.query("SELECT * FROM memories WHERE category=? ORDER BY updated_at DESC LIMIT ?", (category, limit))
        return self.db.query("SELECT * FROM memories ORDER BY updated_at DESC LIMIT ?", (limit,))

    def count(self) -> int:
        row = self.db.query_one("SELECT COUNT(*) AS n FROM memories")
        return int(row["n"]) if row else 0

    def search(self, query: str, limit: int = 8) -> list[dict]:
        items = self.list(limit=2000)
        ranked = rank(query, items, "content", threshold=0.1, limit=limit)
        out: list[dict] = []
        for item, score in ranked:
            enriched = dict(item)
            enriched["score"] = round(score, 3)
            out.append(enriched)
        return out

    def relevant(self, query: str, limit: int = 8) -> list[dict]:
        """Memories for the model context: semantic hits plus pinned high-importance notes."""
        hits = self.search(query, limit=limit)
        seen = {h["id"] for h in hits}
        for item in self.db.query("SELECT * FROM memories WHERE importance>=5 ORDER BY updated_at DESC LIMIT 5"):
            if item["id"] not in seen and len(hits) < limit + 3:
                hits.append(item)
                seen.add(item["id"])
        return hits

    def export(self) -> dict[str, Any]:
        return {"exported_at": time.time(), "memories": self.list(limit=100000)}

    def import_data(self, payload: dict[str, Any] | list, merge: bool = True) -> int:
        items = payload.get("memories", []) if isinstance(payload, dict) else payload
        if not merge:
            self.db.execute("DELETE FROM memories")
        added = 0
        for item in items:
            if isinstance(item, dict) and item.get("content"):
                self.save(item["content"], item.get("category", "general"), item.get("importance", 3), item.get("source", "import"))
                added += 1
        return added

    # -- conversations -----------------------------------------------
    def create_conversation(self, title: str = "New conversation") -> int:
        now = time.time()
        cur = self.db.execute("INSERT INTO conversations(title, created_at, updated_at) VALUES(?,?,?)", (title, now, now))
        return int(cur.lastrowid)

    def conversations(self, limit: int = 100) -> list[dict]:
        return self.db.query("SELECT * FROM conversations ORDER BY updated_at DESC LIMIT ?", (limit,))

    def rename_conversation(self, conversation_id: int, title: str) -> None:
        self.db.execute("UPDATE conversations SET title=?, updated_at=? WHERE id=?", (title[:120], time.time(), conversation_id))

    def delete_conversation(self, conversation_id: int) -> None:
        self.db.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))

    def add_message(self, conversation_id: int, role: str, content: str, meta: dict | None = None) -> int:
        now = time.time()
        cur = self.db.execute(
            "INSERT INTO messages(conversation_id, role, content, meta, created_at) VALUES(?,?,?,?,?)",
            (conversation_id, role, content, json.dumps(meta or {}), now),
        )
        self.db.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now, conversation_id))
        return int(cur.lastrowid)

    def messages(self, conversation_id: int, limit: int = 200) -> list[dict]:
        rows = self.db.query(
            "SELECT * FROM (SELECT * FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?) ORDER BY id ASC",
            (conversation_id, limit),
        )
        for row in rows:
            try:
                row["meta"] = json.loads(row["meta"] or "{}")
            except Exception:
                row["meta"] = {}
        return rows

    def search_conversations(self, query: str, limit: int = 20) -> list[dict]:
        like = f"%{query}%"
        return self.db.query(
            "SELECT m.id, m.conversation_id, m.role, m.content, m.created_at, c.title FROM messages m"
            " JOIN conversations c ON c.id=m.conversation_id WHERE m.content LIKE ? ORDER BY m.id DESC LIMIT ?",
            (like, limit),
        )

    def export_conversation(self, conversation_id: int, fmt: str = "markdown") -> str:
        conv = self.db.query_one("SELECT * FROM conversations WHERE id=?", (conversation_id,))
        if not conv:
            raise ValueError("Conversation not found")
        msgs = self.messages(conversation_id, limit=10000)
        if fmt == "json":
            return json.dumps({"conversation": conv, "messages": msgs}, indent=2, default=str)
        lines = [f"# {conv['title']}", ""]
        for m in msgs:
            speaker = {"user": "User", "assistant": "JARVIS", "system": "System"}.get(m["role"], m["role"])
            lines.append(f"**{speaker}:** {m['content']}")
            lines.append("")
        return "\n".join(lines)
