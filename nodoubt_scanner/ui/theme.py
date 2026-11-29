"""Dark, Light, and Monokai tokens, one QSS template, and the saved theme.

Hex values are the tables in ``design/STYLE-SPEC.md``. ``accent-subtle`` is the
only derived color stored as a token: Qt has no ``color-mix``, so the spec's
"accent at N% on surface" is baked to a solid hex.

``QSettings`` organization ``HernandoMedia``, application ``NoDoubtScanner``,
key ``ui/theme`` (``dark`` | ``light`` | ``monokai``). Missing or unknown
values are dark.
"""

from __future__ import annotations

import tempfile
from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QPalette, QPen
from PySide6.QtWidgets import QApplication

from nodoubt_scanner.ui.fonts import load_application_fonts, ui_font

SETTINGS_ORG = "HernandoMedia"
SETTINGS_APP = "NoDoubtScanner"
THEME_KEY = "ui/theme"
DEFAULT_THEME = "dark"
THEME_ORDER = ("dark", "light", "monokai")

# Every theme defines exactly these keys, in spec order.
TOKEN_KEYS = (
    "bg",
    "surface",
    "surface-2",
    "border",
    "border-strong",
    "text",
    "text-muted",
    "accent",
    "accent-hover",
    "accent-pressed",
    "accent-text",
    "accent-subtle",
    "focus",
    "danger",
    "danger-bg",
    "success",
    "success-bg",
    "flagged-bg",
    "flagged-text",
    "flagged-bar",
    "selected-row",
    "selected-flagged-bg",
    "hover-row",
    "titlebar",
    "input-bg",
    "track",
    "chip-bg",
    "chip-text",
    "disabled-bg",
    "disabled-text",
)

# Fraction of accent painted on top of surface for accent-subtle.
_ACCENT_SUBTLE_AMOUNT = {"dark": 0.18, "light": 0.10, "monokai": 0.18}

# Window-chrome colors from design/styles.css. They are not spec tokens.
CHROME = {
    "dark": {
        "caption-hover": "#243034",
        "caption-close-hover": "#C42B1C",
        "preview-well": "#0A0D0F",
        "thumb": "#F2F6F7",
    },
    "light": {
        "caption-hover": "#E6ECEE",
        "caption-close-hover": "#C42B1C",
        "preview-well": "#0A0D0F",
        "thumb": "#F2F6F7",
    },
    "monokai": {
        "caption-hover": "#3E3D32",
        "caption-close-hover": "#F92672",
        "preview-well": "#0A0D0F",
        "thumb": "#F2F6F7",
    },
}

