"""Shared fixtures. Network and webcams are blocked for the whole suite."""

from __future__ import annotations

import json
import os
import socket
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

REAL_URLOPEN = urllib.request.urlopen
_REAL_CREATE_CONNECTION = socket.create_connection

FIXTURES = Path(__file__).parent / "fixtures"
TLA_SCRYFALL = FIXTURES / "scryfall_20261026_tla.json"
STAGED_FIXTURE = FIXTURES / "staged_import_20261026_tla.csv"
MANABOX_FIXTURE = FIXTURES / "manabox_20261026_tla.csv"
LOCATIONS_FIXTURE = FIXTURES / "locations.csv"

# The TLA bulk extract was frozen at this instant. Freshness tests start here.
FIXTURE_DOWNLOADED_AT = datetime(2026, 10, 26, tzinfo=timezone.utc)


def _loopback(address) -> bool:
    host = address[0] if isinstance(address, tuple) else address
    return str(host) in {"127.0.0.1", "::1", "localhost"}


@pytest.fixture(autouse=True)
def _block_network(monkeypatch):
    def blocked(*_args, **_kwargs):
        raise AssertionError("tests must not use the network")

    def guarded(address, *args, **kwargs):
        if _loopback(address):
            return _REAL_CREATE_CONNECTION(address, *args, **kwargs)
        host = address[0] if isinstance(address, tuple) else address
        raise AssertionError(f"tests must not use the network ({host})")

    monkeypatch.setattr(urllib.request, "urlopen", blocked)
    monkeypatch.setattr(socket, "create_connection", guarded)


@pytest.fixture(autouse=True)
def _windows_target(monkeypatch):
    """Tests use the Windows layout wherever they run. macOS tests set their own."""
    monkeypatch.setenv("NODOUBT_TARGET", "win64")


@pytest.fixture(autouse=True)
def _block_webcam(monkeypatch):
    import cv2

    def blocked(*_args, **_kwargs):
        raise AssertionError("tests must not open a webcam")

    monkeypatch.setattr(cv2, "VideoCapture", blocked)


@pytest.fixture
def db(tmp_path):
    from nodoubt_scanner.db import Database

    database = Database.open(tmp_path / "nodoubt.db")
    yield database
    database.close()


@pytest.fixture
def tla_objects() -> list[dict]:
    raw = json.loads(TLA_SCRYFALL.read_text(encoding="utf-8"))
    return list(raw.values())


@pytest.fixture
def catalog(db, tmp_path, tla_objects):
    from nodoubt_scanner.scryfall import ScryfallCache, card_from_scryfall

    cache = ScryfallCache(db, ExplodingClient(), tmp_path / "images")
    cards = []
    for obj in tla_objects:
        card = card_from_scryfall(obj)
        assert card is not None
        cards.append(card)
    cache.replace_cards(cards, downloaded_at=FIXTURE_DOWNLOADED_AT)
    return cache


class ExplodingClient:
    """Stand-in Scryfall client. Any call means a test reached the network layer."""

    def get_json(self, *_args, **_kwargs):
        raise AssertionError("live Scryfall API is not allowed for this call")

    def get_bytes(self, *_args, **_kwargs):
        raise AssertionError("live Scryfall API is not allowed for this call")


def read_csv(path: Path) -> list[dict[str, str]]:
    import csv

    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def assert_crlf_no_bom(data: bytes) -> None:
    assert not data.startswith(b"\xef\xbb\xbf")
    assert data.endswith(b"\r\n")
    assert b"\r\n" in data
    assert b"\r\r\n" not in data
    assert b"\n" not in data.replace(b"\r\n", b"")


def split_quoted_line(line: str) -> list[str]:
    """Split one QUOTE_ALL CSV line. Every field must be quoted."""
    if not line.startswith('"'):
        raise AssertionError(f"field is not quoted: {line[:80]!r}")
    fields: list[str] = []
    index = 0
    length = len(line)
    while index < length:
        if line[index] != '"':
            raise AssertionError(f"unquoted field at {index}: {line[:120]!r}")
        index += 1
        chars: list[str] = []
        while index < length:
            if line[index] == '"':
                if index + 1 < length and line[index + 1] == '"':
                    chars.append('"')
                    index += 2
                    continue
                index += 1
                break
            chars.append(line[index])
            index += 1
        else:
            raise AssertionError("unterminated quoted field")
        fields.append("".join(chars))
        if index == length:
            break
        if line[index] != ",":
            raise AssertionError(f"expected comma at {index}")
        index += 1
        if index == length:
            raise AssertionError("trailing comma leaves an unquoted empty field")
    return fields
