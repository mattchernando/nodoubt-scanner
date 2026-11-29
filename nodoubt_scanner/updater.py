"""Replace an installed NoDoubt Scanner folder, or roll it back.

The running app copies the updater out of the install folder and exits.
This process waits for that pid, keeps a single previous copy, extracts the
new zip, and runs the new app with ``--post-update-check``. If that check
fails to start or exits non-zero, the new folder is deleted and the previous
copy is renamed back.

On Windows the install folder is ``NoDoubtScanner`` and the previous copy is
``NoDoubtScanner.old``. On macOS they are ``NoDoubtScanner.app`` and
``NoDoubtScanner.app.old``.
"""

from __future__ import annotations

import argparse
import os
import shutil
import stat
import subprocess
import sys
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from nodoubt_scanner import target
from nodoubt_scanner.paths import bundle_dir, executable_dir, is_frozen, is_translocated

CHECK_FLAG = "--post-update-check"


@dataclass(frozen=True)
class Layout:
    """Names inside one platform's release zip."""

    install_name: str
    old_name: str
    exe_parts: tuple[str, ...]
    updater_name: str

    def exe(self, install_dir: Path) -> Path:
        return install_dir.joinpath(*self.exe_parts)

    @property
    def exe_label(self) -> str:
        return "/".join(self.exe_parts)


WINDOWS_LAYOUT = Layout(
    install_name="NoDoubtScanner",
    old_name="NoDoubtScanner.old",
    exe_parts=("NoDoubtScanner.exe",),
    updater_name="updater.exe",
)
MACOS_LAYOUT = Layout(
    install_name="NoDoubtScanner.app",
    old_name="NoDoubtScanner.app.old",
    exe_parts=("Contents", "MacOS", "NoDoubtScanner"),
    updater_name="updater",
)


def current_layout() -> Layout:
    return MACOS_LAYOUT if target.is_macos() else WINDOWS_LAYOUT


class UpdaterError(Exception):
    """The install folder was not left on a new version."""


class UpdateLog:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, message: str) -> None:
        line = f"{datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')} {message}\n"
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line)
        stream = sys.stderr
        if stream is None:
            return
        try:
            stream.write(line)
            stream.flush()
        except Exception:
            pass


def default_log_path() -> Path:
    from nodoubt_scanner.paths import app_data_dir

    return app_data_dir() / "updates" / "updater.log"


def apply_update(
    *,
    pid: int,
    zip_path: Path,
    install_dir: Path,
    log_path: Path,
    pid_timeout: float = 90.0,
    check_timeout: float = 120.0,
    layout: Layout | None = None,
) -> int:
    """Install ``zip_path`` over ``install_dir``. 0 installed, 1 rolled back, 2 refused."""
    log = UpdateLog(log_path)
    layout = layout if layout is not None else current_layout()
    install_dir = install_dir.resolve()
    zip_path = zip_path.resolve()
    old_dir = install_dir.parent / layout.old_name
    moved = False
    try:
        _validate(install_dir, zip_path, old_dir, layout)
        if not _wait_for_pid(pid, pid_timeout):
            log.write(f"Process {pid} is still running. Nothing was replaced.")
            return 2
        log.write(f"Replacing {install_dir}")
        if old_dir.exists():
            log.write(f"Removing the previous {layout.old_name}")
            _remove_tree(old_dir)
        _rename(install_dir, old_dir)
        moved = True
        safe_extract(zip_path, install_dir.parent, layout)
        exe = layout.exe(install_dir)
        if not _self_check(exe, check_timeout, log):
            raise UpdaterError("The new build failed its self-check.")
        _start_app(exe, log)
        log.write(f"Installed the new build. The previous one is in {old_dir.name}.")
        return 0
    except Exception as exc:
        log.write(f"Update failed: {exc}")
        if not moved:
            return 1
        restored = _rollback(install_dir, old_dir, log)
        if restored:
            log.write("Rolled back to the previous version.")
            restored_exe = layout.exe(install_dir)
            if restored_exe.is_file():
                try:
                    _start_app(restored_exe, log)
                except Exception as launch_error:
                    log.write(f"Could not relaunch the previous version: {launch_error}")
            else:
                log.write("Could not relaunch the previous version: the executable is missing.")
        else:
            log.write(f"Rollback failed. The previous version was left at {old_dir}.")
        return 1


