"""Tempo-aligned resampling of the current performance, on explicit request."""
from copy import deepcopy
import json

import numpy as np
import pytest

from mobile import studio
from sib_studio.core.beatgen import (director_chops as cuts, director_commands as words,
                                     director_moves as moves, drums, engine, workstation)


@pytest.fixture(scope="module")
def tune():
    p, = workstation.compose(False, style="trap", director="auto", seed=7294,
                             idea="Full dark trap song.", length="auto_song")
    return p


@pytest.mark.parametrize("cue,amount", list(zip(workstation.CUES["Resample"], (1, 2, 3), strict=True)))
def test_generation_and_audition_use_the_same_reversible_tools(cue, amount):
    opts = dict(style="trap", director="auto", seed=7294, idea="Dark trap song. "+cue+".")
    p, = workstation.compose(False, **opts)
    assert not engine.voices.active(p) and p["ambience"]["scene"] == "off"
    assert p["length"] == "auto_song"
    book = p["directions"]
    orig = moves.undo(p)
    assert "directions" not in orig
    assert len(book["moves"]) == 1
    m, = book["moves"]
    assert m["action"] == "chop" and m["lane"] == "melody" and m["amount"] == amount
    assert m["slices"] and all(any(i in range(a, b) for a, b in m["windows"]) for i, *_ in m["slices"])
    checked, info = moves.propose(orig, cue)
    assert info["first"] == m["slices"][0][0] and checked["directions"] == book
    assert engine.arrange(p) == engine.arrange(orig)
    assert moves.propose(p, "undo")[1]["first"] == info["first"]
    wire = json.loads(json.dumps(engine.serializable_plan(p)))
    assert studio.read_plan(wire)["directions"] == book
    phone, = studio.compose(dict(options=opts))
    assert phone["directions"] == book
    with pytest.raises(ValueError, match="same"):
        moves.propose(p, cue)
    reset = moves.apply(p, "Remove sample cuts from lead")
    assert not cuts.curve(reset["directions"]["moves"], "melody")
    assert moves.undo(reset) == p
    assert moves.propose(reset, "undo")[1]["first"] == info["first"]


@pytest.mark.parametrize("text", [
    "Scratch the lead in the first hook, no effects", "Never chop the lead", "Chopped vocal",
    "DJ scratch answers", "Chop the lead in scripts", "Dry mix. Pitch drop on the lead in hooks",
    "I want to try sampling", "No pitch drops. Pitch drop on the lead in hooks"])
def test_no_implicit_resampling(text):
    assert cuts.request(text) is None


def test_does_not_override_a_requested_rest_or_a_hand_edited_lane(tune):
    section = engine.sections(tune)
    move = words.parse(tune, section, "Stutter the lead in bar 2")
    assert move == dict(action="chop", lane="melody", amount=1, windows=[[1, 2]])
    assert words.parse(tune, section, "Pitch drop on the chords in the intro")["amount"] == 2
    m = dict(move, slices=[[1, 0, 14]])
    assert cuts.curve([m], "melody") == {1: (0, 14, 1)}
    stop = dict(action="stop", lane="all", windows=[[1, 2]], amount=4)
    assert not cuts.curve([m, stop], "melody")
    assert cuts.curve([dict(m, slices=[[1, 0, 6]]), stop], "melody")
    assert not cuts.curve([m, dict(stop, action="mute", lane="melody")], "melody")
    assert not cuts.curve([m], "counter")
    with pytest.raises(ValueError, match="instrumental"):
        moves.propose(dict(tune, edited_parts=["melody"]), "Scratch the lead in hooks")
    for lane in ("snare", "bass", "all"):
        with pytest.raises(ValueError):
            words.parse(tune, section, "Chop "+lane+" in the intro")
    with pytest.raises(ValueError):
        moves.propose(tune, "Scratch the lead and mute the melody in hooks")


def test_choose_real_attack_leave_other_notes_and_silences_clear(tune):
    form = [("Verse", 4, .8, {"melody", "counter", "drums"})]
    events = {"drums": [(4, "snare", 92), (20, "snare", 92)],
              "melody": [(0, 1.3, 66, 85), (16, 1.4, 66, 83), (32, 15.8, 64, 90)],
              "counter": [(4, 12, 56, 72), (16, 16, 57, 80)], "chords": [], "bass": []}
    m = dict(action="chop", lane="melody", amount=3, windows=[[0, 4]])
    saved, changed = cuts.write(tune, form, events, [], m)
    assert saved["slices"] == [[0, 0, 2]] and changed == [0]
    events["melody"][0] = (0, 3.4, 66, 85)
    with pytest.raises(ValueError, match="gap"):
        cuts.write(tune, form, events, [], m)
    assert "slices" not in m


@pytest.mark.parametrize("bad", [None, [], [[-1, 0, 3]], [[0, 1, 3]], [[1, 0, 15]], [[1, 10, 11]],
                                [[1, 7, 3]], [[True, 0, 2]], [[1, 0., 2]], [[1, 0, 2], [1, 4, 8]]])
def test_saved_edits_validate_their_own_clock(bad):
    m = dict(action="chop", lane="chords", amount=1, windows=[[1, 3]], slices=bad)
    with pytest.raises(ValueError):
        moves.check(dict(version=1, moves=[m], form=[["Verse", 4]]))


