"""Card outline detection, flattening, and the Auto-capture gate."""

from __future__ import annotations

import cv2
import numpy as np

from nodoubt_scanner.recognition.detect import (
    CARD_HEIGHT,
    CARD_WIDTH,
    CaptureGate,
    deskew,
    difference_hash,
    find_card_quad,
    hamming,
)


def _card(width: int = 252, height: int = 352) -> np.ndarray:
    """A pale card with a red block in its top-left corner."""
    card = np.full((height, width, 3), (215, 220, 225), np.uint8)
    cv2.rectangle(card, (0, 0), (width - 1, height - 1), (20, 20, 20), 8)
    cv2.rectangle(card, (20, 20), (90, 70), (0, 0, 220), -1)
    return card


def _frame(card: np.ndarray, angle: float, *, size: tuple[int, int] = (1280, 720)) -> np.ndarray:
    frame = np.full((size[1], size[0], 3), (60, 70, 65), np.uint8)
    height, width = card.shape[:2]
    corners = np.float32([[0, 0], [width, 0], [width, height], [0, height]])
    radians = np.deg2rad(angle)
    rotation = np.float32(
        [[np.cos(radians), -np.sin(radians)], [np.sin(radians), np.cos(radians)]]
    )
    placed = (corners - np.float32([width / 2, height / 2])) @ rotation.T
    placed += np.float32([size[0] / 2, size[1] / 2])
    matrix = cv2.getPerspectiveTransform(corners, placed.astype(np.float32))
    warped = cv2.warpPerspective(card, matrix, size)
    mask = cv2.warpPerspective(np.full((height, width), 255, np.uint8), matrix, size)
    frame[mask > 0] = warped[mask > 0]
    return frame


def _red_corner(flat: np.ndarray) -> str:
    """Which corner of the flattened card holds the red block."""
    height, width = flat.shape[:2]
    corners = {
        "top-left": flat[: height // 4, : width // 2],
        "bottom-right": flat[-height // 4 :, width // 2 :],
        "top-right": flat[: height // 4, width // 2 :],
        "bottom-left": flat[-height // 4 :, : width // 2],
    }

    def redness(part: np.ndarray) -> float:
        return float(part[:, :, 2].mean() - part[:, :, 1].mean())

    return max(corners, key=lambda name: redness(corners[name]))


def test_finds_a_tilted_card_and_flattens_it():
    frame = _frame(_card(), 9)
    quad = find_card_quad(frame)
    assert quad is not None
    assert quad.shape == (4, 2)
    flat = deskew(frame, quad)
    assert flat.shape[:2] == (CARD_HEIGHT, CARD_WIDTH)
    assert _red_corner(flat) == "top-left"


def test_upside_down_view_is_the_other_orientation():
    frame = _frame(_card(), 9)
    quad = find_card_quad(frame)
    assert _red_corner(deskew(frame, quad, upside_down=True)) == "bottom-right"


def test_sideways_card_comes_out_portrait():
    frame = _frame(_card(), 90)
    quad = find_card_quad(frame)
    assert quad is not None
    flat = deskew(frame, quad)
    assert flat.shape[0] > flat.shape[1]
    assert _red_corner(flat) in {"top-left", "bottom-right"}


def test_a_larger_card_keeps_its_detail():
    frame = _frame(_card(630, 880), 3, size=(1920, 1080))
    quad = find_card_quad(frame)
    flat = deskew(frame, quad)
    assert flat.shape[0] > CARD_HEIGHT
    assert abs(flat.shape[1] / flat.shape[0] - CARD_WIDTH / CARD_HEIGHT) < 0.01


def test_empty_frame_has_no_card():
    frame = np.full((720, 1280, 3), (60, 70, 65), np.uint8)
    assert find_card_quad(frame) is None


def test_a_square_is_not_a_card():
    frame = np.full((720, 1280, 3), (60, 70, 65), np.uint8)
    cv2.rectangle(frame, (400, 150), (800, 550), (220, 220, 220), -1)
    assert find_card_quad(frame) is None


def test_difference_hash_tells_images_apart():
    plain = _card()
    other = plain.copy()
    cv2.circle(other, (126, 200), 90, (30, 160, 40), -1)
    assert hamming(difference_hash(plain), difference_hash(plain.copy())) == 0
    assert hamming(difference_hash(plain), difference_hash(other)) > 15


QUAD = np.float32([[100, 100], [300, 100], [300, 380], [100, 380]])


def test_gate_fires_once_after_the_card_is_still():
    gate = CaptureGate(still_seconds=0.5)
    assert not gate.update(QUAD, 0.0, 1000.0, signature=1)
    assert not gate.update(QUAD, 0.3, 1000.0, signature=1)
    assert gate.update(QUAD, 0.6, 1000.0, signature=1)
    assert not gate.update(QUAD, 0.9, 1000.0, signature=1)
    assert not gate.update(QUAD, 5.0, 1000.0, signature=1)


def test_gate_waits_while_the_card_moves():
    gate = CaptureGate(still_seconds=0.5)
    assert not gate.update(QUAD, 0.0, 1000.0, signature=1)
    assert not gate.update(QUAD + 40, 0.4, 1000.0, signature=1)
    assert not gate.update(QUAD + 40, 0.8, 1000.0, signature=1)
    assert gate.update(QUAD + 40, 1.0, 1000.0, signature=1)


def test_gate_rearms_when_the_card_leaves():
    gate = CaptureGate(still_seconds=0.5, absent_frames=3)
    gate.update(QUAD, 0.0, 1000.0, signature=1)
    assert gate.update(QUAD, 0.6, 1000.0, signature=1)
    for step in range(3):
        assert not gate.update(None, 0.7 + step / 10, 1000.0)
    assert not gate.update(QUAD, 1.5, 1000.0, signature=1)
    assert gate.update(QUAD, 2.1, 1000.0, signature=1)


def test_gate_fires_again_for_a_new_card_in_the_same_spot():
    gate = CaptureGate(still_seconds=0.5, changed_bits=40)
    first = (1 << 256) - 1
    gate.update(QUAD, 0.0, 1000.0, signature=first)
    assert gate.update(QUAD, 0.6, 1000.0, signature=first)
    assert not gate.update(QUAD, 0.9, 1000.0, signature=first ^ 0b111)
    assert gate.update(QUAD, 1.2, 1000.0, signature=0)
