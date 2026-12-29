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


@pytest.mark.parametrize("words,regular,last", [
    ("no gap before the hooks, one beat of silence before the final hook", 0, 4),
    ("half a beat of silence into each chorus", 2, 2),
    ("2-beat break only before the final chorus", 0, 8),
    ("a beat of silence before every hook, no pause before the last hook", 4, 0),
    ("a half-beat pause before the hooks, a two beat rest into the final chorus", 2, 8),
    ("1.5 beat break into each chorus, one beat of space before the final chorus", 6, 4),
    ("a half beat pause into the hooks, 1½-beat break before the final hook", 2, 6),
])
def test_break_directions_follow_the_return_through_edits_and_recall(words, regular, last, monkeypatch):
    from sib_studio.core.beatgen import producer
    monkeypatch.setattr("random.randrange", lambda *a: 5044)
    p = E.make_plan("atmospheric rap, "+words, flow="auto", seed=1042)
    assert p["length"] == "auto_song" and p["idea"].endswith(words)
    for q in (p, producer.set_intro(p, 8), E.deserialize_plan(E.serializable_plan(p)),
              E.reroll(p, "melody"), E.reroll(p, "drums")):
        form = E.sections(q)
        gaps = studio_depth.breaks(q, form)
        hooks = [i for i,row in enumerate(form) if row[0] == "Hook"]
        assert len(hooks) >= 2
        for i, (role, *_) in enumerate(form):
            expected = last if i+1 == hooks[-1] else regular
            assert gaps[i] == (expected if i+1 in hooks and role in ("Verse","Pre-Hook","Bridge") else 0)
        assert sum(gaps) == sum(end-stop for stop,end,_ in studio_depth.hook_rests(q, form))


def test_a_break_request_is_separate_from_the_genre_players_and_groove():
    cue = "hard trap, a beat of silence before the last hook"
    p = E.make_plan(cue, seed=4612)
    assert p["length"] == "auto_song"
    assert E.parse_idea(cue) == E.parse_idea("hard trap")
    assert E.suggested_length(cue+", eight-bar loop") == "loop8"
    fixed = E.make_plan("country shuffle, a beat of silence before the last hook", seed=6111,
                        transitions={"hook_drop_beats": .5, "final_hook_drop_beats": 2.})
    assert studio_depth.drop_steps(fixed) == 2 and studio_depth.drop_steps(fixed, final=True) == 8
    for name in ("country shuffle", "country radio", "country ballad"):
        acoustic = E.make_plan(name, seed=6111)
        assert not any(studio_depth.breaks(acoustic, E.sections(acoustic)))


def test_automatic_breaks_vary_in_tempo_and_respect_explicit_values():
    for name, bpm in (("after hours", 77), ("psychedelic trap", 148)):
        plans = [E.make_plan(name, seed=1040+i, bpm=bpm, flow="auto") for i in range(12)]
        lengths = {(studio_depth.drop_steps(p), studio_depth.drop_steps(p, final=True)) for p in plans}
        assert len(lengths) >= 2
        assert all(a <= b <= (2 if bpm < 100 else 4) for a,b in lengths)
        assert any(a < b for a,b in lengths)
        for p in plans:
            q = E.make_plan(name, seed=p["seed"], bpm=bpm, flow="auto", transitions={"hook_drop_beats": 0.})
            assert not any(studio_depth.breaks(q, E.sections(q)))
            assert "final_hook_drop_beats" not in q["transitions"]
            assert q["sounds"] == p["sounds"] and q["progression"] == p["progression"]
            assert E.sections(p) == E.sections(q)


def test_final_return_uses_one_clock_for_stems_tape_swells_and_auditions():
    p = song(0., environment="off")
    p["custom_sections"] = [["Verse", 4, .7, E.PARTS], ["Hook", 4, 1., E.PARTS],
                            ["Bridge", 4, .6, E.PARTS], ["Hook", 4, 1., E.PARTS]]
    p["transitions"].update(bridge_tape_stop=True)
    q = dict(p, transitions=dict(p["transitions"], final_hook_drop_beats=1.5))
    form = E.sections(q)
    assert list(studio_depth.hook_rests(q, form)) == [(186, 192, False)]
    assert {"chords","melody","counter"} <= E.performance_changes(p, q)
    for name, expected in (("Verse", []), ("Bridge", [(58, 64, True)])):
        view = compare.excerpt_plan(q, compare.passages(q)[name])
        assert list(studio_depth.hook_rests(view, E.sections(view))) == expected
    sr, step = 12000, 15./q["bpm"]
    score, n = E.arrange(q)
    assert n == 16
    for line in score.values():
        assert not [t for t,*_ in line if 186 <= t < 192]
    units = E.render_units(q, sr, arranged=(score,n))
    fx = mixing.transition_track(q, form, step, max(map(len, units.values())), sr)
    start, stop = round(186*step*sr), round(192*step*sr)
    assert np.std(fx[start-sr//2:start]) > .0001 and not fx[start:stop].any()
    recording = E.recording_mix(q, units, fx, sr)
    assert np.std(recording[round(61*step*sr):round(64*step*sr)]) > .001
    assert not recording[start:stop].any()
    assert np.std(recording[stop:stop+sr//10]) > .01
    for layer in E.aligned_stems(q, units, fx, sr).values():
        assert not layer[start:stop].any()
    master = E.master_from_processed(q, units, fx, sr, step)
    assert np.std(master[start+sr//6:stop-sr//100]) < .0001
