"""PyInstaller entry for updater.exe.

Keep this module's imports on the updater. The windowed app is a separate
build and is not imported here.
"""

from __future__ import annotations

from nodoubt_scanner.updater import main

if __name__ == "__main__":
    raise SystemExit(main())
