"""The generated Auto 808 can hold through a kick without changing the drum take."""
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import drums, engine as E, sub_bass


def take(idea="trap beat", **kw):
    p = E.make_plan(idea, **dict(dict(length="loop8", seed=1712, flow="push",
                                     bpm=150, swing=.45, humanize=1.), **kw))
    p["design"]["bass_pocket"] = 1
    return p


def earlier(p):
    design = dict(p["design"])
    design.pop("bass_pocket")
    return dict(p, design=design)


def play(p, notes, role="Hook", *, visit=0, cut=16, parts=E.PARTS):
    bars = [(E.arrangement.Bar(role, visit, i, 4, False, False, 1., cut),
             {0, 4, 7}, set(parts)) for i in range(4)]
    line = list(notes)
    sub_bass.phrase(p, line, bars)
    return line


def test_two_bar_call_returns_clipped_with_the_other_kick_still_sounding():
    p = take(length="loop")
    p["design"].pop("sub_pickups", None)
    p["rhythm"]["bass_seed"] = 0
    call = [(0, 1.6, 36, 105, None), (3, 1.25, 36, 89, None), (6, 4., 36, 92, None)]
    answer = [(16, 4., 36, 106, None), (22, 3., 43, 91, None)]
    written = call + answer + [(t+32, *row) for t, *row in call+answer]
    hook = play(p, written)
    # Step three swings to 3.45. The tied root ends at the same time as
    # the old second note, while the other call still has all three attacks.
    assert hook[:2] == [(0, 4.7, 36, 105, None), call[-1]]
    assert [t for t, *_ in hook] == [0, 6, 16, 22, 32, 35, 38, 48, 54]
    assert [t for t, *_ in play(p, written, visit=1)] == [0, 3, 6, 16, 22, 32, 38, 48, 54]
    assert play(p, written, "Loop B") == play(p, written, visit=1)
    verse = play(p, written, "Verse")
    assert hook[2][1] == 5.6 and verse[2][1] == 1.72
    assert sum(n[1] for n in verse) < sum(n[1] for n in written) < sum(n[1] for n in hook)
    assert play(p, written, "Bridge") == play(p, written, parts=["bass"]) == written
    assert play(earlier(p), written) == written


def test_only_weaker_unbent_unisons_can_be_tied_and_only_inside_the_gate():
    p = take(length="loop")
    p["design"].pop("sub_pickups", None)
    p["rhythm"]["bass_seed"] = 0
    anchor = (0, 1.6, 33, 105, None)
    weak = (3, 1.25, 33, 87, None)
    for answer in ((3, 1.25, 45, 87, None), (3, 1.25, 33, 111, None), (3, 1.25, 33, 87, 38)):
        a, b = play(p, [anchor, answer])
        assert a[0] == 0 and b == answer
    for line in ([(0, 1.6, 38, 105, 33), weak], [anchor, weak, (60, 2., 45, 90, 33)]):
        assert play(p, line) == line
    assert play(p, [anchor, weak], cut=4.75)[0][1] <= 4.75-.32
    # A delayed entrance belongs to the original groove.
    delayed = [(2, 1.6, 33, 105, None), (5, 1.25, 33, 87, None)]
    assert play(p, delayed) == delayed


