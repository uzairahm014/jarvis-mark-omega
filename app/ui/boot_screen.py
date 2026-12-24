"""Full-screen JARVIS boot sequence shown at start-up.

The screen plays a short HUD boot animation around the live arc reactor, lists real
start-up facts (tools, memory records, AI link, data home) and then fades into the
command centre.  Click or any key skips it.  Disable with setting ``app.boot_animation``
(false) or environment variable ``JARVIS_NO_BOOT=1``.
"""
from __future__ import annotations

from typing import Iterable

from PySide6.QtCore import QEasingCurve, QPropertyAnimation, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QDialog, QLabel, QWidget

from .. import __version__
from .widgets import ReactorView, draw_hud_brackets

DISPLAY_FONT = "Bahnschrift"
MONO_FONT = "Cascadia Mono"

_BOOT_MESSAGES = (
    (0.28, "INITIALISING CORE"),
    (0.52, "LOADING SUBSYSTEMS"),
    (0.76, "CALIBRATING SENSORS"),
    (1.00, "FINAL CHECKS"),
)


def collect_boot_info(ctx, voice=None) -> list[tuple[str, str]]:
    """Real start-up facts shown on the boot screen. Never raises."""
    entries: list[tuple[str, str]] = [("CORE SERVICES", "ONLINE")]
    try:
        entries.append(("TOOLKIT", f"{len(ctx.registry.tools)} TOOLS ARMED"))
    except Exception:
        entries.append(("TOOLKIT", "LOADED"))
    try:
        records = ctx.memory.count()
        threads = len(ctx.memory.conversations(200))
        entries.append(("MEMORY BANK", f"{records} RECORDS / {threads} THREADS"))
    except Exception:
        entries.append(("MEMORY BANK", "LOCAL SQLITE"))
    try:
        status = ctx.router.status()
        active = status.get("active")
        if active:
            model = str(status.get("model") or "DEFAULT").upper()
            entries.append(("AI LINK", f"{str(active).upper()} / {model}"[:32]))
        else:
            entries.append(("AI LINK", "NOT CONFIGURED"))
    except Exception:
        entries.append(("AI LINK", "STANDBY"))
    entries.append(("VOICE MODULE", "READY" if voice is not None else "OFFLINE"))
    try:
        running = bool(getattr(ctx.webcam_stream, "running", False))
    except Exception:
        running = False
    entries.append(("VISION", "ACTIVE" if running else "STANDBY"))
    entries.append(("MONITOR", "LIVE"))
    try:
        home = str(ctx.settings.home)
        entries.append(("DATA HOME", home.upper()[-32:]))
    except Exception:
        pass
    return entries


def _value_color(value: str) -> str:
    upper = value.upper()
    if upper.startswith("NOT") or upper in ("STANDBY", "OFFLINE"):
        return "#ffb454"
    for word in ("ONLINE", "READY", "LIVE", "ARMED", "ACTIVE"):
        if word in upper:
            return "#35e6a8"
    return "#9feaff"


