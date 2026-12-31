"""The latest steel player uses a clean electric, with the same written melody."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import engine, guitar, pedal_steel, performance, session, songcraft


NOTES = [(0., 6.4, 64, 79), (6.4, 4., 69, 72), (15., 2.8, 61, 70)]


def _plan():
    p = engine.make_plan("country ballad instrumental with pedal steel, steel-string guitar and piano",
                         seed=477, scale="major", root=7, bpm=84, length="loop8", humanize=.41,
                         focused=True, density="balanced")
    assert p["design"]["country_performance"] == 1
    return p


def _take(plan, part="melody"):
    return performance.perform(plan, part, NOTES)[0]


def _legacy(plan):
    old = deepcopy(plan)
    old["design"].pop("country_performance")
    return old


@pytest.mark.parametrize("part", ["melody", "counter"])
def test_steel_recall_and_edit_ownership(part):
    p = _plan()
    if part == "counter":
        sounds = p["sounds"]
        sounds["melody"], sounds["counter"] = sounds["counter"], sounds["melody"]
    current, old = _take(p, part), _take(_legacy(p), part)
    assert [n[:4] for n in current] == [n[:4] for n in old]
    assert all(n[4].round_pickup for n in current)
    assert all(not n[4].round_pickup for n in old)
    assert _take(engine.deserialize_plan(engine.serializable_plan(p)), part) == current
    for edited in (dict(p, edited_parts=[part]), dict(p, humanize=0), songcraft.change(p, "studio_depth", False)):
        assert _take(edited, part) == NOTES
    assert not any(n[4].depth or n[4].mode == "pedal" for n in _take(guitar.change(p, "bends", False), part))
    assert not any(n[4].mode == "gliss" for n in _take(guitar.change(p, "slides", False), part))


def test_steel_pedal_and_continuous_slide_match_midi_expression():
    p = _plan()
    pedal, slide, pluck = (n[4] for n in _take(p))
    previous = _take(_legacy(p))
    assert pedal.mode == "pedal" and 0 < pedal.depth < previous[0][4].depth
    assert slide.mode == "gliss" and slide.start == -5 and slide.contact == 0
    assert slide.speed < previous[1][4].speed
    assert 0 < pedal.contact < pluck.contact < 1 and pluck.swell < pedal.swell
    for touch in (pedal, slide, pluck):
        messages = []
        pedal_steel.midi_swell(messages, 2, 0, 512, touch, 1000)
        ticks = np.array([msg[0] for msg in messages[:-1]])
        pedal_curve = pedal_steel._volume(ticks/1000., touch.swell, touch.contact)
        assert [msg[2][2] for msg in messages[:-1]] == list(np.rint(pedal_curve*127))
        assert messages[-1][2] == bytes([0xb2, 11, 127])


@pytest.mark.parametrize("sr", [12000, 24000, 44100])
def test_steel_keeps_the_pick_and_rounds_the_held_e4(sr):
    p = _plan()

    def render(plan):
        _, _, pitch, velocity, touch = _take(plan)[0]
        audio = session.play("pedalsteel", [(0., pitch, velocity, 1.15, touch)], sr, round(1.56*sr))
        assert np.isfinite(audio).all() and audio.dtype == np.float32
        assert audio[round(1.2*sr):].any() and not audio[round(1.4*sr):].any()
        mono = audio.mean(axis=1)
        body = mono[round(.38*sr):round(.63*sr)]
        power = abs(np.fft.rfft(body*np.hanning(len(body)), n=sr))**2
        first, second, third = (power[i-13:i+14].sum() for i in (330, 659, 989))
        pick = np.std(mono[round(.005*sr):round(.026*sr)])
        return first/(second+third), pick/np.std(body), np.std(mono)

    tone, pick, level = render(p)
    old_tone, old_pick, old_level = render(_legacy(p))
    assert tone > 1 > old_tone
    assert .55 < pick < 1.6 and pick > old_pick*2
    assert .70 < level/old_level < 1.30


def test_steel_preview_keeps_the_same_recorded_stroke_and_supports_old_banks():
    sr = 16000
    touch = _take(_plan())[0][4]
    events = [(i*1.25, 64, 85, .8, touch) for i in range(3)]
    index = session._players()

    def play(bank, first, frames):
        notes = [(t-first*1.25, *row) for t, *row in events]
        return pedal_steel.play(notes, sr, frames, bank, session._stroke, session._wave, first=first)

    full = play(index, 0, 4*sr)
    for i in (1, 2):
        start = round(i*1.25*sr)
        preview = play({"clean": index["clean"]}, i, round(1.1*sr))
        np.testing.assert_array_equal(preview, full[start:start+len(preview)])
        # Cropping inside the attack still applies the 26 ms end fade.
        front = play({"clean": index["clean"]}, i, sr//10)
        before_fade = len(front)-round(.026*sr)
        np.testing.assert_array_equal(front[:before_fade], preview[:before_fade])
        assert not front[-1].any()
    fallback = play({"twang": index["twang"]}, 1, sr)
    assert np.std(fallback) > .02 and np.isfinite(fallback).all()
