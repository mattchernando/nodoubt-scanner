# -*- mode: python ; coding: utf-8 -*-
"""One-file console updater.

dist/updater.exe is copied into dist/NoDoubtScanner/ by build.ps1. On macOS
build-macos.sh builds dist/updater and NoDoubtScanner.spec puts it inside the
app bundle. It does not use Qt or OpenCV. The running app copies this single
file out of the install folder before the folder is replaced.
"""

import os

script = os.path.join(SPECPATH, "nodoubt_scanner", "updater_main.py")

a = Analysis(
    [script],
    pathex=[SPECPATH],
    binaries=[],
    datas=[],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "pytest",
        "PyQt5",
        "PyQt6",
        "PySide6",
        "shiboken6",
        "tkinter",
        "cv2",
        "numpy",
    ],
    noarchive=False,
)

collected = []
for bucket in (a.binaries, a.datas, a.pure):
    for item in bucket:
        collected.append(str(item[0]).replace("\\", "/").lower())
if any("pyside6" in name or name == "cv2" or name.startswith("cv2/") for name in collected):
    raise SystemExit("updater.exe must not bundle Qt or OpenCV.")

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    name="updater",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
