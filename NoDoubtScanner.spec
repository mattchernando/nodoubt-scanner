# -*- mode: python ; coding: utf-8 -*-
"""One-folder windowed build of NoDoubt Scanner.

Produces dist/NoDoubtScanner/NoDoubtScanner.exe. The executable is the windowed
bootloader (no console). Libraries and Qt plugins go in dist/NoDoubtScanner/_internal.
This spec does not build a one-file executable.

On macOS the same one-folder build is wrapped into dist/NoDoubtScanner.app.
build-macos.sh builds dist/updater first, and this spec places it in
Contents/Frameworks so the app can copy it out before an update.

PyInstaller's PySide6 hooks collect Qt, shiboken6, and the platform plugins
because the app imports QtWidgets. The cv2 hook collects the OpenCV extension,
its config files, and (on Windows) the OpenCV DLLs. collect_data_files picks up
any data files shipped inside nodoubt_scanner and certifi's cacert.pem, which
the downloader uses when the OS trust store is empty. On Windows the build
stops if the Qt platform plugins, cv2, or that CA bundle were not collected.

User data is not bundled. The running app stores the Scryfall cache, SQLite
database, and camera settings in %LOCALAPPDATA%\\NoDoubtScanner.
"""

import os
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

script = os.path.join(SPECPATH, "nodoubt_scanner", "__main__.py")

# rapidocr ships its ONNX models and YAML config as package data.
datas = (
    collect_data_files("nodoubt_scanner")
    + collect_data_files("certifi")
    + collect_data_files("rapidocr")
)
hiddenimports = collect_submodules("nodoubt_scanner") + collect_submodules("rapidocr")
hiddenimports.extend(
    [
        "sqlite3",
        "certifi",
        "ssl",
        "cryptography",
        "cryptography.hazmat.primitives.asymmetric.ed25519",
    ]
)

binaries = []
if sys.platform == "darwin":
    built_updater = os.path.join(SPECPATH, "dist", "updater")
    if not os.path.isfile(built_updater):
        raise SystemExit("Build updater.spec first: dist/updater is missing.")
    binaries.append((built_updater, "."))

a = Analysis(
    [script],
    pathex=[SPECPATH],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["pytest", "PyQt5", "PyQt6", "tkinter"],
    noarchive=False,
)


def _collected_names():
    names = []
    for bucket in (a.binaries, a.datas, a.pure):
        for item in bucket:
            names.append(str(item[0]))
    return names


def _lower_names(names):
    return [name.replace("\\", "/").lower() for name in names]


_PLATFORM_PLUGINS = {
    "win32": ("qwindows.dll", "qoffscreen.dll"),
    "darwin": ("libqcocoa.dylib", "libqoffscreen.dylib"),
}

if sys.platform in _PLATFORM_PLUGINS:
    collected = _collected_names()
    lowered = _lower_names(collected)
    missing = [
        name
        for name in _PLATFORM_PLUGINS[sys.platform]
        if not any(name in dest for dest in lowered)
    ]
    if missing:
        raise SystemExit(
            "PyInstaller did not collect Qt platform plugins: " + ", ".join(missing)
        )
    if not any(dest == "cv2" or dest.startswith("cv2/") or "/cv2" in dest for dest in lowered):
        raise SystemExit("PyInstaller did not collect OpenCV (cv2).")
    if not any(dest.endswith("certifi/cacert.pem") for dest in lowered):
        raise SystemExit("PyInstaller did not collect the certifi CA bundle (cacert.pem).")
    if not any("cryptography" in dest for dest in lowered):
        raise SystemExit("PyInstaller did not collect cryptography (Ed25519 signature checks).")
    if not any("rapidocr" in dest and dest.endswith(".onnx") for dest in lowered):
        raise SystemExit("PyInstaller did not collect the RapidOCR models (.onnx).")
    if not any("onnxruntime" in dest for dest in lowered):
        raise SystemExit("PyInstaller did not collect onnxruntime.")

pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    exclude_binaries=True,
    name="NoDoubtScanner",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="NoDoubtScanner",
)

if sys.platform == "darwin":
    sys.path.insert(0, SPECPATH)
    from nodoubt_scanner._version import __version__ as stamped_version

    app = BUNDLE(
        coll,
        name="NoDoubtScanner.app",
        icon=None,
        bundle_identifier="com.hernandomedia.nodoubtscanner",
        version=stamped_version.split("-")[0].split("+")[0],
        info_plist={
            "CFBundleDisplayName": "NoDoubt Scanner",
            "NSHighResolutionCapable": True,
            # macOS ends the app the first time it opens a camera without this.
            "NSCameraUsageDescription": "NoDoubt Scanner shows a live preview of the card under your camera.",
        },
    )
