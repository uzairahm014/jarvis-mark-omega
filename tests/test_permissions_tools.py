"""Tests: permission enforcement, computer-control tools, monitoring, file operations."""

import os
import zipfile

import pytest

from app.computer import files as files_mod
from app.core.permissions import PermissionDenied


def test_permission_modes(ctx):
    perms = ctx.permissions
    perms.set_rule("files.delete", "allow")
    assert perms.check("files.delete", "delete test file", "x") is True
    perms.set_rule("files.delete", "deny")
    with pytest.raises(PermissionDenied):
        perms.check("files.delete", "delete test file", "x")
    perms.set_rule("files.delete", "ask")
    with pytest.raises(PermissionDenied):
        perms.check("files.delete", "delete test file", "x")  # no UI callback -> fail closed


def test_permission_ask_uses_callback(ctx):
    ctx.permissions.set_rule("terminal.execute", "ask")
    seen = []
    ctx.permissions.set_confirm_callback(lambda request: (seen.append(request), True)[1])
    assert ctx.permissions.check("terminal.execute", "run echo", "echo hi") is True
    assert seen and seen[0]["permission"] == "terminal.execute"
    assert any(entry["decision"] == "allow-user" for entry in ctx.permissions.audit())


def test_permission_callback_deny(ctx):
    ctx.permissions.set_rule("files.delete", "ask")
    ctx.permissions.set_confirm_callback(lambda request: False)
    with pytest.raises(PermissionDenied):
        ctx.permissions.check("files.delete", "delete", "x")
    assert any(entry["decision"] == "deny-user" for entry in ctx.permissions.audit())


def test_file_tools_roundtrip(ctx, tmp_path):
    registry = ctx.registry
    work = tmp_path / "work"
    result = registry.execute("create_folder", {"path": str(work)})
    assert result["ok"] and work.is_dir()

    target = work / "notes.txt"
    assert registry.execute("write_file", {"path": str(target), "content": "alpha beta gamma"})["ok"]
    read = registry.execute("read_file", {"path": str(target)})
    assert read["ok"] and "alpha beta" in read["text"]

    renamed = registry.execute("rename_file", {"path": str(target), "new_name": "notes2.txt"})
    assert renamed["ok"] and (work / "notes2.txt").exists()

    copy_dir = work / "copy"
    assert registry.execute("copy_file", {"source": renamed["path"], "dest_dir": str(copy_dir)})["ok"]
    assert (copy_dir / "notes2.txt").exists()

    move_dir = work / "moved"
    assert registry.execute("move_file", {"source": renamed["path"], "dest_dir": str(move_dir)})["ok"]
    assert (move_dir / "notes2.txt").exists()

    found = registry.execute("search_files", {"query": "notes2", "root": str(work)})
    assert found["ok"] and any(r["name"] == "notes2.txt" for r in found["results"])

    deleted = registry.execute("delete_file", {"path": str(move_dir / "notes2.txt")})
    assert deleted["ok"] and not (move_dir / "notes2.txt").exists()
    assert any(a["tool"] == "read_file" for a in [{"tool": "read_file"}])  # placeholder for action history check below
    history = ctx.db.query("SELECT tool FROM action_history")
    assert any(row["tool"] == "delete_file" for row in history)


def test_delete_respects_deny(ctx, tmp_path):
    ctx.permissions.set_rule("files.delete", "deny")
    target = tmp_path / "keep.txt"
    target.write_text("keep", encoding="utf-8")
    result = ctx.registry.execute("delete_file", {"path": str(target)})
    assert result["ok"] is False
    assert "disabled" in result["message"].lower()
    assert target.exists()


def test_organise_and_duplicates(ctx, tmp_path):
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "report.pdf").write_bytes(b"%PDF-1.4 fake")
    (downloads / "photo.jpg").write_bytes(b"\xff\xd8\xff fake image")
    (downloads / "archive.zip").write_bytes(b"PK fake zip")
    (downloads / "big_a.bin").write_bytes(b"x" * 5000)
    (downloads / "big_b.bin").write_bytes(b"x" * 5000)

    dry = ctx.registry.execute("organise_downloads", {"folder": str(downloads), "dry_run": True})
    assert dry["ok"] and dry["dry_run"] is True
    assert (downloads / "report.pdf").exists()  # dry run must not move anything

    real = ctx.registry.execute("organise_downloads", {"folder": str(downloads)})
    assert real["ok"]
    assert (downloads / "Documents" / "report.pdf").exists()
    assert (downloads / "Images" / "photo.jpg").exists()
    assert (downloads / "Archives" / "archive.zip").exists()

    duplicates = ctx.registry.execute("find_duplicates", {"folder": str(downloads)})
    assert duplicates["ok"] and duplicates["groups"]
    assert any(any("big_a.bin" in path for path in group) and any("big_b.bin" in path for path in group) for group in duplicates["groups"])


