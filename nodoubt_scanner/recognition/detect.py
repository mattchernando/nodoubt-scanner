"""Find the card outline in a frame, flatten it, and decide when to capture.

A Magic card is 63 x 88 mm. The detector looks for the largest four-sided
outline with roughly that shape and returns its corners. ``deskew`` warps
those corners to an upright image at least 488 x 680, the size of Scryfall's
"normal" card image, and larger when the camera saw the card in more detail,
because the collector line is only a few pixels tall. The detector cannot
tell a card from the same card turned upside down, so the matcher also tries
the 180-degree view.
"""

from __future__ import annotations

import cv2
import numpy as np

CARD_WIDTH = 488
CARD_HEIGHT = 680
_CARD_RATIO = 63.0 / 88.0
_RATIO_TOLERANCE = 0.16
_MIN_FRAME_FRACTION = 0.04
_MAX_FRAME_FRACTION = 0.97
# The outline is searched for in a copy this many pixels on its long side.
# Searching a full 1080p frame costs up to 90 ms, which stalls the preview.
_SEARCH_SIZE = 480


def find_card_quad(frame: np.ndarray) -> np.ndarray | None:
    """Corners of the card as a 4x2 float32 array, or None when no card is found.

    Corners are ordered top-left, top-right, bottom-right, bottom-left as they
    appear in the frame. That says nothing about which way up the card is.
    """
    if frame is None or frame.ndim != 3 or frame.shape[0] < 40 or frame.shape[1] < 40:
        return None
    scale = min(1.0, _SEARCH_SIZE / max(frame.shape[0], frame.shape[1]))
    small = frame
    if scale < 1.0:
        small = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gray = cv2.cvtColor(small, cv2.COLOR_BGR2GRAY)
    gray = cv2.GaussianBlur(gray, (5, 5), 0)
    frame_area = float(small.shape[0] * small.shape[1])
    for mask in _edge_masks(gray):
        quad = _largest_card_quad(mask, frame_area)
        if quad is not None:
            return quad / scale
    return None


def _edge_masks(gray: np.ndarray):
    edges = cv2.Canny(gray, 40, 120)
    yield cv2.dilate(edges, np.ones((3, 3), np.uint8), iterations=2)
    # A card on a plain mat can have soft edges that Canny misses. Otsu splits
    # card from background by brightness; try both polarities.
    _, bright = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    yield bright
    yield cv2.bitwise_not(bright)


def _largest_card_quad(mask: np.ndarray, frame_area: float) -> np.ndarray | None:
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    for contour in sorted(contours, key=cv2.contourArea, reverse=True)[:6]:
        area = cv2.contourArea(contour)
        if area < frame_area * _MIN_FRAME_FRACTION:
            break
        if area > frame_area * _MAX_FRAME_FRACTION:
            continue
        perimeter = cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, 0.02 * perimeter, True)
        if len(approx) == 4 and cv2.isContourConvex(approx):
            quad = order_corners(approx.reshape(4, 2).astype(np.float32))
        else:
            # Rounded corners or a finger over an edge leave more than four
            # points. The tightest rotated rectangle still fits a flat card.
            box = cv2.boxPoints(cv2.minAreaRect(contour))
            if area < 0.85 * cv2.contourArea(box):
                continue
            quad = order_corners(box.astype(np.float32))
        if _looks_like_a_card(quad):
            return quad
    return None


def order_corners(points: np.ndarray) -> np.ndarray:
    """Order four points top-left, top-right, bottom-right, bottom-left."""
    points = np.asarray(points, dtype=np.float32).reshape(4, 2)
    centre = points.mean(axis=0)
    angles = np.arctan2(points[:, 1] - centre[1], points[:, 0] - centre[0])
    clockwise = points[np.argsort(angles)]
    # Start from the corner nearest the frame's top-left.
    start = int(np.argmin(clockwise.sum(axis=1)))
    return np.roll(clockwise, -start, axis=0)


def _side_lengths(quad: np.ndarray) -> tuple[float, float]:
    top = np.linalg.norm(quad[1] - quad[0])
    right = np.linalg.norm(quad[2] - quad[1])
    bottom = np.linalg.norm(quad[2] - quad[3])
    left = np.linalg.norm(quad[3] - quad[0])
    return float((top + bottom) / 2.0), float((left + right) / 2.0)


