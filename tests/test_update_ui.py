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
