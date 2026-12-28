"""Self-update: check GitHub releases, download the new build and install it after a restart.

Only the installed Windows build updates itself. Running from source (python -m app.main)
never touches files; use git pull there.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

GITHUB_REPO = "uzairahm014/jarvis-mark-omega"
RELEASE_API = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
RELEASES_PAGE = f"https://github.com/{GITHUB_REPO}/releases/latest"
ZIP_NAME = "JARVIS-MARK-OMEGA-win64.zip"
EXE_NAME = "JARVIS-MARK-OMEGA.exe"
TIMEOUT = 15.0


def is_frozen() -> bool:
    """True when running as the packaged Windows application."""
    return bool(getattr(sys, "frozen", False))


def parse_version(text: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", str(text))
    return tuple(int(part) for part in parts[:4]) if parts else (0,)


def is_newer(candidate: str, current: str) -> bool:
    """True when candidate is a higher version than current (1.0.4 > 1.0.3)."""
    left, right = parse_version(candidate), parse_version(current)
    size = max(len(left), len(right))
    return left + (0,) * (size - len(left)) > right + (0,) * (size - len(right))


def parse_release(payload: dict) -> dict:
    """Turn a GitHub release JSON payload into the fields the app needs."""
    tag = str(payload.get("tag_name") or "").strip()
    version = tag.lstrip("vV")
    zip_url = None
    for asset in payload.get("assets") or []:
        if asset.get("name") == ZIP_NAME:
            zip_url = asset.get("browser_download_url")
            break
    return {
        "version": version,
        "tag": tag or (f"v{version}" if version else ""),
        "zip_url": zip_url,
        "page_url": payload.get("html_url") or RELEASES_PAGE,
        "notes": str(payload.get("body") or "").strip(),
    }


def fetch_latest(timeout: float = TIMEOUT) -> dict:
    from .. import __version__

    request = urllib.request.Request(
        RELEASE_API,
        headers={"Accept": "application/vnd.github+json", "User-Agent": f"JARVIS-MARK-OMEGA/{__version__}"},
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        payload = json.loads(response.read().decode("utf-8"))
    release = parse_release(payload)
    if not release["version"]:
        raise ValueError("The latest release has no version tag.")
    return release


def check_for_update(current: str, timeout: float = TIMEOUT) -> dict | None:
    """Return the latest release when it is newer than current, else None."""
    release = fetch_latest(timeout=timeout)
    return release if is_newer(release["version"], current) else None


def download_zip(url: str, folder: Path, progress=None, timeout: float = 180.0) -> Path:
    """Download the release ZIP into folder and call progress(done, total) as it grows."""
    from .. import __version__

    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ZIP_NAME
    request = urllib.request.Request(url, headers={"User-Agent": f"JARVIS-MARK-OMEGA/{__version__}"})
    with urllib.request.urlopen(request, timeout=timeout) as response, open(target, "wb") as handle:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        last_percent = -1
        while True:
            chunk = response.read(1024 * 256)
            if not chunk:
                break
            handle.write(chunk)
            done += len(chunk)
            if progress is not None:
                percent = int(done * 100 / total) if total else -1
                if percent != last_percent or percent < 0:
                    last_percent = percent
                    progress(done, total)
    return target


def download_update(release: dict, progress=None) -> Path:
    """Download the update ZIP for a release into a fresh temp folder."""
    url = release.get("zip_url")
    if not url:
        raise RuntimeError("This release has no Windows ZIP file.")
    folder = Path(tempfile.gettempdir()) / "jarvis_update" / str(release.get("version") or "latest")
    if folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
    return download_zip(url, folder, progress)


def build_update_script(source: Path, app_dir: Path, exe_path: Path, stage: Path | None = None) -> str:
    """Return the text of the batch file that swaps in the update after JARVIS exits."""
    sys_dir = r"%SystemRoot%\System32"
    powershell = r"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe"
    stage_dir = stage or source.parent
    process_name = Path(EXE_NAME).stem
    # One PowerShell process checks for the app; a tasklist | find pipe hangs in a windowless cmd.
    wait_command = f"while (Get-Process -Name '{process_name}' -ErrorAction SilentlyContinue) {{ Start-Sleep -Milliseconds 400 }}"
    lines = [
        "@echo off",
        "setlocal",
        f'set "SRC={source}"',
        f'set "DST={app_dir}"',
        f'set "EXE={exe_path}"',
        f'set "STAGE={stage_dir}"',
        "rem Wait for the running JARVIS copy to exit before replacing its files.",
        f'"{powershell}" -NoProfile -NonInteractive -WindowStyle Hidden -ExecutionPolicy Bypass -Command "{wait_command}"',
        f'"{sys_dir}\\robocopy.exe" "%SRC%" "%DST%" /E /IS /IT /R:20 /W:1 /NFL /NDL /NJH /NJS /NP >nul',
        'start "" "%EXE%"',
        'rd /S /Q "%STAGE%" >nul 2>nul',
        'del "%~f0" >nul 2>nul',
        "",
    ]
    return "\r\n".join(lines)


def _write_script(source: Path, app_dir: Path, exe_path: Path, stage: Path | None = None) -> Path:
    script = Path(tempfile.gettempdir()) / f"jarvis_update_{os.getpid()}.cmd"
    # newline="" keeps the \r\n above as single line breaks; text mode would write \r\r\n,
    # which makes cmd.exe misread the labels and the blocks in this file.
    with open(script, "w", encoding="utf-8", newline="") as handle:
        handle.write(build_update_script(source, app_dir, exe_path, stage))
    return script


def apply_update(zip_path: Path, app_dir: Path | None = None, exe_path: Path | None = None) -> Path:
    """Extract the update, start a small script that replaces the app files after exit and restarts it.

    Returns the path of the script. The caller must close the app right after this call.
    """
    if os.name != "nt":
        raise RuntimeError("Self-update is only available on Windows.")
    exe_path = Path(exe_path or sys.executable).resolve()
    app_dir = Path(app_dir or exe_path.parent).resolve()
    if not (app_dir / EXE_NAME).exists():
        raise RuntimeError("The app folder is not an installed JARVIS build.")

    stage = Path(tempfile.mkdtemp(prefix="jarvis_update_stage_"))
    try:
        with zipfile.ZipFile(Path(zip_path)) as archive:
            archive.extractall(stage)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    root = stage
    if not (root / EXE_NAME).exists():
        folders = [item for item in stage.iterdir() if item.is_dir() and (item / EXE_NAME).exists()]
        if len(folders) == 1:
            root = folders[0]
        else:
            shutil.rmtree(stage, ignore_errors=True)
            raise RuntimeError("The update file does not contain JARVIS-MARK-OMEGA.exe.")

    script = _write_script(root, app_dir, app_dir / EXE_NAME, stage)
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
    # The app is a windowed build, so its own standard handles are not usable for a child.
    # Give the script null handles, otherwise cmd.exe stops on its first console command.
    subprocess.Popen(
        ["cmd.exe", "/c", str(script)],
        cwd=str(app_dir),
        creationflags=flags,
        close_fds=True,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return script
