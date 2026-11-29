"""Updater rollback, a single .old folder, and refusing to start early."""

import subprocess
import sys
from pathlib import Path

import pytest

from nodoubt_scanner import updater
from tests.update_support import release_zip, write_install


def _log(tmp_path: Path) -> Path:
    return tmp_path / "updater.log"


def test_failed_self_check_restores_the_old_folder(tmp_path):
    parent = tmp_path / "Programs"
    install = write_install(parent, "0.1.0")
    (install / "marker.txt").write_text("original\n", encoding="utf-8")
    zip_path = tmp_path / "new.zip"
    zip_path.write_bytes(release_zip("0.1.1", fail=True))
    code = updater.apply_update(
        pid=0,
        zip_path=zip_path,
        install_dir=install,
        log_path=_log(tmp_path),
        check_timeout=30,
    )
    assert code == 1
    assert (install / "version.txt").read_text(encoding="utf-8").strip() == "0.1.0"
    assert (install / "marker.txt").read_text(encoding="utf-8") == "original\n"
    assert (install / "keep.txt").read_text(encoding="utf-8") == "keep-0.1.0\n"
    assert (install / "launched.txt").read_text(encoding="utf-8").strip() == "0.1.0"
    assert not (parent / "NoDoubtScanner.old").exists()
    log = _log(tmp_path).read_text(encoding="utf-8")
    assert "Rolled back" in log
    assert "self-check" in log


def test_only_one_old_folder_is_kept(tmp_path):
    parent = tmp_path / "Programs"
    install = write_install(parent, "0.1.0")
    ancient = parent / "NoDoubtScanner.old"
    ancient.mkdir()
    (ancient / "version.txt").write_text("0.0.9\n", encoding="utf-8")
    (ancient / "ancient.txt").write_text("gone\n", encoding="utf-8")
    zip_path = tmp_path / "new.zip"
    zip_path.write_bytes(release_zip("0.1.1"))
    code = updater.apply_update(
        pid=0,
        zip_path=zip_path,
        install_dir=install,
        log_path=_log(tmp_path),
        check_timeout=30,
    )
    assert code == 0
    assert (install / "version.txt").read_text(encoding="utf-8").strip() == "0.1.1"
    assert (install / "launched.txt").read_text(encoding="utf-8").strip() == "0.1.1"
    assert (install / "keep.txt").read_text(encoding="utf-8") == "keep-0.1.1\n"
    old = parent / "NoDoubtScanner.old"
    assert old.is_dir()
    assert (old / "version.txt").read_text(encoding="utf-8").strip() == "0.1.0"
    assert (old / "keep.txt").read_text(encoding="utf-8") == "keep-0.1.0\n"
    assert not (old / "ancient.txt").exists()
    assert [path.name for path in parent.iterdir() if path.name.endswith(".old")] == ["NoDoubtScanner.old"]
    runs = (install / "runs.txt").read_text(encoding="utf-8").splitlines()
    assert "--post-update-check" in runs[0]
    assert "--post-update-check" not in runs[-1]


def test_a_live_process_blocks_the_swap(tmp_path):
    parent = tmp_path / "Programs"
    install = write_install(parent, "0.1.0")
    old = parent / "NoDoubtScanner.old"
    old.mkdir()
    (old / "ancient.txt").write_text("stay\n", encoding="utf-8")
    zip_path = tmp_path / "new.zip"
    zip_path.write_bytes(release_zip("0.1.1"))
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        code = updater.apply_update(
            pid=proc.pid,
            zip_path=zip_path,
            install_dir=install,
            log_path=_log(tmp_path),
            pid_timeout=0.6,
            check_timeout=30,
        )
    finally:
        proc.kill()
        proc.wait(timeout=5)
    assert code == 2
    assert (install / "version.txt").read_text(encoding="utf-8").strip() == "0.1.0"
    assert (old / "ancient.txt").read_text(encoding="utf-8") == "stay\n"
    assert "still running" in _log(tmp_path).read_text(encoding="utf-8")


def test_zip_slip_is_refused(tmp_path):
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../evil.txt", "nope")
        archive.writestr("NoDoubtScanner/NoDoubtScanner.exe", b"noop")
    zip_path = tmp_path / "bad.zip"
    zip_path.write_bytes(buffer.getvalue())
    with pytest.raises(updater.UpdaterError):
        updater.safe_extract(zip_path, tmp_path / "out")
    assert not (tmp_path / "evil.txt").exists()


def test_refuses_to_replace_user_data(tmp_path, monkeypatch):
    data = tmp_path / "NoDoubtScanner"
    data.mkdir()
    write_install(data, "0.1.0")
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(data))
    zip_path = tmp_path / "new.zip"
    zip_path.write_bytes(release_zip("0.1.1"))
    code = updater.apply_update(
        pid=0,
        zip_path=zip_path,
        install_dir=data / "NoDoubtScanner",
        log_path=_log(tmp_path),
    )
    assert code == 1
    assert "user data" in _log(tmp_path).read_text(encoding="utf-8")
    assert (data / "NoDoubtScanner" / "version.txt").read_text(encoding="utf-8").strip() == "0.1.0"


def test_spawn_copies_updater_out_of_the_install_folder(tmp_path, monkeypatch):
    install = tmp_path / "NoDoubtScanner"
    install.mkdir()
    source = install / "updater.exe"
    source.write_bytes(b"MZ-fake-updater")
    monkeypatch.setattr(updater, "is_frozen", lambda: True)
    monkeypatch.setattr(updater, "executable_dir", lambda: install)
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("TEMP", str(tmp_path))
    calls: list[list[str]] = []

    def fake_popen(command, **kwargs):
        calls.append(list(command))

        class _Proc:
            pid = 1

        return _Proc()

    monkeypatch.setattr(updater.subprocess, "Popen", fake_popen)
    updater.spawn_updater(tmp_path / "app.zip", install)
    assert calls
    launched = Path(calls[0][0])
    assert launched.name == "updater.exe"
    assert launched.resolve() != source.resolve()
    assert install.resolve() not in launched.resolve().parents
    assert launched.read_bytes() == b"MZ-fake-updater"
    assert "--pid" in calls[0]
