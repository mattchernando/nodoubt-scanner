"""Throwaway minisign keypairs. Generated in the test process and never stored."""

from __future__ import annotations

import base64
import hashlib
from dataclasses import dataclass

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from nodoubt_scanner.updates import ZIP_NAME


@dataclass(frozen=True)
class TestKey:
    private: Ed25519PrivateKey
    key_id: bytes
    public_b64: str


def new_key() -> TestKey:
    private = Ed25519PrivateKey.generate()
    public = private.public_key().public_bytes(
        encoding=serialization.Encoding.Raw,
        format=serialization.PublicFormat.Raw,
    )
    key_id = hashlib.sha256(public).digest()[:8]
    raw = b"Ed" + key_id + public
    return TestKey(private, key_id, base64.b64encode(raw).decode("ascii"))


def sign_payload(
    key: TestKey,
    payload: bytes,
    *,
    filename: str = ZIP_NAME,
    trusted_comment: str | None = None,
) -> bytes:
    """Prehashed minisign signature, the form current minisign writes without -l."""
    digest = hashlib.blake2b(payload, digest_size=64).digest()
    file_sig = key.private.sign(digest)
    blob = b"ED" + key.key_id + file_sig
    comment = trusted_comment
    if comment is None:
        comment = f"timestamp:1\tfile:{filename}\thashed"
    global_sig = key.private.sign(file_sig + comment.encode("utf-8"))
    text = "\n".join(
        [
            "untrusted comment: signature from minisign secret key",
            base64.b64encode(blob).decode("ascii"),
            f"trusted comment: {comment}",
            base64.b64encode(global_sig).decode("ascii"),
            "",
        ]
    )
    return text.encode("ascii")


def use_key(monkeypatch, key: TestKey) -> None:
    monkeypatch.setattr("nodoubt_scanner.signing_key.PUBLIC_KEY", key.public_b64)
