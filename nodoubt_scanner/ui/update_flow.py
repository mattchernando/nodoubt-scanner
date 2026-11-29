"""Check for updates, then hand the install to the updater.

A startup check only sets a status hint. The Check for updates button is
allowed to show a dialog. Neither path installs while the camera is open,
and a network failure does not raise.

Only one download runs at a time. A second request while one is running is
ignored, the button is disabled, and progress is shown, because the zip is
large and a silent wait looks like nothing happened.
"""

from __future__ import annotations

import logging
import os

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox

from nodoubt_scanner.paths import install_dir, is_frozen
from nodoubt_scanner.updates import (
    CAPTURE_DEFER_MESSAGE,
    UpdateCheck,
    capture_is_running,
    check_for_update,
    download_verified_release,
    install_block_reason,
    quiet_notice,
)
from nodoubt_scanner.updates import UpdateError
from nodoubt_scanner.updater import UpdaterError, spawn_updater
from nodoubt_scanner.version import about_text

logger = logging.getLogger(__name__)


class _CheckThread(QThread):
    result_ready = Signal(object)

    def run(self) -> None:
        try:
            result = check_for_update()
        except Exception as exc:
            logger.info("Update check stopped (%s)", type(exc).__name__)
            result = UpdateCheck(
                state="error",
                current="",
                message="The update check failed. Nothing was installed.",
            )
        self.result_ready.emit(result)


class _DownloadThread(QThread):
    downloaded = Signal(str)
    failed = Signal(str)
    progressed = Signal(int, int)

    def __init__(self, release, parent=None):
        # The parent keeps the thread object alive until Qt deletes it. A
        # running QThread that Python garbage-collects aborts the app.
        super().__init__(parent)
        self.release = release
        self._percent = -1
        self._cancelled = False

    def cancel(self) -> None:
        """Stop at the next chunk. Used when the window closes mid-download."""
        self._cancelled = True

    def _progress(self, received: int, total: int) -> None:
        if self._cancelled:
            raise UpdateError("The update download was cancelled.")
        percent = int(received * 100 / total) if total else 0
        if percent != self._percent:
            self._percent = percent
            self.progressed.emit(percent, total)

    def run(self) -> None:
        from nodoubt_scanner.paths import app_data_dir

        try:
            path = download_verified_release(
                self.release, app_data_dir() / "updates", progress=self._progress
            )
        except UpdateError as exc:
            self.failed.emit(str(exc))
            return
        except Exception as exc:
            logger.info("Update download stopped (%s)", type(exc).__name__)
            self.failed.emit(f"The update could not be downloaded ({type(exc).__name__}).")
            return
        self.downloaded.emit(str(path))


