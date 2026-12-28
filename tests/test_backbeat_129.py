"""The backbeat is one hand on the saved score. The kick and bass keep their clocks."""
from collections import Counter
from copy import deepcopy
from unittest.mock import patch

import numpy as np
import pytest

from sib_studio.core.beatgen import backbeat, balance, drums, engine as E, producer, session, sounds


def take(idea="atmospheric melodic rap beat", **kwargs):
    return E.make_plan(idea, **dict(dict(seed=2371, length="auto_song", flow="auto"), **kwargs))


def hits(score):
    return [n for n in score["drums"] if n[1] in balance.BACK]


def rest(score):
    return dict(score, drums=[n for n in score["drums"] if n[1] not in balance.BACK])


@pytest.mark.parametrize("request_text,style", [
    ("a hard snare", "snare"), ("tight snares", "snare"), ("classic snare", "snare"),
    ("a wide hand clap", "clap"), ("dry claps", "clap"), ("crisp handclaps", "clap"),
    ("rim shots", "rim"), ("soft rim clicks", "rim"), ("side-stick", "rim"),
    ("a layered backbeat", "stack"), ("snare + clap", "stack"), ("clap over a snare", "stack"),
    ("layered backbeat on hooks", "hooks"), ("stacked chorus snare", "hooks"),
    ("rim in the verses and claps in the hook", "lift"), ("rim to clap", "lift"),
    ("no claps", "snare"), ("skip the snare", "clap"), ("no snares or claps", "off"),
    ("without any backbeat", "off"), ("no rim, just claps", "clap"),
    ("no light claps", "snare"), ("without a classic snare", "clap"),
])
def test_give_the_drummer_directions_without_changing_the_song(request_text, style):
    idea = "Travis Scott type beat, deep sliding 808"
    p, q = take(idea), take(idea+", "+request_text)
    assert backbeat.style(q) == style
    for k in ("direction", "style", "rap", "sounds", "bpm", "energy", "chords", "melody", "bass"):
        assert q[k] == p[k]
    assert rest(E.arrange(q)[0]) == rest(E.arrange(p)[0])


@pytest.mark.parametrize("idea", [
    "Travis Scott type beat", "Drake type rap beat", "R&B song with a duet at 78 bpm",
    "slow R&B beat with electric bass", "hard trap with a beat switch", "psychedelic trap with a beat switch",
])
def test_styles_change_the_sound_of_real_attacks_and_honor_the_arranged_breaks(idea):
    p = take(idea, humanize=1., swing=.45, transitions={"hook_drop_beats": 1.5},
             custom_sections=[["Verse", 8, .73, E.PARTS], ["Hook", 8, 1., E.PARTS],
                              ["Bridge", 2, .58, ["bass", "melody", "chords"]],
                              ["Verse", 8, .72, E.PARTS], ["Hook", 8, 1., E.PARTS]])
    keep = deepcopy(p)
    score = E.arrange(p)[0]
    original = hits(score)
    assert original and len(original) == len({t for t, _, _ in original})
    for mode in backbeat.STYLES:
        q = backbeat.change(p, mode)
        after = E.arrange(q)[0]
        assert rest(after) == rest(score)
        changed = hits(after)
        assert not any(122 <= t < 128 or 256 <= t < 288 or 410 <= t < 416 for t, k, v in changed)
        if mode == "off":
            assert not changed
            continue
        assert {t for t, _, _ in changed} == {t for t, _, _ in original}
        assert all(0 < v <= 127 for _, _, v in changed)
        for t, name, v in original:
            hook = 128 <= t < 256 or 416 <= t
            strokes = [(k, w) for s,k,w in changed if s == t]
            if mode == "written" or mode == "hooks" and not hook:
                assert strokes == [(name, v)]
            elif mode == "lift":
                assert strokes == [("clap" if hook else "rim", v)]
            elif mode in ("stack", "hooks"):
                if len(strokes) == 2:
                    assert [k for k,w in strokes] == ["snare", "clap"]
                    assert v > strokes[0][1] > strokes[1][1] and v >= 65
                    assert abs(t-round(t)) < .16 and round(t) % 4 == 0
                else:
                    assert len(strokes) == 1 and strokes[0][1] == v
            else:
                assert strokes == [(mode, v)]
        if mode in ("stack", "hooks"):
            assert len(changed) > len(original)
    assert p == keep


