"""Check GitHub Releases and download a verified zip.

The API root defaults to ``https://api.github.com`` and can be pointed at a
mock server with ``NODOUBT_GITHUB_API`` (tests only). Each platform has its
own zip in the release: ``NoDoubtScanner-win64.zip`` for Windows and
``NoDoubtScanner-macos-arm64.zip`` for Apple Silicon Macs. The zip is downloaded
from the asset API URL with ``Accept: application/octet-stream``, then checked
against the release's ``.sha256`` asset and its ``.minisig``. A bad checksum,
a missing file, or a signature that does not verify deletes the download
before anything is extracted.
"""

from __future__ import annotations

import hashlib
import http.client
import logging
import os
import re
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

from nodoubt_scanner import target
from nodoubt_scanner.minisign import (
    MISSING_SIGNATURE_MESSAGE,
    SignatureError as MinisignError,
    verify_minisign,
)
from nodoubt_scanner.paths import install_dir_hint, is_translocated
from nodoubt_scanner.version import current_version, is_newer, parse_version

logger = logging.getLogger(__name__)

GITHUB_API = "https://api.github.com"
REPO = "mattchernando/nodoubt-scanner"
ZIP_NAME = "NoDoubtScanner-win64.zip"
SHA_NAME = "NoDoubtScanner-win64.zip.sha256"
SIG_NAME = "NoDoubtScanner-win64.zip.minisig"


def zip_name(name: str | None = None) -> str:
    """The release zip for a target. Defaults to the running platform."""
    return f"NoDoubtScanner-{name if name is not None else target.current_target()}.zip"

API_TIMEOUT = 30.0
DOWNLOAD_TIMEOUT = 300.0

# GNU sha256sum text mode: 64 hex digits, two spaces, the file name.
_SHA_LINE = re.compile(r"^([0-9a-fA-F]{64})  (\S+)$")

RATE_LIMIT_MESSAGE = (
    "GitHub is rate-limiting update checks (HTTP 403 or 429). "
    "Wait a few minutes and try again. Nothing was installed."
)
CHECKSUM_MISMATCH_MESSAGE = (
    "The download does not match the release checksum. The file was deleted "
    "and nothing was installed."
)
MISSING_CHECKSUM_MESSAGE = (
    "The release has no .sha256 file, so the download was deleted and nothing "
    "was installed."
)
NETWORK_MESSAGE = "Could not reach GitHub. Nothing was installed."
CAPTURE_DEFER_MESSAGE = (
    "The camera is still running, so the update was deferred. "
    "Stop the camera, then check for updates again."
)
SOURCE_CHECKOUT_MESSAGE = (
    "This copy was started from source, so there is no installed folder to "
    "replace. Build the Windows app and install it with install-shortcut.ps1. "
    "Updates then replace %LOCALAPPDATA%\\Programs\\NoDoubtScanner."
)
MAC_SOURCE_CHECKOUT_MESSAGE = (
    "This copy was started from source, so there is no installed app to "
    "replace. Download NoDoubtScanner.app from the release page and put it in "
    "the Applications folder. Updates then replace that copy."
)
TRANSLOCATED_MESSAGE = (
    "macOS is running this app from a temporary read-only copy, so it cannot "
    "replace itself. Quit, drag NoDoubtScanner to the Applications folder, "
    "open it from there, and check for updates again."
)
NOT_WRITABLE_MESSAGE = (
    "The folder that holds this app cannot be changed by your account, so the "
    "update cannot be installed. Move NoDoubtScanner to a folder you own, such "
    "as Applications, and check for updates again."
)


class UpdateError(Exception):
    """A check or download failed without changing the installed app."""


class ChecksumError(UpdateError):
    """The zip was deleted because it could not be verified."""


class MissingChecksumError(ChecksumError):
    """The release did not include a .sha256 asset."""


class SignatureError(UpdateError):
    """The zip was deleted because the minisign signature was not accepted."""


class Transport(Protocol):
    def request(self, url: str, headers: dict[str, str], timeout: float) -> tuple[int, bytes]:
        """Return the HTTP status and body. Follow redirects itself."""


