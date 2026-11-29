"""Load the bundled Inter and JetBrains Mono faces.

Windows fallbacks, when the files are missing or Qt rejects them, are Segoe UI
Variable / Segoe UI and Cascadia Mono / Consolas, as in STYLE-SPEC.md.
"""

from __future__ import annotations

from PySide6.QtGui import QFont, QFontDatabase

from nodoubt_scanner.resources import fonts_root

UI_FAMILY = "Inter"
MONO_FAMILY = "JetBrains Mono"
UI_FALLBACKS = ("Segoe UI Variable", "Segoe UI")
MONO_FALLBACKS = ("Cascadia Mono", "Consolas")

_loaded = False


def load_application_fonts() -> list[str]:
    """Register the bundled faces with ``QFontDatabase``. Safe to call twice."""
    global _loaded
    if _loaded:
        return []
    families: list[str] = []
    root = fonts_root()
    if root.is_dir():
        for path in sorted(root.rglob("*.ttf")):
            font_id = QFontDatabase.addApplicationFont(str(path))
            if font_id < 0:
                continue
            families.extend(QFontDatabase.applicationFontFamilies(font_id))
    _loaded = True
    return families


def _installed(family: str) -> bool:
    return family in set(QFontDatabase.families())


def ui_family() -> str:
    load_application_fonts()
    if _installed(UI_FAMILY):
        return UI_FAMILY
    for name in UI_FALLBACKS:
        if _installed(name):
            return name
    return UI_FAMILY


def mono_family() -> str:
    load_application_fonts()
    if _installed(MONO_FAMILY):
        return MONO_FAMILY
    for name in MONO_FALLBACKS:
        if _installed(name):
            return name
    return MONO_FAMILY


def ui_font(pixel_size: int, weight: int = 400) -> QFont:
    font = QFont(ui_family())
    font.setPixelSize(int(pixel_size))
    font.setWeight(QFont.Weight(int(weight)))
    return font


def mono_font(pixel_size: int, weight: int = 500) -> QFont:
    """JetBrains Mono (or Cascadia Mono / Consolas). Tabular figures come from the face."""
    font = QFont(mono_family())
    font.setPixelSize(int(pixel_size))
    font.setWeight(QFont.Weight(int(weight)))
    font.setStyleHint(QFont.StyleHint.Monospace)
    return font