def spawn_updater(zip_path: Path, install_dir: Path) -> None:
    """Start the updater outside the install folder and return immediately."""
    command = _updater_command(os.getpid(), zip_path.resolve(), install_dir.resolve())
    _popen_detached(command)


def safe_extract(zip_path: Path, dest_root: Path, layout: Layout | None = None) -> None:
    """Extract a release zip. Entries must stay inside ``dest_root``.

    A macOS app bundle holds symlinks and executable bits, which the zip
    records as Unix modes. Links are created after every file is written, so
    no file is ever written through one, and each link has to point inside
    the install folder.
    """
    layout = layout if layout is not None else current_layout()
    dest_root.mkdir(parents=True, exist_ok=True)
    root = dest_root.resolve()
    install_root = root / layout.install_name
    links: list[tuple[Path, str]] = []
    with zipfile.ZipFile(zip_path) as archive:
        infos = archive.infolist()
        if not infos:
            raise UpdaterError("The release zip is empty.")
        for info in infos:
            destination = _member_target(info.filename, root, layout)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                link_text = archive.read(info).decode("utf-8", errors="strict")
                _check_link(destination, link_text, install_root, info.filename)
                links.append((destination, link_text))
                continue
            if info.is_dir() or info.filename.replace("\\", "/").endswith("/"):
                destination.mkdir(parents=True, exist_ok=True)
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(info, "r") as source, destination.open("wb") as dest:
                shutil.copyfileobj(source, dest)
            if os.name != "nt" and mode & 0o111:
                os.chmod(destination, 0o755)
    for destination, link_text in links:
        if os.name == "nt":
            raise UpdaterError("The release zip holds a symlink, which a Windows build never does.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_symlink() or destination.exists():
            raise UpdaterError(f"The release zip lists {destination.name} twice.")
        os.symlink(link_text, destination)
    exe = layout.exe(install_root)
    if not exe.is_file():
        raise UpdaterError(f"The release zip is missing {layout.install_name}/{layout.exe_label}.")


def _check_link(destination: Path, link_text: str, install_root: Path, name: str) -> None:
    normalized = link_text.replace("\\", "/")
    if not normalized or normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        raise UpdaterError(f"The release zip has a link that leaves the install folder: {name}")
    pointed = Path(os.path.normpath(os.path.join(str(destination.parent), normalized)))
    if pointed != install_root and not _is_lexically_inside(pointed, install_root):
        raise UpdaterError(f"The release zip has a link that leaves the install folder: {name}")


def _is_lexically_inside(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
    except ValueError:
        return False
    return True


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="updater",
        description="Replace a NoDoubt Scanner install folder from a verified zip.",
    )
    parser.add_argument("--pid", type=int, required=True, help="Process to wait for. 0 means it has already exited.")
    parser.add_argument("--zip", dest="zip_path", type=Path, required=True)
    parser.add_argument("--install-dir", type=Path, required=True)
    parser.add_argument("--log", dest="log_path", type=Path, default=None)
    parser.add_argument("--pid-timeout", type=float, default=90.0)
    parser.add_argument("--check-timeout", type=float, default=120.0)
    args = parser.parse_args(argv)
    log_path = args.log_path if args.log_path is not None else default_log_path()
    try:
        return apply_update(
            pid=args.pid,
            zip_path=args.zip_path,
            install_dir=args.install_dir,
            log_path=log_path,
            pid_timeout=args.pid_timeout,
            check_timeout=args.check_timeout,
        )
    except Exception as exc:
        UpdateLog(log_path).write(f"updater failed: {exc}")
        return 1


def _updater_command(pid: int, zip_path: Path, install_dir: Path) -> list[str]:
    flags = [
        "--pid",
        str(pid),
        "--zip",
        str(zip_path),
        "--install-dir",
        str(install_dir),
        "--log",
        str(default_log_path()),
    ]
    if is_frozen():
        layout = current_layout()
        source = _frozen_updater(layout)
        # A private directory, not the install folder, so the running updater
        # can delete and replace that folder.
        import tempfile

        temp_dir = os.environ.get("TEMP") or os.environ.get("TMP") or None
        folder = Path(tempfile.mkdtemp(prefix="NoDoubtScanner-updater-", dir=temp_dir))
        dest = folder / layout.updater_name
        shutil.copy2(source, dest)
        if os.name != "nt":
            os.chmod(dest, 0o755)
        return [str(dest), *flags]
    return [sys.executable, "-m", "nodoubt_scanner.updater", *flags]


def _frozen_updater(layout: Layout) -> Path:
    # Windows keeps updater.exe beside the app. A macOS bundle keeps it with
    # the other binaries in Contents/Frameworks, which is sys._MEIPASS.
    folder = bundle_dir() if layout is MACOS_LAYOUT else executable_dir()
    if folder is None:
        raise UpdaterError(f"{layout.updater_name} could not be found in the app.")
    source = folder / layout.updater_name
    if not source.is_file():
        raise UpdaterError(f"{layout.updater_name} is missing from the app.")
    return source


def _validate(install_dir: Path, zip_path: Path, old_dir: Path, layout: Layout) -> None:
    if install_dir.name != layout.install_name:
        raise UpdaterError(f"The install folder must be named {layout.install_name}.")
    if is_translocated(install_dir):
        raise UpdaterError(
            "macOS is running this app from a read-only copy. Move it to the "
            "Applications folder, open it from there, and update again."
        )
    for path in (install_dir, old_dir):
        if path.is_symlink():
            raise UpdaterError(f"Refusing to touch a symlink: {path}")
    if not install_dir.is_dir():
        raise UpdaterError(f"The install folder does not exist: {install_dir}")
    if not zip_path.is_file():
        raise UpdaterError(f"The update zip does not exist: {zip_path}")
    if _is_inside(zip_path, install_dir) or zip_path == install_dir:
        raise UpdaterError("The update zip is inside the install folder.")
    from nodoubt_scanner.paths import app_data_dir

    data = app_data_dir().resolve()
    if _overlaps(install_dir, data):
        raise UpdaterError("Refusing to replace a folder that overlaps user data.")
    exe = layout.exe(install_dir)
    if not exe.is_file():
        raise UpdaterError(f"The install folder has no {layout.exe_label}.")
    if not os.access(install_dir.parent, os.W_OK):
        raise UpdaterError(f"The folder that holds {layout.install_name} is not writable.")


def _wait_for_pid(pid: int, timeout: float) -> bool:
    if pid <= 0:
        return True
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _pid_exists(pid):
            return True
        time.sleep(0.2)
    return not _pid_exists(pid)


def _pid_exists(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        process_query = 0x1000
        still_active = 259
        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(process_query, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            if not kernel.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return int(code.value) == still_active
        finally:
            kernel.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    else:
        return True


def _self_check(exe: Path, timeout: float, log: UpdateLog) -> bool:
    try:
        proc = _popen_captured(exe, [CHECK_FLAG])
    except OSError as exc:
        log.write(f"The new build did not start: {exc}")
        return False
    try:
        stdout, stderr = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill(proc)
        log.write("The new build's self-check timed out.")
        return False
    if proc.returncode != 0:
        log.write(f"The new build's self-check exited {proc.returncode}.")
        _log_streams(log, stdout, stderr)
        return False
    return True


def _start_app(exe: Path, log: UpdateLog) -> None:
    """Start the app. A fast non-zero exit is a failed start."""
    try:
        proc = _popen_detached_process(exe, [])
    except OSError as exc:
        raise UpdaterError(f"The app did not start: {exc}") from exc
    try:
        code = proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        log.write(f"Started {exe.name}.")
        return
    if code != 0:
        raise UpdaterError(f"The app exited {code} as it started.")
    log.write(f"Started {exe.name}.")


def _rollback(install_dir: Path, old_dir: Path, log: UpdateLog) -> bool:
    try:
        if install_dir.exists() or install_dir.is_symlink():
            log.write("Removing the failed new build.")
            _remove_tree(install_dir)
        if not old_dir.exists():
            return False
        _rename(old_dir, install_dir)
        return True
    except Exception as exc:
        log.write(f"Rollback could not finish: {exc}")
        return False


def _popen_captured(exe: Path, args: list[str]) -> subprocess.Popen:
    return subprocess.Popen(
        _command(exe, args),
        cwd=str(exe.parent),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def _popen_detached_process(exe: Path, args: list[str]) -> subprocess.Popen:
    command = _command(exe, args)
    kwargs = {
        "cwd": str(exe.parent),
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        detached = 0x00000008
        new_group = 0x00000200
        breakaway = 0x01000000
        try:
            return subprocess.Popen(command, creationflags=detached | new_group | breakaway, **kwargs)
        except OSError:
            return subprocess.Popen(command, creationflags=detached | new_group, **kwargs)
    return subprocess.Popen(command, start_new_session=True, **kwargs)


def _popen_detached(command: list[str]) -> subprocess.Popen:
    kwargs = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if os.name == "nt":
        detached = 0x00000008
        new_group = 0x00000200
        breakaway = 0x01000000
        try:
            return subprocess.Popen(command, creationflags=detached | new_group | breakaway, **kwargs)
        except OSError:
            return subprocess.Popen(command, creationflags=detached | new_group, **kwargs)
    return subprocess.Popen(command, start_new_session=True, **kwargs)


_MACH_O_MAGICS = {
    b"\xcf\xfa\xed\xfe",
    b"\xce\xfa\xed\xfe",
    b"\xca\xfe\xba\xbe",
    b"\xbe\xba\xfe\xca",
}


def _command(exe: Path, args: list[str]) -> list[str]:
    if _is_native_executable(exe):
        return [str(exe), *args]
    if is_frozen():
        raise UpdaterError(f"{exe.name} is not an executable for this computer.")
    # Tests hand the updater a Python script saved under the app's name.
    return [sys.executable, str(exe), *args]


def _is_native_executable(path: Path) -> bool:
    """True for a Windows PE or a macOS Mach-O file."""
    try:
        with path.open("rb") as handle:
            head = handle.read(4)
    except OSError:
        return False
    return head[:2] == b"MZ" or head in _MACH_O_MAGICS


def _kill(proc: subprocess.Popen) -> None:
    proc.kill()
    try:
        proc.communicate(timeout=5)
    except Exception:
        pass


def _log_streams(log: UpdateLog, stdout: bytes | None, stderr: bytes | None) -> None:
    text = ((stdout or b"") + b"\n" + (stderr or b"")).decode("utf-8", errors="replace").strip()
    if not text:
        return
    clipped = text[:2000]
    for line in clipped.splitlines():
        log.write(f"self-check: {line}")


def _member_target(name: str, dest_root: Path, layout: Layout) -> Path:
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or (len(normalized) >= 2 and normalized[1] == ":"):
        raise UpdaterError(f"The release zip has an absolute path: {name}")
    parts = [part for part in normalized.split("/") if part not in {"", "."}]
    if not parts:
        return dest_root
    if any(part == ".." for part in parts):
        raise UpdaterError(f"The release zip escapes the install folder: {name}")
    if parts[0] != layout.install_name:
        raise UpdaterError(f"The release zip must be a {layout.install_name} folder, not {parts[0]!r}.")
    target = dest_root.joinpath(*parts).resolve()
    if not _is_inside(target, dest_root) and target != dest_root:
        raise UpdaterError(f"The release zip escapes the install folder: {name}")
    return target


def _rename(src: Path, dst: Path) -> None:
    # Windows can keep a folder busy for a while after its program exits,
    # longer with antivirus scanning. Five seconds was not always enough.
    last: Exception | None = None
    for _ in range(120):
        try:
            src.rename(dst)
            return
        except OSError as exc:
            last = exc
            time.sleep(0.25)
    raise UpdaterError(f"Could not rename {src.name} to {dst.name}: {last}")


def _remove_tree(path: Path) -> None:
    if path.is_symlink():
        raise UpdaterError(f"Refusing to delete a symlink: {path}")

    def onexc(function, target, _exc):
        os.chmod(target, stat.S_IWRITE)
        function(target)

    shutil.rmtree(path, onexc=onexc)


def _is_inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except (ValueError, OSError):
        return False
    return True


def _overlaps(left: Path, right: Path) -> bool:
    return left == right or _is_inside(left, right) or _is_inside(right, left)


if __name__ == "__main__":
    raise SystemExit(main())
