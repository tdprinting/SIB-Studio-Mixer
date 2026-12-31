"""Workspace themes, color palettes, typography, and stylesheets for SIB Studio.

Built-in themes:
  * "booth"       — Shadows in the Booth: red and blue lights, drifting smoke and vinyl
  * "glass"       — Frosted Glass Studio: translucent aurora panels, specular top highlights, luminous accents
  * "simplistic"  — Simplistic Minimal: flat matte charcoal, crisp hairlines, calm distraction-free contrast
  * "detailed"    — Detailed Console: brushed gunmetal hardware, beveled metallic keys, warm amber studio meters
"""
from __future__ import annotations

import os as _os
import sys as _sys

# ------------------------------------------------------------------ theme catalog
THEME_ORDER = ["booth", "glass", "simplistic", "detailed"]

THEMES = {
    "booth": {
        "name": "Shadows in the Booth",
        "subtitle": "Red & blue lights, drifting smoke and vinyl",
        "LIME": "#83baff",
        "INK": "#090b12",
        "PRIMARY_TEXT": "#ffffff",
        "RED": "#ff5261",
        "BLUE": "#639eff",
        "AMBER": "#ffcf91",
        "TEAL": "#66d9e8",
        "BG": "#07080b",
        "PANEL": "#13151c",
        "PANEL2": "#1d202a",
        "POPUP": "#12151e",
        "LINE": "#2c303c",
        "LINE_HI": "#49536b",
        "TEXT": "#f6f8ff",
        "MUTED": "#b4bdd0",
        "DIM": "#8992a7",
        "GRID": "#262937",
        "SCREEN": "#0a0d14",
        "LANE_A": "#0f1119",
        "LANE_B": "#141722",
        "LANE_CUR": "#1a2946",
        "GRID_BAR": "#37405a",
        "GRID_BEAT": "#222939",
        "LANE_LINE": "#2c3242",
        "GLASS": "rgba(16, 19, 29, 172)",
        "GLASS_HI": "rgba(57, 78, 117, 160)",
        "GLASS_BORDER": "rgba(181, 201, 250, 42)",
        "GLASS_EDGE": "rgba(202, 224, 255, 66)",
        "SEL": "rgba(37, 109, 248, 70)",
        "SEL_LINE": "rgba(82, 151, 255, 194)",
        "CARD_BG": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(22, 24, 35, 176), stop:1 rgba(11, 12, 18, 150))",
        "BTN_BG": "rgba(33, 37, 49, 220)",
        "BTN_HOVER": "rgba(48, 60, 86, 235)",
        "BTN_PRESS": "#111522",
        "PRI_BG": "qlineargradient(x1:0, y1:0, x2:1, y2:0.3, stop:0 #c91c39, stop:0.36 #921f3a, stop:0.62 #263b85, stop:1 #0a60d4)",
        "PRI_HOVER": "qlineargradient(x1:0, y1:0, x2:1, y2:0.3, stop:0 #df2340, stop:0.45 #882453, stop:1 #1269db)",
        "PRI_PRESS": "qlineargradient(x1:0, y1:0, x2:1, y2:0.3, stop:0 #95172e, stop:1 #0d46a2)",
        "CARD_RAD": 13,
        "BTN_RAD": 8,
        "GLOW_STRENGTH": .68,
        "SHADOW_COLOR": "#317aff",
    },
    "glass": {
        "name": "Glass",
        "subtitle": "Frosted translucent panels, aurora backdrop & luminous glows",
        "LIME": "#5ef2d6",          # luminous aqua-mint primary accent
        "INK": "#06161b",
        "RED": "#ff5e82",
        "BLUE": "#7da6ff",
        "AMBER": "#ffd178",
        "TEAL": "#4de8c2",
        "BG": "#0b0e1a",
        "PANEL": "#151a2e",
        "PANEL2": "#1f2642",
        "POPUP": "#181e36",
        "LINE": "#2d375c",
        "LINE_HI": "#4c5c94",
        "TEXT": "#f2f6ff",
        "MUTED": "#9fb0d6",
        "DIM": "#6d7da3",
        "GRID": "#232b4a",
        "SCREEN": "#0d1122",
        "LANE_A": "#101529",
        "LANE_B": "#141a31",
        "LANE_CUR": "#1e274a",
        "GRID_BAR": "#354270",
        "GRID_BEAT": "#232d52",
        "LANE_LINE": "#2a355c",
        "GLASS": "rgba(24, 31, 56, 185)",
        "GLASS_HI": "rgba(56, 72, 122, 170)",
        "GLASS_BORDER": "rgba(130, 165, 255, 58)",
        "GLASS_EDGE": "rgba(215, 232, 255, 88)",
        "SEL": "rgba(125, 166, 255, 58)",
        "SEL_LINE": "rgba(125, 166, 255, 200)",
        "CARD_BG": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(36, 45, 78, 205), stop:1 rgba(18, 23, 44, 195))",
        "BTN_BG": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(52, 65, 108, 210), stop:1 rgba(30, 38, 68, 210))",
        "BTN_HOVER": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 rgba(76, 94, 152, 230), stop:1 rgba(44, 56, 98, 225))",
        "BTN_PRESS": "rgba(16, 22, 42, 235)",
        "PRI_BG": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #69ffe2, stop:0.55 #4de8c2, stop:1 #5aa6ff)",
        "PRI_HOVER": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #90ffeb, stop:0.55 #6ff5d4, stop:1 #82beff)",
        "PRI_PRESS": "qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #37c7aa, stop:1 #3b82d6)",
        "CARD_RAD": 14,
        "BTN_RAD": 9,
        "GLOW_STRENGTH": 1.0,
        "SHADOW_COLOR": "#6ea8ff",
    },
    "simplistic": {
        "name": "Simplistic",
        "subtitle": "Ultra-clean flat charcoal, crisp hairlines & zero clutter",
        "LIME": "#e4f27c",
        "INK": "#14160e",
        "RED": "#f06575",
        "BLUE": "#7f9cf5",
        "AMBER": "#e5be73",
        "TEAL": "#68d3ad",
        "BG": "#121316",
        "PANEL": "#191a1f",
        "PANEL2": "#22242b",
        "POPUP": "#1d1f25",
        "LINE": "#2b2d36",
        "LINE_HI": "#3c3f4c",
        "TEXT": "#efefef",
        "MUTED": "#9a9da8",
        "DIM": "#6d707a",
        "GRID": "#24262e",
        "SCREEN": "#101114",
        "LANE_A": "#15161a",
        "LANE_B": "#181a1f",
        "LANE_CUR": "#222530",
        "GRID_BAR": "#313440",
        "GRID_BEAT": "#23252d",
        "LANE_LINE": "#282a33",
        "GLASS": "#191a1f",
        "GLASS_HI": "#2a2c35",
        "GLASS_BORDER": "#2b2d36",
        "GLASS_EDGE": "#3c3f4c",
        "SEL": "rgba(127, 156, 245, 38)",
        "SEL_LINE": "rgba(127, 156, 245, 165)",
        "CARD_BG": "#191a1f",
        "BTN_BG": "#22242b",
        "BTN_HOVER": "#2c2f38",
        "BTN_PRESS": "#14151a",
        "PRI_BG": "#e4f27c",
        "PRI_HOVER": "#eef99b",
        "PRI_PRESS": "#c9d862",
        "CARD_RAD": 7,
        "BTN_RAD": 5,
        "GLOW_STRENGTH": 0.25,
        "SHADOW_COLOR": "#7f9cf5",
    },
    "detailed": {
        "name": "Detailed",
        "subtitle": "Hardware analog studio console, beveled metal & warm amber meters",
        "LIME": "#f4b942",          # warm brushed gold / studio amber primary
        "INK": "#1a1204",
        "RED": "#ff5449",
        "BLUE": "#4fa8ff",
        "AMBER": "#ffbd4a",
        "TEAL": "#43d9a8",
        "BG": "#131211",
        "PANEL": "#1e1c1a",
        "PANEL2": "#2b2824",
        "POPUP": "#24211d",
        "LINE": "#3a352f",
        "LINE_HI": "#595147",
        "TEXT": "#f5efe6",
        "MUTED": "#b5ab9e",
        "DIM": "#80776b",
        "GRID": "#2d2924",
        "SCREEN": "#0d0c0a",
        "LANE_A": "#171513",
        "LANE_B": "#1c1a17",
        "LANE_CUR": "#2b261f",
        "GRID_BAR": "#453e35",
        "GRID_BEAT": "#2d2822",
        "LANE_LINE": "#36312b",
        "GLASS": "#24211d",
        "GLASS_HI": "#3b362f",
        "GLASS_BORDER": "#474139",
        "GLASS_EDGE": "#6e6457",
        "SEL": "rgba(244, 185, 66, 46)",
        "SEL_LINE": "rgba(244, 185, 66, 195)",
        "CARD_BG": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #262320, stop:0.06 #1f1d1a, stop:0.94 #191715, stop:1 #141210)",
        "BTN_BG": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #3d3832, stop:0.15 #302c27, stop:0.85 #24211d, stop:1 #1b1916)",
        "BTN_HOVER": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #4d473e, stop:0.15 #3d3831, stop:0.85 #2e2a25, stop:1 #221f1c)",
        "BTN_PRESS": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #141210, stop:1 #24211d)",
        "PRI_BG": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffd573, stop:0.5 #f4b942, stop:1 #cf8f1e)",
        "PRI_HOVER": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #ffe299, stop:0.5 #ffca5c, stop:1 #e0a028)",
        "PRI_PRESS": "qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #bd7e15, stop:1 #d99923)",
        "CARD_RAD": 9,
        "BTN_RAD": 6,
        "GLOW_STRENGTH": 0.72,
        "SHADOW_COLOR": "#f4b942",
    },
}

