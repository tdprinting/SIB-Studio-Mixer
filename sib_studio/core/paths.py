"""Where SIB keeps its files on each operating system, and small helpers that differ per system.

            settings, libraries, presets          big downloads (instruments, web store data)
Windows     %APPDATA%                             %LOCALAPPDATA%
macOS       ~/Library/Application Support         ~/Library/Application Support (not Caches: macOS may purge those)
Linux       $XDG_DATA_HOME or ~/.local/share      same

An APPDATA / LOCALAPPDATA environment variable always wins, on every system, so tests (and power users)
can point SIB at a scratch folder.
"""
from __future__ import annotations

import glob
import os
import subprocess
import sys

IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"


def _platform_base() -> str:
    if IS_MAC:
        return os.path.expanduser("~/Library/Application Support")
    if IS_WIN:
        return os.path.expanduser("~")
    return os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")


def roaming_base() -> str:
    """Folder that holds 'SIB Studio Mixer/' for settings, beats, ad-libs, presets."""
    return os.environ.get("APPDATA") or _platform_base()


def local_base() -> str:
    """Folder that holds 'SIB Studio Mixer/' for big downloads (instruments, web data)."""
    return os.environ.get("LOCALAPPDATA") or _platform_base()


def app_dir(*parts: str, local: bool = False, make: bool = True) -> str:
    d = os.path.join(local_base() if local else roaming_base(), "SIB Studio Mixer", *parts)
    if make:
        os.makedirs(d, exist_ok=True)
    return d


# ------------------------------------------------------------------ plugins
def system_vst3_dirs() -> list[str]:
    if IS_MAC:
        return ["/Library/Audio/Plug-Ins/VST3"]
    if IS_WIN:
        return [os.path.join(os.environ.get("COMMONPROGRAMFILES", r"C:\Program Files\Common Files"), "VST3")]
    return ["/usr/lib/vst3", "/usr/local/lib/vst3"]


def user_vst3_dir() -> str:
    """The per-user VST3 folder (no admin rights needed to install there)."""
    if IS_MAC:
        return os.path.expanduser("~/Library/Audio/Plug-Ins/VST3")
    if IS_WIN:
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
        return os.path.join(base, "Programs", "Common", "VST3")
    return os.path.expanduser("~/.vst3")


# ------------------------------------------------------------------ external programs
def ffmpeg_candidates(here: str) -> list[str]:
    """Places to look for FFmpeg besides PATH. Apps opened from the Mac Finder don't see the shell's PATH,
    so Homebrew's folders are listed by hand."""
    exe = "ffmpeg.exe" if IS_WIN else "ffmpeg"
    c = [os.path.join(here, "..", "..", "ffmpeg", exe), os.path.join(here, "..", "..", exe)]
    if getattr(sys, "frozen", False):          # next to the app: SIB/ffmpeg.exe or SIB.app/Contents/MacOS/ffmpeg
        c += [os.path.join(os.path.dirname(sys.executable), exe),
              os.path.join(getattr(sys, "_MEIPASS", ""), exe)]
    if not IS_WIN:
        c += ["/opt/homebrew/bin/ffmpeg", "/usr/local/bin/ffmpeg", "/opt/local/bin/ffmpeg", "/usr/bin/ffmpeg"]
    return c


def ffmpeg_install_hint() -> str:
    if IS_MAC:
        return "Install it (brew install ffmpeg) or convert the file to WAV."
    if IS_WIN:
        return "Install it (winget install ffmpeg) or convert the file to WAV."
    return "Install it with your package manager (for example: sudo apt install ffmpeg) or convert the file to WAV."


def find_audition() -> str | None:
    if IS_MAC:
        pats = ["/Applications/Adobe Audition*/Adobe Audition*.app"]
    elif IS_WIN:
        pats = [r"C:\Program Files\Adobe\Adobe Audition*\Adobe Audition.exe",
                r"C:\Program Files (x86)\Adobe\Adobe Audition*\Adobe Audition.exe",
                r"C:\Program Files\Adobe\Adobe Audition*\Audition.exe"]
    else:
        return None
    hits = []
    for p in pats:
        hits += glob.glob(p)
    return sorted(hits)[-1] if hits else None


def open_with(app: str, path: str) -> None:
    """Open a file in a specific program (a Mac .app bundle or a Windows .exe)."""
    if IS_MAC:
        subprocess.Popen(["open", "-a", app, path])
    else:
        subprocess.Popen([app, path])


def open_path(path: str) -> bool:
    """Show a file or folder the way the system does (Explorer, Finder, or the Linux file manager)."""
    path = os.path.abspath(path)
    try:
        if IS_WIN:
            os.startfile(path)  # type: ignore[attr-defined]
        elif IS_MAC:
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
        return True
    except Exception:
        return False


# ------------------------------------------------------------------ wording
def mic_muted_hint() -> str:
    if IS_MAC:
        return ("the mic may be muted, or SIB isn't allowed to use it (System Settings > Privacy & Security > "
                "Microphone, and System Settings > Sound > Input)")
    if IS_WIN:
        return "the mic may be muted (mute key, or Windows Settings > System > Sound > Input volume)"
    return "the mic may be muted (check your sound settings' input volume)"


def low_latency_hint() -> str:
    if IS_MAC:
        return "Tip: Core Audio is already low-latency on a Mac; pick your interface or headset directly."
    return "Tip: pick a device marked [Windows WASAPI] or [ASIO] for the lowest latency."


def keys(text: str) -> str:
    """Shortcut names in help text: 'Ctrl+Shift+Z' stays on Windows, becomes '⇧⌘Z' on a Mac (the shortcuts
    themselves already map Ctrl to Cmd automatically; this fixes the words that describe them)."""
    if not IS_MAC or "Ctrl+" not in text:
        return text
    for a, b in (("Ctrl+Alt+Shift+", "⌥⇧⌘"), ("Ctrl+Shift+Alt+", "⌥⇧⌘"), ("Ctrl+Shift+", "⇧⌘"),
                 ("Ctrl+Alt+", "⌥⌘"), ("Ctrl+", "⌘")):
        text = text.replace(a, b)
    return text


def file_manager_name() -> str:
    return "Finder" if IS_MAC else "Explorer" if IS_WIN else "file manager"
