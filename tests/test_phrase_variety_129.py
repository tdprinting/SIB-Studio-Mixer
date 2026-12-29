"""Original phrases keep the requested groove and vary between performances."""
from itertools import pairwise
import pytest

from sib_studio.core.beatgen import country, drums, engine as E, flow, theory


def test_radio_fiddle_resolves_against_the_alternating_fifth_on_both_returns():
    from sib_studio.core.beatgen import performance, producer
    plan = producer.shortlist(idea="modern country radio instrumental", seed=2378, length="auto_song")[2]
    assert plan["sounds"]["melody"] == "live:solo"
    legacy = dict(plan, design={k:v for k,v in plan["design"].items() if k != "country_suspensions"})
    old, now = (E.arrange(p)[0] for p in (legacy, plan))
    for bar in (24, 44):
        def phrase(score):
            return [n for n in score["melody"] if n[0]//16 == bar]
        a, b = phrase(old), phrase(now)
        assert [n[2] for n in a] == [n[2] for n in b] == [66, 71, 67, 66]
        assert b[:2] == a[:2] and b[-1] == a[-1] and b[2][0] > a[2][0]
        assert (bar*16+8, 30) in {(t, m) for t, _, m, *_ in now["bass"]}
        for score, lo, hi in ((old, .26, .34), (now, .09, .21)):
            played, _, _ = performance.perform(plan, "melody", score["melody"])
            held, = [d*15/plan["bpm"] for t,d,m,*_ in played if bar*16+7 <= t < bar*16+10 and m == 67]
            assert lo < held < hi
    assert old["bass"] == now["bass"] and old["drums"] == now["drums"]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(plan)))[0] == now
    for key in ("melody", "chords"):
        assert E.arrange(dict(plan, edited_parts=[key])) == E.arrange(dict(legacy, edited_parts=[key]))


@pytest.mark.parametrize("key", ("late", "float"))
def test_atmospheric_phrases_start_in_different_parts_of_the_beat(key):
    calls, lines = [], set()
    for seed in range(384):
        kick, answer = flow.pair(key, seed)
        first, second, fourth = flow.instrument_rhythm(key, kick, answer, seed)
        assert kick[1] in first
        for group in (first, second, fourth):
            assert 2 <= len(group) <= 4 and group[0] >= 0 and group[-1] <= 14
            assert all(b-a >= 1 for a,b in pairwise(group))
        calls.append(first)
        lines.add((first,second))
    assert len(set(calls)) >= 25 and len(lines) >= 80
    on_one = sum(t[0] == 0 for t in calls)/len(calls)
    assert on_one <= .27 if key == "late" else on_one >= .65


def test_the_two_atmospheric_flows_have_distinct_instrumental_pickups():
    starts = {"late": [], "float": []}
    for seed in range(16):
        for key in starts:
            p = E.make_plan("atmospheric trap instrumental", seed=seed, flow=key,
                            length="loop8", swing=.45, scale="minor", root=2)
            ev, _ = E.arrange(p)
            line = ev["melody"]
            call = [row for row in line if row[0] < 16]
            assert call == [row for row in p["melody"] if row[0]<16]
            assert flow.pair(key,seed)[0][1] in [t for t,*_ in call]
            sw = drums.swing_for(p)
            assert all(drums.apply_swing(a[0],sw)+a[1] <= drums.apply_swing(b[0],sw)+.001
                       for a,b in pairwise(line))
            assert all(m % 12 in theory.scale_notes(2,"minor") for _,_,m,_ in line)
            starts[key].append(line[0][0])
    assert sum(starts["late"]) > sum(starts["float"])+24


