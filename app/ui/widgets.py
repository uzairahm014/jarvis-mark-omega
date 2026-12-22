"""Reusable UI widgets: WebGL reactor, Earth view, audio visualiser, sparklines, bus bridge."""
from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..core.events import bus

ASSETS = Path(__file__).resolve().parent / "assets"


class BusBridge(QObject):
    """Forwards backend bus events into Qt signals on the UI thread."""

    event = Signal(str, object)
    ask_user = Signal(dict, object)       # request, box (dict with 'event' and 'approved')
    frame_ready = Signal(object, object)  # RGB numpy frame, vision result

    def __init__(self, parent=None):
        super().__init__(parent)
        bus.on("*", self._on_event)

    def _on_event(self, event: str, payload: Any) -> None:
        try:
            self.event.emit(event, payload)
        except Exception:
            pass


class ReactorView(QWebEngineView):
    def __init__(self, parent=None, min_size=(260, 260)):
        super().__init__(parent)
        self.setMinimumSize(*min_size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        page = self.page()
        page.setBackgroundColor(Qt.GlobalColor.transparent)
        settings = page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self._ready = False
        self._pending: list[str] = []
        self.loadFinished.connect(self._on_loaded)
        self.load(QUrl.fromLocalFile(str(ASSETS / "reactor.html")))

    def _on_loaded(self, ok: bool) -> None:
        self._ready = bool(ok)
        for js in self._pending:
            self.page().runJavaScript(js)
        self._pending.clear()

    def _run(self, js: str) -> None:
        if self._ready:
            self.page().runJavaScript(js)
        else:
            self._pending.append(js)

    def set_state(self, state: str) -> None:
        self._run(f"window.jarvisReactor && jarvisReactor.setState('{state}')")

    def set_audio(self, level: float) -> None:
        self._run(f"window.jarvisReactor && jarvisReactor.setAudio({level:.3f})")

    def set_progress(self, progress: float | None) -> None:
        arg = "null" if progress is None else f"{max(0.0, min(1.0, progress)):.3f}"
        self._run(f"window.jarvisReactor && jarvisReactor.setProgress({arg})")


class EarthView(QWebEngineView):
    def __init__(self, parent=None):
        super().__init__(parent)
        page = self.page()
        page.setBackgroundColor(QColor("#01040a"))
        settings = page.settings()
        settings.setAttribute(QWebEngineSettings.WebAttribute.LocalContentCanAccessRemoteUrls, True)
        settings.setAttribute(QWebEngineSettings.WebAttribute.ShowScrollBars, False)
        self._ready = False
        self._pending: list[str] = []
        self.loadFinished.connect(self._on_loaded)
        self.load(QUrl.fromLocalFile(str(ASSETS / "earth.html")))

    def _on_loaded(self, ok: bool) -> None:
        self._ready = bool(ok)
        for js in self._pending:
            self.page().runJavaScript(js)
        self._pending.clear()

    def _run(self, js: str) -> None:
        if self._ready:
            self.page().runJavaScript(js)
        else:
            self._pending.append(js)

    def focus_place(self, name: str) -> None:
        safe = name.replace("\\", "\\\\").replace("'", "\\'")
        self._run(f"window.jarvisEarth && jarvisEarth.search('{safe}')")

    def focus_coords(self, lat: float, lon: float, name: str = "", cc: str = "") -> None:
        safe = name.replace("'", "\\'")
        self._run(f"window.jarvisEarth && jarvisEarth.focusCoords({lat}, {lon}, '{safe}', '{cc}')")

    def reset_view(self) -> None:
        self._run("window.jarvisEarth && jarvisEarth.reset()")


class AudioVisualizer(QWidget):
    """Mirrored bar visualiser fed by real microphone / speech envelope levels."""

    def __init__(self, parent=None, bars: int = 28, color: str = "#00d4ff"):
        super().__init__(parent)
        self.setMinimumHeight(34)
        self.setMaximumHeight(44)
        self.bars = bars
        self.color = QColor(color)
        self.levels = [0.0] * bars
        self._peak = 0.0

    def push_level(self, level: float) -> None:
        level = max(0.0, min(1.0, float(level)))
        self._peak = max(self._peak, level)
        self.levels.pop(0)
        self.levels.append(level)
        self.update()

    def decay(self) -> None:
        self._peak *= 0.9
        if self._peak < 0.01:
            self._peak = 0.0
        self.levels = [v * 0.82 for v in self.levels]
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        mid = h / 2
        bar_w = w / self.bars
        for i, value in enumerate(self.levels):
            amplitude = max(value, 0.0) ** 0.7
            bar_h = max(2.0, amplitude * (h - 6))
            x = i * bar_w + bar_w * 0.25
            color = QColor(self.color)
            color.setAlpha(90 + int(140 * amplitude))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawRoundedRect(int(x), int(mid - bar_h / 2), max(2, int(bar_w * 0.5)), int(bar_h), 2, 2)
        painter.end()


class Sparkline(QWidget):
    def __init__(self, parent=None, color: str = "#00d4ff", max_value: float = 100.0):
        super().__init__(parent)
        self.setMinimumHeight(34)
        self.setMaximumHeight(44)
        self.color = QColor(color)
        self.max_value = max_value
        self.values: list[float] = []

    def set_values(self, values: list[float]) -> None:
        self.values = list(values)[-120:]
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        painter.setPen(QPen(QColor(0, 212, 255, 30), 1))
        for frac in (0.25, 0.5, 0.75):
            painter.drawLine(0, int(h * frac), w, int(h * frac))
        if len(self.values) < 2:
            painter.end()
            return
        top = max(self.max_value, max(self.values) or 1.0)
        path = QPainterPath()
        fill = QPainterPath()
        step = w / max(1, len(self.values) - 1)
        for i, value in enumerate(self.values):
            x = i * step
            y = h - 3 - (max(0.0, min(top, value)) / top) * (h - 6)
            if i == 0:
                path.moveTo(x, y)
                fill.moveTo(x, h)
                fill.lineTo(x, y)
            else:
                path.lineTo(x, y)
                fill.lineTo(x, y)
        fill.lineTo(w, h)
        fill.closeSubpath()
        fill_color = QColor(self.color)
        fill_color.setAlpha(45)
        painter.fillPath(fill, fill_color)
        pen = QPen(self.color, 1.6)
        painter.setPen(pen)
        painter.drawPath(path)
        last_x = (len(self.values) - 1) * step
        last_y = h - 3 - (max(0.0, min(top, self.values[-1])) / top) * (h - 6)
        painter.setBrush(self.color)
        painter.drawEllipse(int(last_x) - 2, int(last_y) - 2, 4, 4)
        painter.end()


class MetricBar(QWidget):
    """Label + value + progress bar for a live system metric."""

    def __init__(self, label: str, color: str = "#00d4ff", parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel(label)
        self.label.setObjectName("MetricLabel")
        self.value = QLabel("–")
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.value.setStyleSheet(f"font-size: 12px; font-weight: 600; color: {color};")
        top.addWidget(self.label)
        top.addStretch(1)
        top.addWidget(self.value)
        layout.addLayout(top)
        from PySide6.QtWidgets import QProgressBar
        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        self.bar.setStyleSheet(
            "QProgressBar{background: rgba(0,212,255,0.08); border:none; border-radius:3px;}"
            "QProgressBar::chunk{background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 #0077aa, stop:1 " + color + "); border-radius:3px;}"
        )
        layout.addWidget(self.bar)

    def set(self, value: float | None, text: str | None = None) -> None:
        if value is None:
            self.bar.setValue(0)
            self.value.setText(text or "n/a")
            return
        pct = int(max(0, min(100, value)))
        self.bar.setValue(pct)
        self.value.setText(text if text is not None else f"{value:.0f}%")


def frame_to_pixmap(frame, max_width: int = 640) -> QPixmap:
    import numpy as np
    rgb = np.ascontiguousarray(frame)
    h, w, _ = rgb.shape
    image = QImage(rgb.data, w, h, 3 * w, QImage.Format.Format_RGB888).copy()
    pixmap = QPixmap.fromImage(image)
    if w > max_width:
        pixmap = pixmap.scaledToWidth(max_width, Qt.TransformationMode.SmoothTransformation)
    return pixmap


def render_markdown(text: str) -> str:
    """Small safe Markdown -> HTML converter for the conversation view."""
    import html as _html
    import re
    escaped = _html.escape(text or "")
    code_blocks: list[str] = []

    def stash(match):
        code_blocks.append(match.group(1))
        return f"\x00CODE{len(code_blocks) - 1}\x00"

    escaped = re.sub(r"```[a-zA-Z0-9_+-]*\n?(.*?)```", stash, escaped, flags=re.S)
    escaped = re.sub(r"`([^`\n]+)`", r"<code style='background:rgba(0,212,255,0.12);padding:1px 4px;border-radius:3px;color:#8fe9ff'>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", escaped)
    escaped = re.sub(r"(?<!\w)\*([^*\n]+)\*(?!\w)", r"<i>\1</i>", escaped)
    escaped = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"<a href='\2' style='color:#00d4ff'>\1</a>", escaped)
    lines = escaped.split("\n")
    out: list[str] = []
    in_list = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("### "):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<div style='color:#8fe9ff;font-weight:600;margin-top:6px'>{stripped[4:]}</div>")
        elif stripped.startswith("## "):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<div style='color:#8fe9ff;font-weight:700;font-size:14px;margin-top:8px'>{stripped[3:]}</div>")
        elif stripped.startswith("# "):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<div style='color:#ffffff;font-weight:700;font-size:15px;margin-top:8px'>{stripped[2:]}</div>")
        elif re.match(r"^[-*] ", stripped):
            if not in_list:
                out.append("<ul style='margin:2px 0 2px 4px'>"); in_list = True
            out.append(f"<li>{stripped[2:]}</li>")
        else:
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(line + "<br>")
    if in_list:
        out.append("</ul>")
    html = "".join(out)
    for index, block in enumerate(code_blocks):
        block_html = _html.escape(block)
        html = html.replace(f"\x00CODE{index}\x00", f"<pre style='background:rgba(0,20,32,0.9);border:1px solid rgba(0,212,255,0.2);border-radius:6px;padding:8px;color:#bfeaff;font-family:Consolas,monospace;font-size:12px;white-space:pre-wrap'>{block_html}</pre>")
    return html