def test_hand_edits_are_local_and_survive_changing_the_instrument_or_muting_the_player():
    p = backbeat.change(take(), "stack")
    original = E.pattern_for_editing(p)["drum_grid_bars"]
    assert original[0]["snare"][8]["on"] and original[0]["clap"][8]["on"]
    assert E.apply_drum_grid_bars(p, original) == p
    grid = deepcopy(original)
    grid[0]["snare"][8]["vel"] = 91
    grid[0]["clap"][8]["on"] = False
    grid[1]["clap"][8].update(on=False)
    grid[1]["snare"][8].update(on=False)
    grid[2]["clap"][8].update(vel=89, div=3)
    custom = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    assert {key for key in custom if custom[key] != p[key]} == {"rhythm"}
    for mode in ("written", "clap", "rim", "stack", "off"):
        q = backbeat.change(custom, mode)
        score = E.arrange(q)[0]
        cursor = 0
        for role,n,_,parts in E.sections(q):
            if role == "Hook" and "drums" in parts:
                for i in range(min(4, n)):
                    passage = [(k, v) for t,k,v in hits(score) if cursor+i*16+8 <= t < cursor+i*16+9]
                    if i == 0:
                        assert passage == [("snare", 91)]
                    elif i == 1:
                        assert not passage
                    elif i == 2:
                        assert Counter(k for k,_ in passage) == {"snare": 1, "clap": 3}
                    elif mode == "off":
                        assert not passage
                    elif mode == "rim":
                        assert [k for k,_ in passage] == ["rim"]
            cursor += 16*n
        assert E.arrange(E.deserialize_plan(E.serializable_plan(q)))[0] == score
    restored = E.apply_drum_grid_bars(custom, original)
    assert "hook_edits" not in restored["rhythm"] and E.arrange(restored) == E.arrange(p)


def test_saved_stack_reaches_the_pads_the_bounce_and_midi(tmp_path, monkeypatch):
    p = take("hazy trap with layered snare", length="loop8", bpm=145)
    assert backbeat.style(p) == "stack"
    path = tmp_path/"beat.sibbeat.json"
    E.save_plan_json(p, path)
    q = E.load_plan_json(path)
    assert backbeat.style(q) == "stack"
    with patch("random.randrange", return_value=4801):
        for name in ("drums", "melody", "bass"):
            assert backbeat.style(E.reroll(q, name)) == "stack"
    for label in ("Bounce", "Hook", "Space"):
        assert backbeat.style(producer._take(q, label)) == "stack"
    pattern = E.pattern_for_editing(q)
    score = E.arrange(q)[0]
    assert pattern["drum_events"] == score["drums"]
    grid = pattern["drum_grid_bars"]
    written = E.apply_drum_grid_bars(q, grid)
    assert not backbeat.available(written)
    assert Counter(hits(E.arrange(written)[0])) == Counter(hits(score))
    audio = [E.audition_step(q,grid,0,name,8,16000,performed=score["drums"]) for name in ("snare", "clap")]
    assert all(w is not None and np.max(abs(w)) > .01 for w in audio)
    assert not np.array_equal(*audio)
    track, events = E._track, []
    def capture(name, messages, program, **kwargs):
        if name == "drums":
            events.extend(messages)
        return track(name,messages,program,**kwargs)
    monkeypatch.setattr(E, "_track", capture)
    E.write_midi(q, tmp_path/"drums.mid")
    played = drums.swing_hits(score["drums"], drums.swing_for(q))
    assert sorted((t,*msg[1:]) for t,_,msg in events if msg[0]==0x99) == sorted(
        (int(t*120), E.S.GM_DRUM_NOTE.get(name,38), v) for t,name,v in played)


