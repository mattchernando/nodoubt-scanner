"""Webcam preview source. Tests use a fake; the app uses OpenCV."""

from __future__ import annotations

import os
from typing import Protocol

import cv2

from nodoubt_scanner.camera_names import directshow_device_names, unique_labels
from nodoubt_scanner.models import CameraSettings

# DirectShow uses 0.25 for manual exposure and 0.75 for auto. Other backends
# use 0 and 1. See OpenCV's videoio documentation for CAP_PROP_AUTO_EXPOSURE.
_DSHOW_MANUAL = 0.25
_DSHOW_AUTO = 0.75


class CameraError(RuntimeError):
    pass


class CameraSource(Protocol):
    def list_devices(self) -> list[tuple[str, str]]: ...

    def open(self, camera_id: str) -> None: ...

    def apply(self, settings: CameraSettings) -> None: ...

    def read(self): ...

    def close(self) -> None: ...

    def is_open(self) -> bool: ...


def exposure_auto_values(backend: str) -> tuple[float, float]:
    """Return (manual, auto) values for CAP_PROP_AUTO_EXPOSURE."""
    if backend == "dshow":
        return (_DSHOW_MANUAL, _DSHOW_AUTO)
    return (0.0, 1.0)


def apply_capture_settings(cap, settings: CameraSettings, backend: str) -> None:
    """Push resolution, exposure, and focus onto an OpenCV capture."""
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, float(settings.width))
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, float(settings.height))
    manual, auto = exposure_auto_values(backend)
    if settings.exposure_auto:
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, auto)
    else:
        cap.set(cv2.CAP_PROP_AUTO_EXPOSURE, manual)
        cap.set(cv2.CAP_PROP_EXPOSURE, float(settings.exposure))
    cap.set(cv2.CAP_PROP_AUTOFOCUS, 1.0 if settings.focus_auto else 0.0)
    if not settings.focus_auto:
        cap.set(cv2.CAP_PROP_FOCUS, float(settings.focus))


class OpenCVCamera:
    """Live preview via OpenCV. Windows uses DirectShow so exposure and focus stick."""

    def __init__(self, max_index: int = 5):
        self.max_index = max_index
        self.backend = "dshow" if os.name == "nt" else "any"
        self._cap = None

    def list_devices(self) -> list[tuple[str, str]]:
        if self.backend == "dshow":
            # Windows knows each device's name, and asking is much faster than
            # opening every index to see whether it exists.
            names = directshow_device_names()
            if names:
                return [(str(index), label) for index, label in enumerate(unique_labels(names))]
        api = cv2.CAP_DSHOW if self.backend == "dshow" else cv2.CAP_ANY
        found: list[tuple[str, str]] = []
        for index in range(self.max_index):
            cap = cv2.VideoCapture(index, api)
            try:
                if cap.isOpened():
                    found.append((str(index), f"Camera {index}"))
            finally:
                cap.release()
        return found

    def open(self, camera_id: str) -> None:
        self.close()
        api = cv2.CAP_DSHOW if self.backend == "dshow" else cv2.CAP_ANY
        cap = cv2.VideoCapture(int(camera_id), api)
        if not cap.isOpened():
            cap.release()
            raise CameraError(f"Could not open camera {camera_id}")
        self._cap = cap

    def apply(self, settings: CameraSettings) -> None:
        if self._cap is None:
            return
        apply_capture_settings(self._cap, settings, self.backend)

    def read(self):
        if self._cap is None:
            return None
        ok, frame = self._cap.read()
        if not ok:
            return None
        return frame

    def close(self) -> None:
        if self._cap is not None:
            self._cap.release()
            self._cap = None

    def is_open(self) -> bool:
        return self._cap is not None and bool(self._cap.isOpened())
