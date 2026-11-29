import sys
from pathlib import Path

from nodoubt_scanner.paths import (
    app_data_dir,
    bundle_dir,
    executable_dir,
    install_dir,
    updates_dir,
    user_data_location_error,
)


def test_windows_data_dir_is_localappdata(monkeypatch, tmp_path):
    monkeypatch.delenv("NODOUBT_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert app_data_dir() == tmp_path / "NoDoubtScanner"


def test_data_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(tmp_path / "custom"))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "ignored"))
    assert app_data_dir() == tmp_path / "custom"


def test_fallback_when_localappdata_is_missing(monkeypatch, tmp_path):
    monkeypatch.delenv("NODOUBT_DATA_DIR", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert app_data_dir() == tmp_path / ".local" / "share" / "NoDoubtScanner"


def _freeze(monkeypatch, tmp_path):
    bundle = tmp_path / "dist" / "NoDoubtScanner" / "_internal"
    bundle.mkdir(parents=True)
    exe_dir = bundle.parent
    exe = exe_dir / "NoDoubtScanner.exe"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
    monkeypatch.setattr(sys, "executable", str(exe), raising=False)
    return bundle, exe_dir


def test_frozen_data_dir_stays_in_localappdata(monkeypatch, tmp_path):
    bundle, exe_dir = _freeze(monkeypatch, tmp_path)
    local = tmp_path / "Local"
    monkeypatch.delenv("NODOUBT_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    data = app_data_dir()
    assert data == local / "NoDoubtScanner"
    assert bundle_dir() == bundle
    assert executable_dir() == exe_dir
    assert user_data_location_error() is None
    assert bundle not in data.parents
    assert exe_dir not in data.parents


def test_unfrozen_ignores_meipass(monkeypatch, tmp_path):
    meipass = tmp_path / "_MEI12345"
    meipass.mkdir()
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(meipass), raising=False)
    monkeypatch.delenv("NODOUBT_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert bundle_dir() is None
    assert executable_dir() is None
    assert app_data_dir() == tmp_path / "Local" / "NoDoubtScanner"
    assert user_data_location_error() is None


def test_frozen_data_inside_bundle_is_rejected(monkeypatch, tmp_path):
    bundle, _exe_dir = _freeze(monkeypatch, tmp_path)
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(bundle / "data"))
    error = user_data_location_error()
    assert error is not None
    assert "PyInstaller bundle" in error


def test_frozen_data_beside_the_exe_is_rejected(monkeypatch, tmp_path):
    _bundle, exe_dir = _freeze(monkeypatch, tmp_path)
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(exe_dir))
    error = user_data_location_error()
    assert error is not None
    assert "application folder" in error


def test_install_dir_defaults_to_local_programs(monkeypatch, tmp_path):
    monkeypatch.delenv("NODOUBT_INSTALL_DIR", raising=False)
    monkeypatch.delenv("NODOUBT_DATA_DIR", raising=False)
    monkeypatch.setattr(sys, "frozen", False, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert install_dir() == tmp_path / "Programs" / "NoDoubtScanner"
    assert updates_dir() == tmp_path / "NoDoubtScanner" / "updates"


def test_frozen_install_dir_is_the_exe_folder(monkeypatch, tmp_path):
    _bundle, exe_dir = _freeze(monkeypatch, tmp_path)
    monkeypatch.delenv("NODOUBT_INSTALL_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "Local"))
    assert install_dir() == exe_dir


def test_install_dir_override(monkeypatch, tmp_path):
    monkeypatch.setenv("NODOUBT_INSTALL_DIR", str(tmp_path / "custom-install"))
    assert install_dir() == tmp_path / "custom-install"


def test_frozen_override_outside_the_bundle_is_allowed(monkeypatch, tmp_path):
    _freeze(monkeypatch, tmp_path)
    custom = tmp_path / "custom-data"
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(custom))
    assert app_data_dir() == custom
    assert user_data_location_error() is None
