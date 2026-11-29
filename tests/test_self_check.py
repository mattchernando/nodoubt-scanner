"""--self-check imports Qt, OpenCV, and SQLite and does not open a window."""

import sys
from pathlib import Path

from PySide6.QtWidgets import QApplication

from nodoubt_scanner.app import main
from nodoubt_scanner.self_check import self_check, self_check_log_path


def _freeze(monkeypatch, tmp_path):
    bundle = tmp_path / "app" / "_internal"
    bundle.mkdir(parents=True)
    exe = tmp_path / "app" / "NoDoubtScanner.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe), raising=False)
    return bundle


def test_self_check_passes(monkeypatch, tmp_path):
    data = tmp_path / "data"
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(data))
    monkeypatch.setenv("TEMP", str(tmp_path))
    assert self_check() == 0
    assert not (data / ".self-check.sqlite").exists()
    log = self_check_log_path().read_text(encoding="utf-8")
    assert log.startswith("ok ")
    assert "qt=" in log
    assert "platform=" in log
    assert "opencv=" in log
    assert "sqlite=" in log
    assert "jsonl=ok" in log
    assert "https=cas:" in log
    assert "signing=cryptography" in log
    assert "ocr=ok" in log
    assert f"data={data}" in log
    assert "frozen=0" in log
    app = QApplication.instance()
    assert app is not None
    assert all(not widget.isVisible() for widget in app.topLevelWidgets())


def test_self_check_passes_when_frozen(monkeypatch, tmp_path):
    _freeze(monkeypatch, tmp_path)
    local = tmp_path / "Local"
    monkeypatch.delenv("NODOUBT_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("TEMP", str(tmp_path))
    assert self_check() == 0
    data = local / "NoDoubtScanner"
    assert data.is_dir()
    assert not (data / ".self-check.sqlite").exists()
    log = (tmp_path / "NoDoubtScanner-self-check.log").read_text(encoding="utf-8")
    assert "frozen=1" in log
    assert f"data={data}" in log


def test_self_check_rejects_bundle_directory(monkeypatch, tmp_path):
    bundle = _freeze(monkeypatch, tmp_path)
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(bundle / "data"))
    monkeypatch.setenv("TEMP", str(tmp_path))
    assert self_check() == 1
    assert not (bundle / "data" / ".self-check.sqlite").exists()
    log = (tmp_path / "NoDoubtScanner-self-check.log").read_text(encoding="utf-8")
    assert log.startswith("self-check failed:")
    assert "PyInstaller bundle" in log


def test_self_check_survives_missing_stdio(monkeypatch, tmp_path):
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("TEMP", str(tmp_path))
    monkeypatch.setattr(sys, "stdout", None)
    monkeypatch.setattr(sys, "stderr", None)
    assert self_check() == 0
    log = Path(tmp_path / "NoDoubtScanner-self-check.log").read_text(encoding="utf-8")
    assert log.startswith("ok ")


def test_main_self_check_does_not_open_a_window(monkeypatch, tmp_path):
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("TEMP", str(tmp_path))
    before = {
        widget
        for widget in (
            QApplication.instance().topLevelWidgets()
            if QApplication.instance() is not None
            else ()
        )
    }
    assert main(["NoDoubtScanner", "--self-check"]) == 0
    app = QApplication.instance()
    assert app is not None
    for widget in app.topLevelWidgets():
        if widget not in before:
            assert widget.isVisible() is False


def test_main_refuses_frozen_data_beside_the_exe(monkeypatch, tmp_path):
    app_dir = tmp_path / "NoDoubtScanner"
    internal = app_dir / "_internal"
    internal.mkdir(parents=True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(internal), raising=False)
    monkeypatch.setattr(sys, "executable", str(app_dir / "NoDoubtScanner.exe"), raising=False)
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(app_dir))
    monkeypatch.setenv("TEMP", str(tmp_path))
    assert main(["NoDoubtScanner"]) == 1
    log = (tmp_path / "NoDoubtScanner-self-check.log").read_text(encoding="utf-8")
    assert "application folder" in log