_RAW_THEMES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#0E1417",
        "surface": "#161E22",
        "surface-2": "#1C262B",
        "border": "#2A363C",
        "border-strong": "#3A4A52",
        "text": "#E8EEF0",
        "text-muted": "#8A9BA3",
        "accent": "#1C7A8C",
        "accent-hover": "#186E7E",
        "accent-pressed": "#145A68",
        "accent-text": "#FFFFFF",
        "focus": "#4DB8C9",
        "danger": "#E07070",
        "danger-bg": "#3A2224",
        "success": "#5FBE90",
        "success-bg": "#1A2F28",
        "flagged-bg": "#3F3414",
        "flagged-text": "#F6E7B2",
        "flagged-bar": "#C4A35A",
        "selected-row": "#1A3A42",
        "selected-flagged-bg": "#343622",
        "hover-row": "#1A2428",
        "titlebar": "#12191C",
        "input-bg": "#12191C",
        "track": "#2A363C",
        "chip-bg": "#2C250E",
        "chip-text": "#F6E7B2",
        "disabled-bg": "#2A3F45",
        "disabled-text": "#7A8B90",
    },
    "light": {
        "bg": "#E8EEF0",
        "surface": "#FFFFFF",
        "surface-2": "#F3F6F7",
        "border": "#D0D8DC",
        "border-strong": "#B7C2C8",
        "text": "#142026",
        "text-muted": "#5C6E76",
        "accent": "#164656",
        "accent-hover": "#123A48",
        "accent-pressed": "#0E2F3A",
        "accent-text": "#FFFFFF",
        "focus": "#1C7A8C",
        "danger": "#B42323",
        "danger-bg": "#FDECEC",
        "success": "#1B7A4A",
        "success-bg": "#E5F5EC",
        "flagged-bg": "#F8E7A0",
        "flagged-text": "#3A2F0A",
        "flagged-bar": "#C4A35A",
        "selected-row": "#D5E8EC",
        "selected-flagged-bg": "#EDE7B7",
        "hover-row": "#EEF3F5",
        "titlebar": "#F7F9FA",
        "input-bg": "#FFFFFF",
        "track": "#D0D8DC",
        "chip-bg": "#E8D078",
        "chip-text": "#3A2F0A",
        "disabled-bg": "#D5DEE1",
        "disabled-text": "#5C6E76",
    },
    # STYLE-SPEC.md Monokai table. accent-text is #272822, never white.
    "monokai": {
        "bg": "#272822",
        "surface": "#2E2F28",
        "surface-2": "#3E3D32",
        "border": "#49483E",
        "border-strong": "#616054",
        "text": "#F8F8F2",
        "text-muted": "#B2AC8F",
        "accent": "#A6E22E",
        "accent-hover": "#92C728",
        "accent-pressed": "#7DAA22",
        "accent-text": "#272822",
        "focus": "#66D9EF",
        "danger": "#FF6B9D",
        "danger-bg": "#351E24",
        "success": "#A6E22E",
        "success-bg": "#363E23",
        "flagged-bg": "#4D4C32",
        "flagged-text": "#E6DB74",
        "flagged-bar": "#E6DB74",
        "selected-row": "#49483E",
        "selected-flagged-bg": "#3F3E2C",
        "hover-row": "#35362E",
        "titlebar": "#1F201B",
        "input-bg": "#1F201B",
        "track": "#49483E",
        "chip-bg": "#2E2D1C",
        "chip-text": "#E6DB74",
        "disabled-bg": "#3A3C2A",
        "disabled-text": "#B2AC8F",
    },
}

_current = DEFAULT_THEME


def mix_hex(foreground: str, background: str, amount: float) -> str:
    """Solid hex for ``amount`` of ``foreground`` over ``background`` (half-up)."""

    def channels(value: str) -> tuple[int, int, int]:
        text = value.lstrip("#")
        return tuple(int(text[index : index + 2], 16) for index in (0, 2, 4))  # type: ignore[return-value]

    fr, fg, fb = channels(foreground)
    br, bg, bb = channels(background)

    def channel(base: int, over: int) -> int:
        return int(base * (1.0 - amount) + over * amount + 0.5)

    return f"#{channel(br, fr):02X}{channel(bg, fg):02X}{channel(bb, fb):02X}"


def _finalize(name: str, raw: dict[str, str]) -> dict[str, str]:
    tokens = dict(raw)
    tokens["accent-subtle"] = mix_hex(
        tokens["accent"], tokens["surface"], _ACCENT_SUBTLE_AMOUNT[name]
    )
    missing = [key for key in TOKEN_KEYS if key not in tokens]
    extra = [key for key in tokens if key not in TOKEN_KEYS]
    if missing or extra:
        raise RuntimeError(f"{name} tokens missing={missing} extra={extra}")
    return {key: tokens[key] for key in TOKEN_KEYS}


THEMES: dict[str, dict[str, str]] = {
    name: _finalize(name, raw) for name, raw in _RAW_THEMES.items()
}


def current_name() -> str:
    return _current


def current_tokens() -> dict[str, str]:
    return THEMES[_current]


def open_settings(path: str | Path | None = None) -> QSettings:
    """App settings, or an ini file when ``path`` is set (tests)."""
    if path is None:
        return QSettings(SETTINGS_ORG, SETTINGS_APP)
    settings = QSettings(str(path), QSettings.Format.IniFormat)
    settings.setFallbacksEnabled(False)
    return settings


def load_theme_name(settings: QSettings | None = None) -> str:
    """Return the saved theme. Missing and unknown values are ``dark``."""
    store = open_settings() if settings is None else settings
    raw = store.value(THEME_KEY)
    if raw is None:
        return DEFAULT_THEME
    name = str(raw).strip().lower()
    if name not in THEMES:
        return DEFAULT_THEME
    return name


def save_theme_name(name: str, settings: QSettings | None = None) -> None:
    if name not in THEMES:
        raise ValueError(f"Unknown theme: {name}")
    store = open_settings() if settings is None else settings
    store.setValue(THEME_KEY, name)
    store.sync()


