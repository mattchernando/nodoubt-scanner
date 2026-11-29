"""Checksum refusal, missing checksums, and unauthenticated GitHub checks."""

import hashlib
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from nodoubt_scanner.updates import (
    CHECKSUM_MISMATCH_MESSAGE,
    MISSING_CHECKSUM_MESSAGE,
    RATE_LIMIT_MESSAGE,
    ZIP_NAME,
    ChecksumError,
    HttpTransport,
    MissingChecksumError,
    Release,
    ReleaseAsset,
    UpdateError,
    check_for_update,
    download_verified_release,
    quiet_notice,
    verify_sha256,
)
from tests.update_support import release_zip, sha256_text


class _Recorder:
    def __init__(self, routes: dict[str, tuple[int, bytes]]):
        self.routes = routes
        self.calls: list[dict] = []

    def request(self, url: str, headers: dict[str, str], timeout: float) -> tuple[int, bytes]:
        self.calls.append({"url": url, "headers": dict(headers), "timeout": timeout})
        if url not in self.routes:
            raise AssertionError(f"unexpected url {url}")
        return self.routes[url]


LATEST = "https://api.github.com/repos/mattchernando/nodoubt-scanner/releases/latest"


def _assert_no_authorization(headers: dict[str, str]) -> None:
    assert not any(key.lower() == "authorization" for key in headers)
    joined = " ".join(headers.values())
    assert "Bearer" not in joined
    assert "github_pat" not in joined


def test_public_check_sends_no_authorization_header():
    transport = _Recorder({LATEST: (200, b'{"tag_name":"v0.1.0","assets":[]}')})
    result = check_for_update(current="0.1.0", transport=transport)
    assert result.state == "error"
    assert transport.calls
    _assert_no_authorization(transport.calls[0]["headers"])
    assert transport.calls[0]["headers"]["Accept"] == "application/vnd.github+json"


@pytest.mark.parametrize("status", [403, 429])
def test_rate_limit_has_a_clear_message(status):
    transport = _Recorder({LATEST: (status, b"slow down")})
    result = check_for_update(current="0.1.0", transport=transport)
    assert result.state == "rate_limited"
    assert result.message == RATE_LIMIT_MESSAGE
    assert "403" in result.message or "429" in result.message
    assert quiet_notice(result) is None
    _assert_no_authorization(transport.calls[0]["headers"])


def test_network_failure_stays_quiet():
    class Boom:
        def request(self, url, headers, timeout):
            raise TimeoutError("timed out")

    result = check_for_update(current="0.1.0", transport=Boom())
    assert result.state == "network"
    assert quiet_notice(result) is None
    assert "Nothing was installed" in result.message


def test_checksum_mismatch_deletes_the_download(tmp_path):
    payload = release_zip("0.1.1")
    bad = sha256_text(b"not-the-zip")
    release = Release(
        tag="v0.1.1",
        version="0.1.1",
        zip_asset=ReleaseAsset(ZIP_NAME, "http://example.test/zip"),
        sha_asset=ReleaseAsset(ZIP_NAME + ".sha256", "http://example.test/sha"),
    )
    transport = _Recorder(
        {
            "http://example.test/zip": (200, payload),
            "http://example.test/sha": (200, bad),
        }
    )
    with pytest.raises(ChecksumError, match="checksum"):
        download_verified_release(release, tmp_path, transport=transport)
    assert list(tmp_path.iterdir()) == []
    assert transport.calls[0]["url"] == "http://example.test/zip"
    assert transport.calls[0]["headers"]["Accept"] == "application/octet-stream"
    assert "browser_download" not in transport.calls[0]["url"]


