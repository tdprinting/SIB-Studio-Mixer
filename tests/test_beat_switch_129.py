"""A double-time change belongs to the chosen song, including its editor and previews."""
from copy import deepcopy
from itertools import pairwise
from unittest.mock import patch

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    beat_switch, chord_palette, compare, drums, engine as E, interplay, performance, producer, production_mix,
    songcraft, theory, variation,
)


PROMPTS = ("psychedelic trap beat switch", "Travis Scott hard")


def modal_song(text, mode, seed):
    i = seed-4310
    return E.make_plan(text, seed=seed, scale=mode, root=i % 12, length="auto_song", flow="auto",
                       swing=(.45, .0, .13)[i % 3], humanize=(0., .26, .54, .94)[i//3 % 4])


def test_modal_singer_writes_a_consonant_opening_before_the_band_reprises_it(monkeypatch):
    p = modal_song("psychedelic trap beat switch with a sung hook", "phrygian", 4316)
    earlier = deepcopy(p)
    del earlier["design"]["modal_turns"]
    source = E.voices.write(earlier)
    assert [n[2] for n in source[:3]] == [67, 69, 66]
    call = p["counter"][:3]
    assert [n[2] for n in call] == [66, 69, 66]
    assert [n[:2] for n in source] == [n[:2] for n in p["counter"]]
    monkeypatch.setattr("random.randrange", lambda *a: 39181)
    for q in (p, E.reroll(p, "bass"), E.deserialize_plan(E.serializable_plan(p))):
        line = E.arrange(q)[0]["counter"]
        for start, _ in regions(q, "Hook"):
            lead = [(round(t-start, 5), d, m) for t,d,m,v in line
                    if start <= t < start+16 and line.roles[t,m] == "lead"]
            assert lead == [n[:3] for n in call]
    assert songcraft.modal_pickups(dict(p, edited_parts=["counter"]), source) == source
    assert songcraft.modal_pickups(dict(p, edited_parts=["chords"]), source) == source
    edited = E.apply_note_edits(p, {"counter": source})
    assert edited["counter"] == source


def test_modal_resolution_keeps_the_approach_and_its_exact_release():
    p = modal_song("psychedelic trap beat switch with a sung hook", "harmonic minor", 4370)
    old = deepcopy(p)
    del old["design"]["modal_turns"]
    def answer(notes):
        return [(t-16,d,m) for t,d,m,v in notes if 16 <= t < 32]
    assert answer(E.voices.write(old)) == [(2., 3.5, 68), (5.5, 5.2, 67)]
    assert answer(p["counter"]) == [(2., 1.5, 68), (3.5, 7.2, 67)]
    short = modal_song("hard trap with a sung hook", "phrygian", 4314)
    lead = E.arrange(short)[0]["counter"]
    assert [m for t,d,m,v in lead if t//16 == 12 and lead.roles[t,m] == "lead"] == [71, 67, 65, 67]


def test_bar_seven_transposes_the_return_inside_the_mode_without_a_tritone():
    p = modal_song("Travis Scott hard trap beat switch", "dorian", 4311)
    earlier = deepcopy(p)
    del earlier["design"]["modal_turns"]
    def answer(q):
        return [m for t,d,m,v in E.arrange(q)[0]["melody"] if t//16 == 38]
    assert answer(earlier) == [70, 64, 70]
    assert answer(p) == [70, 66, 70]
    assert answer(E.deserialize_plan(E.serializable_plan(p))) == answer(p)


def regions(plan, role):
    step = 0
    for name, n, energy, parts in E.sections(plan):
        if name == role:
            yield step, step+16*n
        step += 16*n


@pytest.mark.parametrize("text,seed", [
    ("hard trap beat switch with 808 slides", 4782),
    ("hard trap beat switch for 4 bars, 4 bar final hook", 4731),
    ("hard trap beat switch for 4 bars, 4 bar final hook", 4741),
    ("psychedelic trap instrumental, beat switch, 12 bar choruses", 4772),
    ("trap beat, beat switch for the whole second verse, 3 verses, 16 bar final hook", 4770),
    ("psychedelic trap, beat switch to Halo Pad for eight bars", 4735),
    ("Travis Scott hard trap beat switch", 4733),
    ("space trap, 4 bar beat switch, 4 bar final hook", 4768),
    ("night orbit hard trap beat switch with deep 808s, 12 bar hooks", 4776),
    ("Travis Scott type beat switch for the whole second verse, 3 verses, 16 bar final hook", 4768),
])
def test_switch_keeps_the_cue_and_develops_the_answer_in_its_own_pocket(text, seed, tmp_path):
    i = seed-4730
    plan = E.make_plan(text, seed=seed, length="auto_song", flow="auto",
                       root=i%12, scale=("minor","major","harmonic minor","dorian","phrygian","minor")[i//2%6],
                       humanize=(0.,.2,.94,.5)[i//4%4], swing=(0.,.42,.18,.03)[i%4],
                       density=("balanced","open","full","balanced")[i//3%4])
    assert beat_switch.reprise(plan)
    old = deepcopy(plan)
    del old["design"]["switch_return"]
    assert not beat_switch.reprise(old)
    score, n = E.arrange(plan)
    original, size = E.arrange(old)
    assert size == n and all(original[part] == score[part] for part in ("bass", "drums"))
    assert original["melody"] != score["melody"]
    starts = list(regions(plan, "Hook"))
    assert len(starts) >= 2
    def phrase(start, length):
        return [(t-start, m) for t,d,m,v in score["melody"] if start <= t < start+length]
    call = phrase(starts[0][0], 32)
    assert len(call) >= 3 and all(phrase(a,32)==call for a,b in starts[1:])
    overlap = min(starts[0][1]-starts[0][0],starts[-1][1]-starts[-1][0])
    assert phrase(starts[-1][0],overlap) != phrase(starts[0][0],overlap)
    played, sw, _ = performance.perform(plan,"melody",score["melody"])
    for begin,stop in starts:
        notes = [(drums.apply_swing(t,sw),d,m) for t,d,m,*_ in played if begin-.4 <= t < stop-.4]
        for (t,d,m), (u,_,k) in pairwise(notes):
            assert abs(k-m) <= 7 or (u-t-d)*15/plan["bpm"] >= .18
    if seed == 4735:
        pickup = next(d for t,d,m,v in score["melody"] if t == starts[0][0]+100 and m == 61)
        assert .12 <= pickup*15/plan["bpm"] <= .17
    E.save_plan_json(plan, tmp_path/"switch.sibbeat.json")
    fresh = E.load_plan_json(tmp_path/"switch.sibbeat.json")
    assert E.arrange(fresh)==(score,n)
    E.write_midi(plan,tmp_path/"original.mid")
    E.write_midi(fresh,tmp_path/"reopened.mid")
    assert (tmp_path/"original.mid").read_bytes()==(tmp_path/"reopened.mid").read_bytes()


def test_space_keeps_a_late_held_answer_and_leaves_the_last_beat_empty():
    p = E.make_plan("space trap beat switch, 8 bar switch", seed=4733, length="auto_song",
                    flow="auto", root=3, scale="major", density="open")
    assert beat_switch.span(p) == 8
    assert beat_switch.request("8 bar switch the chords") is None
    assert beat_switch.request("beat switch to Halo Pad, 8-bar switch") == 8
    assert beat_switch.request("beat switch for four bars, 8 bar switch") == 4
    assert beat_switch.request("beat switch, 8 bar loop") is None
    assert beat_switch.reprise(p) and "switch_answer" not in p["design"]
    assert [t for t,*_ in p["melody"] if t//16 == 5] == [88]
    for q in (p, producer._take(p, "Space")):
        assert [t for t,*_ in q["melody"] if t//16 == 5] == [88]
        start, _ = next(regions(q, "Hook"))
        score = E.arrange(q)[0]
        held = [d for t,d,*_ in score["melody"] if t == start+88]
        assert len(held) == 1 and 1.75 < held[0] < 4.
        assert not any(start+92 <= t < start+96 for t,*_ in score["melody"])
        assert E.arrange(E.deserialize_plan(E.serializable_plan(q)))[0] == score
    old = dict(p, design=dict(p["design"], switch_return=0))
    assert all(t != 88 for t,*_ in producer._take(old, "Space")["melody"])
    for part in ("melody", "chords", "counter"):
        assert not beat_switch.reprise(dict(p, edited_parts=[part]))
    assert not beat_switch.reprise(E.voices.change(p, "chop"))


def test_horn_section_can_hold_all_its_notes_beside_a_guitar_solo():
    p = E.make_plan("space trap with a beat switch, a guitar solo and a flute", seed=4735,
                    root=5, scale="harmonic minor", swing=.42, density="open", flow="auto")
    assert p["sounds"]["chords"] == "live:horn"
    score = E.arrange(p)[0]
    assert score["melody"].solos and performance.section(p, "chords")
    old = dict(p, design=dict(p["design"], harmony_performance=0))
    for plan in (old, songcraft.change(p, "studio_depth", False), dict(p, edited_parts=["chords"])):
        assert not performance.section(plan, "chords")
        assert "chords" in E.performance_changes(p, plan)
    performance_now = performance.perform(p, "chords", score["chords"])[0]
    earlier = performance.perform(old, "chords", score["chords"])[0]
    assert [n[::2] for n in performance_now] == [n[::2] for n in earlier]
    assert sum(d == .025 for _,d,*_ in earlier) > 24
    assert min(d for _,d,*_ in performance_now)*15/p["bpm"] >= .045
    assert min(d for t,d,*_ in performance_now if t == 0) > 10.


def test_switch_return_leaves_the_singer_and_written_parts_in_charge():
    p = E.make_plan("psychedelic trap beat switch", seed=4782, length="auto_song")
    assert beat_switch.reprise(p)
    for plan in (E.voices.change(p,"refrain"), dict(p, density="original"),
                 *(dict(p, edited_parts=[k]) for k in ("melody","chords","counter")),
                 songcraft.change(p, "hook_dynamics", False)):
        assert not beat_switch.reprise(plan)
        old = dict(plan,design=dict(plan["design"],switch_return=0))
        assert E.arrange(plan) == E.arrange(old)
    for kw in (dict(reference={"bpm":138}),dict(instrument_clip=True),dict(sketch={"follow":True})):
        assert not beat_switch.reprise(dict(p,**kw))
    shape = [(3,2.25,59,92), (6,1.13,55,76), (8,3.06,66,79)]
    joined = shape[:]
    beat_switch.join_calls(joined,0.,144)
    assert [(t,d,m%12,v) for t,d,m,v in joined]==[(t,d,m%12,v) for t,d,m,v in shape]
    assert max(abs(x[2]-y[2]) for x,y in pairwise(joined)) <= 7
    space = [(0,1.,55,82),(8,3.,66,79)]
    beat_switch.join_calls(space,0.,144)
    assert space == [(0,1.,55,82),(8,3.,66,79)]


def kit(events, start, size=1):
    return [(round(t-start, 3), name, v) for t,name,v in events["drums"] if start<=t<start+16*size]


def back(events, start):
    return {round(t) for t, name, v in kit(events, start) if name in ("snare","clap","rim") and v >= 65}


@pytest.mark.parametrize("idea,seed,bar,bpm,mode,root,swing", [
    ("psychedelic trap beat switch", 2404, 34, 74, "major", 7, .45),
    ("hard trap beat switch with a sung hook", 2432, 36, 174, "harmonic minor", 11, .15),
])
def test_quiet_side_stick_is_still_the_backbeat_after_the_switch(idea, seed, bar, bpm, mode, root, swing):
    p = E.make_plan(idea, seed=seed, bpm=bpm, scale=mode, root=root, swing=swing, humanize=.85, flow="auto")
    q = beat_switch.change(p, 4)
    score = E.arrange(q)[0]
    start = compare.passages(q)["Beat switch"][0]
    assert back(score, start+48) == {4,12} and 16*bar >= start+64
    on_three = [(k, v) for t,k,v in kit(score, 16*bar) if abs(t-8) < .16]
    assert len(on_three) == 1 and on_three[0][0] == "rim" and 45 < on_three[0][1] < 62
    assert not E.score_changes(score, E.arrange(E.deserialize_plan(E.serializable_plan(q)))[0])


def test_fast_repeated_mallet_keeps_the_attack_and_respects_the_written_take():
    p = E.make_plan("hard trap beat switch with a sung hook", seed=2400, bpm=174, scale="phrygian",
                    root=3, swing=.15, humanize=.85, flow="auto")
    p = beat_switch.change(p, 4)
    notes = E.arrange(p)[0]["melody"]
    assert p["sounds"]["melody"] == "live:vibes"
    def play(q):
        return performance.perform(q, "melody", notes)[0]
    earlier = deepcopy(p)
    del earlier["design"]["harmony_performance"]
    new, old = play(p), play(earlier)
    assert [n[:1]+n[2:] for n in new] == [n[:1]+n[2:] for n in old]
    assert min(d for _,d,*_ in old)*15000/p["bpm"] < 42
    assert min(d for _,d,*_ in new)*15000/p["bpm"] >= 49.99
    assert all(a+d <= b for (a,d,*_), (b,*_) in pairwise(new))
    assert play(dict(p, humanize=0)) == play(dict(p, edited_parts=["melody"])) == notes
    legacy = dict(p, player_feel="driving")
    del legacy["design"]
    assert performance.ringing_line(legacy, "melody", notes) == notes
    assert len(performance._interpret(legacy, "melody", notes)[0]) == len(notes)


@pytest.mark.parametrize("text,expected", [
    ("four-bar beat switch", 4), ("8 bar beat switch", 8), ("eight-bar beat-switch", 8),
    ("beat switch for 8 bars", 8), ("16-bar beat switch", "verse"),
    ("beat switch for the whole second verse", "verse"), ("extended beat switch", "verse"),
])
def test_switch_counts_belong_to_the_second_verse_and_intro_counts_belong_to_the_opening(text, expected):
    idea = "psychedelic trap, four-bar intro, "+text
    p = E.make_plan(idea, seed=4321)
    assert p["length"] == "auto_song" and beat_switch.span(p) == expected
    assert E.sections(p)[0][:2] == ("Intro", 4)
    assert E.suggested_length(idea+", 8-bar loop") == "loop8"
    assert E.suggested_length(idea+", 4-bar loop") == "loop"
    assert not beat_switch.supported(E.make_plan("Travis Scott type beat, no "+text, seed=4321))


@pytest.mark.parametrize("text", PROMPTS)
def test_switch_length_revoices_only_the_new_groove_and_restores_the_saved_arrangement(text, tmp_path):
    p = E.make_plan(text, seed=4324, scale="minor", bpm=144, humanize=0)
    original = deepcopy(p)
    start, end = list(regions(p,"Verse"))[1]
    for bars in (4, 8, "verse"):
        q = beat_switch.change(p, bars)
        assert E.sections(q) == E.sections(p) and q["sounds"] == p["sounds"]
        assert E.section_markers(q) == E.section_markers(p)
        assert E.song_chords(p)[:start//16] == E.song_chords(q)[:start//16]
        assert compare.chart(q, "Hook") == compare.chart(q, "Final hook")
        assert compare.passages(q)["Verse 2 · bars 5–8"][0] == start+64
        assert compare.passages(q)["Verse 2 ending"][0] == end-64
        length = (end-start)//16 if bars == "verse" else bars
        score = E.arrange(q)[0]
        for i in range(length):
            step = start+i*16
            assert back(score, step) == {4,12}
            assert [n for n in score["chords"] if step <= n[0] < step+16]
            kicks = {t for t,name,v in kit(score, step) if name=="kick"}
            assert all(t-step in kicks for t,*_ in score["bass"] if step <= t < step+16)
        if length < 16:
            assert back(score, start+length*16) == {8}
        assert back(score, list(regions(q,"Hook"))[-1][0]) == {8}
        if length >= 8:
            assert compare.chart(q, "Beat switch") != compare.chart(q, "Verse 2 · bars 5–8")
        r = E.deserialize_plan(E.serializable_plan(q))
        assert not E.score_changes(score, E.arrange(r)[0])
        assert beat_switch.span(E._reroll(q, "bass", None, 4411)) == bars
        E.write_midi(q, tmp_path/f"{bars}.mid")
        assert beat_switch.change(q, None) == original
    assert p == original and len({f.read_bytes() for f in tmp_path.glob("*.mid")}) == 3


def test_shortlisted_switches_have_three_returns_and_a_shared_comparison():
    text = "psychedelic trap beat switch"
    takes = producer.shortlist(idea=text, seed=883)
    assert [beat_switch.span(p) for p in takes] == [4, 8, "verse"]
    for passage in ("Beat switch", "Verse 2 · bars 5–8", "Verse 2 ending"):
        assert passage in compare.shared(takes)
    seconds = compare.render(takes, "Verse 2 · bars 5–8", 12000)
    assert all(np.isfinite(y).all() and np.std(y) > .01 for y in seconds)
    q = E.make_plan("psychedelic trap, 8-bar beat switch", seed=702)
    assert all(beat_switch.span(producer._take(q, p["take"])) == 8 for p in takes)


def test_written_chords_custom_parts_and_earlier_switches_stay_independent():
    p = E.make_plan("trap, eight-bar beat switch, chords: Am | F | C | G", seed=4315)
    assert p["fixed_harmony"] and beat_switch.span(p) == 8
    for bars in beat_switch.SPANS:
        q = beat_switch.change(p, bars)
        assert compare.chart(q, "Beat switch") == ("Am", "F", "C", "G")
        assert E.song_chords(q) == E.song_chords(p)
    for q in (dict(p, custom_sections=E.serialize_sections(p)), dict(p, length="loop8"), dict(p, length="short"),
              dict(p, edited_parts=["drums"]), dict(p, design=dict(p["design"], switch_phrasing=0)),
              dict(p, instrument_clip={"version": 1}), dict(p, reference={"bpm": 123})):
        assert not beat_switch.available(q)
        assert beat_switch.span(q) is None
        with pytest.raises(ValueError, match="beat-switch"):
            beat_switch.change(q, "verse")
    pressed = [(0., 4., 69, 94), (7., 5., 65, 81)]
    q = E.apply_note_edits(p, {"chords": pressed})
    at = compare.passages(q)["Beat switch"][0]
    assert [(t-at, d, m, v) for t,d,m,v in E.arrange(q)[0]["chords"] if at <= t < at+16] == pressed


@pytest.mark.parametrize("idea", ["psychedelic trap beat switch", "hard trap beat switch"])
def test_slow_harmonic_rhythm_keeps_both_sides_of_the_verse_vamp(idea):
    for seed in (4200, 4204):
        p = E.make_plan(idea, seed=seed, flow="auto")
        start = next(regions(p, "Verse"))[0]//16
        call = E.song_chords(p)[start:start+4]
        reply = E.song_chords(p)[start+4:start+8]
        assert call[0] != call[-1]
        assert reply == (call[0], call[0], call[-1], call[-1])
        previous = deepcopy(p)
        del previous["design"]["switch_vamp"]
        assert E.song_chords(previous)[start+4:start+8] == (call[0],)*4
        assert E.song_chords(p)[start+8:start+12] == call
        # The actual bass and the chord cards must agree on the change.
        bass = E.arrange(p)[0]["bass"]
        if "bass" in next(parts for name,_,_,parts in E.sections(p) if name == "Verse"):
            pitch = next(m for t,d,m,*_ in bass if t//16 == start+6)
            assert pitch % 12 == theory.degree_pitch(p["root"],p["scale"],p["progression"][3]) % 12


def test_repeated_diminished_sub_is_replaced_but_single_resolving_changes_survive():
    text = "psychedelic trap beat switch"
    passing = E.make_plan(text, seed=4202, flow="auto")
    assert passing["progression"] == [0, 0, 1, 4]
    assert any("dim" in name for name in E.song_chords(passing))
    for seed in (4202, 4226, 4253):
        p = E.make_plan(text, seed=seed, flow="auto")
        assert not any("dim" in x and "dim" in y for x,y in pairwise(E.song_chords(p)))
    fixed = E.make_plan(text, seed=4226, progression=[0,0,1,1], scale="minor")
    assert fixed["progression"] == [0,0,1,1] and "switch_vamp" not in fixed["design"]
    assert any("dim" in x and "dim" in y for x,y in pairwise(E.song_chords(fixed)))


@pytest.mark.parametrize("keys", ["live:strings", "live:grand", "synth:tapekeys", "synth:halo"])
def test_hold_the_new_harmony_before_the_drum_break(keys):
    p = E.make_plan("psychedelic trap beat switch, 16-bar verses", seed=4327,
                    sounds={"chords":keys}, flow="auto", swing=.42, humanize=.6)
    old = deepcopy(p)
    del old["design"]["switch_answer"]
    before, _ = E.arrange(old)
    score, _ = E.arrange(p)
    first, end = next(regions(p, "Verse"))
    assert end-first == 256
    assert all(score[k] == before[k] for k in ("bass", "drums", "counter", "melody"))
    assert E.song_chords(p) == E.song_chords(old)
    onsets = []
    for index in (6,14):
        start = first+index*16
        assert not any(start <= t < start+32 for t,*_ in before["chords"])
        notes = [(t-start,d,m,v) for t,d,m,v in score["chords"] if start <= t < start+32]
        assert 0 < min(t for t,*_ in notes) <= 6
        assert 12 < max(t+d for t,d,*_ in notes) < 16
        onsets.append(sorted({t for t,*_ in notes}))
        assert len(onsets[-1]) == (1 if keys in ("live:strings", "synth:halo") else 2)
    assert onsets[0] != onsets[1]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == score
    for q in (dict(p, edited_parts=["chords"]), dict(p, custom_sections=E.serialize_sections(p)),
              dict(p, reference={"bpm":144}), songcraft.change(p, "hook_dynamics", False)):
        prior = deepcopy(q)
        del prior["design"]["switch_answer"]
        assert E.arrange(prior) == E.arrange(q)


def test_one_verse_switch_sits_out_the_return_and_expands_back_to_its_saved_groove():
    p = E.make_plan("psychedelic trap beat switch", seed=4327)
    first = E.arrange(p)
    q = producer.set_verses(p, 1)
    assert "Beat switch" not in compare.passages(q)
    score, _ = E.arrange(q)
    for start, end in regions(q, "Hook"):
        assert back(score, start) == {8}
    assert E.arrange(producer.set_verses(q, 2)) == first


@pytest.mark.parametrize("idea", PROMPTS)
def test_turn_changes_meter_without_moving_the_tempo_or_erasing_the_original_groove(idea):
    patterns, hats = set(), set()
    for seed in range(770, 796):
        p = E.make_plan(idea, bpm=149, seed=seed, swing=.45, humanize=.85, scale="minor")
        assert beat_switch.supported(p) and songcraft.active(p) and E.studio_depth.active(p)
        assert p["bpm"] == 149 and p["transitions"]["bridge_tape_stop"]
        first, second = regions(p, "Verse")
        before, after = first[0], second[0]
        ev, bars = E.arrange(p)
        for i in range(4):
            assert back(ev,before+i*16) == {8}
            assert back(ev,after+i*16) == {4,12}
        # The orbit version returns to half-time after a four-bar double.
        assert back(ev,after+64) == ({8} if p.get("rap") else {4,12})
        if p.get("rap"):
            assert not any(k=="kick" for t,k,v in kit(ev,before+64,4))
        kicks = tuple(t for t,k,v in kit(ev,after,2) if k=="kick")
        assert kicks[0] == 0 and all(b-a >= 2 for a,b in pairwise(kicks))
        patterns.add(kicks)
        hats.add(tuple(round(t) for t,k,v in kit(ev,after,2) if k in ("hat","openhat")))
        assert all(t-after in kicks for t,*_ in ev["bass"] if after <= t < after+32)
        hook = compare.passages(p)["Hook"][0]
        assert variation.signature(p)["kick"] == [t for t,k,v in kit(ev,hook,2) if k == "kick"]
        assert compare.passages(p)["Beat switch"][0] == after
        assert compare.chart(p,"Beat switch")[0] != compare.chart(p,"Verse")[0]
        assert len(compare.chart(p,"Beat switch")) == 4
    assert len(patterns) >= 14 and len(hats) >= 3


@pytest.mark.parametrize("idea", PROMPTS)
@pytest.mark.parametrize("length", ["loop","loop8","short"])
def test_even_short_requests_get_both_pulses(idea, length):
    p = E.make_plan(idea, length=length, seed=89, humanize=0)
    score, n = E.arrange(p)
    if length == "short":
        first, last = [a for a,b in regions(p,"Hook")]
    else:
        first, last = 0, n*8
    assert back(score,first) == {8} and back(score,last) == {4,12}
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == score


@pytest.mark.parametrize("idea", PROMPTS)
def test_explicit_chords_manual_instruments_and_legacy_switch_takes_are_respected(idea):
    p = E.make_plan(idea, seed=448, progression=[0,3,5,4], scale="minor")
    assert compare.chart(p,"Beat switch") == compare.chart(p,"Verse")
    assert E.can_edit_hooks(p) and len(E.pattern_for_editing(p)["drum_grid_bars"]) == 8
    for q in (dict(p,density="full"), E.set_rhythm(p,"fills","more"),
              production_mix.change(p,False), dict(p,edited_parts=["bass"])):
        with patch.object(beat_switch, "feet", side_effect=AssertionError):
            E.arrange(q)
    q = E.apply_note_edits(p, {"bass":[(1, 8, 36, 104, None)]})
    assert not beat_switch.phrased(q)
    at = list(regions(q,"Verse"))[-1][0]
    assert (at+1, 8., 36, 104, None) in E.arrange(q)[0]["bass"]
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    q = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    assert not beat_switch.phrased(q) and "Beat switch" not in compare.passages(q)
    assert kit(E.arrange(q)[0], at, 2) == kit(E.arrange(q)[0], at+128, 2)
    old = deepcopy(p)
    del old["design"]["switch_phrasing"]
    for q in (old, dict(p, reference={"bpm":147}), dict(p, sketch={"follow":1}),
              dict(p, instrument_clip={"enabled":True}), dict(p, sounds=dict(p["sounds"],drums="kit:ref"))):
        assert not beat_switch.supported(q) and not interplay.supported(q) and not songcraft.supported(q)
    assert not beat_switch.supported(E.make_plan("Travis Scott hard without a beat switch",seed=5))


def test_hear_the_switch_and_final_hook_in_matched_auditions():
    plans = [dict(E.make_plan("psychedelic trap beat switch with sung hook",bpm=146,seed=i),take="Hook")
             for i in (231, 232)]
    for p in plans:
        ev = E.arrange(p)[0]
        lead = ev["melody"]
        words = ev["counter"]
        for a,b in regions(p,"Hook"):
            assert not any(abs(t-s)<.37 for t,*_ in lead if a<=t<b for s,*_ in words if a<=s<b)
        last = list(regions(p,"Hook"))[-1]
        assert compare.passages(p)["Final hook"][0] == last[0]
    for passage in ("Beat switch","Final hook"):
        assert passage in compare.shared(plans)
        pairs = compare.render(plans,passage,12000)
        assert all(a.shape == (round(64*12000*15/146),2) and np.std(a) > .01 for a in pairs)
        assert not np.array_equal(*pairs)


@pytest.mark.parametrize("scale", chord_palette.MODAL_TURNS)
@pytest.mark.parametrize("idea", ["hard trap beat switch", "Travis Scott hard trap beat switch"])
def test_modal_switch_changes_the_played_bass_and_harmony_and_returns_to_the_hook(idea, scale):
    turns = set()
    for seed in (4310, 4322, 4363, 4375):
        p = E.make_plan(idea, seed=seed, scale=scale, root=seed % 12, length="auto_song")
        assert p["design"]["modal_turns"] == 1
        switch = compare.chart(p, "Beat switch")
        assert switch[0] != compare.chart(p, "Verse")[0]
        assert compare.chart(p, "Hook") == compare.chart(p, "Final hook")
        assert all(not any(s in name for s in ("dim", "aug", "sus(b2)", "(b9)")) for name in E.song_chords(p))
        score, _ = E.arrange(p)
        start = compare.passages(p)["Beat switch"][0]
        _, _, degrees, colors = chord_palette.resolve(switch, p["root"], scale)
        for i, (degree, quality) in enumerate(zip(degrees, colors)):
            first = start+i*16
            bass = next(n[2] for n in score["bass"] if first <= n[0] < first+16)
            assert bass % 12 == theory.degree_pitch(p["root"], scale, degree) % 12
            played = {m % 12 for t, d, m, v in score["chords"] if first <= t < first+16}
            expected = theory.voice_chord(p["root"], scale, degree, quality=quality)
            assert played and played <= {k % 12 for k in expected}
        assert tuple(degrees) in chord_palette.MODAL_TURNS[scale]
        turns.add(tuple(degrees))
        if seed == 4363:
            loaded = E.deserialize_plan(E.serializable_plan(p))
            assert E.arrange(loaded)[0] == score
            assert compare.chart(loaded, "Beat switch") == switch
    assert len(turns) >= 2


@pytest.mark.parametrize("scale", chord_palette.MODAL_TURNS)
def test_modal_choices_keep_written_charts_edited_bass_and_preexisting_takes(scale):
    text = "hard trap beat switch"
    p = E.make_plan(text, seed=4363, scale=scale, progression=[0, 4, 1, 6], chord_qualities=["triad"]*4)
    assert p["progression"] == [0, 4, 1, 6]
    assert compare.chart(p, "Beat switch") == compare.chart(p, "Verse")
    generated = E.make_plan(text, seed=4363, scale=scale)
    old = deepcopy(generated)
    del old["design"]["modal_turns"]
    for q in (old, songcraft.change(generated, "hook_dynamics", False),
              E.update_chord_bar(generated, 0, 3, "add9"),
              E.apply_note_edits(generated, {"bass": [(0., 7., 38, 100, None)]})):
        assert compare.chart(q, "Beat switch") == compare.chart(q, "Verse")
    for opts in ({"density": "original"}, {"reference": {"bpm": 151}}, {"sounds": {"drums": "kit:ref"}}):
        assert "modal_turns" not in E.make_plan(text, seed=4363, scale=scale, **opts)["design"]
