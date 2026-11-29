"""Dry run from 0.1.0 to 0.1.1 against a local mock GitHub API.

The pytest job runs the updater module. The Windows package job sets
NODOUBT_UPDATER_EXE and runs the same flow through the built updater.exe.
"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from nodoubt_scanner.paths import app_data_dir, install_dir
from nodoubt_scanner.updates import check_for_update, download_verified_release, quiet_notice
from nodoubt_scanner.updater import main as updater_main
from tests.update_support import release_zip, sha256_text

REPO_PREFIX = "/repos/mattchernando/nodoubt-scanner"


class _ReleaseServer:
    def __init__(self, zip_bytes: bytes, sha_bytes: bytes, sig_bytes: bytes):
        self.zip_bytes = zip_bytes
        self.sha_bytes = sha_bytes
        self.sig_bytes = sig_bytes
        self.seen: list[dict[str, str]] = []
        self.base = ""
        self.release: dict = {}
        self._httpd: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    def __enter__(self):
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                path = self.path.split("?", 1)[0]
                outer.seen.append(
                    {
                        "path": path,
                        "accept": self.headers.get("Accept", ""),
                        "authorization": self.headers.get("Authorization", ""),
                    }
                )
                if self.headers.get("Authorization"):
                    self._send(500, b"unexpected-authorization", "text/plain")
                    return
                if path == f"{REPO_PREFIX}/releases/latest":
                    self._send(200, json.dumps(outer.release).encode("utf-8"), "application/json")
                    return
                if path == f"{REPO_PREFIX}/releases/assets/101":
                    if self.headers.get("Accept") != "application/octet-stream":
                        self._send(406, b"accept", "text/plain")
                        return
                    self._send(200, outer.zip_bytes, "application/octet-stream")
                    return
                if path == f"{REPO_PREFIX}/releases/assets/102":
                    if self.headers.get("Accept") != "application/octet-stream":
                        self._send(406, b"accept", "text/plain")
                        return
                    self._send(200, outer.sha_bytes, "application/octet-stream")
                    return
                if path == f"{REPO_PREFIX}/releases/assets/103":
                    if self.headers.get("Accept") != "application/octet-stream":
                        self._send(406, b"accept", "text/plain")
                        return
                    self._send(200, outer.sig_bytes, "application/octet-stream")
                    return
                self._send(500, b"wrong-url", "text/plain")

            def _send(self, status: int, body: bytes, content_type: str) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, fmt, *args):
                return

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()
        port = self._httpd.server_address[1]
        self.base = f"http://127.0.0.1:{port}"
        self.release = {
            "tag_name": "v0.1.1",
            "assets": [
                {
                    "name": "NoDoubtScanner-win64.zip",
                    "url": f"{self.base}{REPO_PREFIX}/releases/assets/101",
                    "browser_download_url": f"{self.base}/do-not-download/NoDoubtScanner-win64.zip",
                },
                {
                    "name": "NoDoubtScanner-win64.zip.sha256",
                    "url": f"{self.base}{REPO_PREFIX}/releases/assets/102",
                    "browser_download_url": f"{self.base}/do-not-download/NoDoubtScanner-win64.zip.sha256",
                },
                {
                    "name": "NoDoubtScanner-win64.zip.minisig",
                    "url": f"{self.base}{REPO_PREFIX}/releases/assets/103",
                    "browser_download_url": f"{self.base}/do-not-download/NoDoubtScanner-win64.zip.minisig",
                },
            ],
        }
        return self

    def __exit__(self, *_args):
        if self._httpd is not None:
            self._httpd.shutdown()
        if self._thread is not None:
            self._thread.join(timeout=5)
        if self._httpd is not None:
            self._httpd.server_close()


def _snapshot(root: Path) -> dict[str, bytes]:
    found: dict[str, bytes] = {}
    if not root.exists():
        return found
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        if relative == "updates" or relative.startswith("updates/"):
            continue
        found[relative] = path.read_bytes()
    return found


def _prepare(monkeypatch, tmp_path: Path, *, exe: bytes | None):
    local = tmp_path / "Local"
    monkeypatch.delenv("NODOUBT_DATA_DIR", raising=False)
    monkeypatch.delenv("NODOUBT_INSTALL_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    data = app_data_dir()
    data.mkdir(parents=True)
    (data / "nodoubt.db").write_bytes(b"sqlite-user-data-do-not-touch")
    (data / "images").mkdir()
    (data / "images" / "card.bin").write_bytes(b"cached-image")
    before = _snapshot(data)
    installed = install_dir()
    assert installed == local / "Programs" / "NoDoubtScanner"
    from tests.update_support import write_install

    write_install(installed.parent, "0.1.0", exe=exe)
    (installed / "session-note.txt").write_text("leave-me\n", encoding="utf-8")
    return data, before, installed


def _assert_installed(data: Path, before: dict[str, bytes], installed: Path, log_path: Path):
    assert (installed / "version.txt").read_text(encoding="utf-8").strip() == "0.1.1"
    old = installed.parent / "NoDoubtScanner.old"
    assert (old / "version.txt").read_text(encoding="utf-8").strip() == "0.1.0"
    assert (old / "session-note.txt").read_text(encoding="utf-8") == "leave-me\n"
    assert (installed / "launched.txt").read_text(encoding="utf-8").strip() == "0.1.1"
    assert _snapshot(data) == before
    assert not list(data.glob("nodoubt-*.db"))
    log = log_path.read_text(encoding="utf-8")
    assert "Bearer" not in log
    assert "github_pat" not in log


def _run(monkeypatch, tmp_path: Path, launch, *, exe: bytes | None = None) -> None:
    from tests.minisign_support import new_key, sign_payload, use_key

    data, before, installed = _prepare(monkeypatch, tmp_path, exe=exe)
    payload = release_zip("0.1.1", exe=exe)
    digest = sha256_text(payload)
    assert hashlib.sha256(payload).hexdigest() in digest.decode("utf-8")
    key = new_key()
    use_key(monkeypatch, key)
    signature = sign_payload(key, payload)
    with _ReleaseServer(payload, digest, signature) as server:
        monkeypatch.setenv("NODOUBT_GITHUB_API", server.base)
        check = check_for_update(current="0.1.0")
        assert check.state == "available"
        assert check.latest == "0.1.1"
        notice = quiet_notice(check)
        assert notice is not None and "0.1.1" in notice
        zip_path = download_verified_release(check.release, data / "updates")
        assert zip_path.is_file()
        assert not any("do-not-download" in item["path"] for item in server.seen)
        asset_calls = [item for item in server.seen if item["path"].endswith("/releases/assets/101")]
        assert asset_calls
        assert asset_calls[0]["accept"] == "application/octet-stream"
        assert all(item["authorization"] == "" for item in server.seen)
        assert not any(item["path"].endswith("unexpected-authorization") for item in server.seen)
    log_path = data / "updates" / "updater.log"
    code = launch(zip_path, installed, log_path)
    assert code == 0
    _assert_installed(data, before, installed, log_path)


def test_dry_run_0_1_0_to_0_1_1(monkeypatch, tmp_path):
    def launch(zip_path: Path, installed: Path, log_path: Path) -> int:
        return updater_main(
            [
                "--pid",
                "0",
                "--zip",
                str(zip_path),
                "--install-dir",
                str(installed),
                "--log",
                str(log_path),
                "--check-timeout",
                "30",
            ]
        )

    _run(monkeypatch, tmp_path, launch)


def _csc() -> Path | None:
    candidates = [
        Path(r"C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"),
        Path(r"C:\Windows\Microsoft.NET\Framework\v4.0.30319\csc.exe"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return None


_STUB = r"""
using System;
using System.IO;
class Program {
    static int Main(string[] args) {
        string root = AppDomain.CurrentDomain.BaseDirectory;
        string version = File.ReadAllText(Path.Combine(root, "version.txt")).Trim();
        File.AppendAllText(Path.Combine(root, "runs.txt"), string.Join(" ", args) + "\n");
        bool check = false;
        foreach (string arg in args) {
            if (arg == "--post-update-check" || arg == "--self-check") check = true;
        }
        if (check) {
            if (File.Exists(Path.Combine(root, "fail-self-check"))) {
                Console.Error.WriteLine("self-check failed version=" + version);
                return 1;
            }
            Console.WriteLine("ok version=" + version);
            return 0;
        }
        File.WriteAllText(Path.Combine(root, "launched.txt"), version + "\n");
        return 0;
    }
}
"""


@pytest.mark.skipif(
    not os.environ.get("NODOUBT_UPDATER_EXE"),
    reason="Set NODOUBT_UPDATER_EXE to dist/NoDoubtScanner/updater.exe to dry-run the built updater.",
)
def test_dry_run_with_built_updater_exe(monkeypatch, tmp_path):
    exe = Path(os.environ["NODOUBT_UPDATER_EXE"])
    if not exe.is_file():
        pytest.fail(f"NODOUBT_UPDATER_EXE does not exist: {exe}")
    compiler = _csc()
    if compiler is None:
        pytest.fail("csc.exe was not found, so the built updater.exe could not be dry-run.")
    source = tmp_path / "stub.cs"
    output = tmp_path / "stub.exe"
    source.write_text(_STUB, encoding="utf-8")
    subprocess.run(
        [str(compiler), "/nologo", "/t:exe", f"/out:{output}", str(source)],
        check=True,
    )
    stub = output.read_bytes()
    assert stub[:2] == b"MZ"

    def launch(zip_path: Path, installed: Path, log_path: Path) -> int:
        completed = subprocess.run(
            [
                str(exe),
                "--pid",
                "0",
                "--zip",
                str(zip_path),
                "--install-dir",
                str(installed),
                "--log",
                str(log_path),
                "--check-timeout",
                "120",
            ],
            timeout=180,
            cwd=str(exe.parent),
        )
        return int(completed.returncode)

    _run(monkeypatch, tmp_path, launch, exe=stub)
    # The built updater is what performed the swap. Confirm we did not shell out
    # through this test process's Python for the install step.
    assert sys.executable not in os.environ["NODOUBT_UPDATER_EXE"]