@dataclass(frozen=True)
class ReleaseAsset:
    name: str
    url: str


@dataclass(frozen=True)
class Release:
    tag: str
    version: str
    zip_asset: ReleaseAsset
    sha_asset: ReleaseAsset | None
    sig_asset: ReleaseAsset | None = None


@dataclass(frozen=True)
class UpdateCheck:
    state: str
    current: str
    message: str
    latest: str | None = None
    release: Release | None = None


def api_base() -> str:
    """GitHub API root. ``NODOUBT_GITHUB_API`` overrides it for tests."""
    return os.environ.get("NODOUBT_GITHUB_API", GITHUB_API).rstrip("/")


def quiet_notice(check: UpdateCheck) -> str | None:
    """Status-bar hint for a startup check. None unless an update exists."""
    if check.state == "available" and check.latest:
        return f"Update {check.latest} is available. Use Check for updates to install it."
    return None


def capture_is_running(camera: object) -> bool:
    """True when the webcam is open. A missing method means it is not."""
    is_open = getattr(camera, "is_open", None)
    if not callable(is_open):
        return False
    try:
        return bool(is_open())
    except Exception:
        return False


def install_block_reason(
    *,
    frozen: bool,
    install_override: bool,
    capture_running: bool,
    install_dir: Path | None = None,
) -> str | None:
    """Why an install must wait. None when the install may start."""
    if capture_running:
        return CAPTURE_DEFER_MESSAGE
    if not frozen and not install_override:
        return MAC_SOURCE_CHECKOUT_MESSAGE if target.is_macos() else SOURCE_CHECKOUT_MESSAGE
    if install_dir is not None:
        if is_translocated(install_dir):
            return TRANSLOCATED_MESSAGE
        parent = install_dir.parent
        if parent.is_dir() and not os.access(parent, os.W_OK):
            return NOT_WRITABLE_MESSAGE
    return None


def check_for_update(
    *,
    current: str | None = None,
    transport: Transport | None = None,
) -> UpdateCheck:
    """Look up the latest public release. Network failures are states, not crashes."""
    current_text = current if current is not None else current_version()
    try:
        parse_version(current_text)
    except ValueError:
        return UpdateCheck(
            state="error",
            current=current_text,
            message=f"This build's version {current_text!r} is not semantic versioning.",
        )
    client = transport if transport is not None else HttpTransport()
    url = f"{api_base()}/repos/{REPO}/releases/latest"
    try:
        status, body = client.request(url, _api_headers(), API_TIMEOUT)
    except UpdateError as exc:
        return UpdateCheck(state="error", current=current_text, message=str(exc))
    except Exception as exc:
        if isinstance(exc, AssertionError):
            raise
        logger.info("Update check could not reach GitHub (%s)", type(exc).__name__)
        return UpdateCheck(state="network", current=current_text, message=NETWORK_MESSAGE)
    if status in {403, 429}:
        return UpdateCheck(state="rate_limited", current=current_text, message=RATE_LIMIT_MESSAGE)
    if status == 401:
        return UpdateCheck(
            state="error",
            current=current_text,
            message="GitHub returned 401 for the latest release. Nothing was installed.",
        )
    if status == 404:
        return UpdateCheck(
            state="error",
            current=current_text,
            message="No GitHub release was found. Nothing was installed.",
        )
    if status >= 400:
        return UpdateCheck(
            state="error",
            current=current_text,
            message=f"GitHub returned {status} for the latest release. Nothing was installed.",
        )
    try:
        release = parse_release(body)
    except (UpdateError, ValueError) as exc:
        return UpdateCheck(
            state="error",
            current=current_text,
            message=str(exc),
        )
    if is_newer(release.version, current_text):
        return UpdateCheck(
            state="available",
            current=current_text,
            latest=release.version,
            message=f"Version {release.version} is available (this copy is {current_text}).",
            release=release,
        )
    return UpdateCheck(
        state="current",
        current=current_text,
        latest=release.version,
        message=f"NoDoubt Scanner {current_text} is up to date.",
        release=release,
    )


