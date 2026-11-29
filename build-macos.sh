#!/bin/bash
# Build dist/NoDoubtScanner.app and dist/NoDoubtScanner-macos-<arch>.zip.
#
#   ./build-macos.sh
#
# Needs Python 3.12 (python3.12 on PATH, or PYTHON=/path/to/python3.12).
# The app is not signed with an Apple Developer ID. PyInstaller gives it an
# ad-hoc signature, which Apple Silicon needs to run anything at all.

set -euo pipefail

cd "$(dirname "$0")"
ROOT="$(pwd)"

if [ "$(uname -s)" != "Darwin" ]; then
  echo "build-macos.sh runs on macOS. Use build.ps1 on Windows." >&2
  exit 1
fi

case "$(uname -m)" in
  arm64) TARGET="macos-arm64" ;;
  x86_64) TARGET="macos-x86_64" ;;
  *) echo "Unsupported Mac architecture: $(uname -m)" >&2; exit 1 ;;
esac

PY="$ROOT/.venv/bin/python"
if [ ! -x "$PY" ]; then
  BASE="${PYTHON:-python3.12}"
  echo "Creating .venv with $BASE"
  "$BASE" -m venv "$ROOT/.venv"
fi
"$PY" -c 'import sys; raise SystemExit(0 if sys.version_info[:2] == (3, 12) else 1)' || {
  echo "The existing .venv is not Python 3.12. Delete .venv and run build-macos.sh again." >&2
  exit 1
}

echo "Installing requirements and PyInstaller"
"$PY" -m pip install --upgrade pip
"$PY" -m pip install -r "$ROOT/requirements.txt" "pyinstaller==6.22.3"

VERSION="$("$PY" -c 'from nodoubt_scanner.version import resolve_build_version_from_environ; print(resolve_build_version_from_environ())')"
VERSION_FILE="$ROOT/nodoubt_scanner/_version.py"
SAVED_VERSION="$(mktemp)"
cp "$VERSION_FILE" "$SAVED_VERSION"
restore_version() {
  cp "$SAVED_VERSION" "$VERSION_FILE"
  rm -f "$SAVED_VERSION"
}
trap restore_version EXIT

echo "Stamping version $VERSION"
NODOUBT_STAMP_VERSION="$VERSION" NODOUBT_VERSION_FILE="$VERSION_FILE" "$PY" -c \
  'import os; from pathlib import Path; from nodoubt_scanner.version import write_version_source; write_version_source(Path(os.environ["NODOUBT_VERSION_FILE"]), os.environ["NODOUBT_STAMP_VERSION"])'

ZIP="$ROOT/dist/NoDoubtScanner-$TARGET.zip"
rm -rf "$ROOT/dist/NoDoubtScanner" "$ROOT/dist/NoDoubtScanner.app" "$ROOT/dist/updater" "$ZIP"

echo "Running PyInstaller"
# The updater goes first. NoDoubtScanner.spec copies dist/updater into the bundle.
"$PY" -m PyInstaller --noconfirm --distpath "$ROOT/dist" --workpath "$ROOT/build/updater" "$ROOT/updater.spec"
"$PY" -m PyInstaller --noconfirm --clean "$ROOT/NoDoubtScanner.spec"

APP="$ROOT/dist/NoDoubtScanner.app"
EXE="$APP/Contents/MacOS/NoDoubtScanner"
UPDATER="$APP/Contents/Frameworks/updater"
[ -x "$EXE" ] || { echo "Build did not produce $EXE" >&2; exit 1; }
[ -x "$UPDATER" ] || { echo "Build did not put the updater at $UPDATER" >&2; exit 1; }
/usr/libexec/PlistBuddy -c "Print :NSCameraUsageDescription" "$APP/Contents/Info.plist" >/dev/null || {
  echo "Info.plist has no NSCameraUsageDescription." >&2
  exit 1
}
codesign --verify --deep "$APP" || { echo "The app bundle's ad-hoc signature does not verify." >&2; exit 1; }

echo "Zipping $ZIP"
# ditto keeps the symlinks and executable bits a bundle needs. --norsrc leaves
# out the __MACOSX folder, which the updater would refuse.
ditto -c -k --norsrc --keepParent "$APP" "$ZIP"
echo "Built $APP"
echo "Built $ZIP"
