"""Camera controls are applied and stored per camera. No device is opened."""

import os

import cv2

from nodoubt_scanner.camera import OpenCVCamera, apply_capture_settings
from nodoubt_scanner.models import CameraSettings
from nodoubt_scanner.settings_store import SettingsStore


class _PropCap:
    def __init__(self):
        self.props: list[tuple[int, float]] = []

    def set(self, prop, value):
        self.props.append((int(prop), float(value)))
        return True


def test_apply_manual_exposure_and_focus_on_directshow():
    cap = _PropCap()
    settings = CameraSettings(
        camera_id="0",
        width=1920,
        height=1080,
        exposure=-8,
        exposure_auto=False,
        focus=40,
        focus_auto=False,
    )
    apply_capture_settings(cap, settings, backend="dshow")
    props = dict(cap.props)
    assert props[cv2.CAP_PROP_FRAME_WIDTH] == 1920
    assert props[cv2.CAP_PROP_FRAME_HEIGHT] == 1080
    assert props[cv2.CAP_PROP_AUTO_EXPOSURE] == 0.25
    assert props[cv2.CAP_PROP_EXPOSURE] == -8
    assert props[cv2.CAP_PROP_AUTOFOCUS] == 0
    assert props[cv2.CAP_PROP_FOCUS] == 40


def test_apply_auto_exposure_and_focus_skips_manual_values():
    cap = _PropCap()
    settings = CameraSettings(camera_id="0", exposure_auto=True, focus_auto=True)
    apply_capture_settings(cap, settings, backend="dshow")
    props = dict(cap.props)
    assert props[cv2.CAP_PROP_AUTO_EXPOSURE] == 0.75
    assert cv2.CAP_PROP_EXPOSURE not in props
    assert props[cv2.CAP_PROP_AUTOFOCUS] == 1
    assert cv2.CAP_PROP_FOCUS not in props


def test_non_windows_auto_exposure_uses_zero_and_one():
    cap = _PropCap()
    apply_capture_settings(
        cap,
        CameraSettings(camera_id="0", exposure_auto=False, exposure=-4),
        backend="any",
    )
    props = dict(cap.props)
    assert props[cv2.CAP_PROP_AUTO_EXPOSURE] == 0.0
    assert props[cv2.CAP_PROP_EXPOSURE] == -4


def test_list_devices_probes_directshow_on_windows(monkeypatch):
    created = []

    class _Capture:
        def __init__(self, index, api):
            self.index = index
            self.api = api
            self.released = False
            created.append(self)

        def isOpened(self):
            return self.index in (0, 2)

        def release(self):
            self.released = True

    monkeypatch.setattr(cv2, "VideoCapture", _Capture)
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr("nodoubt_scanner.camera.directshow_device_names", lambda: [])
    camera = OpenCVCamera(max_index=4)
    assert camera.list_devices() == [("0", "Camera 0"), ("2", "Camera 2")]
    assert [item.api for item in created] == [cv2.CAP_DSHOW] * 4
    assert all(item.released for item in created)


def test_camera_settings_round_trip_in_sqlite(db):
    store = SettingsStore(db)
    store.save_camera(
        CameraSettings(
            camera_id="0",
            width=1920,
            height=1080,
            exposure=-8,
            exposure_auto=False,
            focus=40,
            focus_auto=False,
        )
    )
    store.save_camera(
        CameraSettings(
            camera_id="1",
            width=640,
            height=480,
            exposure=-3,
            exposure_auto=True,
            focus=0,
            focus_auto=True,
        )
    )
    store.save_last_camera_id("0")
    reopened = SettingsStore(db)
    first = reopened.load_camera("0")
    second = reopened.load_camera("1")
    assert first is not None and second is not None
    assert (first.width, first.height, first.exposure, first.exposure_auto) == (
        1920,
        1080,
        -8,
        False,
    )
    assert (first.focus, first.focus_auto) == (40, False)
    assert (second.width, second.exposure_auto, second.focus_auto) == (640, True, True)
    assert reopened.load_last_camera_id() == "0"
    assert reopened.load_camera("9") is None


