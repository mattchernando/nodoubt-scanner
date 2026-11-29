"""Capture a card from the preview, recognize it, and add it or ask for a pick.

Auto mode captures once a card has been still for half a second. Manual mode
captures on Space or the Scan button. ``T`` switches between them. A confident
match is added as a row. Anything less fills the printing list, highlights
it, and waits for a pick, because a wrong row costs more than a keypress.
Recognition runs on a worker thread so the preview keeps moving.
"""

from __future__ import annotations

import logging
import time
from typing import Callable

import cv2
import numpy as np
from PySide6.QtCore import QObject, QThread, Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QHBoxLayout, QPushButton

from nodoubt_scanner.recognition.detect import CaptureGate, deskew, difference_hash, find_card_quad
from nodoubt_scanner.recognition.matcher import Recognition, Recognizer

logger = logging.getLogger(__name__)

# Look for the card on every third preview frame, about ten times a second.
_DETECT_EVERY = 3
_OUTLINE_READY = (90, 200, 120)
_OUTLINE_BUSY = (60, 190, 230)


class _RecognizeThread(QThread):
    finished_with = Signal(object)

    def __init__(self, recognizer: Recognizer, image: np.ndarray):
        super().__init__()
        self.recognizer = recognizer
        self.image = image

    def run(self) -> None:
        try:
            result = self.recognizer.recognize(self.image)
        except Exception as exc:
            logger.exception("Recognition failed")
            result = Recognition(reason=f"Recognition failed: {exc}")
        self.finished_with.emit(result)


class ScanController(QObject):
    def __init__(
        self,
        window,
        *,
        recognizer: Recognizer | None = None,
        run_async: bool = True,
        clock: Callable[[], float] = time.monotonic,
    ):
        super().__init__(window)
        self.window = window
        self._recognizer = recognizer
        self._run_async = run_async
        self._clock = clock
        self._gate = CaptureGate()
        self._thread: _RecognizeThread | None = None
        self._frame: np.ndarray | None = None
        self._quad: np.ndarray | None = None
        self._missing = 0
        self._frames = 0
        self.auto = True
        self.busy = False
        self.pending: Recognition | None = None

        self.mode_button = QPushButton()
        self.mode_button.setObjectName("secondaryButton")
        self.mode_button.setToolTip("Switch between Auto and Manual capture (T)")
        self.mode_button.clicked.connect(self.toggle_mode)
        self.scan_button = QPushButton("Scan card")
        self.scan_button.setObjectName("secondaryButton")
        self.scan_button.setToolTip("Capture the card in the preview now (Space)")
        self.scan_button.clicked.connect(self.capture)
        self._sync_mode_button()

        toggle = QShortcut(QKeySequence(Qt.Key.Key_T), window)
        toggle.activated.connect(self.toggle_mode)
        capture = QShortcut(QKeySequence(Qt.Key.Key_Space), window)
        capture.activated.connect(self.capture)
        self._shortcuts = (toggle, capture)

    def buttons(self) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self.mode_button, 1)
        row.addWidget(self.scan_button, 1)
        return row

    def toggle_mode(self) -> None:
        self.auto = not self.auto
        self._gate.reset()
        self._sync_mode_button()
        self.window.show_status("Auto capture on" if self.auto else "Manual capture: press Space to scan")

    def _sync_mode_button(self) -> None:
        self.mode_button.setText("Capture: Auto" if self.auto else "Capture: Manual")

    def on_frame(self, frame: np.ndarray) -> np.ndarray:
        """Take one preview frame. Returns the frame to show, with the card outlined."""
        self._frame = frame
        self._frames += 1
        if self._frames % _DETECT_EVERY == 1 or _DETECT_EVERY == 1:
            self._look_for_card(frame)
        if self._quad is None:
            return frame
        shown = frame.copy()
        colour = _OUTLINE_BUSY if self.busy else _OUTLINE_READY
        cv2.polylines(shown, [self._quad.astype(np.int32)], True, colour, 3, cv2.LINE_AA)
        return shown

    def _look_for_card(self, frame: np.ndarray) -> None:
        self._quad = find_card_quad(frame)
        if self._quad is None:
            self._gate.update(None, self._clock(), 1.0)
            self._missing += 1
            # The card that was waiting for a pick has been taken away.
            if self._missing >= self._gate.absent_frames:
                self.clear_pending()
            return
        self._missing = 0
        if self.auto and not self.busy and self.pending is None:
            diagonal = float(np.hypot(frame.shape[0], frame.shape[1]))
            signature = difference_hash(deskew(frame, self._quad))
            if self._gate.update(self._quad, self._clock(), diagonal, signature):
                self.capture()

    def capture(self) -> None:
        if self.busy:
            return
        if self._frame is not None:
            # The outline on screen can be a few frames old. Look again now.
            self._quad = find_card_quad(self._frame)
        if self._frame is None or self._quad is None:
            self.window.show_status("No card found in the preview")
            return
        recognizer = self._ensure_recognizer()
        if recognizer is None:
            return
        self.clear_pending()
        flat = deskew(self._frame, self._quad)
        self.busy = True
        self.window.show_status("Reading card…")
        if not self._run_async:
            self._finish(recognizer.recognize(flat))
            return
        thread = _RecognizeThread(recognizer, flat)
        thread.finished_with.connect(self._finish)
        self._thread = thread
        thread.start()

    def _ensure_recognizer(self) -> Recognizer | None:
        if self._recognizer is None:
            try:
                from nodoubt_scanner.recognition.ocr import RapidOcrEngine

                self._recognizer = Recognizer(self.window.catalog, RapidOcrEngine())
            except Exception as exc:
                logger.exception("Could not start text recognition")
                self.window.show_status(f"Scanning failed to start: {exc}", "error")
                return None
        return self._recognizer

    def _finish(self, result: Recognition) -> None:
        self.busy = False
        self._thread = None
        if getattr(self.window, "_closing", False):
            return
        if result.card is None:
            self.window.show_status(f"Not recognized. {result.reason} Search by name to add it.")
            return
        percent = int(round(result.confidence * 100))
        if result.is_confident:
            self.window.add_printing(result.card, language=result.language)
            self.window.show_status(
                f"Scanned {result.card.name} ({result.card.set_code.upper()} "
                f"#{result.card.collector_number}), {percent}% sure",
                "success",
            )
            return
        self.pending = result
        self.window.show_candidates(result.candidates, title=result.title)
        self.window.show_status(
            f"{percent}% sure: {result.reason} Choose the printing and click Add, or press Space to rescan."
        )

    def clear_pending(self) -> None:
        if self.pending is not None:
            self.pending = None
            self.window.clear_candidate_highlight()

    def shutdown(self) -> None:
        if self._thread is not None and self._thread.isRunning():
            self._thread.wait(5000)
