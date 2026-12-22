"""Real-display UI smoke test: opens the window briefly and captures the composited window.

Usage: python scripts/ui_real_smoke.py <output_dir>
The window is shown for a few seconds with very low opacity so it does not disturb the desktop.
"""
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QCoreApplication, Qt, QTimer  # noqa: E402

QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.bootstrap import JarvisContext  # noqa: E402
from app.config.settings import Settings  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.theme import QSS  # noqa: E402
from app.voice.service import VoiceService  # noqa: E402


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.gettempdir()) / "jarvis_real_smoke"
    out_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings()
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    ctx = JarvisContext(settings)
    voice = VoiceService(settings, ctx.permissions, ctx.router)
    ctx.attach_voice(voice)
    window = MainWindow(ctx)
    window.resize(1500, 930)
    window.move(30, 20)
    window.show()
    ctx.start_background()
    state = {"shot": 0}

    def grab(name: str):
        screen = app.primaryScreen()
        pixmap = screen.grabWindow(window.winId())
        if pixmap.isNull() or pixmap.width() < 50:
            dpr = window.devicePixelRatioF()
            pixmap = screen.grabWindow(0, int(window.x() * dpr), int(window.y() * dpr), int(window.width() * dpr), int(window.height() * dpr))
        pixmap.save(str(out_dir / name))
        print('GRABBED', name, pixmap.width(), pixmap.height())

    def step_earth():
        window._navigate("earth")
        QTimer.singleShot(6000, lambda: (grab("earth.png"), finish()))

    def step_command():
        window._navigate("command")
        state["shot"] = 1
        QTimer.singleShot(4500, lambda: (grab("command.png"), step_earth()))

    def finish():
        window.close()
        app.quit()

    QTimer.singleShot(2500, step_command)
    QTimer.singleShot(45000, app.quit)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