def test_unavailable_on_captured_and_manually_programmed_drums():
    p = take("dark trap with a clap")
    legacy = deepcopy(p)
    legacy["design"].pop("backbeat")
    assert E.arrange(legacy) == E.arrange(backbeat.change(p, "written"))
    for q in (dict(p, edited_parts=["drums"]), dict(p, density="original"), dict(p, reference={"root":3}),
              dict(p, sketch={"follow":1}), dict(p, sounds=dict(p["sounds"], drums="kit:ref")),
              dict(p, instrument_clip={"enabled": True}), take("country instrumental")):
        assert backbeat.style(q) == "written"
        with pytest.raises(ValueError):
            backbeat.change(q, "clap")
    with pytest.raises(ValueError):
        backbeat.change(p, "unknown")


def test_bounce_opens_up_the_hooks_and_preserves_explicit_choices():
    p = take("atmospheric rap")
    assert backbeat.style(producer._take(p, "Bounce")) == "hooks"
    assert backbeat.style(producer._take(p, "Space")) == backbeat.style(p) == "written"
    for text, mode in (("classic backbeat", "written"), ("rim clicks", "rim"), ("no claps", "snare")):
        assert backbeat.style(producer._take(take("atmospheric rap, "+text), "Bounce")) == mode
    for q in (dict(p, density="original"), dict(p, palette="acoustic"),
              dict(p, sounds=dict(p["sounds"], drums="kit:ref"))):
        assert backbeat.style(producer._take(q, "Bounce")) == "written"


@pytest.mark.skipif(not session.installed(), reason="needs the recorded drum kit")
def test_layered_hooks_keep_the_verse_stick_and_use_real_handclaps_on_the_downbeat():
    sr = 16000
    kit = "dryroom"
    assert session.kit_file(kit, "clap", 97, {}).startswith("stick/")
    assert session.kit_file(kit, "clap", 97, {}, handclap=True).startswith("clap/")
    ev = [(4, "clap", 103), (12, "clap", 99), (20, "snare", 96), (20, "clap", 65),
          (28, "snare", 94), (28, "clap", 64), (36, "clap", 101)]
    def render(mode, **kw):
        return sounds.render_drums(kit, ev, .125, 6., sr, hand_mic=mode, **kw)["clap"]
    default, layered, clap = (render(mode) for mode in ("written", "hooks", "clap"))
    np.testing.assert_array_equal(default[:2*sr], layered[:2*sr])
    assert np.max(abs(layered[2*sr:4*sr]-default[2*sr:4*sr])) > .03
    assert np.max(abs(layered[:2*sr]-clap[:2*sr])) > .03
    clip = render("hooks", window=(16,32))
    cell = render("hooks", pad=(1, "clap", 12))
    # A region advances the sample counter without printing the previous
    # side stick's decay into the silence before the new attack.
    np.testing.assert_array_equal(layered[5*sr//2:4*sr], clip[sr//2:2*sr])
    np.testing.assert_array_equal(layered[7*sr//2:4*sr], cell[:sr//2])


@pytest.mark.skipif(not session.installed(), reason="needs the recorded drum kit")
@pytest.mark.parametrize("kit", ("dryroom", "wideclap", "rnb"))
def test_chosen_microphone_survives_committing_a_stack_and_is_released_on_a_new_take(kit):
    p = take("atmospheric rap with a layered snare", length="loop", sounds={"drums": "kit:"+kit})
    q = E.apply_drum_grid_bars(p, E.pattern_for_editing(p)["drum_grid_bars"])
    assert backbeat.recording(q) == "stack" and backbeat.style(q) == "written"
    def stems(plan):
        ev = E.arrange(plan)[0]["drums"]
        return sounds.render_drums(kit, ev, 15/p["bpm"], 64*15/p["bpm"], 12000,
                                   drums.swing_for(plan), **E._drum_options(plan))
    before = stems(p)
    after = stems(E.deserialize_plan(E.serializable_plan(q)))
    for name in ("snare", "clap", "kick"):
        np.testing.assert_array_equal(before[name], after[name])
    if kit == "wideclap":
        np.testing.assert_array_equal(before["snare"][:,0], before["snare"][:,1])
        assert not np.array_equal(before["clap"][:,0], before["clap"][:,1])
    with patch("random.randrange", return_value=512):
        r = E.reroll(q, "drums")
    assert "hand_mic" not in r["design"] and backbeat.style(r) == "stack"
    assert backbeat.recording(backbeat.change(r, "written")) == "written"
