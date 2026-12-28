"""Tests for the self-update helpers (app/core/updater.py)."""
from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

from app.core import updater


def test_version_comparison():
    assert updater.is_newer("1.0.4", "1.0.3")
    assert updater.is_newer("1.10.0", "1.9.9")
    assert updater.is_newer("2.0", "1.9.9")
    assert not updater.is_newer("1.0.3", "1.0.3")
    assert not updater.is_newer("1.0.2", "1.0.3")


def test_parse_release_picks_the_windows_zip():
    payload = {
        "tag_name": "v9.9.9",
        "html_url": "https://example.test/release",
        "assets": [
            {"name": "JARVIS-MARK-OMEGA-Setup.exe", "browser_download_url": "https://example.test/setup.exe"},
            {"name": "JARVIS-MARK-OMEGA-win64.zip", "browser_download_url": "https://example.test/win64.zip"},
        ],
    }
    release = updater.parse_release(payload)
    assert release["version"] == "9.9.9"
    assert release["tag"] == "v9.9.9"
    assert release["zip_url"] == "https://example.test/win64.zip"

    empty = updater.parse_release({"tag_name": "v1.0.0", "assets": []})
    assert empty["zip_url"] is None


def test_update_script_uses_single_windows_line_breaks(tmp_path):
    text = updater.build_update_script(Path(r"C:\stage\app"), Path(r"C:\Apps\JARVIS"), Path(r"C:\Apps\JARVIS\JARVIS-MARK-OMEGA.exe"))
    assert "\r\r\n" not in text
    assert "\r\n" in text
    lines = text.split("\r\n")
    assert lines[0] == "@echo off"
    # The wait uses one PowerShell process: a tasklist | find pipe hangs in a windowless cmd.exe.
    assert any("powershell.exe" in line and "Get-Process -Name 'JARVIS-MARK-OMEGA'" in line for line in lines)
    assert "tasklist" not in text and "find.exe" not in text and ":wait" not in lines
    assert any("robocopy.exe" in line and '"%SRC%" "%DST%"' in line for line in lines)
    assert any(line.startswith("rd /S /Q") and '"%STAGE%"' in line for line in lines)
    assert 'start "" "%EXE%"' in lines
    assert any(line.startswith('del "%~f0"') for line in lines)

    target = tmp_path / "script.cmd"
    with open(target, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    raw = target.read_bytes()
    assert b"\r\r\n" not in raw
    assert raw.count(b"\r\n") == len(lines) - 1


def test_apply_update_starts_the_script_with_null_standard_handles(tmp_path, monkeypatch):
    import subprocess

    app_dir = tmp_path / "app"
    app_dir.mkdir()
    (app_dir / updater.EXE_NAME).write_bytes(b"old")
    archive_path = tmp_path / "update.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr(f"JARVIS-MARK-OMEGA/{updater.EXE_NAME}", "new")

    calls = []

    class FakePopen:
        def __init__(self, args, **kwargs):
            calls.append((args, kwargs))

    monkeypatch.setattr(updater.subprocess, "Popen", FakePopen)
    script = None
    try:
        script = updater.apply_update(archive_path, app_dir=app_dir, exe_path=app_dir / updater.EXE_NAME)
    finally:
        args, kwargs = calls[0]
        assert args[0] == "cmd.exe" and args[1] == "/c" and args[2] == str(script)
        assert kwargs["stdin"] == subprocess.DEVNULL
        assert kwargs["stdout"] == subprocess.DEVNULL
        assert kwargs["stderr"] == subprocess.DEVNULL
        assert kwargs["cwd"] == str(app_dir)
        text = script.read_bytes().decode("utf-8")
        lines = text.split("\r\n")
        stage_line = [line for line in lines if line.startswith('set "STAGE=')][0]
        stage_dir = Path(stage_line[len('set "STAGE='):-1])
        assert stage_dir.name.startswith("jarvis_update_stage_")
        assert any('"%STAGE%"' in line and line.startswith("rd /S /Q") for line in lines)
        assert any('"%SRC%"' in line and "robocopy.exe" in line for line in lines)
        script.unlink(missing_ok=True)
        shutil.rmtree(stage_dir, ignore_errors=True)


def test_apply_update_rejects_folders_without_the_app_exe(tmp_path):
    source = tmp_path / "source"
    source.mkdir()
    bad_zip = tmp_path / "bad.zip"
    with zipfile.ZipFile(bad_zip, "w") as archive:
        archive.writestr("readme.txt", "nothing here")
    app_dir = tmp_path / "app"
    app_dir.mkdir()
    try:
        updater.apply_update(bad_zip, app_dir=app_dir, exe_path=app_dir / updater.EXE_NAME)
    except RuntimeError as exc:
        assert "JARVIS-MARK-OMEGA.exe" in str(exc) or "installed" in str(exc) or "Windows" in str(exc)
    else:
        raise AssertionError("apply_update must refuse an invalid update")
