"""Score-only checks for the chord player's phrasing. No audio devices or samples."""
from copy import deepcopy
from dataclasses import replace

import pytest

from sib_studio.core.beatgen import drums, fretboard, guitar, song_bed
from sib_studio.core.beatgen.arrangement import Bar


def _plan(family="broken", sound="live:grand", **settings):
    return dict(style="trap", bpm=142, seed=71, design={"song_pocket": 1},
                sounds={"chords": sound}, swing=.21, chord_rhythm=family, **settings)


def _bars(count=8, **kwargs):
    output = {"chords": [], "bass": [], "melody": [], "counter": [], "drums": []}
    chart = []
    for i in range(count):
        root, shape = ((5, [53, 56, 63, 67]), (1, [56, 60, 61, 65]))[i % 2]
        bar = Bar("Hook", i//4, i % 4, 4, False, False, 1., 16, root_pc=root, absolute=i)
        chart.append((replace(bar, **kwargs), {m % 12 for m in shape}, set(output)))
        output["chords"].extend((16*i+t, 2, key, 80) for t in (0, 6, 8, 14) for key in shape)
        output["bass"].append((16*i, 13, 36+root, 95, None))
        output["melody"].append((16*i, 12, 67 if i % 2 == 0 else 68, 95))
    return output, chart


def _bar(score, i):
    return [(round(t-i*16, 5), d, key, vel) for t, d, key, vel in score["chords"] if int(t//16) == i]


@pytest.mark.parametrize("style,answer", [("lofi", 6), ("rnb", 8), ("westcoast", 6), ("boombap", 6)])
def test_empty_verse_moves_one_upper_voice_without_adding_notes(style, answer):
    p = dict(_plan("pulse", "live:clavi"), style=style, density="balanced")
    p["design"]["verse_support"] = 1
    score, chart = _bars(8, role="Verse", size=8)
    chart = [(replace(bar, i=i, visit=0), pcs, parts) for i, (bar, pcs, parts) in enumerate(chart)]
    score["melody"] = []
    score["bass"] = [(i*16, 6, 36, 100, None) for i in range(8)]
    # The bass player anticipates beat three in the fourth bar.
    score["bass"].append((48+7, 2, 36, 90, None))
    old = deepcopy(score)
    song_bed.arrange(dict(p, design={"song_pocket": 1}), old, chart)
    song_bed.arrange(p, score, chart)
    assert {k: v for k, v in old.items() if k != "chords"} == {
        k: v for k, v in score.items() if k != "chords"}
    for i in range(8):
        a, b = _bar(old, i), _bar(score, i)
        assert [m for _, _, m, _ in a] == [m for _, _, m, _ in b]
        assert all(d > 0 and drums.apply_swing(t, p["swing"])+d <= 16 for t, d, *_ in b)
        assert {t for t, *_ in a} == {0}
        if i == 7:
            assert a == b
        elif i % 2:
            assert b[:-1] == a[:-1]
            assert b[-1][0] == (8 if i == 3 else answer)
            assert b[-1][3] < b[0][3]
        else:
            assert b[:-1] == a[:-1]
            assert b[-1][0] == 0 and b[-1][1] > a[-1][1]


@pytest.mark.parametrize("guard", ["front", "sustain", "Space", "lean", "written", "cut", "singer", "open"])
def test_short_verse_reply_leaves_other_parts_space(guard):
    p = dict(_plan("pulse", "live:clavi"), style="westcoast", density="balanced")
    score, chart = _bars(4, role="Verse")
    if guard != "front":
        score["melody"] = []
    if guard != "sustain":
        score["bass"] = [(i*16, 5, 36, 100, None) for i in range(4)]
    if guard == "Space":
        p["take"] = "Space"
    if guard == "lean":
        p["design"]["lean"] = 1
    if guard == "written":
        p["design"]["manual_comp"] = 1
    if guard == "cut":
        chart = [(replace(bar, cut=10), pcs, parts) for bar, pcs, parts in chart]
    if guard == "singer":
        p["vocal_hook"] = {"mode": "duet"}
    if guard == "open":
        p["density"] = "open"
    old = deepcopy(score)
    song_bed.arrange(p, old, chart)
    p["design"]["verse_support"] = 1
    song_bed.arrange(p, score, chart)
    assert score == old


def test_empty_verse_guitar_keeps_strum_travel_fingers_and_local_note_lengths():
    p = dict(_plan("pulse", "live:jazzgtr", guitar={"mode": "auto", "comp": True}),
             style="rnb", density="balanced", bpm=72)
    score, chart = _bars(6, role="Verse", size=8)
    score["melody"] = []
    score["bass"] = [(16*i, 6, 40, 97, None) for i in range(6)]
    track = score["chords"] = guitar.Notes()
    grip = {40: 0, 47: 1, 52: 2, 56: 3, 59: 4, 64: 5}
    for i, (bar, _, parts) in enumerate(chart):
        chart[i] = replace(bar, i=i, root_pc=4), {4, 8, 11}, parts
        for m, string in grip.items():
            track.append((i*16, 6, m, 80))
            track.fingers[i*16, m] = string
    old = deepcopy(score)
    song_bed.arrange(p, old, chart)
    p["design"]["verse_support"] = 1
    song_bed.arrange(p, score, chart)
    assert track.fingers == {(t, m): grip[m] for t, _, m, _ in track}
    assert all(0 < d < 16 for _, d, *_ in track)
    a, b = _bar(old, 4), _bar(score, 4)
    assert [t for t, *_ in a] == [t for t, *_ in b] and a[-1][0] > 0
    assert b[-1][1] > a[-1][1]
    assert _bar(score, 5)[-1][0] == 8


def test_middle_hook_can_leave_one_octave_to_the_lead_and_return_together():
    p = _plan("sustain", "live:strings", arrangement_seed=9)
    p["design"]["phrase_dynamics"] = 1

    def last_bar(visit=1, final=False, pitch=71, held=8, settings=p):
        state = Bar("Hook", visit, 7, 8, final, False, 1., 16, root_pc=8)
        out = dict(chords=[(0, 9, m, 72) for m in (56, 59)], bass=[(0, 12, 32, 92)],
                   counter=[(0, held, pitch, 79)], melody=[], drums=[])
        song_bed.arrange(settings, out, [(state, {8, 11}, set(out))])
        return out["chords"]

    opening = last_bar(visit=0)
    assert [m for _, _, m, _ in opening] == [56, 59]
    assert last_bar() == opening[:1]
    assert last_bar(visit=2, final=True) == opening
    assert len(last_bar(pitch=73)) == len(last_bar(held=2)) == 2
    assert last_bar(settings=dict(p, design={"song_pocket": 1})) == opening
    assert last_bar(settings=dict(p, edited_parts=["melody"])) == opening


@pytest.mark.parametrize("family", ["sustain", "broken", "arp", "pulse", "syncopated", "stabs"])
def test_hook_repeats_a_quiet_cell_clear_of_lead_and_sub(family):
    plan = _plan(family)
    output, chart = _bars()
    original = deepcopy((plan, output, chart))
    song_bed.arrange(plan, output, chart)
    assert plan == original[0] and chart == original[2]
    for other in set(output)-{"chords"}:
        assert output[other] == original[1][other]
    for i, (bar, pcs, _) in enumerate(chart):
        notes = _bar(output, i)
        assert notes and len({t for t, *_ in notes}) <= 2 and len(notes) <= 4
        assert max(drums.apply_swing(t, plan["swing"])+d for t, d, *_ in notes) <= 12
        assert all(m % 12 in pcs and m-output["bass"][i][2] >= 6 and 0 < v <= 100 for t, d, m, v in notes)
        assert all(abs(m-output["melody"][i][2]) > 1 for t, d, m, v in notes)
        if i >= 4:
            assert notes == _bar(output, i-4)
    high = [max(n[2] for n in _bar(output, i)) for i in range(8)]
    assert max(abs(b-a) for a, b in zip(high, high[1:])) <= 4


@pytest.mark.parametrize("change", [
    {"design": {}}, {"design": {"song_pocket": 1, "manual_comp": True}}, {"edited_parts": ["chords"]},
    {"reference": {"bpm": 100}}, {"instrument_clip": {"enabled": True}}, {"vocal_fit": {"phrase": 1}},
    {"sketch": {"follow": True}}, {"density": "original"}, {"guitar": {"mode": "written"}},
])
def test_legacy_sources_and_user_choices_are_untouched(change):
    p = dict(_plan(), **change)
    output, chart = _bars()
    old = deepcopy(output)
    song_bed.arrange(p, output, chart, gestures={5: "close"})
    assert output == old


def test_anchors_exposed_progression_but_keeps_chart_cuts_masks_and_other_players_rests():
    p = _plan("pulse")
    output, chart = _bars()
    output["chords"] = []
    output["bass"] = []
    output["melody"] = [(0, 22, 72, 95)]
    for i in range(2, 8):
        bar, pcs, _ = chart[i]
        chart[i] = (replace(bar, role="Intro", cut=7.5 if i == 5 else 16), pcs, {"chords"} if i != 6 else set())
    p["custom_sections"] = [["Intro", 8, .68, ["chords"]]]
    song_bed.arrange(p, output, chart)
    assert not _bar(output, 0) and not _bar(output, 1) and not _bar(output, 6)
    for i in (2, 3, 4, 5, 7):
        rows = _bar(output, i)
        assert rows and chart[i][0].root_pc in {m % 12 for t, d, m, v in rows}
        assert max(t+d for t, d, *_ in rows) <= chart[i][0].cut


def test_written_singer_held_across_bar_line_and_guides_survive_spacing():
    p = _plan("sustain", edited_parts=["counter"])
    output, chart = _bars()
    output["counter"] = [(12, 18, 60, 86)]
    chart[1] = replace(chart[1][0], guides=(0,)), *chart[1][1:]
    song_bed.arrange(p, output, chart)
    assert output["counter"] == [(12, 18, 60, 86)]
    keys = {m for _, _, m, _ in _bar(output, 1)}
    assert 60 not in keys and any(m % 12 == 0 for m in keys)


def test_horn_keeps_the_ninth_but_lifts_it_before_the_sung_resolution():
    p = _plan("broken", "live:horn")
    output = {"chords": [(0, 14, 60, 72)], "melody": [(4, 5.7, 60, 69), (10, 3.7, 55, 55)],
              "counter": [(6, 5.8, 63, 71)]}
    bar = Bar("Intro", 0, 0, 1, False, False, .34, 16, root_pc=0, guides=(2,))
    song_bed.arrange(p, output, [(bar, {0, 2, 3, 7}, set(output))])
    notes = output["chords"]
    assert {key % 12 for t, d, key, v in notes} == {0, 2}
    assert all(t+d < 5.8 for t, d, key, v in notes if abs(key-63) in (1, 13))
    assert any(t+d > 8 for t, d, key, v in notes)


def test_both_voices_connect_under_a_lower_pizzicato_phrase():
    p = _plan("broken", "live:fmkeys")
    output = {"chords": [(0, 12, 56, 80), (16, 12, 52, 80)],
              "bass": [(0, 12, 32, 94), (18, 12, 28, 94)],
              "melody": [(2, 1.4, 58, 90), (4, 2.8, 59, 90), (8, 4.7, 63, 87),
                         (18, 2.8, 59, 90), (22, 4.7, 56, 84)]}
    bar = Bar("Hook", 0, 0, 2, False, False, 1, 16, root_pc=8, guides=(10,))
    chart = [(bar, {8, 3, 10, 11}, set(output)),
             (replace(bar, i=1, root_pc=4, guides=()), {8, 11, 4}, set(output))]
    song_bed.arrange(p, output, chart)
    a, b = ([n[2] for n in _bar(output, i)] for i in (0, 1))
    assert len(a) == len(b) == 2
    assert max(abs(y-x) for x, y in zip(a, b)) <= 5


def test_a_sparse_stab_has_a_shorter_decay_but_keeps_the_same_rhythm():
    p = _plan("stabs", "live:vibes")
    standard, chart = _bars(4)
    lean = deepcopy(standard)
    song_bed.arrange(p, standard, chart)
    p["design"]["lean"] = 1
    song_bed.arrange(p, lean, chart)
    assert [row[0] for row in standard["chords"]] == [row[0] for row in lean["chords"]]
    assert sum(row[1] for row in lean["chords"]) < sum(row[1] for row in standard["chords"])


def test_open_voicing_control_and_returning_upper_bow_respect_the_existing_hand():
    p = _plan("sustain", "live:strings", writing=1, rhythm={"version": 1})
    closed, chart = _bars()
    normal, returns = deepcopy(closed), deepcopy(closed)
    song_bed.arrange(p, closed, chart)
    p["interplay"] = {"version": 1, "voicing": True}
    song_bed.arrange(p, normal, chart)
    song_bed.arrange(p, returns, chart, gestures={6: "lift", 7: "close"})
    assert len(closed["chords"]) > len(normal["chords"])
    for i in range(8):
        a, b = _bar(normal, i), _bar(returns, i)
        if i < 6:
            assert a == b
        else:
            assert a[0] == b[0] and a[1][2:] == b[1][2:] and b[1][0] >= 2
            assert sum(a[1][:2]) == pytest.approx(drums.apply_swing(b[1][0], p["swing"])+b[1][1])


@pytest.mark.parametrize("mode", ["pick", "strum"])
def test_country_retains_real_strings_and_unchanged_beat_on_hook_returns(mode):
    p = dict(_plan("pulse", "live:guitar"), style="country", guitar={"mode": mode})
    output, chart = _bars()
    track = output["chords"] = guitar.Notes()
    grip = {40: 0, 47: 1, 52: 2, 56: 3, 59: 4, 64: 5}
    for i, (bar, _, parts) in enumerate(chart):
        chart[i] = replace(bar, root_pc=4), {4, 8, 11}, parts
        for j, (m, string) in enumerate(grip.items()):
            t = i*16+j*2
            track.append((t, 3.8, m, 77))
            track.fingers[t, m] = string
    regular = deepcopy(output)
    song_bed.arrange(p, regular, chart)
    song_bed.arrange(p, output, chart, gestures={6: "lift", 7: "close"})
    assert track is output["chords"] and track.fingers != regular["chords"].fingers
    assert track.fingers == {(t, m): grip[m] for t, _, m, _ in track}
    assert all(0 <= m-fretboard.TUNING[string] <= 18 for (t, m), string in track.fingers.items())
    for i in range(8):
        a, b = _bar(regular, i), _bar(output, i)
        assert {m for t, d, m, v in a} == {m for t, d, m, v in b}
        assert {(round(t), m) for t, d, m, v in a if not round(t) % 4} == {
            (round(t), m) for t, d, m, v in b if not round(t) % 4}


@pytest.mark.parametrize("family", ["sustain", "broken", "arp", "pulse", "stabs"])
def test_swung_releases_do_not_cover_stops_in_shortened_bars(family):
    p = _plan(family, rhythm={"groove_version": 2})
    p["swing"] = .45
    cuts = [0, .25, .75, 2.75, 3.25, 4.75, 5.5, 6.5, 7.75, 8., 9.25, 10., 11., 16.]
    output, chart = _bars(len(cuts))
    for i, cut in enumerate(cuts):
        chart[i] = replace(chart[i][0], cut=cut), *chart[i][1:]
    song_bed.arrange(p, output, chart, gestures={i: "close" for i in range(len(cuts))})
    for i, cut in enumerate(cuts):
        played = _bar(output, i)
        assert bool(played) == (cut >= .5)
        assert all(0 < d and drums.apply_swing(t, drums.swing_for(p))+d <= cut+1e-5 for t, d, m, v in played)
        assert all(t <= u for (t, *_), (u, *_) in zip(played, played[1:]))


def test_exposed_guitar_can_carry_a_previously_silent_bar_with_a_playable_grip():
    p = dict(_plan("pulse", "live:nylon"), style="country", guitar={"mode": "pick", "comp": True})
    track = guitar.Notes()
    chart = [(Bar("Verse", 0, 0, 1, False, False, .8, 16, root_pc=0), {0, 4, 7}, {"chords"})]
    song_bed.arrange(p, {"chords": track}, chart)
    assert track.fingers and any(m % 12 == 0 for t, d, m, v in track)
    assert all(0 <= m-fretboard.TUNING[track.fingers[t, m]] <= 15 for t, d, m, v in track)


def test_fresh_workstation_chords_match_the_ranked_preview_and_piano_roll():
    from sib_studio.core.beatgen import arrangement, compare, engine, producer, workstation

    spec = next(s for s in workstation.PRESETS if s["name"].endswith("Last Signal"))
    p, = workstation.compose(False, idea=spec["idea"], seed=325105661, length="auto_song",
                             root=5, scale="minor", style=spec["style"], bpm=spec["bpm"],
                             chord_rhythm=spec["chord_rhythm"])
    assert song_bed.active(p)
    score, _ = engine.arrange(p)
    offset = compare.passages(p)["Hook"][0]
    ranked, width = producer._preview(p, ranking=True)
    heard = arrangement.excerpt(score, [(offset, width)])
    assert heard["chords"] and heard["chords"] == [row for row in ranked["chords"] if row[0] < width]
    assert heard["chords"] == engine.pattern_for_editing(p)["chords"]


@pytest.mark.parametrize("idea,player", [
    ("late night R&B beat", "live:stage73"),
    ("psychedelic melodic trap beat", "live:strings"),
    ("late night rap beat", "live:fmkeys"),
    ("atmospheric trap beat", "synth:halo"),
])
def test_focused_key_answers_rephrase_an_existing_voice_in_intro_and_verse(idea, player):
    from sib_studio.core.beatgen import engine, songcraft, workstation

    p, = workstation.compose(False, idea=idea, seed=2052, sounds={"chords": player},
                             flow="auto", length="auto_song", humanize=.9, swing=.45)
    assert song_bed.active(p) and songcraft.active(p, "key_answers")
    plain = workstation.apply_settings(p, {"key_answers": False})
    assert workstation.apply_settings(plain, {"key_answers": True}) == p
    before, after = (engine.arrange(q)[0] for q in (plain, p))
    assert engine.score_changes(before, after) == {"chords"}
    swing = drums.swing_for(p)
    roles = [role for role, size, *_ in engine.sections(p) for _ in range(size)]
    for i, role in enumerate(roles):
        a, b = _bar(before, i), _bar(after, i)
        if a == b:
            continue
        assert role in ("Intro", "Verse")
        assert len(b) <= len(a) and {n[2] for n in b} == {n[2] for n in a}
        for t, d, m, _ in b:
            if t in [n[0] for n in a]:
                continue
            attack = drums.apply_swing(16*i+t, swing)
            assert all(not (drums.apply_swing(u, swing)-.95 < attack < drums.apply_swing(u, swing)+length+.4)
                       for part in ("melody", "counter") for u, length, *_ in after[part])
            assert d >= (4.29 if player in ("live:strings", "synth:halo") else 2.49)
    written = engine.apply_note_edits(p, {"chords": [(0, 8, 60, 84), (8, 5, 64, 80)]})
    assert engine.arrange(written) == engine.arrange(engine.apply_note_edits(plain, {"chords": written["chords"]}))


def test_focused_key_answer_waits_for_the_singer_and_avoids_a_sustained_clash():
    bar = Bar("Verse", 0, 0, 4, False, False, .8, 16)
    def answer(front):
        return song_bed._answer((3, 10), bar, 60, 0, 14.5, front, 0, True)

    assert answer([]) == 3
    assert answer([(0, 7, 67)]) == 10
    assert answer([(0, 7, 67), (11, 15, 61)]) is None
    assert answer([(0, 16, 72)]) is None


def _ravens():
    """Two bars of F# minor and two of C# minor. The upper C# can connect them."""
    output, chart = _bars()
    for rows in output.values():
        rows.clear()
    for i, (bar, _, parts) in enumerate(chart):
        low, bottom = (57, 30) if i % 4 < 2 else (52, 37)
        output["chords"].extend((i*16, 8.5, m, 76) for m in (low, 61))
        output["bass"].append((i*16, 12, bottom, 90, None))
        if i % 4 == 0:
            output["melody"].extend([(16*i, 4.45, 69, 84), (16*i+6, 2.9, 66, 75)])
        pcs = {low % 12, 1, bottom % 12, (bottom+7) % 12}
        chart[i] = replace(bar, root_pc=bottom % 12), pcs, parts
    return output, chart


@pytest.mark.parametrize("sound", ["live:strings", "synth:pad", "live:stage73", "live:grand"])
def test_voices_breathe_independently_and_share_an_unbroken_common_note(sound):
    plan = _plan("sustain", sound, arrangement_seed=606358883)
    plan["design"]["lean"] = 1
    output, chart = _ravens()
    song_bed.arrange(plan, output, chart)
    notes = output["chords"]
    assert len(notes) == 16 and notes == sorted(notes, key=lambda row: row[0])
    for first in (0, 4):
        left, right = _bar(output, first), _bar(output, first+1)
        assert len(left) == len(right) == 2
        t, d, m, v = left[-1]
        assert m == right[-1][2] == 61 and v < left[0][3]
        assert 16 < t+d < 16+right[-1][0]
        assert right[0][0] > 0 and t+d >= 16+right[0][0]
        assert len({round(t+d, 1) for t, d, *_ in left+right}) == 4
        assert max(t+d for t, d, *_ in _bar(output, first+3)) <= 12
    assert all(t+d <= (int(t//64)+1)*64 for t, d, *_ in notes)


@pytest.mark.parametrize("change", ["changed", "masked", "first-cut", "second-cut", "vocal", "pickup", "odd"])
def test_holds_do_not_spill_into_edits_breaks_or_excerpt_boundaries(change):
    p = _plan("sustain", "live:strings")
    output, chart = _ravens()
    bar, pcs, parts = chart[1]
    if change == "changed":
        chart[1] = replace(bar, root_pc=0), {0, 4, 7}, parts
        output["bass"][1] = (16, 12, 36, 90, None)
    elif change == "masked":
        chart[1] = bar, pcs, parts-{"chords"}
    elif change == "first-cut":
        chart[0] = replace(chart[0][0], cut=14), *chart[0][1:]
    elif change == "second-cut":
        chart[1] = replace(bar, cut=12), pcs, parts
    elif change == "vocal":
        output["counter"].append((16, 3, 61, 80))
    elif change == "pickup":
        output["melody"].append((15, 1, 60, 80))
    else:
        chart[1] = replace(bar, size=5), pcs, parts
    song_bed.arrange(p, output, chart)
    assert all(t+d <= chart[0][0].cut for t, d, *_ in _bar(output, 0))
    if change == "masked":
        assert not _bar(output, 1)


@pytest.mark.parametrize("family,sound", [
    ("broken", "live:grand"), ("sustain", "live:strings"), ("stabs", "live:vibes"),
])
def test_a_counter_reroll_seed_cannot_shift_the_chord_rhythm(family, sound):
    p = _plan(family, sound, arrangement_seed=606358883)
    a, chart = _ravens()
    b = deepcopy(a)
    song_bed.arrange(p, a, chart)
    song_bed.arrange(dict(p, seed=p["seed"]+1), b, chart)
    assert a == b
    if family == "stabs":
        assert [t for t, *_ in _bar(a, 0)] == [0, 0, 6, 6]
        assert [t for t, *_ in _bar(a, 1)] == [3, 3]
        assert max(t+d for t, d, *_ in _bar(a, 0)) == 11


def test_reharmonizing_bar_two_releases_a_common_note_and_protects_the_edited_lead():
    from sib_studio.core.beatgen import arrangement, compare, engine, workstation

    p, = workstation.compose(False, idea="Dark melodic trap beat with felt piano and strings",
                             style="melodic_trap", bpm=134, root=6, scale="minor", seed=606358883,
                             progression=[0, 0, 4, 4, 0, 0, 4, 5], chord_qualities=["triad"]*8,
                             length="auto_song", sounds={"chords": "live:strings", "melody": "live:felt",
                                                        "bass": "synth:808"})
    line = [(0, 4, 69, 80), (32, 5, 64, 80), (64, 4, 69, 80)]
    written = engine.apply_note_edits(p, {"melody": line})

    def hook(plan):
        offset = compare.passages(plan)["Hook"][0]
        score, _ = engine.arrange(plan)
        heard = arrangement.excerpt(score, [(offset, 128)])["chords"]
        assert heard == engine.pattern_for_editing(plan)["chords"]
        assert plan["melody"] == line
        return heard

    initial = hook(written)
    assert any(t < 16 < t+d for t, d, *_ in initial)
    changed = engine.update_chord_bar(written, 1, degree=3, quality="triad")
    assert not any(t < 16 < t+d for t, d, *_ in hook(changed))
    pinned = engine.apply_note_edits(written, {"chords": initial})
    assert hook(pinned) == initial


@pytest.mark.parametrize("case", ["unison", "octave", "pickup", "guide", "strum", "manual"])
def test_only_a_sustained_unison_can_replace_the_guitar_thumb(case):
    mode = "strum" if case == "strum" else "pick"
    p = _plan("broken", "live:nylon", guitar={"mode": mode, "comp": True})
    if case == "manual":
        p["edited_parts"] = ["chords"]
    track = guitar.Notes()
    track.extend([(0, 5, 44, 76), (4, 4, 59, 81)])
    track.fingers = {(0, 44): 0, (4, 59): 4}
    output = {"chords": track, "bass": [(0, 1.75 if case == "pickup" else 12,
                                         32 if case == "octave" else 44, 96, None)]}
    bar = Bar("Verse", 0, 0, 4, False, False, .71, 16, root_pc=8, guides=(8,) if case == "guide" else ())
    song_bed.arrange(p, output, [(bar, {8, 3, 11}, set(output))])
    assert {m for _, _, m, _ in track} == ({59} if case == "unison" else {44, 59})
    assert set(track.fingers) == {(t, m) for t, _, m, _ in track}
    if case == "unison":
        assert track.fingers == {(4, 59): 4}


@pytest.mark.parametrize("family", ["pulse", "syncopated"])
def test_empty_piano_answer_keeps_one_finger_but_preserves_chart_and_turn(family):
    p = _plan(family, "live:grand")
    score, chart = _bars()
    score["melody"] = []
    score["chords"] = [(16*i, 3, m, 77) for i in range(8) for m in (48, 52, 55)]
    song_bed.arrange(p, score, chart)
    for i in (1, 5):
        notes = _bar(score, i)
        assert len(notes) == 2
        assert {n[0] for n in notes} == ({3} if family == "syncopated" else {0})
        ends = [drums.apply_swing(t, p["swing"])+d for t, d, *_ in notes]
        assert max(ends) == pytest.approx(12., abs=.001)
        assert min(ends) <= 9.01
        assert max(t+d for t, d, *_ in _bar(score, i+2)) <= 9.01


@pytest.mark.parametrize("guide", [False, True])
def test_two_guitar_picks_avoid_each_other_without_losing_a_named_tone(guide):
    p = _plan("broken", "live:nylon", guitar={"mode": "pick", "comp": True})
    p["sounds"]["melody"] = "live:clean"
    track = guitar.Notes()
    track.extend([(0, 5, 48, 76), (4, 4, 52, 81), (7, 3, 55, 68)])
    track.fingers = {(0, 48): 1, (4, 52): 2, (7, 55): 3}
    lead = [(2, 2, 67, 80), (5, 3, 64, 69), (9, 3, 67, 76)]
    output = {"chords": track, "melody": lead, "bass": [(0, 10, 36, 90, None)]}
    bar = Bar("Hook", 0, 0, 4, False, False, 1., 16, root_pc=0, guides=(4,) if guide else ())
    song_bed.arrange(p, output, [(bar, {0, 4, 7}, set(output))])
    assert set(track.fingers) == {(t, m) for t, _, m, _ in track}
    if guide:
        assert 52 in {m for _, _, m, _ in track}
    else:
        assert 1 <= len(track) <= 2
        assert track[0][0] == 0
        assert all(abs(t-s) > 1.5 for t, *_ in track for s, *_ in lead)