@pytest.mark.parametrize("mode", (1, 2, 3))
@pytest.mark.parametrize("rate,bpm", ((12000, 152.), (24000, 119.7), (44100, 90.)))
def test_rendered_cuts_are_local_and_follow_swing(tune, mode, rate, bpm):
    p = dict(tune, bpm=bpm)
    step = 15.*rate/bpm
    frames = int(3*16*step)
    origin = round(16*step)
    x = np.zeros((frames, 2), np.float32)
    note = np.sin(2*np.pi*410/rate*np.arange(round(step*3)))*.24
    x[origin:origin+len(note)] = note[:, None]*[1., .5]
    m = dict(action="chop", lane="melody", amount=mode, windows=[[1, 2]], slices=[[1, 0, 10]])
    printed = cuts.apply(p, [m], "melody", rate, x, 0, consume=False)
    assert np.isfinite(printed).all() and np.max(abs(printed)) < .27
    begin = round((16+drums.apply_swing(10, drums.swing_for(p)))*step)
    stop = round((16+drums.apply_swing(10+cuts._length(mode), drums.swing_for(p)))*step)
    assert np.array_equal(x[:begin], printed[:begin])
    assert np.array_equal(x[stop:], printed[stop:])
    assert np.max(abs(printed[begin:stop])) > .02
    assert not np.any(x[begin:]) and abs(printed[begin, 0]) < .001
    assert np.max(abs(printed[stop-5:stop])) < .001
    mono = x[:, 0].copy()
    assert cuts.apply(p, [m], "melody", rate, mono, 0, consume=True) is mono
    assert np.allclose(printed[:, 0], mono, atol=.0001)
    excerpt = x[origin:round(32*step)].copy()
    playing = cuts.apply(p, [m], "melody", rate, excerpt, 1, consume=False)
    a = printed[origin:origin+len(playing), 0]
    b = playing[:, 0]
    assert abs(np.max(abs(a))-np.max(abs(b))) < .001
    assert np.max(abs(b[round(step*8):])) > .02
    silence = np.zeros_like(x)
    assert cuts.apply(p, [m], "melody", rate, silence, 0, consume=False) is silence
    assert cuts.apply(dict(p, edited_parts=["melody"]), [m], "melody", rate, x, 0, consume=False) is x


def test_two_sampler_cues_are_rehearsed_together():
    a, _, b = workstation.CUES["Resample"]
    opts = dict(style="trap", director="auto", seed=7294, idea=f"Dark trap song. {b}. {a}. {a}.")
    p, = workstation.compose(False, **opts)
    both = p["directions"]
    assert [m["amount"] for m in both["moves"]] == [3, 1]
    assert both["moves"][0]["slices"][-1][0] < both["moves"][1]["slices"][0][0]
    assert len(both["batches"]) == 1
    assert "directions" not in moves.undo(p)
    phone, = studio.compose(dict(options=opts))
    assert phone["directions"] == both


@pytest.mark.parametrize("action, lane, lost", [
    ("mute", "counter", {"counter"}), ("thin", "melody", {"melody"}),
    ("thin", "chords", {"chords"}), ("mute", "hat", set()),
    ("turn", "melody", set()), ("trade", "melody", {"melody", "counter"}),
    ("space", "all", {"melody", "counter"}),
])
def test_a_second_edit_preserves_unrelated_samples(action, lane, lost):
    change = dict(action=action, lane=lane, amount=0, windows=[[3, 4]])
    for voice in cuts.LANES:
        cut = dict(action="chop", lane=voice, amount=2, windows=[[3, 6]], slices=[[3, 0, 6], [5, 4, 9]])
        result = cuts.curve([cut, change], voice)
        assert set(result) == ({5} if voice in lost else {3, 5})
        assert moves._conflicts(cut, change) == moves._conflicts(change, cut) == (voice in lost)


def test_swung_pitch_drop_uses_short_attack_and_leaves_next_note_clean(tune):
    sr = 24000
    plan = dict(tune, bpm=120., swing=.4, design={}, rhythm={"groove_version": 2})
    form = [("Verse", 1, .8, {"melody"})]
    events = {"drums": [], "melody": [(0, 1.3, 66, 85), (5, 10, 64, 90)], "counter": []}
    m = dict(action="chop", lane="melody", amount=2, windows=[[0, 1]])
    saved, _ = cuts.write(plan, form, events, [], m)
    assert saved["slices"] == [[0, 0, 2]]
    x = np.zeros(48000, dtype=np.float32)
    x[:3900] = .2*np.sin(2*np.pi*410/sr*np.arange(3900))
    x[16200:] = .12
    wet = cuts.apply(plan, [saved], "melody", sr, x, 0, consume=False)
    assert np.max(abs(wet[6000:15000])) > .03
    assert np.array_equal(wet[16200:], x[16200:])
    assert np.array_equal(wet[:6000], x[:6000])
    # A held answer starts late on the swung clock and fills this opening.
    events["counter"] = [(1., .8, 58, 72)]
    with pytest.raises(ValueError, match="gap"):
        cuts.write(plan, form, events, [], m)