def chip_border(tokens: dict[str, str] | None = None) -> str:
    """1px chip hairline: flagged-bar at 45% on chip-bg."""
    colors = current_tokens() if tokens is None else tokens
    return mix_hex(colors["flagged-bar"], colors["chip-bg"], 0.45)


def _icon_dir() -> Path:
    path = Path(tempfile.gettempdir()) / "nodoubt-scanner" / "icons"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _save_image(path: Path, image: QImage) -> str:
    image.save(str(path), "PNG")
    return path.as_posix()


def _draw_check(color: str) -> str:
    path = _icon_dir() / f"check-{color.lstrip('#').lower()}.png"
    image = QImage(14, 14, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    painter.drawLine(3, 7, 6, 10)
    painter.drawLine(6, 10, 11, 4)
    painter.end()
    return _save_image(path, image)


def _draw_chevron(color: str, direction: str) -> str:
    path = _icon_dir() / f"chevron-{direction}-{color.lstrip('#').lower()}.png"
    image = QImage(12, 12, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color))
    pen.setWidthF(1.4)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)
    if direction == "up":
        painter.drawLine(3, 7, 6, 4)
        painter.drawLine(6, 4, 9, 7)
    else:
        painter.drawLine(3, 5, 6, 8)
        painter.drawLine(6, 8, 9, 5)
    painter.end()
    return _save_image(path, image)


def _comment_header(name: str, tokens: dict[str, str]) -> str:
    lines = [f"/* NoDoubt Scanner — {name} theme. Tokens from design/STYLE-SPEC.md."]
    for key in TOKEN_KEYS:
        lines.append(f"   {key}: {tokens[key]}")
    lines.append("   Qt has no CSS variables; the hex values below are these tokens.")
    lines.append("*/")
    return "\n".join(lines)


def build_stylesheet(name: str) -> str:
    if name not in THEMES:
        name = DEFAULT_THEME
    tokens = THEMES[name]
    chrome = CHROME[name]
    values = dict(tokens)
    values.update(chrome)
    values["secondary-hover"] = mix_hex(tokens["border"], tokens["surface-2"], 0.40)
    values["segment-border"] = mix_hex(tokens["accent"], tokens["border"], 0.45)
    values["check-icon"] = _draw_check(tokens["accent-text"])
    values["chevron-icon"] = _draw_chevron(tokens["text-muted"], "down")
    values["chevron-up-icon"] = _draw_chevron(tokens["text-muted"], "up")
    values["chevron-down-icon"] = _draw_chevron(tokens["text-muted"], "down")
    sheet = _comment_header(name, tokens) + "\n" + _QSS
    for key, value in sorted(values.items(), key=lambda item: len(item[0]), reverse=True):
        sheet = sheet.replace("{" + key + "}", value)
    return sheet


def apply_palette(app: QApplication, tokens: dict[str, str]) -> None:
    palette = QPalette()

    def color(key: str) -> QColor:
        return QColor(tokens[key])

    roles = {
        QPalette.ColorRole.Window: color("bg"),
        QPalette.ColorRole.WindowText: color("text"),
        QPalette.ColorRole.Base: color("input-bg"),
        QPalette.ColorRole.AlternateBase: color("surface-2"),
        QPalette.ColorRole.Text: color("text"),
        QPalette.ColorRole.Button: color("surface-2"),
        QPalette.ColorRole.ButtonText: color("text"),
        QPalette.ColorRole.Highlight: color("accent"),
        QPalette.ColorRole.HighlightedText: color("accent-text"),
        QPalette.ColorRole.PlaceholderText: color("text-muted"),
        QPalette.ColorRole.ToolTipBase: color("surface"),
        QPalette.ColorRole.ToolTipText: color("text"),
        QPalette.ColorRole.Link: color("accent"),
        QPalette.ColorRole.Mid: color("border"),
        QPalette.ColorRole.Dark: color("border-strong"),
        QPalette.ColorRole.Shadow: color("border"),
    }
    for role, value in roles.items():
        palette.setColor(role, value)
    disabled = color("disabled-text")
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, disabled)
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Button, color("surface"))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Base, color("surface-2"))
    app.setPalette(palette)


