"""Which release build this process is: win64, macos-arm64, or macos-x86_64.

The target picks the release zip, the install layout, and the data folder.
Call ``current_target()`` each time instead of caching it. ``NODOUBT_TARGET``
overrides it (tests only), and reaches the updater child process too.
"""

from __future__ import annotations

import os
import platform
import sys

WINDOWS = "win64"
MACOS_ARM64 = "macos-arm64"
MACOS_X86_64 = "macos-x86_64"


def current_target() -> str:
    override = os.environ.get("NODOUBT_TARGET")
    if override in {WINDOWS, MACOS_ARM64, MACOS_X86_64}:
        return override
    if sys.platform == "darwin":
        if platform.machine().lower() in {"arm64", "aarch64"}:
            return MACOS_ARM64
        return MACOS_X86_64
    return WINDOWS


def is_macos(name: str | None = None) -> bool:
    return (name if name is not None else current_target()).startswith("macos-")