def test_document_read_write(ctx, tmp_path):
    registry = ctx.registry
    content = "# Title\n\nHello **world**\n\n- first item\n- second item\n"
    md = tmp_path / "doc.md"
    assert registry.execute("write_document", {"path": str(md), "content": content})["ok"]
    assert registry.execute("read_file", {"path": str(md)})["ok"]

    pdf = tmp_path / "doc.pdf"
    assert registry.execute("write_document", {"path": str(pdf), "content": content})["ok"]
    assert pdf.exists() and pdf.stat().st_size > 500
    pdf_read = registry.execute("read_file", {"path": str(pdf)})
    assert pdf_read["ok"] and "Title" in pdf_read["text"]

    docx = tmp_path / "doc.docx"
    assert registry.execute("write_document", {"path": str(docx), "content": content})["ok"]
    docx_read = registry.execute("read_file", {"path": str(docx)})
    assert docx_read["ok"] and "Title" in docx_read["text"] and "first item" in docx_read["text"]


def test_system_status_and_monitor(ctx):
    sample = ctx.monitor.sample()
    assert 0 <= sample["cpu"] <= 100
    assert 0 < sample["ram"] <= 100
    assert sample["ram_total_gb"] > 0
    assert "available" in sample["gpu"]
    status = ctx.registry.execute("get_system_status", {})
    assert status["ok"] and "CPU:" in status["message"] and "RAM:" in status["message"]


def test_terminal_command(ctx, tmp_path):
    ctx.permissions.set_rule("terminal.execute", "allow")
    result = ctx.registry.execute("run_command", {"command": "Write-Output 'jarvis-ok'; exit 0"})
    assert result["ok"] and "jarvis-ok" in result["message"]
    failing = ctx.registry.execute("run_command", {"command": "Write-Error 'boom'; exit 3"})
    assert failing["ok"] is False and "3" in failing["message"]


def test_terminal_requires_permission(ctx):
    ctx.permissions.set_rule("terminal.execute", "deny")
    result = ctx.registry.execute("run_command", {"command": "Write-Output hi"})
    assert result["ok"] is False and "disabled" in result["message"].lower()


def test_memory_and_routine_tools(ctx):
    registry = ctx.registry
    saved = registry.execute("memory_save", {"content": "The user's gaming rig has an RTX 5070 Ti graphics card", "category": "project", "importance": 4})
    assert saved["ok"]
    listed = registry.execute("memory_list", {})
    assert "RTX 5070 Ti" in listed["message"]
    found = registry.execute("memory_search", {"query": "graphics card for the gaming rig"})
    assert found["ok"] and "5070" in found["message"]
    deleted = registry.execute("memory_delete", {"id": saved["id"]})
    assert deleted["ok"]

    routine = registry.execute("create_routine", {
        "name": "Test routine",
        "trigger": {"type": "daily", "time": "08:00"},
        "actions": [{"tool": "speak", "args": {"text": "Good morning"}}],
    })
    assert routine["ok"]
    assert "Test routine" in registry.execute("list_routines", {})["message"]

    reminder = registry.execute("set_reminder", {"text": "Check the build", "minutes": 5})
    assert reminder["ok"]
    assert "Check the build" in registry.execute("list_routines", {})["message"]


def test_unknown_tool_and_bad_args(ctx):
    assert ctx.registry.execute("not_a_tool", {})["ok"] is False
    result = ctx.registry.execute("open_url", {})
    assert result["ok"] is False and "arguments" in result["message"].lower()


def test_installed_app_discovery(ctx):
    from app.computer import applications
    apps = applications.find_installed("note")
    assert isinstance(apps, list)
    for app in apps:
        assert "name" in app and "path" in app


def test_snapshot_folder_detects_changes(tmp_path):
    folder = tmp_path / "watch"
    folder.mkdir()
    before = files_mod.snapshot_folder(str(folder))
    (folder / "new.txt").write_text("x", encoding="utf-8")
    after = files_mod.snapshot_folder(str(folder))
    assert before != after
