"""Match a flattened card image to a Scryfall printing, with a confidence score.

Order of evidence, strongest first:

1. The set code and collector number printed at the bottom left name one
   printing exactly. The title is still read and has to agree with it.
2. The title names the card. If the collector number was read, it picks the
   printing among that card's printings. Otherwise the printings are ranked
   by how close their Scryfall image is to the capture.

``AUTO_ADD_CONFIDENCE`` is the score at which the app adds a row without
asking. Below it the candidates are shown and the app waits for a pick.
"""

from __future__ import annotations

import difflib
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

import cv2
import numpy as np

from nodoubt_scanner.models import Card
from nodoubt_scanner.recognition.detect import difference_hash, hamming
from nodoubt_scanner.recognition.ocr import OcrEngine
from nodoubt_scanner.recognition.textparse import (
    CollectorInfo,
    clean_title,
    parse_collector_lines,
    set_code_variants,
)

logger = logging.getLogger(__name__)

AUTO_ADD_CONFIDENCE = 0.85
_NAME_CUTOFF = 0.72
_MAX_CANDIDATES = 12
_HASH_BITS = 256

# Regions of an upright card, as fractions (x0, y0, x1, y1), and the height
# in pixels each crop is resized to before OCR. The text detector misses
# lettering that is too small or sits in a thin strip, so crops are enlarged
# and padded.
_TITLE_REGION = (0.03, 0.02, 0.88, 0.13)
_TITLE_HEIGHT = 150
_COLLECTOR_REGION = (0.0, 0.88, 0.62, 1.0)
_COLLECTOR_HEIGHT = 330
_PADDING = 40


class Catalog(Protocol):
    def card_count(self) -> int: ...

    def all_names(self) -> list[str]: ...

    def printings_by_name(self, name: str) -> list[Card]: ...

    def get_by_set_code_and_number(self, set_code: str, collector_number: str) -> Card | None: ...

    def cache_image(self, card: Card, size: str = "small") -> Path | None: ...


@dataclass
class Recognition:
    """What one capture was matched to. ``card`` is None when nothing matched."""

    card: Card | None = None
    candidates: list[Card] = field(default_factory=list)
    confidence: float = 0.0
    title: str = ""
    collector: CollectorInfo = field(default_factory=CollectorInfo)
    reason: str = ""

    @property
    def language(self) -> str:
        return self.collector.language or "en"

    @property
    def is_confident(self) -> bool:
        return self.card is not None and self.confidence >= AUTO_ADD_CONFIDENCE


class NameIndex:
    """Lower-cased card names for fuzzy lookup. Either face of a two-sided card matches."""

    def __init__(self, names: list[str]):
        self._by_key: dict[str, str] = {}
        for name in names:
            self._by_key.setdefault(name.lower(), name)
            if " // " in name:
                for face in name.split(" // "):
                    self._by_key.setdefault(face.lower(), name)
        self._keys = list(self._by_key)

    def best(self, title: str) -> tuple[str | None, float]:
        """The catalog name closest to ``title`` and how close it is, 0 to 1."""
        key = title.strip().lower()
        if len(key) < 3:
            return None, 0.0
        if key in self._by_key:
            return self._by_key[key], 1.0
        close = difflib.get_close_matches(key, self._keys, n=1, cutoff=_NAME_CUTOFF)
        if not close:
            return None, 0.0
        score = difflib.SequenceMatcher(None, key, close[0]).ratio()
        return self._by_key[close[0]], score