def _looks_like_a_card(quad: np.ndarray) -> bool:
    width, height = _side_lengths(quad)
    if width < 20 or height < 20:
        return False
    ratio = min(width, height) / max(width, height)
    return abs(ratio - _CARD_RATIO) <= _RATIO_TOLERANCE


def deskew(frame: np.ndarray, quad: np.ndarray, *, upside_down: bool = False) -> np.ndarray:
    """Warp the card to an upright image with the card's 488:680 shape.

    The result is ``CARD_WIDTH`` x ``CARD_HEIGHT`` or up to twice that when
    the card is larger than that in the frame, so no detail is thrown away.
    A card lying sideways in the frame is turned so its long side is vertical.
    ``upside_down`` returns the other of the two possible orientations.
    """
    quad = order_corners(quad)
    width, height = _side_lengths(quad)
    if width > height:
        quad = np.roll(quad, -1, axis=0)
    if upside_down:
        quad = np.roll(quad, 2, axis=0)
    scale = min(2.0, max(1.0, max(width, height) / CARD_HEIGHT))
    out_width, out_height = int(round(CARD_WIDTH * scale)), int(round(CARD_HEIGHT * scale))
    target = np.array(
        [[0, 0], [out_width - 1, 0], [out_width - 1, out_height - 1], [0, out_height - 1]],
        dtype=np.float32,
    )
    matrix = cv2.getPerspectiveTransform(quad.astype(np.float32), target)
    return cv2.warpPerspective(frame, matrix, (out_width, out_height), flags=cv2.INTER_CUBIC)


def difference_hash(image: np.ndarray, size: int = 16) -> int:
    """Perceptual hash: one bit per neighbouring-pixel comparison, ``size*size`` bits."""
    gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY) if image.ndim == 3 else image
    small = cv2.resize(gray, (size + 1, size), interpolation=cv2.INTER_AREA)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    value = 0
    for bit in bits:
        value = (value << 1) | int(bit)
    return value


def hamming(left: int, right: int) -> int:
    return bin(left ^ right).count("1")


class CaptureGate:
    """Say when to capture in Auto mode: once per card, after it stops moving.

    A capture fires when the outline has stayed put for ``still_seconds``. The
    same card is then ignored until the frame has been empty for a moment, or
    until what is inside the outline looks different, which is how a new card
    dropped on top of the last one is noticed.
    """

    def __init__(
        self,
        *,
        still_seconds: float = 0.5,
        move_fraction: float = 0.012,
        absent_frames: int = 5,
        changed_bits: int = 40,
    ):
        self.still_seconds = still_seconds
        self.move_fraction = move_fraction
        self.absent_frames = absent_frames
        self.changed_bits = changed_bits
        self._anchor: np.ndarray | None = None
        self._since = 0.0
        self._missing = 0
        self._captured: int | None = None

    def reset(self) -> None:
        self._anchor = None
        self._missing = 0
        self._captured = None

    def update(
        self,
        quad: np.ndarray | None,
        now: float,
        frame_diagonal: float,
        signature: int | None = None,
    ) -> bool:
        """Feed one frame's outline. True means capture this frame."""
        if quad is None:
            self._missing += 1
            if self._missing >= self.absent_frames:
                self._anchor = None
                self._captured = None
            return False
        self._missing = 0
        if self._anchor is None or self._moved(quad, frame_diagonal):
            self._anchor = quad.copy()
            self._since = now
            return False
        if now - self._since < self.still_seconds:
            return False
        if self._captured is not None:
            if signature is None or hamming(signature, self._captured) < self.changed_bits:
                return False
        # Without a signature the gate can only re-arm when the card leaves.
        self._captured = signature if signature is not None else 0
        return True

    def _moved(self, quad: np.ndarray, frame_diagonal: float) -> bool:
        shift = float(np.max(np.linalg.norm(quad - self._anchor, axis=1)))
        return shift > self.move_fraction * max(frame_diagonal, 1.0)
