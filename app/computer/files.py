"""File management: search, organise, duplicate detection, document read/write."""
from __future__ import annotations

import csv
import hashlib
import json
import os
import shutil
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from ..core.permissions import PermissionDenied

DOC_EXTENSIONS = {
    ".txt", ".md", ".markdown", ".json", ".csv", ".log", ".py", ".js", ".ts", ".tsx", ".jsx", ".html", ".css",
    ".xml", ".yaml", ".yml", ".ini", ".toml", ".sql", ".c", ".cpp", ".h", ".java", ".cs", ".go", ".rs", ".sh",
    ".bat", ".ps1", ".pdf", ".docx", ".xlsx",
}

CATEGORIES = {
    "Documents": {".pdf", ".doc", ".docx", ".txt", ".rtf", ".odt", ".md", ".xls", ".xlsx", ".ppt", ".pptx", ".csv"},
    "Images": {".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".svg", ".ico", ".tiff", ".heic"},
    "Videos": {".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".flv", ".m4v"},
    "Audio": {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma"},
    "Archives": {".zip", ".rar", ".7z", ".tar", ".gz", ".iso"},
    "Programs": {".exe", ".msi", ".apk", ".dmg"},
    "Code": {".py", ".js", ".ts", ".tsx", ".jsx", ".java", ".c", ".cpp", ".h", ".cs", ".go", ".rs", ".html", ".css", ".sql", ".json", ".ipynb"},
}


def expand(path: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(str(path)))).resolve()


def downloads_dir() -> Path:
    return expand("~/Downloads")


def documents_dir() -> Path:
    p = expand("~/Documents")
    return p


def search_files(name: str, root: str | None = None, max_results: int = 40, extensions: list[str] | None = None) -> dict[str, Any]:
    base = expand(root) if root else expand("~")
    needle = name.lower().strip()
    if not needle:
        return {"ok": False, "message": "Give me a file name or part of one."}
    if not base.exists():
        return {"ok": False, "message": f"Folder does not exist: {base}"}
    exts = {e.lower() if e.startswith(".") else "." + e.lower() for e in (extensions or [])}
    results: list[dict[str, Any]] = []
    skip_dirs = {"node_modules", ".git", "AppData", "Windows", "Program Files", "Program Files (x86)", "$Recycle.Bin", "venv", ".venv"}
    for current, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]
        for fname in files:
            low = fname.lower()
            if needle in low and (not exts or Path(low).suffix in exts):
                full = Path(current) / fname
                try:
                    stat = full.stat()
                    results.append({"path": str(full), "name": fname, "size": stat.st_size, "modified": stat.st_mtime})
                except OSError:
                    continue
                if len(results) >= max_results:
                    break
        if len(results) >= max_results:
            break
    results.sort(key=lambda r: r["modified"], reverse=True)
    if not results:
        return {"ok": True, "message": f"No files matching '{name}' in {base}.", "results": []}
    lines = [f"{r['path']}  ({r['size'] // 1024} KB, {time.strftime('%Y-%m-%d %H:%M', time.localtime(r['modified']))})" for r in results[:15]]
    return {"ok": True, "message": f"Found {len(results)} file(s):\n" + "\n".join(lines), "results": results}


def recent_files(days: int = 2, max_results: int = 25) -> dict[str, Any]:
    cutoff = time.time() - days * 86400
    roots = [expand("~") / name for name in ("Desktop", "Documents", "Downloads")]
    found: list[dict[str, Any]] = []
    skip_dirs = {"node_modules", ".git", "AppData", "venv", ".venv", "__pycache__"}
    for root in roots:
        if not root.exists():
            continue
        for current, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in skip_dirs and not d.startswith(".")]
            for fname in files:
                full = Path(current) / fname
                try:
                    stat = full.stat()
                    if stat.st_mtime >= cutoff:
                        found.append({"path": str(full), "name": fname, "modified": stat.st_mtime, "size": stat.st_size})
                except OSError:
                    continue
    found.sort(key=lambda r: r["modified"], reverse=True)
    found = found[:max_results]
    if not found:
        return {"ok": True, "message": f"No files changed in the last {days} day(s) in Desktop, Documents or Downloads.", "results": []}
    lines = [f"{r['path']}  ({time.strftime('%Y-%m-%d %H:%M', time.localtime(r['modified']))})" for r in found[:15]]
    return {"ok": True, "message": f"Recently modified files:\n" + "\n".join(lines), "results": found}


