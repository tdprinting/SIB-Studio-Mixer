"""A country band with a half-time rhythm section, from prompts to the mixer."""
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    backbeat, compare, country, country_player, country_trap, drums, engine as E,
    hi_hats, performance, producer, production_mix, songcraft, sub_bass, variation,
)


def gravel(**options):
    preset = next(row for row in E.BEAT_PRESETS if row["name"] == "Country · Gravel drive")
    return E.make_plan(preset["idea"], **dict(dict(seed=892, bpm=preset["bpm"], root=9,
                                                   scale="minor", humanize=.37), **options))


@pytest.mark.parametrize("idea", [
    "country rap", "country-rap song", "country trap instrumental", "country hip-hop beat",
    "country song with trap drums", "country guitar and a trap beat", "Nashville trap",
    "modern country rap beat", "trap country instrumental", "country meets hip hop",
])
def test_country_rap_uses_a_country_writer_and_half_time_drums(idea):
    p = E.make_plan(idea, seed=4527, flow="auto")
    assert p["style"] == "country" and country_trap.active(p) and not p["playing"]["train"]
    assert p["length"] == "auto_song" and 124 <= p["bpm"] <= 148
    assert p["sounds"]["bass"] == "synth:808" and sub_bass.supported(p)
    assert p["sounds"]["drums"] in ("kit:wideclap", "kit:dryroom", "kit:melodic_trap")
    assert production_mix.studio_kit(p) == "float" and "Country trap" in E.describe(p)
    assert hi_hats.available(p) and backbeat.available(p)
    assert country_player.active(p, "melody")
    assert songcraft.active(p, "verse_lead") == ("instrumental" in idea)


@pytest.mark.parametrize("text", [
    "country song with a deep 808", "country instrumental", "country song to rap over",
    "country shuffle with a fiddle", "honky tonk country trap", "country radio instrumental",
    "modern country beat with no trap drums", "country song without rap", "country pop, no trap kit",
    "country with a trap guitar and brushes", "bluegrass country rap",
])
def test_ordinary_country_beat_and_named_bands_keep_their_drummers(text):
    p = E.make_plan(text, seed=4527)
    assert country.enabled(p) and not country_trap.active(p)
    assert not hi_hats.available(p) and not sub_bass.supported(p)
    assert "treatment" not in p
    assert p["sounds"]["drums"] in ("kit:country", "kit:roadhouse", "kit:brushroom")
    if p["sounds"]["drums"] == "kit:brushroom":
        assert country.enabled(p) in ("brushes", "porch")


def test_pinned_bass_charts_singers_and_imported_kit_take_precedence():
    p = E.make_plan("country trap at 95 BPM, no 808, chords: G | C | Em | D", seed=4472)
    assert p["bpm"] == 95 and p["sounds"]["bass"] == "live:bass" and p["fixed_harmony"]
    assert compare.chart(p, "Hook") == ("G", "C", "Em", "D")
    assert not sub_bass.supported(p)
    for source, expected in (("electric bass", "live:bass"), ("upright bass", "live:upright")):
        q = E.make_plan("country rap with "+source, seed=4472)
        assert q["sounds"]["bass"] == expected
        assert not any(g for *_,g in E.arrange(q)[0]["bass"])
    q = gravel(sounds={"bass": "live:upright", "drums": "kit:softroom"})
    assert q["sounds"]["bass"] == "live:upright" and q["sounds"]["drums"] == "kit:softroom"
    assert not sub_bass.supported(q)
    for options in (dict(reference={"style":"country"}), dict(sounds={"drums":"kit:ref"}),
                    dict(density="original"), dict(style="melodic_trap")):
        assert not country_trap.active(gravel(**options))
    q = E.make_plan("country rap with a sung hook", seed=4472)
    assert E.voices.active(q) and country_trap.active(q) and not songcraft.active(q, "verse_lead")
    q = E.make_plan("country trap beat, no drums",seed=4472)
    score = E.arrange(q)[0]
    assert not score["drums"] and score["bass"] and not hi_hats.available(q)
    assert score["bass"] == E.arrange(E.make_plan("country trap beat", seed=4472))[0]["bass"]


