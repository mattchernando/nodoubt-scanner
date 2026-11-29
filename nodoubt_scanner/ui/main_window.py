"""Main window: webcam preview, manual add, rows, and export."""

from __future__ import annotations

import logging
from pathlib import Path

import cv2
import numpy as np
from PySide6.QtCore import QEvent, QSettings, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QImage, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QFrame,
    QGraphicsOpacityEffect,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from nodoubt_scanner.camera import CameraSource
from nodoubt_scanner.export_csv import export_session
from nodoubt_scanner.models import (
    FINISHES,
    LANGUAGES,
    MANA_TO_TCG,
    RESOLUTIONS,
    CameraSettings,
    Card,
    ScanRow,
    flag_list,
    row_from_card,
)
from nodoubt_scanner.scryfall import ScryfallCache
from nodoubt_scanner.session import Session
from nodoubt_scanner.settings_store import SettingsStore
from nodoubt_scanner.sku_map import SkuMap
from nodoubt_scanner.ui.chrome import EdgeResizeFilter, TitleBar
from nodoubt_scanner.ui.fonts import mono_font, ui_font
from nodoubt_scanner.ui.rows import FLAGS_ROLE, WIDGET_COLUMNS, RowDelegate
from nodoubt_scanner.ui.theme import (
    apply_theme,
    current_tokens,
    load_theme_name,
    open_settings,
    save_theme_name,
)
from nodoubt_scanner.ui.scan_flow import ScanController
from nodoubt_scanner.ui.update_flow import UpdateController
from nodoubt_scanner.version import POWERED_BY

logger = logging.getLogger(__name__)

# Column 5 is the quantity spin box. tests/test_app_smoke.py reads cellWidget(row, 5).
TABLE_COLUMNS = (
    "Name",
    "Set",
    "Number",
    "Condition",
    "Finish",
    "Qty",
    "Bin",
    "Language",
    "TCGplayer Id",
    "Flags",
)

_HEADER_LABELS = (
    "NAME",
    "SET",
    "NUMBER",
    "CONDITION",
    "FINISH",
    "QTY",
    "BIN",
    "LANG",
    "TCGPLAYER ID",
    "FLAGS",
)


def infer_status_kind(message: str) -> str:
    """Map a status string to normal / success / error without relying on color alone."""
    lowered = message.lower()
    if (
        "failed" in lowered
        or lowered.startswith("camera error")
        or lowered.startswith("image not cached")
    ):
        return "error"
    if (
        lowered.startswith("added")
        or lowered.startswith("imported")
        or "cache updated" in lowered
        or "cache is current" in lowered
    ):
        return "success"
    return "normal"


class _RefreshWorker(QThread):
    message = Signal(str)

    def __init__(self, catalog: ScryfallCache):
        super().__init__()
        self.catalog = catalog

    def run(self) -> None:
        try:
            if not self.catalog.needs_refresh():
                self.message.emit(
                    f"Scryfall cache is current ({self.catalog.card_count()} cards)"
                )
                return
            self.message.emit("Downloading Scryfall default_cards…")
            count = self.catalog.refresh()
            self.message.emit(f"Scryfall cache updated ({count} cards)")
        except Exception as exc:
            logger.exception("Scryfall cache update failed")
            # Keep the URL, HTTP status, and body snippet. The snippet itself
            # is already capped at 300 characters.
            self.message.emit(f"Scryfall cache update failed: {exc}"[:1200])


