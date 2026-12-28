"""The app-wide experience level (Beginner / Intermediate / Pro): saved in settings, with a signal panels
listen to so they can show more or fewer controls straight away."""
from __future__ import annotations

from PySide6.QtCore import QObject, Signal

from ..core.levels import LEVELS, LEVEL_TIPS, BEGINNER, INTERMEDIATE, PRO   # noqa: F401  (re-exported)
from .dialogs import settings


class _Notifier(QObject):
    changed = Signal(int)


notifier = _Notifier()


def level() -> int:
    try:
        v = int(settings().value("ui/level", BEGINNER))
    except (TypeError, ValueError):
        v = BEGINNER
    return v if 0 <= v < len(LEVELS) else BEGINNER


def set_level(v: int):
    v = int(v)
    if v == level():
        return
    settings().setValue("ui/level", v)
    notifier.changed.emit(v)


# ---------------------------------------------------------------------------------------- the main window
# Menu items and panels that only show from a given level up (by their text). Anything not listed shows to
# everyone. Pro (2) shows all of it.
MENU_LEVEL = {
    # Intermediate and up
    "Ripple delete (close the gap)": 1, "Trim to selection": 1, "Nudge left": 1, "Nudge right": 1,
    "Bounce track (print effects)": 1, "Move track up": 1, "Move track down": 1, "Duplicate track": 1,
    "Show breath markers": 1, "Metronome during playback too": 1,
    "Align to lead (tighten doubles / stacks)": 1, "Quantize phrases to the beat…": 1,
    "Reverse-reverb swell into selection": 1, "Remove throws in selection": 1,
    "Edit Reverb bus effect": 1, "Edit Delay bus effect": 1, "Match selected track's tone to reference…": 1,
    "Transpose beat…": 1, "Change beat tempo…": 1, "Analyzer (spectrum, loudness, masking)": 1,
    # Pro only
    "Export to Adobe &Audition…": 2, "Open last session in Audition": 2, "Preview master chain": 2,
    "Spectral repair… (Spectral tab)": 2, "Match master to reference track": 2,
    "Remove vocals from beat (center cancel)": 2,
}
MENU_TITLE_LEVEL = {"&Process": 1}                     # whole menus
PAGE_LEVEL = {"Spectral": 2, "Analyzer": 1, "Markers": 1}
TOOLBAR_LEVEL = {"master": 2, "ref": 1, "punch": 1, "snap": 1}


def menu_visible(text: str, lv: int) -> bool:
    return MENU_LEVEL.get(text, 0) <= lv


def page_visible(label: str, lv: int) -> bool:
    return PAGE_LEVEL.get(label, 0) <= lv


def toolbar_visible(key: str, lv: int) -> bool:
    return TOOLBAR_LEVEL.get(key, 0) <= lv


def apply_to_menus(menubar, lv: int):
    """Hide menu items (and whole menus) above this level. Hidden items' shortcuts are off too."""
    for top in menubar.actions():
        m = top.menu()
        if m is None:
            continue
        top.setVisible(MENU_TITLE_LEVEL.get(top.text(), 0) <= lv)
        _walk(m, lv)


def _walk(menu, lv):
    for a in menu.actions():
        if a.menu() is not None:
            _walk(a.menu(), lv)
        elif not a.isSeparator() and a.text() in MENU_LEVEL:
            a.setVisible(menu_visible(a.text(), lv))
