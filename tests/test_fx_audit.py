"""Whole-registry insert audit on small generated audio, with no devices or plugin installs."""
from copy import deepcopy
import json

import numpy as np
import pytest

from sib_studio.core import dsp, effects, eq, plugins, realtime as rt


SR = 44100
BLOCK = 512
CTX = dict(bpm=156, key_scale="Minor", key_root=2, a4=440.)
HIDDEN = {
    "eq": {"bands": [{"type": "peak", "freq": 734, "gain": 4}], "output_db": -3},
    "match_eq": {"curve": [4., -3., 2.] * 10, "reference": "fixture"},
    "sidechain_duck": {"detector_source": "bus"},
    "beat_carve": {"detector_source": "bus"},
    "audition_fx": {"name": "fixture", "raw": {"gain": 2}},
    "vst3": {"path": "", "plugin_name": "fixture", "state": "fixture"},
}


def _audio():
    t = np.arange(BLOCK * 40) / SR
    y = .3 * np.sin(2*np.pi*197*t) + .11 * np.sin(2*np.pi*3067*t)
    y += np.random.default_rng(2).normal(0, .025, len(t))
    y[4608:8576] *= .002
    y[11232:11270] = .97
    y[16044] = -.98
    return np.column_stack([y, .73*np.roll(y, 39)]).astype(np.float32)


def _variants(d):
    yield {}, "default"
    for p in d.params:
        values = {"choice": p.choices, "bool": [False, True], "hidden": [HIDDEN.get(d.id, {}).get(p.key)]}
        for value in values.get(p.kind, (p.min, p.max)):
            if value == p.default:
                continue
            v = {p.key: value}
            # Exercise options behind toggle switches in their active state.
            if d.id == "delay" and p.key in ("division", "time_ms"):
                v.update(sync=p.key == "division", feedback=0)
            if d.id == "tremolo" and p.key == "rate_hz":
                v.update(sync=False)
            if d.id == "harmonizer" and p.key in ("voice2", "voice2_db", "voice2_pan"):
                v.update(voice2_on=True)
            if d.id == "notch" and p.key in ("f2", "f3"):
                v[p.key + "_on"] = True
            if d.id == "eq" and p.key == "lpf_freq":
                v.update(lpf_on=True)
            if d.id == "eq" and p.key == "low_shelf_freq":
                v.update(low_shelf_gain=6)
            if d.id == "match_eq" and p.key == "amount":
                v.update(curve=HIDDEN[d.id]["curve"])
            if d.id == "pitch_shift" and p.key == "mode":
                v.update(semitones=3)
            if d.id == "normalize" and p.key == "lufs":
                v.update(mode="loudness (LUFS)")
            if d.id == "breath_control" and p.key == "target_db":
                v.update(mode="target")
            yield v, p.key + "=" + str(value)


def _stream(inst, x, mode="track"):
    rack = rt.LiveRack(SR, [inst], CTX, mode=mode)
    assert len(rack) == 1
    rack.prime(x, CTX)
    offset = rack.latency
    padded = np.pad(x, ((0, (-offset % BLOCK) + offset), (0, 0)))
    result = np.vstack([rack.process(padded[i:i+BLOCK]) for i in range(0, len(padded), BLOCK)])
    return result[offset:offset + len(x)]


def _residual(y, ref):
    # Skip startup/end transients and compensate latency in _stream.
    y, ref = y[1024:-1024], ref[1024:-1024]
    return np.linalg.norm(y-ref) / max(np.linalg.norm(ref), 1.e-5)


