"""The same offline art, clock, motion settings and playback state as a real launch."""
from pathlib import Path

import numpy as np
import pytest
from PySide6.QtCore import QCoreApplication, QEvent, Qt, QVariantAnimation
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from sib_studio.gui import glass, splash, theme
from sib_studio.gui.booth_intro import Smoke
from sib_studio.gui.workspace import SessionWave, StudioMark


@pytest.fixture
def booth(monkeypatch, tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path/"studio.ini"))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setattr(glass, "_reduced", None)
    app = QApplication.instance() or QApplication([])
    original = theme.current_theme()
    theme.apply(app, "booth")
    yield app
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    theme.apply(app, original)


def pixels(image):
    im = image.convertToFormat(QImage.Format_RGBA8888)
    return np.frombuffer(im.constBits(), np.uint8).reshape(im.height(), im.width(), 4).astype("f")


def paint(title, t):
    im = QImage(splash.CARD_W, splash.CARD_H, QImage.Format_ARGB32_Premultiplied)
    im.fill(Qt.transparent)
    p = QPainter(im)
    try:
        title.paint_frame(p, t)
    finally:
        p.end()
    return pixels(im)


def test_smoke_is_translucent_evolving_and_seamless(booth):
    smoke = Smoke(Path(theme.BOOTH)/"smoke.jpg")
    assert smoke.ready
    period = 1000.*smoke.FRAMES/smoke.FPS
    for front in (True, False):
        def alpha(t):
            return pixels(smoke.frame(t, near=front))[:, :, 3]
        first = alpha(0)
        assert first.max() > 75 and np.mean(first > 18) > .12
        assert np.array_equal(first, alpha(period))
        assert .05 < np.abs(first-alpha(period-12)).mean() < 4.
        assert np.abs(first-alpha(1250.)).mean() > 5.
        half, second = alpha(500/smoke.FPS), alpha(1000/smoke.FPS)
        assert np.abs(half-(first+second)/2).mean() < .7
        assert np.abs(second-first).mean() > .3
    assert not Smoke(Path(theme.BOOTH)/"absent.jpg").ready


def test_intro_paints_distinct_poses_holds_and_skips(booth, monkeypatch):
    assert splash._saved_theme() == "booth"
    title = splash.IntroSplash()
    assert title.ok and title.scene.ready and title.scene.smoke.ready
    title._timer.stop()
    try:
        a, b = paint(title, 980), paint(title, 1830)
        for side in (slice(30, 390), slice(520, 870)):
            assert np.abs(a[36:310, side, :3]-b[36:310, side, :3]).mean() > 3.
        assert np.array_equal(paint(title, 980), a)
        title.scene.smoke.ready = False
        assert np.any(paint(title, 980) != a)   # a small install can still play the title
        title.skip()
        assert title.intro_done()
        title.set_status("Starting", .4)
    finally:
        title.finish()
    glass.set_reduced_motion(True)
    still = splash.IntroSplash(replay=True)
    assert still.intro_done()
    a = paint(still, still._elapsed())
    still._tick()
    assert np.array_equal(a, paint(still, still._elapsed()))
    still.skip()


def test_artwork_motion_and_transport_band(booth):
    for name in ("vinyl", "cd", "tape"):
        assert not glass.media_icon(name).pixmap(36, 36).isNull()
    assert glass._haze().size().toTuple() == (256*9, 132*8)
    mark, sleeve = StudioMark(), SessionWave()
    sleeve.resize(320, 90)
    try:
        mark.show()
        sleeve.show()
        mark.set_playing(True)
        assert mark._anim.state() == sleeve.sweep.state() == QVariantAnimation.Running
        mark._hover = False
        mark.set_playing(False)
        assert mark._anim.state() == QVariantAnimation.Paused
        mark.set_playing(True)
        backdrop = glass.Backdrop()
        backdrop.drift(sleeve, .16)
        assert backdrop._seconds == .16
        glass.set_reduced_motion(True)
        mark._sync_anim()
        sleeve.sync_animation()
        for obj in (mark._anim, sleeve.sweep):
            assert obj.state() != QVariantAnimation.Running
        backdrop.drift(sleeve, .16)
        assert backdrop._seconds == .16
    finally:
        mark.close()
        sleeve.close()


def test_beat_cover_only_on_empty_song_and_replay_closes(booth, monkeypatch):
    from sib_studio.gui.main_window import MainWindow
    from sib_studio.gui import beatmaker_panel
    monkeypatch.setattr(beatmaker_panel.S, "warm_up_soundfont", lambda: None)
    glass.set_reduced_motion(True)
    w = MainWindow()
    try:
        w.resize(1280, 720)
        w.show()
        booth.processEvents()
        w._show_tab(w.beatmaker)
        booth.processEvents()
        sleeve = w.beat_cover
        assert sleeve.isVisible() and w.welcome.isHidden()
        w._update_welcome()
        assert w.welcome.isHidden()
        sleeve.browse(1)
        assert w.beatmaker.idea.text() == beatmaker_panel.workstation.PRESETS[0]["idea"]
        assert sleeve.actions.geometry().bottom() < sleeve.height()
        sleeve.browse(-1)
        assert w.beatmaker.idea.text() == beatmaker_panel.workstation.PRESETS[-1]["idea"]
        w.beatmaker.surprise()
        assert sleeve._index() is None
        w.set_theme("glass")
        assert sleeve.isHidden()
        w.set_theme("booth")
        assert sleeve.isVisible()
        w._replay_intro()
        assert w._intro.scene.ready
        QTest.keyClick(w._intro, Qt.Key_Escape)
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        assert w._intro is None
        sleeve.dismiss()
        assert sleeve.isHidden() and not w.timeline.hint_suppressed
    finally:
        w.close()
        w.deleteLater()
