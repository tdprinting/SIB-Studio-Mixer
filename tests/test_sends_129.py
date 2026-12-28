"""Independent effect returns, their impact on the printed sound and on saved takes."""
from copy import deepcopy
from unittest.mock import patch

import numpy as np
import pytest

from sib_studio.core import dsp
from sib_studio.core.beatgen import engine as E, flow, mixing, motion, producer, sends, singing, studio_depth, texture


@pytest.mark.parametrize("text,expected", [
    ("dry lead vocals and a close room", {"room": "close", "dry": ["counter"]}),
    ("dry lead guitar", {"dry": ["melody"]}),
    ("keep the chords and melody dry", {"dry": ["chords", "melody"]}),
    ("wide hall, no reverb on the singer", {"room": "hall", "no_room": ["counter"]}),
    ("no reverb or echo on drums and the melody", {"no_room": ["drums", "melody"], "no_echo": ["drums", "melody"]}),
    ("no echo, reverse pickups or reverb", {"echo": False, "reverse": False, "room": "off"}),
    ("without half speed, no reverse keys", {"octave": False, "reverse": False}),
    ("no effects on drums", {"dry": ["drums"]}),
    ("no drum reverb, no lead guitar delay", {"no_room": ["drums"], "no_echo": ["melody"]}),
    ("echo off, reverb turned off", {"echo": False, "room": "off"}),
    ("no extra effects", {}),
    ("no shimmer reverb, no echo on the singer", {"no_echo": ["counter"]}),
    ("dry mix", {"dry": sorted(sends.PARTS)}),
    ("without any effects", {"dry": sorted(sends.PARTS)}),
    ("room for vocals, reverse chords and delayed entrance", {}),
])
def test_global_and_individual_returns(text, expected):
    assert sends.configure(text) == expected


def test_name_the_dry_player_without_spending_another_seat():
    text = "psychedelic trap, keep the harp dry, halo pad on chords and a vocal hook, no echo on halo pad"
    plan = E.make_plan(text, seed=4311)
    assert plan["sounds"]["melody"] == "live:harp" and plan["sounds"]["chords"] == "synth:halo"
    assert sends.controls(plan)["dry"] == ["melody"]
    assert sends.controls(plan)["no_echo"] == ["chords"]
    assert sends.route(plan, "counter").echo
    assert not sends.route(plan, "chords").echo
    for new in (plan, producer.change_instruments(plan, "session")):
        assert sends.controls(new) == sends.controls(plan)


def test_removing_vocal_or_drum_effects_keeps_the_actual_players():
    text = "hard trap with vocal chops, no vocal reverb or echo, no drum reverb"
    p = E.make_plan(text, seed=4311, flow="auto", length="loop")
    assert p["vocal_hook"]["mode"] == "chop"
    assert E.arrange(p)[0]["drums"]
    assert not sends.route(p, "counter").level and not sends.route(p, "counter").echo
    assert not sends.route(p, "drums").level and sends.route(p, "drums").echo
    assert sends.route(p, "melody").level
    assert not E.voices.active(E.make_plan("trap instrumental, no vocal reverb", seed=4311))
    assert E.voices.active(E.make_plan("trap song with dry vocals", seed=4311))


@pytest.mark.parametrize("feel", flow.MODES)
def test_raw_syllable_throws_follow_the_return_switches_and_dry_layer_exports(tmp_path, feel):
    p = E.make_plan("melodic trap with a sung hook", seed=4314, bpm=142, flow=feel, length="loop8")
    q = sends.change(p, dry=["counter"])
    assert singing.throw_slots(p) and not singing.throw_slots(q)
    assert E.performance_changes(p, q) == {"counter"}
    muted = singing.refrain.toggle(p, "lead", False)
    assert not singing.throw_slots(muted)
    assert not E.performance_changes(muted, sends.change(muted, dry=["counter"]))
    assert not E.performance_changes(p, sends.change(p, no_room=["counter"]))
    assert bool(singing.throw_slots(sends.change(p, octave=False))) == (feel == "swing")
    assert all(flow.throw_kind(feel, i) == "reverse" for i in singing.throw_slots(sends.change(p, echo=False)))
    assert all(flow.throw_kind(feel, i) == "echo" for i in singing.throw_slots(sends.change(p, reverse=False)))
    actual = E.render_raw(p, 12000, parts=["counter"])[0]["counter"]
    with patch.object(flow, "throw", side_effect=AssertionError):
        dry = E.render_raw(q, 12000, parts=["counter"])[0]["counter"]
        assert E.export_vocal_layers(p, 12000, tmp_path, feel)
    assert np.std(actual-dry) > 1e-6