class UpdateController:
    def __init__(self, window):
        self.window = window
        self._check_thread: _CheckThread | None = None
        self._download_thread: _DownloadThread | None = None
        self._interactive = False
        self.notice = QLabel("")
        self.notice.setObjectName("statusText")
        self.notice.setContentsMargins(0, 0, 12, 0)

    def install(self) -> None:
        help_menu = self.window.title_bar.help_menu
        check_action = help_menu.addAction("Check for updates…")
        check_action.setObjectName("actionCheckForUpdates")
        check_action.triggered.connect(self.check_now)
        about_action = help_menu.addAction("About NoDoubt Scanner")
        about_action.setObjectName("actionAbout")
        about_action.triggered.connect(self.show_about)
        # Index 0 keeps the update hint to the left of the Powered by label.
        self.window.statusBar().insertPermanentWidget(0, self.notice)

    def show_about(self) -> None:
        QMessageBox.information(self.window, "About NoDoubt Scanner", about_text())

    def start_quiet_check(self) -> None:
        self._start_check(interactive=False)

    def is_downloading(self) -> bool:
        return self._download_thread is not None and self._download_thread.isRunning()

    def check_now(self) -> None:
        if self.is_downloading():
            self.window.show_status("The update is already downloading. Please wait.")
            return
        if capture_is_running(self.window.camera):
            QMessageBox.information(self.window, "Update deferred", CAPTURE_DEFER_MESSAGE)
            return
        self._start_check(interactive=True)

    def shutdown(self) -> None:
        download = self._download_thread
        if download is not None and download.isRunning():
            download.cancel()
            download.wait(15000)
        check = self._check_thread
        if check is not None and check.isRunning():
            check.wait(2000)

    def _start_check(self, *, interactive: bool) -> None:
        if self._check_thread is not None and self._check_thread.isRunning():
            if interactive:
                self.window.show_status("Already checking for updates")
            return
        self._interactive = interactive
        thread = _CheckThread(self.window)
        thread.result_ready.connect(self._on_check)
        self._check_thread = thread
        self.window._update_thread = thread
        thread.start()

    def _on_check(self, result: UpdateCheck) -> None:
        if getattr(self.window, "_closing", False):
            return
        notice = quiet_notice(result)
        self.notice.setText(notice or "")
        if not self._interactive:
            return
        if result.state == "available" and result.release is not None:
            self._prompt_install(result)
            return
        if result.state == "rate_limited":
            QMessageBox.warning(self.window, "Update", result.message)
            return
        QMessageBox.information(self.window, "Update", result.message)

    def _prompt_install(self, result: UpdateCheck) -> None:
        if capture_is_running(self.window.camera):
            QMessageBox.information(self.window, "Update deferred", CAPTURE_DEFER_MESSAGE)
            return
        block = install_block_reason(
            frozen=is_frozen(),
            install_override=bool(os.environ.get("NODOUBT_INSTALL_DIR")),
            capture_running=False,
            install_dir=install_dir(),
        )
        if block:
            QMessageBox.information(self.window, "Update", f"{result.message}\n\n{block}")
            return
        answer = QMessageBox.question(
            self.window,
            "Update",
            f"{result.message}\n\nDownload and install it now?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        if not self._offer_save():
            return
        if capture_is_running(self.window.camera):
            QMessageBox.information(self.window, "Update deferred", CAPTURE_DEFER_MESSAGE)
            return
        self._download(result.release)

    def _offer_save(self) -> bool:
        rows = getattr(self.window.session, "rows", [])
        if not rows:
            return True
        box = QMessageBox(self.window)
        box.setWindowTitle("Save session")
        box.setText("Save the current session before updating?")
        box.setInformativeText("Save uses Export CSVs. Cancel keeps this version.")
        save_button = box.addButton("Save…", QMessageBox.ButtonRole.AcceptRole)
        skip_button = box.addButton("Don't save", QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save_button:
            return bool(self.window._export())
        if clicked is skip_button:
            return True
        return False

    def _download(self, release) -> None:
        if self.is_downloading():
            self.window.show_status("The update is already downloading. Please wait.")
            return
        thread = _DownloadThread(release, self.window)
        thread.downloaded.connect(self._on_downloaded)
        thread.failed.connect(self._on_download_failed)
        thread.progressed.connect(self._on_progress)
        thread.finished.connect(thread.deleteLater)
        self._download_thread = thread
        self.window._download_thread = thread
        self._set_downloading(True)
        self.window.show_status("Downloading update. This can take a few minutes…")
        thread.start()

    def _set_downloading(self, active: bool) -> None:
        button = getattr(self.window, "update_button", None)
        if button is None:
            return
        button.setEnabled(not active)
        button.setText("Downloading update…" if active else "Check for updates")

    def _on_progress(self, percent: int, total: int) -> None:
        if getattr(self.window, "_closing", False):
            return
        if total:
            megabytes = total / (1024 * 1024)
            self.window.show_status(f"Downloading update: {percent}% of {megabytes:.0f} MB")
            self.window.update_button.setText(f"Downloading {percent}%")
        else:
            self.window.show_status("Downloading update…")

    def _on_download_failed(self, message: str) -> None:
        self._download_thread = None
        if getattr(self.window, "_closing", False):
            return
        self._set_downloading(False)
        self.window.show_status("Update was not installed")
        QMessageBox.warning(self.window, "Update", message)

    def _on_downloaded(self, zip_path: str) -> None:
        self._download_thread = None
        if getattr(self.window, "_closing", False):
            return
        self._set_downloading(False)
        self.window.show_status("Update downloaded and verified. Installing…")
        if capture_is_running(self.window.camera):
            QMessageBox.information(self.window, "Update deferred", CAPTURE_DEFER_MESSAGE)
            return
        from pathlib import Path

        try:
            spawn_updater(Path(zip_path), install_dir())
        except (UpdaterError, OSError) as exc:
            QMessageBox.critical(self.window, "Update", str(exc))
            return
        self.window.close()
        app = QApplication.instance()
        if app is not None:
            app.quit()