def parse_release(body: bytes) -> Release:
    """Build a Release from the ``releases/latest`` JSON body."""
    import json

    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise UpdateError("GitHub returned a release list that is not JSON.") from exc
    if not isinstance(payload, dict):
        raise UpdateError("GitHub returned a release list that is not JSON.")
    tag = str(payload.get("tag_name") or "").strip()
    version = str(parse_version(tag))
    assets = payload.get("assets")
    if not isinstance(assets, list):
        raise UpdateError("The latest release has no downloadable files.")
    wanted = zip_name()
    zip_asset = _find_asset(assets, wanted)
    sha_asset = _find_asset(assets, wanted + ".sha256")
    sig_asset = _find_asset(assets, wanted + ".minisig")
    if zip_asset is None:
        raise UpdateError(
            f"Release {tag} has no {wanted} file, so there is no download "
            "for this computer yet. Nothing was installed."
        )
    return Release(
        tag=tag,
        version=version,
        zip_asset=zip_asset,
        sha_asset=sha_asset,
        sig_asset=sig_asset,
    )


Progress = Callable[[int, int], None]


def download_verified_release(
    release: Release,
    dest_dir: Path,
    *,
    transport: Transport | None = None,
    progress: Progress | None = None,
) -> Path:
    """Download the zip, verify it, and return the path. Deletes it on failure.

    ``progress`` is called with (bytes so far, total bytes) while the zip
    downloads. The total is 0 when the server does not send a length.
    """
    client = transport if transport is not None else HttpTransport()
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = release.zip_asset.name
    partial = dest_dir / f"{name}.partial"
    final = dest_dir / name
    try:
        if progress is not None and isinstance(client, HttpTransport):
            status, body = client.request(
                release.zip_asset.url, _download_headers(), DOWNLOAD_TIMEOUT, progress
            )
        else:
            status, body = client.request(
                release.zip_asset.url,
                _download_headers(),
                DOWNLOAD_TIMEOUT,
            )
        if status in {403, 429}:
            raise UpdateError(RATE_LIMIT_MESSAGE)
        if status == 401:
            raise UpdateError("GitHub returned 401 for the update zip. Nothing was installed.")
        if status >= 400:
            raise UpdateError(f"GitHub returned {status} for the update zip.")
        partial.write_bytes(body)
        if release.sha_asset is None:
            raise MissingChecksumError(MISSING_CHECKSUM_MESSAGE)
        sha_status, sha_body = client.request(
            release.sha_asset.url,
            _download_headers(),
            API_TIMEOUT,
        )
        if sha_status in {403, 429}:
            raise UpdateError(RATE_LIMIT_MESSAGE)
        if sha_status >= 400:
            raise MissingChecksumError(MISSING_CHECKSUM_MESSAGE)
        verify_sha256(partial, sha_body, name)
        _verify_signature(client, release, partial.read_bytes())
        partial.replace(final)
        return final
    finally:
        # A failed verify leaves only the partial file. A previous good zip
        # with the same name is left in place until a new one replaces it.
        partial.unlink(missing_ok=True)


def _verify_signature(client: Transport, release: Release, payload: bytes) -> None:
    """Check the .minisig. Raises before the caller extracts the zip."""
    if release.sig_asset is None:
        raise SignatureError(MISSING_SIGNATURE_MESSAGE)
    status, body = client.request(release.sig_asset.url, _download_headers(), API_TIMEOUT)
    if status in {403, 429}:
        raise UpdateError(RATE_LIMIT_MESSAGE)
    if status >= 400 or not body:
        raise SignatureError(MISSING_SIGNATURE_MESSAGE)
    try:
        verify_minisign(payload, body, filename=release.zip_asset.name)
    except MinisignError as exc:
        raise SignatureError(str(exc)) from exc


def verify_sha256(path: Path, sha_text: bytes, filename: str) -> None:
    expected = _expected_hash(sha_text, filename)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    if digest.lower() != expected.lower():
        raise ChecksumError(CHECKSUM_MISMATCH_MESSAGE)


