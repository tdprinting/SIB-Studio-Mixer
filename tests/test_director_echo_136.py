"""The repeating figure is an opt-in audio edit. No extra MIDI notes."""
from copy import deepcopy
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import (director_echo,
                                     director_moves as edit, engine, workstation)


@pytest.fixture(scope="module")
def song():
    guide = dict(bpm=102., style="trap",
                 shape=dict(version=1, bars=[[6, 5, 4, 5, 0] for _ in range(32)],
                            sections=[[0, 4, 0, 0], [4, 8, 1, 0], [12, 4, 2, 1],
                                      [16, 4, 3, 0], [20, 4, 1, 1], [24, 4, 3, 0], [28, 4, 2, 2]]))
    return workstation.compose(False, idea="Full rap, grand piano lead and electric piano chords",
                               reference=guide, director="pulse", palette="session", seed=35111)[0]


def test_tape_send_is_a_local_reversible_audio_operation(song):
    p, reason = edit.propose(song, "Filter chords and add tape echo to the chords in the last bridge")
    assert reason["first"] == 24
    a, b = p["directions"]["moves"]
    assert a["action"] == "filter" and b["action"] == "echo"
    assert b["windows"] == a["windows"] == [[24, 28]]
    assert a["lane"] == b["lane"] == "chords"
    assert "Tape echo" in edit.inspect(p)["history"][0]
    assert engine.arrange(p) == engine.arrange(song)
    loaded = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(p))))
    assert loaded["directions"] == p["directions"]
    assert edit.undo(p) == song


@pytest.mark.parametrize("text", ["Echo on bass", "Tape echo on hats", "Delay the melody",
                                   "Echo on music", "Short echo on lead and remove echo from lead",
                                   "Mute chords and echo chords", "Add echo to melody before hook"])
def test_keep_ambiguous_or_conflicting_instructions_out(song, text):
    with pytest.raises(ValueError):
        edit.propose(song, text)


def test_reset_restores_audio_and_leaves_previous_echo_on_undo(song):
    s = 12000
    samples = np.zeros((round(s*240/song["bpm"]*4), 2), np.float32)
    samples[s//5:s//4] = .1
    p = edit.apply(song, "Short echo on chords in last bridge")
    cleared = edit.apply(p, "Remove echo from chords in last bridge")
    assert edit.undo(cleared) == p
    out = []
    for plan in (song, p, cleared):
        part = dict(plan, _audition=dict(start=24*16, generated_form=True))
        out.append(edit.ride(part, s, "chords", samples, consume=False))
        assert np.array_equal(edit.ride(part, s, "bass", samples, consume=False), samples)
    assert not np.array_equal(out[0], out[1])
    assert np.array_equal(out[0], out[2])
    assert samples.max() == np.float32(.1)
    bad = deepcopy(p["directions"])
    for lane, amount in (("hat", 1), ("all", 1), ("chords", True), ("chords", 5)):
        bad["moves"][0].update(lane=lane, amount=amount)
        with pytest.raises(ValueError):
            edit.check(bad)


@pytest.mark.parametrize("rate", [12000, 24000, 44100])
@pytest.mark.parametrize("bpm", [70, 112.5, 174])
def test_print_sync_matches_preview_and_does_not_touch_the_next_bar(rate, bpm):
    frames = rate*240/bpm
    a, b = round(frames), round(frames*2)
    y = np.zeros((round(frames*3), 2), np.float32)
    p = round(rate*.061)
    y[a+p, :] = .4
    y[b+p, :] = -.2
    original = y.copy()
    stop = [dict(action="stop", windows=[[1, 2]])]
    def send(x, mode, start=0, consume=False):
        return director_echo.send(x, rate, bpm, [0, mode, 0], stop, start, consume=consume)
    out = send(y, 2)
    assert np.array_equal(original, y)
    assert np.isfinite(out).all()
    diff = out-y
    first = a+p+round(frames*3/16)
    assert not diff[:first].any() and diff[first:first+6].any()
    assert not diff[round(frames*1.75)-1:].any()
    second = a+p+round(frames*6/16)
    assert abs(diff[first, 0]) > abs(diff[first, 1]) > 0
    assert abs(diff[second, 1]) > abs(diff[second, 0]) > 0
    # The excerpt's length may differ by a rounding frame at the boundary.
    local = send(y[a:b], 2, 1)
    np.testing.assert_allclose(local, out[a:b], atol=1.e-6)
    clean = send(y, 1)-y
    assert not clean[:a+p+round(frames*2/16)].any()
    assert clean[a+p+round(frames*2/16):first].any()
    assert not clean[first+rate//15:].any() or np.max(abs(clean[first+rate//15:])) < 1.e-6
    y.setflags(write=False)
    assert np.array_equal(send(y, 2, consume=True), out)


def test_bounce_repeats_eighths_without_bleeding_past_a_stop(song):
    p, info = edit.propose(song, "Add a bounce echo to melody in the last hook")
    assert "Bounce echo" in info["label"] and "eighth" in info["detail"]
    assert edit.undo(p) == song
    assert engine.arrange(song) == engine.arrange(p)
    sr = 24000
    x = np.zeros((4*sr, 2), np.float32)
    x[100] = .4
    x[33000] = .3
    moves = [dict(action="stop", windows=[[0, 1]])]
    diff = director_echo.send(x, sr, 120., [3, 0], moves, 0, consume=False)-x
    taps = [abs(diff[100+i*6000]).max() for i in (1, 2, 3)]
    assert taps[0] > taps[1] > taps[2] > .0005
    assert not diff[:6100].any() and not diff[36000:].any()
    assert abs(diff[24100]).max() < 1.e-6


def test_offbeat_chimes_share_the_same_grid_in_repeated_hooks(song):
    p, info = edit.propose(song, "Add a cowbell on 2& and 4& in the hooks")
    assert "2&" in info["label"] and "4&" in info["label"]
    assert p["directions"]["moves"][0]["amount"] == 10
    before, _ = engine.arrange(song)
    after, _ = engine.arrange(p)
    assert before["bass"] == after["bass"] and before["melody"] == after["melody"]
    assert {(t//16, t%16) for t, inst, _ in after["drums"] if inst == "cowbell"} == {
        (i, step) for i in (*range(12, 16), *range(28, 32)) for step in (6, 14)}
    loaded = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(p))))
    assert engine.arrange(loaded)[0] == after
    assert edit.undo(p) == song
    for request in ("Mute cowbell and add cowbell on 2& in the hook",
                    "Play cowbell on 2& and 4 in hooks", "Play rim on 0& in the hook",
                    "Place bass on offbeats in the hook", "Add ride on 2&"):
        with pytest.raises(ValueError):
            edit.propose(song, request)


