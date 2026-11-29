"""Window wiring: preview, per-camera settings, and duplicate add. No real webcam."""

import numpy as np
import pytest

from nodoubt_scanner.scryfall import ScryfallCache
from nodoubt_scanner.session import Session
from nodoubt_scanner.settings_store import SettingsStore
from nodoubt_scanner.sku_map import SkuMap
from nodoubt_scanner.ui.main_window import MainWindow, frame_to_qimage
from tests.conftest import ExplodingClient
from tests.fakes import FakeCamera


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        application = QApplication([])
    return application


def test_status_bar_shows_powered_by(qapp, db, tmp_path):
    window = _window(FakeCamera(), db, tmp_path)
    try:
        assert window.powered_by.text() == "Powered by HernandoMediaLLC"
        assert window.powered_by.parent() is not None
    finally:
        window.close()


def test_preview_shows_a_frame(qapp, db, tmp_path):
    frame = np.zeros((40, 60, 3), dtype=np.uint8)
    frame[:, :] = (10, 20, 30)
    image = frame_to_qimage(frame)
    assert image is not None
    assert image.width() == 60
    assert image.height() == 40

    fake = FakeCamera()
    fake.frame = frame
    window = _window(fake, db, tmp_path)
    try:
        window.show()
        window._refresh_preview()
        assert window.preview.pixmap() is not None
        assert window.preview.text() == ""
    finally:
        window.close()


def test_camera_settings_persist_across_restart(qapp, db, tmp_path):
    fake = FakeCamera()
    window = _window(fake, db, tmp_path)
    try:
        window.resolution.setCurrentIndex(2)
        window.exposure_auto.setChecked(False)
        window.exposure.setValue(-8)
        window.focus_auto.setChecked(False)
        window.focus.setValue(40)
        assert fake.applied is not None
        assert fake.applied.width == 1920
        assert fake.applied.exposure == -8
        assert fake.applied.exposure_auto is False
        assert fake.applied.focus == 40
    finally:
        window.close()

    fake_again = FakeCamera()
    restored = _window(fake_again, db, tmp_path)
    try:
        assert fake_again.opened == "0"
        assert fake_again.applied is not None
        assert fake_again.applied.width == 1920
        assert fake_again.applied.height == 1080
        assert fake_again.applied.exposure == -8
        assert fake_again.applied.exposure_auto is False
        assert fake_again.applied.focus == 40
        assert fake_again.applied.focus_auto is False
        assert restored.exposure.value() == -8
        assert restored.exposure_auto.isChecked() is False
        assert restored.focus.value() == 40
        assert restored.resolution.currentData() == "1920x1080"
    finally:
        restored.close()


def test_settings_are_saved_per_camera(qapp, db, tmp_path):
    fake = FakeCamera()
    window = _window(fake, db, tmp_path)
    try:
        window.exposure_auto.setChecked(False)
        window.exposure.setValue(-8)
        window.camera_combo.setCurrentIndex(1)
        assert fake.opened == "1"
        assert window.exposure_auto.isChecked() is True
        window.exposure_auto.setChecked(False)
        window.exposure.setValue(-3)
        window.camera_combo.setCurrentIndex(0)
        assert window.exposure.value() == -8
        assert window.exposure_auto.isChecked() is False
        window.camera_combo.setCurrentIndex(1)
        assert window.exposure.value() == -3
    finally:
        window.close()


def test_name_search_lists_a_printing(qapp, db, catalog):
    fake = FakeCamera()
    window = MainWindow(
        catalog,
        SkuMap(db),
        Session(),
        fake,
        SettingsStore(db),
        auto_refresh=False,
    )
    try:
        window.search_box.setText("yangchen")
        window._search()
        assert window.results.count() == 1
        assert window.results.item(0).text().startswith(
            "The Legend of Yangchen // Avatar Yangchen"
        )
    finally:
        window.close()


def test_manual_add_merges_a_duplicate_in_the_table(qapp, db, catalog):
    fake = FakeCamera()
    window = MainWindow(
        catalog,
        SkuMap(db),
        Session(),
        fake,
        SettingsStore(db),
        auto_refresh=False,
    )
    try:
        card = catalog.get_by_set_code_and_number("tla", "92")
        assert card is not None
        window.bin.setCurrentText("3")
        window.language.setCurrentText("en")
        window.add_printing(card)
        window.add_printing(card)
        assert len(window.session.rows) == 1
        assert window.session.rows[0].quantity == 2
        assert window.session.rows[0].bin == "3"
        assert window.table.rowCount() == 1
        assert window.table.cellWidget(0, 5).value() == 2
        assert window.count_label.text() == "Rows: 1    Cards: 2"
    finally:
        window.close()


def _window(camera, db, tmp_path):
    catalog = ScryfallCache(db, ExplodingClient(), tmp_path / "images")
    return MainWindow(
        catalog,
        SkuMap(db),
        Session(),
        camera,
        SettingsStore(db),
        auto_refresh=False,
    )


def test_closing_the_window_ends_the_event_loop(qapp, db, tmp_path):
    from PySide6.QtCore import QTimer

    # With Qt's own quit-on-close turned off, only the window can end the loop.
    before = qapp.quitOnLastWindowClosed()
    qapp.setQuitOnLastWindowClosed(False)
    window = _window(FakeCamera(), db, tmp_path)
    try:
        window.show()
        QTimer.singleShot(0, window.close)
        guard = QTimer()
        guard.setSingleShot(True)
        guard.timeout.connect(lambda: qapp.exit(99))
        guard.start(5000)
        assert qapp.exec() == 0
        guard.stop()
    finally:
        qapp.setQuitOnLastWindowClosed(before)
        window.close()