DEFAULT_THEME = "booth"
_CURRENT_THEME = DEFAULT_THEME

# Module-level colour tokens (kept live-updated when theme changes for every widget that reads `theme.X`)
LIME = THEMES[DEFAULT_THEME]["LIME"]
INK = THEMES[DEFAULT_THEME]["INK"]
RED = THEMES[DEFAULT_THEME]["RED"]
BLUE = THEMES[DEFAULT_THEME]["BLUE"]
AMBER = THEMES[DEFAULT_THEME]["AMBER"]
TEAL = THEMES[DEFAULT_THEME]["TEAL"]

BG = THEMES[DEFAULT_THEME]["BG"]
PANEL = THEMES[DEFAULT_THEME]["PANEL"]
PANEL2 = THEMES[DEFAULT_THEME]["PANEL2"]
POPUP = THEMES[DEFAULT_THEME]["POPUP"]
LINE = THEMES[DEFAULT_THEME]["LINE"]
LINE_HI = THEMES[DEFAULT_THEME]["LINE_HI"]
TEXT = THEMES[DEFAULT_THEME]["TEXT"]
MUTED = THEMES[DEFAULT_THEME]["MUTED"]
DIM = THEMES[DEFAULT_THEME]["DIM"]
ACCENT = BLUE
GRID = THEMES[DEFAULT_THEME]["GRID"]
SCREEN = THEMES[DEFAULT_THEME]["SCREEN"]

