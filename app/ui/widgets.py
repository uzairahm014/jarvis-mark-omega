"""Reusable UI widgets: WebGL reactor, Earth view, audio visualiser, sparklines, bus bridge."""
from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWebEngineCore import QWebEngineSettings
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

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


def apply_dark_titlebar(widget) -> None:
    """Ask Windows DWM for a dark title bar with the app colours (no-op elsewhere)."""
    import sys

    if sys.platform != "win32":
        return
    try:
        import ctypes

        hwnd = int(widget.winId())
        dwm = ctypes.windll.dwmapi
        enabled = ctypes.c_int(1)
        for attr in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (Win11 / Win10 20H1 fallback)
            dwm.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(enabled), ctypes.sizeof(enabled))
        caption = ctypes.c_int(0x000C0602)  # COLORREF 0x00BBGGRR = #02060c
        dwm.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(caption), ctypes.sizeof(caption))
        text = ctypes.c_int(0x00FBF3E6)  # BGR of #e6f3fb
        dwm.DwmSetWindowAttribute(hwnd, 36, ctypes.byref(text), ctypes.sizeof(text))
    except Exception:
        pass


def draw_hud_brackets(painter: QPainter, rect, color: QColor, size: int = 14, width: float = 1.6, inset: int = 0) -> None:
    """Draw four HUD corner brackets inside rect."""
    r = rect.adjusted(inset, inset, -inset, -inset)
    x1, y1, x2, y2 = r.left(), r.top(), r.right(), r.bottom()
    pen = QPen(color, width)
    pen.setCapStyle(Qt.PenCapStyle.SquareCap)
    painter.setPen(pen)
    painter.drawLine(x1, y1, x1 + size, y1)
    painter.drawLine(x1, y1, x1, y1 + size)
    painter.drawLine(x2 - size, y1, x2, y1)
    painter.drawLine(x2, y1, x2, y1 + size)
    painter.drawLine(x1, y2, x1 + size, y2)
    painter.drawLine(x1, y2 - size, x1, y2)
    painter.drawLine(x2 - size, y2, x2, y2)
    painter.drawLine(x2, y2 - size, x2, y2)


class HudFrame(QFrame):
    """QFrame with painted HUD corner brackets on top of its QSS panel style."""

    def __init__(self, parent=None, accent: str = "#38d9ff", bracket_size: int = 14, bracket_alpha: int = 200):
        super().__init__(parent)
        self._hud_accent = QColor(accent)
        self._hud_bracket_size = int(bracket_size)
        self._hud_bracket_alpha = int(bracket_alpha)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        color = QColor(self._hud_accent)
        color.setAlpha(self._hud_bracket_alpha)
        draw_hud_brackets(painter, self.rect(), color, self._hud_bracket_size, 1.6, inset=1)
        painter.end()