def test_room_presets_and_independent_source_preserve_shimmer_and_midi(tmp_path):
    p = E.make_plan("psychedelic trap song, shimmer reverb, no reverb on the vocals", seed=4311)
    assert E.voices.active(p) and sends.controls(p)["duck"]
    assert not sends.route(p, "counter").level and sends.route(p, "chords").level
    assert p["effect"]["mode"] == motion.effective(p) == "shimmer"
    frozen = deepcopy(p)
    q = sends.change(p, dry=["chords", "chords"], room="hall", echo=False)
    assert motion.effective(q) == "off"
    assert q["effect"] == p["effect"]
    assert motion.effective(sends.change(q, dry=[])) == "shimmer"
    assert motion.effective(sends.change(p, octave=False)) == "off"
    assert motion.effective(sends.change(p, room="off")) == "off"
    assert E.arrange(q) == E.arrange(p)
    E.write_midi(p, tmp_path/"before.mid")
    E.write_midi(q, tmp_path/"after.mid")
    assert (tmp_path/"before.mid").read_bytes() == (tmp_path/"after.mid").read_bytes()
    recall = E.deserialize_plan(E.serializable_plan(q))
    for take in (recall, E._reroll(recall, "bass", None, 4324), producer.change_instruments(q, "session")):
        assert sends.controls(take) == {"duck": True, "dry": ["chords"], "no_room": ["counter"],
                                        "room": "hall", "echo": False}
        assert motion.effective(take) == "off"
    assert p == frozen


@pytest.mark.parametrize("invalid", [
    {"room": "garage"}, {"room": []}, {"dry": "lead"}, {"echo": 1}, {"dry": ["bass"]},
    {"no_echo": None}, {"no_room": ["fx"]}, {"delay": True},
])
def test_invalid_choices_do_not_change_the_mix(invalid):
    plan = {"design": {"sends": {"duck": True}}}
    with pytest.raises(ValueError):
        sends.change(plan, **invalid)
    assert sends.controls(plan) == {"duck": True}


