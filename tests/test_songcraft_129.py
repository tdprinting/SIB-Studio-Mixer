"""The stored pattern, performed hook, band and editor must agree."""
from copy import deepcopy
from itertools import pairwise
import json
import random

import pytest

from sib_studio.core.beatgen import (
    arrangement, continuity, country, drums, engine as E, flow, interplay, producer, refrain,
    singing, songcraft, theory, voices,
)


PRESETS = {
    "Harbor lights": "float", "Event horizon": "late", "Blacktop": "push",
    "Red eye": "float", "Parallax": "late", "Paper moon": "brushes",
    "Night glass": "late", "Low beams": "float",
    "Open fields": "porch", "Red dirt": "highway", "Freight yard": "train", "Long way home": "brushes",
}


def song(name, seed=43882, **kwargs):
    spec = next(p for p in E.BEAT_PRESETS if p["name"].endswith(name))
    options = {k: spec[k] for k in ("idea", "style", "flow", "bpm", "mood", "chord_rhythm") if k in spec}
    options.update(humanize=spec["humanize"]/100, swing=spec["swing"]/100)
    return E.make_plan(**dict(options, **kwargs), seed=seed)


def passages(p, part, role):
    score, _ = E.arrange(p)
    start = 0
    for section, bars, _, _ in E.sections(p):
        if section == role:
            yield arrangement.excerpt(score, [(start, bars*16)])[part], bars
        start += bars*16


def bypass(p):
    for key in songcraft.OPTIONS:
        if songcraft.available(p, key):
            p = songcraft.change(p, key, False)
    return p


@pytest.mark.parametrize("title", PRESETS)
def test_recall_and_bypass(title, tmp_path):
    p = song(title)
    before = deepcopy(p)
    assert p["length"] == "auto_song"
    assert songcraft.active(p) and songcraft.active(p, "studio_depth")
    assert songcraft.profile(p) == PRESETS[title]
    assert songcraft.active(p, "verse_lead") == (title in ("Open fields", "Red dirt", "Paper moon", "Long way home"))
    score, bars = E.arrange(p)
    assert all(0 <= t < t+d <= 16*bars+.0001 and 0 < v <= 127
               for part in ("bass", "chords", "melody", "counter") for t,d,m,v,*_ in score[part])
    assert all(a[0]+a[1] <= b[0]+.0001 for a,b in pairwise(score["melody"]))
    assert p == before
    restored = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p))))
    assert E.arrange(restored) == (score, bars)
    E.write_midi(restored, tmp_path/"restored.mid")
    E.write_midi(p, tmp_path/"source.mid")
    assert (tmp_path/"restored.mid").read_bytes() == (tmp_path/"source.mid").read_bytes()
    old = bypass(p)
    assert not set(songcraft.OPTIONS).intersection(old["design"])
    for key in songcraft.defaults(p):
        old = songcraft.change(old, key, True)
    assert old == p


@pytest.mark.parametrize("text, mode, lead", [
    ("country instrumental", None, True),
    ("country instrumentals", None, True),
    ("a country song", None, True),
    ("country music with a fiddle", None, True),
    ("a country ballad", None, True),
    ("country song backing track", None, False),
    ("full song country beat", None, False),
    ("country song for my vocals", None, False),
    ("country instrumental for a singer", None, False),
    ("country backing instrumental with room for my vocals", None, False),
    ("country ballad with a sung hook", "refrain", False),
    ("country song with vocals", "refrain", True),
    ("country song with a singer", "refrain", True),
    ("country song with female vocals", "refrain", True),
    ("country song with lead vocals and a fiddle", "refrain", True),
    ("country backing track for my own voice", None, False),
    ("country beat, skip the guitar solo, avoid vocals", None, False),
    ("country instrumental without vocal chops", None, True),
    ("country ballad with a sung hook, no vocal chops", "refrain", False),
    ("country backing track with room for my voice", None, False),
    ("country beat with space for me to sing", None, False),
    ("country beat with vocals and harmonies, no chops", "harmony", False),
    ("country song, sung verses and a sung refrain", "refrain", True),
    ("country beat without any vocals", None, False),
    ("country instrumental with no lead", None, False),
    ("bluegrass instrumental", None, True),
])
def test_country_intent(text, mode, lead):
    p = E.make_plan(text, seed=101)
    assert p["style"] == "country" and p["length"] == "auto_song"
    assert (p.get("vocal_hook") or {}).get("mode") == mode
    assert songcraft.active(p, "verse_lead") == lead
    if mode == "refrain" and not lead:
        assert not any(line for line, _ in passages(p, "counter", "Verse"))
    if not mode:
        assert not {"live:voxair", "synth:choir"}.intersection(p["sounds"].values())
        assert "choir" not in E.parse_idea(text)["roles"]
        recast = producer.change_instruments(p, "session")
        assert not {"live:voxair", "synth:choir"}.intersection(recast["sounds"].values())


