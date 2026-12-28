"""The octave return follows the performed harmony and the full-song clock."""
from copy import deepcopy
from unittest.mock import patch

import numpy as np
import pytest

from sib_studio.core.beatgen import compare, engine as E, motion, producer, shimmer


def take(**kw):
    return E.make_plan("atmospheric rap instrumental with shimmer reverb", seed=8288,
                       **dict(dict(bpm=134, length="auto_song"), **kw))


def test_violet_sky_is_an_editable_instrumental_with_a_layered_hook(tmp_path):
    preset = next(p for p in E.BEAT_PRESETS if p["name"].endswith("Violet sky"))
    p = E.make_plan(**{k:preset[k] for k in ("idea", "style", "mood", "flow", "bpm", "chord_rhythm")},
                    seed=4352)
    assert p["sounds"]["chords"] == "live:stage73" and p["sounds"]["melody"] == "live:harp"
    assert p["sounds"]["counter"] == "synth:silk" and not E.voices.used(p)
    assert p["effect"]["mode"] == "shimmer"
    assert E.hi_hats.style(p) == "triplets" and E.backbeat.style(p) == "hooks"
    assert E.sub_bass.low(p) and E.sub_bass.voice(p) == "round"
    q = motion.change(p, "off")
    events = E.arrange(p)[0]
    assert events == E.arrange(q)[0]
    cache = {k: object() for k in E.PARTS}
    assert set(E.reusable_units(p, q, events, events, (), cache)) == set(E.PARTS)-{"chords"}
    E.write_midi(p, tmp_path/"wet.mid")
    E.write_midi(q, tmp_path/"dry.mid")
    assert (tmp_path/"wet.mid").read_bytes() == (tmp_path/"dry.mid").read_bytes()
    with patch("random.randrange", return_value=8989):
        assert E.reroll(p, "drums")["effect"] == p["effect"]


def test_explicit_shimmer_is_kept_in_all_three_takes_and_respects_exclusions():
    for phrase in ("after hours with shimmering chords", "psychedelic trap with octave shimmer"):
        assert all(p["effect"]["mode"] == "shimmer" for p in producer.shortlist(idea=phrase, seed=601))
    assert shimmer.requested("dark chords and vocal chops") is None
    for seed in range(18):
        for term in ("no shimmer reverb", "without the octave shimmer", "avoid shimmering keys", "dry chords"):
            assert E.make_plan("after hours with " + term, seed=seed)["effect"]["mode"] != "shimmer"
        assert E.make_plan("after hours", seed=seed, palette="acoustic")["effect"]["mode"] != "shimmer"
        assert E.make_plan("after hours with chopped keys", seed=seed)["effect"]["mode"] == "slices"


@pytest.mark.parametrize("sr,bpm", [(12000, 220), (16000, 40), (24000, 137.25), (44100, 79)])
def test_octave_is_tuned_bounded_and_silent_between_chords(sr, bpm):
    p = take(bpm=bpm, custom_sections=[["Hook", 2, 1., E.PARTS]])
    n = round(sr*240./bpm)
    audio = np.zeros((2*n, 2), dtype="f")
    audio[:n] = (.23 * np.sin(2*np.pi*330*np.arange(n)/sr))[:, None]
    original = audio.copy()
    result = motion.process(audio, sr, p, "chords")
    np.testing.assert_array_equal(audio, original)
    wet = result-audio
    assert wet.dtype == audio.dtype and np.isfinite(wet).all()
    assert not wet[:round(.045*sr)].any() and not wet[n:].any()
    assert .001 < np.max(abs(wet)) < .16
    assert abs(np.argmax(abs(np.fft.rfft(wet[:n].mean(axis=1))))*sr/n-660) < 3
    quiet = motion.process(.05*audio, sr, p, "chords")
    np.testing.assert_allclose(quiet, .05*result, atol=2.e-6)


@pytest.mark.parametrize("rate,bpm", [(12000, 79), (24000, 137.25), (44100, 149)])
@pytest.mark.parametrize("mode", motion.CHORD_WINDOWS)
def test_absolute_clock_masks_silent_chord_bars_and_pre_hook_rest(rate, bpm, mode):
    p = take(bpm=bpm, custom_sections=[["Intro", 3, .63, ["melody"]], ["Verse", 4, .75, E.PARTS],
                                        ["Hook", 8, 1., E.PARTS]])
    p = motion.change(p, mode)
    p["transitions"]["hook_drop_beats"] = 1.5
    original = deepcopy(p)
    step = 15./bpm
    def frame(t):
        return round(t*step*rate)
    audio = np.random.default_rng(777).normal(0., .07, (frame(15*16),2)).astype("f")
    score = {"chords": [(i*16+.12, 9., 56, 76) for i in range(15) if i != 5]}
    whole = motion.process(audio, rate, p, "chords", score=score)
    diff = whole-audio
    assert np.max(abs(diff)) > .006 and not diff[:frame(48)].any()
    assert not diff[frame(80):frame(96)].any() and not diff[frame(106):frame(112)].any()
    for name in ("Verse", "Hook ending"):
        region = compare.passages(p)[name]
        start = region[0]
        local = {"chords": [(t-start, *row) for t,*row in score["chords"] if start <= t < start+64]}
        span = slice(frame(start),frame(start+64))
        q = compare.excerpt_plan(p, region)
        cut = motion.process(audio[span], rate, q, "chords", score=local)
        assert not np.array_equal(cut, audio[span])
        np.testing.assert_array_equal(cut,whole[span])
    assert p == original


def test_upper_partials_cannot_alias_into_the_bass():
    sr = 24000
    p = take(bpm=120, length="loop")
    source = np.sin(2*np.pi*11955*np.arange(2*sr)/sr).astype("f")
    x = np.stack((source,source),axis=1)
    y = motion.process(x, sr, p, "chords") - x
    assert np.std(y) < .0005
