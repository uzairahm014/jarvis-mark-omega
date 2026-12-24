"""Entry point for J.A.R.V.I.S. MARK OMEGA."""
from __future__ import annotations

import logging
import os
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

    from app import APP_NAME, __version__
    from app.bootstrap import JarvisContext
    from app.config.settings import Settings
    from app.ui.theme import QSS
    from app.ui.main_window import MainWindow
    from app.ui.views.setup_wizard import SetupWizard
    from app.voice.service import VoiceService

    settings = Settings()
    app = QApplication(sys.argv)
    app.setApplicationName("JARVIS MARK OMEGA")
    app.setApplicationVersion(__version__)
    app.setStyleSheet(QSS)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    ctx = JarvisContext(settings)
    voice = VoiceService(settings, ctx.permissions, ctx.router)
    ctx.attach_voice(voice)

    window = MainWindow(ctx)

    # Full-screen HUD boot sequence (skip with JARVIS_NO_BOOT=1 or app.boot_animation=false).
    boot_enabled = bool(settings.get("app.boot_animation", True)) and os.environ.get("JARVIS_NO_BOOT") != "1"
    if boot_enabled and os.environ.get("QT_QPA_PLATFORM", "") != "offscreen":
        # Closing the boot dialog must not end the app before the main window shows.
        previous_quit = app.quitOnLastWindowClosed()
        app.setQuitOnLastWindowClosed(False)
        try:
            from app.ui.boot_screen import BootScreen, collect_boot_info
            boot = BootScreen(collect_boot_info(ctx, voice), duration_ms=int(settings.get("app.boot_duration_ms", 5200)))
            boot.start()
            boot.exec()
        except Exception:
            logging.getLogger("jarvis").exception("Boot screen failed; starting normally")
        finally:
            app.setQuitOnLastWindowClosed(previous_quit)

    if settings.get("app.first_run", True):
        wizard = SetupWizard(ctx, window)
        wizard.exec()
        window._refresh_model_status()
        window._update_mic_status()

    window.show()
    ctx.start_background()
    if settings.get("app.auto_update", True):
        window.auto_check_updates()
    if settings.get("voice.enabled", False) and voice.engine.capturing:
        window._update_mic_status()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
