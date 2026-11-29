"""Launch the desktop app.

A windowed PyInstaller build leaves ``sys.stdout`` and ``sys.stderr`` as None.
Restore them before importing PySide6 or OpenCV. ``--self-check`` is handled
before the GUI imports so a missing library exits with a code.
"""

from __future__ import annotations

import os
import sys

if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

if "--self-check" in sys.argv[1:] or "--post-update-check" in sys.argv[1:]:
    from nodoubt_scanner.self_check import self_check

    raise SystemExit(self_check())

from nodoubt_scanner.app import main

raise SystemExit(main())
