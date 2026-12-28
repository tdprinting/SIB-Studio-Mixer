"""Slow R&B: a real bassist on the same kick, with an independent take."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import after_hours, drums, engine as E, performance, songcraft, theory


def preset(title, seed):
    item = next(p for p in E.BEAT_PRESETS if p["name"].endswith(title))
    kwargs = {k:item[k] for k in ("idea", "style", "mood", "bpm", "flow", "chord_rhythm") if k in item}
    return E.make_plan(**kwargs, seed=seed, swing=item["swing"]/100, humanize=item["humanize"]/100)


def test_backing_beats_and_live_rnb_preset_start_in_the_advertised_arrangement():
    for seed in (13, 254, 4355):
        rnb = preset("Still awake", seed)
        rap = preset("Side streets", seed)
        country = preset("Tin roof", seed)
        assert all(p["length"] == "auto_song" for p in (rnb, rap, country))
        assert after_hours.finger_bass(rnb) and rnb["sounds"]["bass"] == "live:bass"
        assert rnb["vocal_hook"]["mode"] == "duet"
        assert (rnb["sounds"]["melody"], rnb["sounds"]["chords"]) == ("live:jazzgtr", "live:stage73")
        assert rap["rap"]["flow"] == "swing" and rap["effect"]["mode"] == "slices"
        assert E.sub_bass.voice(rap) == "punch" and rap["sounds"]["chords"] == "synth:tapekeys"
        assert country["sounds"]["melody"] == "live:harmonica"
        assert country["sounds"]["chords"] == "live:steelgtr"
        for p in (rap, country):
            assert songcraft.active(p, "open_hook") and not songcraft.active(p, "verse_lead")
            assert not E.voices.used(p)
            assert not after_hours.finger_bass(p)


def test_duet_catches_the_offbeat_and_recalls_the_call_without_crowding_the_reply():
    openings, pairs = set(), set()
    for seed in range(6500, 6564):
        p = preset("Still awake", seed)
        cue = p["rhythm"]["cell"][0]
        line = p["counter"]
        head = tuple(t for t,*_ in line if t < 16)
        assert p["vocal_hook"]["duet_cue"] == cue and cue in head
        assert all(0 < d <= 16-t%16+.00001 for t,d,*_ in line)
        assert all(a+d <= b+.00001 for (a,d,*_), (b,*_) in pairwise(line))
        assert [t for t in head] == pytest.approx([t-64 for t,*_ in line if 64 <= t < 80])
        assert max(t+d for t,d,*_ in line if t < 16) == pytest.approx(14.5)
        assert max(t+d for t,d,*_ in line if 16 <= t < 32) <= 27.5
        openings.add(head)
        pairs.add(tuple(t for t,*_ in line if t < 32))
    assert len(openings) >= 32 and len(pairs) >= 50


def test_duet_cue_is_saved_with_the_singers_across_rerolls_and_chord_edits(monkeypatch):
    p = preset("Still awake", 4331)
    monkeypatch.setattr("random.randrange", lambda *a: 4330)
    q = E.reroll(p, "drums")
    assert q["rhythm"]["cell"] != p["rhythm"]["cell"]
    assert E.voices.write(q) == q["counter"] == p["counter"]
    after = E.update_chord_bar(q, 2, degree=(q["progression"][2]+2)%7)
    r = E.deserialize_plan(E.serializable_plan(after))
    assert [n[:2] for n in E.voices.write(r)] == [n[:2] for n in p["counter"]]
    assert E.voices.change(E.voices.change(p, "off"), "duet") == p
    for opts in (dict(density="original"), dict(bpm=120), dict(reference={"bpm": 80})):
        old = E.make_plan("soulful R&B duet", seed=4331, **opts)
        assert "duet_cue" not in old.get("vocal_hook", {})


@pytest.mark.parametrize("seed,bar,expected", [(92179,7,62), (92120,40,67), (92172,41,63)])
def test_held_duet_vowels_leave_the_third_and_featured_guitar_clear(seed, bar, expected):
    p = E.make_plan("Full slow R&B song with jazz guitar, Stage 73, warm electric bass and a wordless duet",
                    seed=seed, root=3, scale="major", style="rnb", mood="romantic", bpm=76,
                    chord_rhythm="sustain", humanize=.39, swing=.13, environment="off")
    ev = E.arrange(p)[0]
    line = [(t%16, d, m) for t,d,m,_ in ev["counter"]
            if t//16 == bar and ev["counter"].roles[t,m] in ("lead", "reply")]
    assert any(m == expected and d > 2 for t,d,m in line)
    if seed == 92172:
        assert bar in ev["melody"].solos
        assert [m for t,d,m,v in ev["melody"] if t//16==bar] == [68,67,68]
        assert [m for _,_,m in line] == [70,63]
    elif seed == 92120:
        assert any(d < 1 and m == 68 for _,d,m in line)


@pytest.mark.parametrize("text,seed,bar,part,pitches", [
    ("R&B song with a wordless duet and electric bass", 92145, 16, "counter", [70, 71, 70, 68]),
    ("R&B at 78 bpm with wordless vocals", 92186, 34, "melody", [63, 68, 67]),
    ("soulful R&B at 86 bpm with guitar and piano", 92163, 16, "melody", [63, 66, 65]),
])
def test_bass_waits_for_a_held_suspension_without_changing_the_hook(text, seed, bar, part, pitches):
    p = E.make_plan(text, seed=seed, length="auto_song", flow="auto")
    before = dict(p, design={k: v for k,v in p["design"].items() if k != "bass_cues"})
    a, b = (E.arrange(q)[0] for q in (before, p))
    assert E.score_changes(a, b) == {"bass"}
    assert [m for t,d,m,v in b[part] if t//16 == bar] == pitches
    assert [(t,v) for t,d,m,v,g in b["bass"]] == [(t,v) for t,d,m,v,g in a["bass"]]

    def overlap(score):
        def played(k):
            notes, sw, _ = performance.perform(p, k, score[k])
            return [(drums.apply_swing(t, sw), d, m) for t,d,m,v,*_ in notes if (t+.3)//16 == bar]
        return max([0.] + [min(t+d, u+w)-max(t, u) for t,d,m in played(part) for u,w,k in played("bass")
                           if (m-k) % 12 == 1])

    assert overlap(a) * 15 / p["bpm"] > .43 and not overlap(b)
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == b


def test_bass_cues_stay_with_the_player_through_melody_edits_and_rerolls(monkeypatch):
    p = E.make_plan("R&B song with a wordless duet and electric bass", seed=92145, length="auto_song")
    cues = deepcopy(p["design"]["bass_cues"])
    assert cues
    bass = E.arrange(p)[0]["bass"]
    monkeypatch.setattr("random.randrange", lambda *a: 12341)
    for part in ("melody", "counter"):
        q = E.reroll(p, part)
        assert q["design"]["bass_cues"] == cues and E.arrange(q)[0]["bass"] == bass
    q = E.update_chord_bar(p, 0, degree=2)
    assert [row for row in q["design"]["bass_cues"] if row[0]] == [row for row in cues if row[0]]
    new = E.reroll(q, "bass")
    assert new["design"]["bass_cues"] == after_hours.suspension_cues(q)
    assert p["design"]["bass_cues"] == cues


@pytest.mark.parametrize("idea,seed,root,pickup", [
    ("R&B instrumental", 2375, 40, 38), ("R&B instrumental", 2422, 40, 38),
    ("R&B song with a wordless duet and electric bass", 2403, 39, 37),
])
def test_bridge_pickup_resolves_below_the_held_ninth(idea, seed, root, pickup):
    p = E.make_plan(idea, seed=seed, length="auto_song", flow="auto")
    assert after_hours.finger_bass(p)
    score = E.arrange(p)[0]
    phrase = [(t % 16, m) for t, d, m, *_ in score["bass"] if t//16 == 43]
    assert phrase == [(0, root), (11, pickup)]
    original = [(0, 10, root, 87, None), (11, 1.55, pickup+11, 70, None)]
    chord = {m % 12 for t,d,m,v in score["chords"] if t//16 == 43}
    for q in (dict(p, edited_parts=["chords"]), dict(p, edited_parts=["bass"]),
              dict(p, design=dict(p["design"], finger_bass=0)), E.set_rhythm(p, "bass", "lock")):
        assert E.songcraft.bass_approach(q, original, chord, 3) == original


@pytest.mark.parametrize("seed", [92113, 92114, 92115, 92116, 92117, 92121, 92134, 92149])
def test_reroll_keeps_the_muted_percussion_and_answers_the_same_kick(seed, monkeypatch):
    p = E.make_plan("R&B at 78 bpm with wordless vocals", seed=seed, length="auto_song",
                    swing=.44, flow="auto")
    old = deepcopy(p)
    first = E.arrange(p)[0]
    monkeypatch.setattr("random.randrange", lambda *a: seed*32+13)
    q = E.reroll(p, "bass")
    last = E.arrange(q)[0]
    assert first and after_hours.finger_bass(q)
    assert E.score_changes(first, last) == {"bass"}
    assert [n[:3] for n in first["bass"]] != [n[:3] for n in last["bass"]]
    assert p == old and q["rhythm"]["seed"] == seed and q["rhythm"]["bass_seed"] == q["seed"]
    assert q["sounds"] == p["sounds"] and E.sections(q) == E.sections(p)
    assert not E.score_changes(last, E.arrange(E.deserialize_plan(E.serializable_plan(q)))[0])
    drumming = ["drums" in parts for _,bars,_,parts in E.sections(q) for _ in range(bars)]
    for plan, score in ((p, first), (q, last)):
        kick = {t for t,k,_ in score["drums"] if k == "kick"}
        ghost = {drums.apply_swing(t, drums.swing_for(plan)) for t,k,_ in score["drums"] if k == "deadpluck"}
        assert all(t in kick for t,*_ in score["bass"] if drumming[int(t//16)])
        for (a,_,m,*_), (b,_,n,*_) in pairwise(score["bass"]):
            assert abs(m-n) <= 12 or b-a > 16
        line, sw, _ = performance.perform(plan, "bass", score["bass"])
        for t,d,*_ in line:
            start = drums.apply_swing(t,sw)
            assert d*15/plan["bpm"] >= .045
            assert not any(start <= u < start+d for u in ghost)


def test_bass_setting_is_part_of_the_performance_and_leaves_player_edits_alone():
    p = preset("Still awake", 4415)
    old = dict(p, design={k:v for k,v in p["design"].items() if k != "finger_bass"})
    assert not after_hours.finger_bass(old)
    assert E.arrange(p)[0]["bass"] != E.arrange(old)[0]["bass"]
    recast = dict(p,sounds=dict(p["sounds"], bass="synth:808"))
    assert E.arrange(p)[0]["bass"] == E.arrange(recast)[0]["bass"]
    high = theory.set_octaves(p, {"bass":1})
    assert E.arrange(high)[0]["bass"] == theory.transpose_bass(E.arrange(p)[0]["bass"],1)
    for opts in (dict(edited_parts=["bass"]), dict(edited_parts=["drums"]), dict(density="original"),
                 dict(reference={"bpm":76}), dict(rhythm=dict(p["rhythm"],sub=True)),
                 *(dict(rhythm=dict(p["rhythm"],bass=mode)) for mode in ("space","lock","bounce"))):
        manual = dict(p, **opts)
        assert not after_hours.finger_bass(manual)
        assert E.arrange(manual) == E.arrange(dict(old, **opts))