def test_two_bar_call_and_808_have_one_clock_and_distinct_kit_takes():
    signatures = set()
    for i in range(24):
        p = gravel(seed=4410+i, swing=.45, length="loop8", humanize=.84)
        score, count = E.arrange(p)
        assert count == 8 and score["bass"] and any(g for *_,g in score["bass"])
        kit = score["drums"]
        kicks = {t for t,k,v in kit if k=="kick"}
        assert {round(t) for t,k,v in kit if k in ("clap","rim","snare") and v>80} == set(range(8,128,16))
        assert all(b-a >= 2 for a,b in pairwise(sorted(kicks)))
        assert all(t in kicks and (g is None or 0 < abs(m-g) <= 12) for t,d,m,v,g in score["bass"])
        assert all(a+d <= b for (a,d,*_), (b,*_) in pairwise(score["bass"]))
        assert variation.signature(p)["kick"] == sorted(t for t in kicks if t < 32)
        signatures.add(tuple(sorted(t for t in kicks if t < 32)))
        assert any(t != int(t) for t,k,v in kit if k=="hat")
        assert sub_bass.voice(p) == "round"
        assert E.arrange(E.deserialize_plan(E.serializable_plan(p))) == (score,count)
    assert len(signatures) >= 9


def test_rap_mutes_and_edits_keep_the_picked_part_and_its_drum_mics():
    p = gravel(length="loop8")
    assert [p["sounds"][k] for k in ("melody","chords","counter")] == ["live:solo","live:steelgtr","live:banjo"]
    assert hi_hats.style(p) == "triplets" and E.guitar.accompany(p)
    old = deepcopy(p)
    ev = E.arrange(p)[0]
    dry = E.arrange(backbeat.change(hi_hats.change(p,"off"),"off"))[0]
    assert not any(k in ("snare","clap","rim","hat","openhat") for t,k,v in dry["drums"])
    assert all(ev[k] == dry[k] for k in E.PARTS if k != "drums")
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    q = E.apply_drum_grid_bars(p, grid)
    assert E.arrange(q)[0]["bass"] == ev["bass"]
    assert E._drum_options(q) == E._drum_options(p)
    assert not hi_hats.available(q)
    for part in ("bass","melody","drums","chords"):
        q = E._reroll(p,part,None,4462)
        assert country_trap.active(q) and q["sounds"] == p["sounds"] and q["design"] == p["design"]
        assert E.sections(q) == E.sections(p)
    q = E.apply_note_edits(p, {"bass": [(3., 2.5, 36, 106, None)]})
    assert E.arrange(q)[0]["bass"] == [(3., 2.5, 36, 106, None)]
    assert p == old


def test_both_ensembles_can_be_auditioned_and_exported(tmp_path):
    p = gravel(length="loop")
    acoustic = producer.change_instruments(p, "acoustic")
    assert acoustic["sounds"]["bass"].startswith("live:") and not sub_bass.supported(acoustic)
    assert producer.change_instruments(acoustic, "restore")["sounds"] == p["sounds"]
    assert production_mix.studio_kit(acoustic) is None
    for i,q in enumerate((p,acoustic)):
        result = E.render(q, 12000)[1]
        assert result.shape == (round(12000*4*240/p["bpm"]), 2)
        assert np.isfinite(result).all() and .01 < np.std(result) < .38
        E.write_midi(q, tmp_path/f"{i}.mid")
    assert (tmp_path/"0.mid").read_bytes() != (tmp_path/"1.mid").read_bytes()
    assert all(np.std(clip) > .01 for clip in compare.render([p,acoustic],"Loop",12000))


def test_auto_producer_keeps_requested_chops_slides_and_tuning():
    plans = producer.shortlist(idea="country trap beat with deep sliding 808 and descending hat rolls",
                               length="loop", seed=77, swing=.45)
    assert len({(q["bpm"],q["root"],q["scale"]) for q in plans}) == 1
    for q in plans:
        assert country_trap.active(q) and sub_bass.low(q)
        assert hi_hats.tuning(q) == "down"
        assert any(g is not None for *_,g in E.arrange(q)[0]["bass"])