def apply_theme(app: QApplication | None, name: str) -> str:
    global _current
    if name not in THEMES:
        name = DEFAULT_THEME
    _current = name
    load_application_fonts()
    if app is None:
        return name
    app.setStyle("Fusion")
    apply_palette(app, THEMES[name])
    app.setFont(ui_font(13, 400))
    app.setStyleSheet(build_stylesheet(name))
    return name


# Single stylesheet. Placeholders are token names (hyphens allowed) plus a few
# derived colors and icon paths filled by build_stylesheet.
_QSS = """
QMainWindow, QDialog {
    background: {bg};
    color: {text};
}
QWidget#workspace {
    background: {bg};
    color: {text};
}
QWidget#titleBar {
    background: {titlebar};
    border-bottom: 1px solid {border};
}
QLabel#appName, QLabel#panelHeader, QLabel#fieldLabel, QLabel#hintLabel,
QLabel#lastName, QLabel#lastMeta, QLabel#countLabel, QLabel#statusText,
QLabel#poweredBy {
    background: transparent;
}
QLabel#poweredBy { color: {text-muted}; }
QLabel#appName { color: {text}; }
QLabel#panelHeader {
    color: {text-muted};
    padding: 0 12px;
    border-bottom: 1px solid {border};
}
QLabel#fieldLabel, QLabel#hintLabel { color: {text-muted}; }
QLabel#lastName { color: {text}; }
QLabel#lastMeta { color: {text-muted}; }
QLabel#countLabel { color: {text}; }
QLabel#cameraPreview {
    background: {preview-well};
    color: {text-muted};
    border: 1px solid {border};
    border-radius: 8px;
}

QFrame#panel {
    background: {surface};
    border: 1px solid {border};
    border-radius: 8px;
}
QWidget#panelBody, QWidget#rowsBody { background: transparent; }

QFrame#themeSwitch {
    background: {surface-2};
    border: 1px solid {border};
    border-radius: 6px;
}
QPushButton#themeSegment {
    background: transparent;
    color: {text-muted};
    border: 1px solid transparent;
    border-radius: 4px;
    padding: 0 9px;
    min-height: 22px;
    max-height: 22px;
    min-width: 52px;
    font-size: 11px;
    font-weight: 600;
}
QPushButton#themeSegment:hover { color: {text}; }
QPushButton#themeSegment:checked {
    background: {accent-subtle};
    color: {text};
    border: 1px solid {segment-border};
}
QPushButton#themeSegment:focus {
    border: 2px solid {focus};
    color: {text};
}
QPushButton#themeSegment:checked:focus {
    background: {accent-subtle};
    color: {text};
    border: 2px solid {focus};
}

QPushButton#captionButton, QPushButton#closeButton {
    background: transparent;
    color: {text};
    border: 2px solid transparent;
    border-radius: 0px;
    padding: 0px;
    min-width: 46px;
    max-width: 46px;
    min-height: 36px;
    max-height: 36px;
    font-size: 13px;
    font-weight: 400;
}
QPushButton#captionButton:hover { background: {caption-hover}; color: {text}; }
QPushButton#captionButton::menu-indicator { image: none; width: 0px; }
QPushButton#closeButton:hover { background: {caption-close-hover}; color: #FFFFFF; }
QPushButton#captionButton:focus, QPushButton#closeButton:focus {
    border: 2px solid {focus};
}

QPushButton {
    background: {surface-2};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 0 12px;
    min-height: 28px;
    font-size: 13px;
    font-weight: 600;
}
QPushButton:hover {
    background: {secondary-hover};
    border-color: {border-strong};
    color: {text};
}
QPushButton:pressed {
    background: {bg};
    border-color: {border-strong};
    color: {text};
}
QPushButton:disabled {
    background: {surface};
    border-color: {border};
    color: {disabled-text};
}
QPushButton:focus {
    border: 2px solid {focus};
    color: {text};
}

QPushButton#primaryButton {
    background: {accent};
    border: 1px solid {accent};
    color: {accent-text};
    min-height: 28px;
    font-weight: 600;
}
QPushButton#primaryButton:hover {
    background: {accent-hover};
    border-color: {accent-hover};
    color: {accent-text};
}
QPushButton#primaryButton:pressed {
    background: {accent-pressed};
    border-color: {accent-pressed};
    color: {accent-text};
}
QPushButton#primaryButton:disabled {
    background: {disabled-bg};
    border-color: {disabled-bg};
    color: {disabled-text};
}
QPushButton#primaryButton:focus {
    background: {accent};
    border: 2px solid {focus};
    color: {accent-text};
}
QPushButton#primaryButton:hover:focus {
    background: {accent-hover};
    border: 2px solid {focus};
    color: {accent-text};
}

QPushButton#secondaryButton {
    background: {surface-2};
    border: 1px solid {border};
    color: {text};
}
QPushButton#secondaryButton:hover {
    background: {secondary-hover};
    border-color: {border-strong};
    color: {text};
}
QPushButton#secondaryButton:pressed {
    background: {bg};
    border-color: {border-strong};
    color: {text};
}
QPushButton#secondaryButton:disabled {
    background: {surface};
    border-color: {border};
    color: {disabled-text};
}
QPushButton#secondaryButton:focus {
    background: {surface-2};
    border: 2px solid {focus};
    color: {text};
}

QPushButton#dangerButton {
    background: transparent;
    border: 1px solid {border};
    color: {danger};
}
QPushButton#dangerButton:hover {
    background: {danger-bg};
    border-color: {border-strong};
    color: {danger};
}
QPushButton#dangerButton:pressed {
    background: {danger-bg};
    border-color: {border-strong};
    color: {danger};
}
QPushButton#dangerButton:disabled {
    background: transparent;
    border-color: {border};
    color: {disabled-text};
}
QPushButton#dangerButton:focus {
    background: transparent;
    border: 2px solid {focus};
    color: {danger};
}

QLineEdit {
    background: {input-bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 0 8px;
    min-height: 28px;
    selection-background-color: {accent};
    selection-color: {accent-text};
}
QLineEdit:hover { border-color: {border-strong}; }
QLineEdit:focus { border: 2px solid {focus}; }
QLineEdit:disabled {
    background: {surface-2};
    color: {disabled-text};
    border-color: {border};
}

QComboBox {
    background: {input-bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    padding: 0 8px;
    min-height: 28px;
}
QComboBox:hover { border-color: {border-strong}; }
QComboBox:focus { border: 2px solid {focus}; }
QComboBox:disabled {
    background: {surface-2};
    color: {disabled-text};
    border-color: {border};
}
QComboBox::drop-down {
    subcontrol-origin: padding;
    subcontrol-position: center right;
    width: 22px;
    border: none;
    background: transparent;
}
QComboBox::down-arrow {
    image: url("{chevron-icon}");
    width: 10px;
    height: 10px;
}
QComboBox QAbstractItemView {
    background: {input-bg};
    color: {text};
    border: 1px solid {border};
    selection-background-color: {accent-subtle};
    selection-color: {text};
    outline: 0;
}
QComboBox QLineEdit {
    background: transparent;
    border: none;
    padding: 0;
    min-height: 0;
    color: {text};
}

QSpinBox {
    background: {input-bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    min-height: 28px;
    padding: 0 2px;
}
QSpinBox:hover { border-color: {border-strong}; }
QSpinBox:focus { border: 2px solid {focus}; }
QSpinBox:disabled {
    background: {surface-2};
    color: {disabled-text};
    border-color: {border};
}
QSpinBox::up-button, QSpinBox::down-button {
    background: {surface-2};
    border: none;
    width: 16px;
}
QSpinBox::up-button { border-left: 1px solid {border}; border-top-right-radius: 5px; }
QSpinBox::down-button { border-left: 1px solid {border}; border-bottom-right-radius: 5px; }
QSpinBox::up-arrow { image: url("{chevron-up-icon}"); width: 8px; height: 8px; }
QSpinBox::down-arrow { image: url("{chevron-down-icon}"); width: 8px; height: 8px; }

QCheckBox { color: {text}; spacing: 6px; background: transparent; }
QCheckBox:disabled { color: {disabled-text}; }
QCheckBox::indicator {
    width: 14px;
    height: 14px;
    border-radius: 3px;
    border: 1px solid {border-strong};
    background: {input-bg};
}
QCheckBox::indicator:checked {
    background: {accent};
    border: 1px solid {accent};
    image: url("{check-icon}");
}
QCheckBox::indicator:focus { border: 2px solid {focus}; }
QCheckBox::indicator:checked:focus {
    background: {accent};
    border: 2px solid {focus};
    image: url("{check-icon}");
}

QSlider::groove:horizontal {
    height: 4px;
    background: {track};
    border-radius: 2px;
}
QSlider::sub-page:horizontal {
    background: {accent};
    border-radius: 2px;
}
QSlider::handle:horizontal {
    background: {thumb};
    border: 1px solid {accent};
    width: 12px;
    height: 12px;
    margin: -5px 0;
    border-radius: 6px;
}
QSlider:focus { border: 2px solid {focus}; border-radius: 4px; }

QListWidget {
    background: {input-bg};
    color: {text};
    border: 1px solid {border};
    border-radius: 6px;
    outline: 0;
}
QListWidget:focus { border: 2px solid {focus}; }
QListWidget[attention="true"] {
    background: {flagged-bg};
    border: 2px solid {flagged-bar};
}
QListWidget::item {
    padding: 6px 8px;
    border-left: 3px solid transparent;
    color: {text};
}
QListWidget::item:hover { background: {hover-row}; }
QListWidget::item:selected {
    background: {accent-subtle};
    color: {text};
    border-left: 3px solid {accent};
}

QTableWidget {
    background: {surface};
    alternate-background-color: {surface-2};
    color: {text};
    border: 2px solid transparent;
    border-radius: 0px;
    gridline-color: {border};
    selection-background-color: {selected-row};
    selection-color: {text};
    outline: 0;
}
QTableWidget:focus { border: 2px solid {focus}; }
QHeaderView::section {
    background: {surface-2};
    color: {text-muted};
    border: none;
    border-bottom: 1px solid {border};
    padding: 0 8px;
}
QTableWidget QComboBox[rowSelected="true"][flagged="false"],
QTableWidget QSpinBox[rowSelected="true"][flagged="false"] {
    background: {selected-row};
    color: {text};
    border: 1px solid {border};
}
QTableWidget QComboBox[rowSelected="true"][flagged="false"] QLineEdit {
    color: {text};
    background: transparent;
}
QTableWidget QComboBox[flagged="true"],
QTableWidget QSpinBox[flagged="true"] {
    background: {flagged-bg};
    color: {flagged-text};
    border: 1px solid {flagged-bar};
}
QTableWidget QComboBox[flagged="true"] QLineEdit {
    color: {flagged-text};
    background: transparent;
}
QTableWidget QComboBox[flagged="true"][rowSelected="true"],
QTableWidget QSpinBox[flagged="true"][rowSelected="true"] {
    background: {selected-flagged-bg};
    color: {flagged-text};
    border: 1px solid {accent};
}
QTableWidget QComboBox[flagged="true"][rowSelected="true"] QLineEdit {
    color: {flagged-text};
    background: transparent;
}

QWidget#toolbar {
    background: {surface};
    border-top: 1px solid {border};
}

QStatusBar {
    background: {titlebar};
    color: {text-muted};
    border-top: 1px solid {border};
    min-height: 26px;
    max-height: 26px;
    font-size: 12px;
}
QStatusBar::item { border: none; }
QLabel#statusText { color: {text-muted}; background: transparent; font-size: 12px; }
QLabel#statusDot {
    min-width: 6px;
    max-width: 6px;
    min-height: 6px;
    max-height: 6px;
    border-radius: 3px;
    background: {text-muted};
}
QStatusBar[kind="success"] { background: {titlebar}; color: {success}; }
QStatusBar[kind="success"] QLabel#statusText { color: {success}; }
QStatusBar[kind="success"] QLabel#statusDot { background: {success}; }
QStatusBar[kind="error"] { background: {danger-bg}; color: {danger}; }
QStatusBar[kind="error"] QLabel#statusText { color: {danger}; }
QStatusBar[kind="error"] QLabel#statusDot { background: {danger}; }

QScrollBar:vertical {
    background: {bg};
    width: 10px;
    margin: 0;
    border: none;
}
QScrollBar::handle:vertical {
    background: {border-strong};
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar:horizontal {
    background: {bg};
    height: 10px;
    margin: 0;
    border: none;
}
QScrollBar::handle:horizontal {
    background: {border-strong};
    border-radius: 4px;
    min-width: 24px;
}
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; background: transparent; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QToolTip {
    background: {surface};
    color: {text};
    border: 1px solid {border};
}
"""

