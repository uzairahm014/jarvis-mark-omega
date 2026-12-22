"""Quick real-display smoke for the Earth page."""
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
    window._navigate("earth")

    def grab():
        pixmap = app.primaryScreen().grabWindow(window.winId())
        pixmap.save(str(out_dir / "earth.png"))
        print("GRABBED earth", pixmap.width(), pixmap.height())
        window.earth_page.earth.focus_place("London")
        QTimer.singleShot(6000, grab2)

    def grab2():
        pixmap = app.primaryScreen().grabWindow(window.winId())
        pixmap.save(str(out_dir / "earth_london.png"))
        window.close()
        app.quit()

    QTimer.singleShot(7000, grab)
    QTimer.singleShot(40000, app.quit)
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
