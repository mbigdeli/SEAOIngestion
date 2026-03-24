"""Qt application bootstrap: logging, environment check, main window."""

from __future__ import annotations

import logging
import sys

from PySide6.QtWidgets import QApplication, QDialog

from adapters.logging_config import setup_file_logging
from infrastructure.config.paths import app_log_file


def run_application() -> int:
    setup_file_logging(app_log_file())
    log = logging.getLogger(__name__)
    log.info("Starting SEAO Desktop Ingestion Manager")

    app = QApplication(sys.argv)
    app.setApplicationName("SEAO Desktop Ingestion Manager")
    app.setOrganizationName("SEAO")

    from ui.windows.environment_setup_dialog import EnvironmentSetupDialog

    setup = EnvironmentSetupDialog()
    if setup.exec() != QDialog.DialogCode.Accepted:
        log.info("User cancelled environment setup; exiting.")
        return 0

    from ui.windows.main_window import MainWindow

    win = MainWindow()
    win.show()
    return app.exec()
