"""Vocal treatment recipes, audio output and nondestructive rack changes."""
import copy
import json

import numpy as np
import pytest

from sib_studio.core import vocal_layers as layers
from sib_studio.core.effects import REGISTRY, new_instance, process_chain
from sib_studio.core.project import Track
from sib_studio.core.realtime import LIVE


ROLES = ("Lead", "Ad-lib", "Melody", "Hook", "Double", "Harmony")


def test_each_role_has_distinct_live_treatments():
    seen = set()
    for role in ROLES:
        options = layers.options_for_role(role)
        assert len({opt.title for opt in options}) >= 2
        for option in options:
            assert option.role == role and option.description and option.id not in seen
            seen.add(option.id)
            rack = layers.layer_chain(option.id, 100)
            assert len(rack) <= 4
            for inst in rack:
                assert inst["id"] in LIVE
                params = inst["params"]
                assert not params.get("auto_makeup") and not params.get("wet_only")
                for param in REGISTRY[inst["id"]].params:
                    value = params[param.key]
                    if param.choices:
                        assert value in param.choices
                    if param.min is not None:
                        assert param.min <= value <= param.max
    assert not layers.options_for_role("Beat")
    assert not layers.options_for_role("unknown")


@pytest.mark.parametrize("role", ROLES)
def test_each_sound_changes_audio_safely_and_amount_matters(role):
    sr = 32000
    t = np.arange(sr // 6) / sr
    voice = sum(a * np.sin(2 * np.pi * f * t) for a, f in
                [(0.21, 195), (0.09, 390), (0.05, 3250), (0.025, 7100)])
    source = np.pad(voice.astype(np.float32), (0, sr // 2))[:, None]
    results = []
    for option in layers.options_for_role(role):
        def render(amount):
            rack = layers.layer_chain(option.id, amount)
            out = process_chain(source, sr, rack, {"bpm": 120})
            assert len(out) == len(source) and np.isfinite(out).all()
            assert 0.01 < np.max(np.abs(out)) < 0.65
            return out

        np.testing.assert_array_equal(render(0), source)
        soft, strong = render(25), render(100)
        assert not np.allclose(soft, strong)
        assert all(not np.allclose(strong, other) for other in results)
        results.append(strong)


def test_switch_then_remove_preserves_manual_inserts_and_automation():
    comp = new_instance("compressor", ratio=2.2)
    comp["automation"] = {"mix": [[0, 0], [1000, 1]]}
    manual = [new_instance("gain"), comp, new_instance("gain", gain_db=-2), new_instance("limiter")]
    before = copy.deepcopy(manual)
    first = layers.apply_layer(manual, "lead.focus")
    assert layers.current_layer(first) == ("lead.focus", 65)
    assert first[:2] == manual[:2] and first[-2:] == manual[-2:]
    switched = layers.apply_layer(first, "adlib.radio", 120)
    assert layers.current_layer(switched) == ("adlib.radio", 100)
    assert len(switched) == len(manual) + len(layers.layer_chain("adlib.radio"))
    assert layers.apply_layer(switched, None) == before == manual
    assert layers.apply_layer(first, "lead.focus", -1) == before
    assert layers.current_layer(first) == ("lead.focus", 65)


def test_tags_survive_reload_and_unknown_tags_are_left_alone():
    track = Track("Singer", role="Melody")
    future = new_instance("eq")
    future["vocal_layer"] = {"id": "future", "intensity": 40}
    track.fx = layers.apply_layer([future], "melody.echo", 48)
    restored = Track.from_dict(json.loads(json.dumps(track.to_dict())))
    assert layers.current_layer(restored.fx) == ("melody.echo", 48)
    assert layers.apply_layer(restored.fx, None) == [future]
    assert layers.current_layer([future]) is None
    with pytest.raises(KeyError):
        layers.apply_layer(restored.fx, "missing")
    assert track.fx == restored.fx


def test_quarter_note_adlib_answers_at_project_tempo():
    sr = 32000
    source = np.zeros((sr, 1), np.float32)
    source[0] = 0.2
    for bpm in (90, 120):
        out = process_chain(source, sr, layers.layer_chain("adlib.bounce"), {"bpm": bpm})
        at = int(sr * 60 / bpm)
        assert np.max(np.abs(out[at - 500:at])) < 1e-6
        assert np.max(np.abs(out[at:at + 500])) > 1e-4