@pytest.mark.parametrize("idea,seed,bpm,root,swing,humanize,length,bar,note,next_root", [
    ("country with trap drums and an electric bass", 4422,136,2,.07,.6,"auto_song",23,35,38),
    ("country with trap drums and an electric bass", 4427,123,7,.45,.96,"loop",1,39,39),
    ("country with trap drums and an electric bass", 4426,82,6,.45,.6,"bridge_switch",14,35,30),
    ("country with trap drums and an electric bass", 4503,172,11,.07,.96,"bridge_switch",14,40,35),
    ("country rap beat", 4473,172,5,.25,.3,"verse_first",53,31,29),
    ("country rap with banjo, guitar chords and a deep sliding 808, triplet hats",
     4424,156,4,.25,0.,"verse_first",53,35,36),
])
def test_bass_answers_reach_the_next_downbeat_in_one_octave(
        idea, seed, bpm, root, swing, humanize, length, bar, note, next_root):
    p = E.make_plan(idea, seed=seed, bpm=bpm, root=root, swing=swing, humanize=humanize,
                    length=length, flow="auto", progression="country_classic")
    score = E.arrange(p)[0]
    bass = score["bass"]
    t, d, key, v, g = [n for n in bass if n[0]//16 == bar][-1]
    assert key == note and next(m for u,w,m,*_ in bass if u == 16*(bar+1)) == next_root
    role, parts = [(role, parts) for role,n,_,parts in E.sections(p) for _ in range(n)][bar]
    if "drums" in parts:
        assert any(u == t and k == "kick" for u,k,_ in score["drums"])
    else:
        assert role == "Bridge" and not any(u//16 == bar for u,k,v in score["drums"])
    assert all(abs(a[2]-b[2]) <= 12 for a,b in pairwise(bass))
    if p["sounds"]["bass"] == "live:bass":
        assert g is None
        assert not any((m-key) % 12 == 1 and min(t+d,u+w)-max(t,u) > 1.25
                       for u,w,m,_ in score["chords"])
    if sub_bass.low(p):
        normal = E.arrange(sub_bass.change(p, lower=False))[0]["bass"]
        assert [(u,w,m % 12,l) for u,w,m,l,_ in bass] == [(u,w,m % 12,l) for u,w,m,l,_ in normal]


@pytest.mark.parametrize("idea,seed,root,swing,humanize,length,parts", [
    ("country trap instrumental", 4443,11,.45,.96,"auto_song",("chords","melody")),
    ("country rap song with a wordless refrain", 4431,11,.07,.96,"verse_first",("chords",)),
    ("country with trap drums and an electric bass", 4461,5,0.,.3,"bridge_switch",("bass",)),
])
def test_fast_picking_and_last_live_bass_notes_clear_the_restrike(
        idea, seed, root, swing, humanize, length, parts):
    p = E.make_plan(idea, seed=seed, root=root, bpm=172, swing=swing, humanize=humanize,
                    length=length, flow="auto")
    score = E.arrange(p)[0]
    for part in parts:
        seq, sw, _ = performance.perform(p, part, score[part])
        assert seq and min(d for _,d,*_ in seq)*15000/p["bpm"] >= 45
        ends = {}
        for t,d,m,*_ in seq:
            start = drums.apply_swing(t, sw)
            hand = m if part == "chords" else 0
            assert ends.get(hand, 0.) <= start+.001
            ends[hand] = start+d


def test_country_rap_wordless_refrain_is_sung_and_the_verse_stays_available():
    text = "country rap song with a wordless refrain"
    p = E.make_plan(text, seed=4450, bpm=82, root=6, swing=.45, humanize=.6, length="auto_song", flow="auto")
    assert p["vocal_hook"]["mode"] == "refrain" and not songcraft.active(p, "verse_lead")
    line = E.arrange(p)[0]["counter"]
    assert [m for t,d,m,v in line if t//16 == 7 and line.roles[t,m] == "lead"] == [66,68,66,64]
    assert E.voices.request("country rap with a wordless hook") == "refrain"
    assert E.voices.request("rap with a wordless chorus") == "refrain"
    assert E.voices.request("trap with vocal chops, no wordless refrain") == "chop"
    for text in ("no wordless hook", "no drums or wordless refrain", "without a wordless duet"):
        assert not E.voices.active(E.make_plan("country rap, "+text, seed=4450))


def test_sung_turn_and_answering_pickup_resolve_without_moving_the_landing():
    p = E.make_plan("country trap with piano, pedal steel and a duet", seed=4475, bpm=123, root=7,
                    swing=.45, humanize=.96, length="bridge_switch", flow="auto", progression="country_classic")
    earlier = dict(p, design=dict(p["design"], vocal_pickups=0))
    a, b = [E.arrange(q)[0] for q in (earlier, p)]
    assert a["melody"] == b["melody"] and 55 in b["melody"].solos
    def lead(score):
        notes = score["counter"]
        return [(t%16,d,m) for t,d,m,v in notes if t//16 == 55 and notes.roles[t,m] == "lead"]
    old, new = lead(a), lead(b)
    assert [m for t,d,m in new] == [63,62,63,67,65]
    assert new[2:] == old[2:] and new[0][1] == 1. < old[0][1]
    assert sum(old[1][:2]) == pytest.approx(sum(new[1][:2]))
    p = E.make_plan("country rap song with a wordless refrain", seed=4444, bpm=82, root=0,
                    swing=0, humanize=0, length="song", flow="auto", progression="country_classic")
    score = E.arrange(p)[0]
    assert [(t%16,m) for t,d,m,v in score["melody"] if t//16 == 31] == [(8,65),(12,63),(13,62)]
    assert any(t == 31*16+11 and m == 38 for t,d,m,*_ in score["bass"])
