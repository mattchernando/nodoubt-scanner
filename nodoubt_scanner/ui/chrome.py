"""Custom title bar: app mark, name, and the Dark / Light / Monokai switch.

The spec puts that switch in the title bar, to the left of the caption buttons.
Scan / Bulk sort is not built; the stretch between the name and the switch is
the room it will occupy later.
"""

from __future__ import annotations

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMenu,
    QPushButton,
    QWidget,
)

from nodoubt_scanner.ui.theme import THEME_ORDER, current_tokens

_THEME_LABELS = {"dark": "Dark", "light": "Light", "monokai": "Monokai"}
_EDGE = 5


class DiamondMark(QWidget):
    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(16, 16)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)

    def paintEvent(self, _event) -> None:
        color = QColor(current_tokens()["accent"])
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(color)
        pen.setWidthF(1.5)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(8, 1.4),
                    QPointF(14.6, 8),
                    QPointF(8, 14.6),
                    QPointF(1.4, 8),
                ]
            )
        )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawPolygon(
            QPolygonF(
                [
                    QPointF(8, 5.2),
                    QPointF(10.8, 8),
                    QPointF(8, 10.8),
                    QPointF(5.2, 8),
                ]
            )
        )
        painter.end()


class ThemeSwitch(QFrame):
    changed = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setObjectName("themeSwitch")
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(2, 2, 2, 2)
        layout.setSpacing(2)
        self.buttons: dict[str, QPushButton] = {}
        self._group = QButtonGroup(self)
        self._group.setExclusive(True)
        for key in THEME_ORDER:
            button = QPushButton(_THEME_LABELS[key])
            button.setObjectName("themeSegment")
            button.setCheckable(True)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
            button.setProperty("themeKey", key)
            self._group.addButton(button)
            self.buttons[key] = button
            layout.addWidget(button)
            button.clicked.connect(lambda _checked=False, name=key: self.changed.emit(name))
        self.setToolTip("Theme. Saved for the next time you open the app.")

    def current(self) -> str:
        for key, button in self.buttons.items():
            if button.isChecked():
                return key
        return "dark"

    def set_current(self, name: str) -> None:
        button = self.buttons.get(name)
        if button is None:
            return
        self._group.blockSignals(True)
        button.setChecked(True)
        self._group.blockSignals(False)


class TitleBar(QWidget):
    def __init__(self, window: QMainWindow):
        super().__init__(window)
        self.setObjectName("titleBar")
        self.setFixedHeight(36)
        self._window = window
        self._drag_origin: QPoint | None = None

        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 0, 0)
        layout.setSpacing(0)

        self.mark = DiamondMark(self)
        layout.addWidget(self.mark)
        layout.addSpacing(8)

        self.app_name = QLabel("NoDoubt Scanner")
        self.app_name.setObjectName("appName")
        self.app_name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        layout.addWidget(self.app_name)
        layout.addStretch(1)

        self.theme_switch = ThemeSwitch(self)
        layout.addWidget(self.theme_switch)
        layout.addSpacing(8)

        self.help_menu = QMenu(self)
        self.help_button = self._caption("?", "Help", "captionButton")
        self.help_button.setMenu(self.help_menu)
        layout.addWidget(self.help_button)

        self.min_button = self._caption("–", "Minimize", "captionButton")
        self.max_button = self._caption("□", "Maximize", "captionButton")
        self.close_button = self._caption("✕", "Close", "closeButton")
        layout.addWidget(self.min_button)
        layout.addWidget(self.max_button)
        layout.addWidget(self.close_button)

        self.min_button.clicked.connect(window.showMinimized)
        self.max_button.clicked.connect(window.toggle_maximized)
        self.close_button.clicked.connect(window.close)

    def _caption(self, text: str, tip: str, object_name: str) -> QPushButton:
        button = QPushButton(text)
        button.setObjectName(object_name)
        button.setToolTip(tip)
        button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        button.setCursor(Qt.CursorShape.ArrowCursor)
        return button

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self._window.isMaximized():
            handle = self._window.windowHandle()
            if handle is not None and handle.startSystemMove():
                event.accept()
                return
            self._drag_origin = event.globalPosition().toPoint() - self._window.frameGeometry().topLeft()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._drag_origin is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self._window.move(event.globalPosition().toPoint() - self._drag_origin)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_origin = None
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._window.toggle_maximized()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


def _edges_at(window: QWidget, pos: QPoint) -> Qt.Edge:
    edges = Qt.Edge(0)
    rect = window.rect()
    if pos.x() <= _EDGE:
        edges |= Qt.Edge.LeftEdge
    elif pos.x() >= rect.width() - _EDGE:
        edges |= Qt.Edge.RightEdge
    if pos.y() <= _EDGE:
        edges |= Qt.Edge.TopEdge
    elif pos.y() >= rect.height() - _EDGE:
        edges |= Qt.Edge.BottomEdge
    return edges


def _cursor_for(edges: Qt.Edge) -> Qt.CursorShape:
    horizontal = bool(edges & (Qt.Edge.LeftEdge | Qt.Edge.RightEdge))
    vertical = bool(edges & (Qt.Edge.TopEdge | Qt.Edge.BottomEdge))
    if horizontal and vertical:
        left = bool(edges & Qt.Edge.LeftEdge)
        top = bool(edges & Qt.Edge.TopEdge)
        if left == top:
            return Qt.CursorShape.SizeFDiagCursor
        return Qt.CursorShape.SizeBDiagCursor
    if horizontal:
        return Qt.CursorShape.SizeHorCursor
    if vertical:
        return Qt.CursorShape.SizeVerCursor
    return Qt.CursorShape.ArrowCursor


class EdgeResizeFilter(QObject):
    """Resize a frameless window from a 5px outer edge, without eating button clicks."""

    def __init__(self, window: QMainWindow):
        super().__init__(window)
        self._window = window

    def eventFilter(self, obj, event) -> bool:
        if not isinstance(obj, QWidget) or obj.window() is not self._window:
            return False
        if self._window.isMaximized():
            return False
        event_type = event.type()
        if event_type not in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress):
            return False
        if not hasattr(event, "globalPosition"):
            return False
        local = self._window.mapFromGlobal(event.globalPosition().toPoint())
        edges = _edges_at(self._window, local)
        if event_type == QEvent.Type.MouseMove:
            if edges:
                self._window.setCursor(_cursor_for(edges))
            else:
                self._window.unsetCursor()
            return False
        if event.button() != Qt.MouseButton.LeftButton or not edges:
            return False
        hovered = QApplication.widgetAt(event.globalPosition().toPoint())
        if isinstance(hovered, QPushButton):
            return False
        handle = self._window.windowHandle()
        if handle is not None and handle.startSystemResize(edges):
            return True
        return False