@pytest.mark.parametrize("word,shape,mask", [
    ("rim on the and of 3", "offhit", 4), ("cabasa on the offbeats", "offhit", 15),
    ("snap on 2 and 4", "hit", 10), ("high tom on beat 4", "hit", 8),
    ("cowbell on the & of beat 2", "offhit", 2), ("snare on beats 2 and 4", "hit", 10),
])
def test_percussion_syntax(song, word, shape, mask):
    from sib_studio.core.beatgen import director_commands
    move = director_commands.parse(song, engine.sections(song), "Add "+word+" in the first verse")
    assert move["action"] == shape and move["amount"] == mask


def test_ducking_and_silence():
    sr = 24000
    x = np.zeros((2*sr, 2), np.float32)
    assert not director_echo.send(x, sr, 120., [2], [], 0, consume=False).any()
    t, lag = 600, 9000
    x[t:t+160] = (.4*np.sin(np.arange(160)*.145))[:, None]
    def change(a):
        return director_echo.send(a, sr, 120., [2], [], 0, consume=False)-a
    clear = change(x)
    x[t+lag:t+lag+160] = x[t:t+160]
    duck = change(x)
    pulse = slice(t+lag, t+lag+130)
    assert 0. < np.linalg.norm(duck[pulse]) < .45*np.linalg.norm(clear[pulse])


def test_opening_recommends_only_one_opt_in_bounce_with_a_clear_rest(monkeypatch):
    plan = dict(style="trap", sounds={"melody":"live:vibes"})
    form = [("Intro", 4, .5, {"melody"}), ("Verse", 8, .7, {"drums"})]
    monkeypatch.setattr(engine, "sections", lambda p: form)
    melody = [(2,1,74,80), (7,1,72,84), (19,7,65,84), (37,1,71,88), (55,8,70,85)]
    answer = [(36,1,67,78)]
    score = dict(melody=melody, counter=answer, bass=[], chords=[], drums=[])
    original = deepcopy(score)
    result = edit.inspect(plan, arranged=(score, 12))
    assert score == original and "directions" not in plan
    assert result["suggestions"][0]["request"] == "Add bounce echo to melody in bar 1"
    assert "2.0 beats" in result["suggestions"][0]["reason"]
    assert not director_echo.opening(plan, form, score, [{"action":"stop", "windows":[[3,4]]}])
    assert not director_echo.opening(dict(plan, vocal_hook=True), form, score, [])
    assert not director_echo.opening(dict(plan, edited_parts=["melody"]), form, score, [])
    assert not director_echo.opening(dict(plan, style="country"), form, score, [])
    score["counter"].append((8, 3, 63, 74))
    assert not director_echo.opening(plan, form, score, [])