class _BootCanvas(QWidget):
    """Paints the HUD background, title, frame and progress rail."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.progress = 0.0
        self.message = "INITIALISING CORE"
        self.rail = 190.0
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = max(1, self.width()), max(1, self.height())
        painter.fillRect(self.rect(), QColor("#02060c"))

        # deep glow behind the reactor
        glow = QRadialGradient(w * 0.5, h * 0.44, max(w, h) * 0.60)
        glow.setColorAt(0.0, QColor(16, 88, 128, 160))
        glow.setColorAt(0.42, QColor(6, 30, 48, 100))
        glow.setColorAt(1.0, QColor(2, 6, 12, 0))
        painter.fillRect(self.rect(), glow)

        # HUD grid
        painter.setPen(QPen(QColor(90, 180, 230, 14), 1))
        step = 64
        for x in range(0, w, step):
            painter.drawLine(x, 0, x, h)
        for y in range(0, h, step):
            painter.drawLine(0, y, w, y)

        # scanlines
        painter.setPen(QPen(QColor(160, 220, 255, 7), 1))
        for y in range(0, h, 4):
            painter.drawLine(0, y, w, y)

        # frame brackets
        draw_hud_brackets(painter, self.rect(), QColor(56, 217, 255, 120), 34, 2, inset=18)
        draw_hud_brackets(painter, self.rect(), QColor(56, 217, 255, 46), 12, 1, inset=28)

        # edge ruler ticks
        painter.setPen(QPen(QColor(56, 217, 255, 70), 1))
        for x in range(48, w - 40, 64):
            painter.drawLine(x, 18, x, 26)
            painter.drawLine(x, h - 19, x, h - 27)

        # top-left title
        font = QFont(DISPLAY_FONT, 44)
        font.setWeight(QFont.Weight.Bold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 10)
        painter.setFont(font)
        painter.setPen(QColor("#f4fcff"))
        painter.drawText(64, 96, "J.A.R.V.I.S.")
        font = QFont(MONO_FONT, 11)
        font.setWeight(QFont.Weight.DemiBold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 4)
        painter.setFont(font)
        painter.setPen(QColor("#7fe4ff"))
        painter.drawText(68, 132, "MARK Ω  //  PERSONAL INTELLIGENCE  //  BOOT SEQUENCE")

        # top-right build label
        font = QFont(MONO_FONT, 10)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
        painter.setFont(font)
        painter.setPen(QColor("#6d8ba1"))
        painter.drawText(QRectF(0, 66, w - 64, 24), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         f"BUILD {__version__}   ·   WINDOWS 10 / 11")
        painter.setPen(QPen(QColor(56, 217, 255, 90), 1))
        painter.drawLine(w - 380, 100, w - 64, 100)

        # side rails beside the reactor (radar lines)
        cx, cy = w * 0.5, h * 0.43
        painter.setPen(QPen(QColor(56, 217, 255, 64), 1))
        rail = float(self.rail)
        for direction in (-1, 1):
            painter.drawLine(int(cx + direction * rail), int(cy), int(cx + direction * (rail + 84)), int(cy))
            for k in range(1, 6):
                x = int(cx + direction * (rail + k * 15))
                painter.drawLine(x, int(cy - 6), x, int(cy + 6))
        # small centre cross ticks
        painter.setPen(QPen(QColor(56, 217, 255, 90), 1))
        painter.drawLine(int(cx), int(cy - rail), int(cx), int(cy - rail - 22))
        painter.drawLine(int(cx), int(cy + rail), int(cx), int(cy + rail + 22))

        # progress rail
        x0, x1 = 64, w - 64
        y = h - 92
        painter.setPen(QPen(QColor(56, 217, 255, 46), 1))
        painter.drawLine(x0, y, x1, y)
        fill_x = int(x0 + (x1 - x0) * max(0.0, min(1.0, self.progress)))
        painter.setPen(QPen(QColor("#38d9ff"), 2))
        painter.drawLine(x0, y, fill_x, y)
        # head marker
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#eafcff"))
        painter.drawRect(fill_x - 2, y - 4, 4, 8)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        # tick marks
        for i in range(61):
            xx = x0 + (x1 - x0) * i / 60
            lit = (i / 60) <= self.progress
            painter.setPen(QPen(QColor(56, 217, 255, 150 if lit else 42), 1))
            painter.drawLine(int(xx), y + 8, int(xx), y + (16 if i % 5 == 0 else 12))

        # percentage + phase text
        font = QFont(DISPLAY_FONT, 40)
        font.setWeight(QFont.Weight.Bold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
        painter.setFont(font)
        painter.setPen(QColor("#eaf8ff"))
        painter.drawText(QRectF(x0, y - 62, 240, 44), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         f"{int(self.progress * 100):02d}%")
        font = QFont(MONO_FONT, 10)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 3)
        painter.setFont(font)
        painter.setPen(QColor("#7f9cb2"))
        painter.drawText(QRectF(0, y - 56, w - 64, 30), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                         "J.A.R.V.I.S. MARK Ω  //  STARTUP")

        # centred phase message under the reactor
        font = QFont(MONO_FONT, 13)
        font.setWeight(QFont.Weight.DemiBold)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 7)
        painter.setFont(font)
        painter.setPen(QColor("#9feaff"))
        painter.drawText(QRectF(0, cy + min(h * 0.32, 336), w, 30), Qt.AlignmentFlag.AlignCenter, self.message)

        # bottom hint
        font = QFont(MONO_FONT, 9)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 2)
        painter.setFont(font)
        painter.setPen(QColor("#4f6c82"))
        painter.drawText(QRectF(0, h - 48, w, 20), Qt.AlignmentFlag.AlignCenter, "CLICK OR PRESS ANY KEY TO SKIP")
        painter.end()


class BootScreen(QDialog):
    """Frameless full-screen boot animation.  Call ``start()`` then ``exec()``."""

    def __init__(self, info: Iterable[tuple[str, str]] | None = None, parent=None, duration_ms: int = 5200):
        super().__init__(parent)
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setModal(True)
        self.setWindowTitle("J.A.R.V.I.S. MARK OMEGA")
        self._duration = max(1500, int(duration_ms))
        self._elapsed = 0.0
        self._lines = list(info or [("CORE SERVICES", "ONLINE"), ("MONITOR", "LIVE")])
        self._shown = 0
        self._finishing = False
        self._skipped = False
        self._reactor_state = ""

        self.canvas = _BootCanvas(self)
        self.reactor = ReactorView(self, min_size=(240, 240))
        self.reactor.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.reactor.setStyleSheet("background: transparent; border: none;")
        self.reactor.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        self.reactor.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.log = QLabel(self)
        self.log.setObjectName("BootLog")
        self.log.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.log.setTextFormat(Qt.TextFormat.RichText)
        self.log.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom)
        self.log.setStyleSheet('background: transparent; color: #9fc6dd; font-family: "Cascadia Mono", "Consolas", monospace; font-size: 14px;')

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)
        self._fade = QPropertyAnimation(self, b"windowOpacity", self)
        self._fade.setStartValue(1.0)
        self._fade.setEndValue(0.0)
        self._fade.setEasingCurve(QEasingCurve.Type.InQuad)
        self._fade.finished.connect(self._done)

    # -- lifecycle ---------------------------------------------------
    def start(self) -> None:
        self.setWindowOpacity(1.0)
        screen = self.screen() or self.screen()
        if screen is not None:
            self.setGeometry(screen.geometry())
        self.showFullScreen()
        self.raise_()
        self.activateWindow()
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        self._set_reactor("thinking")
        self._timer.start()

    def _done(self) -> None:
        self._timer.stop()
        self.accept()

    def _finish(self, skipped: bool = False) -> None:
        if self._finishing:
            return
        self._finishing = True
        self._skipped = skipped
        self._shown = len(self._lines)
        self.log.setText(self._log_html(welcome=True))
        self.canvas.progress = 1.0
        self.canvas.message = "ALL SYSTEMS ONLINE"
        self.canvas.update()
        self._set_reactor("idle")
        self._fade.setDuration(140 if skipped else 460)
        QTimer.singleShot(40 if skipped else 620, self._start_fade)

    def _start_fade(self) -> None:
        if self.isVisible():
            self._fade.start()

    def skip(self) -> None:
        if not self._finishing:
            self._skipped = True
            self._finish(skipped=True)

    # -- input -------------------------------------------------------
    def mousePressEvent(self, event) -> None:
        self.skip()
        event.accept()

    def keyPressEvent(self, event) -> None:
        self.skip()
        event.accept()

    # -- painting helpers -------------------------------------------
    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        w, h = self.width(), self.height()
        self.canvas.setGeometry(0, 0, w, h)
        side = int(max(280, min(w * 0.62, h * 0.86, 900)))
        cx, cy = w // 2, int(h * 0.43)
        self.reactor.setGeometry(cx - side // 2, cy - side // 2, side, side)
        self.canvas.rail = side * 0.31
        log_w = int(max(340, min(w * 0.38, 620)))
        log_h = 250
        self.log.setGeometry(64, h - 92 - 108 - log_h, log_w, log_h)

    def _set_reactor(self, state: str) -> None:
        if state != self._reactor_state:
            self._reactor_state = state
            self.reactor.set_state(state)

    def _log_html(self, welcome: bool) -> str:
        rows = ['<table cellspacing="0" cellpadding="0">']
        for label, value in self._lines[:self._shown]:
            color = _value_color(value)
            rows.append(
                '<tr>'
                '<td style="color:#38d9ff; padding-right:6px;">&gt;</td>'
                '<td style="color:#7f9cb2; padding-right:16px;">' + label + '</td>'
                '<td style="color:#33506a; padding-right:16px;">·············</td>'
                '<td style="color:' + color + '; font-weight:700;">' + value + '</td>'
                '</tr>'
            )
        if welcome:
            rows.append(
                '<tr><td></td><td colspan="3" style="color:#f4fcff; font-weight:700; padding-top:7px;">'
                'WELCOME BACK, SIR.</td></tr>'
            )
        rows.append('</table>')
        return "".join(rows)

    # -- animation ---------------------------------------------------
    def _tick(self) -> None:
        if self._finishing:
            return
        self._elapsed += self._timer.interval()
        progress = min(1.0, self._elapsed / self._duration)
        self.canvas.progress = progress

        total = len(self._lines)
        shown = 0
        for i in range(total):
            threshold = 0.05 + (0.68 * i / max(1, total - 1)) if total > 1 else 0.05
            if progress >= threshold:
                shown = i + 1
        welcome = progress >= 0.86
        if shown != self._shown or (welcome and not getattr(self, "_welcome_shown", False)):
            self._shown = shown
            self._welcome_shown = welcome
            self.log.setText(self._log_html(welcome=welcome))

        message = "ALL SYSTEMS ONLINE"
        for limit, text in _BOOT_MESSAGES:
            if progress < limit:
                message = text
                break
        self.canvas.message = message
        self.canvas.update()
        self._set_reactor("thinking" if progress < 0.84 else "listening")

        if progress >= 1.0:
            self._finish()
