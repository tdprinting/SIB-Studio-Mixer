"""New sampler colors use generated fixtures and no local instruments."""
import numpy as np
import pytest

from sib_studio.core.beatgen import (director_color as color, director_touch as touch,
                                     recorded_tone as tone, session)


def _take(name):
    return dict(design={"recorded_attack": 1, "period": 1},
                director=dict(mode="auto", version=1, staging={"version": 1}),
                sounds=dict(melody="live:"+name, chords="live:stage73"))


@pytest.mark.parametrize("name", ["glass", "flute", "stage73"])
def test_requires_new_automatic_director_player(name):
    plan = _take(name)
    assert tone.alignment(plan, "melody") == tone.TEXTURE_TOUCH
    for changes in (dict(director=None), dict(director={"version": 1, "band": {"kind": "roll"}}),
                    dict(director={"version": 2, "staging": {"version": 1}}),
                    dict(director={"version": 1, "staging": {"version": 2}}),
                    dict(humanize=0.), dict(instrument_clip={"enabled": True}),
                    dict(edited_parts=["melody"])):
        assert tone.alignment(dict(plan, **changes), "melody") != tone.TEXTURE_TOUCH
    assert color.player(plan, "counter") is None


def _tone(sr, frequency):
    t = np.arange(round(sr*.8), dtype=np.float32)/sr
    return (.22*np.sin(2*np.pi*frequency*t))[:, None]


@pytest.mark.parametrize("name", ["glass", "flute", "stage73"])
@pytest.mark.parametrize("sr", [12000, 24000, 44100])
def test_detail_preserves_gate_determinism_and_sampler_data(sr, name):
    data = _tone(sr, 2600)
    data.setflags(write=False)
    index = {g: {69: {0: ("dry",), 1: ("bright",)}} for g in
             ("chimes", "vibes", "flute", "flute_short", "cp80")}

    def run(number):
        return touch.touch(_tone(sr, 440), sr, name, 69, 93, index, lambda *args: data, number)

    x = run(5)
    assert np.isfinite(x).all() and x.shape == (len(data), 2) and x.dtype == np.float32
    assert np.array_equal(run(5), x) and not np.array_equal(run(6), x)
    assert np.array_equal(data, _tone(sr, 2600))
    assert np.mean((x[:, 0]-x[:, 1])**2) > 1.e-7
    # A mono speaker still reproduces the quiet articulation.
    band = np.abs(np.fft.rfft(x.mean(axis=1)))
    assert band[round(.8*2600)] > 1.
    assert np.corrcoef(x.T)[0, 1] > .8


def test_missing_optional_recordings_leave_silence_and_rests_intact():
    for name in ("flute", "glass", "stage73"):
        y = touch.touch(np.zeros((12000, 2), np.float32), 24000, name, 65, 72, {}, None, 4)
        assert not y.any()
        z = np.ones((9, 1), np.float32)
        assert touch.touch(z, 24000, name, 65, 72, {}, None, 4) is z


def test_sampler_handles_mono_and_crop_history(monkeypatch):
    sr = 24000
    index = {g: {69: {0: (g,)}} for g in ("glass", "chimes", "vibes")}
    monkeypatch.setattr(session, "_players", lambda: index)
    monkeypatch.setattr(session, "_wave",
                        lambda file, shift, sr: _tone(sr, 440 if file == "glass" else 2600))
    events = [(0., 69, 86, .29, None), (.84, 69, 79, .29, None)]
    def play(first):
        return session.play("glass", events, sr, sr*2, expressive=True, align=tone.TEXTURE_TOUCH, first=first)
    full, crop = play(0), play(1)
    offset = int(.84*sr)
    assert full[:offset].any() and not crop[:offset].any()
    assert np.array_equal(full[offset:], crop[offset:])
    assert not crop[-100:].any()
