"""Automatic Director hi-hats. Synthetic checks without any sample packs."""
import numpy as np
import pytest

from sib_studio.core.beatgen import director_depth as depth, director_kit, session, sounds


def _plan():
    return dict(seed=1997, director=dict(version=1, pocket=2, mode="lift", band=True,
                kit_profile=dict(hat=[6.1])), palette="session", sounds=dict(drums="kit:nightwire"),
                idea="", style="trap", density="balanced", design=dict(session_mix=1),
                treatment=dict(enabled=True))


def _hit(sr, seed=3):
    t = np.arange(round(.31*sr), dtype=np.float32)/sr
    noise = np.random.default_rng(seed).standard_normal(len(t))
    return (.17*noise*np.exp(-47*t)).astype(np.float32)


def _old(tone):
    return (*tone[:5], tone[5][:6])


def test_kit_guards_and_manual_strokes():
    p = _plan()
    tone = depth.kit(p)
    assert len(tone[5]) == 7
    for options in (dict(director=None), dict(treatment=dict(enabled=False)), dict(reference={"bpm": 128}),
                    dict(sounds=dict(drums="kit:ref")), dict(palette="acoustic"), dict(songbook=True)):
        assert depth.kit(dict(p, **options)) is None
    for options in (dict(edited_parts=["drums"]), dict(humanize=0),
                    dict(director=dict(p["director"], pocket=1))):
        assert len(depth.kit(dict(p, **options))) < 6
    for options in (dict(kit_source={"kit_id":"local"}), dict(embedded_kit={"kit_id":"take"}),
                    dict(director=dict(p["director"], mode="classic")), dict(palette="other")):
        assert len(depth.kit(dict(p, **options))[5]) == 6
    for v in ("hat", "openhat", "pedal", "kick"):
        opts = dict(hook_edits=[{v: [0, 1]}])
        assert depth.kit(dict(p, rhythm=opts)) == (tone if v == "kick" else _old(tone))
    raw, mic = _hit(24000), _hit(24000, 4)
    for change in (dict(hat_request="fast"), dict(hat_timing="straight"),
                   dict(hat_style="triplets"), dict(hat_pitch="up")):
        manual = depth.kit(dict(p, design=dict(p["design"], **change)))
        for v in ("hat", "openhat"):
            assert director_kit.strike(raw, v, 24000, 1, {}, manual, sample=mic) is raw


def test_unchanged_fallback_and_other_kit_pieces():
    raw, mic = _hit(24000), _hit(24000, 7)
    p = _plan()
    for plan in (p, dict(p, style="boombap"), dict(p, design={}), dict(p, humanize=.19)):
        tone = depth.kit(plan)
        for v in ("hat", "openhat", "kick", "snare", "clap", "rim", "pedal"):
            for sample in (mic, None):
                if tone[4] and sample is not None and v in ("hat", "openhat"):
                    continue
                got = director_kit.strike(raw, v, 24000, 0, {}, tone, sample=sample)
                old = director_kit.strike(raw, v, 24000, 0, {}, _old(tone), sample=sample)
                np.testing.assert_array_equal(got, old)
    for dry in (raw[:0], raw[:5], raw[:, None], raw*0.):
        out = director_kit.strike(dry, "hat", 24000, 0, {}, depth.kit(p), sample=mic)
        np.testing.assert_array_equal(out, dry)


@pytest.mark.parametrize("sr", [8000, 16000, 24000, 44100, 48000, 96000])
@pytest.mark.parametrize("voice", ["hat", "openhat"])
def test_velocity_layer_cache_headroom_and_tail(sr, voice):
    raw, mic = _hit(sr), _hit(sr, 7)
    before = raw.copy(), mic.copy()
    tone = depth.kit(_plan())
    w = round(.04*sr)
    tail = round((.099 if voice == "hat" else .275)*sr)
    cache = {}
    rolls = []
    for rr in range(4):
        layer = director_kit.strike(raw, voice, sr, rr, cache, tone[:5])
        shot = director_kit.strike(raw, voice, sr, rr, cache, tone, sample=mic)
        assert shot is director_kit.strike(raw, voice, sr, rr, cache, tone, sample=mic)
        replay = director_kit.strike(raw, voice, sr, rr, {}, tone, sample=mic)
        np.testing.assert_array_equal(shot, replay)
        assert not np.array_equal(shot, director_kit.strike(raw, voice, sr, rr, {}, tone, sample=raw))
        assert not any(np.array_equal(shot, old) for old in rolls)
        rolls.append(shot)
        assert shot.shape == raw.shape and shot.dtype == np.float32 and np.isfinite(shot).all()
        assert not shot[tail-1:].any() and shot[0] == 0.
        assert abs(shot).max() <= min(.88001, 1.061*abs(layer).max())
        assert .65 < np.linalg.norm(shot[:w])/np.linalg.norm(layer[:w]) <= 1.01
        rise = round(.001*sr)
        assert np.mean(shot[:rise]**2) < .35*np.mean(shot[rise:rise*10]**2)
    np.testing.assert_array_equal(raw, before[0])
    np.testing.assert_array_equal(mic, before[1])


def test_brief_and_profile_can_change_the_metal():
    p = _plan()
    dry = depth.kit(p)
    soft = depth.kit(dict(p, style="melodic_trap"))
    bright = depth.kit(dict(p, idea="airy hats"))
    assert {dry[5][-1], soft[5][-1], bright[5][-1]} == {0, 1, 2}
    raw = _hit(44100)
    def center(tone):
        y = director_kit.strike(raw, "hat", 44100, 0, {}, tone, sample=raw)
        return np.average(np.fft.rfftfreq(len(y), 1/44100), weights=abs(np.fft.rfft(y))**2)
    assert center(bright) > center(dry) + 350
    free = dict(p, director=dict(p["director"], kit_profile={}))
    assert {depth.kit(dict(free, seed=i))[5][-1] for i in range(18)} == {0, 1, 2}


def test_region_and_pad_keep_their_takes_and_pedal_closure(monkeypatch):
    sr, step = 24000, .125
    raw = _hit(sr)
    monkeypatch.setattr(session, "installed", lambda: True)
    monkeypatch.setattr(session, "playback_kit", lambda k: k)
    monkeypatch.setattr(session, "kit_file", lambda *a, **kw: None)
    monkeypatch.setattr(session, "hit", lambda *a, **kw: raw)
    events = [(1, "hat", 88), (6, "hat", 71), (16, "openhat", 84), (17, "hat", 79),
              (18, "hat", 66), (18.5, "hat", 49), (19, "hat", 64)]
    def render(duration, **kw):
        return sounds.render_drums("nightwire", events, step, duration, sr,
                                   director_kit=depth.kit(_plan()), **kw)
    full = render(32*step)
    part = render(16*step, window=(16, 32))
    for name in ("hat", "openhat"):
        np.testing.assert_array_equal(full[name][round(16*step*sr):], part[name])
    closed = round((step+.004)*sr)
    assert np.any(part["openhat"][:closed]) and not np.any(part["openhat"][closed:])
    pad = render(.25, pad=(1, "hat", 2))["hat"]
    # The following slot starts a new attack in the phrase only.
    start, end = round(2*step*sr), round(3*step*sr)
    np.testing.assert_array_equal(part["hat"][start:end], pad[:end-start])
