"""A requested pre-hook drop must make it through the effects and export paths."""
import numpy as np
import pytest

from sib_studio.core.beatgen import compare, engine as E, mixing, songcraft, studio_depth


def song(drop, **kw):
    return E.make_plan("full psychedelic trap with prism pluck, chopped drift pad and a sung hook",
                       seed=731, bpm=141, transitions={"hook_drop_beats": drop},
                       custom_sections=[["Verse", 4, .74, E.PARTS], ["Hook", 4, 1., E.PARTS]], **kw)


@pytest.mark.parametrize("drop", [.5, 1., 2.])
@pytest.mark.parametrize("kit", ["kit:melodic_trap", "kit:sib"])
def test_wash_and_cymbal_pickup_finish_before_the_drop(drop, kit):
    plan = song(drop, sounds={"drums":kit}, environment="off")
    sr, step = 12000, 15./plan["bpm"]
    sections = E.sections(plan)
    frame = round(64*step*sr)
    stop = round((64-4*drop)*step*sr)
    fx = mixing.transition_track(plan, sections, step, 2*frame, sr)
    assert np.std(fx[stop-sr//2:stop]) > .0001
    assert not fx[stop:frame].any()
    raw = np.ones_like(fx)*.12
    printed = mixing.apply_section_sweeps(raw, sr, plan, sections, step)
    assert not printed[stop:frame].any()
    assert np.all(printed[:stop-sr//20] == raw[:stop-sr//20])
    assert np.all(printed[frame+sr//500:] == raw[frame+sr//500:])
    assert np.max(np.abs(np.diff(printed[:, 0]))) < .02
    assert np.all(raw == .12)
    for bypass in (songcraft.change(plan, "studio_depth", False), song(0)):
        np.testing.assert_array_equal(mixing.apply_section_sweeps(raw, sr, bypass, sections, step), raw)


def test_pre_hook_stop_is_the_same_in_master_numbered_stems_and_fast_remix():
    p = song(1., environment="rain")
    sr, step = 12000, 15./p["bpm"]
    raw, ev = E.render_raw(p, sr)
    master, layers = E.mixdown(p, raw, ev, sr, step, return_stems=True)
    unit = E.process_stems(p, raw, ev, sr, step, False)
    fx = mixing.transition_track(p, E.sections(p), step, len(master), sr)
    quick = E.master_from_processed(p, unit, fx, sr, step)
    export = E.aligned_stems(p, unit, fx, sr)
    assert "fx" in layers and layers.keys() == export.keys()
    stop, frame = round(60*step*sr), round(64*step*sr)
    for k, y in layers.items():
        assert not y[stop:frame].any()
        np.testing.assert_allclose(y, export[k], atol=1.e-6)
    np.testing.assert_allclose(quick, master, atol=1.e-6)
    # Let the high-pass filter settle and leave space for limiter lookahead.
    assert np.std(master[stop+sr//6:frame-sr//100]) < .0001
    assert np.std(master[frame:frame+sr//10]) > .02


def test_verse_audition_wraps_no_tail_into_a_closed_rest():
    p = song(2.)
    plan = compare.excerpt_plan(p, compare.passages(p)["Verse"])
    assert list(studio_depth.hook_rests(plan, E.sections(plan))) == [(56, 64, True)]
    sr, step = 12000, 15./p["bpm"]
    frame = round(64*step*sr)
    x = np.ones((frame+sr,2), dtype="f")
    out = mixing.apply_section_sweeps(x, sr, plan, E.sections(plan), step)
    assert not out[round(56*step*sr):].any()
    plans = [dict(p, take="Hook"), dict(song(0.), take="Space")]
    closed, open_ = compare.render(plans, "Verse", sr)
    assert np.std(closed[-sr//4:]) < .0001
    assert np.std(open_[-sr//4:]) > .001


def test_a_short_custom_section_cannot_steal_earlier_bars_for_its_pickup():
    q = dict(song(4.), custom_sections=[
        ["Hook", 4, 1., E.PARTS], ["Pre-Hook", 1, .74, E.PARTS], ["Hook", 4, 1., E.PARTS]])
    form = E.sections(q)
    assert list(studio_depth.hook_rests(q, form)) == [(64, 80, False)]
    sr, step = 12000, 15./q["bpm"]
    fx = mixing.transition_track(q, form, step, round(144*step*sr), sr)
    assert not fx.any()


def test_tape_slowdown_ends_at_the_start_of_a_requested_two_beat_rest():
    p = song(2.)
    form = [("Bridge", 2, .6, E.PARTS), ("Hook", 4, 1., E.PARTS)]
    sr, step = 12000, .125
    t = np.arange(96*sr//8)/sr
    dry = np.repeat(np.sin(2*np.pi*380*t)[:, None], 2, axis=1).astype("f")
    normal = mixing.apply_section_sweeps(dry, sr, p, form, step)
    q = dict(p, transitions=dict(p["transitions"], bridge_tape_stop=True))
    brake = mixing.apply_section_sweeps(dry, sr, q, form, step)
    np.testing.assert_array_equal(normal[:sr*2], brake[:sr*2])
    assert np.std((brake-normal)[sr*2:sr*3]) > .5
    assert not brake[sr*3:sr*4].any()
    np.testing.assert_array_equal(normal[sr*4:], brake[sr*4:])
    fx = mixing.fx_track(form, step, len(dry), sr, 2, rests=studio_depth.hook_rests(q, form))
    assert not fx[sr*3:sr*4].any() and np.std(fx[4*sr:4*sr+sr//10]) > .025