LANE_A = THEMES[DEFAULT_THEME]["LANE_A"]
LANE_B = THEMES[DEFAULT_THEME]["LANE_B"]
LANE_CUR = THEMES[DEFAULT_THEME]["LANE_CUR"]
GRID_BAR = THEMES[DEFAULT_THEME]["GRID_BAR"]
GRID_BEAT = THEMES[DEFAULT_THEME]["GRID_BEAT"]
LANE_LINE = THEMES[DEFAULT_THEME]["LANE_LINE"]

GLASS = THEMES[DEFAULT_THEME]["GLASS"]
GLASS_HI = THEMES[DEFAULT_THEME]["GLASS_HI"]
GLASS_BORDER = THEMES[DEFAULT_THEME]["GLASS_BORDER"]
GLASS_EDGE = THEMES[DEFAULT_THEME]["GLASS_EDGE"]
WELL = SCREEN

if _sys.platform == "darwin":
    FONT = "'.AppleSystemUIFont', 'Helvetica Neue', sans-serif"
    LEGEND = "'DIN Alternate', 'Avenir Next Condensed', 'Helvetica Neue', sans-serif"
    MONO = "Menlo, Monaco, monospace"
elif _sys.platform == "win32":
    FONT = "'Segoe UI Variable Text', 'Segoe UI', sans-serif"
    LEGEND = "'Bahnschrift', 'Segoe UI', sans-serif"
    MONO = "'Cascadia Mono', Consolas, monospace"
else:
    FONT = "'Noto Sans', 'DejaVu Sans', sans-serif"
    LEGEND = "'Barlow Semi Condensed', 'DejaVu Sans Condensed', 'Noto Sans', sans-serif"
    MONO = "'DejaVu Sans Mono', monospace"

FONT_SUBSTITUTES = {
    "darwin": {"Segoe UI": ["Helvetica Neue", "Helvetica"],
               "Segoe UI Variable Text": ["Helvetica Neue", "Helvetica"],
               "Bahnschrift": ["DIN Alternate", "Avenir Next Condensed", "Helvetica Neue"],
               "Consolas": ["Menlo", "Monaco"], "Cascadia Mono": ["Menlo", "Monaco"]},
    "linux": {"Segoe UI": ["Noto Sans", "DejaVu Sans"], "Segoe UI Variable Text": ["Noto Sans", "DejaVu Sans"],
              "Bahnschrift": ["Barlow Semi Condensed", "DejaVu Sans Condensed", "Noto Sans"],
              "Consolas": ["DejaVu Sans Mono"], "Cascadia Mono": ["DejaVu Sans Mono"]},
}


def install_font_substitutes(platform: str | None = None):
    """Register stand-ins for the Windows fonts (no-op on Windows). Call once the QApplication exists."""
    from PySide6.QtGui import QFont
    plat = platform or _sys.platform
    for fam, subs in FONT_SUBSTITUTES.get("linux" if plat.startswith("linux") else plat, {}).items():
        QFont.insertSubstitutions(fam, subs)


_UI = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", "..", "assets", "ui")).replace("\\", "/")
BOOTH = _os.path.join(_os.path.dirname(_UI), "brand", "booth").replace("\\", "/")
CHECK_IMG = f"{_UI}/check.png"
DOT_IMG = f"{_UI}/dot.png"
UP_IMG = f"{_UI}/arrow_up.png"
DOWN_IMG = f"{_UI}/arrow_down.png"


def current_theme() -> str:
    return _CURRENT_THEME


def theme_spec(name: str | None = None) -> dict:
    key = (name or _CURRENT_THEME or DEFAULT_THEME).lower()
    return THEMES.get(key, THEMES[DEFAULT_THEME])


def primary_text():
    return theme_spec().get("PRIMARY_TEXT", INK)


def saved_theme() -> str:
    try:
        from .dialogs import settings
        v = str(settings().value("ui/theme", DEFAULT_THEME) or DEFAULT_THEME).lower()
        return v if v in THEMES else DEFAULT_THEME
    except Exception:
        return DEFAULT_THEME


def save_theme(name: str):
    if name not in THEMES:
        return
    try:
        from .dialogs import settings
        settings().setValue("ui/theme", name)
    except Exception:
        pass


def _sync_globals(name: str):
    global _CURRENT_THEME, LIME, INK, RED, BLUE, AMBER, TEAL
    global BG, PANEL, PANEL2, POPUP, LINE, LINE_HI, TEXT, MUTED, DIM, ACCENT, GRID, SCREEN
    global LANE_A, LANE_B, LANE_CUR, GRID_BAR, GRID_BEAT, LANE_LINE
    global GLASS, GLASS_HI, GLASS_BORDER, GLASS_EDGE, WELL, STYLESHEET

    key = name if name in THEMES else DEFAULT_THEME
    _CURRENT_THEME = key
    t = THEMES[key]
    LIME, INK, RED, BLUE, AMBER, TEAL = t["LIME"], t["INK"], t["RED"], t["BLUE"], t["AMBER"], t["TEAL"]
    BG, PANEL, PANEL2, POPUP = t["BG"], t["PANEL"], t["PANEL2"], t["POPUP"]
    LINE, LINE_HI, TEXT, MUTED, DIM = t["LINE"], t["LINE_HI"], t["TEXT"], t["MUTED"], t["DIM"]
    ACCENT, GRID, SCREEN = BLUE, t["GRID"], t["SCREEN"]
    LANE_A, LANE_B, LANE_CUR = t["LANE_A"], t["LANE_B"], t["LANE_CUR"]
    GRID_BAR, GRID_BEAT, LANE_LINE = t["GRID_BAR"], t["GRID_BEAT"], t["LANE_LINE"]
    GLASS, GLASS_HI, GLASS_BORDER, GLASS_EDGE = t["GLASS"], t["GLASS_HI"], t["GLASS_BORDER"], t["GLASS_EDGE"]
    WELL = SCREEN
    STYLESHEET = build_stylesheet(key)