def test_prompt_profiles_respect_explicit_tempos_sounds_and_flow():
    for seed in (51, 52):
        a = E.make_plan("late-night rap beat", seed=seed, flow="auto")
        b = E.make_plan("psychedelic trap beat", seed=seed, flow="auto")
        assert 120 <= a["bpm"] <= 136 <= b["bpm"] <= 154
        assert flow.mode(a) != flow.mode(b)
        assert a["sounds"] != b["sounds"] and a["melody"] != b["melody"]
        fixed = E.make_plan("late-night rap 142 bpm", flow="push", seed=seed,
                            sounds={"melody":"live:flute"})
        assert fixed["bpm"] == 142 and fixed["sounds"]["melody"] == "live:flute"
        assert flow.mode(fixed) == "push"
        assert flow.mode(E.make_plan("psychedelic trap", seed=seed, flow="classic")) is None
    slow = E.make_plan("country ballad", seed=444)
    train = E.make_plan("country train beat", seed=444)
    assert country.enabled(slow) == "brushes" and 74 <= slow["bpm"] <= 90
    assert country.enabled(train) == "train" and 112 <= train["bpm"] <= 128
    guitar = E.make_plan("country instrumental with acoustic guitar and fiddle", seed=101)
    assert guitar["sounds"]["melody"] == "live:solo" and guitar["sounds"]["chords"] == "live:guitar"


@pytest.mark.parametrize("idea, line, comp, reply", [
    ("country train beat with banjo and harmonica", "banjo", None, "harmonica"),
    ("country song with fiddle and harmonica", "solo", None, "harmonica"),
    ("psychedelic trap with harp, flute and strings", "harp", "strings", "flute"),
    ("after hours with stage 73 and a saxophone", "sax", "stage73", None),
    ("country song with banjo, flute and a singer", "flute", "banjo", "voxair"),
    ("country electric guitar solo with a harmonica", "clean", None, "harmonica"),
])
def test_assign_soloists_to_single_note_parts(idea, line, comp, reply):
    from sib_studio.core.beatgen import session
    p = E.make_plan(idea, seed=905)
    for take in (p, producer.change_instruments(p, "session")):
        sounds = take["sounds"]
        assert sounds["melody"] == "live:"+line
        assert sounds["chords"][5:] not in session.SOLOISTS
        if comp:
            assert sounds["chords"] == "live:"+comp
        if reply:
            assert sounds["counter"] == "live:"+reply


def test_directions_stay_on_brief_and_explicit_edits_win():
    for seed in range(5):
        night = E.make_plan("moody late night R&B rap beat", seed=seed)
        assert night["direction"] == "night" and night["length"] == "auto_song"
        assert night["sounds"]["bass"] == "synth:808"
        assert len(set(night["sounds"].values())) == 5 and songcraft.active(night)
        assert E.make_plan("Drake type beat", seed=seed)["direction"] == "night"
        late = E.make_plan("Travis Scott type beat", seed=seed)
        assert late["direction"] == "haze" and flow.mode(late) in ("late", "float")
        assert songcraft.active(late) and not late["transitions"]["bridge_tape_stop"]
    p = E.make_plan("psychedelic hip hop with a sung hook but no vocal chops", seed=4)
    assert p["style"] == "melodic_trap" and p["length"] == "auto_song"
    assert p["vocal_hook"]["muted"] == ["cut"]
    assert "muted" not in refrain.toggle(p, "cut", True)["vocal_hook"]
    assert E.suggested_length("hazy trap 8-bar loop") == "loop8"
    assert E.suggested_length("4 bar moody rap beat") == "loop"
    assert E.suggested_length("full atmospheric hip hop beat") == "auto_song"
    assert E.parse_idea("backing beat with choir and piano")["roles"] == ["choir", "piano"]


