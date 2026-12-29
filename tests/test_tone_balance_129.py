"""Balance the pitch cues of a generated take at the faders, before mastering."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, production_mix as mix, songcraft, studio_depth


SOFT = "atmospheric rap instrumental with Tape Keys, strings and round 808"
CROSS = "country trap instrumental with banjo, acoustic guitar, harmonica and a deep 808"


def take(text):
    return E.make_plan(text, seed=4332, length="loop", flow="auto")


def earlier(p):
    return dict(p, design={k: v for k, v in p["design"].items() if k != "tone_balance"})


def route(p):
    return {k: mix.tone(p, k) for k in E.PARTS if mix.tone(p, k)}


@pytest.mark.parametrize("idea,expected", [
    (SOFT, {"melody": "soft", "bass": "sub"}),
    (CROSS, {"melody": "pluck", "counter": "reed", "bass": "sub"}),
    ("after hours with a felt piano and punch 808", {"melody": "soft", "bass": "sub"}),
    ("psychedelic trap with a Prism Pluck, strings and live bass", {"melody": "soft"}),
    ("country train beat with harmonica, acoustic guitar and banjo", {"melody": "reed"}),
    ("country with fiddle and harmonica", {"counter": "reed"}),
    ("moody R&B with grand piano and a singer", {"bass": "sub"}),
])
def test_mix_ownership_and_recall(idea, expected, tmp_path):
    p = take(idea)
    old = earlier(p)
    assert p["design"]["tone_balance"] == 1 and route(p) == expected
    for q in (old, dict(p, density="original"), dict(p, reference={"bpm": 94}),
              dict(p, instrument_clip={"id": 2}), dict(p, sketch={"follow": True}),
              dict(p, sounds=dict(p["sounds"], drums="kit:ref")),
              songcraft.change(p, "studio_depth", False), mix.change(p, False)):
        assert not route(q)
    for part in expected:
        assert route(dict(p, edited_parts=[part])) == {k: v for k, v in expected.items() if k != part}
    if p.get("treatment"):
        assert "bass" not in route(E.set_texture(p, False))
    else:
        assert "bass" not in expected
    assert route(E.deserialize_plan(E.serializable_plan(p))) == expected
    assert not route(E._reroll(old, "bass", None, 901))
    assert route(E._reroll(p, "bass", None, 901)) == expected
    score = E.arrange(p)[0]
    assert not E.performance_changes(old, p) and not E.score_changes(E.arrange(old)[0], score)
    cached = {k: object() for k in E.PARTS}
    for a, b in ((old, p), (p, old)):
        assert E.reusable_units(a, b, score, score, (), cached) == {
            k: v for k, v in cached.items() if k not in expected}
    for name, plan in (("a", old), ("b", p)):
        E.write_midi(plan, tmp_path/(name+".mid"))
    assert (tmp_path/"a.mid").read_bytes() == (tmp_path/"b.mid").read_bytes()


def test_a_recording_mix_or_a_trading_guest_keeps_the_original_instrument_tone():
    p = take(SOFT)
    opening = songcraft.change(p, "open_hook", True)
    singer = E.voices.change(p, "duet")
    shared = songcraft.change(singer, "trade_leads", True)
    for version in (opening, singer, shared):
        assert route(version) == {"bass": "sub"}
    assert route(songcraft.change(opening, "open_hook", False)) == route(p)


@pytest.mark.parametrize("sr", [8000, 24000, 44100, 48000, 96000])
def test_sub_relief_keeps_the_kick_phase_and_upper_pitch_cues_across_buffer_edges(sr):
    # Include several long gaps, an octave answer and more than one DSP chunk.
    n = max(6, 262144//sr+1)
    t = np.arange(sr*n)/sr
    root = np.sin(2*np.pi*40*t)
    upper = np.sin(2*np.pi*290*t)
    source = (.16*root+.017*upper).astype("f")
    source[:sr] = source[-sr:] = 0.
    source[sr:sr+sr//50] *= np.linspace(0., 1., sr//50)
    source[-sr-sr//50:-sr] *= np.linspace(1., 0., sr//50)
    source[2*sr:2*sr+sr//5] += .015*np.sin(2*np.pi*80*t[:sr//5])
    audio = np.repeat(source[:, None], 2, axis=1)
    energy, block = mix._levels(audio, sr)
    mix._deep_balance(audio, sr, block, energy, 0., False)
    np.testing.assert_array_equal(audio[:, 0], audio[:, 1])
    y = audio[:, 0]
    assert np.isfinite(y).all()
    span = slice(3*sr, -2*sr)
    def loss(ref):
        return 20*np.log10((ref[span] @ y[span])/(ref[span] @ source[span]))
    assert -1.86 < loss(root) < -1.75 and -.11 < loss(upper) < .02
    assert not np.any(y[:sr]) and not np.any(y[-sr:])
    # Compare the overlap implementation against a whole continuous filter.
    amount = 1.-10**(-1.85/20.)
    expected = source+amount*(studio_depth.center_bass(source, sr)-source)
    # The first and last 3 ms of the correction ease into the dry rests.
    active = slice(sr+round(.004*sr), -sr-round(.004*sr))
    np.testing.assert_allclose(y[active], expected[active], atol=1.e-5, rtol=0.)


@pytest.mark.parametrize("offset", [-57, 0, 17, 118])
def test_sub_crossover_does_not_anticipate_a_note_across_a_processing_boundary(offset):
    sr = 44100
    t = np.arange(7*sr)/sr
    samples = (.18*np.cos(2*np.pi*36*t)).astype("f")
    silent = slice(131072+offset-sr//7, 131072+offset)
    samples[silent] = 4.e-9
    samples[262144-58:262144+137] = 0.
    original = samples.copy()
    stereo = np.repeat(samples[:,None], 2, axis=1)
    energy, block = mix._levels(stereo, sr)
    mix._deep_balance(stereo, sr, block, energy, 0., True)
    assert np.std(stereo[:,0]) < .81*np.std(original)
    np.testing.assert_array_equal(stereo[silent,0], original[silent])
    assert not np.any(stereo[262144-58:262144+137])
    assert stereo[silent.stop,0] == original[silent.stop]
    ramp = (.5-.5*np.cos(np.linspace(0.,np.pi,round(.003*sr)))).astype("f")
    correction = mix._sub_correction(original, sr, ramp)
    np.testing.assert_array_equal(samples, original)
    expected = samples + np.float32(1.-10**(-2.25/20.))*correction
    np.testing.assert_allclose(stereo[:,0], expected, atol=1.e-5, rtol=0.)


def test_no_sub_correction_for_short_quiet_or_upper_notes():
    sr = 24000
    t = np.arange(3*sr)/sr
    for source in (np.zeros_like(t), t[:112], .2*np.sin(2*np.pi*83*t), .04*np.sin(2*np.pi*37*t),
                   .19*np.sin(2*np.pi*43*t)*(t < .3)):
        dry = np.repeat(source.astype("f")[:, None], 2, axis=1)
        wet = dry.copy()
        energy, block = mix._levels(dry, sr)
        mix._deep_balance(wet, sr, block, energy, 0., False)
        np.testing.assert_array_equal(wet, dry)


@pytest.mark.parametrize("idea", [SOFT, CROSS])
def test_real_buses_reuse_and_faders_match_fresh_processing(idea):
    sr = 12000
    p = take(idea)
    old = earlier(p)
    step = 15/p["bpm"]
    raw, events = E.render_raw(p, sr)
    before = deepcopy(raw)
    dry = E.process_stems(old, raw, events, sr, step, False)
    reuse = E.reusable_units(old, p, events, events, (), dry)
    current = E.process_stems(p, raw, events, sr, step, False, reuse=reuse)
    fresh = E.render_units(p, sr)
    scale = dict(p, gains=dict(p["gains"], bass=.42, melody=.81, counter=0.))
    faders = E.process_stems(scale, raw, events, sr, step)
    for part in E.PARTS:
        if part in reuse:
            assert current[part] is dry[part]
        elif np.any(current[part]) and part != "bass":
            assert np.max(abs(current[part]-dry[part])) > .0001
        if part != "drums":
            np.testing.assert_array_equal(raw[part], before[part])
        np.testing.assert_allclose(current[part], fresh[part], atol=2.e-6, rtol=0.)
        np.testing.assert_allclose(faders[part], fresh[part]*scale["gains"][part], atol=2.e-6, rtol=0.)
