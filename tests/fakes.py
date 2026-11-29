"""Test doubles for the webcam and the Scryfall HTTP client."""

from __future__ import annotations

from nodoubt_scanner.models import CameraSettings


class FakeCamera:
    def __init__(self, devices: list[tuple[str, str]] | None = None):
        self.devices = devices or [("0", "Camera 0"), ("1", "Camera 1")]
        self.opened: str | None = None
        self.applied: CameraSettings | None = None
        self.frame = None
        self.closed = False

    def list_devices(self) -> list[tuple[str, str]]:
        return list(self.devices)

    def open(self, camera_id: str) -> None:
        self.opened = str(camera_id)
        self.closed = False

    def apply(self, settings: CameraSettings) -> None:
        self.applied = settings

    def read(self):
        return self.frame

    def close(self) -> None:
        self.closed = True
        self.opened = None

    def is_open(self) -> bool:
        return self.opened is not None


class FakeClient:
    """Routes get_json / get_bytes without touching the network."""

    def __init__(self):
        self.json_routes: dict[str, object] = {}
        self.byte_routes: dict[str, bytes] = {}
        self.json_calls: list[str] = []
        self.byte_calls: list[tuple[str, str]] = []

    def get_json(self, url: str, timeout: float = 60):
        self.json_calls.append(url)
        if url not in self.json_routes:
            raise AssertionError(f"unexpected JSON url {url}")
        payload = self.json_routes[url]
        if isinstance(payload, Exception):
            raise payload
        return payload

    def get_bytes(self, url: str, accept: str = "*/*", timeout: float = 60) -> bytes:
        self.byte_calls.append((url, accept))
        if url not in self.byte_routes:
            raise AssertionError(f"unexpected bytes url {url}")
        return self.byte_routes[url]


class FakeTransport:
    def __init__(self):
        self.routes: dict[str, tuple[int, bytes]] = {}
        self.calls: list[dict] = []

    def request(self, url: str, headers: dict[str, str], timeout: float) -> tuple[int, bytes]:
        self.calls.append({"url": url, "headers": dict(headers), "timeout": timeout})
        if url not in self.routes:
            raise AssertionError(f"unexpected url {url}")
        return self.routes[url]