def test_singer_and_transition_requests_do_not_create_unwanted_instruments():
    for idea in ("late-night rap with vocal space", "an atmospheric trap beat with no vocal chops",
                 "country backing beat without a lead singer", "Drake type beat for my own vocals"):
        p = E.make_plan(idea, seed=4319)
        assert "vocal_hook" not in p
        assert not {"synth:choir", "synth:lead", "live:voxair"}.intersection(p["sounds"].values())
    for idea in ("country song with a lead singer and fiddle", "country song with lead vocals and fiddle"):
        p = E.make_plan(idea, seed=4319)
        assert p["sounds"]["melody"] == "live:solo" and p["sounds"]["counter"] == "live:voxair"
    assert E.parse_idea("lead electric guitar, tape keys and drift pad")["roles"] == ["electric", "tapekeys", "drift"]
    assert E.parse_idea("synth lead, singing glass and piano")["roles"] == ["synth", "glass", "piano"]
    assert voices.request("country song with singing glass") is None
    assert voices.request("after hours beat with vocals") == "refrain"
    for idea in ("Travis Scott type beat, no beat switch", "hard hazy trap without a beat switch",
                 "psychedelic trap, avoid double-time", "Drake and Travis Scott beat, skip the switch"):
        p = E.make_plan(idea, seed=4319)
        assert p.get("direction") != "switch" and songcraft.active(p)
        assert not p["transitions"]["bridge_tape_stop"] and p["rap"]["phrasing"] == 2
    p = E.make_plan("after hours melodic trap", flow="push", seed=4222)
    assert p["direction"] == "night" and flow.mode(p) == "push"
    assert E.make_plan("Travis Scott beat-switch", seed=4319)["direction"] == "switch"


def test_strummed_inversions_keep_the_grip_and_picking_direction():
    shape = [59, 66, 67, 69]
    strokes = [(s+.08*j, 5.-.08*j, m, 87-j) for s, group in ((0, shape), (6, reversed(shape)))
               for j, m in enumerate(group)]
    front = [(0, 6.1, 67, 91), (7, 3., 69, 86)]
    clean, _ = interplay._voice(strokes, front, None, strum=True, repeat_strums=True)
    assert interplay._voice(strokes, front, None, strum=True)[0] == strokes
    assert clean != strokes
    assert [(t,d,v) for t,d,_,v in clean] == [(t,d,v) for t,d,_,v in strokes]
    lo = [m for _,_,m,_ in clean[:4]]
    hi = [m for _,_,m,_ in clean[4:]]
    assert lo == sorted(lo) == hi[::-1]
    assert sorted(m%12 for m in lo) == sorted(m%12 for m in shape)
    assert 66 not in lo
    assert interplay._voice(strokes[:-1], front, None, strum=True, repeat_strums=True)[0] == strokes[:-1]
    # Ask explicitly for the tense ninth so this case still exercises
    # the guitarist's inversion when Auto would choose a seventh.
    p = song("Red eye", 4202, chord_qualities=["9th"]*4)
    plain = songcraft.change(p, "hook_dynamics", False)
    a, b = (producer._preview(q) for q in (plain,p))
    assert producer._clashes(*b) < producer._clashes(*a)


