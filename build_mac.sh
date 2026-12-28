#!/bin/bash
# Build SIB Studio Mixer for macOS. Run this ON A MAC, from Terminal, inside the project folder:
#
#     bash build_mac.sh            build the app and the .dmg
#     bash build_mac.sh --test     run the test suite first
#
# Needs Python 3.10 or newer (python.org installer, or: brew install python@3.12).
# Makes:  dist/SIB Studio Mixer.app   and   dist/SIB-Studio-Mixer-<version>-mac-<chip>.dmg
# The app is built for the Mac's own chip (Apple Silicon or Intel). Build on each kind you want to support.
set -euo pipefail
cd "$(dirname "$0")"

if [[ "$(uname)" != "Darwin" ]]; then
  echo "This script builds the Mac app and has to run on a Mac. On Windows use build_exe.bat." >&2
  exit 1
fi

# ---- 1. find a new-enough Python
PY=""
for c in python3.13 python3.12 python3.11 python3.10 python3; do
  if command -v "$c" >/dev/null 2>&1 && "$c" -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)'; then
    PY="$(command -v "$c")"; break
  fi
done
if [[ -z "$PY" ]]; then
  echo "Python 3.10+ not found. Install it from https://www.python.org/downloads/macos/ or run: brew install python@3.12" >&2
  exit 1
fi
echo "==> Using $("$PY" --version) at $PY"

# ---- 2. a private Python environment for the build (kept in .venv-mac, separate from the Windows .venv)
if [[ ! -x .venv-mac/bin/python ]]; then
  "$PY" -m venv .venv-mac
fi
VPY=.venv-mac/bin/python
"$VPY" -m pip install --upgrade pip wheel >/dev/null
echo "==> Installing the libraries SIB needs"
"$VPY" -m pip install "numpy>=1.26" "scipy>=1.11" "soundfile>=0.12" "sounddevice>=0.4.6" "PySide6>=6.6" pyinstaller pytest
# optional extras: SIB works without them, so a failure here only prints a note
for opt in "numba>=0.59" "pedalboard>=0.9" "tinysoundfont>=0.3"; do
  "$VPY" -m pip install "$opt" || echo "    (skipped optional $opt: SIB falls back to its built-in version)"
done

# ---- 3. optional tests
if [[ "${1:-}" == "--test" ]]; then
  echo "==> Running tests"
  mkdir -p build/test-home
  APPDATA="$PWD/build/test-home" SIB_SETTINGS_INI="$PWD/build/test-home/t.ini" QT_QPA_PLATFORM=offscreen \
    PYTHONPATH=. "$VPY" -m pytest tests -q
fi

# ---- 4. build the .app
VERSION="$("$VPY" -c 'import re; print(re.search(r"__version__\s*=\s*\"([^\"]+)\"", open("sib_studio/__init__.py").read()).group(1))')"
CHIP="$(uname -m)"     # arm64 = Apple Silicon, x86_64 = Intel
echo "==> Building SIB Studio Mixer $VERSION for $CHIP (takes 5-15 minutes)"
"$VPY" -m PyInstaller --noconfirm --clean "SIB Studio Mixer-mac.spec"
APP="dist/SIB Studio Mixer.app"
[[ -d "$APP" ]] || { echo "Build failed: $APP was not created" >&2; exit 1; }

# ---- 5. sign it "ad-hoc" (no Apple account needed). Apple Silicon refuses to run unsigned code at all.
echo "==> Signing (ad-hoc)"
codesign --force --deep --sign - "$APP"
codesign --verify --deep --strict "$APP" && echo "    signature OK"

# ---- 6. a drag-to-Applications disk image
echo "==> Making the .dmg"
DMG="dist/SIB-Studio-Mixer-$VERSION-mac-$CHIP.dmg"
STAGE="build/dmg-stage"
rm -rf "$STAGE" "$DMG"
mkdir -p "$STAGE"
cp -R "$APP" "$STAGE/"
ln -s /Applications "$STAGE/Applications"
hdiutil create -volname "SIB Studio Mixer" -srcfolder "$STAGE" -ov -format UDZO "$DMG" >/dev/null
rm -rf "$STAGE"

echo
echo "Done."
echo "  App:        $APP"
echo "  Installer:  $DMG"
echo
echo "First launch: macOS asks for microphone access - click Allow."
echo "On another Mac the app isn't notarized, so the first time: right-click the app > Open > Open"
echo "(or System Settings > Privacy & Security > Open Anyway)."
echo "For M4A/AAC beats, install FFmpeg once: brew install ffmpeg"
