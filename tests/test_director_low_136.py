"""Director bass checks. Isolated notes only. No devices or external material."""
from __future__ import annotations

import numpy as np
import pytest

from sib_studio.core.beatgen import compare, director_low as low, sounds, studio_depth, sub_bass as sub


def project(tone="round"):
    return dict(director=dict(version=1, staging=dict(version=1),mode="auto"),writing=1,density="balanced",
                design=dict(version=2,session_mix=1,studio_depth=1,sub_voice=tone,sub_harmonics=1),
                sounds=dict(bass="synth:808",drums="kit:nightwire"),style="melodic_trap",direction="haze",
                seed=45117,palette="session",humanize=.2,idea="",rhythm=dict(bass="auto",sub=True),
                treatment=dict(enabled=True,tone=2,route="haze"))


def test_only_unedited_staged_players_with_enabled_tone():
    p = project()
    assert low.player(p) == "round"
    assert low.player(project("punch")) == "punch"
    assert low.player(project("classic")) == "automatic"
    assert low.player(project("driven")) is None
    bass = dict(p, sounds=dict(p["sounds"], bass="live:bass"))
    assert low.player(bass) == "finger"
    assert low.player(dict(bass, edited_parts=["bass"])) is None
    for off in (dict(p, director=None), dict(p, director=dict(version=1, band=True)),
                dict(p, director=dict(p["director"], mode="classic")), dict(p, density="original"),
                dict(p, edited_parts=["bass"]), dict(p, humanize=0), dict(p, sketch={"source": "written"}),
                dict(p, sounds=dict(p["sounds"], drums="kit:ref")), dict(p, instrument_clip={"enabled": True}),
                dict(p, rhythm=dict(p["rhythm"], bass="follow")), dict(p, treatment=dict(p["treatment"], enabled=False)),
                dict(p, design=dict(p["design"], session_mix=0)), sub.change(p, presence=False),
                dict(project("classic"), idea="Classic 808"), dict(p, reference={"beat": True})):
        assert low.player(off) is None


def _config(tone):
    return dict(bass_touch=tone, route="haze", tone=2, sub_profile="late", enabled=True)


def _note(tone, sr=24000, *, take=0, velocity=102, glide=None):
    return low.render(31, 1.1, velocity, sr, glide, .35, _config(tone), take)


@pytest.mark.parametrize("sr", (8000, 24000, 44100))
@pytest.mark.parametrize("tone", ("round", "punch", "automatic"))
def test_hold_is_in_tune_and_the_written_slide_starts_on_the_midi_clock(sr, tone):
    x = _note(tone, sr)
    assert x.shape == (round(1.128*sr), 2) and x.dtype == np.float32
    assert np.array_equal(x[:, 0], x[:, 1]) and np.isfinite(x).all()
    assert x[0, 0] == x[-1, 0] == 0.
    hold = x[round(.26*sr):round(.86*sr), 0]
    assert np.argmax(abs(np.fft.rfft(hold*np.hanning(len(hold)), n=sr))) == 49
    stop = int(studio_depth.glide_window(1.1)[0]*sr)
    for end in (26, 38):
        slide = _note(tone, sr, glide=end)
        assert np.array_equal(slide[:stop], x[:stop])
        assert np.max(abs(slide[stop:]-x[stop:])) > .02
        if tone != "automatic":
            end_zone = slice(round(1.055*sr), round(1.10*sr))
            assert np.std(slide[end_zone]) > .48*np.std(slide[stop-round(.10*sr):stop])


def test_strike_and_damping_are_audibly_different_without_a_velocity_inversion():
    def sustain(x):
        return np.std(x[15000:19500])/np.std(x[1800:5400])

    assert sustain(_note("round")) > 1.30*sustain(_note("punch"))
    for tone in ("round", "punch"):
        levels = [np.std(_note(tone, velocity=v)) for v in (56, 80, 103, 122)]
        assert np.all(np.diff(levels) > 0)
        a, b = [_note(tone, take=i) for i in (1, 4)]
        def speaker_ratio(x):
            return np.std(compare.monitor([x], 24000, "speaker")[0])/np.std(x)
        assert speaker_ratio(a) > 1.35*speaker_ratio(b) > .11
        assert np.array_equal(a, _note(tone, take=1))


@pytest.mark.parametrize("tone", ("round", "punch", "automatic"))
def test_repeated_note_uses_its_own_take_and_crop_history(tone):
    sr = 16000
    event = (0., 4., 31, 99, None)
    kwargs = dict(sr=sr, sec_per_step=.125, treatment=_config(tone))

    def play(notes, **kw):
        return sounds.render_notes("synth:808", notes, **kwargs, **kw)

    full = play([event, (16., *event[1:])], total_s=4.)
    crop = play([event], total_s=2., history=[event], offset=16)
    assert np.array_equal(crop[:sr], full[2*sr:3*sr])
    assert not np.array_equal(full[:sr], crop[:sr])
    assert not play([event], total_s=2., skip={0}).any()
    assert not crop[sr:].any()


def test_recorded_finger_touch_preserves_boundaries_and_leaves_skipped_lanes_alone():
    sr = 16000
    t = np.arange(sr)/sr
    playing = (.18*np.sin(2*np.pi*61.74*t)+.07*np.sin(2*np.pi*432.18*t)).astype(np.float32)
    original = np.repeat(playing[:, None], 2, axis=1)
    x = original.copy()
    events = [(0., 35, 90, .16, None), (.25, 35, 102, .375, None), (.75, 35, 80, .2, None)]
    low.finger(x, events, sr, 1, {2})
    assert np.array_equal(original[:4001], x[:4001])
    assert np.array_equal(original[9999:], x[9999:])
    assert np.array_equal(x[:, 0], x[:, 1])
    assert np.std(x-original) > .005
