"""Signed updates install. Unsigned, tampered, and placeholder keys do not."""

import base64

import pytest

from nodoubt_scanner.minisign import (
    BAD_SIGNATURE_MESSAGE,
    FILENAME_MISMATCH_MESSAGE,
    PLACEHOLDER_MESSAGE,
    verify_minisign,
)
from nodoubt_scanner.signing_key import PUBLIC_KEY
from nodoubt_scanner.updates import (
    MISSING_CHECKSUM_MESSAGE,
    SIG_NAME,
    ZIP_NAME,
    ChecksumError,
    Release,
    ReleaseAsset,
    SignatureError,
    download_verified_release,
)
from tests.minisign_support import new_key, sign_payload, use_key
from tests.update_support import release_zip, sha256_text


def test_embedded_public_key_is_a_real_minisign_key():
    import base64

    assert PUBLIC_KEY != "REPLACE-WITH-MINISIGN-PUBLIC-KEY"
    raw = base64.b64decode(PUBLIC_KEY, validate=True)
    assert len(raw) == 42
    assert raw[:2] == b"Ed"


def test_placeholder_public_key_refuses_a_valid_signature(tmp_path, monkeypatch):
    monkeypatch.setattr(
        "nodoubt_scanner.signing_key.PUBLIC_KEY", "REPLACE-WITH-MINISIGN-PUBLIC-KEY"
    )
    payload = release_zip("0.1.1")
    signature = sign_payload(new_key(), payload)
    with pytest.raises(Exception, match="placeholder"):
        verify_minisign(payload, signature, filename=ZIP_NAME)
    _assert_refused(
        tmp_path,
        payload,
        signature,
        SignatureError,
        "placeholder",
    )


def test_signed_zip_is_kept(tmp_path, monkeypatch):
    payload = release_zip("0.1.1")
    key = new_key()
    use_key(monkeypatch, key)
    saved = _download(tmp_path, payload, sign_payload(key, payload))
    assert saved.read_bytes() == payload


def test_missing_signature_is_refused(tmp_path, monkeypatch):
    payload = release_zip("0.1.1")
    use_key(monkeypatch, new_key())
    release = Release(
        tag="v0.1.1",
        version="0.1.1",
        zip_asset=ReleaseAsset(ZIP_NAME, "http://example.test/zip"),
        sha_asset=ReleaseAsset(ZIP_NAME + ".sha256", "http://example.test/sha"),
        sig_asset=None,
    )
    from tests.test_updates import _Recorder

    transport = _Recorder(
        {
            "http://example.test/zip": (200, payload),
            "http://example.test/sha": (200, sha256_text(payload)),
        }
    )
    with pytest.raises(SignatureError, match="minisig"):
        download_verified_release(release, tmp_path, transport=transport)
    assert list(tmp_path.iterdir()) == []


def test_tampered_zip_is_refused(tmp_path, monkeypatch):
    payload = release_zip("0.1.1")
    key = new_key()
    use_key(monkeypatch, key)
    signature = sign_payload(key, payload)
    tampered = payload[:-1] + bytes([payload[-1] ^ 0x01])
    _assert_refused(tmp_path, tampered, signature, SignatureError, "embedded public key")


def test_tampered_signature_is_refused(tmp_path, monkeypatch):
    payload = release_zip("0.1.1")
    key = new_key()
    use_key(monkeypatch, key)
    signature = sign_payload(key, payload)
    lines = signature.decode("ascii").splitlines()
    raw = bytearray(base64.b64decode(lines[3]))
    raw[0] ^= 0x01
    lines[3] = base64.b64encode(bytes(raw)).decode("ascii")
    tampered = ("\n".join(lines) + "\n").encode("ascii")
    _assert_refused(tmp_path, payload, tampered, SignatureError, "embedded public key")


def test_filename_mismatch_is_refused(tmp_path, monkeypatch):
    payload = release_zip("0.1.1")
    key = new_key()
    use_key(monkeypatch, key)
    signature = sign_payload(
        key,
        payload,
        trusted_comment="timestamp:1\tfile:other.zip\thashed",
    )
    _assert_refused(tmp_path, payload, signature, SignatureError, "trusted comment")


def test_malformed_signature_is_refused(tmp_path, monkeypatch):
    payload = release_zip("0.1.1")
    use_key(monkeypatch, new_key())
    _assert_refused(tmp_path, payload, b"not a signature\n", SignatureError, "malformed")


def test_checksum_still_runs_before_the_signature(tmp_path, monkeypatch):
    payload = release_zip("0.1.1")
    use_key(monkeypatch, new_key())
    release = Release(
        tag="v0.1.1",
        version="0.1.1",
        zip_asset=ReleaseAsset(ZIP_NAME, "http://example.test/zip"),
        sha_asset=ReleaseAsset(ZIP_NAME + ".sha256", "http://example.test/sha"),
        sig_asset=ReleaseAsset(SIG_NAME, "http://example.test/sig"),
    )
    from tests.test_updates import _Recorder

    transport = _Recorder(
        {
            "http://example.test/zip": (200, payload),
            "http://example.test/sha": (200, sha256_text(b"not-the-zip")),
        }
    )
    with pytest.raises(ChecksumError, match="checksum"):
        download_verified_release(release, tmp_path, transport=transport)
    assert list(tmp_path.iterdir()) == []
    assert MISSING_CHECKSUM_MESSAGE
    assert all(call["url"] != "http://example.test/sig" for call in transport.calls)


def test_legacy_raw_signature_is_refused(monkeypatch):
    payload = b"zip-bytes"
    key = new_key()
    use_key(monkeypatch, key)
    file_sig = key.private.sign(payload)
    blob = b"Ed" + key.key_id + file_sig
    comment = f"timestamp:1\tfile:{ZIP_NAME}"
    global_sig = key.private.sign(file_sig + comment.encode("utf-8"))
    signature = (
        "untrusted comment: signature from minisign secret key\n"
        f"{base64.b64encode(blob).decode('ascii')}\n"
        f"trusted comment: {comment}\n"
        f"{base64.b64encode(global_sig).decode('ascii')}\n"
    ).encode("ascii")
    with pytest.raises(Exception, match="malformed|public key"):
        verify_minisign(payload, signature, filename=ZIP_NAME)


def _download(tmp_path, payload: bytes, signature: bytes):
    release, transport = _transport(payload, signature)
    return download_verified_release(release, tmp_path, transport=transport)


def _assert_refused(tmp_path, payload, signature, error, match):
    release, transport = _transport(payload, signature)
    with pytest.raises(error, match=match):
        download_verified_release(release, tmp_path, transport=transport)
    assert list(tmp_path.iterdir()) == []


def _transport(payload: bytes, signature: bytes):
    from tests.test_updates import _Recorder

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
            "http://example.test/sig": (200, signature),
        }
    )
    return release, transport


def test_message_constants_name_the_failure():
    assert "placeholder" in PLACEHOLDER_MESSAGE
    assert "malformed" in BAD_SIGNATURE_MESSAGE
    assert "NoDoubtScanner-win64.zip" in FILENAME_MISMATCH_MESSAGE.format(
        filename="NoDoubtScanner-win64.zip"
    )