@pytest.mark.parametrize("eid", list(effects.REGISTRY))
def test_insert_options(eid):
    d = effects.REGISTRY[eid]
    x = _audio()
    ctx = dict(CTX, detector_sources={"bus": x, "vocals": x})
    accessed = set()

    class TracedParams(dict):
        def __getitem__(self, key):
            accessed.add(key)
            return super().__getitem__(key)

        def get(self, key, default=None):
            accessed.add(key)
            return super().get(key, default)

    assert d.category in effects.CATEGORIES
    assert len(d.defaults()) == len(d.params)
    for p in d.params:
        if p.kind in ("float", "int"):
            assert p.min <= p.default <= p.max and p.step > 0
        elif p.kind == "choice":
            assert p.default in p.choices and len(p.choices) == len(set(p.choices))
        elif p.kind == "bool":
            assert isinstance(p.default, bool)
        else:
            assert p.kind == "hidden" and p.key in HIDDEN[eid]
    bypass = effects.new_instance(eid, enabled=False)
    np.testing.assert_array_equal(effects.process_chain(x, SR, [bypass], ctx), x)
    for options, label in _variants(d):
        inst = effects.new_instance(eid, **options)
        loaded = effects.sanitize_instance(json.loads(json.dumps(inst)))
        snapshot = deepcopy(loaded)
        assert all(loaded["params"][k] == v for k, v in options.items() if k != "bands")
        ref = d.fn(x.copy(), SR, TracedParams(loaded["params"]), ctx)
        assert ref.shape == x.shape and np.isfinite(ref).all(), label
        assert loaded == snapshot
        if rt.is_live(eid):
            live = _stream(loaded, x)
            assert np.isfinite(live).all(), label
            err = _residual(live, ref)
            # Live de-essing estimates a rolling percentile. The causal
            # limiter omits the offline extra centered gain smoothing.
            tolerance = {"deesser": .015, "limiter": .04}.get(eid, .01)
            assert err < tolerance, (label, err)
        else:
            assert rt.split_chain([loaded]) == 1
            if rt.is_live(eid, mode="input"):
                assert np.isfinite(_stream(loaded, x, "input")).all()
    # Imported metadata is intentionally inaudible. The plugin wrapper
    # exercises its active controls separately below.
    if eid not in ("audition_fx", "vst3"):
        assert not set(d.defaults()) - accessed - {"reference"}


def test_plugin_wet_output_and_bypass(monkeypatch):
    class TestPlugin:
        def process(self, x, sr, reset):
            return -x

    monkeypatch.setattr(plugins, "available", lambda: True)
    monkeypatch.setattr(plugins, "load", lambda *args: TestPlugin())
    monkeypatch.setattr(plugins, "_render_cache", {})
    x = _audio()
    for amount in (0, 35, 100):
        inst = effects.new_instance("vst3", path=__file__, mix=amount, output_db=-6)
        ref = effects.process_chain(x, SR, [inst], CTX)
        expected = x * (1 - amount / 100 * (1 + dsp.db_to_lin(-6)))
        np.testing.assert_allclose(ref, expected, atol=1.e-6)
        np.testing.assert_allclose(_stream(inst, x), expected, atol=1.e-6)


@pytest.mark.parametrize("eid,settings", [
    ("chorus", dict(delay_ms=1, depth_ms=15, rate_hz=8, mix=100)),
    ("doubler", dict(delay_ms=2, detune_cents=30, voices=6, mix=100)),
])
def test_extreme_modulation_stays_causal(eid, settings):
    inst = effects.new_instance(eid, **settings)
    x = _audio()
    ref = effects.process_chain(x, SR, [inst])
    assert _residual(_stream(inst, x), ref) < .001


@pytest.mark.parametrize("eid,settings", [
    ("phaser", dict(fmax=12000, depth=1, rate_hz=7)),
    ("multiband", dict(high_x=10000)),
])
def test_low_sample_rate_upper_limits(eid, settings):
    x = _audio()
    inst = effects.new_instance(eid, **settings)
    rack = rt.LiveRack(16000, [inst])
    ref = effects.REGISTRY[eid].fn(x, 16000, inst["params"], CTX)
    live = np.vstack([rack.process(x[i:i+BLOCK]) for i in range(0, len(x), BLOCK)])
    assert np.max(np.abs(ref)) < 10
    assert _residual(live, ref) < .01


def test_eq_editor_band_choices():
    x = _audio()
    for kind in eq.BAND_TYPES:
        for slope in eq.SLOPES if kind in eq.CUT_TYPES else [2]:
            band = dict(type=kind, freq=950., q=.8, gain=3., order=slope)
            inst = effects.new_instance("eq", bands=[band], output_db=-2)
            ref = effects.process_chain(x, SR, [inst])
            assert _residual(_stream(inst, x), ref) < .0001