class HudRoot(QWidget):
    """Main window background: space gradient, HUD grid, edge ticks and corner brackets."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = max(1, self.width()), max(1, self.height())
        painter.fillRect(self.rect(), QColor("#02060c"))
        glow = QRadialGradient(w * 0.5, -h * 0.18, max(w, h) * 1.08)
        glow.setColorAt(0.0, QColor(14, 76, 112, 175))
        glow.setColorAt(0.34, QColor(6, 30, 48, 130))
        glow.setColorAt(0.72, QColor(3, 11, 19, 60))
        glow.setColorAt(1.0, QColor(2, 6, 12, 0))
        painter.fillRect(self.rect(), glow)
        # second low glow bottom-right
        glow2 = QRadialGradient(w * 0.9, h * 0.95, max(w, h) * 0.55)
        glow2.setColorAt(0.0, QColor(6, 46, 76, 60))
        glow2.setColorAt(1.0, QColor(2, 6, 12, 0))
        painter.fillRect(self.rect(), glow2)
        # faint radar rings behind the centre column
        cx, cy = w * 0.5, h * 0.42
        base = min(w, h)
        painter.setPen(QPen(QColor(56, 217, 255, 20), 1))
        for frac in (0.38, 0.56, 0.78, 1.04):
            painter.drawEllipse(QRectF(cx - base * frac / 2, cy - base * frac / 2, base * frac, base * frac))
        # HUD grid
        painter.setPen(QPen(QColor(90, 180, 230, 13), 1))
        step = 56
        for x in range(0, w, step):
            painter.drawLine(x, 0, x, h)
        for y in range(0, h, step):
            painter.drawLine(0, y, w, y)
        # edge ruler ticks (top and left)
        painter.setPen(QPen(QColor(56, 217, 255, 70), 1))
        for x in range(28, w, 112):
            painter.drawLine(x, 0, x, 6)
            painter.drawLine(x, h - 1, x, h - 7)
        for y in range(28, h, 112):
            painter.drawLine(0, y, 6, y)
            painter.drawLine(w - 1, y, w - 7, y)
        # corner brackets
        draw_hud_brackets(painter, self.rect(), QColor(56, 217, 255, 120), 24, 2, inset=3)
        painter.end()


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


class ReactorStage(QWidget):
    """Hero arc reactor with a painted HUD ring: tick bezel, arc brackets, crosshair and labels."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(250)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.reactor = ReactorView(self, min_size=(180, 180))
        self.reactor.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.reactor.setStyleSheet("background: transparent; border: none;")
        self.reactor.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self._state_text = "STANDBY"

    # same API as ReactorView so callers do not change
    def set_state(self, state: str) -> None:
        self._state_text = (state or "idle").upper()
        self.reactor.set_state(state)
        self.update()

    def set_audio(self, level: float) -> None:
        self.reactor.set_audio(level)

    def set_progress(self, progress) -> None:
        self.reactor.set_progress(progress)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        w, h = self.width(), self.height()
        side = int(min(w, h) * 1.28)
        cx, cy = w // 2, h // 2
        self.reactor.setGeometry(cx - side // 2, cy - side // 2, side, side)

    def paintEvent(self, _event) -> None:
        w, h = self.width(), self.height()
        if w < 40 or h < 40:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx, cy = w / 2.0, h / 2.0
        unit = min(w, h)
        radius = unit * 0.44
        outer = radius * 1.05

        # crosshair lines
        painter.setPen(QPen(QColor(56, 217, 255, 30), 1))
        painter.drawLine(0, int(cy), w, int(cy))
        painter.drawLine(int(cx), 0, int(cx), h)

        # rings
        painter.setPen(QPen(QColor(56, 217, 255, 95), 1.2))
        painter.drawEllipse(QRectF(cx - radius, cy - radius, 2 * radius, 2 * radius))
        painter.setPen(QPen(QColor(56, 217, 255, 40), 1))
        painter.drawEllipse(QRectF(cx - outer, cy - outer, 2 * outer, 2 * outer))

        # tick marks every 5 degrees, longer every 30
        for deg in range(0, 360, 5):
            a = math.radians(deg)
            big = deg % 30 == 0
            r0 = outer + 4
            r1 = outer + (17 if big else 9)
            painter.setPen(QPen(QColor(56, 217, 255, 165 if big else 75), 1.3 if big else 1))
            painter.drawLine(int(cx + math.cos(a) * r0), int(cy + math.sin(a) * r0),
                             int(cx + math.cos(a) * r1), int(cy + math.sin(a) * r1))

        # four glowing arc segments around the bezel
        painter.setPen(QPen(QColor("#38d9ff"), 2))
        arc_rect = QRectF(cx - outer - 14, cy - outer - 14, 2 * (outer + 14), 2 * (outer + 14))
        for start in (12, 102, 192, 282):
            painter.drawArc(arc_rect, int(start * 16), int(30 * 16))

        # cardinal diamond markers
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#eafcff"))
        for deg in (0, 90, 180, 270):
            a = math.radians(deg)
            x, y = cx + math.cos(a) * radius, cy + math.sin(a) * radius
            painter.drawRect(int(x) - 2, int(y) - 4, 4, 8)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        # stage labels
        font = QFont("Cascadia Mono", 8)
        font.setWeight(QFont.Weight.DemiBold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.8)
        painter.setFont(font)
        painter.setPen(QColor(127, 228, 255, 210))
        painter.drawText(QRectF(6, 3, w - 12, 16), Qt.AlignmentFlag.AlignLeft, "ARC REACTOR // MK Ω")
        painter.setPen(QColor(109, 139, 161))
        painter.drawText(QRectF(6, 3, w - 12, 16), Qt.AlignmentFlag.AlignRight, "SYS 01 · WEBGL")
        painter.setPen(QColor(127, 228, 255, 200))
        painter.drawText(QRectF(6, h - 19, w - 12, 16), Qt.AlignmentFlag.AlignLeft, "AUDIO REACTIVE · 8 STATES")
        painter.setPen(QColor(109, 139, 161))
        painter.drawText(QRectF(6, h - 19, w - 12, 16), Qt.AlignmentFlag.AlignRight, "PWR BUS STABLE · LINK LOCAL")
        painter.end()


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
        self.setHtml(self._build_html(), QUrl.fromLocalFile(str(ASSETS) + "/"))

    @staticmethod
    def _build_html() -> str:
        """Inline the day/night textures as data URLs.

        A file:// page has an opaque origin, so WebGL refuses file:// images as textures
        (a tainted image). Data URLs are same-origin and upload to the shader correctly.
        """
        import base64

        html = (ASSETS / "earth.html").read_text(encoding="utf-8")
        for token, name, mime in (("__EARTH_DAY_URL__", "earth_day.jpg", "image/jpeg"),
                                  ("__EARTH_NIGHT_URL__", "earth_night.png", "image/png")):
            try:
                encoded = base64.b64encode((ASSETS / name).read_bytes()).decode("ascii")
                url = f"data:{mime};base64,{encoded}"
            except OSError:
                url = ""
            html = html.replace(token, url)
        return html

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
        # faint centre line so the visualiser feels anchored even at rest
        line = QColor(self.color)
        line.setAlpha(28)
        painter.setPen(QPen(line, 1))
        painter.drawLine(0, int(mid), w, int(mid))
        painter.setPen(Qt.PenStyle.NoPen)
        for i, value in enumerate(self.levels):
            amplitude = max(value, 0.0) ** 0.7
            bar_h = max(3.0, amplitude * (h - 8))
            x = i * bar_w + bar_w * 0.26
            width = max(2, int(bar_w * 0.48))
            # older samples fade out; newest samples are brightest
            freshness = 0.35 + 0.65 * (i / max(1, self.bars - 1))
            glow = QColor(self.color)
            glow.setAlpha(int((22 + 40 * amplitude) * freshness))
            painter.setBrush(glow)
            painter.drawRoundedRect(int(x) - 1, int(mid - bar_h / 2) - 1, width + 2, int(bar_h) + 2, 3, 3)
            color = QColor(self.color)
            color.setAlpha(int((90 + 145 * amplitude) * freshness))
            painter.setBrush(color)
            gradient = QRadialGradient(x + width / 2, mid, max(4.0, bar_h * 0.6))
            hot = QColor("#eafcff")
            hot.setAlpha(color.alpha())
            gradient.setColorAt(0.0, hot)
            gradient.setColorAt(0.55, color)
            fade = QColor(self.color)
            fade.setAlpha(max(20, color.alpha() // 3))
            gradient.setColorAt(1.0, fade)
            painter.setBrush(gradient)
            painter.drawRoundedRect(int(x), int(mid - bar_h / 2), width, int(bar_h), 2, 2)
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
        from PySide6.QtGui import QLinearGradient
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        grid = QPen(QColor(self.color.red(), self.color.green(), self.color.blue(), 26), 1, Qt.PenStyle.DotLine)
        painter.setPen(grid)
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
        fill_gradient = QLinearGradient(0, 0, 0, h)
        top_color = QColor(self.color)
        top_color.setAlpha(70)
        bottom_color = QColor(self.color)
        bottom_color.setAlpha(0)
        fill_gradient.setColorAt(0.0, top_color)
        fill_gradient.setColorAt(1.0, bottom_color)
        painter.fillPath(fill, fill_gradient)
        pen = QPen(self.color, 1.8)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.drawPath(path)
        last_x = (len(self.values) - 1) * step
        last_y = h - 3 - (max(0.0, min(top, self.values[-1])) / top) * (h - 6)
        halo = QColor(self.color)
        halo.setAlpha(60)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(halo)
        painter.drawEllipse(int(last_x) - 5, int(last_y) - 5, 10, 10)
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
    escaped = re.sub(r"`([^`\n]+)`", r"<code style='background:rgba(0,212,255,0.10);padding:1px 5px;color:#9be9ff;font-family:Consolas,monospace;font-size:12px'>\1</code>", escaped)
    escaped = re.sub(r"\*\*([^*]+)\*\*", r"<b style='color:#f4fcff'>\1</b>", escaped)
    escaped = re.sub(r"(?<!\w)\*([^*\n]+)\*(?!\w)", r"<i>\1</i>", escaped)
    escaped = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"<a href='\2' style='color:#4fe0ff;text-decoration:none'>\1</a>", escaped)
    lines = escaped.split("\n")
    out: list[str] = []
    in_list = False
    for line in lines:
        stripped = line.strip()
        if re.match(r"^(-{3,}|\*{3,})$", stripped):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append("<div style='color:rgba(120,200,255,0.22);margin:8px 0'>────────────────────────</div>")
        elif stripped.startswith("### "):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<div style='color:#9be9ff;font-weight:700;font-size:12px;letter-spacing:1px;margin-top:8px'>{stripped[4:]}</div>")
        elif stripped.startswith("## "):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<div style='color:#bfefff;font-weight:700;font-size:13px;letter-spacing:1px;margin-top:10px'>{stripped[3:]}</div>")
        elif stripped.startswith("# "):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<div style='color:#ffffff;font-weight:700;font-size:15px;letter-spacing:1px;margin-top:10px'>{stripped[2:]}</div>")
        elif re.match(r"^[-*] ", stripped):
            if not in_list:
                out.append("<ul style='margin:3px 0 3px 6px'>"); in_list = True
            out.append(f"<li style='margin:2px 0'>{stripped[2:]}</li>")
        elif re.match(r"^> ", stripped):
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(f"<div style='color:#9fc6dd;border-left:2px solid rgba(0,212,255,0.5);padding:2px 8px;margin:4px 0'>{stripped[2:]}</div>")
        else:
            if in_list:
                out.append("</ul>"); in_list = False
            out.append(line + "<br>")
    if in_list:
        out.append("</ul>")
    html = "".join(out)
    for index, block in enumerate(code_blocks):
        block_html = block.rstrip("\n")  # already HTML-escaped when the fence was stashed
        html = html.replace(f"\x00CODE{index}\x00", f"<pre style='background:rgba(3,14,24,0.95);border-left:2px solid #35dcff;padding:9px 11px;color:#c9efff;font-family:Consolas,monospace;font-size:12px;white-space:pre-wrap'>{block_html}</pre>")
    return html
