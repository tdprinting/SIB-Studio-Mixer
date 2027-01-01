"""Offline Director player safeguards. Existing bank only, no song render."""
from __future__ import annotations

import numpy as np
import pytest

from sib_studio.core.beatgen import director_color as C, guitar, recorded_tone as T, sends, session, sounds


def plan(sound="live:grand"):
    return dict(sounds={"melody": sound, "chords": "live:felt"}, director={"band": {"kind": "roll"}},
                humanize=.2, design={"voice_leading": 1, "sends": {"duck": True}})


def test_colour_needs_the_director_player_and_honours_edits():
    p = plan()
    assert T.alignment(p, "melody") == T.BAND_TOUCH
    assert T.alignment(p, "chords") == T.BAND_TOUCH
    for other in (dict(p, director=None), dict(p, director={}), dict(p, director={"mode": "classic", "band": 1}),
                  dict(p, edited_parts=["melody"]), dict(p, humanize=0),
                  dict(p, instrument_clip={"enabled": True}), plan("live:voxair")):
        assert C.player(other, "melody") is None
        assert T.alignment(other, "melody") != T.BAND_TOUCH
    assert T.alignment(dict(p, director=None), "melody") == T.PIANO_HAND
    assert C.player(p, "counter") is C.player(p, "drums") is None


def test_silent_input_and_manual_space_do_not_open_a_second_room():
    p = plan()
    audio = np.zeros((24000, 2), np.float32)
    original = audio.copy()
    for send in (sends.Route(room="off"), sends.Route(room="hall"), sends.Route(room="close")):
        y, ir = C.mix(audio, p, "melody", 24000, send)
        assert ir is None and np.array_equal(y, original)
    dry, ir = C.mix(audio, p, "melody", 24000, sends.Route(room="off", dry=True))
    assert dry is audio and ir is None
    y, ir = C.mix(audio, p, "melody", 24000, sends.route(p, "melody"))
    assert ir is not None and not ir.flags.writeable and np.array_equal(y, original)
    x, ir = C.mix(audio, dict(p, director=None), "melody", 24000, sends.Route())
    assert x is audio and ir is None


@pytest.mark.parametrize("name", ["live:grand", "live:felt", "live:vibes", "live:handpan",
                                  "live:cp80", "live:c5grand", "live:clean", "synth:tapekeys"])
def test_sampled_body_and_partial_crop_use_the_same_take(name):
    if not session.installed():
        pytest.skip("Session instrument bank required")
    sr = 24000
    arg = (guitar.Touch(-1, expressive=True, picked_lead=True, pick_pressure=.56),) if name == "live:clean" else ()
    # Same strike after a long rest. The excerpt should use the variation
    # selected from full history without replaying the earlier instrument.
    note = (0., 2.2, 67, 71, *arg)
    notes = [note, (16., *note[1:])]
    kw = dict(sr=sr, expressive=True, natural=True, focused=True, align=T.alignment(plan(name), "melody"))
    with session.read_banks():
        full = sounds.render_notes(name, notes, .125, 4., **kw)
        part = sounds.render_notes(name, [note], .125, 2., history=[note], offset=16, **kw)
        skipped = sounds.render_notes(name, [note], .125, 2., skip={0}, **kw)
    assert np.array_equal(full[2*sr:3*sr], part[:sr])
    assert np.isfinite(full).all() and full.dtype == np.float32
    assert np.max(np.abs(part)) > .01 and np.std(part.mean(axis=1)) > .55*np.std(part)
    assert not skipped.any()


@pytest.mark.parametrize("sr", [22050, 44100])
def test_repeat_hammer_preserves_pitch_and_read_only_bank(sr):
    t = np.arange(sr*2)/sr
    samples = (.17*np.sin(440*2*np.pi*t) + .03*np.sin(1320*2*np.pi*t))[:, None].astype(np.float32)
    frozen = samples.copy()
    samples.setflags(write=False)
    bank = {"grand": {69: {0: ["same"], 1: ["same"]}}}
    def read(*_):
        return samples

    events = [(0., 69, 76, .31, None), (1.2, 69, 76, .31, None)]
    y = C.perform("grand", events, sr, round(sr*2.4), 0, (), bank, read, session._piano_release, T.piano_image)
    assert np.array_equal(samples, frozen)
    assert not np.array_equal(y[:sr], y[round(sr*1.2):round(sr*2.2)])
    assert abs(np.argmax(abs(np.fft.rfft(y[:sr, 0])))-440) <= 2
    assert not y[round(1.1*sr):round(1.2*sr)].any()
    assert np.max(np.abs(y[:2])) == 0
