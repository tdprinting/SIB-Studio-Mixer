"""Cross-part behavior of the automatic rhythm section, hooks and chord colors."""
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    arrangement, backbeat, bass_register, chord_palette, engine as E, guitar, melodic_period,
    pedal_steel, performance, producer, recorded_tone, session, song_bed, song_lead, song_pocket, workstation,
)
from test_groove_120 import midi_tracks


def _plan(**options):
    return workstation.compose(False, **{
        "style": "trap", "length": "auto_song", "beat_vocals": False, "environment": "off",
        "density": "balanced", "palette": "session", "seed": 570618, **options,
    })[0]


@pytest.mark.parametrize("request_color,played", [
    ("add9", "triad"), ("sus2", "triad"), ("9th", "7th"), ("6/9", "6th"), ("7th", "7th"),
])
def test_diatonic_extension_depends_on_the_chord_and_mode(request_color, played):
    f = chord_palette.available_color
    assert f("trap", "minor", 4, request_color) == played  # E-F in A minor
    assert f("trap", "major", 2, request_color) == played  # E-F in C major
    assert f("trap", "major", 4, request_color) == request_color
    assert f("trap", "minor", 0, request_color) == request_color


def test_explicit_tonic_and_chord_colors_stay_written():
    colors = ["7th", "add9", "9th", "sus2"]
    p = E.make_plan(style="trap", idea="low 808", focused=True, seed=5306, root=9, scale="minor",
                    progression=[0, 5, 4, 4], chord_qualities=colors)
    assert p["design"]["voice_leading"] == 1
    assert p["root"] == 9
    assert p["chord_qualities"] == colors


def test_held_inner_voice_waits_for_the_lead_and_keeps_its_string():
    chart = [(SimpleNamespace(cut=16), set(), set())]
    notes = [(0, 12, 48, 66), (0, 12, 52, 64)]
    fingers = {(0, 52): 3}
    song_bed._answer_after_lead(notes, fingers, chart, [[(0., 4., 65)]], 0., compound=True)
    assert notes[0] == (0, 12, 48, 66)
    assert notes[1][0] == 4 and notes[1][2] == 52 and fingers == {(4, 52): 3}
    for duration, expected in ((1., 12.), (3., 3.88)):
        notes = [(0, 12, 52, 64)]
        song_bed._answer_after_lead(notes, {}, chart, [[(4., 4.+duration, 65)]], 0., compound=True)
        assert notes[0][1] == pytest.approx(expected)


def test_reply_walks_from_the_call_into_the_next_chord():
    plan = {"melody": [(0, 5., 60, 90), (16, 5., 65, 90)]}
    reply = [(3, 1., 75, 81), (10, 2., 79, 79), (14, 1., 84, 78)]
    notes = melodic_period.interlock_answers(plan, reply, [{0, 4, 7}, {0, 5, 9}],
                                               {0, 2, 4, 5, 7, 9, 11}, 58, 84, True)
    assert [t for t, *_ in notes] == [10, 14]
    assert all(n[2] % 12 in (0, 4, 7) for n in notes)
    assert abs(notes[0][2]-60) <= 7 and abs(notes[-1][2]-65) <= 5
    assert not melodic_period.interlock_answers(plan, reply[:1], [{0, 4, 7}], set(), 58, 84, True)


def _bars(*pitches):
    return [(SimpleNamespace(i=i % 4, root_pc=m % 12, cut=16), set(), set())
            for i, m in enumerate(pitches)]


def _bass(**options):
    return {"design": {"voice_leading": 1}, "style": "trap", "scale": "minor", "root": 7,
            "density": "balanced", **options}


def test_bass_can_invert_a_fifth_without_moving_its_next_pickup():
    line = [(0, 6, 36, 100, None), (16, 6, 39, 95, None),
            (32, 6, 29, 98, None), (42, 3, 36, 77, None), (48, 6, 31, 93, None)]
    chart = _bars(36, 39, 29, 31)
    result = bass_register.place(_bass(), line, chart, ())
    assert [n[2] for n in result] == [36, 39, 41, 36, 31]
    assert [n[:2]+n[3:] for n in result] == [n[:2]+n[3:] for n in line]
    for opt in ({"edited_parts": ["bass"]}, {"sketch": {"follow": 1}},
                {"design": {}}, {"design": {"voice_leading": 1, "slide_request": 1}},
                {"design": {"voice_leading": 1, "low_808": 1}}):
        assert bass_register.place(_bass(**opt), line, chart, ()) == line