class MainWindow(QMainWindow):
    def __init__(
        self,
        catalog: ScryfallCache,
        sku_map: SkuMap,
        session: Session,
        camera: CameraSource,
        settings: SettingsStore,
        *,
        auto_refresh: bool = True,
        auto_check_updates: bool = False,
        qt_settings: QSettings | None = None,
        recognizer=None,
        scan_async: bool = True,
    ):
        super().__init__()
        self.catalog = catalog
        self.scan = ScanController(self, recognizer=recognizer, run_async=scan_async)
        self.sku_map = sku_map
        self.session = session
        self.camera = camera
        self.settings = settings
        self._qt_settings = qt_settings if qt_settings is not None else open_settings()
        self._results: list[Card] = []
        self._loading_camera = False
        self._loading_table = False
        self._last_image: QImage | None = None
        self._preview_hold: str | None = None
        self._closing = False
        self._update_thread = None
        self._download_thread = None
        self._card_source: QPixmap | None = None
        self._ui_ready = False

        self.setWindowFlags(Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setWindowTitle("NoDoubt Scanner")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 700)
        self._build_ui()
        self._resize_filter = EdgeResizeFilter(self)
        application = QApplication.instance()
        if application is not None:
            application.installEventFilter(self._resize_filter)
        self._load_cameras()
        self.reload_bins()
        self._rebuild_table()
        self._ui_ready = True
        self.apply_saved_theme()

        self.preview_timer = QTimer(self)
        self.preview_timer.timeout.connect(self._refresh_preview)
        self.preview_timer.start(33)

        self._refresh_thread: _RefreshWorker | None = None
        if auto_refresh:
            self._refresh_thread = _RefreshWorker(catalog)
            self._refresh_thread.message.connect(self.show_status)
            self._refresh_thread.start()
        else:
            self.show_status("Ready")

        self.update_controller = UpdateController(self)
        self.update_controller.install()
        if auto_check_updates:
            QTimer.singleShot(0, self.update_controller.start_quiet_check)

    def toggle_maximized(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def apply_saved_theme(self) -> None:
        self.apply_theme(load_theme_name(self._qt_settings), persist=False)

    def apply_theme(self, name: str, *, persist: bool) -> None:
        applied = apply_theme(QApplication.instance(), name)
        self.title_bar.theme_switch.set_current(applied)
        self.title_bar.mark.update()
        self._apply_local_fonts()
        self._recolor_items()
        self._sync_row_chrome()
        if persist:
            save_theme_name(applied, self._qt_settings)

    def show_status(self, message: str, kind: str | None = None) -> None:
        resolved = kind or infer_status_kind(message)
        self._status_label.setText(message)
        self._status_dot.setVisible(bool(message))
        for widget in (self.statusBar(), self._status_label, self._status_dot):
            widget.setProperty("kind", resolved)
            widget.style().unpolish(widget)
            widget.style().polish(widget)
            widget.update()

    def _build_ui(self) -> None:
        central = QWidget()
        central.setObjectName("workspace")
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.title_bar = TitleBar(self)
        self.title_bar.theme_switch.changed.connect(
            lambda name: self.apply_theme(name, persist=True)
        )
        root.addWidget(self.title_bar)

        workspace = QVBoxLayout()
        workspace.setContentsMargins(12, 12, 12, 0)
        workspace.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(self._build_camera_panel(), stretch=5)
        top.addWidget(self._build_last_panel(), stretch=2)
        top.addWidget(self._build_add_panel(), stretch=3)
        workspace.addLayout(top, stretch=3)
        workspace.addWidget(self._build_rows_panel(), stretch=2)
        root.addLayout(workspace, stretch=1)
        root.addWidget(self._build_toolbar())
        self._build_status_bar()

    def _panel(self, title: str, *, flush: bool = False) -> tuple[QFrame, QVBoxLayout]:
        frame = QFrame()
        frame.setObjectName("panel")
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        header = QLabel(title)
        header.setObjectName("panelHeader")
        header.setFixedHeight(32)
        outer.addWidget(header)
        body = QWidget()
        body.setObjectName("rowsBody" if flush else "panelBody")
        layout = QVBoxLayout(body)
        if flush:
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
        else:
            layout.setContentsMargins(12, 10, 12, 12)
            layout.setSpacing(8)
        outer.addWidget(body, 1)
        return frame, layout

    def _field_label(self, text: str) -> QLabel:
        label = QLabel(text.upper())
        label.setObjectName("fieldLabel")
        return label

    def _build_camera_panel(self) -> QWidget:
        frame, layout = self._panel("CAMERA")
        self.camera_combo = QComboBox()
        self.camera_combo.setToolTip("Camera")
        self.resolution = QComboBox()
        self.resolution.setToolTip("Resolution")
        for width, height in RESOLUTIONS:
            self.resolution.addItem(f"{width} x {height}", f"{width}x{height}")
        self.exposure_auto = QCheckBox("Auto exposure")
        self.exposure_auto.setChecked(True)
        self.exposure = QSlider(Qt.Orientation.Horizontal)
        self.exposure.setRange(-13, 0)
        self.exposure.setValue(-6)
        self.focus_auto = QCheckBox("Auto focus")
        self.focus_auto.setChecked(True)
        self.focus = QSlider(Qt.Orientation.Horizontal)
        self.focus.setRange(0, 255)
        self.focus.setValue(0)

        pickers = QHBoxLayout()
        pickers.setSpacing(8)
        pickers.addWidget(self.camera_combo, 1)
        pickers.addWidget(self.resolution, 1)
        layout.addLayout(pickers)

        sliders = QHBoxLayout()
        sliders.setSpacing(16)
        sliders.addLayout(self._slider_row(self.exposure_auto, self.exposure), 1)
        sliders.addLayout(self._slider_row(self.focus_auto, self.focus), 1)
        layout.addLayout(sliders)
        self._set_slider_dimmed(self.exposure, True)
        self._set_slider_dimmed(self.focus, True)

        self.preview = QLabel("No camera")
        self.preview.setObjectName("cameraPreview")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setMinimumSize(320, 180)
        self.preview.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        layout.addWidget(self.preview, stretch=1)

        self.resolution.currentIndexChanged.connect(self._push_camera_settings)
        self.exposure_auto.toggled.connect(self._push_camera_settings)
        self.exposure.valueChanged.connect(self._push_camera_settings)
        self.focus_auto.toggled.connect(self._push_camera_settings)
        self.focus.valueChanged.connect(self._push_camera_settings)

        buttons = self.scan.buttons()
        self.camera_toggle = QPushButton("Start camera")
        self.camera_toggle.setObjectName("secondaryButton")
        self.camera_toggle.clicked.connect(self._toggle_camera)
        buttons.addWidget(self.camera_toggle, 1)
        layout.addLayout(buttons)
        return frame

    def _slider_row(self, box: QCheckBox, slider: QSlider) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(box)
        row.addWidget(slider, 1)
        return row

    def _build_last_panel(self) -> QWidget:
        frame, layout = self._panel("LAST SCANNED")
        self._last_frame = frame
        frame.setMinimumWidth(220)
        layout.setAlignment(Qt.AlignmentFlag.AlignHCenter)
        self.card_image = QLabel()
        self.card_image.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.card_image.setMinimumHeight(80)
        self.last_name = QLabel("No card yet")
        self.last_name.setObjectName("lastName")
        self.last_name.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.last_name.setWordWrap(True)
        self.last_meta = QLabel("")
        self.last_meta.setObjectName("lastMeta")
        self.last_meta.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.last_meta.setWordWrap(True)
        layout.addStretch(1)
        layout.addWidget(self.card_image, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(self.last_name)
        layout.addWidget(self.last_meta)
        return frame

    def _build_add_panel(self) -> QWidget:
        frame, layout = self._panel("ADD A CARD")
        frame.setMinimumWidth(320)
        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.search_box = QLineEdit()
        self.search_box.setPlaceholderText("Card name")
        self.search_button = QPushButton("Search")
        self.search_button.setObjectName("secondaryButton")
        search_row.addWidget(self.search_box, 1)
        search_row.addWidget(self.search_button)
        layout.addLayout(search_row)

        self.results = QListWidget()
        layout.addWidget(self.results, stretch=1)

        self.condition = QComboBox()
        for key, label in MANA_TO_TCG.items():
            self.condition.addItem(label, key)
        self.finish = QComboBox()
        for key, label in FINISHES:
            self.finish.addItem(label, key)
        self.qty = QSpinBox()
        self.qty.setRange(1, 999)
        self.qty.setValue(1)
        self.qty.setMinimumWidth(92)
        self.qty.setFont(mono_font(13, 500))
        self.bin = QComboBox()
        self.bin.setEditable(True)
        self.bin.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.language = QComboBox()
        self.language.setEditable(True)
        self.language.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.language.addItems(list(LANGUAGES))
        self.language.setCurrentText("en")
        self.language.setFont(mono_font(13, 500))
        self.bin.setFont(mono_font(13, 500))
        self.add_button = QPushButton("Add")
        self.add_button.setObjectName("primaryButton")
        self.add_button.setMinimumHeight(32)
        self.add_button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        form = QGridLayout()
        form.setHorizontalSpacing(8)
        form.setVerticalSpacing(4)
        form.setColumnStretch(0, 13)
        form.setColumnStretch(1, 10)
        form.setColumnStretch(2, 7)
        form.addWidget(self._field_label("Condition"), 0, 0)
        form.addWidget(self._field_label("Finish"), 0, 1)
        form.addWidget(self._field_label("Qty"), 0, 2)
        form.addWidget(self.condition, 1, 0)
        form.addWidget(self.finish, 1, 1)
        form.addWidget(self.qty, 1, 2)
        form.addWidget(self._field_label("Bin"), 2, 0)
        form.addWidget(self._field_label("Language"), 2, 1)
        form.addWidget(self.bin, 3, 0)
        form.addWidget(self.language, 3, 1)
        form.addWidget(self.add_button, 3, 2)
        layout.addLayout(form)

        self.hint_label = QLabel(
            "Same printing, condition, finish, language, and bin adds to quantity."
        )
        self.hint_label.setObjectName("hintLabel")
        self.hint_label.setWordWrap(True)
        layout.addWidget(self.hint_label)

        self.search_box.returnPressed.connect(self._search)
        self.search_button.clicked.connect(self._search)
        self.add_button.clicked.connect(self._add_selected)
        self.results.itemDoubleClicked.connect(lambda _item: self._add_selected())
        return frame

    def _build_rows_panel(self) -> QWidget:
        frame, layout = self._panel("ROWS", flush=True)
        self.table = QTableWidget(0, len(TABLE_COLUMNS))
        self.table.setHorizontalHeaderLabels(list(_HEADER_LABELS))
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setMouseTracking(True)
        self.table.viewport().setMouseTracking(True)
        self.table.viewport().setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.table.setItemDelegate(RowDelegate(self.table))
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.table.verticalHeader().setDefaultSectionSize(32)
        header = self.table.horizontalHeader()
        header.setFixedHeight(28)
        header.setHighlightSections(False)
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(48)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(9, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 9):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        for column in (1, 2, 5, 6, 7):
            item = self.table.horizontalHeaderItem(column)
            if item is not None:
                item.setTextAlignment(
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
                )
        self.table.itemSelectionChanged.connect(self._sync_row_chrome)
        layout.addWidget(self.table)
        return frame

    def _build_toolbar(self) -> QWidget:
        bar = QWidget()
        bar.setObjectName("toolbar")
        bar.setFixedHeight(44)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 0, 12, 0)
        layout.setSpacing(8)
        self.import_button = QPushButton("Import SKU map…")
        self.import_button.setObjectName("secondaryButton")
        self.delete_button = QPushButton("Delete row")
        self.delete_button.setObjectName("dangerButton")
        self.count_label = QLabel("Rows: 0    Cards: 0")
        self.count_label.setObjectName("countLabel")
        self.export_button = QPushButton("Export CSVs…")
        self.export_button.setObjectName("primaryButton")
        self.export_button.setMinimumHeight(32)
        self.update_button = QPushButton("Check for updates")
        self.update_button.setObjectName("secondaryButton")
        layout.addWidget(self.import_button)
        layout.addWidget(self.delete_button)
        layout.addStretch(1)
        layout.addWidget(self.count_label)
        layout.addSpacing(12)
        layout.addWidget(self.update_button)
        layout.addWidget(self.export_button)
        self.import_button.clicked.connect(self._import_sku)
        self.delete_button.clicked.connect(self._delete_selected)
        self.export_button.clicked.connect(self._export)
        self.update_button.clicked.connect(self._check_for_updates)
        return bar

    def _build_status_bar(self) -> None:
        bar = self.statusBar()
        bar.setSizeGripEnabled(False)
        bar.setFixedHeight(26)
        self._status_dot = QLabel()
        self._status_dot.setObjectName("statusDot")
        self._status_dot.setFixedSize(6, 6)
        self._status_label = QLabel("")
        self._status_label.setObjectName("statusText")
        bar.addWidget(self._status_dot)
        bar.addWidget(self._status_label, 1)
        self.powered_by = QLabel(POWERED_BY)
        self.powered_by.setObjectName("poweredBy")
        self.powered_by.setContentsMargins(0, 0, 12, 0)
        bar.addPermanentWidget(self.powered_by)

    def _apply_local_fonts(self) -> None:
        if not getattr(self, "_ui_ready", False) and not hasattr(self, "table"):
            return
        header_font = ui_font(11, 650)
        header_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.9)
        for label in self.findChildren(QLabel):
            name = label.objectName()
            if name == "panelHeader":
                label.setFont(header_font)
            elif name == "fieldLabel":
                field = ui_font(11, 600)
                field.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.45)
                label.setFont(field)
        name_font = ui_font(13, 600)
        name_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -0.13)
        self.title_bar.app_name.setFont(name_font)
        self.last_name.setFont(ui_font(13, 650))
        self.last_meta.setFont(mono_font(12, 500))
        self.hint_label.setFont(ui_font(11, 400))
        self._status_label.setFont(ui_font(12, 400))
        self.powered_by.setFont(ui_font(11, 500))
        self.count_label.setFont(ui_font(13, 400))
        self.table.setFont(ui_font(13, 400))
        table_header = ui_font(11, 650)
        table_header.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 0.55)
        self.table.horizontalHeader().setFont(table_header)
        self.qty.setFont(mono_font(13, 500))
        self.bin.setFont(mono_font(13, 500))
        self.language.setFont(mono_font(13, 500))
        for button in self.title_bar.theme_switch.buttons.values():
            button.setFont(ui_font(11, 600))
        for row in range(self.table.rowCount()):
            qty = self.table.cellWidget(row, 5)
            if qty is not None:
                qty.setFont(mono_font(13, 500))
            for column in (6, 7):
                widget = self.table.cellWidget(row, column)
                if widget is None:
                    continue
                widget.setFont(mono_font(12, 500))
                line = widget.lineEdit() if isinstance(widget, QComboBox) else None
                if line is not None:
                    line.setFont(mono_font(12, 500))

    def _set_slider_dimmed(self, slider: QSlider, auto: bool) -> None:
        """Auto sliders stay visible, at about 40% opacity, and are not focusable."""
        slider.setEnabled(True)
        slider.setFocusPolicy(
            Qt.FocusPolicy.NoFocus if auto else Qt.FocusPolicy.StrongFocus
        )
        slider.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, auto)
        effect = slider.graphicsEffect()
        if auto:
            if not isinstance(effect, QGraphicsOpacityEffect):
                effect = QGraphicsOpacityEffect(slider)
                slider.setGraphicsEffect(effect)
            effect.setOpacity(0.4)
            return
        # setGraphicsEffect(None) deletes the effect Qt owns. Do not deleteLater it.
        if effect is not None:
            slider.setGraphicsEffect(None)

    def _load_cameras(self) -> None:
        self.camera_combo.blockSignals(True)
        self.camera_combo.clear()
        devices = self.camera.list_devices()
        if not devices:
            self.camera_combo.addItem("No camera", None)
        else:
            for camera_id, label in devices:
                self.camera_combo.addItem(label, camera_id)
            last = self.settings.load_last_camera_id()
            index = self.camera_combo.findData(last) if last else -1
            self.camera_combo.setCurrentIndex(index if index >= 0 else 0)
        self.camera_combo.blockSignals(False)
        self.camera_combo.currentIndexChanged.connect(self._open_selected_camera)
        self._open_selected_camera()
        self._sync_camera_button()

    def _open_selected_camera(self) -> None:
        camera_id = self.camera_combo.currentData()
        if not camera_id:
            self.preview.setText("No camera found")
            self._sync_camera_button()
            return
        try:
            self.camera.open(str(camera_id))
        except Exception as exc:
            self.preview.setText(f"Camera error: {exc}")
            self.show_status(str(exc))
            self._sync_camera_button()
            return
        stored = self.settings.load_camera(str(camera_id)) or CameraSettings(
            camera_id=str(camera_id)
        )
        self._apply_settings_to_widgets(stored)
        self.camera.apply(stored)
        self.settings.save_last_camera_id(str(camera_id))
        self._preview_hold = None
        self._sync_camera_button()

    def _toggle_camera(self) -> None:
        if self.camera.is_open():
            self.camera.close()
            self._preview_hold = "Camera stopped"
            self._last_image = None
            self.preview.setPixmap(QPixmap())
            self.preview.setText("Camera stopped")
        else:
            self._preview_hold = None
            self._open_selected_camera()
        self._sync_camera_button()

    def _sync_camera_button(self) -> None:
        if not hasattr(self, "camera_toggle"):
            return
        running = bool(self.camera.is_open())
        self.camera_toggle.setText("Stop camera" if running else "Start camera")

    def _check_for_updates(self) -> None:
        self.update_controller.check_now()

    def _apply_settings_to_widgets(self, settings: CameraSettings) -> None:
        widgets = (
            self.resolution,
            self.exposure_auto,
            self.exposure,
            self.focus_auto,
            self.focus,
        )
        self._loading_camera = True
        for widget in widgets:
            widget.blockSignals(True)
        try:
            key = f"{settings.width}x{settings.height}"
            index = self.resolution.findData(key)
            if index < 0:
                self.resolution.addItem(f"{settings.width} x {settings.height}", key)
                index = self.resolution.findData(key)
            self.resolution.setCurrentIndex(index)
            self.exposure_auto.setChecked(settings.exposure_auto)
            self.exposure.setValue(int(settings.exposure))
            self.focus_auto.setChecked(settings.focus_auto)
            self.focus.setValue(int(settings.focus))
            self._set_slider_dimmed(self.exposure, settings.exposure_auto)
            self._set_slider_dimmed(self.focus, settings.focus_auto)
        finally:
            for widget in widgets:
                widget.blockSignals(False)
            self._loading_camera = False

    def _settings_from_widgets(self, camera_id: str) -> CameraSettings:
        key = self.resolution.currentData() or "1280x720"
        width_text, height_text = str(key).split("x")
        return CameraSettings(
            camera_id=camera_id,
            width=int(width_text),
            height=int(height_text),
            exposure=float(self.exposure.value()),
            exposure_auto=self.exposure_auto.isChecked(),
            focus=float(self.focus.value()),
            focus_auto=self.focus_auto.isChecked(),
        )

    def _push_camera_settings(self) -> None:
        if self._loading_camera:
            return
        camera_id = self.camera_combo.currentData()
        if not camera_id:
            return
        self._set_slider_dimmed(self.exposure, self.exposure_auto.isChecked())
        self._set_slider_dimmed(self.focus, self.focus_auto.isChecked())
        settings = self._settings_from_widgets(str(camera_id))
        self.camera.apply(settings)
        self.settings.save_camera(settings)
        self.settings.save_last_camera_id(str(camera_id))

    def _refresh_preview(self) -> None:
        if self._preview_hold:
            self.preview.setText(self._preview_hold)
            return
        try:
            frame = self.camera.read()
        except Exception:
            frame = None
        if frame is None:
            if self.preview.pixmap() is None or self.preview.pixmap().isNull():
                self.preview.setText("No signal")
            return
        image = frame_to_qimage(self.scan.on_frame(frame))
        if image is None:
            return
        self._last_image = image
        self.preview.setText("")
        self._scale_preview()

    def _scale_preview(self) -> None:
        if self._last_image is None:
            return
        pixmap = QPixmap.fromImage(self._last_image)
        self.preview.setPixmap(
            pixmap.scaled(
                self.preview.size(),
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._scale_preview()
        self._scale_card()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "title_bar"):
            self.title_bar.max_button.setText("❐" if self.isMaximized() else "□")
        if event.type() == QEvent.Type.StyleChange and self._ui_ready:
            self._apply_local_fonts()

    def _search(self) -> None:
        query = self.search_box.text().strip()
        if not query:
            return
        self.show_status("Searching…")
        try:
            cards = self.catalog.search_name(query)
        except Exception as exc:
            self.show_status(f"Search failed: {exc}")
            return
        self.scan.clear_pending()
        self._list_printings(cards)
        self.show_status(f"{len(cards)} printing(s)")

    def _list_printings(self, cards: list[Card]) -> None:
        self._results = list(cards)
        self.results.clear()
        for card in cards:
            self.results.addItem(
                f"{card.name} — {card.set_code.upper()} #{card.collector_number} ({card.rarity})"
            )

    def show_candidates(self, cards: list[Card], *, title: str = "") -> None:
        """List a scan's possible printings, best first, and highlight the list."""
        self._list_printings(cards)
        if cards:
            self.results.setCurrentRow(0)
        if title:
            self.search_box.setText(title)
        self._set_results_attention(True)

    def clear_candidate_highlight(self) -> None:
        self._set_results_attention(False)

    def _set_results_attention(self, wanted: bool) -> None:
        self.results.setProperty("attention", "true" if wanted else "false")
        self._polish(self.results)

    def _add_selected(self) -> None:
        index = self.results.currentRow()
        if index < 0 or index >= len(self._results):
            self.show_status("Select a printing first")
            return
        pending = self.scan.pending
        language = pending.language if pending is not None else None
        self.scan.clear_pending()
        self.add_printing(self._results[index], language=language)

    def add_printing(self, card: Card, *, language: str | None = None) -> ScanRow:
        language = language or self.language.currentText().strip() or "en"
        row = row_from_card(
            card,
            condition=str(self.condition.currentData()),
            finish=str(self.finish.currentData()),
            quantity=int(self.qty.value()),
            language=language,
            bin=self.bin.currentText().strip(),
        )
        merged = self.session.add(row)
        self._remember_last(merged)
        self._show_cached_image(card)
        self._rebuild_table()
        if merged is not row:
            self.show_status(f"Added to existing row — {merged.name} qty {merged.quantity}")
        else:
            self.show_status(f"Added {row.name}")
        return merged

    def _remember_last(self, row: ScanRow) -> None:
        self.last_name.setText(row.name)
        condition = MANA_TO_TCG.get(row.condition, row.condition)
        finish = dict(FINISHES).get(row.finish, row.finish)
        self.last_meta.setText(
            f"{row.set_code.upper()}  ·  {row.collector_number}  ·  {condition} {finish}"
        )

    def _show_cached_image(self, card: Card) -> None:
        try:
            path = self.catalog.cache_image(card, size="small")
        except Exception as exc:
            self._clear_card_image()
            self.show_status(f"Image not cached: {exc}")
            return
        if path is None:
            self._clear_card_image()
            return
        pixmap = QPixmap(str(path))
        if pixmap.isNull():
            self._clear_card_image()
            return
        self._card_source = pixmap
        self.card_image.setText("")
        self._scale_card()

    def _clear_card_image(self) -> None:
        self._card_source = None
        self.card_image.setPixmap(QPixmap())
        self.card_image.setText("")

    def _scale_card(self) -> None:
        if self._card_source is None or self._card_source.isNull():
            return
        available = 216
        if hasattr(self, "_last_frame"):
            available = min(216, max(96, self._last_frame.width() - 36))
        self.card_image.setPixmap(
            self._card_source.scaledToWidth(
                available,
                Qt.TransformationMode.SmoothTransformation,
            )
        )

    def reload_bins(self) -> None:
        current = self.bin.currentText()
        self.bin.blockSignals(True)
        self.bin.clear()
        self.bin.addItems(self.sku_map.list_bins())
        self.bin.setCurrentText(current)
        self.bin.blockSignals(False)

    def _rebuild_table(self) -> None:
        self._loading_table = True
        try:
            self.table.setRowCount(len(self.session.rows))
            bins = self.sku_map.list_bins()
            for index, row in enumerate(self.session.rows):
                sku = self.sku_map.lookup_row(row)
                flags = flag_list(row, sku)
                self._put_item(index, 0, row.name, flags)
                self._put_item(index, 1, row.set_code.upper(), flags, mono=True, align_right=True)
                self._put_item(
                    index, 2, row.collector_number, flags, mono=True, align_right=True
                )
                self._put_item(index, 3, "", flags)
                self.table.setCellWidget(index, 3, self._condition_editor(row))
                self._put_item(index, 4, "", flags)
                self.table.setCellWidget(index, 4, self._finish_editor(row))
                self._put_item(index, 5, "", flags)
                self.table.setCellWidget(index, 5, self._qty_editor(row))
                self._put_item(index, 6, "", flags)
                self.table.setCellWidget(index, 6, self._bin_editor(row, bins))
                self._put_item(index, 7, "", flags)
                self.table.setCellWidget(index, 7, self._language_editor(row))
                self._put_item(index, 8, sku or "", flags, mono=True)
                self._put_item(index, 9, ", ".join(flags), flags)
            self.count_label.setText(
                f"Rows: {len(self.session.rows)}    Cards: {self.session.card_count}"
            )
        finally:
            self._loading_table = False
        self._sync_row_chrome()

    def _put_item(
        self,
        row_index: int,
        column: int,
        text: str,
        flags: list[str],
        *,
        mono: bool = False,
        align_right: bool = False,
    ) -> None:
        item = QTableWidgetItem(text)
        item.setFlags(Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        item.setData(FLAGS_ROLE, list(flags))
        if flags:
            tokens = current_tokens()
            item.setBackground(QColor(tokens["flagged-bg"]))
            item.setForeground(QColor(tokens["flagged-text"]))
        if mono:
            item.setFont(mono_font(13, 500))
        if align_right:
            item.setTextAlignment(
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
            )
        self.table.setItem(row_index, column, item)

    def _recolor_items(self) -> None:
        if not hasattr(self, "table"):
            return
        tokens = current_tokens()
        for row in range(self.table.rowCount()):
            leader = self.table.item(row, 0)
            raw = leader.data(FLAGS_ROLE) if leader is not None else None
            flagged = bool(raw)
            for column in range(self.table.columnCount()):
                cell = self.table.item(row, column)
                if cell is None:
                    continue
                if flagged:
                    cell.setBackground(QColor(tokens["flagged-bg"]))
                    cell.setForeground(QColor(tokens["flagged-text"]))
                else:
                    cell.setData(Qt.ItemDataRole.BackgroundRole, None)
                    cell.setData(Qt.ItemDataRole.ForegroundRole, None)

    def _sync_row_chrome(self) -> None:
        if self._loading_table or not hasattr(self, "table"):
            return
        selected = {index.row() for index in self.table.selectedIndexes()}
        for row in range(self.table.rowCount()):
            leader = self.table.item(row, 0)
            raw = leader.data(FLAGS_ROLE) if leader is not None else None
            flagged = bool(raw)
            is_selected = row in selected
            for column in WIDGET_COLUMNS:
                widget = self.table.cellWidget(row, column)
                if widget is None:
                    continue
                self._mark_editor(widget, flagged, is_selected)
        self.table.viewport().update()

    def _mark_editor(self, widget, flagged: bool, selected: bool) -> None:
        widget.setProperty("flagged", "true" if flagged else "false")
        widget.setProperty("rowSelected", "true" if selected else "false")
        self._polish(widget)
        if isinstance(widget, QComboBox):
            line = widget.lineEdit()
            if line is not None:
                line.setProperty("flagged", "true" if flagged else "false")
                line.setProperty("rowSelected", "true" if selected else "false")
                self._polish(line)

    def _polish(self, widget) -> None:
        widget.style().unpolish(widget)
        widget.style().polish(widget)
        widget.update()

    def _condition_editor(self, row: ScanRow) -> QComboBox:
        box = QComboBox()
        for key, label in MANA_TO_TCG.items():
            box.addItem(label, key)
        index = box.findData(row.condition)
        if index < 0:
            box.addItem(row.condition, row.condition)
            index = box.findData(row.condition)
        box.blockSignals(True)
        box.setCurrentIndex(index)
        box.blockSignals(False)
        box.setFixedHeight(26)
        box.currentIndexChanged.connect(
            lambda _index, scan=row, editor=box: self._edit_row(
                scan, condition=str(editor.currentData())
            )
        )
        return box

    def _finish_editor(self, row: ScanRow) -> QComboBox:
        box = QComboBox()
        for key, label in FINISHES:
            box.addItem(label, key)
        index = box.findData(row.finish)
        if index < 0:
            box.addItem(row.finish, row.finish)
            index = box.findData(row.finish)
        box.blockSignals(True)
        box.setCurrentIndex(index)
        box.blockSignals(False)
        box.setFixedHeight(26)
        box.currentIndexChanged.connect(
            lambda _index, scan=row, editor=box: self._edit_row(
                scan, finish=str(editor.currentData())
            )
        )
        return box

    def _qty_editor(self, row: ScanRow) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(1, 9999)
        spin.setFont(mono_font(13, 500))
        spin.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        spin.blockSignals(True)
        spin.setValue(int(row.quantity))
        spin.blockSignals(False)
        spin.setFixedHeight(26)
        spin.valueChanged.connect(
            lambda value, scan=row: self._edit_row(scan, quantity=int(value))
        )
        return spin

    def _bin_editor(self, row: ScanRow, bins: list[str]) -> QComboBox:
        box = QComboBox()
        box.setEditable(True)
        box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        box.setFont(mono_font(12, 500))
        choices = list(bins)
        if row.bin and row.bin not in choices:
            choices.append(row.bin)
        box.addItems(choices)
        box.blockSignals(True)
        box.setCurrentText(row.bin)
        box.blockSignals(False)
        box.setFixedHeight(26)
        line = box.lineEdit()
        if line is not None:
            line.setFont(mono_font(12, 500))
            line.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            line.editingFinished.connect(
                lambda scan=row, editor=box: self._edit_row(
                    scan, bin=editor.currentText().strip()
                )
            )
        box.activated.connect(
            lambda _index, scan=row, editor=box: self._edit_row(
                scan, bin=editor.currentText().strip()
            )
        )
        return box

    def _language_editor(self, row: ScanRow) -> QComboBox:
        box = QComboBox()
        box.setEditable(True)
        box.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        box.setFont(mono_font(12, 500))
        box.addItems(list(LANGUAGES))
        if row.language and row.language not in LANGUAGES:
            box.addItem(row.language)
        box.blockSignals(True)
        box.setCurrentText(row.language)
        box.blockSignals(False)
        box.setFixedHeight(26)
        line = box.lineEdit()
        if line is not None:
            line.setFont(mono_font(12, 500))
            line.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            line.editingFinished.connect(
                lambda scan=row, editor=box: self._edit_row(
                    scan, language=editor.currentText().strip() or "en"
                )
            )
        box.activated.connect(
            lambda _index, scan=row, editor=box: self._edit_row(
                scan, language=editor.currentText().strip() or "en"
            )
        )
        return box

    def _edit_row(self, row: ScanRow, **changes: object) -> None:
        if self._loading_table:
            return
        if row not in self.session.rows:
            return
        if all(getattr(row, key) == value for key, value in changes.items()):
            return
        self.session.update(row, **changes)
        QTimer.singleShot(0, self._rebuild_table)

    def _delete_selected(self) -> None:
        indexes = sorted({item.row() for item in self.table.selectedIndexes()}, reverse=True)
        if not indexes:
            return
        for index in indexes:
            self.session.remove_at(index)
        self._rebuild_table()

    def _import_sku(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self,
            "Import SKU map",
            "",
            "CSV files (*.csv);;All files (*)",
        )
        if not path:
            return
        try:
            result = self.sku_map.import_file(Path(path), self.catalog)
        except Exception as exc:
            QMessageBox.critical(self, "Import failed", str(exc))
            return
        self.reload_bins()
        self._rebuild_table()
        self.show_status(f"Imported {result.upserted} SKUs, skipped {result.skipped}")

    def _export(self) -> bool:
        folder = QFileDialog.getExistingDirectory(self, "Choose export folder")
        if not folder:
            return False
        try:
            staged, detail = export_session(self.session, self.sku_map, Path(folder))
        except Exception as exc:
            QMessageBox.critical(self, "Export failed", str(exc))
            return False
        unknown = sum(1 for row in self.session.rows if not self.sku_map.lookup_row(row))
        note = ""
        if unknown:
            note = f"\n\n{unknown} row(s) have a blank TCGplayer Id (SKU unknown)."
        QMessageBox.information(
            self,
            "Export complete",
            f"Wrote {len(self.session.rows)} row(s):\n{staged}\n{detail}{note}",
        )
        return True

    def closeEvent(self, event) -> None:
        self._closing = True
        application = QApplication.instance()
        if application is not None and getattr(self, "_resize_filter", None) is not None:
            application.removeEventFilter(self._resize_filter)
        self.preview_timer.stop()
        try:
            self.camera.close()
        except Exception:
            pass
        if self._refresh_thread is not None and self._refresh_thread.isRunning():
            self._refresh_thread.wait(2000)
        self.scan.shutdown()
        controller = getattr(self, "update_controller", None)
        if controller is not None:
            controller.shutdown()
        super().closeEvent(event)
        # Qt normally quits when the last window closes, but that quit can be
        # skipped, and the process then stays behind with no window, holding
        # the camera and blocking updates. Ending the event loop here does
        # not depend on it.
        if event.isAccepted() and application is not None:
            application.exit(0)


def frame_to_qimage(frame) -> QImage | None:
    """Convert an OpenCV BGR frame into a copied QImage."""
    if frame is None or getattr(frame, "ndim", 0) != 3 or frame.shape[2] != 3:
        return None
    rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
    rgb = np.ascontiguousarray(rgb)
    height, width, channels = rgb.shape
    image = QImage(rgb.data, width, height, channels * width, QImage.Format.Format_RGB888)
    return image.copy()
