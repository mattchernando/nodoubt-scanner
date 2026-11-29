"""Row painting for the scan table.

Flagged rows (any flag ``flag_list`` already returns: SKU unknown, non-English,
etched, low confidence) get the spec's wash, 3px left stripe, and a chip per
flag. Selected rows, including selected+flagged, override the zebra. QSS cannot
do this per row, so the delegate paints it. BackgroundRole / ForegroundRole are
also set on the items as a second path.
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QStyledItemDelegate, QStyle

from nodoubt_scanner.ui.fonts import mono_font, ui_font
from nodoubt_scanner.ui.theme import chip_border, current_tokens

FLAGS_ROLE = Qt.ItemDataRole.UserRole + 1
FLAGS_COLUMN = 9
# Quantity stays column 5. tests/test_app_smoke.py reads cellWidget(row, 5).
WIDGET_COLUMNS = frozenset({3, 4, 5, 6, 7})
MONO_COLUMNS = frozenset({1, 2, 8})
RIGHT_COLUMNS = frozenset({1, 2})


class RowDelegate(QStyledItemDelegate):
    def paint(self, painter: QPainter, option, index) -> None:
        painter.save()
        painter.setClipRect(option.rect)
        tokens = current_tokens()
        raw_flags = index.data(FLAGS_ROLE)
        flags = list(raw_flags) if raw_flags else []
        flagged = bool(flags)
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        hover = bool(option.state & QStyle.StateFlag.State_MouseOver) and not selected
        background, foreground, bar = _row_colors(tokens, index.row(), flagged, selected, hover)
        rect = option.rect
        painter.fillRect(rect, QColor(background))
        if index.column() == 0 and flagged and bar:
            painter.fillRect(QRect(rect.left(), rect.top(), 3, rect.height()), QColor(bar))
        painter.fillRect(
            QRect(rect.left(), rect.bottom(), rect.width(), 1),
            QColor(tokens["border"]),
        )
        if index.column() == FLAGS_COLUMN:
            _paint_chips(painter, rect, flags, tokens)
        elif index.column() not in WIDGET_COLUMNS:
            _paint_text(painter, rect, index, foreground, flagged)
        painter.restore()


def _row_colors(
    tokens: dict[str, str],
    row: int,
    flagged: bool,
    selected: bool,
    hover: bool,
) -> tuple[str, str, str | None]:
    if selected and flagged:
        return tokens["selected-flagged-bg"], tokens["flagged-text"], tokens["accent"]
    if flagged:
        # Keep the amber wash under the pointer. Hover is for unflagged rows.
        return tokens["flagged-bg"], tokens["flagged-text"], tokens["flagged-bar"]
    if selected:
        return tokens["selected-row"], tokens["text"], None
    if hover:
        return tokens["hover-row"], tokens["text"], None
    if row % 2 == 1:
        return tokens["surface-2"], tokens["text"], None
    return tokens["surface"], tokens["text"], None


def _paint_text(painter: QPainter, rect, index, foreground: str, flagged: bool) -> None:
    text = index.data(Qt.ItemDataRole.DisplayRole)
    if text is None:
        return
    column = index.column()
    font = mono_font(13, 500) if column in MONO_COLUMNS else ui_font(13, 400)
    painter.setFont(font)
    painter.setPen(QColor(foreground))
    left = 10 if flagged and column == 0 else 8
    right = 8
    text_rect = rect.adjusted(left, 0, -right, -1)
    metrics = QFontMetrics(font)
    elided = metrics.elidedText(str(text), Qt.TextElideMode.ElideRight, max(0, text_rect.width()))
    align = Qt.AlignmentFlag.AlignVCenter
    if column in RIGHT_COLUMNS:
        align |= Qt.AlignmentFlag.AlignRight
    else:
        align |= Qt.AlignmentFlag.AlignLeft
    painter.drawText(text_rect, align, elided)


def _paint_chips(painter: QPainter, rect, flags: list[str], tokens: dict[str, str]) -> None:
    if not flags:
        return
    font = ui_font(11, 600)
    painter.setFont(font)
    metrics = QFontMetrics(font)
    border = QColor(chip_border(tokens))
    fill = QColor(tokens["chip-bg"])
    ink = QColor(tokens["chip-text"])
    x = rect.left() + 6
    center_y = rect.center().y()
    height = 18
    for flag in flags:
        label = str(flag)
        width = metrics.horizontalAdvance(label) + 14
        chip = QRectF(x, center_y - height / 2.0, width, height)
        if chip.right() > rect.right() - 4:
            break
        painter.setPen(QPen(border, 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(chip, 9, 9)
        painter.setPen(ink)
        painter.drawText(chip, Qt.AlignmentFlag.AlignCenter, label)
        x += width + 4
