"""macOS support, checked on any system: the Mac code paths are switched on by hand, and the build files
(spec, icon, build script) are checked for the things macOS needs."""
import os
import struct
import subprocess
import sys

import pytest

from sib_studio.core import paths

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def as_mac(monkeypatch, tmp_path):
    monkeypatch.setattr(paths, "IS_MAC", True)
    monkeypatch.setattr(paths, "IS_WIN", False)
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))      # expanduser on Windows reads this one
    return tmp_path


def test_mac_files_go_to_application_support(as_mac):
    support = os.path.join(str(as_mac), "Library", "Application Support")
    assert os.path.normpath(paths.roaming_base()) == os.path.normpath(support)
    assert os.path.normpath(paths.local_base()) == os.path.normpath(support)
    d = paths.app_dir("beats")
    assert os.path.isdir(d) and d.endswith(os.path.join("SIB Studio Mixer", "beats"))
    from sib_studio.core import beats, adlibs, presets
    for lib in (beats.library_dir(), adlibs.library_dir(), presets.user_preset_dir()):
        assert os.path.normpath(lib).startswith(os.path.normpath(support))


def test_appdata_variable_still_wins_on_a_mac(as_mac, monkeypatch, tmp_path):
    monkeypatch.setenv("APPDATA", str(tmp_path / "scratch"))
    assert paths.roaming_base() == str(tmp_path / "scratch")


def test_mac_plugin_folders_and_programs(as_mac):
    assert paths.system_vst3_dirs() == ["/Library/Audio/Plug-Ins/VST3"]
    assert paths.user_vst3_dir().replace("\\", "/").endswith("Library/Audio/Plug-Ins/VST3")
    from sib_studio.core import plugins
    dirs = [d.replace("\\", "/") for d in plugins.plugin_dirs({"dirs": []})]
    assert "/Library/Audio/Plug-Ins/VST3" in dirs
    c = paths.ffmpeg_candidates(ROOT)
    assert "/opt/homebrew/bin/ffmpeg" in c and "/usr/local/bin/ffmpeg" in c   # Finder apps don't get PATH
    assert not any(p.endswith(".exe") for p in c)
    assert "brew install ffmpeg" in paths.ffmpeg_install_hint()
    assert "Privacy & Security" in paths.mic_muted_hint()
    assert "Core Audio" in paths.low_latency_hint()
    assert paths.file_manager_name() == "Finder"


def test_open_path_uses_finder_on_a_mac(as_mac, monkeypatch):
    calls = []
    monkeypatch.setattr(paths.subprocess, "Popen", lambda args, **k: calls.append(args))
    assert paths.open_path("/Users/me/Music")
    paths.open_with("/Applications/Adobe Audition 2025/Adobe Audition 2025.app", "/tmp/song.sesx")
    assert calls[0][0] == "open" and calls[1][:2] == ["open", "-a"]


def test_theme_picks_mac_fonts():
    code = ("import sys; sys.platform = 'darwin'; from sib_studio.gui import theme; "
            "print(theme.FONT); print(theme.LEGEND); print(theme.MONO)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=ROOT,
                         env={**os.environ, "PYTHONPATH": ROOT}).stdout
    assert "AppleSystemUIFont" in out and "DIN Alternate" in out and "Menlo" in out
    assert "Segoe" not in out and "Bahnschrift" not in out


def test_windows_font_names_get_mac_stand_ins():
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QFont
    from sib_studio.gui import theme
    QApplication.instance() or QApplication([])
    theme.install_font_substitutes("darwin")
    try:
        subs = lambda fam: [s.lower() for s in QFont.substitutes(fam)]   # Qt keeps them lower-case
        assert subs("Bahnschrift")[0] == "din alternate"
        assert "helvetica neue" in subs("Segoe UI")
        assert subs("Consolas")[0] == "menlo"
    finally:
        for fam in theme.FONT_SUBSTITUTES["darwin"]:
            QFont.removeSubstitutions(fam)


def test_icons_draw_without_the_windows_icon_font(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QSize
    QApplication.instance() or QApplication([])
    from sib_studio.gui import glass
    monkeypatch.setattr(glass, "_ICON_FONT", "")          # what a Mac reports: no Segoe Fluent Icons
    for name in glass.G:
        assert name in glass.G_TEXT, f"no Mac stand-in for icon {name!r}"
        img = glass.glyph_icon(name, "#ffffff", 16).pixmap(QSize(16, 16)).toImage()
        lit = sum(img.pixelColor(x, y).alpha() > 40 for x in range(img.width()) for y in range(img.height()))
        assert lit >= 3, f"icon {name!r} came out blank"


def test_mac_build_files():
    spec = open(os.path.join(ROOT, "SIB Studio Mixer-mac.spec"), encoding="utf-8").read()
    for need in ("BUNDLE(", "NSMicrophoneUsageDescription", "sibproj", "assets/sib.icns", "upx=False"):
        assert need in spec
    d = open(os.path.join(ROOT, "assets", "sib.icns"), "rb").read()
    assert d[:4] == b"icns" and struct.unpack(">I", d[4:8])[0] == len(d)
    codes, i = {}, 8
    while i < len(d):
        n = struct.unpack(">I", d[i + 4:i + 8])[0]
        assert d[i + 8:i + 12] == b"\x89PNG"
        codes[d[i:i + 4].decode()] = d[i + 8:i + n]
        i += n
    assert {"ic10", "ic09", "ic07", "icp4"} <= set(codes)
    w, h = struct.unpack(">II", codes["ic10"][16:24])            # PNG header: width, height
    assert (w, h) == (1024, 1024)
    sh = open(os.path.join(ROOT, "build_mac.sh"), "rb").read()
    assert sh.startswith(b"#!/bin/bash") and b"\r\n" not in sh   # Windows line endings break bash
    assert b"codesign" in sh and b"hdiutil" in sh


def test_shortcut_words_use_mac_symbols(as_mac, monkeypatch):
    assert paths.keys("Undo with Ctrl+Z") == "Undo with ⌘Z"
    assert paths.keys("Save version (Ctrl+Alt+S), redo Ctrl+Shift+Z") == "Save version (⌥⌘S), redo ⇧⌘Z"
    monkeypatch.setattr(paths, "IS_MAC", False)
    assert paths.keys("Undo with Ctrl+Z") == "Undo with Ctrl+Z"      # Windows text is untouched
