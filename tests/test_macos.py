"""macOS: release zip names, data folder, and replacing NoDoubtScanner.app."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest

from nodoubt_scanner import paths, target, updater, updates
from nodoubt_scanner.updater import MACOS_LAYOUT, UpdaterError
from tests.update_support import mac_release_zip, write_mac_install


@pytest.fixture
def mac(monkeypatch):
    monkeypatch.setenv("NODOUBT_TARGET", "macos-arm64")


def test_override_picks_the_target(monkeypatch):
    monkeypatch.setenv("NODOUBT_TARGET", "macos-x86_64")
    assert target.current_target() == "macos-x86_64"
    assert target.is_macos()
    monkeypatch.setenv("NODOUBT_TARGET", "win64")
    assert not target.is_macos()
    monkeypatch.setenv("NODOUBT_TARGET", "not-a-target")
    assert target.current_target() in {"win64", "macos-arm64", "macos-x86_64"}


def test_zip_names():
    assert updates.zip_name("win64") == updates.ZIP_NAME == "NoDoubtScanner-win64.zip"
    assert updates.zip_name("macos-arm64") == "NoDoubtScanner-macos-arm64.zip"


def test_mac_data_dir_is_application_support(mac, monkeypatch, tmp_path):
    monkeypatch.delenv("NODOUBT_DATA_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "ignored"))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert paths.app_data_dir() == tmp_path / "Library" / "Application Support" / "NoDoubtScanner"
    assert "Application Support" in paths.data_dir_hint()


def _freeze_bundle(monkeypatch, tmp_path) -> Path:
    bundle = tmp_path / "Applications" / "NoDoubtScanner.app"
    macos = bundle / "Contents" / "MacOS"
    frameworks = bundle / "Contents" / "Frameworks"
    macos.mkdir(parents=True)
    frameworks.mkdir(parents=True)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(frameworks), raising=False)
    monkeypatch.setattr(sys, "executable", str(macos / "NoDoubtScanner"), raising=False)
    return bundle


def test_frozen_mac_install_dir_is_the_bundle(mac, monkeypatch, tmp_path):
    bundle = _freeze_bundle(monkeypatch, tmp_path)
    monkeypatch.delenv("NODOUBT_INSTALL_DIR", raising=False)
    assert paths.install_dir() == bundle.resolve()


def test_mac_data_inside_the_bundle_is_rejected(mac, monkeypatch, tmp_path):
    bundle = _freeze_bundle(monkeypatch, tmp_path)
    problem = paths.user_data_location_error(bundle / "Contents" / "Resources" / "data")
    assert problem is not None
    assert "Application Support" in problem


def _release_body(names: list[str]) -> bytes:
    return json.dumps(
        {
            "tag_name": "v0.2.0",
            "assets": [{"name": name, "url": f"https://api.github.test/assets/{name}"} for name in names],
        }
    ).encode("utf-8")


def test_mac_picks_its_own_zip(mac):
    wanted = "NoDoubtScanner-macos-arm64.zip"
    release = updates.parse_release(
        _release_body(
            [
                "NoDoubtScanner-win64.zip",
                "NoDoubtScanner-win64.zip.sha256",
                "NoDoubtScanner-win64.zip.minisig",
                wanted,
                wanted + ".sha256",
                wanted + ".minisig",
            ]
        )
    )
    assert release.zip_asset.name == wanted
    assert release.sha_asset is not None and release.sha_asset.name == wanted + ".sha256"
    assert release.sig_asset is not None and release.sig_asset.name == wanted + ".minisig"


def test_windows_only_release_is_not_offered_to_a_mac(mac):
    with pytest.raises(updates.UpdateError, match="no download for this computer"):
        updates.parse_release(_release_body(["NoDoubtScanner-win64.zip"]))


def test_translocated_app_is_told_to_move(mac, tmp_path):
    moved = Path("/private/var/folders/xy/T/AppTranslocation/ABC/d/NoDoubtScanner.app")
    assert paths.is_translocated(moved)
    reason = updates.install_block_reason(
        frozen=True, install_override=False, capture_running=False, install_dir=moved
    )
    assert reason == updates.TRANSLOCATED_MESSAGE
    assert not paths.is_translocated(tmp_path / "NoDoubtScanner.app")


def test_mac_update_replaces_the_bundle_and_keeps_one_old_copy(mac, tmp_path, monkeypatch):
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(tmp_path / "data"))
    apps = tmp_path / "Applications"
    bundle = write_mac_install(apps, "0.2.0")
    zip_path = tmp_path / "new.zip"
    zip_path.write_bytes(mac_release_zip("0.2.1"))
    code = updater.apply_update(
        pid=0, zip_path=zip_path, install_dir=bundle, log_path=tmp_path / "updater.log"
    )
    assert code == 0
    macos = bundle / "Contents" / "MacOS"
    assert (macos / "version.txt").read_text(encoding="utf-8").strip() == "0.2.1"
    old = apps / "NoDoubtScanner.app.old"
    assert (old / "Contents" / "MacOS" / "version.txt").read_text(encoding="utf-8").strip() == "0.2.0"
    runs = (macos / "runs.txt").read_text(encoding="utf-8")
    assert "--post-update-check" in runs
    if os.name != "nt":
        assert os.access(macos / "NoDoubtScanner", os.X_OK)


def test_mac_failed_self_check_restores_the_old_bundle(mac, tmp_path, monkeypatch):
    monkeypatch.setenv("NODOUBT_DATA_DIR", str(tmp_path / "data"))
    apps = tmp_path / "Applications"
    bundle = write_mac_install(apps, "0.2.0")
    zip_path = tmp_path / "bad.zip"
    zip_path.write_bytes(mac_release_zip("0.2.1", fail=True))
    code = updater.apply_update(
        pid=0, zip_path=zip_path, install_dir=bundle, log_path=tmp_path / "updater.log"
    )
    assert code == 1
    version = (bundle / "Contents" / "MacOS" / "version.txt").read_text(encoding="utf-8").strip()
    assert version == "0.2.0"
    assert not (apps / "NoDoubtScanner.app.old").exists()


def test_windows_zip_is_refused_on_a_mac(mac, tmp_path):
    from tests.update_support import release_zip

    zip_path = tmp_path / "win.zip"
    zip_path.write_bytes(release_zip("0.2.1"))
    with pytest.raises(UpdaterError, match="NoDoubtScanner.app"):
        updater.safe_extract(zip_path, tmp_path / "out", MACOS_LAYOUT)


@pytest.mark.parametrize(
    "link_target",
    ["/etc/passwd", "../../../outside", "../../../../NoDoubtScanner.app.old/Contents"],
)
def test_link_that_leaves_the_bundle_is_refused(tmp_path, link_target):
    zip_path = tmp_path / "evil.zip"
    zip_path.write_bytes(
        mac_release_zip("0.2.1", links={"NoDoubtScanner.app/Contents/Frameworks/evil": link_target})
    )
    with pytest.raises(UpdaterError, match="link that leaves"):
        updater.safe_extract(zip_path, tmp_path / "out", MACOS_LAYOUT)
    assert not (tmp_path / "out" / "NoDoubtScanner.app" / "Contents" / "Frameworks" / "evil").exists()


@pytest.mark.skipif(os.name == "nt", reason="Windows needs a privilege to create symlinks.")
def test_link_inside_the_bundle_is_created(tmp_path):
    zip_path = tmp_path / "ok.zip"
    zip_path.write_bytes(
        mac_release_zip(
            "0.2.1",
            links={"NoDoubtScanner.app/Contents/Resources/version.txt": "../MacOS/version.txt"},
        )
    )
    out = tmp_path / "out"
    updater.safe_extract(zip_path, out, MACOS_LAYOUT)
    link = out / "NoDoubtScanner.app" / "Contents" / "Resources" / "version.txt"
    assert link.is_symlink()
    assert link.read_text(encoding="utf-8").strip() == "0.2.1"