def playing(sr, n):
    x = np.zeros((n, 2), "f")
    t = np.arange(sr//2, dtype="f")/sr
    x[:len(t)] = np.sin(2*np.pi*523*t[:, None])*np.array([[.45, .27]], "f")
    return x


@pytest.mark.parametrize("sr", (12000, 44100, 48000))
def test_ducking_is_linked_scale_invariant_and_lets_a_tail_rise(sr):
    x = playing(sr, sr*2+53)
    saved = x.copy()
    y = np.ones_like(x)
    sends.duck_return(y, x, sr, 120, .55)
    assert np.array_equal(x, saved)
    assert np.array_equal(y[:, 0], y[:, 1])
    assert .45 < y[sr//4, 0] < .54 and .985 < y[sr, 0] <= 1.
    assert np.max(abs(np.diff(y[:, 0]))) < .004
    quiet = np.ones_like(x)
    sends.duck_return(quiet, .01*x, sr, 120, .55)
    np.testing.assert_allclose(quiet, y, atol=1e-6)
    slow = np.ones_like(x)
    sends.duck_return(slow, x, sr, 70, .55)
    assert slow[round(.6*sr), 0] < y[round(.6*sr), 0]-.06


def test_room_and_delay_only_duck_the_wet_channel():
    sr = 24000
    audio = playing(sr, 3*sr)
    args = dict(mix=.3, decay_s=1.8, predelay_ms=28, partitioned=True)
    def room(**kw):
        return sends.Route(**kw).reverb(audio, sr, dict(bpm=100), **args)
    assert room(room="off") is audio
    np.testing.assert_array_equal(room(), dsp.reverb(audio, sr, **args))
    direct = audio*.85
    original, ducked = room()-direct, room(duck=True)-direct
    assert np.std(ducked[:sr//2]) < .7*np.std(original[:sr//2])
    assert np.std(ducked[sr:]) > .98*np.std(original[sr:])
    assert np.std(room(room="close")[sr:]) < np.std(original[sr:]) < np.std(room(room="hall")[sr:])
    args = dict(bpm=120, division="1/8", mix=.3, feedback=.36)
    assert sends.Route(echo=False).delay(audio, sr, **args) is audio
    delay = sends.Route().delay(audio, sr, **args)
    np.testing.assert_array_equal(delay, dsp.delay(audio, sr, **args))
    ducked = sends.Route(duck=True).delay(audio, sr, **args)
    assert np.std((ducked-audio)[:sr//2]) < .55*np.std((delay-audio)[:sr//2])
    assert np.std(ducked[sr:]) > .98*np.std(delay[sr:])


def test_mono_texture_feed_matches_a_full_convolution_over_block_boundaries():
    x = np.random.default_rng(601).normal(0, .13, (325043, 2)).astype("f")
    expected = texture._bloom(x, 24000, 1.78, 44)
    streamed = texture._bloom(x, 24000, 1.78, 44, partitioned=True)
    np.testing.assert_allclose(streamed, expected, atol=1.2e-6)


@pytest.mark.parametrize("idea", [
    "full psychedelic trap with a sung hook and shimmer reverb",
    "country ballad with guitar, harmonica and a singer",
    "after hours with clean guitar and an airy pad",
])
def test_dry_mix_has_no_added_ambience_or_hidden_time_effects(idea):
    sr = 12000
    p = E.make_plan(idea+", dry mix", seed=4310, length="loop", bpm=126, flow="auto")
    assert p["ambience"]["scene"] == "off" and motion.effective(p) == "off"
    assert sends.route(p, "bass").dry
    raw, score = E.render_raw(p, sr)
    with (patch.object(dsp, "reverb", side_effect=AssertionError),
          patch.object(dsp, "delay", side_effect=AssertionError),
          patch.object(texture, "_bloom", side_effect=AssertionError),
          patch.object(studio_depth, "_swell", side_effect=AssertionError),
          patch.object(studio_depth, "_reflections", side_effect=AssertionError),
          patch.object(studio_depth, "_phrase_end", side_effect=AssertionError),
          patch.object(motion, "_dusk", side_effect=AssertionError)):
        buses = E.process_stems(p, raw, score, sr, 15/p["bpm"], False)
        assert all(np.isfinite(bus).all() for bus in buses.values())
        assert any(np.std(bus) > .01 for bus in buses.values())
        assert mixing.transition_track(dict(p, length="auto_song"), E.sections(p), 15/p["bpm"],
                                       len(buses["bass"]), sr) is None


def test_room_and_octave_controls_reuse_only_unaffected_buses():
    p = E.make_plan("psychedelic trap beat with reverse piano and a vocal hook", seed=4353, bpm=146, length="loop")
    ev = E.arrange(p)[0]
    sr, step = 12000, 15/p["bpm"]
    raw, _ = E.render_raw(p, sr)
    initial = E.process_stems(p, raw, ev, sr, step, False)
    assert motion.effective(p) == "backwards"
    for choices, dirty in [
        ({"dry": ["counter"]}, {"counter"}),
        ({"no_room": ["chords"]}, {"chords"}),
        ({"room": "hall"}, set(sends.PARTS)),
        ({"octave": False}, {"chords", "melody", "counter"}),
        ({"reverse": False}, {"chords", "melody", "counter"}),
        ({"duck": False}, {"chords", "melody", "counter"}),
        ({"dry": ["drums"]}, {"drums"}),
    ]:
        q = sends.change(p, **choices)
        reuse = E.reusable_units(p, q, ev, ev, (), initial)
        assert set(reuse) == set(E.PARTS)-dirty
        quick = E.process_stems(q, raw, ev, sr, step, False, reuse=reuse)
        full = E.process_stems(q, raw, ev, sr, step, False)
        for k in full:
            assert (quick[k] is initial[k]) == (k in reuse)
            np.testing.assert_array_equal(quick[k], full[k])
        if not choices.keys() & {"octave", "reverse"}:
            assert any(not np.array_equal(quick[k], initial[k]) for k in dirty)


def test_reverse_switch_and_global_reverb_apply_to_the_fx_stem():
    sr, step = 12000, .1
    form = [("Verse", 2, .8, set(E.PARTS)), ("Hook", 2, 1., set(E.PARTS))]
    n = round(64*step*sr)
    def play(p):
        return mixing.transition_track(p, form, step, n, sr)
    p = E.make_plan("psychedelic trap song", seed=4353, length="auto_song", environment="off")
    assert np.any(play(p))
    assert play(sends.change(p, reverse=False)) is None
    p = dict(p, sounds=dict(p["sounds"], drums="kit:sib"))
    original = play(p)
    with patch.object(dsp, "reverb", side_effect=AssertionError):
        dry = play(sends.change(p, room="off"))
    assert np.any(dry) and not np.array_equal(dry, original)
