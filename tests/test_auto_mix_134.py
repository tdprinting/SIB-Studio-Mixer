"""Musical and audio invariants for new takes and their shared mix path."""
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core import analysis
from sib_studio.core.beatgen import (auto_mix, engine as E, finisher, guitar, harmonic_paths,
                                      mixing, performance, phrases, recorded_tone, registers,
                                      session, song_bed, theory, workstation as W)


def take(**settings):
    defaults = dict(style="melodic_trap", seed=3200, length="loop8", scale="minor", bpm=132,
                    root=1, mood="dark")
    return W.compose(False, **{**defaults, **settings})[0]


@pytest.mark.parametrize("style,scale", [
    ("trap", "minor"), ("melodic_trap", "minor"), ("rnb", "major"), ("pop", "major"),
    ("lofi", "dorian"), ("westcoast", "dorian"), ("boombap", "minor")])
def test_opening_repeated_then_answered_in_time_and_in_range(style, scale):
    charts, shapes = set(), set()
    echoes = 0
    for seed in range(52950, 52962):
        p = take(style=style, scale=scale, seed=seed)
        line = p["melody"]
        assert p["design"]["period"] == 1 and auto_mix.enabled(p)
        assert not E.voices.active(p) and p["ambience"]["scene"] == "off"
        chords = phrases.harmony(p["chords"], 8)
        lo, hi = registers.lead_bounds(p["sounds"]["melody"])
        assert len(line) <= 24
        assert all(a[0]+a[1] <= b[0]+.001 for a, b in pairwise(line))
        for i, (s, d, m, v) in enumerate(line):
            assert lo <= m <= hi and m % 12 in theory.scale_notes(p["root"], scale)
            assert 0 < d <= 16-s%16 and 0 < v <= 127
            if m%12 not in chords[int(s//16)]:
                assert s%4 and d < 3.5
                assert 0 < abs(line[i+1][2]-m) <= 2
        cell = lambda j: tuple((t%32, m) for t, _, m, _ in line if t//32 == j)
        assert [t for t, _ in cell(0) if t < 16] == [t for t, _ in cell(1) if t < 16]
        echoes += cell(0) == cell(2)
        shapes.add(tuple(t for t, _ in cell(2)))
        charts.add(tuple(p["progression"]))
        assert set(p["progression"]) <= set(harmonic_paths._roots(scale))
        if scale == "dorian":
            assert set(p["progression"][:4]).intersection((1, 3))
        assert E.arrange(p) == E.arrange(E.deserialize_plan(E.serializable_plan(p)))
    assert echoes <= 2 and len(charts) >= 5 and len(shapes) >= 4


@pytest.mark.parametrize("style,seed", [("drill", 52957), ("trap", 52973), ("boombap", 53040),
                                        ("country", 52952), ("country", 52970), ("country", 52971)])
def test_passing_notes_stay_connected_to_their_resolutions_after_a_pickup(style, seed):
    mood = "dark" if style in ("trap", "drill") else None
    p, = W.compose(False, style=style, mood=mood, seed=seed, length="loop8")
    chords = phrases.harmony(p["chords"], 8)
    line = p["melody"]
    for j, (t, d, k, _) in enumerate(line):
        if k % 12 not in chords[int(t//16)]:
            end, _, next_note, _ = line[j+1]
            assert 0 < end-t <= 4 and abs(next_note-k) in (1, 2)
            assert next_note % 12 in chords[int(end//16)]
        assert t+d <= (t//16+1)*16


@pytest.mark.parametrize("preset,seed", [("High tide", 84189), ("Crossfade", 84286), ("Beat switch", 84762),
                                         ("Golden hour", 84104), ("Neon highway", 84103), ("Daybreak", 84191)])
def test_specialist_hooks_connect_upbeats_to_their_landings(preset, seed):
    row = next(p for p in W.PRESETS if p["name"].endswith(preset))
    p, = W.compose(False, idea=row["idea"], style=row["style"], mood=row["mood"],
                   seed=seed, length="auto_song", bpm=row["bpm"] or None)
    chords = phrases.harmony(p["chords"], p["loop_bars"])
    for (start, _, key, _), (arrival, _, goal, _) in pairwise(p["melody"]):
        if key % 12 not in chords[int(start//16)]:
            assert arrival-start <= 4 and abs(key-goal) in (1, 2)
            assert goal % 12 in chords[int(arrival//16)]
    assert E.arrange(p) == E.arrange(E.deserialize_plan(E.serializable_plan(p)))


def test_short_approach_keeps_the_call_and_does_not_rewrite_an_older_take():
    from sib_studio.core.beatgen import cohesion
    source = [(0, 1.5, 60, 90), (2, .65, 65, 74), (3, 2.4, 62, 82), (7, 1, 63, 65), (8, 3, 62, 78)]
    old, new = list(source), list(source)
    harmony = [{0, 2, 7}]
    scale = theory.scale_notes(0, "minor")
    cohesion.connect_upbeats({}, old, harmony, scale, 55, 81)
    cohesion.connect_upbeats({"mix_pass": 1}, new, harmony, scale, 55, 81)
    assert old == source
    assert [row[:2] for row in new] == [row[:2] for row in source]
    assert new[2:] == source[2:] and new[0] == source[0]
    assert new[1][2] == 63 and new[1][3] < source[1][3]


def test_held_guitar_pitch_uses_precise_measurement_on_new_takes():
    sr = 44100
    t = np.arange(round(sr*.32))/sr
    nominal = 440.*2**((55-69)/12.)
    # Forty cycles in the correlation reference, so a fractional cycle
    # at the boundary cannot bias the fitted peak of this test tone.
    tail = round(sr/nominal*1.04)+2
    f = 40*sr/(round(.255*sr)-round(.045*sr)-tail)
    wave = np.column_stack((np.sin(2*np.pi*f*t), .8*np.sin(2*np.pi*f*t+.04))).astype(np.float32)
    prior = wave.copy()
    trim, gain, cents = guitar._calibrate(wave, 55, sr, precise=True)
    reference = guitar._calibrate(wave.astype(np.float64), 55, sr)
    assert cents == pytest.approx(-.87*1200*np.log2(f/nominal), abs=.01)
    assert (trim, gain, cents) == pytest.approx(reference, abs=1.e-8, rel=0.)
    np.testing.assert_array_equal(wave, prior)
    p, = W.compose(False, style="country", country_feel="brushes", seed=31409, bpm=81,
                   length="loop8", sounds={"melody": "live:pedalsteel", "chords": "live:steelgtr"})
    earlier = dict(p, design={k: v for k, v in p["design"].items() if k != "mix_pass"})
    for current, want in ((p, True), (finisher.change(p, profile="off"), True), (earlier, False)):
        score, _ = E.arrange(current)
        for part in ("melody", "chords"):
            events = performance.perform(current, part, score[part])[0]
            assert events and all(row[-1].precise_tuning is want for row in events)
    assert {"melody", "chords"} <= E.performance_changes(earlier, p)


def test_a_major_seventh_can_answer_the_melody_without_losing_the_guitar_string():
    from sib_studio.core.beatgen.arrangement import Bar
    bar = Bar("Intro", 0, 0, 4, False, False, .7, 16, root_pc=3, absolute=0)
    chart = [(bar, {2, 3, 7, 10}, {"chords", "melody"})]
    chord = [(0., 5., 51, 54), (4., 6.5, 62, 51), (7., 3.35, 55, 48)]
    notes = list(chord)
    fingers = {(0., 51): 2, (4., 62): 4, (7., 55): 3}
    song_bed._answer_after_lead(notes, fingers, chart, [[(3., 7.45, 63)]], 0.)
    assert notes == [chord[0], chord[2], (8, 2.5, 62, 47)]
    assert (4., 62) not in fingers and fingers[8, 62] == 4
    for lead in ([(3., 4.66, 63)], [(3., 7.45, 63), (8., 11., 62)], [(3., 16., 63)]):
        original = list(chord)
        song_bed._answer_after_lead(original, {}, chart, [lead], 0.)
        assert original == chord


@pytest.mark.parametrize("name", ["Neon highway", "Golden hour"])
def test_cello_can_carry_an_anthem_hook_in_its_own_register(name):
    preset = next(row for row in W.PRESETS if name in row["name"])
    p, = W.compose(False, idea=preset["idea"], style=preset["style"], mood=preset["mood"],
                   seed=3842, length="auto_song", sounds={"melody": "live:cello"})
    assert p["sounds"]["melody"] == "live:cello" and p["rap"]["color"] == "anthem"
    low, high = registers.lead_bounds("live:cello")
    for line in (p["melody"], E.arrange(p)[0]["melody"]):
        assert line and all(low <= k <= high for _, _, k, _ in line)


def test_country_hands_react_to_notes_without_rewriting_their_onsets():
    p, = W.compose(False, style="country", country_feel="brushes", seed=477, root=7, scale="major",
                   length="loop8", bpm=84, sounds={"chords": "live:guitar", "melody": "live:pedalsteel"})
    assert p["design"]["country_motion"] == 1
    old = dict(p, design={k:v for k,v in p["design"].items() if k != "country_motion"})
    line = [(0., 6.4, 64, 79), (6.4, 4., 69, 72), (15., 2.8, 61, 70)]
    before, after = (performance.perform(plan, "melody", line)[0] for plan in (old, p))
    assert [n[:4] for n in before] == [n[:4] for n in after]
    assert before[0][-1].swell < after[0][-1].swell
    assert .35 < after[0][-1].contact < before[0][-1].contact
    chords = E.arrange(p)[0]["chords"]
    old_hand, hand = (performance.perform(plan, "chords", chords)[0] for plan in (old, p))
    assert [n[0] for n in old_hand] == [n[0] for n in hand]
    assert not any(n[4].pick_pressure for n in old_hand)
    assert len({n[4].pick_pressure for n in hand if n[4].pick_pressure}) >= 2
    assert {"chords", "melody"} <= E.performance_changes(old, p)


def test_ballad_intro_outlines_the_change_before_the_bass_enters():
    from sib_studio.core.beatgen import country_player
    from sib_studio.core.beatgen.arrangement import Bar
    p, = W.compose(False, idea="country ballad with fingerpicked steel-string guitar and pedal steel",
                   style="country", country_feel="brushes", length="auto_song", seed=31409, bpm=81,
                   sounds={"chords": "live:steelgtr", "melody": "live:pedalsteel"})
    strings = {43: 0, 46: 1, 50: 2, 55: 3}
    front = [(2, 3.9, 70), (4, 7.84, 74), (8, 15, 70)]
    def strokes(plan, guides=()):
        bar = Bar("Intro", 0, 0, 4, False, False, .7, 16, root_pc=7, absolute=0, guides=guides)
        return country_player.backbeat(plan, bar, strings, (46, 50, 55), [], front, .22)
    roll = strokes(p)
    assert [(at, m) for (m,), at, *_ in roll] == [(0, 43), (6, 55), (8, 50)]
    assert all(0 <= t < end <= 16 for _, t, end, *_ in roll)
    assert not strokes(p, (10,))  # a missing required third keeps the original grip
    assert not strokes(dict(p, take="Space"))
    assert not strokes(dict(p, design=dict(p["design"], country_motion=0)))
    intro = [(0., 6.4, 64, 79)]
    plain = deepcopy(p)
    plain["guitar"]["bends"] = False
    hand = performance.perform(plain, "melody", intro)[0][0][-1]
    assert hand.mode == "steel" and hand.contact < .23 < hand.swell
    assert performance.perform(dict(plain, edited_parts=["melody"]), "melody", intro)[0] == intro


def test_imported_and_switched_performances_can_mix_without_rewriting_their_notes():
    from sib_studio.core.beatgen import sketching

    line = ((0, 4, 61, 90), (6, 2, 64, 80), (10, 4, 68, 88))
    p = take(sketch=sketching.Sketch(132, melody=line), length="loop")
    assert p["edited_parts"] == ["melody"] and p["melody"][:3] == list(line)
    assert auto_mix.enabled(p) and "period" not in p["design"]
    new = E.deserialize_plan(E.serializable_plan(p))
    np.testing.assert_array_equal(E.render_mix(p, 12000), E.render_mix(new, 12000))
    switch = take(idea="dark trap beat with a beat switch", style="trap", length="auto_song")
    assert switch["design"]["switch_phrasing"] == 1 and auto_mix.enabled(switch)
    assert not auto_mix.supported(take(density="original"))


def test_cymbal_tip_pressure_preserves_the_grid_attack_and_custom_edits():
    from sib_studio.core.beatgen import hi_hats, texture

    p = take(palette="session", humanize=.36)
    depth = hi_hats.touch(p)
    assert 0 < depth <= 1
    assert not hi_hats.touch(dict(p, edited_parts=["drums"]))
    assert not hi_hats.touch(dict(p, humanize=0))
    hit = np.random.default_rng(172).normal(size=4000).astype(np.float32)
    cache = {}
    soft = texture.hat_touch(hit, 24000, 42, 6, depth, cache)
    assert hit.shape == soft.shape and hit.dtype == soft.dtype
    assert abs(soft[0]) > 0 and np.std(soft[-1500:]) < .6*np.std(hit[-1500:])
    assert texture.hat_touch(hit, 24000, 42, 6, depth, cache) is soft
    assert texture.hat_touch(hit, 24000, 105, 4, depth, cache) is hit
    assert texture.hat_touch(hit, 24000, 42, 6, 0, cache) is hit


def test_piano_answers_only_with_a_real_chord_extension_in_open_space():
    from types import SimpleNamespace

    bar = SimpleNamespace(i=0, cut=16., role="Hook", last=False, root_pc=2)
    # D minor ninth. The bass has D, the pianist holds F and C.
    chord = (50, 53, 60, 64)
    grip = [(0, 10, 53, 75), (0, 10, 60, 78)]
    def answer(keys, front=(), bass=((0, 11, 38),)):
        return song_bed._color_key(bar, keys, grip, front, bass, 0., 0., 0)
    assert answer(chord) == (64, 6, 10)
    assert answer(chord[:-1]) is None
    assert answer(chord, front=((5, 16, 71),)) is None
    assert answer(chord, bass=()) is None
    bar.role = "Verse"
    assert answer(chord) is None


def test_handwritten_chart_and_chord_colors_keep_priority():
    chart = [0, 3, 4, 2]
    colors = ["7th", "triad", "sus4", "add9"]
    p = take(progression=chart, chord_qualities=colors, chord_rhythm="stabs")
    assert p["progression"] == chart and p["chord_qualities"] == colors
    assert p["design"]["manual_comp"] and not song_bed.active(p)
    assert harmonic_paths.resolve_colors([4, 4], ["9th", "9th"], "rnb", "minor", 2) == ["7th", "7th"]
    assert harmonic_paths.resolve_colors([0, 0], ["sus4", "add9"], "trap", "minor", 1) == ["sus4", "triad"]


def test_real_picks_and_tine_tone_follow_the_hand_not_the_note_number():
    p = take(sounds={"melody": "live:jazzgtr", "chords": "live:stage73"})
    line = [(4*i, 2., 62, v) for i, v in enumerate((50, 85, 55, 100))]
    performed, _, _ = guitar.perform(p, "melody", line, (0., 1., 0.), .5)
    pressure = [n[-1].pick_pressure for n in performed]
    assert max(pressure[::2]) < min(pressure[1::2])
    assert recorded_tone.alignment(p, "chords") == recorded_tone.TINE_PIANO
    old = dict(p, design={k: v for k, v in p["design"].items() if k != "period"})
    assert recorded_tone.alignment(old, "chords") == 0
    assert [n[-1].pick_take for n in performed] == [0, 1, 2, 3]
    assert not any(n[-1].pick_pressure for n in guitar.perform(old, "melody", line, (0., 1., 0.), .5)[0])
    assert {"chords", "melody"} <= E.performance_changes(old, p)
    assert recorded_tone.alignment(dict(p, humanize=0.), "chords") == 0
    assert recorded_tone.alignment(dict(p, edited_parts=["chords"]), "chords") == 0


@pytest.mark.parametrize("style,seed", [("trap", 753), ("melodic_trap", 751), ("drill", 752)])
def test_late_verse_accent_preserves_the_written_beat_and_locked_sub(style, seed):
    from sib_studio.core.beatgen import drums, producer
    draft, = W.compose(False, style=style, length="auto_song", seed=seed, swing=.31)
    p = producer._take(draft, "Space")
    assert p["design"]["verse_response"] == 1
    legacy = deepcopy(p)
    del legacy["design"]["verse_response"]
    old, now = (E.arrange(q)[0] for q in (legacy, p))
    def kicks(events):
        return [t for t, k, _ in events["drums"] if k == "kick"]
    a, b = kicks(old), kicks(now)
    shifts = [(x, y) for x, y in zip(a, b) if x != y]
    assert shifts and len(a) == len(b)
    assert [h for h in old["drums"] if h[1] != "kick"] == [h for h in now["drums"] if h[1] != "kick"]
    start = 0
    answers = set()
    for role, bars, *_ in E.sections(p):
        if role == "Verse":
            answers.update(range(start+6, start+bars-1, 8))
        start += bars
    for t, late in shifts:
        assert late == t+4 and t//16 in answers
        assert all(t-16*j in a for j in (2, 4, 6))
        assert not any(u == late for u, *_ in now["bass"])
        assert any(u == t//16*16 and u+d <= late-1.5 for u, d, *_ in now["bass"])
    locked = E.arrange(E.set_rhythm(p, "bass", "lock"))[0]
    assert kicks(locked) == b == kicks(E.arrange(E.apply_note_edits(p, {"bass": []}))[0])
    assert {late for _, late in shifts} <= {u for u, *_ in locked["bass"]}
    sw = drums.swing_for(p)
    for left, right in pairwise(locked["bass"]):
        assert drums.apply_swing(left[0], sw)+left[1] <= drums.apply_swing(right[0], sw)+.0001
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == now
    assert E.arrange(E.deserialize_plan(E.serializable_plan(legacy)))[0] == old


def _tone(hz, level, sr, seconds=2.):
    t = np.arange(round(sr*seconds))/sr
    y = (level*np.sin(2*np.pi*t*hz)).astype(np.float32)
    return np.column_stack((y, y))


def _peak(x):
    return np.max(np.abs(x))


@pytest.mark.parametrize("sr", [12000, 24000, 44100])
def test_measured_automation_is_local_reversible_and_bounded(sr):
    p = take()
    kick = _tone(58., .11, sr)
    bass = _tone(58., .18, sr)
    lead = _tone(620., .09, sr)
    keys = _tone(620., .15, sr)
    kick[sr:] = 0
    lead[:sr] = 0
    keys[sr+sr//4:sr+sr//3] = 0
    units = dict(drums=kick, bass=bass, melody=lead, chords=keys)
    original = deepcopy(units)
    moves = []
    fixed = dict(auto_mix.refine(p, sr, units.items(), moves=moves))
    assert any(x.startswith("Bass -") for x in moves)
    assert any(x.startswith("Chords -") for x in moves)
    assert .72*_peak(bass) < _peak(fixed["bass"][:sr//2]) < .91*_peak(bass)
    assert _peak(fixed["chords"][-sr//3:]) < .92*_peak(keys)
    assert not fixed["chords"][sr+sr//4:sr+sr//3].any()
    np.testing.assert_array_equal(fixed["bass"][-sr//4:], bass[-sr//4:])
    np.testing.assert_array_equal(fixed["chords"][:sr//2], keys[:sr//2])
    for name, a in units.items():
        np.testing.assert_array_equal(a, original[name])
    for off in (finisher.change(p, profile="off"), finisher.change(p, unmask=False),
                dict(p, design={}), dict(p, edited_parts=list(units))):
        unchanged = dict(auto_mix.refine(off, sr, units.items()))
        assert all(unchanged[k] is v for k, v in units.items())
    assert dict(auto_mix.refine(p, sr, [("chords", keys)]))["chords"] is keys
    other = dict(drums=_tone(3600., .08, sr), bass=bass, melody=lead, chords=_tone(1600., .16, sr))
    clean = dict(auto_mix.refine(p, sr, other.items()))
    assert clean["bass"] is bass and clean["chords"] is other["chords"]


def test_finished_bypass_recording_and_stem_prints_share_one_untouched_source(tmp_path):
    sr = 12000
    p = take(length="loop", part_gains={"fx": .53, "melody": .86})
    sps = 15/p["bpm"]
    raw, score = E.render_raw(p, sr)
    units = E.process_stems(p, raw, score, sr, sps, False)
    orig = deepcopy(units)
    fx = mixing.transition_track(p, E.sections(p), sps, len(units["drums"]), sr)
    out, report = finisher.finish_plan(p, sr)
    stream = E.render_mix(p, sr)
    direct, printed = E.mixdown(p, raw, score, sr, sps, return_stems=True)
    cached = E.master_from_processed(p, units, fx, sr, sps)
    np.testing.assert_array_equal(stream, cached)
    np.testing.assert_array_equal(direct, cached)
    np.testing.assert_array_equal(out, cached)
    assert report.after.true_peak_db <= -1.38
    assert report.stem_moves
    assert report.after.lufs == pytest.approx(analysis.integrated_lufs(out, sr), abs=.01)
    stems = E.aligned_stems(p, units, fx, sr)
    for key in printed:
        np.testing.assert_array_equal(printed[key], stems[key])
    before = finisher.change(p, profile="off")
    np.testing.assert_array_equal(finisher.ab_bypass_mix(p, units, fx, sr, sps), E.render_mix(before, sr))
    np.testing.assert_array_equal(E.recording_mix(p, units, fx, sr), E.render_mix(p, sr, recording=True))
    tracking = E.recording_mix(p, units, fx, sr)
    assert analysis.true_peak_db(tracking, sr) <= -6.
    premaster = sum(stems.values())
    np.testing.assert_allclose(tracking, premaster*(abs(tracking).max()/abs(premaster).max()), atol=5.e-7)
    assert not np.array_equal(tracking, E.recording_mix(before, units, fx, sr))
    assert not np.array_equal(E.render_mix(finisher.change(p, unmask=False), sr), stream)
    for key in units:
        np.testing.assert_array_equal(units[key], orig[key])
    path = tmp_path/"same.sibbeat.json"
    E.save_plan_json(p, path)
    np.testing.assert_array_equal(E.render_mix(E.load_plan_json(path), sr), stream)


def test_measured_spectrum_sees_the_ending_and_true_peak_in_the_opening():
    sr = 12000
    song = _tone(700, .02, sr, seconds=35.)
    song[0] = .87
    song[-4*sr:] += _tone(2200, .16, sr, seconds=4.)
    m = finisher.analyze_mix(song, sr)
    assert m.true_peak_db > -2 and m.bands_db["Presence"] > -40
    assert m.lufs == pytest.approx(analysis.integrated_lufs(song, sr), abs=.01)
    info = finisher.metrics_dict(take(), song, sr, moves=["Bass -1.5 dB"])
    assert info["stemMoves"] == ["Bass -1.5 dB"]
    before = song.copy()
    finisher.match_before(before, info, info["lufs"]-4.)
    assert info["monitorTrimDb"] == -4.
    assert _peak(before) == pytest.approx(_peak(song)*10**(-4/20))

def test_section_lifts_respond_to_the_recording_and_preserve_stereo():
    sr = 12000
    profile = finisher.PROFILES["modern_punch"]
    sections = [("Verse", 1), ("Hook", 1), ("Verse", 1), ("Hook", 1)]
    a = _tone(235., .15, sr, 8.)
    x = a.copy()
    x[sr*2:sr*4] *= 1.85
    x[sr*6:] *= .9
    points, levels, widths = finisher._section_moves(x, sr, sections, .125, profile)
    assert levels[2] == 0. < levels[6] <= profile.chorus_lift_db+.30
    assert widths[6] > widths[2] > 1.
    original = x.copy()
    finisher._spatial_mix(x, sr, 280., moves=(points, levels, widths))
    np.testing.assert_array_equal(x[:, 0], x[:, 1])
    np.testing.assert_array_equal(x[3*sr:3*sr+100], original[3*sr:3*sr+100])
    assert finisher._section_moves(x, sr, [("Verse", 4)], .125, profile) is None
    # Hold back a loud pickup gradually. Leave the soft tail untouched.
    a[-sr*2:] *= .3
    _, gains, _ = finisher._section_moves(a, sr, [("Intro", 1), ("Verse", 1),
                                               ("Hook", 1), ("Outro", 1)], .125, profile)
    assert -1.8 <= gains[0] < gains[1] < gains[2] < 0
    assert gains[-2:] == [0., 0.]
    # A side-only sound vanishes in mono but still contributes tonal energy.
    x[:, 0] *= -1
    assert finisher._band_profile(x, sr, spread=True)["Low-Mid"] > -33.


def test_standalone_finish_measures_past_silence_and_respects_headroom():
    sr = 12000
    phrase = _tone(700., .16, sr, 4.)
    x = np.pad(phrase, ((sr*25, 0), (0, 0)))
    original = x.copy()
    a, report = finisher.finish_audio(x, sr)
    np.testing.assert_array_equal(x, original)
    assert np.isfinite(a).all() and a.shape == x.shape
    assert report.gain_db < 10 and report.after.true_peak_db <= -1.39
    assert -20 < report.after.lufs < -8
    assert finisher._tone_move("Presence", -7.6, -7.) == 0.
    assert finisher._tone_move("Air", -40., -9.) == 0.
    assert finisher._tone_move("Air", -3., -9.) < 0.
    with pytest.raises(ValueError, match="stereo"):
        finisher.finish_audio(np.zeros((1200, 6)), sr)
    with pytest.raises(ValueError, match="profile"):
        finisher.finish_audio(phrase, sr, "missing")


def test_take_cache_keeps_the_print_and_meters_while_comparing(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path/"studio.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui import beatmaker_panel as ui
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    from sib_studio.core.project import Project
    state = StudioState()
    state.project = Project("Test", 12000, folder=str(tmp_path/"output"))
    view = ui.BeatMakerPanel(state)
    view.sr = 12000
    p = take(length="loop")
    printed = {}
    def inline(job, done, *args):
        done(job(SimpleNamespace(report=lambda *a: None)))
    monkeypatch.setattr(ui, "run_task", inline)
    monkeypatch.setattr(view, "play", lambda: None)
    monkeypatch.setattr(view, "_err", pytest.fail)
    monkeypatch.setattr(ui.glass, "flash", lambda *a: None)
    monkeypatch.setattr(ui.QFileDialog, "getSaveFileName", lambda *a: (str(tmp_path/"song.wav"), ""))
    monkeypatch.setattr(ui.QFileDialog, "getExistingDirectory", lambda *a: str(tmp_path))
    def stem_copy(folder, plan, stems, mix, rate, **kwargs):
        printed["pack"] = mix
        return 9, folder
    def library_copy(plan, mix, rate):
        printed["library"] = mix
        return {}
    monkeypatch.setattr(ui.delivery, "write_beat_stems", stem_copy)
    monkeypatch.setattr(E, "save_plan_to_library", library_copy)
    def save(path, mix, sr, plan):
        printed["wav"] = mix
        from pathlib import Path
        Path(path).write_bytes(b"staged")
    monkeypatch.setattr(E.voices, "save_mix", save)
    monkeypatch.setattr(view, "_commit", lambda rows, _: printed.update(track=rows[0][1]))
    try:
        raw, events = E.render_raw(p, view.sr)
        session_bundle = view._build_session_bundle(p, raw, set(), ev=events)
        view._show((view._next_gen(), p, session_bundle, [p, deepcopy(p)], 0))
        assert view._unit_proc_stems.mix_meters
        # Cached gain edits must not need another Fourier transform.
        calls = []
        real_measure = auto_mix.measure
        def measure(*args):
            calls.append(1)
            return real_measure(*args)
        monkeypatch.setattr(auto_mix, "measure", measure)
        view.set_finisher(profile="vocal_ready")
        view._remix()
        assert not calls
        master = view.mix.copy()
        meter = view._finisher_metrics
        assert meter["resolved"] == "vocal_ready"
        assert view._unit_proc_stems.metrics == meter
        np.testing.assert_array_equal(master, E.render_mix(view.plan, view.sr))
        view.finisher_panel.ab_btn.click()
        assert view._finisher_ab_raw
        before = view._monitor_mix()
        assert not np.array_equal(master, before)
        view.save_wav()
        view.save_to_library()
        view.add_to_song(False)
        view.export_stems_folder()
        assert set(printed) == {"pack", "library", "track", "wav"}
        for output in printed.values():
            np.testing.assert_array_equal(output, master)
        assert view._monitor_mix() is before
        np.testing.assert_array_equal(view.mix, master)
        # An actual click on another take must not cache the audition as a print.
        monkeypatch.setattr(view, "load_plan_dict", lambda *args: None)
        view.select_take(1)
        np.testing.assert_array_equal(view._take_cache[0][3], master)
        view.finisher_panel.ab_btn.click()
        assert not view._finisher_ab_raw
        np.testing.assert_array_equal(view.mix, master)
        monkeypatch.setattr(finisher, "analyze_mix", lambda *a: pytest.fail("UI remeasured the mix"))
        monkeypatch.setattr(ui.QMessageBox, "information", lambda *a: printed.update(report=a[-1]))
        view.show_finisher_report()
        assert "Vocal-Ready" in printed["report"]
    finally:
        view.close()
        view.deleteLater()
        app.processEvents()
