"""The player and section pickups that shape the 1.31 arrangements."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core import dsp
from sib_studio.core.beatgen import (arrangement, engine as E, guitar, mixing, production_mix,
                                     sends, studio_depth, vocal_phrasing)


def song(voice=False):
    p = E.make_plan("late night melodic trap guitar", style="melodic_trap", root=0,
                    scale="minor", length="auto_song", seed=729, flow="float",
                    bpm=134, beat_vocals=voice, environment="off",
                    sounds={"drums": "kit:nightwire", "melody": "live:bridgegtr",
                            "chords": "live:grand", "bass": "live:pickbass"})
    if voice:
        p = E.voices.change(p, "refrain")
        p = vocal_phrasing.switch(p, "vary", True)
    return p


@pytest.mark.parametrize("sr", [12000, 24000, 44100, 48000])
def test_the_bridge_pickup_targets_this_takes_resonance_and_keeps_the_body(sr):
    t = np.arange(sr//2)/sr
    body = np.sin(t*2*np.pi*588)
    overtone = np.sin(t*2*np.pi*1764)
    def stroke(amount):
        x = (body + amount*overtone).astype(np.float32)*.15
        return np.stack((x, -x), axis=1)
    assert guitar._pickup_eq(stroke(.28), sr) is None
    assert guitar._pickup_eq(stroke(2.)[:int(.05*sr)], sr) is None
    assert guitar._pickup_eq(stroke(0)*0, sr) is None
    x = stroke(2.)
    y = dsp.sosfilt(guitar._pickup_eq(x, sr), x)
    assert np.array_equal(x, stroke(2.)) and y.dtype == np.float32
    assert np.array_equal(y[:,0], -y[:,1])
    def change(tone):
        return 20*np.log10(abs((y[:,0]@tone)/(x[:,0]@tone)))
    assert -5.3 < change(overtone) < -4.9 and -.35 < change(body) < .1
    medium = stroke(.7)
    z = dsp.sosfilt(guitar._pickup_eq(medium, sr), medium)
    assert -3 < 20*np.log10(abs((z[:,0]@overtone)/(medium[:,0]@overtone))) < -1.5


def test_pickup_eq_is_only_on_new_automatic_bridge_leads():
    p = song()
    def rounded(q):
        strokes, *_ = guitar.perform(q, "melody", [(0, 6, 74, 76)], (0., 1., 0.), .7)
        return strokes[0][-1].round_pickup
    assert rounded(p)
    assert not rounded(dict(p, edited_parts=["melody"]))
    assert not rounded(dict(p, guitar=dict(p["guitar"], fret_touch=0)))
    assert not rounded(dict(p, sounds=dict(p["sounds"], melody="live:clean")))


def test_the_player_mix_allows_quiet_keys_and_sits_a_loud_string_bass_back():
    p = song()
    sr = 12000
    section = [("Hook", 2, 1., set(E.PARTS))]
    def gain(plan, part, volume):
        y = (volume*np.sin(np.arange(sr*3)*2*np.pi*330/sr)).astype(np.float32)
        x = np.column_stack((y, y))
        production_mix.ride(x, sr, plan, part, section, 15/plan["bpm"])
        return 20*np.log10(x[:,0].std()/y.std())
    before = deepcopy(p)
    before["design"].pop("player_dynamics")
    assert gain(p, "chords", .008)-gain(before, "chords", .008) == pytest.approx(2.3, abs=.1)
    assert gain(p, "bass", .09)-gain(before, "bass", .09) == pytest.approx(-1.35, abs=.1)
    assert gain(p, "bass", .008) == pytest.approx(gain(before, "bass", .008))
    for part in ("bass", "chords"):
        assert gain(dict(p, edited_parts=[part]), part, .008) == pytest.approx(gain(before, part, .008))
    bass = dict(p["sounds"], bass="synth:808")
    assert gain(dict(p, sounds=bass), "bass", .09) == pytest.approx(gain(dict(before, sounds=bass), "bass", .09))


def test_the_intro_only_hints_at_the_sung_hook_and_leaves_the_lead_room():
    p = song(True)
    a = arrangement.Bar("Intro", 0, 2, 4, False, True, .5, 16)
    b = arrangement.Bar("Intro", 0, 3, 4, False, True, .5, 14)
    call = [(0, 6, 60, 78), (6, 4, 67, 85), (10, 6, 65, 90)]
    answer = [(0, 1.5, 65, 76), (1.5, 1.5, 63, 62), (3, 4.25, 65, 87)]
    entrance = vocal_phrasing.entrance
    hint = entrance(p, a, call, [])
    assert [n[:3] for n in hint] == [n[:3] for n in call[1:]]
    assert hint[-1][-1] < call[-1][-1]
    dest, = entrance(p, b, answer, [(0, 2.5, 70, 81)])
    assert dest[0] >= 3 and dest[2] == 65 and sum(dest[:2]) == pytest.approx(7.25)
    assert not entrance(p, b, answer, [(0, 9, 70, 81)])
    for q in (dict(p, edited_parts=["melody"]), dict(p, vocal_fit={"version": 2}),
              dict(p, design=dict(p["design"], sung_answers=0)),
              vocal_phrasing.switch(p, "vary", False)):
        assert entrance(q, a, call, []) == call
    assert p["counter"] and p["vocal_hook"].get("vary")


def test_the_singer_preserves_downbeats_and_leads_into_a_leap_only_on_the_final_return():
    p = song(True)
    def perform(notes, i=2, final=False):
        bar = arrangement.Bar("Hook", 2 if final else 0, i, 8, final, False, 1., 16)
        return vocal_phrasing.entrance(p, bar, notes, [])
    call = [(0, 6, 60, 78), (6, 4, 67, 85), (10, 6, 65, 90)]
    assert perform(call) == call
    assert perform(call, 0, True) == call
    turn = perform(call, final=True)
    assert turn[2:] == call[1:] and turn[1][2] == 65
    assert sum(turn[0][:2]) == turn[1][0] and sum(turn[1][:2]) == pytest.approx(6)
    repeat = [(0, 6, 63, 78), (6, 2, 65, 85), (8, 8, 63, 90)]
    assert perform(repeat, 0) == repeat
    delayed = perform(repeat)
    assert delayed[0][:2] == (2, 4) and delayed[1:] == repeat[1:]


def test_arrivals_coordinate_recorded_cymbals_and_reversed_chords_without_filling_the_stop():
    p = song()
    form = [(k, 2, .9, set(E.PARTS)) for k in ("Intro","Hook","Verse","Hook","Bridge","Hook")]
    choices = studio_depth.arrivals(p, form)
    assert len(set(choices.values())) == 3
    assert choices[3][0] == 0. and choices[3][-1] < choices[5][-1]
    assert choices == studio_depth.arrivals(deepcopy(p), form)
    legacy = dict(p, design=dict(p["design"], studio_pocket=0))
    for q in (legacy, dict(p, custom_sections=form), dict(p, vocal_fit={"version": 2})):
        assert not studio_depth.arrivals(q, form)
    assert not studio_depth.arrivals(p, form[:3])
    assert "chords" in E.performance_changes(legacy, p)
    sr, step = 12000, .1
    p["transitions"].update(hook_drop_beats=1., final_hook_drop_beats=1.)
    size = int(32*sr*step)
    x = np.zeros((size*6,2), np.float32)
    for i in (1,3,5):
        x[i*size:(i+1)*size] = np.sin(np.arange(size)*2*np.pi*380/sr)[:, None]
    studio_depth._swell(x, sr, p, form, sr*step)
    assert np.any(x[:size]) and not np.any(x[2*size:3*size]) and np.any(x[4*size:5*size])
    fx = mixing.transition_track(p, form, step, len(x), sr)
    for i in (3,5):
        stop = i*size-int(4*sr*step)
        assert not np.any(fx[stop:i*size]) and np.any(fx[stop-sr//2:stop])
        assert not np.any(x[stop:i*size])
    for kit in ("kit:nightwire", "kit:sib"):
        off = sends.change(dict(p, sounds=dict(p["sounds"], drums=kit)), reverse=False)
        assert mixing.transition_track(off, form, step, len(x), sr) is None
