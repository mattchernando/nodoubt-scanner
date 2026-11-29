"""Launch the desktop app."""

from __future__ import annotations

import logging
import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from nodoubt_scanner.camera import OpenCVCamera
from nodoubt_scanner.paths import app_data_dir, user_data_location_error
from nodoubt_scanner.scryfall import HttpClient, ScryfallCache
from nodoubt_scanner.session import Session
from nodoubt_scanner.settings_store import SettingsStore
from nodoubt_scanner.sku_map import SkuMap
from nodoubt_scanner.ui.fonts import load_application_fonts
from nodoubt_scanner.ui.main_window import MainWindow
from nodoubt_scanner.ui.theme import SETTINGS_APP, SETTINGS_ORG


def configure_logging(data_dir: Path) -> None:
    """Log to stderr and ``%LOCALAPPDATA%\\NoDoubtScanner\\nodoubt.log``.

    A windowed PyInstaller build leaves the standard streams as None. Skip a
    stream handler in that case so startup still reaches the log file.
    """
    data_dir.mkdir(parents=True, exist_ok=True)
    handlers: list[logging.Handler] = []
    stream = sys.stderr if sys.stderr is not None else sys.stdout
    if stream is not None:
        handlers.append(logging.StreamHandler(stream))
    try:
        handlers.insert(0, logging.FileHandler(data_dir / "nodoubt.log", encoding="utf-8"))
    except OSError:
        pass
    if not handlers:
        handlers.append(logging.NullHandler())
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def main(argv: list[str] | None = None) -> int:
    args = list(sys.argv if argv is None else argv)
    if "--self-check" in args[1:] or "--post-update-check" in args[1:]:
        from nodoubt_scanner.self_check import self_check

        return self_check()
    problem = user_data_location_error()
    if problem:
        from nodoubt_scanner.self_check import write_diagnostic

        write_diagnostic(problem, error=True)
        return 1
    data_dir = app_data_dir()
    configure_logging(data_dir)
    try:
        from nodoubt_scanner.migrations import open_app_database

        database = open_app_database(data_dir / "nodoubt.db")
    except Exception as exc:
        logging.exception("Could not open the database")
        from nodoubt_scanner.self_check import write_diagnostic

        write_diagnostic(f"Could not open the database: {exc}", error=True)
        app = QApplication(args)
        from PySide6.QtWidgets import QMessageBox

        QMessageBox.critical(
            None,
            "NoDoubt Scanner",
            f"Could not open the database.\n\n{exc}",
        )
        return 1
    app = QApplication(args)
    app.setOrganizationName(SETTINGS_ORG)
    app.setApplicationName(SETTINGS_APP)
    app.setStyle("Fusion")
    load_application_fonts()
    catalog = ScryfallCache(database, HttpClient(), data_dir / "images")
    window = MainWindow(
        catalog,
        SkuMap(database),
        Session(),
        OpenCVCamera(),
        SettingsStore(database),
        auto_check_updates=True,
    )
    window.show()
    return app.exec()
