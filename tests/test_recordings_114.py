"""Checks for the offline Gretsch multisamples, dynamics and round robins."""
from io import BytesIO
import json
from zipfile import ZipFile

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import guitar, session, sounds


GROUPS = {"twang": 116, "twang_soft": 32, "twang_short": 64,
          "twang_hammer": 32, "twang_release": 32}


def test_guitar_recordings_and_provenance():
    with ZipFile(session.BANK) as bank:
        index = json.loads(bank.read("index.json"))
        sources = json.loads(bank.read("sources.json"))
        paths = set()
        for group, count in GROUPS.items():
            spec = sources["recordings"][group]
            assert spec["artist"] == "Brian Wood" and spec["license"] == "CC0-1.0"
            assert sources["revisions"][spec["source"]] == "b3b3249d37dc977a1a297bd2dc053e6d9b6b805c"
            assert len(index[group]) == len(spec["takes"]) == count
            assert sorted(session._zones()[group]) == list(range(40, 86, 3))
            for (key, layer, clip), (path, original, vel) in zip(index[group], spec["takes"]):
                assert (key, layer) == (original, vel)
                assert path.startswith("Samples/green/") and path not in paths
                paths.add(path)
                x, sr = sf.read(BytesIO(bank.read(clip)), dtype="float32")
                assert sr == 44100 and x.ndim == 1 and x[0] == x[-1] == 0
                peak = np.max(np.abs(x))
                assert .1 < peak < .91
                assert np.max(np.abs(x[:round(sr * .007)])) > .08 * peak, clip
                if group == "twang_release":
                    continue
                # Only the front of a stopped note remains pitched.
                y = x[:round(.14 * sr)] if group == "twang_short" else x[round(.03*sr):round(.35*sr)]
                spectrum = np.abs(np.fft.rfft(y * np.hanning(len(y)), 65536))
                candidates = key + np.arange(-50, 51) / 100.
                bins = 440 * 2 ** ((candidates - 69) / 12) * 65536 / sr
                harmonics = np.arange(1, 6)[:, None] * bins
                scores = np.interp(harmonics, np.arange(len(spectrum)), spectrum).sum(axis=0)
                assert abs(candidates[scores.argmax()] - key) < .12, clip


def test_round_robins_in_each_dynamic_and_articulation():
    zones = session._zones()
    for name in GROUPS:
        for root, layers in zones[name].items():
            assert set(layers) == ({0, 1} if name == "twang" else {0})
            for level, files in layers.items():
                expected = 4 if name == "twang_short" or (name == "twang" and root <= 76) else 2
                counts = {}
                cycle = [session._stroke(name, root, bool(level), counts) for _ in range(expected + 1)]
                assert cycle == files + files[:1] and len(set(files)) == expected


@pytest.mark.parametrize("velocity,gate,group,layer", [
    (75, .3, "twang_soft", 0), (76, .3, "twang", 0),
    (87, .3, "twang", 0), (88, .3, "twang", 1), (90, .15, "twang_short", 0),
])
def test_repeated_notes_use_the_expected_takes(velocity, gate, group, layer):
    sr = 22050
    files = session._zones()[group][64][layer]
    events = [(float(i), 64, velocity, gate, None) for i in range(len(files) + 1)]
    audio = session.play("twang", events, sr, 5*sr, expressive=True)
    first = audio[:1024, 0]
    assert np.max(np.abs(first)) > .01
    for i, file in enumerate(files):
        start = i * sr
        attack = audio[start:start+1024, 0]
        expected = session._wave(file, 0, sr)[:1024, 0] * (velocity / 115.) ** 1.28
        np.testing.assert_allclose(attack, expected, atol=1e-6)
        if i:
            assert not np.allclose(attack, first)
    repeat = len(files) * sr
    np.testing.assert_array_equal(first, audio[repeat:repeat+1024, 0])


def test_old_bank_plays_clean_fallback(monkeypatch):
    legacy = {k: v for k, v in session._zones().items() if k not in GROUPS}
    monkeypatch.setattr(session, "_zones", lambda: legacy)
    notes = [(0., 1., 64, 99)]
    np.testing.assert_array_equal(sounds.render_notes("live:twang", notes, .25, 1., 44100),
                                  sounds.render_notes("live:clean", notes, .25, 1., 44100))


def test_guitar_gestures_select_recorded_articulations(monkeypatch):
    played = []
    stroke = session._stroke

    def record(group, root, *args):
        played.append((group, root))
        return stroke(group, root, *args)

    monkeypatch.setattr(session, "_stroke", record)
    events = [
        (0., 64, 88, .2, guitar.Touch(-1)),
        (.2, 67, 70, .2, guitar.Touch(-1, "legato", soft=True)),
        (.4, 64, 75, .2, guitar.Touch(-1, soft=True)),
        (.7, 55, 85, .1, guitar.Touch(-1, "mute", noise="gtr_release")),
    ]
    audio = session.play("twang", events, 44100, 44100, expressive=True)
    assert np.isfinite(audio).all() and np.max(np.abs(audio)) > .01
    assert ("twang_hammer", 67) in played and ("twang_release", 64) in played
    assert {name for name, _ in played} == set(GROUPS)