def test_a_cut_bridge_still_targets_the_next_chorus_in_a_short_preview():
    line = [(0, 6, 40, 85, None), (16, 5, 31, 94, None), (22, 2, 40, 78, None),
            (32, 5, 30, 88, None), (48, 6, 30, 84, None), (59, 2, 33, 64, None),
            (64, 5, 35, 100, None)]
    chart = _bars(40, 31, 30, 30, 35)
    chart[3][0].cut = 14
    p = _bass(root=11)
    dest = [5, 4, 4, 0, 5]
    full = bass_register.place(p, line, chart, dest)
    prefix = bass_register.place(p, line[:-1], chart[:-1], dest[:-1])
    assert prefix == full[:-1]
    assert full[-1][2]-full[-2][2] == 2


def test_kick_and_bass_catch_a_repeated_hook_cue_once():
    melody = [(0, 2, 60, 90), (6, 2, 62, 90), (10, 1, 60, 90), (38, 3, 64, 79)]
    cues = song_pocket.cues({**_bass(), "melody": melody, "loop_bars": 4})
    assert cues == [[6], [], [6], []]
    feet = [(0, "kick", 100), (5, "kick", 84), (11, "kick", 97)]
    bass = [(0, 4, 36, 95, None), (5, 6, 36, 88, None), (11, 3, 43, 76, None)]
    kicks, low = song_pocket._catch(feet, bass, cues[0], [(8, "snare", 100)], .32)
    assert [t for t, *_ in kicks] == [t for t, *_ in low] == [0, 6, 11]
    assert 0 < low[1][1] < 5 and low[0] == bass[0] and low[-1] == bass[-1]
    assert song_pocket._catch(feet, bass, [6], [(6, "clap", 87)], 0.) == (feet, bass)
    pulse = [(t, "kick", 90) for t in (0, 4, 8, 12)]
    assert song_pocket._catch(pulse, [], [6], [], 0.)[0] == pulse
    pickup = bass[:2]+[(6, .35, 37, 71, None)]+bass[2:]
    assert song_pocket._catch(feet, pickup, [6], [], 0.) == (feet, pickup)


def test_hat_lift_uses_a_real_closing_hit_and_protects_rolls():
    p = {"rhythm": {"seed": 31}, "bpm": 94}
    bar = SimpleNamespace(i=1, role="Hook")
    hats = [(t, "hat", 66) for t in (0, 2, 4, 6, 8)]
    result = song_pocket._pedal(p, bar, hats.copy(), [], [], 0.)
    assert result[3][1] == "openhat" and result[4] == hats[4]
    assert [t for t, *_ in result] == [t for t, *_ in hats]
    roll = [(6.66, "hat", 58)]
    assert song_pocket._pedal(p, bar, hats.copy(), [], roll, 0.) == hats
    assert song_pocket._answer_hats(hats.copy(), [6], [], roll) == hats


def test_backbeat_keeps_the_snare_when_the_clap_pad_is_a_stick():
    dry = _plan(sounds={"drums": "kit:dryroom"})
    assert "auto_hands" not in dry["design"]
    bar = SimpleNamespace(role="Hook", i=0, cut=16)
    kit = [(0, "kick", 95), (8, "snare", 90), (14, "snare", 38)]
    assert backbeat.orchestrate(dry, bar, kit) == kit
    p = _plan(sounds={"drums": "kit:trap"})
    p["rhythm"]["seed"] = 19
    assert backbeat.orchestrate(p, bar, kit) == [kit[0], (8, "clap", 90), kit[2]]
    p["design"]["backbeat"] = "snare"
    assert backbeat.orchestrate(p, bar, kit) == kit


def _steel():
    return _plan(style="country", idea="90s country neon moon slow two-step", seed=1992)


