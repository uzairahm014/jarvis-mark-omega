"""Tests: settings, database, memory and semantic search."""

import time

from app.config.settings import Settings, data_dir
from app.memory.database import Database
from app.memory.long_term import MemoryStore
from app.memory.semantic_search import cosine, rank, vectorize


def test_settings_defaults_and_persistence(tmp_path):
    settings = Settings(home=tmp_path)
    assert settings.get("ai.active_provider") == "openai"
    assert settings.get("voice.wake_word") == "jarvis"
    rules = settings.get("permissions.rules")
    assert rules["files.delete"] == "ask" and rules["screen.capture"] == "allow"
    settings.set("ai.temperature", 0.2)
    settings.set("monitoring.gaming_mode", True)
    reloaded = Settings(home=tmp_path)
    assert reloaded.get("ai.temperature") == 0.2
    assert reloaded.get("monitoring.gaming_mode") is True


def test_settings_secrets_are_separate(tmp_path):
    settings = Settings(home=tmp_path)
    settings.set_api_key("openai", "sk-test-1234567890")
    assert settings.get_api_key("openai") == "sk-test-1234567890"
    assert settings.masked_key("openai") == "sk-t...7890"
    config_text = (tmp_path / "config.json").read_text(encoding="utf-8")
    assert "sk-test-1234567890" not in config_text
    reloaded = Settings(home=tmp_path)
    assert reloaded.get_api_key("openai") == "sk-test-1234567890"
    settings.set_api_key("openai", "")
    assert settings.get_api_key("openai") == ""


def test_data_dir_override(monkeypatch, tmp_path):
    target = tmp_path / "custom"
    monkeypatch.setenv("JARVIS_HOME", str(target))
    assert data_dir() == target
    assert target.exists()


def test_database_and_conversations(tmp_path):
    db = Database(tmp_path / "test.db")
    store = MemoryStore(db)
    cid = store.create_conversation("Test")
    store.add_message(cid, "user", "hello there")
    store.add_message(cid, "assistant", "general kenobi")
    messages = store.messages(cid)
    assert [m["role"] for m in messages] == ["user", "assistant"]
    store.rename_conversation(cid, "Renamed")
    assert store.conversations()[0]["title"] == "Renamed"
    assert store.search_conversations("kenobi")
    store.delete_conversation(cid)
    assert store.messages(cid) == []
    db.close()


def test_memory_crud_and_search(tmp_path):
    db = Database(tmp_path / "mem.db")
    store = MemoryStore(db)
    mid = store.save("My favourite programming language is Python", "preference", 4)
    second = store.save("The Omega project uses PySide6 and SQLite", "project", 3)
    assert store.count() == 2
    hits = store.search("what programming language do I like")
    assert hits and hits[0]["id"] == mid
    assert store.search("PySide6 project database")[0]["id"] == second
    assert store.search("zzzz unknown topic") == []
    assert store.update(mid, content="My favourite language is Python 3", importance=5)
    assert store.list("preference")[0]["content"].endswith("Python 3")
    exported = store.export()
    assert len(exported["memories"]) == 2
    assert store.delete(second) is True
    assert store.delete(second) is False
    assert store.count() == 1
    added = store.import_data(exported, merge=True)
    assert added == 2
    assert store.count() == 3
    store.import_data([], merge=False)
    assert store.count() == 0
    db.close()


def test_semantic_similarity_ranking():
    a = vectorize("downloads folder organisation")
    b = vectorize("organise my downloads folder")
    c = vectorize("weather forecast for tokyo")
    assert cosine(a, b) > cosine(a, c)
    items = [{"content": "User likes reports saved as PDF"}, {"content": "User lives in Karachi"}, {"content": "User prefers PDF documents for reports"}]
    ranked = rank("save PDF reports", items)
    assert len(ranked) >= 1
    assert "PDF" in ranked[0][0]["content"]


def test_memory_relevant_includes_pinned(tmp_path):
    db = Database(tmp_path / "m.db")
    store = MemoryStore(db)
    store.save("Always call me sir in the morning", "preference", 5)
    store.save("Random low importance note", "general", 1)
    relevant = store.relevant("what is the weather", limit=2)
    assert any("sir" in m["content"] for m in relevant)
    db.close()
