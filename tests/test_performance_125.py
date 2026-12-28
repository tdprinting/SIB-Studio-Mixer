"""Live singing, fretted replies and recorded instrument performances."""
import numpy as np
import pytest

from sib_studio.core.beatgen import (engine as E, performance, refrain, session, singing,
                                     texture, vocal_phrasing, vocal_takes)


def test_pitch_matching_avoids_the_recorded_breath_inside_a_vowel():
    # The best pitch match in the open vowel can straddle a real mid-scale breath.
    _, _, f0 = singing._recording("open")
    rests = vocal_takes.rests("open")
    assert len(rests) > 1
    clock = np.arange(0., .8, .002)
    pitch = np.interp(clock+rests[0]-.24, np.arange(len(f0))*.005, f0)
    start = singing._window(pitch, clock, f0, "open", rests)
    assert all(r < start or r > start+clock[-1] for r in rests)


def song(name="Rain Check", seed=437910839):
    bp = next(p for p in E.BEAT_PRESETS if p["name"].endswith(name))
    opts = {k:bp[k] for k in ("idea", "bpm", "style", "flow", "chord_rhythm")}
    return E.make_plan(**opts, humanize=.38, seed=seed, root=6, scale="minor",
                       custom_sections=[["Hook", 8, 1., E.PARTS], ["Verse", 4, .7, E.PARTS]])


@pytest.mark.parametrize("sr", [12000, 44100, 48000])
def test_pitch_clock_preserves_real_time_and_reaches_note(sr):
    rate = 44100
    x = np.arange(rate)/rate
    # A decaying vowel with a small second harmonic, held on A4.
    y = ((1-.7*x)*(np.sin(x*2*np.pi*440)+.16*np.sin(x*2*np.pi*880))).astype("f")
    copy = y.copy()
    clock = np.arange(0., .81, .002)
    pitch = np.zeros_like(clock)+69.
    for offset in (-4., 0., 4.):
        z = vocal_takes.resing(y, rate, clock, pitch, pitch+offset, round(.8*sr), sr)
        assert len(z) == round(.8*sr) and np.isfinite(z).all()
        f = np.argmax(abs(np.fft.rfft(z*np.hanning(len(z)), n=sr)))
        assert abs(f-440*2**(offset/12)) <= 1
        assert np.std(z[-sr//10:]) < .65*np.std(z[:sr//10])
    np.testing.assert_array_equal(copy, y)


@pytest.mark.parametrize("name", ["Rain Check", "Low Ceiling", "Exit Signs"])
def test_singer_breaths_layers_and_recall(name, tmp_path):
    p = song(name)
    assert vocal_takes.active(p)
    score, bars = E.arrange(p)
    notes = singing.perform(p, score["counter"])[0]
    step = 15/p["bpm"]
    line = [n for n in notes if n[-1]=="lead"]
    if name != "Exit Signs":
        assert any(group[0][0]<16<=group[-1][0] for group in singing._phrases(line, step))
    assert all(t>=0 and d>0 and t+d<=16*bars+.001 for t,d,*_ in notes)
    args = (notes, step, 16*bars*step, 16000)
    mix = singing.render(p,*args)
    assert np.isfinite(mix).all() and np.std(mix) > .005
    layers = {k:singing.render(p,*args,only=k) for k in refrain.available(p)}
    np.testing.assert_allclose(mix, sum(layers.values()), atol=2e-7)
    off = vocal_phrasing.switch(p,"live",False)
    assert not vocal_takes.active(off)
    assert np.std(mix-singing.render(off,*args)) > .003
    assert not vocal_takes.active(dict(p, edited_parts=["counter"]))
    old = dict(p, design={k:v for k,v in p["design"].items() if k!="performance"})
    assert not vocal_takes.active(old)
    assert E.reusable_units(old,p,score,score,[],{"counter":mix}) == {}
    E.save_plan_json(p,tmp_path/"song.json")
    again = E.load_plan_json(tmp_path/"song.json")
    y = E.render_raw(again,16000,parts=["counter"])[0]["counter"]
    np.testing.assert_array_equal(y,mix)


def test_real_mic_has_air_and_the_player_respects_manual_notes():
    p = song()
    sr = 24000
    t = np.arange(sr)/sr
    x = np.column_stack([np.sin(2*np.pi*t*6100)]*2).astype("f")
    clean = texture.print_part(x, sr, p, "counter")
    dark = texture.print_part(x, sr, vocal_phrasing.switch(p,"live",False), "counter")
    assert np.std(clean) > 2*np.std(dark)
    notes = [(16,8,k,81) for k in (48,52,55,59)]
    a = performance.perform(p,"chords",notes)[0]
    assert 0 < (a[-1][0]-a[0][0])*15/p["bpm"] < .05
    assert performance.perform(dict(p,edited_parts=["chords"]),"chords",notes)[0] == notes
    assert performance.perform(dict(p,humanize=0),"chords",notes)[0] == notes
    assert a == performance.perform(p,"chords",notes)[0]


@pytest.mark.parametrize("sound", ["grand","harp","strings","stage73"])
def test_expressive_player_never_alters_sample_cache(sound):
    events = [(0,65,67,.56,None), (.58,65,79,.6,None)]
    def play(enabled):
        return session.play(sound,events,16000,32000,expressive=True,natural=enabled)
    before = play(False)
    after = play(True)
    assert np.std(after-before) > .0001 and np.isfinite(after).all()
    np.testing.assert_array_equal(after, play(True))
    np.testing.assert_array_equal(before, play(False))


def test_steady_guitar_slides_only_between_real_attacks():
    p = song()
    notes = [(0, 2, 63, 80), (2, 4, 66, 81), (64, 5, 70, 80)]
    take = performance.perform(p, "melody", notes)[0]
    assert take[1][4].mode == "slide"
    assert take[0][4].mode != "slide" and take[2][4].mode != "slide"
    bypass = dict(p, guitar=dict(p["guitar"],slides=False))
    assert all(n[4].mode != "slide" for n in performance.perform(bypass,"melody",notes)[0])