def build_stylesheet(name: str | None = None) -> str:
    key = (name or _CURRENT_THEME or DEFAULT_THEME).lower()
    t = THEMES.get(key, THEMES[DEFAULT_THEME])
    cr = t["CARD_RAD"]
    br = t["BTN_RAD"]

    if key == "detailed":
        cap_h = ("qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #9a948a, stop:0.35 #f0ede6, stop:0.46 #1e1c1a, "
                 "stop:0.54 #1e1c1a, stop:0.65 #f0ede6, stop:1 #8d877d)")
        cap_v = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #9a948a, stop:0.35 #f0ede6, stop:0.46 #1e1c1a, "
                 "stop:0.54 #1e1c1a, stop:0.65 #f0ede6, stop:1 #8d877d)")
        card_top_border = t["GLASS_EDGE"]
        btn_top_border = "#6e6559"
        btn_bot_border = "#0e0d0b"
        stage_hl = f"border: 1px solid {t['LIME']}; background: rgba(244, 185, 66, 36);"
    elif key == "booth":
        cap_h = cap_v = "#deeaff"
        card_top_border = t["GLASS_EDGE"]
        btn_top_border = "rgba(212, 226, 255, 65)"
        btn_bot_border = "rgba(174, 196, 235, 26)"
        stage_hl = f"border: 1px solid {t['SEL_LINE']}; background: {t['SEL']};"
    elif key == "glass":
        cap_h = ("qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #69ffe2, stop:0.5 #d7f7ff, stop:1 #7da6ff)")
        cap_v = ("qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 #69ffe2, stop:0.5 #d7f7ff, stop:1 #7da6ff)")
        card_top_border = t["GLASS_EDGE"]
        btn_top_border = "rgba(210, 232, 255, 95)"
        btn_bot_border = "rgba(32, 44, 82, 180)"
        stage_hl = f"border: 1px solid rgba(94, 242, 214, 155); background: rgba(94, 242, 214, 34);"
    else:  # simplistic
        cap_h = t["TEXT"]
        cap_v = t["TEXT"]
        card_top_border = t["LINE"]
        btn_top_border = t["LINE_HI"]
        btn_bot_border = t["LINE_HI"]
        stage_hl = f"border: 1px solid #4e5638; background: #262b1f;"

    return f"""
* {{ color: {t['TEXT']}; font-family: {FONT}; font-size: 10pt; }}
QWidget {{ background: transparent; }}
QMainWindow::separator {{ background: transparent; width: 6px; height: 6px; }}
QMainWindow::separator:hover {{ background: {t['SEL']}; }}
QDialog, QMessageBox, QProgressDialog, QInputDialog, QFileDialog {{ background: {t['POPUP']}; }}
QScrollArea#beatMakerScroll, QWidget#beatMakerViewport {{ background: {t['BG']}; border: none; }}
QLabel#tracksCorner {{ background: {t['PANEL']}; border-top-left-radius: 3px; color: {t['DIM']}; font-family: {LEGEND}; font-size: 8pt; font-weight: 700; }}
QToolTip {{ background: {t['POPUP']}; color: {t['TEXT']}; border: 1px solid {t['GLASS_EDGE']}; border-radius: {br}px; padding: 6px 9px; }}

/* ---- menus ---- */
QMenuBar {{ background: transparent; padding: 3px 6px 0 6px; }}
QMenuBar::item {{ background: transparent; padding: 4px 10px; border-radius: {br}px; color: {t['MUTED']}; }}
QMenuBar::item:selected {{ background: {t['GLASS_HI']}; color: {t['TEXT']}; }}
QMenuBar::item:pressed {{ background: {t['SEL']}; }}
QMenu {{ background: {t['POPUP']}; border: 1px solid {t['GLASS_EDGE']}; border-radius: {cr - 2}px; padding: 5px; }}
QMenu::item {{ padding: 6px 28px 6px 14px; border-radius: {max(3, br - 2)}px; background: transparent;
    border-left: 2px solid transparent; }}
QMenu::item:selected {{ background: {t['SEL']}; border-left-color: {t['LIME']}; color: white; }}
QMenu::item:disabled {{ color: {t['DIM']}; }}
QMenu::separator {{ height: 1px; background: {t['LINE']}; margin: 4px 8px; }}
QMenu::indicator {{ width: 13px; height: 13px; left: 6px; }}

/* ---- toolbars & segments ---- */
QToolBar {{ background: transparent; border: none; spacing: 6px; padding: 4px 8px; }}
QToolBar::separator {{ width: 1px; background: {t['LINE']}; margin: 8px 4px; }}
QFrame#segment {{ background: {t['CARD_BG']}; border: 1px solid {t['GLASS_BORDER']};
    border-top-color: {card_top_border}; border-radius: {cr - 2}px; }}
QFrame#segment QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: {max(4, br - 1)}px;
    padding: 4px 9px; font-family: {LEGEND}; }}
QFrame#segment QToolButton:hover {{ background: {t['GLASS_HI']}; border-color: {t['GLASS_BORDER']}; }}
QFrame#segment QToolButton:pressed {{ background: {t['BTN_PRESS']}; }}
QFrame#segment QToolButton:checked {{ background: {t['SEL']}; border-color: {t['SEL_LINE']}; color: white; }}
QFrame#segment QComboBox {{ background: {t['SCREEN']}; border-color: transparent; }}

/* ---- transport LCD ---- */
QFrame#lcd {{ background: {t['SCREEN']}; border: 1px solid {t['LINE']}; border-top-color: #050507;
    border-bottom-color: {t['GLASS_EDGE']}; border-radius: {cr - 2}px; }}
QFrame#lcd[mode="play"] {{ border-color: {t['AMBER']}; }}
QFrame#lcd[mode="rec"] {{ border-color: {t['RED']}; background: #1d090d; }}
QLabel#lcdTime {{ font-family: {MONO}; font-size: 17pt; font-weight: 700; color: {t['AMBER']}; }}
QFrame#lcd[mode="rec"] QLabel#lcdTime {{ color: {t['RED']}; }}
QLabel#lcdBar {{ font-family: {MONO}; font-size: 10pt; color: {t['MUTED']}; }}
QLabel#keyChip {{ color: {t['AMBER']}; font-family: {LEGEND}; font-weight: 600; background: {t['SCREEN']};
    border: 1px solid {t['LINE_HI']}; border-radius: {max(4, br - 2)}px; padding: 3px 9px; }}
QLabel#meterLbl {{ color: {t['DIM']}; font-family: {LEGEND}; font-size: 8pt; font-weight: 600; }}

/* ---- buttons ---- */
QPushButton, QToolButton {{ background: {t['BTN_BG']}; border: 1px solid {t['GLASS_BORDER']};
    border-top-color: {btn_top_border}; border-bottom-color: {btn_bot_border};
    border-radius: {br}px; padding: 5px 11px; font-weight: 500; }}
QPushButton:hover, QToolButton:hover {{ background: {t['BTN_HOVER']}; border-color: {t['GLASS_EDGE']}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {t['BTN_PRESS']}; border-color: {t['LINE']}; padding-top: 6px; padding-bottom: 4px; }}
QPushButton:focus, QToolButton:focus {{ border-color: {t['BLUE']}; }}
QPushButton:checked, QToolButton:checked {{ background: {t['SEL']}; border-color: {t['SEL_LINE']}; color: white; }}
QPushButton:disabled, QToolButton:disabled {{ color: {t['DIM']}; background: {t['PANEL']}; border-color: {t['LINE']}; }}

QPushButton#primary, QToolButton#primary {{ color: {t.get('PRIMARY_TEXT', t['INK'])}; font-weight: 700; background: {t['PRI_BG']};
    border: 1px solid {t['GLASS_EDGE'] if key == 'booth' else t['LIME']}; }}
QPushButton#primary:hover, QToolButton#primary:hover {{ background: {t['PRI_HOVER']}; border-color: white; }}
QPushButton#primary:pressed, QToolButton#primary:pressed {{ background: {t['PRI_PRESS']}; }}
QPushButton#primary:focus, QToolButton#primary:focus {{ border-color: white; }}
QPushButton#primary:disabled, QToolButton#primary:disabled {{ background: {t['PANEL2']}; color: {t['DIM']}; border-color: {t['LINE']}; }}

QToolButton#export {{ font-weight: 600; color: white; background: #3a1815; border-color: rgba(255, 94, 130, 155); }}
QToolButton#export:hover {{ background: #5a1f1a; border-color: {t['RED']}; }}
QPushButton#danger, QToolButton#rec:checked, QFrame#segment QToolButton#rec:checked {{
    color: #210a10; background: {t['RED']}; border-color: #ffa1b0; }}
QFrame#segment QToolButton#rec {{ color: {t['RED']}; font-weight: 700; padding: 5px 13px; }}
QToolButton#play[playing="true"] {{ background: {t['SEL']}; border-color: {t['SEL_LINE']}; }}
QToolButton#tiny {{ padding: 0px; border-radius: 3px; }}
QToolButton::menu-indicator {{ image: none; width: 0px; }}
QPushButton#link, QPushButton#linkBtn {{ background: transparent; border: none; color: {t['BLUE']}; text-align: left;
    padding: 3px 2px; font-family: {FONT}; }}
QPushButton#link:hover, QPushButton#linkBtn:hover {{ color: white; text-decoration: underline; }}
QPushButton#themeBtn {{ background: {t['BTN_BG']}; border: 1px solid {t['GLASS_BORDER']};
    border-top-color: {btn_top_border}; border-radius: {br}px; padding: 4px 10px;
    font-family: {LEGEND}; font-weight: 600; color: {t['TEXT']}; }}
QPushButton#themeBtn:hover {{ background: {t['BTN_HOVER']}; border-color: {t['LIME']}; }}

/* ---- inputs: recessed wells ---- */
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QTextEdit, QListWidget, QTreeWidget,
QTableWidget, QListView, QTreeView {{ background: {t['SCREEN']}; border: 1px solid {t['LINE']}; border-top-color: #050507;
    border-bottom-color: {t['LINE_HI']}; border-radius: {max(4, br - 2)}px; padding: 4px 6px;
    selection-background-color: {t['SEL_LINE']}; selection-color: white; }}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus, QTextEdit:focus {{
    border-color: {t['SEL_LINE']}; }}
QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: {t['GLASS_EDGE']}; }}
QComboBox QAbstractItemView {{ background: {t['POPUP']}; border: 1px solid {t['GLASS_EDGE']}; border-radius: {br}px; padding: 3px;
    outline: none; }}
QAbstractItemView::item {{ padding: 4px 6px; border-radius: 3px; }}
QAbstractItemView::item:hover {{ background: rgba(255, 255, 255, 14); }}
QAbstractItemView::item:selected {{ background: {t['SEL']}; color: white; }}
QHeaderView::section {{ background: {t['PANEL']}; border: none; border-bottom: 1px solid {t['LINE']}; padding: 5px 6px;
    color: {t['MUTED']}; font-family: {LEGEND}; }}
QAbstractSpinBox {{ padding-right: 16px; }}
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {{ subcontrol-origin: border; width: 15px;
    background: {t['PANEL2']}; border: none; border-left: 1px solid {t['LINE']}; }}
QAbstractSpinBox::up-button {{ subcontrol-position: top right; border-top-right-radius: 3px; }}
QAbstractSpinBox::down-button {{ subcontrol-position: bottom right; border-bottom-right-radius: 3px;
    border-top: 1px solid {t['LINE']}; }}
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover {{ background: {t['GLASS_HI']}; }}
QAbstractSpinBox::up-arrow {{ image: url({UP_IMG}); width: 9px; height: 6px; }}
QAbstractSpinBox::down-arrow {{ image: url({DOWN_IMG}); width: 9px; height: 6px; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox::down-arrow {{ image: url({DOWN_IMG}); width: 9px; height: 6px; }}

QDoubleSpinBox#valueBox, QSpinBox#valueBox {{ color: {t['AMBER']}; font-family: {MONO}; font-size: 9.5pt;
    padding: 2px 6px; padding-right: 6px; }}
QDoubleSpinBox#valueBox::up-button, QDoubleSpinBox#valueBox::down-button,
QSpinBox#valueBox::up-button, QSpinBox#valueBox::down-button {{ width: 0px; border: none; image: none; }}
QDoubleSpinBox#valueBox::up-arrow, QDoubleSpinBox#valueBox::down-arrow,
QSpinBox#valueBox::up-arrow, QSpinBox#valueBox::down-arrow {{ image: none; width: 0px; }}
QLabel#paramLbl {{ color: {t['MUTED']}; }}
QLabel#quickLbl {{ color: {t['TEXT']}; font-family: {LEGEND}; font-weight: 600; }}
QLabel#legend {{ color: {t['DIM']}; font-family: {LEGEND}; font-size: 8pt; font-weight: 600; }}
QLabel#fxName {{ font-family: {LEGEND}; font-size: 13pt; font-weight: 600; }}
QLabel#liveTag {{ color: {t['AMBER']}; font-family: {LEGEND}; font-size: 8pt; font-weight: 700; background: {t['SCREEN']};
    border: 1px solid {t['AMBER']}; border-radius: 3px; padding: 1px 5px; }}
QLabel#renderTag {{ color: {t['MUTED']}; font-family: {LEGEND}; font-size: 8pt; font-weight: 700; background: {t['SCREEN']};
    border: 1px solid {t['LINE_HI']}; border-radius: 3px; padding: 1px 5px; }}
QFrame#paramSep {{ background: {t['LINE']}; max-height: 1px; min-height: 1px; border: none; }}

/* ---- cards, mixer strips & navigation rail ---- */
QFrame#glassCard, QFrame#navRail {{ background: {t['CARD_BG']}; border: 1px solid {t['GLASS_BORDER']};
    border-top-color: {card_top_border}; border-radius: {cr}px; }}
QFrame#mixerStrip {{ background: {t['CARD_BG']}; border: 1px solid {t['GLASS_BORDER']};
    border-top-color: {card_top_border}; border-radius: {max(5, cr - 4)}px; }}
QFrame#masterStrip {{ background: {t['CARD_BG']}; border: 1px solid {t['LIME']};
    border-top-color: {t['LIME']}; border-radius: {max(5, cr - 4)}px; }}
QFrame#returnStrip {{ background: {t['BTN_BG']}; border: 1px solid {t['GLASS_BORDER']};
    border-top-color: {t['AMBER']}; border-radius: {max(5, cr - 4)}px; }}
QFrame#navIndicator {{ border-radius: {br}px; border: 1px solid {t['SEL_LINE']}; background: {t['SEL']}; }}
QPushButton#navBtn {{ background: transparent; border: 1px solid transparent; text-align: left; padding: 4px 6px;
    border-radius: {br}px; color: {t['MUTED']}; font-size: 9pt; }}
QPushButton#navBtn:hover {{ background: rgba(255, 255, 255, 12); color: {t['TEXT']}; }}
QPushButton#navBtn:checked {{ background: transparent; border-color: transparent; color: {t['TEXT']}; font-weight: 700; }}
QPushButton#navBtn:focus {{ border-color: {t['BLUE']}; }}
QPushButton#navCollapse {{ background: transparent; border: none; color: {t['MUTED']}; text-align: left; padding: 6px 10px;
    font-family: {FONT}; }}
QPushButton#navCollapse:hover {{ color: {t['TEXT']}; }}
QLabel#navGroup {{ color: {t['DIM']}; font-family: {LEGEND}; font-size: 7.5pt; font-weight: 700; padding: 10px 12px 3px 12px; }}
QLabel#pageTitle {{ font-size: 17pt; font-weight: 700; }}
QLabel#pageSub {{ color: {t['MUTED']}; }}
QLabel#pageIcon {{ background: {t['SCREEN']}; border: 1px solid {t['GLASS_EDGE']}; border-radius: {cr - 2}px; }}
QFrame#welcome {{ background: {t['POPUP'] if key == 'booth' else t['CARD_BG']}; border: 1px solid {t['GLASS_EDGE']}; border-radius: {cr + 4}px; }}
QFrame#beatCover {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:0.25,
    stop:0 #251016, stop:0.4 #0a0c12, stop:0.65 #0a0c12, stop:1 #0a1b38); }}
QLabel#welcomeTitle {{ font-family: {LEGEND}; font-size: 21pt; font-weight: 700; }}
QFrame#toast {{ background: {t['POPUP']}; border: 1px solid {t['GLASS_EDGE']}; border-left: 3px solid {t['LIME']}; border-radius: {br}px; }}
QFrame#palette {{ background: {t['POPUP']}; border: 1px solid {t['GLASS_EDGE']}; border-radius: {cr}px; }}
QFrame#palette QListWidget, QFrame#palette QLineEdit {{ background: {t['SCREEN']}; }}
QFrame#palette QListWidget::item {{ padding: 6px 8px; }}
QLabel#chip, QPushButton#chip {{ color: {t['MUTED']}; background: {t['PANEL']}; border: 1px solid {t['LINE']}; border-radius: {max(4, br - 2)}px;
    padding: 2px 8px; font-family: {LEGEND}; font-size: 9pt; }}
QPushButton#chip:hover {{ color: {t['TEXT']}; border-color: {t['GLASS_EDGE']}; }}
QComboBox#levelBox {{ font-family: {LEGEND}; color: {t['AMBER']}; padding: 1px 8px; }}
QComboBox#trackPick {{ font-family: {LEGEND}; font-size: 11pt; font-weight: 600; padding: 4px 8px; }}

QDockWidget {{ titlebar-close-icon: none; }}
QDockWidget::title {{ background: {t['PANEL']}; padding: 6px 10px; border-radius: {br - 2}px; font-family: {LEGEND}; font-weight: 600; }}
QTabWidget::pane {{ border: 1px solid {t['GLASS_BORDER']}; border-radius: {br}px; top: -1px; background: {t['PANEL']}; }}
QTabBar::tab {{ background: transparent; padding: 6px 12px; margin: 2px 1px 0 1px; border-radius: 0px; color: {t['MUTED']};
    border-bottom: 2px solid transparent; font-family: {LEGEND}; }}
QTabBar::tab:hover {{ color: {t['TEXT']}; }}
QTabBar::tab:selected {{ color: white; border-bottom-color: {t['LIME']}; }}
QGroupBox {{ background: {t['CARD_BG']}; border: 1px solid {t['GLASS_BORDER']}; border-top-color: {card_top_border};
    border-radius: {br}px; margin-top: 16px; padding: 10px 8px 8px 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; subcontrol-position: top left; left: 10px; padding: 0 5px;
    color: {t['MUTED']}; font-family: {LEGEND}; font-weight: 600; }}
QScrollArea {{ border: none; }}
QSplitter::handle {{ background: {t['LINE']}; }}
QStatusBar {{ background: {t['PANEL']}; border-top: 1px solid {t['LINE']}; }}
QStatusBar::item {{ border: none; }}
QStatusBar QLabel {{ color: {t['MUTED']}; padding: 0 4px; }}

/* ---- faders, scrollbars, progress ---- */
QSlider::groove:horizontal {{ height: 5px; background: {t['SCREEN']}; border: 1px solid #060608;
    border-bottom-color: {t['LINE_HI']}; border-radius: 3px; }}
QSlider::sub-page:horizontal {{ background: {t['BLUE']}; border-radius: 3px; margin: 1px 0; }}
QSlider::handle:horizontal {{ background: {cap_h}; border: 1px solid #0b0b0a; width: 12px; margin: -7px 0;
    border-radius: 3px; }}
QSlider::handle:horizontal:hover {{ border-color: {t['LIME']}; }}
QSlider::groove:vertical {{ width: 5px; background: {t['SCREEN']}; border: 1px solid #060608;
    border-right-color: {t['LINE_HI']}; border-radius: 3px; }}
QSlider::add-page:vertical {{ background: {t['BLUE']}; border-radius: 3px; margin: 0 1px; }}
QSlider::handle:vertical {{ background: {cap_v}; border: 1px solid #0b0b0a; height: 14px; margin: 0 -8px;
    border-radius: 3px; }}
QSlider::handle:vertical:hover {{ border-color: {t['LIME']}; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 1px; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 1px; }}
QScrollBar::handle {{ background: {t['LINE_HI']}; border-radius: 4px; min-width: 24px; min-height: 24px; }}
QScrollBar::handle:hover {{ background: {t['MUTED']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0px; height: 0px; border: none; background: none; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QProgressBar {{ background: {t['SCREEN']}; border: 1px solid {t['LINE']}; border-radius: {max(4, br - 2)}px; text-align: center;
    font-family: {MONO}; color: {t['AMBER']}; }}
QProgressBar::chunk {{ border-radius: {max(3, br - 3)}px; background: {t['PRI_BG']}; }}

/* ---- guided stage bar ---- */
QFrame#stageBar {{ background: {t['CARD_BG']}; border: 1px solid {t['GLASS_BORDER']};
    border-top-color: {card_top_border}; border-radius: {cr}px; }}
QFrame#stageHL {{ border-radius: {br}px; {stage_hl} }}
QPushButton#stageBtn {{ background: transparent; border: 1px solid transparent; border-radius: {br}px;
    padding: 6px 12px 6px 9px; color: {t['MUTED']}; text-align: left; font-weight: 600; }}
QPushButton#stageBtn:hover {{ background: rgba(255, 255, 255, 10); color: {t['TEXT']}; }}
QPushButton#stageBtn:checked {{ background: transparent; color: {t['LIME']}; }}
QPushButton#stageBtn:focus {{ border-color: {t['BLUE']}; }}
QLabel#stageArrow {{ color: {t['DIM']}; font-size: 13pt; padding: 0 1px; }}
QToolButton#stageAll {{ background: transparent; border: 1px solid {t['LINE']}; border-radius: {max(4, br - 2)}px;
    padding: 4px 10px; color: {t['MUTED']}; }}
QToolButton#stageAll:hover {{ color: {t['TEXT']}; }}
QToolButton#stageAll:checked {{ background: {t['SEL']}; border-color: {t['SEL_LINE']}; color: white; }}

QLabel#big {{ font-family: {LEGEND}; font-size: 16pt; font-weight: 700; }}
QLabel#muted {{ color: {t['MUTED']}; }}
QToolBar#sessionBar {{ padding: 3px 11px 3px; }}
QFrame#sessionHeader {{ background: {t['CARD_BG']}; border: 1px solid {t['GLASS_BORDER']};
    border-top-color: {card_top_border}; border-radius: {cr}px; }}
QFrame#headerRule {{ background: {t['LINE_HI']}; }}
QLabel#studioBrand {{ font-family: {LEGEND}; font-size: 15pt; font-weight: 700; color: {t['TEXT'] if key == 'booth' else t['LIME']}; }}
QLabel#sessionName {{ font-size: 16pt; font-weight: 700; }}
QLabel#sessionDetail, QLabel#boardDetail {{ font-family: {MONO}; color: {t['MUTED']}; font-size: 9pt; }}
QLabel#boardTitle {{ font-size: 16pt; font-weight: 700; }}
QLabel#workspaceLabel {{ color: {t['MUTED']}; font-size: 10pt; font-weight: 700; }}
QToolButton#quietButton {{ background: transparent; border-color: transparent; padding: 3px 6px; }}
QToolButton#quietButton:hover, QToolButton#quietButton:focus {{ background: {t['PANEL2']}; border-color: {t['LINE_HI']}; }}
QFrame#rehearsalCue {{ background: {t['SCREEN']}; border: 1px solid {t['LINE']}; border-radius: {cr - 2}px; }}
QLabel#rehearsalRange {{ color: {t['LIME']}; font-family: {MONO}; font-size: 10pt; font-weight: 700; }}
QLabel#rehearsalLine {{ font-size: 15pt; font-weight: 700; }}
QProgressBar#rehearsalProgress::chunk {{ background: {t['LIME']}; }}

QCheckBox, QRadioButton {{ spacing: 7px; }}
QCheckBox::indicator, QRadioButton::indicator, QGroupBox::indicator {{ width: 15px; height: 15px;
    border: 1px solid {t['LINE_HI']}; background: {t['SCREEN']}; border-radius: 3px; }}
QRadioButton::indicator {{ border-radius: 7px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {t['LIME']}; }}
QCheckBox::indicator:checked, QGroupBox::indicator:checked {{ background: {t['BLUE']}; border-color: {t['LIME']}; image: url({CHECK_IMG}); }}
QRadioButton::indicator:checked {{ background: {t['BLUE']}; border-color: {t['LIME']}; image: url({DOT_IMG}); }}
QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {{ border-color: {t['LINE']}; }}
QMenu::indicator:checked {{ background: {t['BLUE']}; border-radius: 3px; image: url({CHECK_IMG}); }}
QMenu::indicator:non-exclusive:unchecked {{ border: 1px solid {t['LINE_HI']}; border-radius: 3px; }}
"""


