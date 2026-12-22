"""Off-screen UI smoke test: builds the main window, visits each page, saves screenshots.

Usage: python scripts/ui_smoke.py <output_dir>
"""
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --no-sandbox")

from PySide6.QtCore import QCoreApplication, Qt, QTimer  # noqa: E402

QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)

from PySide6.QtWidgets import QApplication  # noqa: E402

from app.bootstrap import JarvisContext  # noqa: E402
from app.config.settings import Settings  # noqa: E402
from app.ui.main_window import MainWindow  # noqa: E402
from app.ui.theme import QSS  # noqa: E402
from app.voice.service import VoiceService  # noqa: E402


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.gettempdir()) / "jarvis_ui_smoke"
    out_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings()
    app = QApplication(sys.argv)
    app.setStyleSheet(QSS)
    ctx = JarvisContext(settings)
    voice = VoiceService(settings, ctx.permissions, ctx.router)
    ctx.attach_voice(voice)
    window = MainWindow(ctx)
    window.resize(1500, 930)
    window.show()
    ctx.start_background()
    pages = ["command", "earth", "vision", "tasks", "memory", "routines", "plugins", "settings"]
    state = {"index": 0}

    def capture():
        key = pages[state["index"]]
        window.grab().save(str(out_dir / f"{state['index']}_{key}.png"))
        state["index"] += 1
        if state["index"] >= len(pages):
            print("SAVED", len(pages), "screens to", out_dir)
            window.close()
            app.quit()
            return
        window._navigate(pages[state["index"]])
        QTimer.singleShot(1800, capture)

    def start():
        # The command view first, then cycle through pages.
        QTimer.singleShot(2500, capture)

    QTimer.singleShot(3500, start)
    QTimer.singleShot(60000, app.quit)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
