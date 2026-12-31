"""UI themes, custom vector studio icons, and visual widgets."""
from __future__ import annotations

import gc
import os
import sys

import pytest
from PySide6.QtCore import QEvent
from PySide6.QtGui import QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QPushButton

from sib_studio.gui import glass, theme


@pytest.fixture(scope="module")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication(sys.argv)
    # Close deferred windows left by other offscreen tests before cycling
    # through every application stylesheet.
    app.sendPostedEvents(None, QEvent.DeferredDelete)
    gc.collect()
    return app


def test_all_themes_apply_and_differ(qapp):
    sheets = {}
    assert theme.DEFAULT_THEME == "booth"
    assert {"booth", "glass", "simplistic", "detailed"} <= set(theme.THEMES)
    for key in theme.THEMES:
        applied = theme.apply(qapp, key, persist=False)
        assert applied == key
        assert theme.current_theme() == key
        assert theme.LIME == theme.THEMES[key]["LIME"]
        assert theme.BG == theme.THEMES[key]["BG"]
        sheets[key] = theme.build_stylesheet(key)
        assert len(sheets[key]) > 2000
    assert len(set(sheets.values())) == len(theme.THEMES)
    theme.apply(qapp, theme.DEFAULT_THEME, persist=False)


def test_vector_icons_render_non_empty_pixmaps(qapp):
    glass.clear_icon_cache()
    names = [
        "play", "stop", "rec", "home", "loop", "click", "monitor", "prompter", "spark",
        "beats", "lyrics", "adlibs", "coach", "fx", "analyzer", "pitch", "spectral",
        "breaths", "markers", "mic", "save", "export", "search", "settings", "theme",
        "new", "open", "projects", "collapse", "expand", "close", "info",
    ]
    for name in names:
        ic = glass.glyph_icon(name, theme.TEXT, 16)
        pm = ic.pixmap(16, 16)
        assert not pm.isNull() and pm.width() == 16 and pm.height() == 16
        img = pm.toImage()
        non_empty = any(img.pixelColor(x, y).alpha() > 20 for x in range(0, 16, 2) for y in range(0, 16, 2))
        assert non_empty, f"Vector icon '{name}' rendered blank"


def test_backdrop_paints_all_themes_and_button_animations(qapp):
    w = QPushButton("Make the beat")
    w.setObjectName("primary")
    w.resize(160, 40)
    glass.glow(w)
    glass.polish_buttons(w)
    assert getattr(w, "_sib_glow", None) is not None
    assert getattr(w, "_sib_ripple", None) is not None

    bd = glass.Backdrop()
    for key in theme.THEMES:
        theme.apply(qapp, key, persist=False)
        bd.invalidate()
        pm = QPixmap(160, 40)
        p = QPainter(pm)
        bd.paint(w, p)
        p.end()
        assert not pm.isNull()
    theme.apply(qapp, theme.DEFAULT_THEME, persist=False)


def test_level_meter_paints_all_themes_and_clip_led(qapp):
    from sib_studio.gui.widgets import LevelMeter

    for vertical in (True, False):
        m = LevelMeter(2, vertical=vertical)
        m.resize(26, 120) if vertical else m.resize(120, 18)
        m.set_levels((0.65, 1.02))
        assert m._clip[1] >= 0.99
        for key in theme.THEMES:
            theme.apply(qapp, key, persist=False)
            pm = QPixmap(m.size())
            m.render(pm)
            assert not pm.isNull()
    theme.apply(qapp, theme.DEFAULT_THEME, persist=False)


def test_eq_curve_bandgraph_and_score_ring_all_themes(qapp):
    from sib_studio.gui.widgets import EQCurve
    from sib_studio.gui.pro_eq import BandGraph
    from sib_studio.gui.studio_coach_panel import ScoreRing

    bands = [
        {"type": "highpass", "freq": 90.0, "gain": 0.0, "q": 0.7, "enabled": True},
        {"type": "peak", "freq": 300.0, "gain": -3.0, "q": 1.2, "enabled": True},
        {"type": "highshelf", "freq": 10000.0, "gain": 3.0, "q": 0.7, "enabled": True},
    ]
    eqc = EQCurve()
    eqc.resize(260, 120)
    eqc.set_bands(bands, 44100)

    bg = BandGraph(44100)
    bg.resize(400, 220)
    bg.set_bands(bands, 1, 0.0, None)

    ring = ScoreRing()
    ring.set_score(88.0)

    for key in theme.THEMES:
        theme.apply(qapp, key, persist=False)
        for w in (eqc, bg, ring):
            pm = QPixmap(w.size())
            w.render(pm)
            assert not pm.isNull()
    theme.apply(qapp, theme.DEFAULT_THEME, persist=False)


def test_spectrum_view_and_splash_palettes(qapp, monkeypatch):
    import numpy as np
    from sib_studio.gui.tool_panels import SpectrumView
    from sib_studio.gui import splash

    sv = SpectrumView()
    sv.resize(360, 180)
    freqs = np.geomspace(20, 18000, 128)
    db = -40.0 + 18.0 * np.sin(np.linspace(0, 6, 128))
    sv.live = (freqs, db)
    sv.peak = (freqs, db + 4.0)
    sv.mask_bands = [(250, 500, 0.7)]

    pals = []
    for key in theme.THEMES:
        theme.apply(qapp, key, persist=False)
        pm = QPixmap(sv.size())
        sv.render(pm)
        assert not pm.isNull()
        monkeypatch.setattr(splash, "_saved_theme", lambda k=key: k)
        bg, ca, cb, _ = splash._splash_palette()
        pals.append((bg.name(), ca.name(), cb.name()))
    assert len(set(pals)) == len(theme.THEMES)
    theme.apply(qapp, theme.DEFAULT_THEME, persist=False)
