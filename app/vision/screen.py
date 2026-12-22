"""Screen capture, active-window detection, image diffs and screen analysis."""
from __future__ import annotations

import base64
import io
import os
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageChops, ImageGrab


def _shot_dir(settings=None) -> Path:
    base = settings.home if settings is not None else Path(os.environ.get("JARVIS_HOME") or Path.home() / ".jarvis_mark_omega")
    out = Path(base) / "screenshots"
    out.mkdir(parents=True, exist_ok=True)
    return out


def _grab(bbox=None) -> Image.Image:
    try:
        return ImageGrab.grab(bbox=bbox, all_screens=bbox is None)
    except TypeError:
        return ImageGrab.grab(bbox=bbox)


def capture(settings=None, monitor: int | None = None, region: tuple[int, int, int, int] | None = None,
            permissions=None, max_width: int = 1600) -> dict[str, Any]:
    """Capture the full virtual screen, one monitor, or a region (x, y, width, height)."""
    if permissions:
        permissions.check("screen.capture", "Capture screen", f"monitor={monitor} region={region}")
    try:
        bbox = None
        if region is not None:
            x, y, w, h = region
            bbox = (int(x), int(y), int(x + w), int(y + h))
        elif monitor is not None:
            # Per-monitor boxes are resolved through the Qt screen list when available.
            try:
                from PySide6.QtGui import QGuiApplication
                screens = QGuiApplication.screens()
                if 0 <= int(monitor) < len(screens):
                    geo = screens[int(monitor)].geometry()
                    bbox = (geo.x(), geo.y(), geo.x() + geo.width(), geo.y() + geo.height())
            except Exception:
                bbox = None
        image = _grab(bbox)
        if image.width > max_width:
            ratio = max_width / image.width
            image = image.resize((max_width, int(image.height * ratio)))
        path = _shot_dir(settings) / f"screen_{time.strftime('%Y%m%d_%H%M%S')}.png"
        image.save(path, "PNG")
        from ..computer.applications import active_window
        window = active_window()
        return {"ok": True, "path": str(path), "width": image.width, "height": image.height,
                "active_window": window,
                "message": f"Captured screen ({image.width}x{image.height}). Active window: '{window.get('title', 'unknown')}' ({window.get('process', '?')})."}
    except Exception as exc:
        return {"ok": False, "message": f"Screen capture failed: {exc}"}


def capture_image(settings=None, permissions=None) -> Image.Image | None:
    result = capture(settings=settings, permissions=permissions)
    if not result.get("ok"):
        return None
    try:
        return Image.open(result["path"]).convert("RGB")
    except Exception:
        return None


def to_data_url(image: Image.Image | str | Path, max_width: int = 1400, jpeg_quality: int = 80) -> str:
    if isinstance(image, (str, Path)):
        image = Image.open(image)
    elif not hasattr(image, "save"):
        image = Image.fromarray(image)
    image = image.convert("RGB")
    if image.width > max_width:
        ratio = max_width / image.width
        image = image.resize((max_width, max(1, int(image.height * ratio))))
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=jpeg_quality)
    return "data:image/jpeg;base64," + base64.b64encode(buffer.getvalue()).decode("ascii")


def compare(path_a: str, path_b: str) -> dict[str, Any]:
    try:
        a = Image.open(path_a).convert("RGB")
        b = Image.open(path_b).convert("RGB")
        if a.size != b.size:
            return {"ok": True, "changed_percent": 100.0, "message": "The screen size or window size changed between captures."}
        diff = ImageChops.difference(a, b).convert("L")
        hist = diff.histogram()
        total = sum(hist)
        changed = sum(hist[25:])
        percent = round(100.0 * changed / total, 2) if total else 0.0
        bbox = diff.point(lambda p: 255 if p > 25 else 0).getbbox()
        return {"ok": True, "changed_percent": percent, "bbox": bbox,
                "message": f"{percent}% of pixels changed between the captures." + (f" Changed area: {bbox}." if bbox else "")}
    except Exception as exc:
        return {"ok": False, "message": f"Compare failed: {exc}"}


def analyze(image_path: str, question: str, router, context: str = "") -> dict[str, Any]:
    """Ask the configured vision model about a screenshot."""
    from ..ai.prompts.system import SCREEN_SYSTEM
    from ..ai.providers import ChatMessage
    from ..computer.applications import active_window
    try:
        data_url = to_data_url(image_path)
    except Exception as exc:
        return {"ok": False, "message": f"Cannot read screenshot: {exc}"}
    window = active_window()
    text = (f"Active window: '{window.get('title', '')}' (process {window.get('process', '')}).\n"
            f"User question: {question or 'What am I looking at?'}\n{context}")
    messages = [
        ChatMessage("system", SCREEN_SYSTEM),
        ChatMessage("user", [{"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": data_url}}]),
    ]
    try:
        response = router.complete("vision", messages, temperature=0.3, max_tokens=900, require_vision=True)
        return {"ok": True, "message": response.content.strip(), "provider": response.provider, "model": response.model}
    except Exception as exc:
        return {"ok": False, "message": f"Vision model unavailable: {exc}"}
