"""The drummer shares a single performance with the sequencer, previews and MIDI."""
from copy import deepcopy
from itertools import pairwise
from unittest.mock import patch

import numpy as np
import pytest

from sib_studio.core.beatgen import arrangement, drums, engine as E, hi_hats, producer, sounds


def take(**options):
    return E.make_plan("psychedelic trap with a deep 808 and Silk Lead",
                       **dict(dict(seed=89, bpm=146, swing=.17, length="loop8"), **options))


def cymbals(score):
    return [h for h in score["drums"] if h[1] in ("hat", "openhat", "pedal")]


def band(score):
    return dict(score, drums=[h for h in score["drums"] if h[1] not in ("hat", "openhat", "pedal")])


@pytest.mark.parametrize("words,mode", [
    ("laid-back hats", "behind"), ("hi-hats slightly behind the beat", "behind"),
    ("hats ahead of the beat", "ahead"), ("early high hats", "ahead"),
    ("quantized hi hats", "tight"), ("hats on the grid", "tight"),
])
def test_offbeat_instructions_never_redirect_the_band(words, mode):
    a, b = [E.make_plan("psychedelic trap instrumental"+suffix, seed=235, flow="auto")
            for suffix in ("", " with "+words)]
    assert hi_hats.timing(a) == "auto" and hi_hats.timing(b) == mode
    assert E.suggested_length("soulful R&B with "+words) == "loop"
    for key in ("style", "direction", "length", "rap", "bpm", "energy", "progression", "sounds", "effect"):
        assert b.get(key) == a.get(key)
    assert E.arrange(hi_hats.change_timing(a, mode)) == E.arrange(b)
    assert not hi_hats.timing_request("no "+words)


def test_groove_repeats_its_offbeat_phrase_and_preserves_anchors_and_split_rolls():
    p = take(humanize=.6)
    bar = arrangement.Bar("Hook", 0, 0, 8, False, False, 1., 16)
    kit = [(0, "hat", 80), (2, "hat", 64), (4, "hat", 60), (6, "hat", 64),
           (8, "kick", 108), (10, "hat", 64), (12, "snare", 98), (14, "hat", 64)]
    def phrase(i):
        return hi_hats.offbeats(p, "auto", arrangement.Bar("Hook", 0, i, 8, False, False, 1., 16), kit)
    a, b = phrase(0), phrase(1)
    assert a == phrase(2) and b == phrase(3)
    assert a[::2] == b[::2] == kit[::2]
    assert {round(t) for t,_,v in a if v>64 and t%4} != {round(t) for t,_,v in b if v>64 and t%4}
    assert hi_hats.offbeats(dict(p,humanize=0), "auto", bar, kit) == kit
    kit = [(0, "hat", 75), (2, "hat", 71), (2+2/3, "snare", 50), (2+4/3, "snare", 61),
           (6, "hat", 70), (6.5, "hat", 60), (7, "hat", 55), (7.5, "hat", 65),
           (10, "openhat", 72), (14, "hat", 51), (14.5, "pedal", 53)]
    for choice in hi_hats.TIMINGS:
        assert hi_hats.offbeats(p, choice, bar, kit) == kit


@pytest.mark.parametrize("idea", ["Drake type rap beat", "Travis Scott type beat", "slow R&B instrumental",
                                  "country trap instrumental", "hard trap beat switch"])
def test_auto_hat_timing_survives_storage_and_changes_only_single_offbeats(idea):
    p = E.make_plan(idea, seed=4358, length="auto_song", flow="auto", humanize=.55, swing=.27)
    old = hi_hats.change_timing(p, "written")
    assert "hat_timing" not in old["design"] and hi_hats.timing(old) == "written"
    played = E.arrange(p)[0]
    unmarked = E.arrange(old)[0]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == played
    assert E.score_changes(played, unmarked) == {"drums"}
    assert E.arrange(dict(p, humanize=0)) == E.arrange(dict(old, humanize=0))
    assert len(played["drums"]) == len(unmarked["drums"])
    for mode in hi_hats.TIMINGS:
        q = hi_hats.change_timing(p, mode)
        score = E.arrange(q)[0]
        assert band(score) == band(unmarked)
        def unchanged(ev):
            return [h for h in ev["drums"] if h[1] != "hat" or round(h[0])%4 != 2 or abs(h[0]-round(h[0])) > .1]
        assert unchanged(score) == unchanged(unmarked)
        assert hi_hats.roll_pitches(score["drums"], drums.swing_for(q), "down") == hi_hats.roll_pitches(
            unmarked["drums"], drums.swing_for(old), "down")
        assert [drums._slot(t,k) for t,k,_ in cymbals(score)] == [
            drums._slot(t,k) for t,k,_ in cymbals(unmarked)]
    for disabled in (dict(p, density="original"), dict(p, reference={"bpm": 91}),
                     dict(p, edited_parts=["drums"]), dict(p, instrument_clip={"bars": 4}),
                     dict(p, sounds=dict(p["sounds"], drums="kit:ref")), hi_hats.change(p,"off")):
        assert hi_hats.timing(disabled) == "written"
        with pytest.raises(ValueError):
            hi_hats.change_timing(disabled, "ahead")