def test_after_hours_accompaniment_releases_without_rewriting_the_grip():
    p = song("Low beams", 4316, root=10, scale="minor")
    part = E.arrange(p)[0]["chords"]
    original = E.arrange(songcraft.change(p,"hook_dynamics",False))[0]["chords"]
    assert part.fingers and part.fingers == original.fingers
    assert [(t,m) for t,d,m,v in part] == [(t,m) for t,d,m,v in original]
    assert any(a[1]<b[1] for a,b in zip(part,original))
    assert all(a[1]<=b[1] and a[3]<=b[3] for a,b in zip(part,original))
    for edit in ("melody","chords","counter"):
        locked = dict(p,edited_parts=[edit])
        # Test the guitarist's damping with the same changes. A melody
        # edit keeps the pre-hook the musician was playing against.
        if edit != "chords":
            assert E.song_chords(locked) == E.song_chords(p)
        dry = songcraft.change(locked, "hook_dynamics", False)
        assert E.arrange(locked)[0]["chords"] == E.arrange(dry)[0]["chords"]
        # Isolate the damper from the automatic turnaround and right hand.
        for option in ("pre_hook_changes", "hook_comp"):
            if songcraft.available(locked, option):
                locked = songcraft.change(locked, option, False)
        assert E.arrange(locked)[0]["chords"] == E.arrange(bypass(locked))[0]["chords"]
    for title in ("Red eye","Low beams"):
        p = song(title, 4316, root=10, scale="minor")
        score, size = producer._preview(p)
        for name in ("melody","counter"):
            for t,d,m,_ in score[name]:
                if t >= size:
                    break
                assert all(min(t+d,u+w)-max(t,u) <= .9 for u,w,k,_ in score["chords"] if abs(m-k)==1)


@pytest.mark.parametrize("title", ["Harbor lights", "Parallax", "Blacktop", "Open fields", "Freight yard"])
def test_first_bar_stays_familiar_while_the_answer_changes(title):
    p = song(title, 4200)
    hooks = [line for line, bars in passages(p, "melody", "Hook") if bars == 8]
    first = [n for n in p["melody"] if n[0] < 16]
    assert all([n for n in line if n[0] < 16] == first for line in hooks)
    assert len({tuple(n[:3] for n in line) for line in hooks}) >= 2
    assert all(any(t >= 64 for t,*_ in line) for line in hooks)
    assert E.arrange(p) != E.arrange(songcraft.change(p, "hook_dynamics", False))