STYLESHEET = build_stylesheet(DEFAULT_THEME)


def legend_font(pt=8.0, bold=True, spacing=1.6):
    """Bahnschrift, letter-spaced: the engraved-legend look for section labels (TRACKS, LIBRARY…)."""
    from PySide6.QtGui import QFont
    f = QFont("Bahnschrift")
    f.setPointSizeF(pt)
    f.setBold(bold)
    f.setLetterSpacing(QFont.AbsoluteSpacing, spacing)
    return f


def palette(name: str | None = None):
    """Build a dark QPalette matching the selected theme."""
    from PySide6.QtGui import QPalette, QColor
    t = theme_spec(name)
    pal = QPalette()
    for role, col in ((QPalette.Window, t["BG"]), (QPalette.WindowText, t["TEXT"]), (QPalette.Base, t["SCREEN"]),
                      (QPalette.AlternateBase, t["PANEL"]), (QPalette.Text, t["TEXT"]), (QPalette.Button, t["PANEL2"]),
                      (QPalette.ButtonText, t["TEXT"]), (QPalette.Highlight, t["BLUE"]), (QPalette.HighlightedText, "#ffffff"),
                      (QPalette.ToolTipBase, t["POPUP"]), (QPalette.ToolTipText, t["TEXT"]), (QPalette.PlaceholderText, t["DIM"]),
                      (QPalette.Link, t["BLUE"]), (QPalette.Mid, t["GRID"]), (QPalette.Dark, "#080808"),
                      (QPalette.Light, t["LINE_HI"])):
        pal.setColor(role, QColor(col))
    pal.setColor(QPalette.Disabled, QPalette.Text, QColor(t["DIM"]))
    pal.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(t["DIM"]))
    pal.setColor(QPalette.Disabled, QPalette.WindowText, QColor(t["DIM"]))
    return pal


_STYLE_INSTALLED = False


def apply(app, name: str | None = None, persist: bool = False):
    """Style the whole application with the chosen (or saved) theme (safe to call repeatedly)."""
    global _STYLE_INSTALLED
    key = (name or saved_theme()).lower()
    if key not in THEMES:
        key = DEFAULT_THEME
    _sync_globals(key)
    if persist:
        save_theme(key)
    if not _STYLE_INSTALLED:
        app.setStyle("Fusion")
        install_font_substitutes()
        _STYLE_INSTALLED = True
    colors = palette(key)
    if app.palette() != colors:
        app.setPalette(colors)
    # Qt invalidates every child, even hidden sequencer cells, when given
    # the same stylesheet. Selecting the current skin should be a no-op.
    if app.styleSheet() != STYLESHEET:
        app.setStyleSheet(STYLESHEET)
    return key
