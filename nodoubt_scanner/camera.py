"""Webcam preview source. Tests use a fake; the app uses OpenCV.

Frames are read on a background thread. Reading blocks until the camera has
a frame, which is 33 ms at 30 frames a second and far longer when a camera
is slow, and the window froze for that long on every tick when it read
frames itself. ``read`` hands over the newest frame, or None when nothing
new has arrived since the last call.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Protocol

import cv2

from nodoubt_scanner.camera_names import directshow_device_names, unique_labels
from nodoubt_scanner.models import CameraSettings

logger = logging.getLogger(__name__)

# How long apply() and close() wait for the reader to let go of the capture.
# A driver that never returns from a read would otherwise freeze the window.
_LOCK_WAIT_SECONDS = 2.0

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


def request_compressed_video(cap) -> None:
    """Ask a DirectShow camera for MJPG.

    Uncompressed video does not fit through USB 2 at high resolution, so a
    webcam asked for 1920 x 1080 without this delivers about 5 frames a
    second. MJPG gives 30. A camera that has no MJPG mode ignores the request.
    """
    cap.set(cv2.CAP_PROP_FOURCC, float(cv2.VideoWriter_fourcc(*"MJPG")))


def apply_capture_settings(cap, settings: CameraSettings, backend: str) -> None:
    """Push resolution, exposure, and focus onto an OpenCV capture."""
    if backend == "dshow":
        request_compressed_video(cap)
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, float(settings.width))
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, float(settings.height))
    if backend == "dshow":
        # Some drivers fall back to uncompressed video when the size changes.
        request_compressed_video(cap)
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
        # Guards the capture object. The reader holds it while it waits for
        # a frame, so settings changes land between frames.
        self._lock = threading.Lock()
        self._reader: threading.Thread | None = None
        self._stop = threading.Event()
        self._latest = None
        self._fresh = False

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
        if self.backend == "dshow":
            request_compressed_video(cap)
        self._cap = cap
        self._stop.clear()
        self._reader = threading.Thread(target=self._read_loop, name="camera-reader", daemon=True)
        self._reader.start()

    def _read_loop(self) -> None:
        while not self._stop.is_set():
            with self._lock:
                cap = self._cap
                if cap is None:
                    return
                ok, frame = cap.read()
            if ok:
                self._latest = frame
                self._fresh = True
                # Give apply() and close() a turn at the lock.
                time.sleep(0.001)
            else:
                time.sleep(0.02)

    def apply(self, settings: CameraSettings) -> None:
        if not self._lock.acquire(timeout=_LOCK_WAIT_SECONDS):
            logger.warning("The camera is not responding. Settings were not applied.")
            return
        try:
            if self._cap is None:
                return
            apply_capture_settings(self._cap, settings, self.backend)
        finally:
            self._lock.release()

    def read(self):
        """The newest frame, or None when no new frame has arrived since the last call."""
        if not self._fresh:
            return None
        self._fresh = False
        return self._latest

    def close(self) -> None:
        self._stop.set()
        reader = self._reader
        if reader is not None and reader is not threading.current_thread():
            reader.join(timeout=3.0)
        self._reader = None
        if self._lock.acquire(timeout=_LOCK_WAIT_SECONDS):
            try:
                if self._cap is not None:
                    self._cap.release()
                    self._cap = None
            finally:
                self._lock.release()
        else:
            # The reader is stuck inside the driver. Let go of the capture
            # without releasing it. The reader is a daemon thread and ends
            # with the process.
            logger.warning("The camera is not responding. Closed without releasing it.")
            self._cap = None
        self._latest = None
        self._fresh = False

    def is_open(self) -> bool:
        return self._cap is not None and bool(self._cap.isOpened())