def _expected_hash(sha_text: bytes, filename: str) -> str:
    try:
        text = sha_text.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ChecksumError(CHECKSUM_MISMATCH_MESSAGE) from exc
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = _SHA_LINE.fullmatch(line)
        if match is None:
            raise ChecksumError(CHECKSUM_MISMATCH_MESSAGE)
        digest, name = match.groups()
        if name == filename:
            return digest
    raise ChecksumError(CHECKSUM_MISMATCH_MESSAGE)


def _find_asset(assets: list, name: str) -> ReleaseAsset | None:
    for asset in assets:
        if not isinstance(asset, dict):
            continue
        if str(asset.get("name") or "") != name:
            continue
        # The asset API URL, never browser_download_url.
        url = str(asset.get("url") or "").strip()
        if not url:
            raise UpdateError(f"The release asset {name} has no API download URL.")
        return ReleaseAsset(name=name, url=url)
    return None


def _api_headers() -> dict[str, str]:
    return {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"NoDoubtScanner/{current_version()}",
        "X-GitHub-Api-Version": "2022-11-28",
    }


def _download_headers() -> dict[str, str]:
    headers = _api_headers()
    headers["Accept"] = "application/octet-stream"
    return headers


class HttpTransport:
    """urllib-free client so a test can block ``urlopen`` and still use a mock."""

    def request(
        self,
        url: str,
        headers: dict[str, str],
        timeout: float,
        progress: Progress | None = None,
    ) -> tuple[int, bytes]:
        return _request_with_redirects(url, headers, timeout, progress)


_CHUNK_BYTES = 256 * 1024


def _request_with_redirects(
    url: str,
    headers: dict[str, str],
    timeout: float,
    progress: Progress | None = None,
) -> tuple[int, bytes]:
    current = url
    outgoing = dict(headers)
    for _ in range(5):
        status, body, location, current_host = _request_once(current, outgoing, timeout, progress)
        if status not in {301, 302, 303, 307, 308} or not location:
            return status, body
        next_url = urllib.parse.urljoin(current, location)
        next_parts = urllib.parse.urlsplit(next_url)
        if next_parts.scheme not in {"http", "https"}:
            raise UpdateError("The release download redirected to an unsupported URL.")
        if next_parts.netloc != current_host:
            # The asset API redirects to a CDN. Drop the API-only header.
            outgoing.pop("X-GitHub-Api-Version", None)
        current = next_url
        logger.info("Following a release download redirect")
    raise UpdateError("GitHub redirected the download too many times.")


def _request_once(
    url: str,
    headers: dict[str, str],
    timeout: float,
    progress: Progress | None = None,
) -> tuple[int, bytes, str | None, str]:
    parts = urllib.parse.urlsplit(url)
    if parts.scheme not in {"http", "https"} or not parts.hostname:
        raise UpdateError("The release URL is not an HTTP URL.")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    path = parts.path or "/"
    if parts.query:
        path = f"{path}?{parts.query}"
    if parts.scheme == "https":
        from nodoubt_scanner.scryfall import https_context

        connection: http.client.HTTPConnection = http.client.HTTPSConnection(
            parts.hostname,
            port,
            timeout=timeout,
            context=https_context(),
        )
    else:
        connection = http.client.HTTPConnection(parts.hostname, port, timeout=timeout)
    try:
        connection.request("GET", path, headers=headers)
        response = connection.getresponse()
        location = response.getheader("Location")
        if progress is None or int(response.status) != 200:
            return int(response.status), response.read(), location, parts.netloc
        total = int(response.getheader("Content-Length") or 0)
        chunks: list[bytes] = []
        received = 0
        while True:
            chunk = response.read(_CHUNK_BYTES)
            if not chunk:
                break
            chunks.append(chunk)
            received += len(chunk)
            progress(received, total)
        return int(response.status), b"".join(chunks), location, parts.netloc
    finally:
        connection.close()