@pytest.mark.parametrize("mode,sign", [("tight",0), ("behind",1), ("ahead",-1)])
def test_explicit_hat_feel_at_max_swing_keeps_every_grid_cell_and_the_edited_performance(mode, sign):
    p = hi_hats.change_timing(hi_hats.change(take(humanize=1., bpm=219, swing=.45), "sixteenths"), mode)
    q = hi_hats.change_timing(p, "written")
    original = E.pattern_for_editing(q)
    heard = E.pattern_for_editing(p)
    assert heard["drum_grid_bars"] == original["drum_grid_bars"]
    played = cymbals(E.arrange(p)[0])
    off = [t-round(t) for t,k,_ in played if k == "hat" and round(t)%4 == 2]
    assert off and all(np.sign(d) == sign for d in off)
    swung = [t for t,k,v in drums.swing_hits(played, drums.swing_for(p))]
    assert min(b-a for a,b in pairwise(swung))*15/p["bpm"] >= .030
    grid = heard["drum_grid_bars"]
    grid[1]["perc"][1].update(on=True, div=3, vel=102)
    written = E.apply_drum_grid_bars(p, grid)
    assert not hi_hats.can_time(written)
    assert cymbals(E.arrange(written)[0]) == played
    with patch("random.randrange", return_value=13477):
        for part in ("drums", "melody"):
            assert hi_hats.timing(E.reroll(p, part)) == mode


@pytest.mark.parametrize("text,mode", [
    ("light hats", "sparse"), ("spaced-out hi hats", "sparse"),
    ("8th-note high-hats", "eighths"), ("steady hats", "eighths"),
    ("double time hi hats", "sixteenths"), ("sixteenth note hats", "sixteenths"),
    ("hi-hats in 16ths", "sixteenths"), ("triplet hi hats", "triplets"),
    ("hats with triplet rolls", "triplets"), ("rolling hi-hats", "fast"),
    ("32nd note hats", "fast"), ("rapid hi hats", "fast"),
    ("no hi hat rolls", "straight"), ("without rolling hats", "straight"),
    ("no triplet rolls", "straight"), ("no hi-hats", "off"), ("hats off", "off"),
    ("classic hats", "written"),
])
def test_hat_requests_never_reroute_the_other_instruments(text, mode):
    idea = "psychedelic trap"
    a = E.make_plan(idea, seed=231)
    b = E.make_plan(idea+" with "+text, seed=231)
    assert hi_hats.style(b) == mode
    for key in ("style", "rap", "bpm", "progression", "sounds", "effect"):
        assert b[key] == a[key]
    assert band(E.arrange(a)[0]) == band(E.arrange(b)[0])


@pytest.mark.parametrize("idea", [
    "after hours with an electric bass and a duet", "hazy trap with vocal chops",
    "Travis Scott type beat", "late-night rap", "dark trap with a beat switch",
])
def test_each_choice_keeps_the_singer_kick_bass_and_written_gaps(idea):
    p = E.make_plan(idea, seed=4319, swing=.45, humanize=1, bpm=219,
                    transitions={"hook_drop_beats": 1.5},
                    custom_sections=[["Verse", 8, .74, E.PARTS], ["Hook", 8, 1., E.PARTS],
                                     ["Bridge", 2, .7, ["chords", "bass"]], ["Hook", 8, 1., E.PARTS]])
    untouched = deepcopy(p)
    source = E.arrange(hi_hats.change(p, "written"))[0]
    for key in hi_hats.STYLES:
        q = hi_hats.change(p, key)
        result = E.arrange(q)[0]
        assert band(result) == band(source)
        assert E.score_changes(source, result) <= {"drums"}
        played = sorted(t for t, _, _ in drums.swing_hits(cymbals(result), drums.swing_for(q)))
        assert not any(122 <= t < 128 or 256 <= t < 288 for t in played)
        assert all((b-a)*15/p["bpm"] >= .030 for a,b in pairwise(played))
        assert bool(played) == (key != "off")
    assert p == untouched


