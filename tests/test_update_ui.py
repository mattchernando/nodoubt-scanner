"""Update button defers while the camera is open. About shows the version."""

import pytest

from nodoubt_scanner.scryfall import ScryfallCache
from nodoubt_scanner.session import Session
from nodoubt_scanner.settings_store import SettingsStore
from nodoubt_scanner.sku_map import SkuMap
from nodoubt_scanner.ui.main_window import MainWindow
from nodoubt_scanner.version import about_text, current_version
from tests.conftest import ExplodingClient
from tests.fakes import FakeCamera


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        application = QApplication([])
    return application


def _window(db, tmp_path):
    catalog = ScryfallCache(db, ExplodingClient(), tmp_path / "images")
    return MainWindow(
        catalog,
        SkuMap(db),
        Session(),
        FakeCamera(),
        SettingsStore(db),
        auto_refresh=False,
    )


def test_update_is_deferred_while_the_camera_is_open(qapp, db, tmp_path, monkeypatch):
    messages: list[tuple] = []

    def information(*args, **kwargs):
        messages.append(args)
        return 0

    monkeypatch.setattr("nodoubt_scanner.ui.update_flow.QMessageBox.information", information)
    window = _window(db, tmp_path)
    try:
        assert window.camera.is_open()
        window.update_button.click()
        assert messages
        text = str(messages[0][2])
        assert "camera" in text.lower()
        assert "deferred" in text.lower()
    finally:
        window.close()


def test_about_dialog_includes_the_version(qapp, db, tmp_path, monkeypatch):
    messages: list[tuple] = []
    monkeypatch.setattr(
        "nodoubt_scanner.ui.update_flow.QMessageBox.information",
        lambda *args, **kwargs: messages.append(args),
    )
    window = _window(db, tmp_path)
    try:
        window.update_controller.show_about()
    finally:
        window.close()
    blob = " ".join(str(part) for part in messages[0])
    assert current_version() in blob
    assert "0.1.0" in blob
    assert about_text() in blob or current_version() in blob


def test_post_update_check_uses_self_check(monkeypatch):
    monkeypatch.setattr("nodoubt_scanner.self_check.self_check", lambda: 7)
    from nodoubt_scanner.app import main

    assert main(["nodoubt", "--post-update-check"]) == 7


def test_a_second_download_request_is_ignored_while_one_runs(qapp, db, tmp_path, monkeypatch):
    import threading

    from nodoubt_scanner.ui import update_flow
    from nodoubt_scanner.updates import Release, ReleaseAsset

    started = []
    release_download = threading.Event()

    def slow_download(release, dest_dir, *, progress=None):
        started.append(release)
        progress(50, 100)
        release_download.wait(10)
        return tmp_path / "NoDoubtScanner-win64.zip"

    spawned = []
    monkeypatch.setattr(update_flow, "download_verified_release", slow_download)
    monkeypatch.setattr(update_flow, "spawn_updater", lambda *args: spawned.append(args))
    monkeypatch.setattr(update_flow, "capture_is_running", lambda camera: False)
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(tmp_path / "data"))
    window = _window(db, tmp_path)
    try:
        controller = window.update_controller
        release = Release(
            tag="v9.9.9",
            version="9.9.9",
            zip_asset=ReleaseAsset("NoDoubtScanner-win64.zip", "http://example.test/zip"),
            sha_asset=None,
        )
        controller._download(release)
        first = controller._download_thread
        assert first is not None
        assert not window.update_button.isEnabled()
        controller._download(release)
        controller.check_now()
        assert controller._download_thread is first
        for _ in range(200):
            qapp.processEvents()
            if started and window.update_button.text() == "Downloading 50%":
                break
            first.wait(10)
        assert len(started) == 1
        assert window.update_button.text() == "Downloading 50%"
        assert "already downloading" in window._status_label.text() or "50%" in window._status_label.text()
        release_download.set()
        first.wait(5000)
        for _ in range(50):
            qapp.processEvents()
        assert len(spawned) == 1
    finally:
        release_download.set()
        window.close()