def test_windows_devices_are_listed_by_name_without_opening_them(monkeypatch):
    def refuse(*_args, **_kwargs):
        raise AssertionError("listing by name must not open a camera")

    monkeypatch.setattr(cv2, "VideoCapture", refuse)
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(
        "nodoubt_scanner.camera.directshow_device_names",
        lambda: ["c922 Pro Stream Webcam", "OBS Virtual Camera", "", "OBS Virtual Camera"],
    )
    camera = OpenCVCamera()
    assert camera.list_devices() == [
        ("0", "c922 Pro Stream Webcam"),
        ("1", "OBS Virtual Camera"),
        ("2", "Camera 2"),
        ("3", "OBS Virtual Camera (2)"),
    ]


def test_device_names_are_empty_off_windows(monkeypatch):
    from nodoubt_scanner.camera_names import directshow_device_names

    monkeypatch.setattr(os, "name", "posix")
    assert directshow_device_names() == []


class _FakeCapture:
    """Stands in for cv2.VideoCapture. Each read takes ``delay`` seconds."""

    def __init__(self, index, api, delay=0.01):
        self.index = index
        self.api = api
        self.delay = delay
        self.props = {}
        self.reads = 0
        self.released = False

    def isOpened(self):
        return not self.released

    def set(self, prop, value):
        self.props[prop] = value
        return True

    def read(self):
        import time

        import numpy as np

        time.sleep(self.delay)
        self.reads += 1
        return True, np.full((4, 4, 3), self.reads % 250, np.uint8)

    def release(self):
        self.released = True


def _wait_for_frame(camera, timeout=2.0):
    import time

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        frame = camera.read()
        if frame is not None:
            return frame
        time.sleep(0.005)
    return None


def test_frames_are_read_in_the_background(monkeypatch):
    created = []

    def capture(index, api):
        created.append(_FakeCapture(index, api))
        return created[-1]

    monkeypatch.setattr(cv2, "VideoCapture", capture)
    monkeypatch.setattr(os, "name", "nt")
    camera = OpenCVCamera()
    camera.open("0")
    try:
        assert _wait_for_frame(camera) is not None
        assert created[0].props[cv2.CAP_PROP_FOURCC] == cv2.VideoWriter_fourcc(*"MJPG")
        assert camera.is_open()
    finally:
        camera.close()
    assert created[0].released
    assert not camera.is_open()
    assert camera.read() is None


def test_read_does_not_wait_for_a_slow_camera(monkeypatch):
    import time

    monkeypatch.setattr(cv2, "VideoCapture", lambda index, api: _FakeCapture(index, api, delay=0.3))
    monkeypatch.setattr(os, "name", "nt")
    camera = OpenCVCamera()
    camera.open("0")
    try:
        assert _wait_for_frame(camera) is not None
        started = time.monotonic()
        for _ in range(20):
            camera.read()
        assert time.monotonic() - started < 0.1
        assert camera.read() is None
    finally:
        camera.close()


def test_settings_can_be_applied_while_frames_are_read(monkeypatch):
    created = []

    def capture(index, api):
        created.append(_FakeCapture(index, api))
        return created[-1]

    monkeypatch.setattr(cv2, "VideoCapture", capture)
    monkeypatch.setattr(os, "name", "nt")
    camera = OpenCVCamera()
    camera.open("0")
    try:
        _wait_for_frame(camera)
        camera.apply(CameraSettings(camera_id="0", width=1920, height=1080))
        assert created[0].props[cv2.CAP_PROP_FRAME_WIDTH] == 1920
        assert _wait_for_frame(camera) is not None
    finally:
        camera.close()


def test_close_and_apply_do_not_wait_forever_for_a_stuck_camera(monkeypatch):
    import threading
    import time

    from nodoubt_scanner import camera as camera_module

    stuck = threading.Event()

    class _StuckCapture(_FakeCapture):
        def read(self):
            stuck.wait(30)
            return False, None

    monkeypatch.setattr(cv2, "VideoCapture", lambda index, api: _StuckCapture(index, api))
    monkeypatch.setattr(os, "name", "nt")
    monkeypatch.setattr(camera_module, "_LOCK_WAIT_SECONDS", 0.1)
    camera = OpenCVCamera()
    camera.open("0")
    try:
        time.sleep(0.05)
        started = time.monotonic()
        camera.apply(CameraSettings(camera_id="0", width=1920, height=1080))
        assert time.monotonic() - started < 1.0
        started = time.monotonic()
        camera.close()
        assert time.monotonic() - started < 5.0
        assert not camera.is_open()
    finally:
        stuck.set()