def create_folder(path: str, permissions=None) -> dict[str, Any]:
    target = expand(path)
    if permissions:
        permissions.check("files.write", "Create folder", str(target))
    target.mkdir(parents=True, exist_ok=True)
    return {"ok": target.is_dir(), "message": f"Folder ready: {target}"}


def write_file(path: str, content: str, permissions=None) -> dict[str, Any]:
    target = expand(path)
    if permissions:
        permissions.check("files.write", "Write file", str(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return {"ok": target.exists(), "message": f"Wrote {len(content)} characters to {target}"}


def rename_path(path: str, new_name: str, permissions=None) -> dict[str, Any]:
    src = expand(path)
    if not src.exists():
        return {"ok": False, "message": f"Not found: {src}"}
    if permissions:
        permissions.check("files.write", "Rename", f"{src} -> {new_name}")
    dst = src.parent / new_name
    if dst.exists():
        return {"ok": False, "message": f"A file named '{new_name}' already exists."}
    src.rename(dst)
    return {"ok": dst.exists(), "message": f"Renamed to {dst}", "path": str(dst)}


def move_path(src_path: str, dest_dir: str, permissions=None) -> dict[str, Any]:
    src = expand(src_path)
    dest = expand(dest_dir)
    if not src.exists():
        return {"ok": False, "message": f"Not found: {src}"}
    if permissions:
        permissions.check("files.write", "Move file", f"{src} -> {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / src.name
    if target.exists():
        target = dest / f"{src.stem}_{int(time.time())}{src.suffix}"
    shutil.move(str(src), str(target))
    return {"ok": target.exists(), "message": f"Moved to {target}", "path": str(target)}


def copy_path(src_path: str, dest_dir: str, permissions=None) -> dict[str, Any]:
    src = expand(src_path)
    dest = expand(dest_dir)
    if not src.exists():
        return {"ok": False, "message": f"Not found: {src}"}
    if permissions:
        permissions.check("files.write", "Copy file", f"{src} -> {dest}")
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / src.name
    if src.is_dir():
        shutil.copytree(src, target, dirs_exist_ok=True)
    else:
        shutil.copy2(src, target)
    return {"ok": target.exists(), "message": f"Copied to {target}", "path": str(target)}


def delete_path(path: str, permissions=None) -> dict[str, Any]:
    target = expand(path)
    if not target.exists():
        return {"ok": False, "message": f"Not found: {target}"}
    if permissions:
        permissions.check("files.delete", "Delete file/folder", str(target))
    if target.is_dir():
        shutil.rmtree(target)
    else:
        target.unlink()
    return {"ok": not target.exists(), "message": f"Deleted {target}"}


def organise_folder(folder: str | None = None, dry_run: bool = False, permissions=None) -> dict[str, Any]:
    """Sort files into category subfolders by extension."""
    base = expand(folder) if folder else downloads_dir()
    if not base.exists():
        return {"ok": False, "message": f"Folder does not exist: {base}"}
    plan: list[tuple[Path, Path]] = []
    for entry in sorted(base.iterdir()):
        if not entry.is_file():
            continue
        suffix = entry.suffix.lower()
        category = next((name for name, exts in CATEGORIES.items() if suffix in exts), None)
        if not category:
            continue
        plan.append((entry, base / category / entry.name))
    if not plan:
        return {"ok": True, "message": f"Nothing to organise in {base}.", "moved": 0, "plan": []}
    if dry_run:
        lines = [f"{src.name} -> {dst.parent.name}/" for src, dst in plan[:25]]
        return {"ok": True, "dry_run": True, "message": f"Plan for {base} ({len(plan)} files):\n" + "\n".join(lines), "plan": [[str(a), str(b)] for a, b in plan]}
    if permissions:
        permissions.check("files.write", f"Organise folder ({len(plan)} files)", str(base))
    moved, errors = 0, []
    for src, dst in plan:
        try:
            dst.parent.mkdir(parents=True, exist_ok=True)
            target = dst if not dst.exists() else dst.parent / f"{src.stem}_{int(time.time())}{src.suffix}"
            shutil.move(str(src), str(target))
            moved += 1
        except Exception as exc:
            errors.append(f"{src.name}: {exc}")
    summary = defaultdict(int)
    for _, dst in plan:
        summary[dst.parent.name] += 1
    detail = ", ".join(f"{k}: {v}" for k, v in sorted(summary.items()))
    msg = f"Organised {moved} of {len(plan)} files in {base} ({detail})."
    if errors:
        msg += " Errors: " + "; ".join(errors[:3])
    return {"ok": moved == len(plan), "message": msg, "moved": moved, "errors": errors}


def find_duplicates(folder: str | None = None, permissions=None) -> dict[str, Any]:
    base = expand(folder) if folder else downloads_dir()
    if not base.exists():
        return {"ok": False, "message": f"Folder does not exist: {base}"}
    if permissions:
        permissions.check("files.read", "Scan for duplicate files", str(base))
    by_size: dict[int, list[Path]] = defaultdict(list)
    for current, dirs, files in os.walk(base):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for fname in files:
            p = Path(current) / fname
            try:
                by_size[p.stat().st_size].append(p)
            except OSError:
                continue
    groups: list[list[str]] = []
    wasted = 0
    for size, paths in by_size.items():
        if size < 1024 or len(paths) < 2:
            continue
        by_hash: dict[str, list[Path]] = defaultdict(list)
        for p in paths:
            try:
                hasher = hashlib.sha1()
                with open(p, "rb") as handle:
                    for chunk in iter(lambda: handle.read(1 << 20), b""):
                        hasher.update(chunk)
                by_hash[hasher.hexdigest()].append(p)
            except OSError:
                continue
        for same in by_hash.values():
            if len(same) > 1:
                groups.append([str(p) for p in same])
                wasted += size * (len(same) - 1)
    if not groups:
        return {"ok": True, "message": f"No duplicate files found in {base}.", "groups": [], "wasted_bytes": 0}
    lines = []
    for group in groups[:10]:
        lines.append(" | ".join(group))
    return {"ok": True, "message": f"Found {len(groups)} duplicate group(s), about {wasted / (1024 * 1024):.1f} MB wasted:\n" + "\n".join(lines), "groups": groups, "wasted_bytes": wasted}


def read_document(path: str, max_chars: int = 20000, permissions=None) -> dict[str, Any]:
    target = expand(path)
    if permissions:
        permissions.check("files.read", "Read document", str(target))
    if not target.exists():
        return {"ok": False, "message": f"File not found: {target}"}
    suffix = target.suffix.lower()
    try:
        if suffix == ".pdf":
            from pypdf import PdfReader
            reader = PdfReader(str(target))
            text = "\n".join((page.extract_text() or "") for page in reader.pages)
            info = f"{len(reader.pages)} page(s)"
        elif suffix == ".docx":
            import docx
            document = docx.Document(str(target))
            text = "\n".join(p.text for p in document.paragraphs)
            for table in document.tables:
                for row in table.rows:
                    text += "\n" + " | ".join(cell.text for cell in row.cells)
            info = f"{len(document.paragraphs)} paragraph(s)"
        elif suffix == ".xlsx":
            import openpyxl
            book = openpyxl.load_workbook(str(target), read_only=True, data_only=True)
            parts: list[str] = []
            for sheet in book.worksheets:
                parts.append(f"## Sheet: {sheet.title}")
                for row in sheet.iter_rows(values_only=True):
                    if any(v is not None for v in row):
                        parts.append(" | ".join("" if v is None else str(v) for v in row))
            text = "\n".join(parts)
            info = f"{len(book.worksheets)} sheet(s)"
        elif suffix == ".csv":
            with open(target, "r", encoding="utf-8", errors="replace", newline="") as handle:
                rows = list(csv.reader(handle))
            text = "\n".join(" | ".join(r) for r in rows[:400])
            info = f"{len(rows)} row(s)"
        elif suffix in (".txt", ".md", ".markdown", ".json", ".log") or suffix in DOC_EXTENSIONS:
            text = target.read_text(encoding="utf-8", errors="replace")
            info = "text"
        else:
            return {"ok": False, "message": f"Unsupported file type: {suffix or 'none'}. Supported: PDF, DOCX, XLSX, CSV, and text/code files."}
    except ImportError as exc:
        return {"ok": False, "message": f"Missing reader dependency for {suffix}: {exc}"}
    except Exception as exc:
        return {"ok": False, "message": f"Could not read {target.name}: {exc}"}
    truncated = len(text) > max_chars
    return {"ok": True, "message": f"Read {target.name} ({info}, {len(text)} characters" + (", truncated" if truncated else "") + ").",
            "text": text[:max_chars], "truncated": truncated, "path": str(target)}


def write_document(path: str, content: str, permissions=None) -> dict[str, Any]:
    target = expand(path)
    if permissions:
        permissions.check("files.write", "Create document", str(target))
    target.parent.mkdir(parents=True, exist_ok=True)
    suffix = target.suffix.lower()
    try:
        if suffix == ".docx":
            import docx
            document = docx.Document()
            for line in content.splitlines():
                if line.startswith("# "):
                    document.add_heading(line[2:].strip(), level=0)
                elif line.startswith("## "):
                    document.add_heading(line[3:].strip(), level=1)
                elif line.startswith("### "):
                    document.add_heading(line[4:].strip(), level=2)
                elif line.startswith("- ") or line.startswith("* "):
                    document.add_paragraph(line[2:], style="List Bullet")
                else:
                    if line.strip():
                        document.add_paragraph(line)
            document.save(str(target))
        elif suffix == ".pdf":
            from reportlab.lib.pagesizes import A4
            from reportlab.lib.styles import getSampleStyleSheet
            from reportlab.lib.units import mm
            from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer
            styles = getSampleStyleSheet()
            doc = SimpleDocTemplate(str(target), pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=18 * mm, bottomMargin=18 * mm)
            story = []
            for line in content.splitlines():
                if line.startswith("# "):
                    story.append(Paragraph(line[2:].strip(), styles["Title"]))
                elif line.startswith("## "):
                    story.append(Paragraph(line[3:].strip(), styles["Heading2"]))
                elif line.startswith("### "):
                    story.append(Paragraph(line[4:].strip(), styles["Heading3"]))
                else:
                    safe = line.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
                    story.append(Paragraph(safe or "&nbsp;", styles["BodyText"]))
                story.append(Spacer(1, 3 * mm))
            doc.build(story)
        else:
            target.write_text(content, encoding="utf-8")
        return {"ok": target.exists(), "message": f"Saved document: {target} ({target.stat().st_size} bytes)"}
    except ImportError as exc:
        return {"ok": False, "message": f"Missing writer dependency for {suffix}: {exc}"}
    except Exception as exc:
        return {"ok": False, "message": f"Could not write {target}: {exc}"}


def snapshot_folder(folder: str) -> dict[str, float]:
    base = expand(folder)
    out: dict[str, float] = {}
    if not base.exists():
        return out
    try:
        for entry in base.iterdir():
            if entry.is_file():
                try:
                    out[entry.name] = entry.stat().st_mtime
                except OSError:
                    pass
    except OSError:
        pass
    return out
