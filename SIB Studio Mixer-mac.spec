# -*- mode: python ; coding: utf-8 -*-
# macOS build: makes "dist/SIB Studio Mixer.app". Run it ON A MAC through build_mac.sh
# (PyInstaller can't build a Mac app on Windows: it bundles the Python and Qt of the machine it runs on).
import os
import re
from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.hooks import collect_all

with open(os.path.join('sib_studio', '__init__.py'), encoding='utf-8') as _f:
    VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', _f.read()).group(1)

datas = [('assets', 'assets'), ('sib_studio/data', 'sib_studio/data')]
binaries = []
hiddenimports = []
hiddenimports += collect_submodules('scipy.signal')
hiddenimports += collect_submodules('scipy.ndimage')
for pkg in ('_soundfile_data', '_sounddevice_data'):
    try:
        tmp_ret = collect_all(pkg)
        datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
    except Exception:
        pass
# every SIB module (many panels are imported inside functions)
hiddenimports += collect_submodules('sib_studio')
# Beat Maker: VST3 host and the SoundFont player (optional: skipped if not installed)
for pkg in ('pedalboard', 'tinysoundfont'):
    try:
        tmp_ret = collect_all(pkg)
        datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
    except Exception:
        pass
hiddenimports += ['pedalboard_native', 'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtMultimedia']
# ship the MuseScore General SoundFont (MIT) if this Mac has downloaded it in SIB
_sf = os.path.expanduser('~/Library/Application Support/SIB Studio Mixer/Instruments/MuseScore_General.sf3')
if os.path.isfile(_sf):
    datas += [(_sf, 'instruments'), ('assets/licenses/MuseScore_General-License.md', 'instruments')]
# FFmpeg is not bundled (Homebrew's build links to dozens of Homebrew libraries). WAV, FLAC, OGG, AIFF and
# MP3 load without it; for M4A/AAC, `brew install ffmpeg` and SIB finds it in /opt/homebrew/bin.

a = Analysis(
    ['run_sib.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='SIB Studio Mixer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,                 # UPX breaks Mac code signatures
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,      # .sibproj double-clicks arrive as Qt FileOpen events (see app.py)
    target_arch=None,          # the Mac's own chip: arm64 on Apple Silicon, x86_64 on Intel
    codesign_identity=None,    # ad-hoc signature (enough to run on the Mac that built it)
    entitlements_file=None,
    icon=['assets/sib.icns'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name='SIB Studio Mixer',
)
app = BUNDLE(
    coll,
    name='SIB Studio Mixer.app',
    icon='assets/sib.icns',
    bundle_identifier='com.sib.studiomixer',
    version=VERSION,
    info_plist={
        'CFBundleName': 'SIB Studio Mixer',
        'CFBundleDisplayName': 'SIB Studio Mixer',
        'CFBundleShortVersionString': VERSION,
        'CFBundleVersion': VERSION,
        'LSMinimumSystemVersion': '11.0',
        'NSHighResolutionCapable': True,
        'LSApplicationCategoryType': 'public.app-category.music',
        # macOS asks "SIB Studio Mixer would like to access the microphone" with this text.
        # Without it, macOS silently hands the app silence (or closes it) when recording starts.
        'NSMicrophoneUsageDescription':
            'SIB Studio Mixer records your vocals and lets each artist hear themselves through their headphones.',
        'CFBundleDocumentTypes': [{
            'CFBundleTypeName': 'SIB Studio Mixer Project',
            'CFBundleTypeRole': 'Editor',
            'CFBundleTypeExtensions': ['sibproj'],
            'CFBundleTypeIconFile': 'sib.icns',
            'LSHandlerRank': 'Owner',
        }, {
            # Audition sessions open in SIB too (Alternate: Audition stays the default app for them)
            'CFBundleTypeName': 'Adobe Audition Session',
            'CFBundleTypeRole': 'Viewer',
            'CFBundleTypeExtensions': ['sesx'],
            'LSHandlerRank': 'Alternate',
        }],
    },
)
