"""Follow the played changes, including the space before a new downbeat."""
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import (
    continuity, drums, engine as E, flow, fretboard, interplay, performance, production_mix, songcraft,
)


def floating(seed):
    return E.make_plan("atmospheric rap instrumental with deep 808", seed=seed, flow="float",
                        root=6, scale="minor", length="loop8", swing=.45)


@pytest.mark.parametrize("seed,bar,earlier_order", (
    (2363, 27, True), (2387, 41, True), (2396, 41, True), (2387, 25, False),
))
def test_keys_leave_room_for_the_harp_or_vibes_after_a_written_release(seed, bar, earlier_order):
    # The release depends on the actual player. Keep these two original
    # ensembles fixed as more instruments join the automatic selection.
    players = (("harp", "stage73", "clean") if seed == 2387 else ("vibes", "nylon", "stage73"))
    sounds = {k: "live:"+role for k, role in zip(("melody", "chords", "counter"), players)}
    p = E.make_plan("Drake type beat", seed=seed, length="auto_song", flow="auto", sounds=sounds)
    if earlier_order:
        # Keep the long intro and two-hook form that originally exposed
        # these releases. The same seed now also has a shorter arrangement.
        p["design"].pop("structure", None)
    early = dict(p, design=dict(p["design"], ring_clearance=0))
    before, now = (E.arrange(q)[0] for q in (early, p))
    assert E.score_changes(before, now) == {"chords"}
    assert [(t,m) for t,d,m,v in before["chords"]] == [(t,m) for t,d,m,v in now["chords"]]
    assert getattr(before["chords"], "fingers", None) == getattr(now["chords"], "fingers", None)

    def sustained(score):
        def played(part):
            notes, swing, _ = performance.perform(p, part, score[part])
            return [(drums.apply_swing(t, swing), d, m) for t,d,m,*_ in notes if (t+.3)//16 == bar]
        return any(abs(m-k) == 1 and min(t+d, u+w)-max(t,u) > 1.2
                   for t, d, m in played("melody") for u, w, k in played("chords"))

    assert sustained(before) and not sustained(now)
    assert E.arrange(dict(p, humanize=0)) == E.arrange(dict(early, humanize=0))
    for part in ("chords", "counter", "melody"):
        assert E.arrange(dict(p, edited_parts=[part])) == E.arrange(dict(early, edited_parts=[part]))


@pytest.mark.parametrize("seed,bar,key", [(92300, 51, 58), (92229, 39, 74)])
def test_pedal_lifts_in_time_for_a_long_keyboard_or_guitar_answer(seed, bar, key):
    title = "Red eye" if seed == 92300 else "Still awake"
    preset = next(item for item in E.BEAT_PRESETS if item["name"].endswith(title))
    p = E.make_plan(**{k:preset[k] for k in ("idea","style","mood","bpm","chord_rhythm")},
                    seed=seed, swing=preset["swing"]/100, humanize=preset["humanize"]/100,
                    root=8 if seed == 92300 else 3, scale="minor" if seed == 92300 else "major")
    earlier = dict(p, design=dict(p["design"], ring_clearance=0))
    a, b = (E.arrange(q)[0] for q in (earlier, p))
    assert E.score_changes(a, b) == {"chords"}
    def played(s, part):
        notes, sw, _ = performance.perform(p, part, s[part])
        return [(drums.apply_swing(t, sw), d,m) for t,d,m,*_ in notes if (t+.3)//16 == bar]
    def hold(s):
        return max(min(t+d,u+w)-max(t,u) for t,d,m in played(s, "chords") if m == key
                   for u,w,k in played(s, "melody") if abs(k-m) in (1,13))
    assert hold(a) > 1.5 and hold(b) < 1.2
    assert [(t, m) for t,d,m,_ in a["chords"]] == [(t, m) for t,d,m,_ in b["chords"]]


def test_low_guitar_string_damps_under_a_steel_solo_only_with_bass_support():
    p = E.make_plan("a country song with banjo and a pedal steel solo", seed=2359, length="auto_song")
    # Hold the original C against the low B even as newer soloists take
    # different paths around this grip.
    p["design"].pop("solo_phrasing", None)
    score = E.arrange(p)[0]
    old = dict(p, design=dict(p["design"], ring_clearance=0))
    before = E.arrange(old)[0]
    assert 28 in score["counter"].solos
    assert score["counter"] == before["counter"]
    assert score["chords"].fingers == before["chords"].fingers
    def gate(s):
        return next(d for t, d, m, v in s["chords"] if t//16 == 28 and 4 <= t%16 < 5 and m == 47)
    assert gate(score) <= 1.1 < gate(before)
    no_bass = [(role, n, level, list(parts-{"bass"})) for role,n,level,parts in E.sections(p)]
    assert gate(E.arrange(dict(p, custom_sections=no_bass))[0]) == gate(before)


@pytest.mark.parametrize("seed,bar", ((2363, 65), (2373, 59)))
def test_suspended_strings_hand_over_to_the_upper_bow_on_an_early_passing_note(seed, bar):
    p = E.make_plan("psychedelic trap", seed=seed, flow="auto", length="auto_song")
    # Isolate the damper under the original figure and chord. Either
    # a new melody or the new pre-hook harmony can remove the crossing.
    for option in ("pre_hook_changes", "pre_hook_theme"):
        if songcraft.active(p, option):
            p = songcraft.change(p, option, False)
    before = E.arrange(dict(p, design=dict(p["design"], ring_clearance=0)))[0]
    now = E.arrange(p)[0]
    assert E.score_changes(before, now) == {"chords"}
    chord = [n for n in now["chords"] if n[0]//16 == bar]
    t, length, low, _ = chord[0]
    passing = next(u for u, d, m, v in now["melody"] if u//16 == bar and abs(m-low) == 13)
    assert 2.5 <= length < passing-t and chord[1][0] <= passing
    assert chord[1:] == [n for n in before["chords"] if n[0]//16 == bar][1:]


@pytest.mark.parametrize("pause,held", [(0.,15.05), (.5,13.05), (1.,11.05)])
def test_new_pre_hook_restores_the_lower_bow_after_the_passing_ninth_is_gone(pause,held):
    p = E.make_plan("psychedelic trap", seed=2373, flow="auto", length="auto_song")
    # Check the whole release and both kinds of final stop independently
    # of the producer's choice of break for a newly generated song.
    p["transitions"]["final_hook_drop_beats"]=pause
    reharmonized = songcraft.change(p, "pre_hook_theme", False)
    p = songcraft.change(p, "pre_hook_changes", False)
    old = E.arrange(songcraft.change(p, "pre_hook_theme", False))[0]
    score = E.arrange(p)[0]
    def chord(data):
        return [n for n in data["chords"] if n[0]//16 == 59]
    a, b = chord(old), chord(score)
    assert b[1:] == a[1:] and a[0][2:] == b[0][2:]
    assert a[0][1] < 3 and b[0][1] == pytest.approx(held)
    assert all(abs(m-b[0][2]) not in (1, 13) for t,d,m,v in score["melody"] if t//16 == 59)
    assert E.song_chords(p)[59] == "C#sus2" and E.song_chords(reharmonized)[59] == "G#m"
    assert chord(E.arrange(reharmonized)[0])[0] == b[0]


@pytest.mark.parametrize("seed", (2386, 2441))
def test_upper_808_answer_leaves_the_major_seventh_in_the_right_hand(seed):
    p = E.make_plan("psychedelic trap", seed=seed, flow="auto", length="auto_song")
    before = E.arrange(dict(p, design=dict(p["design"], ring_clearance=0)))[0]
    now = E.arrange(p)[0]
    assert E.score_changes(before, now) == {"chords"}
    high = max(n[2] for n in now["bass"] if n[0]//16 == 35)
    def keys(s):
        return sorted(n[2] for n in s["chords"] if n[0]//16 == 35)
    assert high-1 in keys(before) and high-1 not in keys(now)
    assert [m+12 for m in keys(before)] == keys(now)
    assert E.arrange(E.sub_bass.change(p, lower=True))[0]["chords"] == now["chords"]


def test_picked_maj7_stays_playable_when_the_808_answers_an_octave_up(monkeypatch):
    from sib_studio.core.beatgen import producer
    p = producer._take(E.make_plan("Drake type rap beat", flow="auto", seed=776390216,
                       style="melodic_trap", mood="dark", root=8, scale="minor",
                       bpm=124, direction="night", length="auto_song"), "Bounce")
    before = E.arrange(dict(p, design=dict(p["design"], ring_clearance=0)))[0]
    now = E.arrange(p)[0]
    assert now["bass"] == before["bass"]
    for bar in (6, 18):
        def notes(s):
            return [(t, m) for t, d, m, v in s["chords"] if t//16 == bar]
        assert E.song_chords(p)[bar] == "Emaj7"
        assert any(m == 52 for t, d, m, v, g in now["bass"] if t//16 == bar)
        assert {m for t, m in notes(before)} == {40, 51, 56, 59}
        assert {m for t, m in notes(now)} == {52, 56, 59, 63}
        assert [t for t, m in notes(now)] == [t for t, m in notes(before)]
        frets = [m-fretboard.TUNING[now["chords"].fingers[t, m]] for t, m in notes(now)]
        assert min(frets) >= 0 and max(frets)-min(frets) <= 4
    monkeypatch.setattr("random.randrange", lambda *args: 45678101)
    for part in ("bass", "drums"):
        changed = E.arrange(E.reroll(p, part))[0]["chords"]
        assert changed == now["chords"] and changed.fingers == now["chords"].fingers


def test_floating_kick_accents_move_around_the_backbeat():
    openings = set()
    for seed in range(96):
        p = floating(seed)
        score = E.arrange(p)[0]
        k = [(t, v) for t, name, v in score["drums"] if name == "kick" and t < 32]
        starts = tuple(t for t, _ in k)
        assert starts[:2] == flow.pair("float", seed)[0][:2] and starts[-1] == 16 and 8 not in starts
        assert all(drums.apply_swing(b, .45)-drums.apply_swing(a, .45) >= 1.75
                   for a, b in pairwise(starts))
        if len(starts) == 5:
            assert k[2][1] < min(k[1][1], k[3][1])
        assert all(t in starts for t, *_ in score["bass"] if t < 32)
        openings.add(starts)
    assert {len(k) for k in openings} == {3, 4, 5}
    assert len(openings) >= 23


def test_old_take_explicit_density_and_manual_grid_keep_their_attacks():
    for seed in range(8):
        p = floating(seed)
        old = dict(p, design=dict(p["design"]))
        del old["design"]["flow_turns"]
        for q in (old, production_mix.change(p, False), dict(p, density="full"),
                  dict(p, edited_parts=["drums"]), dict(p, edited_parts=["bass"]),
                  dict(p, rhythm=dict(p["rhythm"], fills="more")), dict(p, take="Bounce")):
            assert not production_mix.turns(q)
        assert tuple(t for t, name, _ in E.arrange(old)[0]["drums"] if t < 16 and name == "kick"
                     ) == flow.pair("float", seed)[0]


def test_long_octave_drop_resolves_to_next_kick_but_leaves_an_isolated_slide_alone():
    source = [(0, 3., 32, 96, None), (5, 10., 44, 80, 32), (16, 8., 34, 96, None),
              (25, 3., 46, 80, 34), (32, 7., 29, 93, None), (44, 3.8, 41, 81, 29)]
    old = source.copy()
    interplay.resolve_slides(old, 3, True)
    assert old == source
    fresh = source.copy()
    interplay.resolve_slides(fresh, 3, False, connect=True)
    assert fresh[1][-1] == 34 and fresh[3] == source[3] and fresh[-1] == source[-1]
    interplay.resolve_slides(fresh, 3, True, connect=True)
    assert fresh[-1][-1] == 32
    # If the requested fall is wider than a MIDI bend, fold the approach.
    wide = [(13, 2.9, 51, 100, 39), (16, 8., 29, 110, None)]
    interplay.resolve_slides(wide, 2, False, connect=True)
    assert wide[0] == (13, 2.9, 39, 100, 29)


@pytest.mark.parametrize("start, duration, target", [(6, 8.3, 34), (7, 7.3, 32), (6, 8.1, 32)])
def test_extra_reach_only_for_sustained_octave_falls(start, duration, target):
    attacks = [(start, duration, 44, 92, 32), (16, 11., 34, 96, None)]
    interplay.resolve_slides(attacks, 2, False, connect=True)
    assert attacks[0] == (start, duration, 44, 92, target)


def test_high_left_hand_keeps_the_root_but_frees_the_seventh():
    chord = [(0, 14., 54, 77), (0, 5., 58, 83), (0, 5., 65, 82), (0, 5., 66, 80),
             (0, 5., 68, 70), (7, 4., 65, 73), (7, 4., 66, 82)]
    assert interplay._voice(chord, [], None)[0] == chord
    fresh, _ = interplay._voice(chord, [], None, spaced=True)
    assert fresh[0] == chord[0]
    assert [(t,d,m%12,v) for t,d,m,v in fresh] == [(t,d,m%12,v) for t,d,m,v in chord]
    for step in (0, 7):
        notes = {m for t,d,m,v in fresh if t <= step < t+d}
        assert not any(m+1 in notes or m+13 in notes for m in notes)


def test_high_left_hand_under_repeated_ninth_chords():
    grip = [65, 67, 69, 70]
    chord = [(0., 14.3, 55, 79)] + [(t, 5., m, 71) for t in (0, 7) for m in grip]
    assert interplay._voice(chord, [], None)[0] == chord
    changed, _ = interplay._voice(chord, [], None, spaced=True)
    assert changed[0] == chord[0]
    assert [(t,d,m%12,v) for t,d,m,v in changed] == [(t,d,m%12,v) for t,d,m,v in chord]
    for t in (0, 7):
        keys = {k for s,d,k,_ in changed if s <= t < s+d}
        assert len(keys) == 5 and not any(k+1 in keys or k+13 in keys for k in keys)


@pytest.mark.parametrize("idea,seed,bar", [
    ("dark R&B", 92122, 32),
    ("country rock song with guitar solo", 92132, 40),
    ("R&B at 78 bpm with wordless vocals", 92112, 40),
    ("country ballad with vocals", 92144, 20),
])
def test_band_follows_guitar_solos_without_rewriting_them(idea, seed, bar):
    p = E.make_plan(idea, seed=seed, length="auto_song", flow="auto")
    score = E.arrange(p)[0]
    original = E.arrange(songcraft.change(p, "hook_dynamics", False))[0]
    def passage(track):
        return [n for n in track if int(n[0]//16) == bar]
    assert bar in score["melody"].solos
    solo = passage(score["melody"])
    assert solo == passage(original["melody"])
    if getattr(score["chords"], "fingers", None):
        # Country hooks have their own substitutions outside the solo.
        def grip(track):
            return [(t, m, track.fingers[t, m]) for t, _, m, _ in passage(track)]
        assert grip(score["chords"]) == grip(original["chords"])
    for part in ("chords", "counter"):
        for t,d,m,_ in passage(score[part]):
            if part == "counter" and E.voices.active(p):
                assert (t, m) in score[part].roles
            assert not any(abs(m-k) in (1, 13) and min(t+d, u+g)-max(t, u) > 1.2 for u,g,k,_ in solo)
    recalled = E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0]
    assert not E.score_changes(score, recalled)


def test_solo_harmony_protects_short_passing_notes_and_edited_parts():
    p = E.make_plan("country ballad with vocals", seed=92144, length="auto_song")
    backing = [(2, 9.5, 69, 78, "lead"), (2.8, 8.3, 64, 56, "low"), (12, .73, 69, 68, "lead")]
    solo = [(4., 3., 68, 94), (12., 2., 68, 78)]
    def play(q, feature=True):
        return songcraft.behind_solo(q, backing, {9, 1, 4}, solo, feature)
    assert play(p) == [(2, 9.5, 73, 78, "lead"), *backing[1:]]
    assert play(p, False) == backing
    for part in ("melody", "counter", "chords"):
        assert play(dict(p, edited_parts=[part])) == backing
    assert play(dict(p, reference={"tempo": 86})) == backing
    assert play(songcraft.change(p, "hook_dynamics", False)) == backing


def test_duet_can_supply_the_missing_fifth_of_a_ninth_behind_the_solo():
    p = E.make_plan("soulful R&B with electric guitar and a vocal duet", seed=92166,
                    length="auto_song", root=3, scale="major", bpm=76, swing=.13)
    shell = {8, 0, 7, 10}
    solo = [(0, 3.92, 68, 88), (4, 1.92, 67, 80), (6, 5.36, 68, 91)]
    voices = [(3., 1.5, 68, 96, "lead"), (4.5, 6., 67, 84, "lead"), (4.5, 5.7, 60, 51, "low")]
    def play(plan=p, degree=3):
        return songcraft.behind_solo(plan, voices, shell, solo, True, degree=degree)
    assert play() == [voices[0], (4.5, 6., 63, 84, "lead"), voices[2]]
    assert shell == {8, 0, 7, 10} and voices[1][2] == 67
    assert play(degree=4) == voices
    assert play(dict(p, edited_parts=["counter"])) == voices
    assert play(dict(p, edited_parts=["chords"])) == voices
    assert play(songcraft.change(p, "hook_dynamics", False)) == voices


@pytest.mark.parametrize("idea,seed,bar,voice,expected", [
    ("country ballad with vocals", 92123, 5, "lead", [61, 64]),
    ("country ballad with vocals", 92144, 17, "lead", [71, 68]),
    ("slow burn with a duet", 92121, 15, "reply", [59, 63]),
    ("hard trap beat with a sung hook", 92125, 63, "lead", [63, 66]),
])
def test_sung_approach_resolves_to_the_written_cadence(idea, seed, bar, voice, expected):
    p = E.make_plan(idea, seed=seed, flow="auto", length="auto_song")
    def phrase(plan):
        notes = E.arrange(plan)[0]["counter"]
        return [(t, d, m, v, notes.roles[t, m]) for t, d, m, v in notes if t//16 == bar]
    before = phrase(p)
    assert [m for t, d, m, v, role in before if role == voice] == expected
    assert phrase(dict(p, rhythm=dict(p["rhythm"], bass_seed=9999))) == before
    assert phrase(E.deserialize_plan(E.serializable_plan(p))) == before


def test_sung_approach_retains_the_run_stack_and_explicit_notes():
    p = E.make_plan("country ballad with vocals", seed=92123, root=9, scale="major")
    line = [(1, 3.5, 62, 85, "lead"), (2, 2., 68, 55, "high"), (4.5, 4., 64, 83, "lead")]
    chord = {1, 4, 8}
    def fit(notes, plan=p, harmony=chord):
        return songcraft.vocal_approach(plan, notes, harmony, 2)
    assert fit(line) == [(1, 3.5, 61, 85, "lead"), *line[1:]]
    assert fit(line, harmony=chord | {2}) == line
    for q in (dict(p, edited_parts=["counter"]), dict(p, edited_parts=["chords"]),
              songcraft.change(p, "hook_dynamics", False)):
        assert fit(line, q) == line
    for opening in ((3.7, .8, 62, 85, "lead"), (1, 3.5, 62, 85, "cut")):
        notes = [opening, *line[1:]]
        assert fit(notes) == notes


def test_picked_chord_lifts_before_an_adjacent_tone_without_rewriting_the_arpeggio():
    p = E.make_plan("after hours song with piano", root=8, scale="minor",
                    seed=92134, chord_rhythm="sustain", sounds={"chords":"live:stage73"})
    p["design"].update(refrain="pick", pulse=[0, 4, 10])
    bar = E.arrangement.Bar("Hook", 1, 4, 8, False, False, 1., 16)
    keys = [58, 59, 63]
    source = [(0, 6, 58, 80), (4, 3.75, 59, 73), (10, 3.75, 63, 70)]
    def play(q):
        return E.arrangement._comp(q, bar, source, keys, False, 0)
    fresh = play(p)
    old = play(songcraft.change(p, "hook_dynamics", False))
    assert fresh[0][1] < 4 < old[0][1] and fresh[1:] == old[1:]
    assert [(t,m,v) for t,d,m,v in fresh] == [(t,m,v) for t,d,m,v in old]
    assert play(dict(p, edited_parts=["chords"])) == source


def test_bow_avoids_a_singers_held_note_only_during_the_passing_figure():
    bar = E.arrangement.Bar("Hook", 0, 1, 8, False, False, 1., 16)
    notes = [(0, 6, 60, 70), (4, 5, 64, 71), (10, 4, 67, 73)]
    def play(vocal):
        return continuity._bow(notes, {0, 4, 7}, None, bar, True, False, vocal)
    early, hand = play([(4, 4, 63, 84)])
    assert [m for t,d,m,v in early] == [60, 67] and hand == (60, 67)
    late = play([(11, 4, 63, 84)])
    assert late == play([])
    assert late[0][1][:3] == (4, 6, 64)


@pytest.mark.parametrize("seed,index", [(92110, 3), (92132, 10)])
def test_lower_bow_can_lift_under_a_suspended_chord_after_the_second_player_enters(seed, index):
    # Fix the original sus2 entrance; the automatic alternative can now
    # resolve a sus4 into a minor third instead of holding this second.
    p = E.make_plan("slow burn with a duet", seed=seed, length="auto_song", flow="auto",
                    chord_qualities=["7th","sus2","7th","triad"]*2)
    assert E.song_chords(p)[index].endswith("sus2")
    ev = E.arrange(p)[0]
    chord = [n for n in ev["chords"] if n[0]//16 == index]
    lead = next(n for n in ev["melody"] if n[0]//16 == index)
    assert abs(chord[0][2]-lead[2]) == 13
    assert chord[1][0] < chord[0][0]+chord[0][1] < lead[0]
    assert all(n[1] >= 2.5 for n in chord)
    assert chord[-1][0]+chord[-1][1] > (index+1)*16-1
    take, _, _ = performance.perform(p, "chords", ev["chords"])
    low = next(n for n in take if abs(n[0]-16*index) < .35 and n[2] == chord[0][2])
    assert low[0]+low[1] < lead[0]+.25


def test_rnb_resolves_the_ninth_in_the_chosen_inversion_and_keeps_the_seventh():
    from sib_studio.core.beatgen import genres
    p = E.make_plan("soulful R&B at 86 bpm with guitar and piano", seed=92123,
                    length="auto_song", flow="auto")
    bar = E.arrangement.Bar("Hook", 2, 6, 8, True, False, 1., 16)
    grip = [50, 62, 64, 65, 72]
    assert genres._rnb_answer(p, bar, 5, grip) == [62, 65, 72]
    assert genres._rnb_answer(p, bar, 5, [50, 53, 60, 64]) == [53, 60, 62]
    # Recreate the original all-auto chart: the old writer only made this
    # move when no bar in the whole song had an explicit extension.
    plain = dict(p, chord_qualities=["auto"]*8)
    old = dict(plain, design=dict(plain["design"], chord_spacing=0))
    assert genres._rnb_answer(old, bar, 5, grip) == [62, 64, 65, 70]
    assert genres._rnb_answer(songcraft.change(plain, "hook_dynamics", False), bar, 5, grip) == [62, 64, 65, 70]
    # One explicit color elsewhere mustn't disable the other seven bars.
    q = dict(p, chord_qualities=["7th"]+["auto"]*7)
    assert genres._rnb_answer(q, bar, 5, grip) == [62, 65, 72]
    q["chord_qualities"][6] = "9th"
    assert genres._rnb_answer(q, bar, 5, grip) == grip[1:]
    assert E.song_chords(p)[50] == "Dm9"
    line = E.arrange(p)[0]["chords"]
    assert {m%12 for t, _, m, _ in line if t//16 == 50 and t%16 >= 7} == {0, 2, 5}
    assert not E.score_changes(E.arrange(p)[0], E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0])


@pytest.mark.parametrize("idea,seed,bar", [
    ("psychedelic trap with vocal chops", 92150, 61),
    ("slow burn with a duet", 92167, 6),
    ("slow burn with a duet", 92120, 26),
])
def test_bows_can_change_inversion_under_a_sustained_passing_note(idea, seed, bar):
    p = E.make_plan(idea, seed=seed, length="auto_song", flow="auto")
    score = E.arrange(p)[0]
    def part(k):
        return [n for n in score[k] if n[0]//16 == bar]
    keys = part("chords")
    assert p["sounds"]["chords"] == "live:strings" and continuity.active(p)
    assert len(keys) in (2,3) and all(55 <= n[2] <= 73 for n in keys)
    assert 3 <= keys[-1][2]-keys[0][2] <= 10
    assert all(d >= 2.5 for _,d,*_ in keys)
    for t,d,m,_ in keys:
        for u,w,k,_ in part("melody")+part("counter"):
            if min(t+d, u+w)-max(t,u) > 1.2:
                assert abs(m-k) not in (1, 13)


def test_highway_push_leaves_space_for_the_fourth_without_moving_the_next_root():
    p = E.make_plan("full highway country rock instrumental with electric bass", seed=4357,
                    root=9, scale="major", bpm=112)
    chord = {4,8,11}
    def group(after):
        return [(0, 4.8, 40, 94, None),(6, 1.5, 44, 67, None),(8, 5.4, after, 79, None)]
    for after, answer in ((40,35), (52,47), (35,42)):
        line = group(after)
        notes = songcraft.bass_approach(p, line, chord, 4)
        assert notes == [line[0], (6,1.5,answer,67,None),line[-1]]
        assert songcraft.bass_approach(dict(p,edited_parts=["bass"]),line,chord,4) == line
        off = dict(p,design=dict(p["design"],country_turns=0))
        assert songcraft.bass_approach(off,line,chord,4) == line


def test_vocal_pickup_leaves_short_consonant_notes_and_trims_only_the_clash():
    p = E.make_plan("dark R&B with a sung refrain", seed=92126, swing=0.)
    bar = E.arrangement.Bar("Bridge", 0, 0, 4, False, False, .6, 16)
    chart = [(bar, {0, 3, 7}, set(E.PARTS))]
    line = [(0, .57, 60, 58), (1, 5.5, 64, 73), (7, 2., 63, 81),
            (10, 1.5, 67, 76), (13, 1.25, 66, 80)]
    vocal = [(4, 2.5, 77, 74), (7, 2., 63, 84), (10, 1., 60, 76), (13, .71, 65, 74)]
    for q in (dict(p, edited_parts=["melody"]), dict(p, edited_parts=["counter"]),
              songcraft.change(p, "hook_dynamics", False)):
        score = dict(melody=line.copy(), counter=vocal)
        songcraft.vocal_replies(q, score, chart)
        assert score["melody"] == line
    score = dict(melody=line.copy(), counter=vocal)
    songcraft.vocal_replies(p, score, chart)
    assert score["melody"] == [line[0], (1, 2.74, 64, 73), *line[3:]]


@pytest.mark.parametrize("seed,section,offset,original,release",
                         [(92180,"Verse",3,8.5,3.74), (92127,"Pre-Hook",2,2.6,.76)])
def test_generated_instrument_leaves_a_wordless_answer_intact(seed, section, offset, original, release):
    p = E.make_plan("R&B at 78 bpm with wordless vocals", seed=seed, length="auto_song", flow="auto")
    assert p["vocal_hook"]["mode"] == "answer"
    if section == "Pre-Hook":
        # The shaped pickup now answers the voice in its actual rest.
        # Check that handover, then isolate the original accompaniment.
        shaped = E.arrange(p)[0]
        [(at,d,_,_)] = [n for n in shaped["melody"] if n[0]//16 == 30]
        assert at == 480 and at+d < next(t for t,*_ in shaped["counter"] if t//16 == 30)
        p = songcraft.change(p, "pre_hook_theme", False)
        assert E.arrange(p)[0]["counter"] == shaped["counter"]
        # The new D#m9 puts the two attacks a whole step apart. Keep
        # their full gates; the older Bmaj9 below still needs damping.
        assert E.song_chords(p)[30] == "D#m9"
        score = E.arrange(p)[0]
        assert [n for n in score["melody"] if n[0]//16 == 30][-1][:3] == (490,2.6,75)
        assert [n[2] for n in score["counter"] if n[0]//16 == 30] == [73]
        p = songcraft.change(p, "pre_hook_changes", False)
        assert E.song_chords(p)[30] == "Bmaj9"
    # The phrase moves with the length of the intro.
    bar = offset
    for role, count, *_ in E.sections(p):
        if role == section:
            break
        bar += count
    before = E.arrange(dict(p, design=dict(p["design"], harmony_performance=0)))[0]
    now = E.arrange(p)[0]
    assert now["counter"] == before["counter"] and now["counter"].roles == before["counter"].roles
    def final(score):
        return [row for row in score["melody"] if row[0]//16 == bar][-1]
    note = final(before)
    assert note[1] == pytest.approx(original)
    assert final(now) == (note[0], pytest.approx(release), *note[2:])


@pytest.mark.parametrize("text,seed,bar,held", [
    ("R&B instrumental", 92179, 6, 67),
    ("slow burn with a duet", 92116, 14, 72),
    ("hard trap beat with a sung hook", 92169, 34, 66),
    ("country pop with a duet", 92183, 3, 47),
])
def test_performed_pick_or_bow_makes_room_for_the_next_player(text, seed, bar, held):
    p = E.make_plan(text, seed=seed, length="auto_song", flow="auto",
                    progression="country_classic" if "country" in text else "auto")
    old = E.arrange(dict(p, design=dict(p["design"], harmony_performance=0)))[0]
    now = E.arrange(p)[0]
    assert now["melody"] == old["melody"] and now["counter"] == old["counter"]
    assert now["bass"] == old["bass"] and now["drums"] == old["drums"]
    def overlap(score):
        def sounding(part):
            played, sw, _ = performance.perform(p, part, score[part])
            return [(drums.apply_swing(t, sw), d, m) for t,d,m,*_ in played if (t+.32)//16 == bar]
        intervals = [min(t+d, u+w)-max(t, u)
                     for t,d,m in sounding("chords") if m == held
                     for u,w,k in sounding("melody")+sounding("counter") if abs(k-m) in (1,13)]
        return max(intervals)
    assert overlap(now) < 1.2 < overlap(old)


@pytest.mark.parametrize("style", ["melodic_trap", "trap"])
def test_auto_phrygian_root_keeps_the_half_step_between_chords(style):
    p = E.make_plan("hard trap with a sung hook", seed=92114, style=style,
                    scale="phrygian", flow="float", root=1)
    assert songcraft.chord_colors(style, "phrygian", [0], ["auto"]) == ["triad"]
    for degree, quality in zip(p["progression"], p["chord_qualities"]):
        if degree == 0:
            assert quality == "triad"
    explicit = E.make_plan("hard trap", style=style, progression=[0, 1, 0, 5], seed=92114,
                           flow="float", scale="phrygian", root=1, chord_qualities=["sus2"]*4)
    assert {m%12 for t, _, m, _ in explicit["chords"] if t < 16} == {1, 2, 8}


def test_common_tones_can_ring_during_an_anticipated_chord_change():
    p = floating(1)
    score = [(0, 16, 60, 80), (0, 16, 64, 83), (16, 8, 61, 85), (16, 8, 76, 81)]
    take = [(0, 18., 60, 80), (0, 18., 64, 83), (15.8, 8, 61, 85), (16.1, 8, 76, 81)]
    bounded = performance._releases(p, "chords", score, take, 0.)
    assert 15.6 < bounded[0][1] < 15.8
    assert bounded[1:] == take[1:]


def test_an_open_ninth_on_guitar_keeps_the_pitch_classes_and_fits_the_hand():
    pitches = frozenset((0, 3, 7, 10, 2))
    grip = fretboard._choose(pitches, 0, 60, False, None, True, True, True)
    notes = list(fretboard.strings(grip))
    assert set(n%12 for n in notes) <= pitches
    assert len(set(n%12 for n in notes)) >= 4
    assert not any(m+13 in notes or m+1 in notes for m in notes)


def test_sustained_shell_from_a_broken_chord_keeps_the_seventh_and_releases_the_octave():
    p = E.make_plan("full late night atmospheric rap with tape keys", root=0, scale="minor",
                    seed=4341, length="auto_song", chord_rhythm="broken", flow="float")
    keys = [56, 60, 63, 67, 68]
    assert not interplay.available(p, "voicing")
    assert songcraft.held_voicing(p, keys) == keys[:-1]
    for q in (dict(p, edited_parts=["chords"]), dict(p, chord_rhythm="sustain"),
              songcraft.change(p, "hook_dynamics", False),
              dict(p, design=dict(p["design"], chord_spacing=0))):
        assert songcraft.held_voicing(q, keys) == keys
    source = [(i*3, 2.75, m, 85) for i,m in enumerate(keys)]
    first = E.arrangement.Bar("Hook", 0, 0, 8, False, False, 1., 16)
    assert E.arrangement._comp(p, first, source, keys, False, 5) == source
    intro = E.arrangement.Bar("Intro", 0, 3, 4, False, False, .5, 16)
    held = E.arrangement._comp(p, intro, source, keys, False, 5)
    assert {m for t,d,m,_ in held if d > 10} == set(keys[:-1])


def test_automatic_bass_approach_respects_the_edited_score_and_short_passing_notes():
    p = E.make_plan("after hours instrumental with Stage 73 and 808", style="rnb",
                    root=8, scale="minor", seed=4332)
    notes = [(0, 8.272, 40, 92, None), (10, 5.64, 39, 76, None)]
    chord = {4, 8, 11, 3, 6}
    expected = [notes[0], (10, 5.64, 35, 76, None)]
    assert songcraft.bass_approach(p, notes, chord, 3) == expected
    for q in (dict(p, edited_parts=["chords"]), dict(p, edited_parts=["drums"]),
              dict(p, edited_parts=["bass"]), dict(p, rhythm=dict(p["rhythm"], bass="lock")),
              songcraft.change(p, "hook_dynamics", False)):
        assert songcraft.bass_approach(q, notes, chord, 3) == notes
    for end in ((10, 1., 39, 76, None), (10, 5.64, 39, 76, 37)):
        short = [notes[0], end]
        assert songcraft.bass_approach(p, short, chord, 3) == short


@pytest.mark.parametrize("previous, result", [(40, 29), (44, 41)])
def test_low_f_approach_can_anticipate_the_root_in_the_nearest_playable_octave(previous, result):
    p = E.make_plan("after hours with deep 808", seed=92126, root=5, scale="minor")
    notes = [(0, 7., previous, 102, None), (11, 3., 31, 86, None)]
    new = songcraft.bass_approach(p, notes, {0, 5, 8}, 0)
    assert new == [notes[0], (11, 3., result, 86, None)]


@pytest.mark.parametrize("root, chord, movement, dest, expected", [
    (9, {2, 6, 9}, [38, 33, 33, 32], 5, [38, 33, 30, 28]),
    (5, {10, 2, 5}, [34, 29, 40], 0, [34, 41, 43]),
    (9, {2, 6, 9}, [38, 33, 37], 1, [38, 35, 33]),
    (9, {1, 4, 9}, [33, 40, 32], 5, [33, 30, 28]),
    (0, {2, 7, 11}, [31, 38, 38, 40], 3, [31, 35, 38, 40]),
])
def test_country_walk_stays_with_the_next_root_without_rewriting_the_kicks(root, chord, movement, dest, expected):
    p = E.make_plan("country instrumental with fiddle and upright bass", seed=4315,
                    root=root, scale="major")
    times = [0, 8, 12, 14] if len(movement) == 4 else [0, 8, 14]
    notes = [(t, 1.82, m, 82-t, None) for t,m in zip(times, movement)]
    result = songcraft.bass_approach(p, notes, chord, dest)
    assert [row[2] for row in result] == expected
    assert [row[:2]+row[3:] for row in result] == [row[:2]+row[3:] for row in notes]
    assert songcraft.bass_approach(dict(p, edited_parts=["bass"]), notes, chord, dest) == notes


def test_country_octave_connects_to_a_fifth_when_the_next_root_drops_but_pedals_stay_put():
    p = E.make_plan("country rock instrumental", seed=4333, root=9, scale="major")
    pulse = [(0, 6.2, 40, 93, None), (8, 4.6, 40, 79, None)]
    high = [pulse[0], (8, 4.6, 52, 79, None)]
    assert songcraft.bass_approach(p, high, {4, 8, 11}, 0) == [pulse[0], (8, 4.6, 35, 79, None)]
    assert songcraft.bass_approach(p, pulse, {4, 8, 11}, 0) is pulse
    assert songcraft.bass_approach(p, high, {4, 8, 11}, 4) is high
    assert songcraft.bass_approach(E.set_rhythm(p, "bass", "lock"), high, {4, 8, 11}, 0) is high
