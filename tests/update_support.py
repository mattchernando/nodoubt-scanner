"""Shared doubles for the updater tests. No network."""

from __future__ import annotations

import hashlib
import io
import zipfile
from pathlib import Path

ZIP_NAME = "NoDoubtScanner-win64.zip"

# A Python script stored as NoDoubtScanner.exe. The unfrozen updater runs it
# with the current interpreter. A real PE (MZ header) is executed directly.
FAKE_APP = """import sys
from pathlib import Path

root = Path(__file__).resolve().parent
version = (root / "version.txt").read_text(encoding="utf-8").strip()
args = sys.argv[1:]
with (root / "runs.txt").open("a", encoding="utf-8") as handle:
    handle.write(" ".join(args) + "\\n")
checking = "--post-update-check" in args or "--self-check" in args
if checking:
    if (root / "fail-self-check").exists():
        print(f"self-check failed version={version}")
        raise SystemExit(1)
    print(f"ok version={version}")
    raise SystemExit(0)
(root / "launched.txt").write_text(version + "\\n", encoding="utf-8")
raise SystemExit(0)
"""


def write_install(parent: Path, version: str, *, fail: bool = False, exe: bytes | None = None) -> Path:
    folder = parent / "NoDoubtScanner"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "version.txt").write_text(version + "\n", encoding="utf-8")
    payload = exe if exe is not None else FAKE_APP.encode("utf-8")
    (folder / "NoDoubtScanner.exe").write_bytes(payload)
    (folder / "keep.txt").write_text(f"keep-{version}\n", encoding="utf-8")
    if fail:
        (folder / "fail-self-check").write_text("1\n", encoding="utf-8")
    return folder


def release_zip(version: str, *, fail: bool = False, exe: bytes | None = None) -> bytes:
    payload = exe if exe is not None else FAKE_APP.encode("utf-8")
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("NoDoubtScanner/version.txt", version + "\n")
        archive.writestr("NoDoubtScanner/NoDoubtScanner.exe", payload)
        archive.writestr("NoDoubtScanner/keep.txt", f"keep-{version}\n")
        if fail:
            archive.writestr("NoDoubtScanner/fail-self-check", "1\n")
    return buffer.getvalue()


def write_mac_install(parent: Path, version: str, *, fail: bool = False) -> Path:
    """A NoDoubtScanner.app whose executable is the same fake Python script."""
    bundle = parent / "NoDoubtScanner.app"
    macos = bundle / "Contents" / "MacOS"
    macos.mkdir(parents=True, exist_ok=True)
    (macos / "version.txt").write_text(version + "\n", encoding="utf-8")
    (macos / "NoDoubtScanner").write_bytes(FAKE_APP.encode("utf-8"))
    (bundle / "Contents" / "Info.plist").write_text(f"version {version}\n", encoding="utf-8")
    if fail:
        (macos / "fail-self-check").write_text("1\n", encoding="utf-8")
    return bundle


def mac_release_zip(version: str, *, fail: bool = False, links: dict[str, str] | None = None) -> bytes:
    """A zip shaped like ditto's: Unix modes, and symlinks stored as entries."""
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        def add(name: str, data: bytes, mode: int) -> None:
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = mode << 16
            archive.writestr(info, data)

        base = "NoDoubtScanner.app/Contents"
        add(f"{base}/Info.plist", f"version {version}\n".encode("utf-8"), 0o100644)
        add(f"{base}/MacOS/version.txt", (version + "\n").encode("utf-8"), 0o100644)
        add(f"{base}/MacOS/NoDoubtScanner", FAKE_APP.encode("utf-8"), 0o100755)
        if fail:
            add(f"{base}/MacOS/fail-self-check", b"1\n", 0o100644)
        for name, link_target in (links or {}).items():
            add(name, link_target.encode("utf-8"), 0o120755)
    return buffer.getvalue()


def sha256_text(payload: bytes, filename: str = ZIP_NAME) -> bytes:
    digest = hashlib.sha256(payload).hexdigest()
    return f"{digest}  {filename}\n".encode("utf-8")