@pytest.mark.parametrize("flow,bpm,glide,seed", [
    ("push", 150, .58, 1712), ("push", 220, 1., 1712), ("swing", 150, .58, 1712),
    ("float", 95, 0., 1712), ("late", 220, 1., 1714), (None, 150, .58, 1712),
])
def test_auto_keeps_the_drum_take_swing_pitch_dynamics_bends_and_loop(flow, bpm, glide, seed):
    p = take("trap beat" if flow else "hard trap with 808s", flow=flow, bpm=bpm, glide=glide, seed=seed)
    original = deepcopy(p)
    a, b = (E.arrange(q)[0] for q in (earlier(p), p))
    assert E.score_changes(a, b) == {"bass"}
    written = {n[0]: n for n in a["bass"]}
    line = b["bass"]
    kicks = {t for t, name, _ in b["drums"] if name == "kick"}
    assert all(t in kicks and (m, v, g) == written[t][2:] for t, d, m, v, g in line)
    assert {t for t in written if not t % 16} == {t for t, *_ in line if not t % 16}
    bends = [n for n in line if n[-1] is not None]
    assert bends == [n for n in a["bass"] if n[-1] is not None]
    if not glide:
        assert not bends
    sw = drums.swing_for(p)
    for (t, d, *_), (u, *_) in pairwise(line + [(128,)]):
        assert 0 < d and t+d <= u
        assert drums.apply_swing(t, sw)+d <= min(drums.apply_swing(u, sw), (t//16+1)*16)
    assert p == original
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == b
    assert E.arrange(dict(p, design=dict(p["design"], bass_pocket=0)))[0] == a


def test_grid_piano_roll_and_midi_share_the_joined_notes(tmp_path, monkeypatch):
    p = take()
    line = E.arrange(p)[0]["bass"]
    assert len(line) < len(E.arrange(earlier(p))[0]["bass"])
    assert E.arrange(E._reroll(p, "melody", None, 91))[0]["bass"] == line
    editor = E.pattern_for_editing(p)
    assert editor["bass"] == line
    grid = editor["drum_grid_bars"]
    grid[0]["hat"][7]["on"] = not grid[0]["hat"][7]["on"]
    assert E.arrange(E.apply_drum_grid_bars(p, grid))[0]["bass"] == line
    grid[1]["kick"][3]["on"] = not grid[1]["kick"][3]["on"]
    changed = E.arrange(E.apply_drum_grid_bars(p, grid))[0]["bass"]
    assert [n for n in changed if n[0]//16 != 1] == [n for n in line if n[0]//16 != 1]
    written = [(0., 1.5, 33, 110, None), (2., 3.5, 33, 85, None)]
    assert E.arrange(E.apply_note_edits(p, {"bass": written}))[0]["bass"] == written
    messages = []
    track = E._track

    def capture(name, events, *args, **kw):
        if name == "bass":
            messages.extend(events)
        return track(name, events, *args, **kw)

    monkeypatch.setattr(E, "_track", capture)
    E.write_midi(p, tmp_path/"held.mid")
    starts = [int(120*drums.apply_swing(t, drums.swing_for(p))) for t, *_ in line]
    assert [t for t, _, msg in messages if msg[0] == 0x90] == starts
    assert [t for t, _, msg in messages if msg[0] == 0x80] == [
        s+int(120*n[1])-5 for s, n in zip(starts, line)]


def test_hook_grid_can_restore_a_quiet_double_without_rewriting_other_phrases():
    p = take(length="auto_song", glide=0.)
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    for step, cell in enumerate(grid[0]["kick"]):
        cell.update(on=step in (0, 3, 10), vel=113 if not step else 86, div=1)
    q = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    before, after = (E.arrange(plan)[0]["bass"] for plan in (p, q))
    assert before != after
    start = 0
    for role, bars, _, parts in E.sections(p):
        if role == "Hook" and {"bass", "drums"} <= parts:
            assert [t-start for t, *_ in after if start <= t < start+16] == [0, 3, 10]
            first = start+16
        else:
            first = start
        end = start+16*bars
        assert [n for n in after if first <= n[0] < end] == [n for n in before if first <= n[0] < end]
        start = end


def test_auto_only_and_explicit_bass_directions_take_precedence():
    p = take()
    for q in (dict(p, density="original"), dict(p, take="Space"), dict(p, take="Bounce"),
              *(E.set_rhythm(p, "bass", mode) for mode in ("lock", "space", "bounce")),
              *(take("trap beat with "+words) for words in
                ("a short 808", "a deep round 808", "sliding 808s", "no bass glides", "808 pickups"))):
        assert E.arrange(q) == E.arrange(earlier(q))
    for q in (dict(p, reference={"bpm": 130}), dict(p, sketch={"follow": True}),
              dict(p, instrument_clip={"enabled": True}), dict(p, edited_parts=["drums"]),
              dict(p, sounds=dict(p["sounds"], drums="kit:ref")), dict(p, edited_parts=["bass"])):
        line = [(0, 1., 36, 105, None), (2, 3., 36, 87, None)]
        assert play(q, line) == line


@pytest.mark.parametrize("sr", [16000, 22050, 24000, 32000, 44100])
def test_mobile_bass_is_mono_and_rings_through_the_second_kick(sr):
    p = take(length="loop", glide=0.)
    before = E.arrange(earlier(p))[0]["bass"]
    after = E.arrange(p)[0]["bass"]
    assert before[0][1] < before[1][0] < after[0][1]
    bass = E.render_raw(p, sr, parts=["bass"])[0]["bass"]
    assert np.isfinite(bass).all() and np.array_equal(bass[:, 0], bass[:, 1])
    step = sr*15/p["bpm"]
    left = int(step*before[0][1]+.03*sr)
    right = int(step*before[1][0])
    assert np.std(bass[left:right, 0]) > .02