@pytest.mark.parametrize("title", ["Open fields", "Red dirt", "Paper moon"])
def test_verse_leads_and_custom_masks(title):
    p = song(title, 300)
    part = "counter" if voices.active(p) else "melody"
    verse, size = next(passages(p, part, "Verse"))
    assert len({int(t//16) for t,*_ in verse}) == size
    assert all(d <= 16-t%16 and 60 <= m <= 81 for t,d,m,v in verse)
    assert all(n[0]+n[1] <= b[0]+.001 for n,b in pairwise(verse))
    assert all(m%12 in theory.scale_notes(p["root"], p["scale"]) for _,_,m,_ in verse)
    sparse = songcraft.change(p, "verse_lead", False)
    assert len(next(passages(sparse, part, "Verse"))[0]) < len(verse)/2
    custom = dict(p, custom_sections=[["Verse", 8, .7, ["bass", "chords", "drums"]],
                                      ["Hook", 8, 1., E.PARTS]])
    ev, _ = E.arrange(custom)
    assert not any(t < 128 for lane in ("melody", "counter") for t,*_ in ev[lane])
    stop = dict(p, custom_sections=[["Verse", 4, .75, E.PARTS], ["Hook", 4, 1., E.PARTS]],
                transitions=dict(p["transitions"], hook_drop_beats=2.5))
    for lane in ("melody", "counter"):
        assert all(t+d <= 54.001 for t,d,*_ in E.arrange(stop)[0][lane] if t < 64)


@pytest.mark.parametrize("swing", [0., .17, .45])
def test_singer_and_fiddle_trade_phrases_even_at_max_swing(swing):
    p = song("Paper moon", 43881, swing=swing)
    ev, _ = E.arrange(p)
    assert refrain.available(p) == ("lead", "harmony")
    assert singing.vocal_takes.active(p)
    assert set(ev["counter"].roles.values()) <= {"lead", "low", "high"}
    assert {"lead", "harmony"} == {refrain.layer(k) for k in ev["counter"].roles.values()}
    assert len(ev["melody"]) > 12
    sw = drums.swing_for(p)
    for t,d,*_ in ev["melody"]:
        on = drums.apply_swing(t, sw)
        assert all(on+d <= drums.apply_swing(u, sw)+.0001 or drums.apply_swing(u+w, sw) <= on+.0001
                   for u,w,*_ in ev["counter"])
    dry = songcraft.change(p, "studio_depth", False)
    assert E.arrange(p) == E.arrange(dry)
    assert not singing.vocal_takes.active(dry)
    assert {"chords", "counter", "melody"} <= E.performance_changes(p, dry)


def test_hook_editor_preserves_country_band_and_sequencer_ownership():
    p = song("Open fields", 444)
    old = bypass(p)
    assert not E.can_edit_hooks(old)
    assert len(E.pattern_for_editing(old)["drum_grid_bars"]) == 4
    pattern = E.pattern_for_editing(p)
    assert E.can_edit_hooks(p) and len(pattern["drum_grid_bars"]) == 8
    score, size = producer._preview(p)
    assert size == 128
    for part in ("melody", "counter", "chords", "bass"):
        assert [n for n in score[part] if n[0] < size] == pattern[part]
    pattern["drum_grid_bars"][6]["perc"][3].update(on=True, vel=94, div=2)
    change = E.apply_drum_grid_bars(p, pattern["drum_grid_bars"], hooks_only=True)
    assert E.arrange(p)[0]["drums"] != E.arrange(change)[0]["drums"]
    assert E.arrange(p)[0]["bass"] == E.arrange(change)[0]["bass"]
    assert list(passages(p, "drums", "Verse")) == list(passages(change, "drums", "Verse"))
    keep = songcraft.change(change, "hook_dynamics", False)
    assert E.can_edit_hooks(keep) and len(E.pattern_for_editing(keep)["drum_grid_bars"]) == 8
    assert keep["rhythm"]["hook_edits"] == change["rhythm"]["hook_edits"]


def test_reroll_uses_new_reply_and_preserves_the_stored_performance(monkeypatch):
    p = song("Freight yard", 2462)
    before = deepcopy(p)
    monkeypatch.setattr(random, "randrange", lambda *a: 2462)
    new = E.reroll(p, "counter")
    a, b = E.arrange(p)[0], E.arrange(new)[0]
    assert p == before and new["design"]["reply_seed"] != p["seed"]
    assert b["melody"] == a["melody"] and b["bass"] == a["bass"]
    assert [n[:3] for n in b["counter"]] != [n[:3] for n in a["counter"]]


def test_user_input_and_legacy_routes_bypass_new_writers():
    p = song("Open fields", 371)
    for opts in ({"sketch": {"follow": 1}}, {"reference": {"bpm": 100}}, {"instrument_clip": {"enabled": 1}},
                 {"direction": "switch"}, {"density": "original"}, {"writing": 0},
                 {"rap": {"phrasing": 1}}, {"sounds": dict(p["sounds"], drums="kit:ref")}):
        assert not any(songcraft.active(dict(p, **opts), k) for k in songcraft.OPTIONS)
    for part in ("melody", "counter", "chords"):
        q = dict(p, edited_parts=[part])
        if part != "chords":
            assert not songcraft.available(q, "verse_lead")
        q = dict(q, fixed_harmony=True)
        assert E.arrange(q)[0][part] == E.arrange(songcraft.change(q, "hook_dynamics", False))[0][part]
    solo = E.make_plan("full country song with electric guitar solo, steel-string guitar and fiddle",
                       seed=127, length="auto_song")
    old = E.arrange(bypass(solo))[0]["melody"]
    new = E.arrange(solo)[0]["melody"]
    assert old.solos == new.solos and new.solos
    assert [n for n in new if n[0]//16 in new.solos] == [n for n in old if n[0]//16 in old.solos]


def test_string_pair_avoids_the_singers_sustained_passing_tone():
    bar = arrangement.Bar("Hook", 0, 0, 8, False, False, 1., 16)
    notes = [(0, 15., 60, 81), (0, 15., 64, 85)]
    _, pair = continuity._bow(notes, {0, 4, 7}, None, bar, False, True)
    singer = [(0, 9., pair[-1]+1, 86)]
    _, revised = continuity._bow(notes, {0, 4, 7}, None, bar, False, True, singer)
    assert pair != revised and all(abs(m-singer[0][2]) > 1 for m in revised)
