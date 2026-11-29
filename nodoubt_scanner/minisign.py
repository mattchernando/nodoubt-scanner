"""Verify a minisign signature before an update zip is extracted.

The release job signs with current minisign, which prehashes the file with
unkeyed BLAKE2b-512 and writes algorithm ``ED``. Legacy raw ``Ed`` signatures
are rejected. The trusted comment must name the zip. The embedded public key
is read on each call so a placeholder refuses every update.
"""

from __future__ import annotations

import base64
import hashlib

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from nodoubt_scanner import signing_key

PLACEHOLDER_PUBLIC_KEY = "REPLACE-WITH-MINISIGN-PUBLIC-KEY"
_SIGALG = b"Ed"
_SIGALG_HASHED = b"ED"
_PUBLIC_KEY_LEN = 2 + 8 + 32
_SIGNATURE_LEN = 2 + 8 + 64
_COMMENT_PREFIX = "untrusted comment: "
_TRUSTED_PREFIX = "trusted comment: "

PLACEHOLDER_MESSAGE = (
    "This build has a placeholder signing key, so every update is refused. "
    "Nothing was installed."
)
MISSING_SIGNATURE_MESSAGE = (
    "The release has no .minisig file, so the download was deleted and nothing "
    "was installed."
)
BAD_SIGNATURE_MESSAGE = (
    "The update signature is missing, malformed, or does not match the "
    "embedded public key. The download was deleted and nothing was installed."
)
FILENAME_MISMATCH_MESSAGE = (
    "The update signature's trusted comment does not name {filename}. "
    "The download was deleted and nothing was installed."
)


class SignatureError(Exception):
    """The zip was not accepted. Callers delete the download."""


def verify_minisign(payload: bytes, signature: bytes, *, filename: str) -> None:
    """Raise SignatureError unless ``signature`` is a valid prehashed minisign."""
    public_key = signing_key.PUBLIC_KEY
    if not isinstance(public_key, str) or public_key.strip() == PLACEHOLDER_PUBLIC_KEY:
        raise SignatureError(PLACEHOLDER_MESSAGE)
    try:
        key_id, raw_public = _parse_public_key(public_key)
        file_sig, global_sig, trusted = _parse_signature_file(signature)
        if file_sig[:2] != _SIGALG_HASHED:
            raise SignatureError(BAD_SIGNATURE_MESSAGE)
        if file_sig[2:10] != key_id:
            raise SignatureError(BAD_SIGNATURE_MESSAGE)
        _require_filename(trusted, filename)
        digest = hashlib.blake2b(payload, digest_size=64).digest()
        verifier = Ed25519PublicKey.from_public_bytes(raw_public)
        verifier.verify(file_sig[10:], digest)
        verifier.verify(global_sig, file_sig[10:] + trusted.encode("utf-8"))
    except SignatureError:
        raise
    except (InvalidSignature, ValueError, UnicodeError):
        raise SignatureError(BAD_SIGNATURE_MESSAGE) from None


def _parse_public_key(text: str) -> tuple[bytes, bytes]:
    line = _public_key_line(text)
    try:
        raw = base64.b64decode(line, validate=True)
    except Exception as exc:
        raise SignatureError(BAD_SIGNATURE_MESSAGE) from exc
    if len(raw) != _PUBLIC_KEY_LEN or raw[:2] != _SIGALG:
        raise SignatureError(BAD_SIGNATURE_MESSAGE)
    return raw[2:10], raw[10:]


def _public_key_line(text: str) -> str:
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("untrusted comment:"):
            continue
        return line
    raise SignatureError(BAD_SIGNATURE_MESSAGE)


def _parse_signature_file(signature: bytes) -> tuple[bytes, bytes, str]:
    try:
        text = signature.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise SignatureError(BAD_SIGNATURE_MESSAGE) from exc
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    if len(lines) != 4:
        raise SignatureError(BAD_SIGNATURE_MESSAGE)
    if not lines[0].startswith(_COMMENT_PREFIX):
        raise SignatureError(BAD_SIGNATURE_MESSAGE)
    if not lines[2].startswith(_TRUSTED_PREFIX):
        raise SignatureError(BAD_SIGNATURE_MESSAGE)
    blob = _b64(lines[1], _SIGNATURE_LEN)
    global_sig = _b64(lines[3], 64)
    trusted = lines[2][len(_TRUSTED_PREFIX) :]
    # Tabs separate the timestamp, file name, and hashed marker. Other controls do not.
    if not trusted or any((ord(char) < 32 and char != "\t") or ord(char) == 127 for char in trusted):
        raise SignatureError(BAD_SIGNATURE_MESSAGE)
    return blob, global_sig, trusted


def _b64(text: str, size: int) -> bytes:
    try:
        raw = base64.b64decode(text, validate=True)
    except Exception as exc:
        raise SignatureError(BAD_SIGNATURE_MESSAGE) from exc
    if len(raw) != size:
        raise SignatureError(BAD_SIGNATURE_MESSAGE)
    return raw


def _require_filename(trusted: str, filename: str) -> None:
    names = []
    for field in trusted.split("\t"):
        if field.startswith("file:"):
            names.append(field[len("file:") :])
    if names != [filename]:
        raise SignatureError(FILENAME_MISMATCH_MESSAGE.format(filename=filename))
