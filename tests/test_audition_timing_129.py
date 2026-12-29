"""A four-bar preview should play the actual takes and timed effects of those bars."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    balance, compare, drums, engine as E, mixing, motion, refrain, session, singing, sounds, studio_depth,
)


@pytest.mark.parametrize("kit", ["country", "melodic_trap", "sib"])
def test_hat_rolls_and_recorded_hits_use_the_original_sample_clock(kit):
    sr, step = 12000, 15/133
    p = E.make_plan("atmospheric trap beat", seed=448, swing=.26)
    swing = drums.swing_for(p)
    events = [(i*16+s, key, v) for i in range(8) for s,key,v in (
        (0,"kick",101), (.02,"hat",88), (2,"hat",69), (4,"snare",89), (6.09,"hat",84),
        (8,"openhat",77), (10,"hat",74), (10+2/3,"hat",72), (10+4/3,"hat",64),
        (12.16,"snare",56), (14,"hat",92))]
    # The number of preceding hard and soft strokes is deliberately uneven.
    events.extend([(31.03,"hat",63), (51,"snare",94), (39,"kick",111)])
    whole = sounds.render_drums(kit, events, step, 128*step, sr, swing)
    cut = sounds.render_drums(kit, events, step, 64*step, sr, swing, window=(64,128))
    first = round(64*step*sr)
    for key in ("kick", "hat", "snare", "openhat"):
        np.testing.assert_array_equal(cut[key][sr:first], whole[key][first+sr:2*first])


@pytest.mark.parametrize("sound", ["live:grand", "live:felt", "live:upright", "synth:tapekeys",
                                   "synth:prism", "synth:drift", "synth:silk", "synth:halo", "synth:velvet"])
def test_previous_samples_only_advance_the_player_without_decoding(monkeypatch, sound):
    sr, step = 12000, 15/137
    pitch = 39 if sound == "live:upright" else 63
    attacks = [(s, 2.7, pitch, 91) for s in (0, 8, 15, 22, 33, 66, 75, 84, 98, 109, 116)]
    whole = sounds.render_notes(sound, attacks, step, 128*step, sr, expressive=True)
    calls = []
    sample = session._wave
    def wave(*args):
        calls.append(args[0])
        return sample(*args)
    monkeypatch.setattr(session, "_wave", wave)
    local = [(t-64, *row) for t,*row in attacks[5:]]
    cut = sounds.render_notes(sound, local, step, 64*step, sr, expressive=True,
                              history=attacks[:5], offset=64)
    if sound.startswith("live:"):
        assert len(calls) == len(local)
    first = round(64*step*sr)
    np.testing.assert_allclose(cut[:first], whole[first:2*first], atol=2e-6)


@pytest.mark.parametrize("sound", ["synth:808", "synth:prism", "live:grand", "live:upright"])
@pytest.mark.parametrize("early", [0., .065])
def test_first_attack_keeps_its_phase_across_a_rounded_or_anticipated_bar_line(sound, early):
    sr, step = 12000, 15/117
    start = round(64*step*sr)
    assert start > int(64*step*sr)
    key = 38 if sound in ("live:upright","synth:808") else 66
    full = sounds.render_notes(sound, [(64-early, 7., key, 80)], step, 128*step, sr)
    clip = sounds.render_notes(sound, [(-early, 7., key, 80)], step, 64*step, sr, offset=64)
    assert np.std(clip[:sr//4]) > .001
    np.testing.assert_array_equal(clip[:sr], full[start:start+sr])


def test_singer_reuses_the_earlier_vowel_for_a_chop_even_if_the_lead_is_muted():
    p = E.make_plan("psychedelic trap song with a sung refrain", seed=4327)
    assert singing.modern(p) and p["vocal_hook"]["version"] == 3
    sr, step = 12000, 15/146
    events = [(2., 4., 66, 90, "lead"), (9., 2.2, 67, 90, "lead"), (38., 3.4, 62, 93, "lead"),
              (47., 1., 62, 80, "cut"), (66., 1.5, 62, 79, "cut"), (68., 1.3, 62, 74, "cut"),
              (86., 4.8, 62, 96, "lead"), (92., 2.6, 65, 89, "lead")]
    for only in (None, "cut"):
        full = singing.render(p, events, step, 128*step, sr, only)
        clip = singing.render(p, events, step, 64*step, sr, only, window=(64,128))
        n = round(64*step*sr)
        assert np.std(clip[:sr]) > .001
        np.testing.assert_allclose(clip[:n], full[n:2*n], atol=2.e-6)


@pytest.mark.parametrize("text,seed,label,parts", [
    ("Travis Scott hard trap beat switch", 4733, "Final hook ending", ("melody",)),
    ("space trap beat switch with a guitar solo and a flute", 4735, "Hook ending", ("chords",)),
    ("atmospheric rap with vocal chops and an 8-bar pre-hook", 5550, "Pre-Hook ending", ("melody","counter")),
    ("hard trap beat switch with sung answers and a 4-bar pre-hook", 5553, "Pre-Hook", ("melody","counter")),
])
def test_auditions_keep_the_closing_figure_and_the_vocal_responses(text, seed, label, parts):
    p = E.make_plan(text, seed=seed, length="auto_song", flow="auto", humanize=.74, swing=.37)
    region = compare.passages(p)[label]
    start = region[0]
    sr = 12000
    whole, score = E.render_raw(p, sr, parts=parts)
    clip, excerpt = E.render_raw(p, sr, parts=parts, region=region)
    assert not E.score_changes(excerpt, E.arrangement.excerpt(score, [(start,64)]))
    # Exclude only the previous region's release and the incoming hook attack.
    offset = round(start*15/p["bpm"]*sr)
    end = round(64*15/p["bpm"]*sr)-sr//8
    for part in parts:
        heard = clip[part][sr:end]
        reference = whole[part][offset+sr:offset+end]
        assert np.std(heard) > 1.e-4
        np.testing.assert_allclose(heard, reference, atol=2.e-5, rtol=0)


@pytest.mark.parametrize("mode", ["gate", "tape", "tremolo", "rotate", *motion.CHORD_WINDOWS])
def test_odd_bar_excerpt_follows_the_song_and_section_phase(mode):
    p = E.make_plan("full hazy trap instrumental with chopped drift pad", bpm=120, seed=4318)
    p = motion.change(dict(p, custom_sections=[
        ["Intro", 2, .6, ["chords"]], ["Verse", 6, .8, E.PARTS], ["Hook", 9, 1., E.PARTS]]), mode)
    saved = deepcopy(p)
    region = compare.passages(p)["Hook ending"]
    view = compare.excerpt_plan(p, region)
    assert view["_audition"] == dict(section=2, start=208, local=5, next_hook=False)
    assert "_audition" not in E.serializable_plan(view)
    sr, step = 12000, 1500
    frame = region[0]*step
    age = np.arange(272*step)/sr
    x = (np.sin(1310.*age) * (.35+.26*np.cos(4*np.pi*age))).astype("f")
    audio = np.stack((x, x*.73), axis=1)
    full = motion.process(audio.copy(), sr, p, "chords")
    cut = motion.process(audio[frame:].copy(), sr, view, "chords")
    keep = slice(2*sr, -sr//4)
    assert not np.allclose(cut[keep], audio[frame:][keep])
    np.testing.assert_allclose(cut[keep], full[frame:][keep], atol=2.e-5)
    assert saved == p


@pytest.mark.parametrize("rate,bpm", [(12000, 79), (24000, 137.25), (44100, 149)])
def test_tape_chops_round_each_cut_on_the_absolute_clock(rate, bpm):
    p = E.make_plan("after hours R&B with chopped chords", bpm=bpm, seed=4350, swing=.17,
                    custom_sections=[["Intro", 3, .63, ["chords"]], ["Hook", 8, 1., E.PARTS]])
    assert p["effect"]["mode"] == "slices"
    region = compare.passages(p)["Hook ending"]
    excerpt = compare.excerpt_plan(p, region)
    step = 15./bpm
    start = round(region[0]*step*rate)
    y = np.random.default_rng(75).normal(0., .07, (round(11*16*step*rate), 2)).astype("f")
    score = {"chords": [(i*16+.03, 9., 56, 76) for i in range(11)]}
    local = {"chords": [(i*16+.03, 9., 56, 76) for i in range(4)]}
    for phase in range(4):
        fx = dict(p["effect"], phase=phase)
        whole = motion.process(y, rate, dict(p, effect=fx), "chords", score=score)
        cut = motion.process(y[start:], rate, dict(excerpt, effect=fx), "chords", score=local)
        assert not np.array_equal(cut, y[start:])
        np.testing.assert_array_equal(cut, whole[start:])


def test_hook_drop_only_follows_the_actual_last_bar_of_a_section():
    p = E.make_plan("full late night rap song", seed=714)
    p = dict(p, custom_sections=[["Intro", 2, .68, ["chords"]], ["Verse", 8, .76, E.PARTS],
                                 ["Hook", 4, 1., E.PARTS]],
             transitions=dict(p["transitions"], hook_drop_beats=1.5))
    first, section = compare.passages(p)["Verse"]
    for start, end in [(first,64), (first+64,58)]:
        view = compare.excerpt_plan(p, (start, section))
        assert studio_depth.windows(view, E.sections(view), "melody")[-1] == (0,end)
    with pytest.raises(ValueError, match="inside one section"):
        compare.excerpt_plan(p, (first+80, section))


@pytest.mark.parametrize("text,route", [("after hours R&B instrumental", "night"),
                                        ("hard trap with a beat switch", "switch")])
def test_lift_loop_melody_uses_the_hook_tone_for_both_halves(text, route):
    p = E.make_plan(text, seed=714, bpm=120, length="loop8")
    assert p["direction"] == route and p["design"]["loop_edges"] == 1
    sr = 12000
    raw = np.random.default_rng(80).normal(0, .08, (sr*8, 2)).astype("f")
    hook = dict(p, custom_sections=[["Hook", 4, 1., E.PARTS]])
    expected = mixing._section_color(raw.copy(), sr, hook, "melody")
    both = np.tile(raw, (2,1))
    for section in ("Loop A", "Loop B"):
        region = compare.passages(p)[section]
        view = compare.excerpt_plan(p, region)
        np.testing.assert_array_equal(mixing._section_color(raw.copy(), sr, view, "melody"), expected)
    np.testing.assert_array_equal(mixing._section_color(both.copy(), sr, p, "melody"), np.tile(expected,(2,1)))
    earlier = dict(p, design=dict(p["design"], loop_edges=0))
    assert not np.array_equal(mixing._section_color(both.copy(), sr, earlier, "melody")[:len(raw)], expected)


def test_keys_free_pickup_uses_the_previous_local_section_but_the_actual_song_filter():
    p = E.make_plan("hard trap with a beat switch", seed=714, bpm=120)
    assert studio_depth.active(p)
    form = [["Intro", 1, .7, []], ["Hook", 1, 1., ["melody"]]]
    early = dict(p, custom_sections=form)
    late = dict(early, _audition={"section": 4, "start": 192})
    sr = 24000
    dry = np.zeros((4*sr, 2), np.float32)
    dry[2*sr:] = np.random.default_rng(81).normal(0,.1,(2*sr,2))
    a, b = (mixing._section_color(dry.copy(), sr, q, "melody") for q in (early, late))
    assert np.std(b[2*sr:]) > np.std(a[2*sr:]) and np.max(abs(b[:2*sr])) > .01


def test_mute_only_opens_space_for_the_layers_that_are_really_silent():
    p = E.make_plan("full psychedelic trap with a sung refrain", seed=4327, bpm=120)
    assert studio_depth.active(p)
    notes = singing.Score()
    notes.extend([(2., 4., 62, 96), (12., 3., 68, 81), (22., 3., 60, 75)])
    notes.roles = {(2.,62): "lead", (12.,68): "high", (22.,60): "cut"}
    events = {"melody": [], "counter": notes}
    sr, step = 12000, 1500
    mute = refrain.toggle(p, "lead", False)
    silent = refrain.toggle(refrain.toggle(mute, "harmony", False), "cut", False)
    cache = dict.fromkeys(E.PARTS, object())
    score = E.arrange(p)[0]
    assert set(E.reusable_units(p, mute, score, score, [], cache)) <= {"drums", "bass"}
    assert refrain.audible(mute, notes) == notes[1:]
    for part in ("melody", "chords"):
        def print_track(plan):
            mix = np.ones((sr*4,2), np.float32)
            balance.make_room(mix, sr, plan, part, events, step/sr)
            return mix
        before, after = print_track(p), print_track(mute)
        assert before[4*step,0] < .9 and after[4*step,0] == 1.
        for pos in (13*step, 23*step):
            assert before[pos,0] == after[pos,0] < 1.
        np.testing.assert_array_equal(print_track(silent), 1.)


def test_changing_feel_also_replays_a_live_musician_sharing_a_synth_track():
    p = E.make_plan("moody rap with Prism Pluck, Tape Keys, flute and a sung hook", seed=641,
                    flow="float")
    assert p["sounds"]["melody"] == "synth:prism"
    assert p["vocal_hook"]["sound"] == "live:flute" and E.songcraft.active(p, "trade_leads")
    q = dict(p, player_feel="driving")
    assert "melody" in E.performance_changes(p, q)
    a = E.arrange(p)[0]
    cached = E.reusable_units(p,q,a,a,["counter"],dict.fromkeys(E.PARTS, object()))
    assert "melody" not in cached and "bass" in cached


def test_four_bars_of_guest_alone_use_the_same_fader_as_the_full_exchange(monkeypatch):
    p = E.make_plan("Full late-night rap with glass, Tape Keys, flute, a deep 808 and a sung hook",
                    style="melodic_trap", mood="dark", bpm=132, root=0, scale="minor",
                    flow="float", seed=4341, chord_rhythm="broken", humanize=.32, swing=.11)
    sr = 12000
    region = compare.passages(p)["Verse"]
    start = region[0]
    players = E.performance.players(p, "melody", E.arrange(p)[0]["melody"])
    assert len(players) == 2
    assert [any(start <= t < start+64 for t,*_ in notes) for _,notes,*_ in players] == [False, True]
    calls = []
    render = sounds.render_notes
    def capture(sound, notes, step, seconds, *args, **kwargs):
        if step == 1.:
            calls.append((sound, len(notes)))
        return render(sound, notes, step, seconds, *args, **kwargs)
    monkeypatch.setattr(sounds, "render_notes", capture)
    E.production_mix._player_level.cache_clear()
    whole, _ = E.render_raw(p, sr, parts=["melody"])
    clip, _ = E.render_raw(p, sr, parts=["melody"], region=region)
    assert calls == [("live:glass", 12), ("live:flute", 12)]
    frame = round(start*15*sr/p["bpm"])
    keep = round(64*15*sr/p["bpm"])-sr//4
    solo = clip["melody"][sr:keep]
    assert np.std(solo) > .001
    np.testing.assert_allclose(solo, whole["melody"][frame+sr:frame+keep], atol=2.e-5)
