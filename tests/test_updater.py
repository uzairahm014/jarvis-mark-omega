"""Tests for the self-update helpers (app/core/updater.py)."""
from __future__ import annotations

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
    assert ":wait" in lines
    assert any("robocopy.exe" in line and '"%SRC%" "%DST%"' in line for line in lines)
    assert 'start "" "%EXE%"' in lines

    target = tmp_path / "script.cmd"
    with open(target, "w", encoding="utf-8", newline="") as handle:
        handle.write(text)
    raw = target.read_bytes()
    assert b"\r\r\n" not in raw
    assert raw.count(b"\r\n") == len(lines) - 1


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
