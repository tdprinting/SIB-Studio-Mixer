"""Keep the written hook, its pickups and its backing clear on the played clock."""
import pytest

from sib_studio.core.beatgen import after_hours, drums, engine as E, performance


def take(brief, mode, seed):
    i = seed-5550
    bars = (4, 4, 8, 12, 16)[i % 5]
    return E.make_plan(f"{brief}, build into the hook, {bars}-bar pre-hook",
                       seed=seed, root=i % 12, scale=mode, flow="auto", length="auto_song",
                       swing=(0., .42, .02, .18)[i % 4], humanize=(0., .5, .8, 1.)[i//4 % 4],
                       density=("balanced", "full", "open")[i//3 % 3],
                       transitions={"hook_drop_beats": (0., .5, 1., 1.5, 2.)[i//5 % 5]})


def bar_notes(score, part, bar):
    return [(t % 16, d, m, v) for t, d, m, v, *_ in score[part] if t//16 == bar]


def played(p, score, part, bar):
    take, sw, _ = performance.perform(p, part, score[part])
    return [(drums.apply_swing(t, sw), d, m) for t, d, m, *_ in take if (t+.3)//16 == bar]


def earlier(p):
    return dict(p, design={k: v for k, v in p["design"].items() if k != "line_spacing"})


@pytest.mark.parametrize("idea", ["atmospheric rap instrumental", "psychedelic trap with a sung hook"])
def test_harmonic_minor_echo_holds_the_fifth_under_the_original_landing(idea):
    p = take(idea, "harmonic minor", 5563)
    a, b = (E.arrange(plan)[0] for plan in (earlier(p), p))
    prior, echo = (bar_notes(score, "melody", 17) for score in (a, b))
    assert [n[2] for n in prior] == [69, 72]
    assert [n[2] for n in echo] == [68, 72]
    assert echo[0][:2] == prior[0][:2] and echo[1:] == prior[1:]
    assert [n[2] for n in bar_notes(b, "bass", 17)] == [32]
    assert a["drums"] == b["drums"] and a["bass"] == b["bass"]


def test_rising_rap_neighbor_is_picked_in_the_editor_and_in_the_hook():
    p = take("atmospheric rap instrumental", "minor", 5553)
    written = bar_notes(p, "melody", 3)
    hook = bar_notes(E.arrange(p)[0], "melody", 7)
    assert [n[2] for n in written] == [70, 71, 73]
    assert [(t, m) for t, _, m, _ in written] == [(t, m) for t, _, m, _ in hook]
    assert written[1][1] == hook[1][1]
    assert .14 < hook[1][1]*15/p["bpm"] < .15


@pytest.mark.parametrize("mode,seed,bar,old,now", [
    ("major", 5554, 17, [32, 39, 35], [32, 32, 35]),
    ("phrygian", 5564, 48, [38, 45], [38, 38]),
    ("phrygian", 5581, 6, [36, 43, 36], [36, 36, 36]),
    ("dorian", 5581, 46, [36, 40, 43], [36, 36, 43]),
])
def test_full_rnb_bass_uses_its_saved_cue_with_the_same_kicks_and_note_lengths(mode, seed, bar, old, now):
    p = take("R&B instrumental with harp and electric bass", mode, seed)
    assert p["density"] == "full" and p["design"]["bass_cues"] == after_hours.suspension_cues(p)
    a, b = (E.arrange(q)[0] for q in (earlier(p), p))
    assert E.score_changes(a, b) == {"bass"}
    assert [n[2] for n in bar_notes(a, "bass", bar)] == old
    assert [n[2] for n in bar_notes(b, "bass", bar)] == now
    assert [(t, d, v, g) for t, d, _, v, g in a["bass"]] == [(t, d, v, g) for t, d, _, v, g in b["bass"]]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == b
    assert E.arrange(E._reroll(p, "melody", None, 4372))[0]["bass"] == b["bass"]


@pytest.mark.parametrize("mode,seed,bar,first", [("major", 5559, 36, 71), ("minor", 5561, 45, 76)])
def test_harp_damper_leaves_the_reply_clear_for_all_player_feels(mode, seed, bar, first):
    p = take("R&B instrumental with harp and electric bass", mode, seed)
    events = E.arrange(p)[0]
    before = E.arrange(earlier(p))[0]
    reply = bar_notes(events, "counter", bar)
    old = bar_notes(before, "counter", bar)
    assert reply[0][2] == first and reply[0][2] != old[0][2]
    assert [n[:2] for n in reply] == [n[:2] for n in old]
    for feel in performance.FEELS:
        plan = dict(p, player_feel=feel)
        assert E.arrange(plan)[0] == events
        for t, d, m in played(plan, events, "melody", bar):
            for u, w, k in played(plan, events, "counter", bar):
                if abs(m-k) in (1, 13):
                    assert (min(t+d, u+w)-max(t, u))*15/p["bpm"] < .18


@pytest.mark.parametrize("develop,answer", [(False, [79, 81, 83]), (True, [71, 69])])
def test_a_flute_stays_above_a_held_harp_across_the_section_boundary(develop, answer):
    p = take("R&B instrumental with harp and electric bass", "phrygian", 5578)
    p = E.songcraft.change(p, "bridge_theme", develop)
    score = E.arrange(p)[0]
    call = bar_notes(score, "melody", 47)
    assert call[0][2] == 65
    assert [n[2] for n in bar_notes(score, "counter", 47)] == [76, 77]
    # The developed bridge starts after a breath. A continuous crossing
    # instead keeps climbing from the last two notes of the hook.
    assert [n[2] for n in bar_notes(score, "counter", 48)] == answer
    assert bar_notes(score, "counter", 48)[0][0] == (2 if develop else 0)
    for t, d, m in played(p, score, "melody", 47):
        for u, w, k in played(p, score, "counter", 47):
            assert abs(k-m) not in (1, 13) or min(t+d, u+w) <= max(t, u)
    assert [n[2] for n in bar_notes(E.arrange(earlier(p))[0], "counter", 47)] == [64, 65]


def test_a_country_duet_takes_a_breath_on_the_sixth_and_keeps_the_ornament():
    p = take("country ballad with a duet", "phrygian", 5583)
    lead = [n for n in p["counter"] if n[0] < 16]
    assert [n[2] for n in lead] == [69, 70, 72, 70, 69]
    assert lead[1][:2] == (6, 2.5) and lead[2][0] == 9.25
    score = E.arrange(p)[0]
    for bar in (4, 8, 24, 28, 52, 56):
        assert [m for t,d,m in played(p, score, "bass", bar)] == [38, 33]
        for t,d,m in played(p, score, "counter", bar):
            if m == 70:
                assert (t+d-(16*bar+8))*15/p["bpm"] < .2 or d*15/p["bpm"] < .2


def test_a_harmonic_minor_walk_brushes_the_neighbor_of_a_ringing_thumb():
    p = E.make_plan("country music with vocals, 4 bar pre-hook", seed=5632, length="auto_song",
                    root=10, scale="harmonic minor", swing=.19, humanize=0., flow="auto",
                    density="balanced", transitions={"hook_drop_beats":.5})
    score = E.arrange(p)[0]
    walk = bar_notes(score, "bass", 47)
    assert [(t,m) for t,d,m,v in walk] == [(0,34), (8,41), (12,42)]
    assert walk[-1][1]*15/p["bpm"] == pytest.approx(.145, abs=.0001)
    assert any(t == 8 and d == 6 and m == 41 for t,d,m,_ in bar_notes(score, "chords", 47))


@pytest.mark.parametrize("seed,bar,pitch", [(92132,7,67), (92136,15,63)])
def test_the_wordless_answer_passes_quickly_over_a_minor_chord(seed, bar, pitch):
    p = E.make_plan("R&B at 78 bpm with wordless vocals", seed=seed, length="auto_song", flow="auto")
    score = E.arrange(p)[0]
    assert bar_notes(p, "counter", 3)[1][:3] == (4, .75, pitch)
    assert [t for t,d,m,v in bar_notes(score, "counter", bar)] == [0,4,6,12]
    assert all(d*15/p["bpm"] < .2 for t,d,m in played(p,score,"counter",bar) if m == pitch)


def test_bassist_hears_the_fourth_even_when_the_duet_moves_up_to_the_fifth():
    p = E.make_plan("R&B song with a wordless duet and electric bass", seed=92127, length="auto_song", flow="auto")
    old = dict(p, design=dict(p["design"], bass_cues=[]))
    a, b = (E.arrange(q)[0] for q in (old,p))
    assert E.score_changes(a,b) == {"bass"}
    assert [m for _,_,m,_ in bar_notes(a,"bass",35)] == [29,33,34]
    assert [m for _,_,m,_ in bar_notes(b,"bass",35)] == [29,29,34]
    assert p["design"]["bass_cues"] == [[3, 3., 4., 9, True]]


@pytest.mark.parametrize("idea,seed,bar,reply", [
    ("R&B song with a wordless duet and electric bass", 92155, 31, 58),
    ("slow burn with a duet", 92144, 23, 59),
])
def test_a_keyboard_or_string_pair_clears_the_returning_singer(idea,seed,bar,reply):
    p = E.make_plan(idea, seed=seed, length="auto_song", flow="auto")
    score = E.arrange(p)[0]
    voice = played(p,score,"counter",bar)
    assert voice[0][2] == reply
    keys = played(p,score,"chords",bar)
    assert any(a < voice[0][0] and a+d > voice[0][0] for a,d,m in keys)
    for a,d,m in keys:
        for b,w,k in voice:
            if abs(k-m) in (1,13):
                assert (min(a+d,b+w)-max(a,b))*15/p["bpm"] < .20


@pytest.mark.parametrize("brief,mode,seed,bar,at,pitch", [
    ("country song", "phrygian", 5550, 17, 6, 61),
    ("country shuffle with harmonica", "harmonic minor", 5556, 18, 10, 69),
])
def test_modal_country_fills_keep_the_character_note_and_lift_before_the_bass(brief, mode, seed, bar, at, pitch):
    p = take(brief, mode, seed)
    events = E.arrange(p)[0]
    note = next(n for n in bar_notes(events, "melody", bar) if n[0] == at)
    assert note[2] == pitch and .13 < note[1]*15/p["bpm"] < .14
    assert any(m == pitch and d*15/p["bpm"] < .18 for t, d, m in played(p, events, "melody", bar))
