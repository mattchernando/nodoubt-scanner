"""Scanning from the preview: Auto and Manual capture, auto-add, and waiting for a pick."""

from __future__ import annotations

import pytest
from PySide6.QtCore import QSettings

from nodoubt_scanner.recognition.matcher import Recognition
from nodoubt_scanner.recognition.textparse import CollectorInfo
from nodoubt_scanner.session import Session
from nodoubt_scanner.settings_store import SettingsStore
from nodoubt_scanner.sku_map import SkuMap
from nodoubt_scanner.ui.main_window import MainWindow
from tests.fakes import FakeCamera
from tests.test_recognition_detect import _card, _frame


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


class FakeRecognizer:
    def __init__(self, result: Recognition):
        self.result = result
        self.images = []

    def recognize(self, image) -> Recognition:
        self.images.append(image)
        return self.result


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _window(qapp, db, catalog, tmp_path, result: Recognition, *, with_card: bool = True):
    camera = FakeCamera()
    if with_card:
        camera.frame = _frame(_card(), 6)
    recognizer = FakeRecognizer(result)
    window = MainWindow(
        catalog,
        SkuMap(db),
        Session(),
        camera,
        SettingsStore(db),
        auto_refresh=False,
        qt_settings=QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat),
        recognizer=recognizer,
        scan_async=False,
    )
    clock = Clock()
    window.scan._clock = clock
    return window, recognizer, clock


def _official(catalog):
    return catalog.get_by_set_code_and_number("tla", "92")


def test_manual_scan_adds_a_confident_match(qapp, db, catalog, tmp_path):
    card = _official(catalog)
    result = Recognition(card=card, candidates=[card], confidence=0.97)
    window, recognizer, _clock = _window(qapp, db, catalog, tmp_path, result)
    try:
        window.scan.toggle_mode()
        assert not window.scan.auto
        window._refresh_preview()
        assert window.session.rows == []
        window.scan.capture()
        assert len(recognizer.images) == 1
        assert recognizer.images[0].shape[0] > recognizer.images[0].shape[1]
        assert [row.name for row in window.session.rows] == ["Corrupt Court Official"]
        assert not window.session.rows[0].low_confidence
    finally:
        window.close()


def test_unsure_match_waits_for_a_pick(qapp, db, catalog, tmp_path):
    first = _official(catalog)
    second = catalog.get_by_set_code_and_number("tla", "93")
    result = Recognition(
        card=first, candidates=[first, second], confidence=0.5, title="Corrupt Court Official"
    )
    window, _recognizer, _clock = _window(qapp, db, catalog, tmp_path, result)
    try:
        window.scan.toggle_mode()
        window._refresh_preview()
        window.scan.capture()
        assert window.session.rows == []
        assert window.results.count() == 2
        assert window.results.currentRow() == 0
        assert window.results.property("attention") == "true"
        assert window.scan.pending is result
        window.results.setCurrentRow(1)
        window._add_selected()
        assert [row.collector_number for row in window.session.rows] == ["93"]
        assert window.scan.pending is None
        assert window.results.property("attention") == "false"
    finally:
        window.close()


def test_scanned_language_reaches_the_row(qapp, db, catalog, tmp_path):
    card = _official(catalog)
    result = Recognition(
        card=card, candidates=[card], confidence=0.95, collector=CollectorInfo(language="ja")
    )
    window, _recognizer, _clock = _window(qapp, db, catalog, tmp_path, result)
    try:
        window.scan.toggle_mode()
        window._refresh_preview()
        window.scan.capture()
        assert window.session.rows[0].language == "ja"
    finally:
        window.close()


def test_auto_mode_scans_once_when_the_card_is_still(qapp, db, catalog, tmp_path):
    card = _official(catalog)
    result = Recognition(card=card, candidates=[card], confidence=0.97)
    window, recognizer, clock = _window(qapp, db, catalog, tmp_path, result)
    try:
        assert window.scan.auto
        for now in (0.0, 0.2, 0.4):
            clock.now = now
            window._refresh_preview()
        assert recognizer.images == []
        clock.now = 0.7
        window._refresh_preview()
        assert len(recognizer.images) == 1
        for now in (1.0, 2.0, 5.0):
            clock.now = now
            window._refresh_preview()
        assert len(recognizer.images) == 1
        assert window.session.rows[0].quantity == 1
    finally:
        window.close()


def test_unrecognized_card_adds_nothing(qapp, db, catalog, tmp_path):
    result = Recognition(reason="No readable title or collector number.")
    window, _recognizer, _clock = _window(qapp, db, catalog, tmp_path, result)
    try:
        window.scan.toggle_mode()
        window._refresh_preview()
        window.scan.capture()
        assert window.session.rows == []
        assert window.scan.pending is None
        assert "Not recognized" in window._status_label.text()
    finally:
        window.close()


def test_scan_without_a_card_says_so(qapp, db, catalog, tmp_path):
    result = Recognition()
    window, recognizer, _clock = _window(qapp, db, catalog, tmp_path, result, with_card=False)
    try:
        window.scan.toggle_mode()
        window._refresh_preview()
        window.scan.capture()
        assert recognizer.images == []
        assert "No card found" in window._status_label.text()
    finally:
        window.close()


def test_mode_button_and_scan_buttons_are_in_the_window(qapp, db, catalog, tmp_path):
    window, _recognizer, _clock = _window(qapp, db, catalog, tmp_path, Recognition())
    try:
        assert window.scan.mode_button.text() == "Capture: Auto"
        window.scan.mode_button.click()
        assert window.scan.mode_button.text() == "Capture: Manual"
        assert window.scan.scan_button.parent() is not None
    finally:
        window.close()