def test_missing_sha256_deletes_the_download(tmp_path):
    payload = release_zip("0.1.1")
    release = Release(
        tag="v0.1.1",
        version="0.1.1",
        zip_asset=ReleaseAsset(ZIP_NAME, "http://example.test/zip"),
        sha_asset=None,
    )
    transport = _Recorder({"http://example.test/zip": (200, payload)})
    with pytest.raises(MissingChecksumError, match="sha256"):
        download_verified_release(release, tmp_path, transport=transport)
    assert list(tmp_path.iterdir()) == []
    assert MISSING_CHECKSUM_MESSAGE
    assert CHECKSUM_MISMATCH_MESSAGE


def test_sha256_text_must_use_two_spaces_and_the_zip_name(tmp_path):
    payload = release_zip("0.1.1")
    path = tmp_path / "file.zip"
    path.write_bytes(payload)
    good = sha256_text(payload)
    verify_sha256(path, good, ZIP_NAME)
    digest = hashlib.sha256(payload).hexdigest()
    with pytest.raises(ChecksumError):
        verify_sha256(path, f"{digest} {ZIP_NAME}\n".encode("utf-8"), ZIP_NAME)
    with pytest.raises(ChecksumError):
        verify_sha256(path, f"{digest}  other.zip\n".encode("utf-8"), ZIP_NAME)
    with pytest.raises(ChecksumError):
        verify_sha256(path, b"", ZIP_NAME)


def test_verified_download_keeps_the_zip(tmp_path, monkeypatch):
    from nodoubt_scanner.updates import SIG_NAME
    from tests.minisign_support import new_key, sign_payload, use_key

    payload = release_zip("0.1.1")
    key = new_key()
    use_key(monkeypatch, key)
    release = Release(
        tag="v0.1.1",
        version="0.1.1",
        zip_asset=ReleaseAsset(ZIP_NAME, "http://example.test/zip"),
        sha_asset=ReleaseAsset(ZIP_NAME + ".sha256", "http://example.test/sha"),
        sig_asset=ReleaseAsset(SIG_NAME, "http://example.test/sig"),
    )
    transport = _Recorder(
        {
            "http://example.test/zip": (200, payload),
            "http://example.test/sha": (200, sha256_text(payload)),
            "http://example.test/sig": (200, sign_payload(key, payload)),
        }
    )
    saved = download_verified_release(release, tmp_path, transport=transport)
    assert saved.name == ZIP_NAME
    assert saved.read_bytes() == payload
    for call in transport.calls:
        _assert_no_authorization(call["headers"])


def test_redirect_sends_no_authorization_header():
    seen: list[dict[str, str]] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append({"path": self.path, "authorization": self.headers.get("Authorization", "")})
            if self.path == "/start":
                host = self.headers.get("Host")
                self.send_response(302)
                self.send_header("Location", f"http://localhost:{host.split(':')[1]}/file")
                self.end_headers()
                return
            if self.path == "/file":
                body = b"zip-bytes"
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_error(404)

        def log_message(self, fmt, *args):
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        port = server.server_address[1]
        status, body = HttpTransport().request(
            f"http://127.0.0.1:{port}/start",
            {"Accept": "application/octet-stream", "User-Agent": "NoDoubtScanner/test"},
            5,
        )
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
    assert status == 200
    assert body == b"zip-bytes"
    assert seen[0]["authorization"] == ""
    assert seen[1]["path"] == "/file"
    assert seen[1]["authorization"] == ""


def test_download_error_type_is_an_update_error():
    assert issubclass(ChecksumError, UpdateError)
    assert issubclass(MissingChecksumError, ChecksumError)


def test_download_reports_progress(tmp_path):
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer

    from nodoubt_scanner.updates import HttpTransport

    payload = bytes(range(256)) * 1300

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

        def log_message(self, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        seen: list[tuple[int, int]] = []
        status, body = HttpTransport().request(
            f"http://127.0.0.1:{server.server_port}/zip",
            {},
            60,
            lambda received, total: seen.append((received, total)),
        )
    finally:
        server.shutdown()
        server.server_close()
    assert status == 200
    assert body == payload
    assert len(seen) >= 2
    assert seen[-1] == (len(payload), len(payload))
    assert [received for received, _total in seen] == sorted(received for received, _total in seen)
