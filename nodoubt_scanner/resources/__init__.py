"""Bundled font files. ``fonts_root`` also checks the PyInstaller extract dir.

PyInstaller ``collect_data_files("nodoubt_scanner")`` copies this tree to
``nodoubt_scanner/resources/fonts`` under ``sys._MEIPASS``.
"""

from __future__ import annotations

import sys
from pathlib import Path


def fonts_root() -> Path:
    """Directory of the bundled Inter and JetBrains Mono files.

    Source checkouts use the path next to this module. A frozen build may
    report ``__file__`` inside the archive, where the ``.ttf`` files are not
    real paths, so fall back to ``sys._MEIPASS``.
    """
    local = Path(__file__).resolve().parent / "fonts"
    if any(local.rglob("*.ttf")):
        return local
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        bundled = Path(meipass) / "nodoubt_scanner" / "resources" / "fonts"
        if bundled.is_dir():
            return bundled
    return local
