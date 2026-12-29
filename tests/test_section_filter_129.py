"""Section filter motion on held tones, shortlists and individual exported parts."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core import dsp, render_dsp
from sib_studio.core.beatgen import compare, engine as E, mixing


def session(**opts):
    form = [["Intro", 8, .62, E.PARTS], ["Bridge", 8, .65, E.PARTS],
            ["Hook", 4, 1., E.PARTS], ["Outro", 8, .5, E.PARTS]]
    return E.make_plan("psychedelic trap beat switch with a deep 808", seed=4362, bpm=120,
                       length="auto_song", custom_sections=form,
                       transitions=dict(dict(bridge_tape_stop=True, hook_drop_beats=1.), **opts))


def quadrature(hz,sr,frames):
    phase = np.arange(frames)*2*np.pi*hz/sr
    return np.column_stack((np.cos(phase),np.sin(phase))).astype("f")


@pytest.mark.parametrize("sr", [8000,12000,24000,44100,48000])
@pytest.mark.parametrize("hz", [49.,445.,3140.])
def test_continuous_cutoff_has_no_steps_in_the_envelope_of_a_held_tone(sr,hz):
    x = quadrature(hz,sr,round(sr*2.4))
    high = min(sr*.46,16000)
    def change(y):
        phase = np.exp(-2j*np.pi*hz*np.arange(len(y))/sr)
        transfer = (y[:,0]+1j*y[:,1])*phase
        return max(abs(np.diff(transfer[sr//10:-sr//10])))
    old = dsp.filter_sweep(x,sr,"lowpass",900,high)
    with render_dsp.rendering():
        y = mixing._passage_filter(x,sr,900.,high)
    assert np.isfinite(y).all() and y.dtype == np.float32
    assert change(y) < .03*change(old)
    assert np.mean(abs(old-y)) < .025
    if hz == 3140.:
        assert np.std(y[-sr//8:]) > 6*np.std(y[:sr//8])
    else:
        assert np.std(y) == pytest.approx(np.std(x), rel=.035)


@pytest.mark.parametrize("role", ["Intro", "Intro ending", "Bridge", "Bridge ending", "Outro", "Outro ending"])
def test_excerpt_uses_the_correct_part_of_the_full_sweep_and_brake(role):
    p = session()
    original = deepcopy(p)
    sr,sps = 12000,.125
    step = round(sps*sr)
    sections = E.sections(p)
    base = quadrature(3250., sr, round(28*16*step+sr*2.5))*.38
    full = mixing.apply_section_sweeps(base,sr,p,sections,sps)
    region = compare.passages(p)[role]
    view = compare.excerpt_plan(p,region)
    assert view["_audition"]["sweep_bars"] == 8
    loop = dict(view, loop_bars=4, custom_sections=None,
                _audition=dict(view["_audition"],role=region[1][0]))
    a = region[0]*step
    b = a+64*step
    clip = base[a:b+round(2.5*sr)].copy()
    for plan in (view,loop):
        rendered = mixing.apply_section_sweeps(clip,sr,plan,E.sections(plan),sps)
        heard = rendered[:b-a]
        np.testing.assert_allclose(heard[sr//30:], full[a+sr//30:b], atol=3.e-6)
        assert not np.allclose(heard,clip[:b-a])
        if role == "Bridge ending":
            assert not rendered[60*step:].any()
            assert np.std(heard[52*step:60*step]-clip[52*step:60*step]) > .16
        elif role == "Outro ending":
            assert not rendered[-1].any()
    assert p == original and "_audition" not in E.serializable_plan(view)


def test_sweeps_recombine_on_the_exact_stem_clock_and_keep_user_bypasses():
    p = session()
    assert p["design"]["smooth_sweeps"] == 1
    sr = 12000
    step = sr*.125
    form = E.sections(p)
    n = round(28*16*step+sr*2.5)
    lead = quadrature(3910.,sr,n)*.13
    chord = quadrature(183.,sr,n)*.35
    def print_mix(x, plan=p):
        return mixing.apply_section_sweeps(x,sr,plan,form,.125)
    dry = lead+chord
    saved = dry.copy()
    after = print_mix(dry)
    np.testing.assert_array_equal(saved,dry)
    np.testing.assert_allclose(after,print_mix(lead)+print_mix(chord),atol=5.e-7)
    a = round(128*step)
    np.testing.assert_array_equal(dry[:a],print_mix(dry,session(intro_sweep=False))[:a])
    no_brake = print_mix(dry,session(bridge_tape_stop=False))
    np.testing.assert_array_equal(after[:round(244*step)],no_brake[:round(244*step)])
    assert not np.allclose(after,no_brake)
    old = deepcopy(p)
    del old["design"]["smooth_sweeps"]
    previous = print_mix(dry,old)
    assert not np.array_equal(previous[:a],after[:a])
    np.testing.assert_array_equal(previous[:a-sr//4],
        dsp.filter_sweep(dry[:a],sr,"lowpass",900.,.46*sr)[:a-sr//4])
    np.testing.assert_array_equal(after,print_mix(dry,E.deserialize_plan(E.serializable_plan(p))))


def test_no_song_processing_on_true_loops_and_no_spurious_brake_on_a_last_bridge():
    p = session(hook_drop_beats=0.)
    x = quadrature(3400.,12000,12000*8)
    loop = dict(p,length="loop",custom_sections=None,loop_bars=4)
    assert mixing.apply_section_sweeps(x,12000,loop,E.sections(loop),.125) is x
    end = dict(p,custom_sections=[["Bridge",4,.7,E.PARTS]])
    region = compare.passages(end)["Bridge"]
    view = compare.excerpt_plan(end,region)
    y = mixing.apply_section_sweeps(x,12000,view,E.sections(view),.125)
    assert y[-1,0] == x[-1,0] and np.std(y[-120:]) > .6
