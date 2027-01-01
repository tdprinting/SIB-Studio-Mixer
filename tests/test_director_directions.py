"""The same offline directions drive both editors and the rendered beat."""
from copy import deepcopy
import json

import numpy as np
import pytest

from mobile import studio
from sib_studio.core.beatgen import (auto_mix, compare, director_commands as cmd, director_moves as desk,
                                     drums, engine as E, flow_coach, workstation)


@pytest.fixture(scope="module")
def take():
    p, = workstation.compose(False, director="auto", idea="full song, grand piano lead, clean electric guitar answers",
                             style="trap", length="auto_song", seed=143)
    return p


def _verses(p):
    start = 0
    for name, count, *_ in E.sections(p):
        if name == "Verse":
            yield start, start+count
        start += count


@pytest.mark.parametrize("words,action,lane", [
    ("let the last chorus hit harder", "lift", "all"),
    ("make more room in the second verse", "space", "all"),
    ("a break before the final hook", "stop", "all"),
    ("thin the hi-hats in bars 4 – 8", "thin", "hat"),
    ("no bass in my first verse", "mute", "bass"),
    ("lower melody 2.5 dB in verse two", "level", "melody"),
    ("raise the chords by 3 dB", "level", "chords"),
    ("give me a drum fill before the last hook", "fill", "drums"),
    ("lock bass to kick", "lock", "rhythm"),
    ("place a clap on 2 and 4 in bar 13", "hit", "clap"),
    ("give me space to rap in the verses", "space", "all"),
])
def test_musical_vocabulary(take, words, action, lane):
    move = cmd.parse(take, E.sections(take), words)
    assert (move["action"], move["lane"]) == (action, lane)
    if action == "hit":
        assert move["windows"] == [[12, 13]] and move["amount"] == 10


@pytest.mark.parametrize("words", ("nope", "don't mute the bass", "mute bass in bars 0-4", "lower music 20 db",
                                    "mute everything", "add a snare", "thin hats from bars 8-2", "drop bass in verse 99",
                                    "mute melody in bar 400", "mute bass and raise a mystery part", "x"*181))
def test_bad_scope_fails_closed(take, words):
    with pytest.raises(ValueError):
        desk.apply(take, words)


def test_verse_edit_never_changes_the_hook_or_source(take):
    data = E.serializable_plan(take)
    prior = E.arrange(take)[0]
    song, report = desk.propose(take, "Leave room for vocals in verse two")
    played = E.arrange(song)[0]
    start, end = list(_verses(song))[1]
    assert start <= report["first"] < end
    def outside(row, lane):
        i = drums._slot(*row[:2])[0] if lane == "drums" else int(row[0]//16)
        return not start <= i < end
    for lane in E.PARTS:
        assert [x for x in played[lane] if outside(x, lane)] == [x for x in prior[lane] if outside(x, lane)]
    assert E.serializable_plan(take) == data
    assert E.serializable_plan(desk.undo(song)) == data
    restored = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(song))))
    assert E.arrange(restored)[0] == played
    assert E.pattern_for_editing(song)["drum_events"] == E.pattern_for_editing(take)["drum_events"]


def test_bar_level_ride_is_post_balance_and_matches_mobile(take):
    request = "Tuck the 808 by 2 dB in bars 6–7"
    first, p = desk.propose(take, request)
    assert "Bass -2 dB" in p["label"]
    phone = studio.edit(take, {"directionEdit":request})
    assert phone == first
    assert desk.inspect(first)["history"] == [p["label"]]
    assert studio.handle(dict(action="inspect", plan=E.serializable_plan(take), checkDirection=request))["proposal"] == p
    n = round(240*8000/take["bpm"])
    audio = np.ones((10*n, 2), dtype=np.float32)
    audio.flags.writeable = False
    scaled = dict(auto_mix.refine(first, 8000, [("bass", audio)]))["bass"]
    assert np.all(audio == 1) and np.all(scaled[:4*n] == 1)
    np.testing.assert_allclose(scaled[5*n+180:7*n-180], 10**(-2/20), atol=.0001)
    assert np.all(scaled[8*n:] == 1)
    assert (E.arrange(first) == E.arrange(take))
    # Include the correct absolute bar in a four-bar phone preview.
    excerpt = compare.excerpt_plan(first, compare._region_at(first, 5))
    result = desk.ride(excerpt, 8000, "bass", audio[:n*4], consume=False)
    start = int(excerpt["_audition"]["start"]//16)
    np.testing.assert_allclose(result[(5-start)*n+180], 10**(-2/20), atol=.0001)


def test_undo_retains_later_manual_work_and_pauses_on_form_change(take):
    a = desk.apply(take, "Lift the final chorus")
    b = desk.apply(a, "Lower melody by 2 dB")
    changed = dict(b, gains={"chords":.53}, title="My track")
    back = desk.apply(changed, "undo")
    assert back["title"] == "My track" and back["gains"] == {"chords":.53}
    assert a["directions"] == back["directions"]
    loop = dict(changed, length="loop")
    assert desk.inspect(loop)["paused"]
    assert not desk.active(loop, E.sections(loop))
    assert "directions" not in desk.apply(loop, "clear directions")


def test_grid_flow_and_midi_see_a_bar_specific_kit_edit(take, tmp_path):
    first, end = next(_verses(take))
    score = E.arrange(take)[0]
    bar = next(i for i in range(first, end) if any(v=="kick" and drums._slot(t,v)[0] == i
                                                  for t,v,_ in score["drums"]))
    new = desk.apply(take, f"Mute kick in bar {bar+1}")
    heard, size = E.arrange(new)
    kept = [h for h in score["drums"] if not (h[1]=="kick" and drums._slot(*h[:2])[0] == bar)]
    assert heard["drums"] == kept
    assert heard["bass"] == score["bass"]
    assert flow_coach.snapshot(new)["bars"][bar][0] == 0
    back = desk.apply(new, f"Place kick on beat 1 and 3 in bar {bar+1}")
    assert flow_coach.snapshot(back)["bars"][bar][0] == 257
    E.write_midi(back, tmp_path/"edit.mid")
    assert (tmp_path/"edit.mid").stat().st_size > 1024
    assert desk.apply(back, "undo")["directions"] == new["directions"]


def test_commands_do_not_rewrite_a_recorded_source(take):
    p = E.apply_note_edits(take, {"melody":[(0., 3., 64, 90), (8., 6., 62, 76)]})
    q = desk.apply(p, "make room in the first verse")
    assert q["melody"] == p["melody"] and E.arrange(p)[0]["melody"] == E.arrange(q)[0]["melody"]
    assert E.serializable_plan(p) == E.serializable_plan(desk.undo(q))


def test_corrupt_direction_cannot_raise_gains_or_render_arbitrary_ranges(take):
    data = E.serializable_plan(desk.apply(take, "Lower drums 1 dB"))
    for changes in ({"amount":1.e30}, {"windows":[[-2, 1]]}, {"amount":float("nan")}, {"lane":"unknown"},
                    {"action":"hit","lane":"hat","amount":2.2}, {"action":"stop","amount":1},
                    {"action":"run"}, {"windows":[[4,5],[4,6]]}, {"extra":True}):
        p = deepcopy(data)
        p["directions"]["moves"][0].update(changes)
        with pytest.raises(ValueError):
            E.deserialize_plan(p)
