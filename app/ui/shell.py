"""The whole desktop app: one hologram window and a tray icon. There is no other interface.

Closing the hologram (Escape or Alt+F4) quits JARVIS. "Jarvis, hide" keeps it listening in the tray.
"""
from __future__ import annotations

import logging
import threading

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from .. import __version__
from ..core import updater
from ..core.events import NOTIFY, bus
from .hologram import HologramWindow

log = logging.getLogger("jarvis.shell")


def make_icon() -> QIcon:
    pixmap = QPixmap(64, 64)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    glow = QRadialGradient(32, 32, 26)
    glow.setColorAt(0, QColor("#ffffff"))
    glow.setColorAt(0.35, QColor("#4cc8ff"))
    glow.setColorAt(1, QColor("#04255e"))
    painter.setBrush(glow)
    painter.setPen(QPen(QColor("#8fe9ff"), 3))
    painter.drawEllipse(5, 5, 54, 54)
    painter.end()
    return QIcon(pixmap)


class JarvisShell(QObject):
    _window = Signal(str)            # show | hide | quit, from any thread
    _toast = Signal(str, str)

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self._closing = False
        self._window.connect(self._on_window)
        self._toast.connect(self._on_toast)
        self.tray: QSystemTrayIcon | None = None
        self.hologram = HologramWindow(ctx)
        self.hologram.setWindowIcon(make_icon())
        self.hologram.exit_requested.connect(self.quit)
        self.hologram.closed.connect(self.quit)
        self._build_tray()
        ctx.services["shell"] = self
        self._unsubscribers = [
            bus.on("jarvis.window", lambda action: self._window.emit(str(action))),
            bus.on(NOTIFY, self._on_notify),
        ]

    def _build_tray(self) -> None:
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        self.tray = QSystemTrayIcon(make_icon(), self)
        self.tray.setToolTip("J.A.R.V.I.S.")
        menu = QMenu()
        for text, slot in (("Show JARVIS", self.show), ("Quit JARVIS", self.quit)):
            action = QAction(text, menu)
            action.triggered.connect(slot)
            menu.addAction(action)
        self._menu = menu            # the tray icon does not keep its own reference
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(lambda why: self.show() if why == QSystemTrayIcon.ActivationReason.Trigger else None)
        self.tray.show()

    # -- window ------------------------------------------------------
    def show(self) -> None:
        self.hologram.show_fullscreen()

    def hide(self) -> None:
        if self.tray is not None:    # without a tray icon there would be no way back
            self.hologram.hide()

    def _on_window(self, action: str) -> None:
        if action == "quit":
            QTimer.singleShot(2500, self.quit)       # let the goodbye be heard
        elif action == "hide":
            QTimer.singleShot(1500, self.hide)
        else:
            self.show()

    def quit(self) -> None:
        if self._closing:
            return
        self._closing = True
        for unsubscribe in self._unsubscribers:
            unsubscribe()
        if self.tray is not None:
            self.tray.hide()
        self.hologram.close()
        try:
            self.ctx.shutdown()
        except Exception:
            log.exception("Shutdown error")
        QApplication.quit()

    # -- notifications: the tray shows them, so no helper program has to start ----------------
    def _on_notify(self, payload) -> None:
        if isinstance(payload, dict) and payload.get("message") and self.ctx.settings.get("app.desktop_notifications", True):
            self._toast.emit(str(payload.get("title", "J.A.R.V.I.S.")), str(payload["message"]))

    def _on_toast(self, title: str, message: str) -> None:
        if self.tray is not None:
            self.tray.showMessage(title, message, make_icon(), 6000)

    # -- updates -----------------------------------------------------
    def check_updates(self) -> None:
        """Says once that a newer version exists. Installing it needs the user's word."""
        if not updater.is_frozen():
            return

        def work() -> None:
            try:
                release = updater.check_for_update(__version__)
            except Exception as exc:
                log.info("Update check failed: %s", exc)
                return
            if release:
                bus.emit("jarvis.announce", f"Version {release['version']} of me is ready, sir. Say update yourself to install it.")

        threading.Thread(target=work, daemon=True, name="update-check").start()