class Recognizer:
    def __init__(self, catalog: Catalog, ocr: OcrEngine, *, rank_by_image: bool = True):
        self.catalog = catalog
        self.ocr = ocr
        self.rank_by_image = rank_by_image
        self._index: NameIndex | None = None
        self._index_size = -1

    def recognize(self, card_image: np.ndarray) -> Recognition:
        """Match an upright (or upside-down) flattened card image."""
        best = Recognition(reason="No readable title or collector number.")
        for view in (card_image, cv2.rotate(card_image, cv2.ROTATE_180)):
            result = self._recognize_view(view)
            if result.confidence > best.confidence or (best.card is None and result.card is not None):
                best = result
            if best.is_confident:
                break
        return best

    def _recognize_view(self, image: np.ndarray) -> Recognition:
        title = self._read_title(image)
        collector = self._read_collector(image)
        name, name_score = self._names().best(title)
        result = Recognition(title=title, collector=collector)

        exact = self._exact_printing(collector, name)
        if exact is not None:
            agreement = _name_agreement(title, exact.name)
            if agreement >= 0.6:
                result.card = exact
                result.candidates = [exact]
                result.confidence = min(1.0, 0.72 + 0.28 * agreement)
                result.reason = "Set code and collector number match, and the title agrees."
                return result
            if not title:
                result.card = exact
                result.candidates = [exact]
                result.confidence = 0.7
                result.reason = "Set code and collector number match. The title was not readable."
                return result

        if name is None:
            result.reason = "No card name close to the title was found."
            return result

        printings = self.catalog.printings_by_name(name)
        wanted_language = collector.language or "en"
        in_language = [card for card in printings if card.lang == wanted_language] or printings
        if collector.number:
            numbered = [card for card in in_language if _same_number(card, collector.number)]
            if len(numbered) == 1:
                result.card = numbered[0]
                result.candidates = _first(numbered[0], in_language)
                result.confidence = min(0.97, 0.55 + 0.42 * name_score)
                result.reason = "Title matches and the collector number picks one printing."
                return result
            if numbered:
                in_language = numbered

        if len(in_language) == 1:
            result.card = in_language[0]
            result.candidates = in_language
            result.confidence = min(0.95, 0.5 + 0.45 * name_score)
            result.reason = "Title matches a card with a single printing."
            return result

        ranked, margin = self._rank_by_image(image, in_language)
        result.card = ranked[0] if ranked else None
        result.candidates = ranked[:_MAX_CANDIDATES]
        result.confidence = min(0.9, 0.45 * name_score + 0.45 * margin)
        if result.is_confident:
            result.reason = "Title matches, and one printing's image is clearly the closest."
        else:
            result.reason = "Title matches a card with several printings. Pick the printing."
        return result

    def _names(self) -> NameIndex:
        size = self.catalog.card_count()
        if self._index is None or size != self._index_size:
            self._index = NameIndex(self.catalog.all_names())
            self._index_size = size
        return self._index

    def _read_title(self, image: np.ndarray) -> str:
        lines = self.ocr.read(_crop(image, _TITLE_REGION, _TITLE_HEIGHT))
        return clean_title([(line.x, line.text) for line in lines])

    def _read_collector(self, image: np.ndarray) -> CollectorInfo:
        lines = self.ocr.read(_crop(image, _COLLECTOR_REGION, _COLLECTOR_HEIGHT))
        ordered = sorted(lines, key=lambda line: (round(line.y / 12.0), line.x))
        return parse_collector_lines([line.text for line in ordered])

    def _exact_printing(self, collector: CollectorInfo, name: str | None) -> Card | None:
        if not collector.number:
            return None
        fallback: Card | None = None
        for code in collector.set_codes:
            for variant in set_code_variants(code):
                card = self.catalog.get_by_set_code_and_number(variant, collector.number)
                if card is None:
                    continue
                if name is not None and card.name == name:
                    return card
                # A look-alike swap can land on a real but wrong set, so a
                # swapped code only counts when the title names the same card.
                if fallback is None and variant == code:
                    fallback = card
        return fallback

    def _rank_by_image(self, image: np.ndarray, printings: list[Card]) -> tuple[list[Card], float]:
        """Order printings by image likeness. ``margin`` is 0 to 1: how clearly the first one wins."""
        if not self.rank_by_image or len(printings) < 2:
            return printings, 0.0
        target = difference_hash(image)
        scored: list[tuple[int, int, Card]] = []
        for position, card in enumerate(printings[: _MAX_CANDIDATES * 2]):
            try:
                path = self.catalog.cache_image(card, size="small")
                reference = cv2.imread(str(path)) if path is not None else None
            except Exception as exc:
                logger.info("No reference image for ranking (%s)", type(exc).__name__)
                reference = None
            if reference is None:
                continue
            scored.append((hamming(target, difference_hash(reference)), position, card))
        if len(scored) < 2:
            return printings, 0.0
        scored.sort(key=lambda item: (item[0], item[1]))
        best, runner_up = scored[0][0], scored[1][0]
        if best > _HASH_BITS * 0.3:
            margin = 0.0
        else:
            margin = min(1.0, (runner_up - best) / 24.0)
        ranked = [card for _distance, _position, card in scored]
        ranked += [card for card in printings if card not in ranked]
        return ranked, margin


def _crop(image: np.ndarray, region: tuple[float, float, float, float], out_height: int) -> np.ndarray:
    height, width = image.shape[:2]
    x0, y0, x1, y1 = region
    part = image[int(height * y0) : int(height * y1), int(width * x0) : int(width * x1)]
    scale = out_height / max(1, part.shape[0])
    part = cv2.resize(part, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    return cv2.copyMakeBorder(part, _PADDING, _PADDING, _PADDING, _PADDING, cv2.BORDER_REPLICATE)


def _name_agreement(title: str, name: str) -> float:
    """How well an OCR'd title fits a catalog name. Either face of a two-sided card counts."""
    key = title.strip().lower()
    if not key:
        return 0.0
    options = [name.lower()] + [face.lower() for face in name.split(" // ")]
    return max(difflib.SequenceMatcher(None, key, option).ratio() for option in options)


def _same_number(card: Card, number: str) -> bool:
    return card.collector_number.lstrip("0").lower() == number.lstrip("0").lower()


def _first(card: Card, cards: list[Card]) -> list[Card]:
    return [card] + [other for other in cards if other is not card][: _MAX_CANDIDATES - 1]