def test_e9_string_follows_each_arranged_chord_even_in_a_cut_preview():
    plan = _steel()
    capture = []
    score, _ = E.arrange(plan, capture_kit=capture.append)
    chart = capture[0].chart
    line = score["melody"]
    rows = performance.perform(plan, "melody", line)[0]
    audible = 0
    for (t, _, m, _), (_, _, _, _, touch) in zip(line, rows, strict=True):
        if touch.partner:
            assert touch.partner % 12 in chart[int(t//16)][1]
            assert touch.partner % 12 in line.steel_chords[t, m]
            assert m-touch.partner in (3, 4, 5, 7, 8, 9)
            assert m+touch.start-touch.partner > 1
            audible += 1
    assert audible > 3
    a = int(line[0][0]//16)*16
    clip = arrangement.excerpt(score, [(a, 48)])["melody"]
    assert clip.steel_chords
    assert all(clip.steel_chords[t, m] == line.steel_chords[a+t, m] for t, _, m, _ in clip)
    main, other = performance._divide(plan, line)
    assert {**main.steel_chords, **other.steel_chords} == line.steel_chords
    replacement = guitar.Notes()
    replacement.extend(line)
    replacement.steel_chords.update(line.steel_chords)
    replacement.steel_chords.pop(next(iter(line.steel_chords)))
    assert E.score_changes(score, dict(score, melody=replacement)) == {"melody"}


def test_e9_second_pitch_exports_on_its_own_wheel_and_legacy_stays_single(tmp_path):
    plan = _steel()
    score, _ = E.arrange(plan)
    notes, swing, _ = performance.perform(plan, "melody", score["melody"])
    harmony = pedal_steel.partner_notes(notes, plan["bpm"])
    assert harmony and not swing
    assert all(not pick.speed and pick.mode == "steel" for *_, pick in harmony)
    assert all(abs(t-onset-.012*plan["bpm"]/15) < 1e-6 and abs(t+d-onset-length) < 1e-6
               for (t, d, *_), (onset, length, *_) in zip(harmony, (n for n in notes if n[4].partner), strict=True))

    def events(expected):
        path = tmp_path/"steel.mid"
        E.write_midi(plan, path)
        return [(t, cmd, data) for _, track in midi_tracks(path, expected=expected) for t, cmd, data in track]

    heard = events(7)
    assert [data[0] for _, cmd, data in heard if cmd == 0x96] == [n[2] for n in harmony]
    assert any(cmd == 0xE2 for _, cmd, _ in heard)
    # The lower string may have vibrato but cannot follow the two-semitone pedal.
    assert all(abs(data[0]+128*data[1]-8192) < 25 for _, cmd, data in heard if cmd == 0xE6)
    del plan["design"]["voice_leading"]
    assert all(cmd != 0x96 for _, cmd, _ in events(6))


def test_high_steel_fourth_is_rearticulated_without_removing_requested_slides():
    p = _steel()
    p["design"].pop("nashville_90s", None)
    p["design"].pop("nashville_strum", None)
    p["guitar"].update(feature=False, slides=True, bends=False)
    sample = [(0, 4., 70, 90), (4, 6., 75, 90)]

    def touch():
        return pedal_steel.perform(p, "melody", sample, (0., 1., 1.), .1)[0][-1][4]

    assert touch().mode == "steel"
    p["guitar"]["feature"] = True
    assert touch().mode == "gliss"


def test_soft_bass_preparation_retains_a_quiet_attack_at_both_sample_rates():
    for sr in (24000, 44100):
        wave = np.zeros((sr//3, 2), np.float32)
        wave[round(sr*.041):] = .3
        cut, gain, support = recorded_tone.prepare(wave, sr, "softbass")
        assert .009 < .041-cut/sr < .017
        assert gain == support == 1.
        assert not recorded_tone.prepare(wave[::-1].copy(), sr, "softbass")[0]
    p = _bass(sounds={"bass": "live:softbass"})
    assert recorded_tone.alignment(p, "bass") == recorded_tone.SOFT_BASS
    assert not recorded_tone.alignment(dict(p, edited_parts=["bass"]), "bass")
    assert not recorded_tone.alignment(dict(p, design={}), "bass")


def test_weak_step_connects_across_the_bar_unless_the_section_drops_its_resolution():
    source = [(20, 6., 64, 81), (26, 3., 60, 78), (32, 4., 60, 88)]
    keys = {i: n for i, n in enumerate((60, 62, 64, 65))}
    chords = [{0, 4, 7}]*3
    # Keep a lift into the third bar and use one existing note.
    heard = melodic_period.lead_in(source.copy(), keys, chords, 19, 110)
    assert len(heard) == len(source)
    t, d, m, v = heard[1]
    assert t == 30 and m == 62 and d < 2 and v < 78
    plan = _bass(sounds={"melody": "live:grand"}, design={"period": 1, "voice_leading": 1})
    chart = [(SimpleNamespace(role="Verse"), keys, set()) for keys in chords]
    whole = heard.copy()
    song_lead.resolve_pickups(plan, whole, chart)
    assert whole == heard
    cut = heard[:2]
    song_lead.resolve_pickups(plan, cut, chart)
    assert cut[-1][2] % 12 in chords[1]
    written = heard[:2]
    song_lead.resolve_pickups(dict(plan, edited_parts=["melody"]), written, chart)
    assert written == heard[:2]


def test_selector_prefers_one_shared_offbeat_without_rewarding_a_busier_kit():
    melody = [(0, 3., 64, 88), (6, 1.8, 67, 77), (22, 2., 67, 81)]
    heard = {"melody": [(t, t+d, m, v) for t, d, m, v in melody], "counter": []}
    bass = [(0, 8, 36, 89, None), (16, 8, 38, 85, None)]

    def fit(hits, low=bass, lean=False, **opts):
        return producer._phrase_fit({"bpm": 108, "style": "trap", **opts}, heard, melody,
                                    [(t, 80) for t in hits], low, lean=lean)

    assert fit([0, 6, 16]) > fit([0, 4, 16])
    assert fit([0, 6, 16]) == fit([0, 6, 10, 16, 22, 25])
    assert fit([0, 6], lean=True) == fit([0, 4], lean=True)
    shuffle = {"style": "country", "playing": {"country": "shuffle"}}
    assert fit([0, 6], **shuffle) == fit([0, 4], **shuffle)
    for landing in (26, 47):
        assert fit([0], low=[bass[0], (16, 8, landing, 90, None)]) < fit([0])
    assert fit([0], low=[bass[0], (16, 8, 48, 90, None)]) == fit([0])
    assert fit([0], low=[(0, 8, 36, 90, 46), (16, 8, 46, 90, None)]) == fit([0])


def test_automatic_bass_register_keeps_both_landing_and_direction_of_a_bend():
    line = [(0, 5, 40, 88, None), (16, 6, 29, 87, None), (26, 3, 41, 75, 29),
            (32, 6, 36, 84, None)]
    result = bass_register.place(_bass(), line, _bars(40, 29, 36), ())
    assert result[2][2]-result[2][4] == 12 and result[3][2]-result[2][4] == 7


def test_grand_piano_damper_distinguishes_a_close_attack_from_a_held_chord():
    hit = (0., 60, 80, .36, None)
    tail, sr = 580, 1000
    release = session._piano_release
    assert release([hit, (.38, 61, 68, .2, None)], 0, tail, sr) == 63
    assert release([hit, (.38, 62, 68, .2, None)], 0, tail, sr) == 103
    assert release([hit, (.38, 67, 68, .2, None)], 0, tail, sr) == tail
    assert release([hit, (.018, 62, 68, .2, None)], 0, tail, sr) == tail
    assert release([hit, (.26, 61, 68, .2, None)], 0, tail, sr) == tail


def test_piano_stereo_correction_preserves_energy_and_centered_recordings():
    sr = 24000
    age = np.arange(round(.4*sr))/sr
    mid = .1*np.sin(2*np.pi*220*age)
    side = .174*np.sin(2*np.pi*440*age)
    pair = np.column_stack((mid+side, mid-side))
    center, width = recorded_tone.piano_image(pair, sr)
    assert 1.4 < center < 1.6 and .6 < width < 1.
    fixed = width*pair+(center-width)*mid[:, None]
    assert np.mean(fixed**2) == pytest.approx(np.mean(pair**2))
    assert recorded_tone.piano_image(np.column_stack((mid, mid)), sr) == (1., 1.)
    assert recorded_tone.piano_image(np.column_stack((mid, -mid)), sr) == (1., 1.)


@pytest.mark.parametrize("sr", [24000, 44100])
def test_recorded_hammer_softens_into_the_same_body_without_touching_the_cache(sr):
    n = round(sr*.5)
    age = np.arange(n)/sr
    wave = np.sin(2*np.pi*4200*age).astype(np.float32)
    source = np.column_stack((wave, wave))
    source.setflags(write=False)
    take = session._piano_touch(source, sr, 64, 72, hammer=True)
    assert np.std(take[:round(.02*sr)]) > np.std(take[-round(.02*sr):])*1.2
    assert np.all(np.isfinite(take)) and np.array_equal(source[:, 0], wave)


def test_rendered_grand_keeps_a_single_note_audible_in_mono():
    sr = 24000
    events = [(0, 58, 75, .35, None)]
    plan = _bass(sounds={"melody": "live:grand"})
    mode = recorded_tone.alignment(plan, "melody")
    assert mode == recorded_tone.PIANO_HAND
    assert not recorded_tone.alignment(dict(plan, edited_parts=["melody"]), "melody")

    def levels(setting):
        y = session.play("grand", events, sr, sr, expressive=True, natural=True, focused=True, align=setting)
        return np.std(y[:9600]), np.std(y[:9600].mean(axis=1))

    original, mono = levels(0)
    stereo, centered = levels(mode)
    assert .94 < stereo/original < 1.06 and centered/mono > 1.35


def test_picked_lead_releases_depend_on_the_reach_and_the_next_stroke():
    picked = guitar.Touch(-1, picked_lead=True)

    def limits(note, *, d=.3, next_touch=picked, third=.6):
        return guitar._picked_release([(0, 64, 68, d, picked), (.3, note, 68, .4, next_touch),
                                       (third, 65, 68, .4, picked)], 0, 1000)

    assert limits(64) == (295, 54)
    assert limits(65) == (300, 41)
    assert limits(70) == (300, 41)
    assert limits(69) == (382, 125)
    assert 300 < limits(69, third=.4)[0] < 350
    assert limits(69, d=.16) is None
    assert limits(67, next_touch=guitar.Touch(-1, mode="slide")) is None
    assert limits(67, next_touch=guitar.Touch(-1, mode="legato")) is None


@pytest.mark.parametrize("sr", [24000, 44100])
def test_picked_lead_breathes_without_a_new_note_or_a_mutated_recording(sr):
    source = np.ones((sr, 1), np.float32)*.1
    silent = np.zeros_like(source)
    touch = guitar.Touch(-1, balanced=True, expressive=True, picked_lead=True,
                         release=.34, pick_pressure=.6)

    def play(note):
        # The silent second stroke isolates the decay of the first one.
        takes = iter(("first", "silent"))
        return guitar.play("clean", [(0, 64, 95, .3, touch), (.3, note, 75, .4, touch)],
                           sr, sr, {"clean": {64: {}, 69: {}}},
                           lambda *a: next(takes), lambda file, *_: source if file == "first" else silent)

    crossing, repeated = play(69), play(64)
    assert np.max(abs(crossing[round(.32*sr):round(.34*sr)])) > 1e-3
    assert not crossing[round(.39*sr):].any()
    assert not repeated[round(.3*sr):].any()
    assert crossing[round(.025*sr), 0] > 1.15*crossing[round(.22*sr), 0]
    assert np.all(source == np.float32(.1))


def test_automatic_electric_guitar_only_adds_the_pick_to_new_leads():
    p = _plan(style="melodic_trap", idea="clean electric guitar, nylon guitar backing, 808",
              bpm=144, humanize=.45, seed=570445)
    assert p["sounds"]["melody"] == "live:clean"
    p["design"]["period"] = 1
    ev, _ = E.arrange(p)

    def strokes(plan):
        return [touch for _, _, notes, _, _ in performance.players(plan, "melody", ev["melody"])
                for *_, touch in notes if isinstance(touch, guitar.Touch) and touch.picked_lead]

    fresh = strokes(p)
    assert fresh and all(t.mode == "plain" and t.string == -1 for t in fresh)
    assert not strokes(dict(p, design=dict(p["design"], voice_leading=0)))
    assert not strokes(dict(p, edited_parts=["melody"]))