def test_auto_has_a_spare_first_call_and_responds_to_density_and_fill_controls():
    p = take()
    assert hi_hats.style(p) == "auto"
    a, b = (cymbals(E.arrange(hi_hats.change(p, k))[0]) for k in ("written", "auto"))
    assert a != b and [h for h in a if h[0]<16] == [h for h in b if h[0]<16]
    for q in (producer._take(p, "Space"), dict(p, density="full"), dict(p, density="open"),
              E.set_rhythm(p, "fills", "more"), E.set_rhythm(p, "fills", "less"),
              E.set_rhythm(p, "fills", "off"), E.production_mix.change(p, False)):
        assert E.arrange(q) == E.arrange(hi_hats.change(q, "written"))


def test_rolls_yield_to_lead_vowels_and_stops():
    p = take()
    bar = arrangement.Bar("Hook", 0, 3, 8, False, False, 1., 12)
    kit = [(0, "kick", 120), (2, "hat", 71), (6, "hat", 69), (8, "clap", 110), (10, "hat", 73)]
    for style in ("triplets", "fast", "sixteenths", "eighths"):
        assert hi_hats.play(p, style, bar, kit, [(0, 12)]) == kit
        hits = hi_hats.play(p, style, bar, kit, [(1, 8.2)])
        assert max(t for t, *_ in hits) < bar.cut
        assert [n for n in hits if n[0]<8] == kit[:3]
        assert all(1 <= v <= 127 for _, _, v in hits)
    for mode, count in (("triplets", 3), ("fast", 4)):
        hits = hi_hats.play(p, mode, bar, kit, [(1, 8.2)])
        figure = [(t, v) for t, _, v in hits if t>=10]
        assert len(figure) == count and len(set(v for t,v in figure)) == count
    assert hi_hats.play(p, "fast", bar, [], []) == []


