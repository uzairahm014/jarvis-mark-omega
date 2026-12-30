"""Entry point for J.A.R.V.I.S. MARK OMEGA."""
from __future__ import annotations

import logging
import sys
from pathlib import Path

# Allow running as `python -m app.main` or `python app/main.py`.
ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def main() -> int:
    from PySide6.QtCore import QCoreApplication, Qt
    QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)

    from PySide6.QtWidgets import QApplication

    from app import __version__
    from app.bootstrap import JarvisContext
    from app.config.settings import Settings
    from app.ui.shell import JarvisShell
    from app.voice.service import VoiceService

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    settings = Settings()
    app = QApplication(sys.argv)
    app.setApplicationName("JARVIS MARK OMEGA")
    app.setApplicationVersion(__version__)
    app.setQuitOnLastWindowClosed(False)     # "Jarvis, hide" keeps it listening in the tray

    ctx = JarvisContext(settings)
    ctx.attach_voice(VoiceService(settings, ctx.permissions, ctx.router))
    shell = JarvisShell(ctx)
    shell.show()
    ctx.start_background()
    if settings.get("app.auto_update", True):
        shell.check_updates()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
