"""Theme tokens and the saved Dark / Light / Monokai choice."""

import pytest
from PySide6.QtCore import QSettings
from PySide6.QtGui import QFontDatabase

from nodoubt_scanner.resources import fonts_root
from nodoubt_scanner.scryfall import ScryfallCache
from nodoubt_scanner.session import Session
from nodoubt_scanner.settings_store import SettingsStore
from nodoubt_scanner.sku_map import SkuMap
from nodoubt_scanner.ui.fonts import load_application_fonts
from nodoubt_scanner.ui.main_window import MainWindow
from nodoubt_scanner.ui.theme import (
    DEFAULT_THEME,
    THEME_KEY,
    THEMES,
    TOKEN_KEYS,
    build_stylesheet,
    current_name,
    load_theme_name,
    open_settings,
)
from tests.conftest import ExplodingClient
from tests.fakes import FakeCamera


@pytest.fixture
def qapp():
    from PySide6.QtWidgets import QApplication

    application = QApplication.instance()
    if application is None:
        application = QApplication([])
    return application


def test_theme_setting_persists_across_reload(qapp, db, tmp_path):
    ini = tmp_path / "nodoubt-ui.ini"
    fresh = open_settings(ini)
    assert load_theme_name(fresh) == DEFAULT_THEME == "dark"
    assert fresh.value(THEME_KEY) is None

    window = _window(db, tmp_path, fresh)
    try:
        assert window.title_bar.theme_switch.current() == "dark"
        window.title_bar.theme_switch.buttons["light"].click()
        assert window.title_bar.theme_switch.current() == "light"
        assert current_name() == "light"
    finally:
        window.close()

    reloaded = open_settings(ini)
    assert str(reloaded.value(THEME_KEY)) == "light"
    assert load_theme_name(reloaded) == "light"

    again = _window(db, tmp_path, open_settings(ini))
    try:
        assert again.title_bar.theme_switch.current() == "light"
        assert load_theme_name(again._qt_settings) == "light"
    finally:
        again.close()


def test_unknown_theme_value_is_dark(qapp, tmp_path):
    ini = tmp_path / "bad.ini"
    settings = open_settings(ini)
    settings.setValue(THEME_KEY, "solarized")
    settings.sync()
    assert load_theme_name(open_settings(ini)) == "dark"


def test_every_theme_defines_every_token():
    assert set(THEMES) == {"dark", "light", "monokai"}
    for name, tokens in THEMES.items():
        assert list(tokens) == list(TOKEN_KEYS), name
        for key, value in tokens.items():
            assert value.startswith("#") and len(value) == 7, f"{name}.{key}"
    assert THEMES["dark"]["accent"] == "#1C7A8C"
    assert THEMES["dark"]["accent-text"] == "#FFFFFF"
    assert THEMES["light"]["accent"] == "#164656"
    assert THEMES["light"]["focus"] == "#1C7A8C"
    monokai = THEMES["monokai"]
    assert monokai["bg"] == "#272822"
    assert monokai["text"] == "#F8F8F2"
    assert monokai["accent"] == "#A6E22E"
    assert monokai["accent-text"] == "#272822"
    assert monokai["focus"] == "#66D9EF"
    assert monokai["text-muted"] == "#B2AC8F"
    assert monokai["danger"] == "#FF6B9D"
    assert monokai["flagged-bg"] == "#4D4C32"
    assert monokai["flagged-text"] == "#E6DB74"
    assert monokai["flagged-bar"] == "#E6DB74"
    assert monokai["chip-bg"] == "#2E2D1C"
    assert monokai["chip-text"] == "#E6DB74"


def test_stylesheet_uses_one_template_and_a_two_pixel_focus_ring(qapp):
    for name, tokens in THEMES.items():
        sheet = build_stylesheet(name)
        for key, value in tokens.items():
            assert value in sheet, f"{name} missing {key}"
        assert f"2px solid {tokens['focus']}" in sheet
        assert "{accent}" not in sheet
        assert "{flagged-bg}" not in sheet


def test_bundled_fonts_include_ofl_licenses():
    root = fonts_root()
    expected = (
        "inter/Inter-Regular.ttf",
        "inter/Inter-Medium.ttf",
        "inter/Inter-SemiBold.ttf",
        "inter/Inter-Bold.ttf",
        "inter/OFL.txt",
        "jetbrains-mono/JetBrainsMono-Regular.ttf",
        "jetbrains-mono/JetBrainsMono-Medium.ttf",
        "jetbrains-mono/OFL.txt",
    )
    for relative in expected:
        assert (root / relative).is_file(), relative
    for folder in ("inter", "jetbrains-mono"):
        text = (root / folder / "OFL.txt").read_text(encoding="utf-8")
        assert "SIL OPEN FONT LICENSE" in text


def test_bundled_fonts_register_with_qt(qapp):
    load_application_fonts()
    families = set(QFontDatabase.families())
    assert "Inter" in families
    assert "JetBrains Mono" in families


def _window(db, tmp_path, qt_settings: QSettings) -> MainWindow:
    catalog = ScryfallCache(db, ExplodingClient(), tmp_path / "images")
    return MainWindow(
        catalog,
        SkuMap(db),
        Session(),
        FakeCamera(),
        SettingsStore(db),
        auto_refresh=False,
        qt_settings=qt_settings,
    )
