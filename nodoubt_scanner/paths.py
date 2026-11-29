"""Where the app keeps its SQLite database and cached images.

User data is the per-user directory ``%LOCALAPPDATA%\\NoDoubtScanner`` on
Windows and ``~/Library/Application Support/NoDoubtScanner`` on macOS (or
``NODOUBT_DATA_DIR`` in tests). A PyInstaller build also sets ``sys.frozen``
and ``sys._MEIPASS``. ``_MEIPASS`` is the ``_internal`` folder of a one-folder
build, ``Contents/Frameworks`` of a macOS app bundle, or a temporary directory
for a one-file build. The Scryfall cache, the SQLite file, and camera settings
stay in the per-user directory.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

from nodoubt_scanner import target

APP_DIR_NAME = "NoDoubtScanner"
MAC_BUNDLE_NAME = "NoDoubtScanner.app"


def is_frozen() -> bool:
    """True when running inside a PyInstaller executable."""
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path | None:
    """PyInstaller bundle directory (``sys._MEIPASS``), when frozen."""
    if not is_frozen():
        return None
    meipass = getattr(sys, "_MEIPASS", None)
    if not meipass:
        return None
    return Path(meipass)


def executable_dir() -> Path | None:
    """Folder that contains the frozen executable, when frozen."""
    if not is_frozen():
        return None
    return Path(sys.executable).resolve().parent


def app_bundle_dir() -> Path | None:
    """The ``.app`` folder of a frozen macOS build, when there is one."""
    located = executable_dir()
    if located is None:
        return None
    # NoDoubtScanner.app/Contents/MacOS/NoDoubtScanner
    if located.name == "MacOS" and located.parent.name == "Contents":
        bundle = located.parent.parent
        if bundle.suffix == ".app":
            return bundle
    return None


def data_dir_hint() -> str:
    """The data folder as a person would type it, for messages."""
    if target.is_macos():
        return f"~/Library/Application Support/{APP_DIR_NAME}"
    return f"%LOCALAPPDATA%\\{APP_DIR_NAME}"


def install_dir_hint() -> str:
    """The usual install location, for messages."""
    if target.is_macos():
        return f"/Applications/{MAC_BUNDLE_NAME}"
    return f"%LOCALAPPDATA%\\Programs\\{APP_DIR_NAME}"


def is_translocated(path: Path) -> bool:
    """True when macOS is running a downloaded app from a read-only copy.

    Gatekeeper does this to an app that is opened straight from Downloads or a
    disk image. That copy cannot be replaced, so it cannot update itself.
    """
    return "/AppTranslocation/" in str(path).replace("\\", "/")


def app_data_dir() -> Path:
    """Return the per-user data directory.

    On Windows this is ``%LOCALAPPDATA%\\NoDoubtScanner``. On macOS it is
    ``~/Library/Application Support/NoDoubtScanner``. ``NODOUBT_DATA_DIR``
    overrides it (used by tests). Other platforms fall back to a user data dir
    so the same code can run under pytest off Windows.

    The result comes from the environment and the home directory. It does not
    follow ``sys.executable`` or ``sys._MEIPASS``.
    """
    override = os.environ.get("NODOUBT_DATA_DIR")
    if override:
        return Path(override)
    if target.is_macos():
        return Path.home() / "Library" / "Application Support" / APP_DIR_NAME
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / APP_DIR_NAME
    return Path.home() / ".local" / "share" / APP_DIR_NAME


def install_dir() -> Path:
    """Folder the running app is installed in.

    A frozen build uses the folder that contains the executable. The Start
    menu shortcut copies that folder to ``%LOCALAPPDATA%\\Programs\\NoDoubtScanner``,
    which is also the default when the app is not frozen. On macOS it is the
    ``NoDoubtScanner.app`` bundle. ``NODOUBT_INSTALL_DIR`` overrides it (used
    by tests).
    """
    override = os.environ.get("NODOUBT_INSTALL_DIR")
    if override:
        return Path(override)
    if target.is_macos():
        bundle = app_bundle_dir() if is_frozen() else None
        if bundle is not None:
            return bundle
        return Path("/Applications") / MAC_BUNDLE_NAME
    if is_frozen():
        located = executable_dir()
        if located is not None:
            return located
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "Programs" / APP_DIR_NAME
    return Path.home() / ".local" / "share" / "Programs" / APP_DIR_NAME


def updates_dir() -> Path:
    """Download folder. This is the only user-data directory an update may fill."""
    return app_data_dir() / "updates"


def _is_inside(path: Path, parent: Path) -> bool:
    try:
        path.resolve().relative_to(parent.resolve())
    except (ValueError, OSError):
        return False
    return True


def user_data_location_error(data: Path | None = None) -> str | None:
    """Return an error when a frozen process would write inside the bundle.

    Returns None for a normal Python run, and for a frozen run whose data
    directory is outside both ``sys._MEIPASS`` and the folder that contains
    the executable.
    """
    if not is_frozen():
        return None
    data_path = data if data is not None else app_data_dir()
    bundle = bundle_dir()
    if bundle is not None and _is_inside(data_path, bundle):
        return (
            f"Refusing to store data in {data_path}. "
            f"That path is inside the PyInstaller bundle at {bundle}."
        )
    exe_dir = app_bundle_dir() or executable_dir()
    if exe_dir is not None and _is_inside(data_path, exe_dir):
        return (
            f"Refusing to store data in {data_path}. "
            f"That path is inside the application folder {exe_dir}. "
            "The database, Scryfall cache, and camera settings belong in "
            f"{data_dir_hint()}."
        )
    return None
