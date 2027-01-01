"""Small synthetic checks for Director hand articulation and playback."""
import numpy as np
import pytest

from sib_studio.core.beatgen import director_hands as hand, director_depth as depth, sends, session, sounds


def _plan():
    return dict(seed=6802, palette="session", style="trap", sounds=dict(drums="kit:nightwire"),
                density="balanced", treatment=dict(enabled=True), design=dict(session_mix=1),
                director=dict(mode="pulse", version=1, pocket=2, band=True,
                              kit_profile=dict(hand=[2., -3., -9.])))


def _shot(sr):
    t = np.arange(round(.32*sr), dtype=np.float32)/sr
    raw = np.random.default_rng(9523).standard_normal(len(t)).astype(np.float32)
    return (.22*raw*np.exp(-21*t)).astype(np.float32)


@pytest.fixture
def live(monkeypatch):
    monkeypatch.setattr(session, "installed", lambda: True)
    monkeypatch.setattr(session, "_zones", lambda: {})
    return _plan()


def test_keep_classic_manual_and_custom_hands(live, monkeypatch):
    p = live
    auto = hand.player(p)
    assert auto
    for overrides in (dict(pocket=1), dict(version=2), dict(band=False), dict(mode="classic")):
        assert hand.player(dict(p, director=dict(p["director"], **overrides))) is None
    for override in (dict(director=None), dict(treatment={"enabled": False}), dict(vocal_fit=True),
                     dict(reference={"bpm": 90}), dict(palette="acoustic"), dict(humanize=0.),
                     dict(edited_parts=["drums"]), dict(kit_source={"kit_id": "local"}),
                     dict(embedded_kit={"kit_id": "kit"}), dict(sounds={"drums": "kit:ref"}),
                     dict(sounds={"drums": "kit:sib"}), dict(style="country")):
        assert hand.player(dict(p, **override)) is None
    for edit in (dict(backbeat="off"), dict(backbeat="snare"), dict(backbeat="stack"),
                 dict(hand_mic="clap"), dict(hand_mic="written", backbeat="rim"), dict(session_mix=0)):
        assert hand.player(dict(p, design=dict(p["design"], **edit))) is None
    for key in ("rim", "clap", "snare", "snap", "kick", "hat"):
        tone = hand.player(dict(p, rhythm=dict(hook_edits=[{key: [1]}])))
        assert tone == (auto if key in ("kick", "hat") else None)
    monkeypatch.setattr(session, "installed", lambda: False)
    assert hand.player(p) is None


@pytest.mark.parametrize("sr", [8000, 24000, 44100, 48000])
@pytest.mark.parametrize("voice", ["clap", "snare", "rim", "snap"])
def test_repeatability_velocity_and_short_bounded_release(live, sr, voice):
    x = _shot(sr)
    original = x.copy()
    tone = hand.player(live)
    cache = {}
    def play(step, vel=89, rr=2, **opts):
        return hand.play(x, sr, step, voice, vel, rr, tone, opts.get("cache", cache))
    hit = play(4)
    assert play(20) is hit and play(4, vel=99) is hit
    assert play(28) is play(12)
    assert play(28) is not hit
    assert np.array_equal(play(4, cache={}), hit)
    assert not np.array_equal(play(4, rr=0), hit)
    assert not np.array_equal(play(4, vel=40), hit)
    np.testing.assert_array_equal(x, original)
    for y in (hit, play(12), play(4, vel=40)):
        assert y.shape == x.shape and y.dtype == x.dtype and np.isfinite(y).all()
        assert np.max(np.abs(y)) <= 1.011*np.max(np.abs(x))
        assert not y[round(sr*.23)-1:].any()
        width = round(.04*sr)
        assert .5 < np.linalg.norm(y[:width])/np.linalg.norm(x[:width]) < 1.01
    assert len(cache) == 4
    for short in (original[:3], original[:0], x*0., original[:, None]):
        assert hand.play(short, sr, 4, voice, 80, 1, tone, {}) is short


def test_brief_release_controls_distance_and_response(live):
    sr = 24000
    x = _shot(sr)
    close = hand.player(dict(live, idea="dry snare"))
    broad = hand.player(dict(live, idea="long snare"))
    assert 0. < hand.room(close) < hand.room(broad) <= 1.
    def release(tone, step):
        y = hand.play(x, sr, step, "snare", 100, 0, tone, {})
        return np.linalg.norm(y[round(.064*sr):round(.118*sr)])
    assert release(broad, 12) > 1.8*release(broad, 4)
    assert release(broad, 12) > 2.*release(close, 12)


def test_measured_rim_room_preserves_fixed_sends_and_other_voices(live):
    tone = depth.kit(live)
    amount = hand.room(hand.player(live))
    strike = np.ones((64, 1), dtype=np.float32)
    def capture(voice, name, scale):
        room = np.zeros((64, 2), dtype=np.float32)
        route = sends.Route(name, True, False, False, False)
        depth.direct(tone, voice, 1., strike, route, room, hand_room=scale)
        return room
    base = capture("rim", "auto", 1.)
    assert base.any()
    np.testing.assert_allclose(capture("rim", "auto", amount), base*amount, rtol=1e-6)
    for name in ("off", "close", "hall"):
        assert not capture("rim", name, amount).any()
    np.testing.assert_array_equal(capture("hat", "auto", amount), capture("hat", "auto", 1.))


def test_pad_and_window_use_the_same_accent_when_a_ghost_precedes_it(live, monkeypatch):
    sr, step = 24000, .125
    raw = _shot(sr)
    monkeypatch.setattr(session, "playback_kit", lambda k: k)
    monkeypatch.setattr(session, "kit_file", lambda *a, **kw: None)
    monkeypatch.setattr(session, "hit", lambda *a, **kw: raw)
    events = [(4, "clap", 86), (6, "clap", 43), (12, "clap", 87), (16, "kick", 102),
              (20, "clap", 88), (26, "clap", 42), (28, "clap", 90)]
    def render(duration, use=True, **opts):
        return sounds.render_drums("nightwire", events, step, duration, sr,
                                   director_kit=depth.kit(live),
                                   director_hand=hand.player(live) if use else None, **opts)
    full = render(4)
    old = render(4, use=False)
    assert np.array_equal(full["kick"], old["kick"])
    assert not np.array_equal(full["clap"], old["clap"])
    excerpt = render(2, window=(16, 32))
    np.testing.assert_array_equal(full["clap"][2*sr:], excerpt["clap"])
    pad = render(.25, pad=(1, "clap", 12))["clap"]
    offset = round(28*step*sr)
    np.testing.assert_array_equal(pad, full["clap"][offset:offset+len(pad)])