@pytest.mark.parametrize("seed", [2358, 2372, 2375, 2395, 2401, 2426, 2459, 2465, 2474])
def test_country_chorus_keeps_the_opening_and_moves_off_a_third_repeated_pitch(seed):
    # The repeated pitches in these fixtures come from the classic changes.
    p = E.make_plan("country music", seed=seed, flow="auto", length="auto_song", progression="country_classic")
    old = dict(p, design=dict(p["design"], country_cadence=0))
    before, now = (E.arrange(q)[0] for q in (old, p))
    start = 0
    for role, size, _, _ in E.sections(p):
        if role == "Hook":
            break
        start += 16*size
    def opening(s):
        return [(t-start, d, m, v) for t,d,m,v in s["melody"] if start <= t < start+48]
    def repeats(notes):
        return any(a[2] == b[2] == c[2] for a,b,c in zip(notes, notes[1:], notes[2:]))
    a, b = opening(before), opening(now)
    assert repeats(a) and not repeats(b)
    assert [n for n in b if n[0] < 16] == [n for n in p["melody"] if n[0] < 16]
    assert [(t,d,v) for t,d,m,v in a] == [(t,d,v) for t,d,m,v in b]
    for note, (t,d,m,v) in zip(a,b):
        if note[2] != m:
            assert m%12 in {k%12 for u,_,k,_ in p["chords"] if u//16 == t//16}
    assert now["bass"] == before["bass"] and now["drums"] == before["drums"]
    for part in ("melody", "counter"):
        assert E.arrange(dict(p, edited_parts=[part])) == E.arrange(dict(old, edited_parts=[part]))
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == now


@pytest.mark.parametrize("seed,bar", [(2387, 51), (2401, 47), (2402, 47)])
def test_slow_final_chorus_quotes_the_pickup_before_the_country_fill(seed, bar):
    p = E.make_plan("country music", seed=seed, flow="auto", length="auto_song")
    old = dict(p, design=dict(p["design"], country_cadence=0))
    def notes(q, part):
        return [n for n in E.arrange(q)[0][part] if n[0]//16 == bar]
    assert not notes(old, "melody")
    (t, d, _, _), = notes(p, "melody")
    # A harmony can join the pickup itself. The original country fill must
    # still begin after the lead releases and survive the harmony unchanged.
    fill = notes(dict(p, design=dict(p["design"], hook_harmony=0)), "counter")
    assert t%16 == 6 and d >= 3 and t+d+1 < fill[0][0]
    assert notes(p, "counter")[-len(fill):] == fill
    assert not notes(dict(p, take="Space"), "melody")


@pytest.mark.parametrize("idea", ["country train instrumental with banjo",
                                  "a country song with banjo and a pedal steel solo"])
def test_banjo_changes_grips_without_octave_jumps_and_leaves_room_for_the_reply(idea):
    phrases = set()
    for seed in range(2358, 2390):
        plan = E.make_plan(idea, seed=seed, length="auto_song", flow="auto")
        assert plan["design"]["country_roll"] == 1
        notes = plan["melody"]
        assert [t for t, *_ in notes[:5]] == [0, 2, 4, 6, 8]
        assert all(abs(a[2]-b[2]) <= 9 for a, b in pairwise(notes))
        for i in range(plan["loop_bars"]):
            bar = [n for n in notes if n[0]//16 == i]
            strings = sorted({m for t,d,m,v in bar})
            assert len(strings) == len({m%12 for m in strings}) == 3
            assert {m%12 for m in strings} <= {m%12 for t,d,m,_ in plan["chords"] if t//16 == i}
            assert all(a[2] != b[2] and a[0]+a[1] < b[0] for a,b in pairwise(bar))
            if i%2:
                assert bar[-1][0]%16 + bar[-1][1] <= 13.5
        phrases.add(tuple(t for t, *_ in notes if t < 64))
        if seed == 2358:
            ev = E.arrange(plan)[0]
            assert E.arrange(E.deserialize_plan(E.serializable_plan(plan)))[0] == ev
            assert E.reroll(plan, "bass")["melody"] == notes
            written = E.apply_note_edits(plan, {"melody": [(0, 8., 57, 91), (8, 7., 69, 84)]})
            assert all(m in (57, 69) for t,d,m,v in E.arrange(written)[0]["melody"])
    assert len(phrases) >= 24
    old = E.make_plan(idea, seed=2358, density="original")
    assert "country_roll" not in old["design"]
    assert len([n for n in old["melody"] if n[0] < 16]) == 8


@pytest.mark.parametrize("key", ("float", "late"))
def test_sung_turns_vary_with_the_pickup_and_make_space_after_the_answer(key):
    phrases = set()
    linked = 0
    for seed in range(40):
        p = E.make_plan("slow burn melodic trap song with a sung refrain", seed=seed,
                        length="loop8", root=5, scale="minor", bpm=146, flow=key)
        line = p["counter"]
        head = tuple(t for t,*_ in line if t < 32)
        assert flow.pair(key, seed)[0][1] in head
        assert all(a[0]+a[1] <= b[0]+.001 for a,b in pairwise(line))
        assert all(0 < d <= 16-t%16+.001 and m%12 in theory.scale_notes(5,"minor")
                   for t,d,m,_ in line)
        if any(t+d == 16 for t,d,*_ in line):
            linked += 1
            assert 16 in head
            assert max(t+d for t,d,*_ in line if t < 32) <= 28
        phrases.add(head)
    assert len(phrases) > 23 and linked > 28


def test_atmospheric_sound_names_do_not_change_genre_or_player():
    assert E.parse_idea("drift phonk")["style"] == "phonk"
    p = E.make_plan("dark R&B beat with tape keys and drift pad", seed=122)
    assert p["style"] == "rnb" and p["direction"] == "night"
    assert p["sounds"]["chords"] == "synth:drift"
    p = E.make_plan("after hours with drift pad", seed=445)
    assert p["style"] == "rnb" and p["sounds"]["melody"] == "synth:drift"
    for seed in (0, 1, 6):
        p = E.make_plan("trippy trap beat", seed=seed)
        assert p["rap"]["lane"] == "orbit" and flow.mode(p) == "late"
        p = E.make_plan("hard trippy trap beat", seed=seed)
        assert p["rap"]["lane"] == "bars"


def test_swing_and_steel_have_room_for_pickups_and_a_clear_reply():
    swing, steel = set(), set()
    for seed in range(256):
        a, b = flow.pair("swing", seed)
        call, reply, cadence = flow.instrument_rhythm("swing", a, b, seed)
        first, second = country._steel_rhythm(seed)
        assert a[1] in call and len(call) <= 4 and 2 <= len(reply) <= 3
        assert len(first) == 3 and first[1]-first[0] >= 3 and second[-1] <= 8
        for group in call, reply, cadence, first, second:
            assert 0 <= group[0] < group[-1] <= 13
            assert all(2 <= b-a <= 8 for a,b in pairwise(group))
        swing.add((call, reply))
        steel.add((first, second))
    for phrases in (swing, steel):
        assert len(phrases) >= 90 and len({a for a,b in phrases}) >= 25


@pytest.mark.parametrize("mode", ("brushes","porch","highway","train"))
def test_country_openings_leave_time_for_the_reply(mode):
    calls = set()
    bars = set()
    for seed in range(256):
        call, answer = country._theme_rhythm(mode,seed)
        for group in call, answer:
            assert all(b-a>=2 for a,b in pairwise(group))
        assert 3<=len(call)<=5 and 2<=len(answer)<=4
        assert call[-1]<=14 and answer[-1]<=10
        calls.add(call)
        bars.add((call,answer))
    assert len(calls)>=10 and len(bars)>=40


@pytest.mark.parametrize("idea", ("country ballad","back porch country","country rock","country train beat"))
def test_two_bar_country_groove_moves_with_the_band_and_repeats(idea):
    rhythms = set()
    for seed in range(12):
        p = E.make_plan(idea+" instrumental", seed=seed, root=7, scale="major", length="loop8")
        events,_ = E.arrange(p)
        kicks = {t for t, v, _ in events["drums"] if v=="kick"}
        assert all(t in kicks for t,*_ in events["bass"])
        assert all(t+d <= 16*(t//16+1)+.001 and d>0 for t,d,*_ in events["bass"])
        assert all(v<=86 for t,k,v in events["drums"] if k=="snare")
        assert all(0 <= t < 128 and 0 < v <= 127 for t,k,v in events["drums"])
        assert len(kicks) == sum(k=="kick" for _,k,_ in events["drums"])
        rhythms.add(tuple(sorted(t for t in kicks if t<32)))
        loaded = E.deserialize_plan(E.serializable_plan(p))
        assert E.arrange(loaded)[0] == events
        assert E.pattern_for_editing(p)["drum_events"] == events["drums"]
    assert len(rhythms)>=3


def test_country_chord_answers_and_singer_phrases_are_saved_and_editable():
    calls, answers = set(), set()
    for seed in range(24):
        p = E.make_plan("country ballad with a singer", seed=seed, bpm=84, root=5,
                        scale="major",length="loop8")
        calls.add(tuple(n[0] for n in p["counter"] if n[0] < 32))
        answers.add(tuple(p["progression"]))
        assert all(0<d<=16-t%16+.001 for t,d,*_ in p["counter"])
        assert all(a[0]+a[1]<=b[0]+.001 for a,b in pairwise(p["counter"]))
    assert len(calls)>12 and len(answers)>6
    for seed in range(4):
        fixed = [3, 0, 5, 4]
        p = E.make_plan("country song", seed=seed, progression=fixed)
        assert p["progression"] == fixed
        assert E.make_plan("country loop", seed=seed)["loop_bars"] == 4
        assert len(E.make_plan("country loop", seed=seed)["progression"]) == 4


@pytest.mark.parametrize("key", flow.MODES)
def test_rap_harmony_varies_the_departure_and_resolves_back_to_the_hook(key):
    charts = {tuple(flow.harmony(key, i)) for i in range(192)}
    assert all(len(p) == 8 and p[0] == 0 and 1 not in p and len(set(p[:4])) > 1 for p in charts)
    assert len({chart[:4] for chart in charts}) >= 9 and len(charts) >= 30
    assert any(p[1] != p[0] for p in charts)


def test_automatic_extensions_keep_the_low_note_clear_without_rewriting_an_explicit_ninth():
    for seed in range(24):
        for idea in ("after hours", "late night rap"):
            p = E.make_plan(idea, root=0, scale="minor", flow="swing", seed=seed)
            for degree, color in zip(p["progression"], p["chord_qualities"]):
                if degree in (1, 4):
                    assert color not in ("9th", "sus2")
                    if p["style"] == "rnb":
                        assert color == "7th"
    q = E.make_plan("after hours", progression=[4,4,3,0], root=0, scale="minor", seed=57,
                    chord_qualities=["9th"]*4)
    assert q["chord_qualities"] == ["9th"]*4
    assert 8 in {m%12 for t,d,m,v in q["chords"] if t < 16}


def test_country_chords_and_bass_rerolls_recover_from_the_same_seed(monkeypatch):
    p = E.make_plan("country train beat with banjo, acoustic guitar and harmonica", seed=92115,
                    length="loop8", root=0, scale="major")
    before = E.arrange(p)[0]
    monkeypatch.setattr("random.randrange", lambda *a: p["seed"])
    for part in ("chords", "melody", "bass"):
        q = E.reroll(p, part)
        after = E.arrange(q)[0]
        assert [r[:3] for r in before[part]] != [r[:3] for r in after[part]]
        if part != "chords":
            assert q["progression"] == p["progression"]
            assert after["drums"] == before["drums"]
        assert q["sounds"] == p["sounds"]
        assert E.arrange(E.deserialize_plan(E.serializable_plan(q)))[0] == after


def test_an_acoustic_reply_reroll_keeps_the_drum_take(monkeypatch):
    source=E.make_plan("country train beat with harmonica, acoustic guitar and banjo", seed=131)
    original=E.arrange(source)[0]
    monkeypatch.setattr("random.randrange", lambda *a: 7925)
    p=E.reroll(source,"counter")
    changed=E.arrange(p)[0]
    assert original["drums"]==changed["drums"] and original["bass"]==changed["bass"]
    assert original["counter"]!=changed["counter"]