@pytest.mark.parametrize("idea,seed,count", [
    ("late night R&B with a singer and triplet hats pitched down", 6350, 3),
    ("slow R&B with a duet and descending hats", 6356, 4),
])
def test_requested_roll_finds_a_breath_when_both_replies_are_full(idea, seed, count):
    p = E.make_plan(idea, seed=seed, length="loop", swing=.08, flow="auto")
    score = E.arrange(p)[0]
    straight = E.arrange(hi_hats.change(p, "straight"))[0]
    assert band(score) == band(straight)
    assert score == E.arrange(hi_hats.change_pitch(p, "flat"))[0]
    assert score == E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0]
    vocal = score["counter"]
    shifts = hi_hats.roll_pitches(score["drums"], drums.swing_for(p), hi_hats.tuning(p))
    assert len(shifts) == count-1
    start = int(min(shifts)//2)*2
    assert all(t+d <= start or t >= start+2 for t,d,m,_ in vocal if vocal.roles[t,m] in ("lead","reply","cut"))
    assert [h for h in cymbals(score) if h[1] != "hat"] == [h for h in cymbals(straight) if h[1] != "hat"]
    quiet = E.set_rhythm(p,"fills","off")
    assert E.arrange(quiet) == E.arrange(hi_hats.change(quiet,"straight"))


def test_a_full_vocal_hook_never_forces_a_roll_or_overrides_the_drummer():
    p = take()
    chart = [(arrangement.Bar("Hook", 0, i, 4, False, False, 1., 16), set(), set()) for i in range(4)]
    kit = [[(0, "hat", 76), (6, "hat", 59), (12, "hat", 60)] for _ in chart]
    before = deepcopy(kit)
    hi_hats.vocal_pickups(p, "triplets", chart, kit, [[(0,16)]]*4)
    hi_hats.vocal_pickups(p, "written", chart, kit, [[(0,4)]]*4)
    hi_hats.vocal_pickups(E.set_rhythm(p, "fills", "less"), "fast", chart, kit, [[(0,4)]]*4)
    assert kit == before


def test_short_duet_breath_uses_one_swung_cell_before_the_rim():
    p = E.make_plan("slow R&B with a duet and descending hats", seed=6373,
                    length="loop", swing=.45, flow="auto")
    score = E.arrange(p)[0]
    sw = drums.swing_for(p)
    played = drums.swing_hits(score["drums"], sw)
    shifts = hi_hats.roll_pitches(score["drums"], sw, "down")
    pickup = [(t,n) for t,n,_ in played if t>=62 and n in ("hat","rim")]
    assert [n for t,n in pickup] == ["hat"]*4+["rim"]
    assert [shifts.get(t,0) for t,n in pickup] == [0,-2,-5,-9,0]
    assert min((b-a)*15/p["bpm"] for (a,_),(b,_) in pairwise(pickup)) >= .03
    sung, _, _ = E.performance.perform(p, "counter", score["counter"])
    assert max(t+d for t,d,_,_,role in sung if role in ("lead", "reply", "cut")) < pickup[0][0]


@pytest.mark.parametrize("style", ["fast", "triplets", "sixteenths", "off"])
def test_saved_hats_keep_exact_timing_in_the_step_editor_and_midi(style, tmp_path, monkeypatch):
    p = hi_hats.change(take(), style)
    path = tmp_path/"hats.sibbeat.json"
    E.save_plan_json(p, path)
    q = E.load_plan_json(path)
    score = E.arrange(p)[0]
    assert E.arrange(q)[0] == score
    pattern = E.pattern_for_editing(q)
    assert pattern["drum_events"] == score["drums"]
    grid = pattern["drum_grid_bars"]
    grid[0]["perc"][1].update(on=True, vel=108, div=2)
    written = E.apply_drum_grid_bars(q, grid)
    assert not hi_hats.available(written)
    assert cymbals(E.arrange(written)[0]) == cymbals(score)
    with patch("random.randrange", return_value=1736):
        for part in ("chords", "drums", "bass", "melody"):
            assert hi_hats.style(E.reroll(q, part)) == style
    original = E._track
    messages = []
    def record(name, events, program, **kwargs):
        if name == "drums":
            messages.extend(events)
        return original(name, events, program, **kwargs)
    monkeypatch.setattr(E, "_track", record)
    E.write_midi(q, tmp_path/"hats.mid")
    played = drums.swing_hits(score["drums"], drums.swing_for(q))
    expected = sorted((int(t*120), E.S.GM_DRUM_NOTE.get(n,38), v) for t,n,v in played)
    assert sorted((t, *msg[1:]) for t,_,msg in messages if msg[0]==0x99) == expected
    times = [t for t, n, _ in played if 22 <= t < 24 and n=="hat"]
    if style == "triplets":
        assert times == pytest.approx([22, 22+2/3, 22+4/3], abs=.0001)
    if style == "fast":
        assert times == pytest.approx([22, 22.585, 23.17, 23.585])


def test_sparse_balanced_and_double_time_have_different_pulses_without_a_beat_switch():
    p = take()
    def times(k):
        hits = cymbals(E.arrange(hi_hats.change(p, k))[0])
        return [t for t,*_ in hits]
    assert len(times("sparse")) < len(times("auto")) < len(times("eighths")) < len(times("sixteenths"))
    assert all(t % 2 == 0 for t in times("eighths"))
    assert all(t == round(t) for t in times("straight"))
    beats = [int(t//4) for t in times("sparse")]
    assert len(beats) == len(set(beats))
    assert not times("off")


def test_sparse_never_swings_a_detached_triplet_stroke_into_the_next_beat():
    p = take(swing=.45, bpm=219)
    bar = arrangement.Bar("Hook", 0, 2, 8, False, False, 1., 16)
    kit = [(12, "hat", 49), (12, "kick", 81), (14., "hat", 55),
           (14.6667, "hat", 28), (15.3333, "hat", 58)]
    assert hi_hats.play(p, "sparse", bar, kit, []) == [(12, "kick", 81), (14., "hat", 55)]


def test_hooks_only_keep_their_own_cells_when_the_drummer_changes():
    p = hi_hats.change(take(length="auto_song"), "off")
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[0]["hat"][3].update(on=True, vel=112, div=2)
    q = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    assert hi_hats.available(q)
    for mode in ("off", "triplets", "eighths", "sixteenths"):
        r = hi_hats.change(q, mode)
        score, _ = E.arrange(r)
        start = 0
        for role, n, _, parts in E.sections(r):
            end = start+16*n
            hits = [t-start for t,k,v in score["drums"] if k=="hat" and start+3<=t<start+4]
            if role=="Hook" and "drums" in parts:
                assert hits == [3, 3.5]
            elif mode=="off":
                assert not hits
            start = end


def test_unmarked_scores_references_clips_and_programmed_drums_are_left_alone():
    p = take()
    legacy = deepcopy(p)
    del legacy["design"]["hat_style"]
    assert hi_hats.style(legacy) == "written"
    assert E.arrange(legacy) == E.arrange(hi_hats.change(p, "written"))
    for q in (dict(p, reference={"bpm": 121}), dict(p, sketch={"bars": 8}),
              dict(p, instrument_clip={"bars": 2}), dict(p, edited_parts=["drums"]),
              dict(p, sounds=dict(p["sounds"], drums="kit:ref")),
              dict(p, density="original"), dict(p, rhythm=dict(p["rhythm"], groove_version=1)),
              E.make_plan("country music with fast banjo rolls", seed=123)):
        assert hi_hats.style(q) == "written"
        with pytest.raises(ValueError):
            hi_hats.change(q, "triplets")


@pytest.mark.parametrize("text,style,pitch", [
    ("fast descending hi-hat rolls", "fast", "down"),
    ("rising triplet hats", "triplets", "up"),
    ("triplet high hats pitched down", "triplets", "down"),
    ("hat rolls pitched up", "fast", "up"),
    ("hats that pitch down", "fast", "down"),
    ("no pitched hat rolls", "straight", "flat"),
    ("without fast descending hats", "straight", "flat"),
])
def test_roll_tuning_is_local_to_the_drummer(text, style, pitch):
    idea = "psychedelic trap instrumental"
    a, b = (E.make_plan(t, seed=231, length="loop8") for t in (idea, idea+" with "+text))
    assert hi_hats.style(b) == style and hi_hats.tuning(b) == pitch
    for key in ("style", "rap", "bpm", "energy", "progression", "sounds", "effect"):
        assert b[key] == a[key]
    plain = hi_hats.change(a, style)
    assert E.arrange(plain) == E.arrange(b)
    assert E.performance_changes(plain, b) == ({"drums"} if pitch != "flat" else set())


@pytest.mark.parametrize("pitch", ["up", "down"])
def test_tuning_follows_actual_swing_for_full_rolls_and_single_cells(pitch):
    sw = drums.swing_for(take(swing=.45))
    groups = [(2, 2, 3), (6, 2, 4), (12, 1, 3), (13, 1, 4)]
    events = [(0., "hat", 65), (1., "hat", 54), (3., "openhat", 74), (6., "kick", 112),
              (10., "hat", 72), (10.5, "hat", 57), (11., "hat", 71)]
    for start, width, count in groups:
        events.extend((start+j*width/count, "hat", 62) for j in range(count))
    actual = hi_hats.roll_pitches(events[::-1], sw, pitch)
    assert len(actual) == 10
    for start, width, count in groups:
        times = [start+j*width/count for j in range(count)]
        if (width, count) != (2, 3):
            times = [drums.apply_swing(t, sw) for t in times]
        contour = [actual.get(t, 0) for t in times]
        if pitch == "up":
            contour.reverse()
        assert contour == ([0, -3, -7] if count == 3 else [0, -2, -5, -9])
    assert not hi_hats.roll_pitches(events, sw, "flat")


@pytest.mark.parametrize("rate", [12000, 44100, 48000])
def test_tuned_closed_hat_preserves_pitch_curve_energy_and_stereo(rate):
    t = np.arange(rate//8)/rate
    x = np.sin(2*np.pi*3200*t)*np.sin(np.pi*t*8)**2
    x = np.column_stack((x, -.6*x)).astype("f")
    for semitones in (-2, -3, -5, -7, -9):
        y = sounds._pitch_hat(x, semitones)
        assert y.dtype == x.dtype and len(y) > len(x)
        assert np.argmax(abs(np.fft.rfft(y[:, 0], n=rate))) == pytest.approx(3200*2**(semitones/12), abs=1.)
        assert np.sum(y*y)/np.sum(x*x) == pytest.approx(1., abs=.008)
        np.testing.assert_allclose(y[:, 1], -.6*y[:, 0], atol=1e-6)


@pytest.mark.parametrize("kit", ["sib", "wideclap"])
def test_kit_audition_and_regional_render_use_the_same_tuned_strokes(kit):
    p = hi_hats.change_pitch(hi_hats.change(take(sounds={"drums":"kit:"+kit}), "triplets"), "up")
    sw, sr, step = drums.swing_for(p), 24000, 15/p["bpm"]
    events = [(0, "hat", 81), (3, "hat", 61), (19, "openhat", 69), (22, "kick", 110)]
    events.extend((22+2*j/3, "hat", 73) for j in range(3))
    grid = drums.events_to_grid_bars(events)
    options = E._drum_options(p)
    full = sounds.render_drums(kit, events, step, 64*step, sr, sw, **options)
    flat = sounds.render_drums(kit, events, step, 64*step, sr, sw, **dict(options, hat_pitch="flat"))
    for v in ("kick", "openhat"):
        np.testing.assert_array_equal(full[v], flat[v])
    assert not np.array_equal(full["hat"], flat["hat"])
    start = round(16*step*sr)
    excerpt = sounds.render_drums(kit, events, step, 16*step, sr, sw, window=(16, 32), **options)
    np.testing.assert_array_equal(excerpt["hat"], full["hat"][start:start+len(excerpt["hat"])])
    pad = E.audition_step(p, grid, 1, "hat", 6, sr, performed=events)
    onset = int(22*step*sr)
    end = int((22+4/3)*step*sr)
    np.testing.assert_array_equal(pad[:end-onset], full["hat"][onset:end]*.65)


def test_grid_and_rerolls_keep_tuning_and_suppressed_patterns_stay_flat(tmp_path):
    plan = hi_hats.change_pitch(hi_hats.change(take(), "fast"), "down")
    E.save_plan_json(plan, tmp_path/"rolled.sibbeat.json")
    p = E.load_plan_json(tmp_path/"rolled.sibbeat.json")
    assert hi_hats.tuning(p) == "down"
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[1]["perc"][1].update(on=True, vel=72)
    q = E.apply_drum_grid_bars(p, grid)
    assert not hi_hats.available(q) and hi_hats.tuning(q) == "down"
    assert cymbals(E.arrange(p)[0]) == cymbals(E.arrange(q)[0])
    with patch("random.randrange", return_value=9815):
        for part in ("bass", "chords", "drums", "melody"):
            assert hi_hats.tuning(E.reroll(p, part)) == "down"
    for suppressed in (hi_hats.change(p, "off"), hi_hats.change(p, "straight"),
                       dict(p, density="original"), dict(p, reference={"bpm": 131}),
                       dict(p, sounds=dict(p["sounds"], drums="kit:ref"))):
        assert hi_hats.tuning(suppressed) == "flat"
        with pytest.raises(ValueError):
            hi_hats.change_pitch(suppressed, "up")
    assert hi_hats.tuning(E.apply_drum_grid_bars(hi_hats.change(p, "straight"), grid)) == "flat"


def test_roll_tuning_is_key_specific_in_midi_and_resets_before_normal_hats(monkeypatch, tmp_path):
    p = hi_hats.change_pitch(hi_hats.change(take(), "fast"), "down")
    original = E._track
    messages = []

    def record(name, events, program, **kwargs):
        track = original(name, events, program, **kwargs)
        if name == "drums":
            messages.extend(events)
        return track

    monkeypatch.setattr(E, "_track", record)
    E.write_midi(p, tmp_path/"tuned.mid")
    shifts = hi_hats.roll_pitches(E.arrange(p)[0]["drums"], drums.swing_for(p), "down")
    expected = {int(t*120): n for t,n in shifts.items()}
    assert expected
    current = 0
    controls = {}
    observed = {}
    for t, _, msg in messages:
        status, key, value = msg
        assert status != 0xE9
        if status == 0xB9:
            controls[key] = value
            if key == 6:
                assert (controls[99], controls[98]) == (24, 42)
                current = value-64
        if status == 0x99 and key == 42 and current:
            observed[t] = current
    assert observed == expected and current == 0 and controls[98] == controls[99] == 127
    messages.clear()
    E.write_midi(hi_hats.change_pitch(p, "flat"), tmp_path/"normal.mid")
    assert not any(m[0] == 0xB9 for _,_,m in messages)
