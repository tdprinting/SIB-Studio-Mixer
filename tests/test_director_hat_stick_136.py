"""A recorded kit contact underneath automatic closed strokes."""
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import (director_depth, director_hats, director_score, engine,
                                     session, sounds, workstation)


def _plan():
    return dict(seed=1997, director=dict(version=1, pocket=2, hat_stick=1, mode="lift", band=True,
                hat_pulse=[2, 1, 0], kit_profile=dict(hat=[11.])), palette="session",
                sounds=dict(drums="kit:nightwire"), idea="", style="melodic_trap", density="balanced",
                design=dict(session_mix=1), treatment=dict(enabled=True))


def test_only_new_automatic_session_hats():
    p = _plan()
    play = director_hats.player
    assert play(p) == (0, 1.)
    legacy = dict(p, director=p["director"].copy())
    del legacy["director"]["hat_stick"]
    assert play(legacy) is None and play(legacy, writing=True) == play(p)
    for change in (dict(edited_parts=["drums"]), dict(humanize=0), dict(director=None),
                   dict(director=dict(p["director"], mode="classic")), dict(palette="acoustic"),
                   dict(treatment=dict(enabled=False)), dict(sounds=dict(drums="kit:ref")),
                   dict(kit_source={"id": "mine"}), dict(embedded_kit={"id": "mine"}),
                   dict(reference={"bpm": 140}), dict(custom_sections=[1]), dict(idea="Dark hi hats"),
                   dict(idea="crisp HI-HATS"), dict(idea="bright hats"), dict(idea="long hihat")):
        assert play(dict(p, **change)) is None
    for design in (dict(hat_request="fast"), dict(hat_pitch="up"), dict(hat_style="straight"),
                   dict(hat_timing="late"), dict(session_mix=0), dict(omit_hits=["openhat"])):
        assert play(dict(p, design=dict(p["design"], **design))) is None
    for voice in ("hat", "pedal", "openhat", "kick"):
        q = dict(p, rhythm=dict(hook_edits=[{voice: [1]}]))
        assert play(q) == (play(p) if voice == "kick" else None)
    for value in (0, 2, True, 1., "1"):
        with pytest.raises(ValueError):
            director_score.check(dict(p["director"], hat_stick=value))
    with pytest.raises(ValueError):
        director_score.check(dict(version=1, mode="lift", hat_stick=1))


def _sample(sr, seed=7):
    t = np.arange(round(.21*sr), dtype=np.float32)/sr
    noise = np.random.default_rng(seed).normal(0., .05, size=len(t))
    return (noise*np.minimum(1., t*490)*np.exp(-t*16.)).astype(np.float32)


@pytest.mark.parametrize("sr", [16000, 24000, 44100, 48000])
def test_contact_uses_the_mic_and_retains_a_loose_shoulder(sr):
    x, mic = _sample(sr), _sample(sr, 12)
    before = x.copy(), mic.copy()
    cache = {}
    def play(pos, vel, ring=0, raw=mic):
        return director_hats.play(x, raw, sr, vel, pos, (ring, 1.), cache)
    shoulder, tip, ghost = play(4, 66), play(6, 66), play(6, 36)
    loose = play(4, 66, 2)
    assert tip is play(22, 66)
    assert not np.array_equal(tip, play(6, 66, raw=x))
    def length(y):
        energy = np.cumsum(y*y)
        return np.searchsorted(energy, energy[-1]*.90)/sr
    assert length(ghost) < length(tip) < length(shoulder) < length(loose)
    for y in (shoulder, tip, ghost, loose):
        assert y.shape == x.shape and y.dtype == x.dtype and np.isfinite(y).all()
        assert y[0] == 0. and np.max(abs(y)) <= 1.041*np.max(abs(x))
    np.testing.assert_array_equal(x, before[0])
    np.testing.assert_array_equal(mic, before[1])
    for dry in (x[:0], x[:8], x[:, None], x*0.):
        assert director_hats.play(dry, mic, sr, 52, 4., (0, 1.), {}) is dry


def test_open_choke_pad_window_and_fallback(monkeypatch):
    p, sr = _plan(), 24000
    mic = _sample(sr)
    monkeypatch.setattr(session, "installed", lambda: True)
    monkeypatch.setattr(session, "playback_kit", lambda key: key)
    monkeypatch.setattr(session, "hit", lambda *a, **kw: mic)
    monkeypatch.setattr(session, "kit_file", lambda *a, **kw: None)
    events = [(0, "hat", 80), (8, "hat", 61), (16, "openhat", 71), (17, "hat", 68),
              (20, "kick", 103), (22, "hat", 51), (22.5, "hat", 42), (23, "hat", 72)]
    def render(enabled=True, duration=4., **opts):
        key = director_hats.player(p) if enabled else None
        return sounds.render_drums("nightwire", events, .125, duration, sr,
                                   director_kit=director_depth.kit(p), director_stick=key, **opts)
    before, full = render(False), render()
    window = render(duration=2., window=(16, 32))
    assert np.any(full["openhat"]) and not np.any(full["openhat"][round(2.13*sr):])
    for voice in ("hat", "openhat", "kick"):
        assert np.array_equal(before[voice], full[voice]) == (voice != "hat")
        np.testing.assert_array_equal(full[voice][2*sr:], window[voice])
    pad = render(duration=.25, pad=(1, "hat", 6))["hat"]
    np.testing.assert_array_equal(window["hat"][6*sr//8:7*sr//8], pad[:sr//8])
    monkeypatch.setattr(session, "playback_kit", lambda key: "trap")
    np.testing.assert_array_equal(render(False)["hat"], render()["hat"])
    monkeypatch.setattr(session, "playback_kit", lambda key: key)
    monkeypatch.setattr(session, "hit", lambda *a, **kw: None)
    np.testing.assert_array_equal(render(False)["hat"], render()["hat"])


@pytest.mark.skipif(not session.installed(), reason="Requires installed Session kits")
def test_new_plan_round_trip_legacy_and_drum_only_invalidation():
    p, = workstation.compose(False, director="pulse", style="melodic_trap", length="auto_song",
                             bpm=141, seed=134, idea="stormy keys", palette="session")
    assert p["director"]["hat_stick"] == 1
    saved = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(p))))
    assert engine._drum_options(saved)["director_stick"] == director_hats.player(p)
    legacy = dict(saved, director=saved["director"].copy())
    del legacy["director"]["hat_stick"]
    older = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(legacy))))
    assert engine._drum_options(older)["director_stick"] is None
    assert engine.arrange(older) == engine.arrange(saved)
    assert engine.performance_changes(older, saved) == {"drums"}
