"""Clicks at a bar boundary and at the paused position are different faults."""
import numpy as np
import pytest

from sib_studio.core import analysis
from sib_studio.core.beatgen import compare, engine as E, mixing, songcraft


@pytest.mark.parametrize("sr", (8000, 24000, 44100, 48000, 96000))
def test_looping_a_section_smooths_only_the_real_join_even_after_pause(sr):
    step = 15/139.7
    lo,hi = (round(n*step*sr) for n in (16,80))
    n = hi-lo
    song = np.random.default_rng(4).normal(0, .12, (hi+1,2)).astype("f")
    source = song.copy()
    whole = compare.section_loop(song, sr, lo, hi, lo)
    assert len(whole) == n and whole.dtype == np.float32
    assert not whole[0].any() and not whole[-1].any()
    assert np.max(abs(whole[1])) < .04 and np.max(abs(whole[-2])) < .002
    head, tail = round(.001*sr), round(.005*sr)
    np.testing.assert_array_equal(whole[head:-tail], song[lo+head:hi-tail])
    for offset in (1, 3, head//2, n//2, n-2, n):
        resumed = compare.section_loop(song, sr, lo, hi, lo+offset)
        np.testing.assert_array_equal(resumed, np.roll(whole, -offset, axis=0))
    # An entire printed loop can be rotated without a second set of fades.
    np.testing.assert_array_equal(compare.section_loop(whole,sr,0,n,7), np.roll(whole,-7,axis=0))
    np.testing.assert_array_equal(song,source)


@pytest.mark.parametrize("sr", (12000,44100))
def test_printed_edges_are_linear_preserve_the_tail_and_leave_old_beats_alone(sr):
    p = E.make_plan("dark melodic trap",length="loop",seed=110,bpm=127.3,flow="auto")
    assert mixing.smooth_print(p)
    old = dict(p, design={k:v for k,v in p["design"].items() if k!="loop_edges"})
    sps = 15/p["bpm"]
    n = round(64*sps*sr)
    x = np.full((n+sr//4,2),.2,"f")
    y = np.full_like(x,-.1)
    original = x.copy()
    def finish(a, plan=p, **kw):
        return mixing.finish_length(a,sr,plan,E.sections(plan),sps,**kw)
    printed = finish(x)
    assert len(printed) == n and not printed[[0,-1]].any()
    assert printed[round(sr*.002),0] == np.float32(.4)
    assert printed[n//2,1] == np.float32(.2)
    np.testing.assert_array_equal(finish(x+y),printed+finish(y))
    before = finish(x,old)
    np.testing.assert_array_equal(finish(x,final=False),before)
    np.testing.assert_array_equal(finish(x,songcraft.change(p,"studio_depth",False)),before)
    assert before[0,0] == np.float32(.4) and before[-1,1] == np.float32(.2)
    assert finish(x,dict(p,custom_sections=[["Verse",4,1.,E.PARTS]])) is x
    np.testing.assert_array_equal(x, original)


def test_real_loop_stems_master_and_converted_recording_share_the_boundary():
    p = E.make_plan("late night rap instrumental with a guitar and deep 808",
                    seed=9532,bpm=137.25,flow="float",length="loop8")
    sr = 16000
    units = E.render_units(p,sr)
    step = 15/p["bpm"]
    stems = E.aligned_stems(p,units,None,sr)
    master = E.master_from_processed(p,units,None,sr,step)
    for x in [master, *stems.values()]:
        assert len(x) == round(128*step*sr)
        assert np.isfinite(x).all() and not x[[0,-1]].any()
    assert analysis.true_peak_db(master,sr) <= -1.399
    for rate in (sr, 12000, 44100):
        wav = E.recording_mix(p,units,None,sr,output_sr=rate)
        assert len(wav) == round(128*step*rate)
        assert not wav[[0,-1]].any()
        assert analysis.true_peak_db(wav,rate) <= -6.
        if rate==sr:
            # Buses and recording version use a common linear gain.
            full = sum(stems.values())
            np.testing.assert_allclose(wav, full*(abs(wav).max()/abs(full).max()), atol=5.e-7)
