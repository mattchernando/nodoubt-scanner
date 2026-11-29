"""Offline text recognition. RapidOCR runs its bundled ONNX models on the CPU.

The engine is created on first use because loading the models takes a moment
and the manual-add workflow never needs them. Tests pass a fake with the same
``read`` method.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from typing import Protocol

import numpy as np


@dataclass(frozen=True)
class OcrLine:
    text: str
    score: float
    x: float
    y: float


class OcrEngine(Protocol):
    def read(self, image: np.ndarray) -> list[OcrLine]:
        """Text found in a BGR image, with each line's centre position."""


class RapidOcrEngine:
    def __init__(self) -> None:
        self._engine = None
        self._lock = threading.Lock()

    def _load(self):
        if self._engine is None:
            import logging

            from rapidocr import RapidOCR

            # RapidOCR logs every call at INFO.
            logging.getLogger("RapidOCR").setLevel(logging.WARNING)
            self._engine = RapidOCR()
        return self._engine

    def read(self, image: np.ndarray) -> list[OcrLine]:
        with self._lock:
            result = self._load()(image)
        texts = getattr(result, "txts", None)
        if not texts:
            return []
        boxes = getattr(result, "boxes", None)
        scores = getattr(result, "scores", None)
        lines: list[OcrLine] = []
        for index, text in enumerate(texts):
            x = y = 0.0
            if boxes is not None and index < len(boxes):
                points = np.asarray(boxes[index], dtype=np.float32).reshape(-1, 2)
                x, y = float(points[:, 0].mean()), float(points[:, 1].mean())
            score = float(scores[index]) if scores is not None and index < len(scores) else 0.0
            lines.append(OcrLine(text=str(text), score=score, x=x, y=y))
        return lines
