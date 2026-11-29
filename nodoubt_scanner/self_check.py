"""Import Qt, OpenCV, and SQLite, then check the frozen data directory.

``NoDoubtScanner.exe --self-check`` and ``python -m nodoubt_scanner --self-check``
run this and exit. It does not open a window, a camera, or a network connection.
It also decodes a gzipped JSONL sample and builds an HTTPS context.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from nodoubt_scanner import target
from nodoubt_scanner.paths import (
    APP_DIR_NAME,
    app_data_dir,
    is_frozen,
    user_data_location_error,
)

LOG_NAME = "NoDoubtScanner-self-check.log"
PROBE_NAME = ".self-check.sqlite"


def self_check_log_path() -> Path:
    temp = os.environ.get("TEMP") or os.environ.get("TMP") or os.environ.get("TMPDIR")
    if temp:
        return Path(temp) / LOG_NAME
    return Path.cwd() / LOG_NAME


def write_diagnostic(text: str, *, error: bool = False) -> None:
    """Write a one-line result. A windowed exe has no console, so also use a file.

    ``sys.stdout`` and ``sys.stderr`` are None in a PyInstaller ``console=False``
    build. Writing to them would raise, so a missing stream is skipped.
    """
    line = text if text.endswith("\n") else text + "\n"
    stream = sys.stderr if error else sys.stdout
    if stream is not None:
        try:
            stream.write(line)
            stream.flush()
        except Exception:
            pass
    try:
        path = self_check_log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(line, encoding="utf-8")
    except Exception:
        pass


def _remove_probe(probe: Path) -> None:
    for path in (probe, Path(str(probe) + "-wal"), Path(str(probe) + "-shm")):
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass


def _same_path(left: Path, right: Path) -> bool:
    return os.path.normcase(os.path.abspath(left)) == os.path.normcase(os.path.abspath(right))


def _ensure_stdio() -> None:
    """Point missing stdio at the null device before Qt or OpenCV import."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def _check_ocr() -> None:
    """Read one printed line with the bundled OCR models. Proves they were packaged."""
    import cv2
    import numpy as np

    from nodoubt_scanner.recognition.ocr import RapidOcrEngine

    image = np.full((120, 520, 3), 255, np.uint8)
    cv2.putText(image, "SCAN 107", (20, 85), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (0, 0, 0), 4, cv2.LINE_AA)
    text = " ".join(line.text for line in RapidOcrEngine().read(image))
    if "107" not in text:
        raise RuntimeError(f"OCR read {text!r} instead of the test line")


def self_check() -> int:
    probe: Path | None = None
    try:
        _ensure_stdio()
        import sqlite3

        import cv2
        from PySide6 import QtCore, QtWidgets

        from nodoubt_scanner import __version__
        from nodoubt_scanner.scryfall import https_context, parse_bulk_card_file

        problem = user_data_location_error()
        if problem:
            raise RuntimeError(problem)

        data = app_data_dir()
        if is_frozen() and not os.environ.get("NODOUBT_DATA_DIR"):
            if target.is_macos():
                expected = Path.home() / "Library" / "Application Support" / APP_DIR_NAME
            else:
                local = os.environ.get("LOCALAPPDATA")
                if not local:
                    raise RuntimeError(
                        "LOCALAPPDATA is not set. The frozen app stores its "
                        f"database in %LOCALAPPDATA%\\{APP_DIR_NAME}."
                    )
                expected = Path(local) / APP_DIR_NAME
            if not _same_path(data, expected):
                raise RuntimeError(
                    f"Data directory is {data}, expected {expected}."
                )

        # Load a Qt platform plugin without creating a window. CI sets
        # QT_QPA_PLATFORM=offscreen. A desktop launch uses the windows plugin.
        qt_app = QtWidgets.QApplication.instance()
        if qt_app is None:
            qt_app = QtWidgets.QApplication(["NoDoubtScanner"])
        platform = qt_app.platformName()
        if not platform:
            raise RuntimeError("Qt loaded without a platform plugin.")

        data.mkdir(parents=True, exist_ok=True)
        probe = data / PROBE_NAME
        connection = sqlite3.connect(probe)
        try:
            row = connection.execute("SELECT sqlite_version()").fetchone()
            if row is None or not row[0]:
                raise RuntimeError("SQLite did not return a version.")
            sqlite_version = str(row[0])
        finally:
            connection.close()

        import gzip
        import json

        sample = (
            json.dumps({"id": "a", "name": "One"})
            + "\n"
            + json.dumps({"id": "b", "name": "Two"})
            + "\n"
        )
        decoded = parse_bulk_card_file(gzip.compress(sample.encode("utf-8")))
        if [card.get("name") for card in decoded] != ["One", "Two"]:
            raise RuntimeError("gzip JSONL decode failed")
        context = https_context()
        ca_count = len(context.get_ca_certs())
        if ca_count < 1:
            raise RuntimeError("HTTPS context has no CA certificates")
        if not callable(getattr(Ed25519PublicKey, "from_public_bytes", None)):
            raise RuntimeError("cryptography Ed25519 is not available")
        _check_ocr()

        write_diagnostic(
            "ok "
            f"version={__version__} "
            f"qt={QtCore.qVersion()} "
            f"platform={platform} "
            f"opencv={cv2.__version__} "
            f"sqlite={sqlite_version} "
            f"jsonl=ok "
            f"https=cas:{ca_count} "
            f"signing=cryptography "
            f"ocr=ok "
            f"data={data} "
            f"frozen={int(is_frozen())}"
        )
        return 0
    except Exception as exc:
        write_diagnostic(f"self-check failed: {exc}", error=True)
        return 1
    finally:
        if probe is not None:
            _remove_probe(probe)
