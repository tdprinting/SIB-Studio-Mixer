# -*- mode: python ; coding: utf-8 -*-
from PyInstaller.utils.hooks import collect_submodules
from PyInstaller.utils.hooks import collect_all

datas = [('assets', 'assets'), ('sib_studio/data', 'sib_studio/data')]
binaries = []
hiddenimports = []
hiddenimports += collect_submodules('scipy.signal')
hiddenimports += collect_submodules('scipy.ndimage')
tmp_ret = collect_all('_soundfile_data')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
tmp_ret = collect_all('_sounddevice_data')
datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
# every SIB module (many panels are imported inside functions)
hiddenimports += collect_submodules('sib_studio')
# Beat Maker: VST3 host (Surge XT / Dexed / your plugins) and the SoundFont player
for pkg in ('pedalboard', 'tinysoundfont'):
    try:
        tmp_ret = collect_all(pkg)
        datas += tmp_ret[0]; binaries += tmp_ret[1]; hiddenimports += tmp_ret[2]
    except Exception:
        pass
hiddenimports += ['pedalboard_native', 'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtMultimedia']
# ship the MuseScore General SoundFont (MIT) so the Beat Maker has real instruments on any PC
import os
_sf = os.path.join(os.environ.get('LOCALAPPDATA', ''), 'SIB Studio Mixer', 'Instruments', 'MuseScore_General.sf3')
if os.path.isfile(_sf):
    datas += [(_sf, 'instruments'), ('assets/licenses/MuseScore_General-License.md', 'instruments')]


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
# Qt links to the Windows ICU shims. A toolchain on PATH can supply an
# incompatible ICU with the same names, which would override the system DLLs.
windows_icu = {"icu.dll", "icuin.dll", "icuuc.dll"}
a.binaries = [entry for entry in a.binaries if os.path.basename(entry[0]).lower() not in windows_icu]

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
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['assets/sib.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=['QtWebEngineProcess.exe', 'Qt6WebEngineCore.dll', 'Qt6Pdf.dll'],  # UPX breaks the web engine
    name='SIB Studio Mixer',
)
