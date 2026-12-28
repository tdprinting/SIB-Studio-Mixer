"""Offline bank, pitch, touch and compatibility checks for the 1.13 players."""
from io import BytesIO
import json
from zipfile import ZipFile

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import session, sounds


PLAYERS = {"banjo": (27, 51, 105), "steelgtr": (15, 15, 25), "stage73": (15, 30, 4)}


def test_instrument_credits_and_coverage():
    with ZipFile(session.BANK) as bank:
        index = json.loads(bank.read("index.json"))
        sources = json.loads(bank.read("sources.json"))
        for name, (roots, clips, program) in PLAYERS.items():
            spec = sources["recordings"][name]
            assert len(sources["revisions"][spec["source"]]) == 40
            assert len(spec["takes"]) == len(index[name]) == clips
            assert len(session._zones()[name]) == roots
            assert session.ROLE[name] == name and session.INSTRUMENTS[name][1] == program
            if name == "stage73":
                assert spec["license"] == "CC-BY-4.0"
                assert b"CC BY 4.0" in bank.read(spec["notice"])
                assert all(set(layers) == {0, 1} for layers in session._zones()[name].values())
            else:
                assert spec["license"] == "CC0-1.0"
            for (key, layer, path), (_, original, velocity) in zip(index[name], spec["takes"]):
                assert (key, layer) == (original, velocity)
                x, rate = sf.read(BytesIO(bank.read(path)), always_2d=True)
                assert rate == 44100 and np.max(np.abs(x[[0, -1]])) == 0
                assert np.max(np.abs(x)) <= .9
                # Some banjo plucks have a weak fundamental. Check the strongest
                # pitched component against the first five harmonics together.
                y = x[round(.02 * rate):round(.35 * rate)].mean(axis=1)
                spectrum = np.abs(np.fft.rfft(y * np.hanning(len(y)), 65536))
                midi = key + np.arange(-.8, .81, .01)
                bins = (440 * 2 ** ((midi - 69) / 12) * 65536 / rate)
                harmonics = np.arange(1, 6)[:, None] * bins
                scores = np.interp(harmonics, np.arange(len(spectrum)), spectrum).sum(axis=0)
                assert abs(midi[scores.argmax()] - key) < .16, path


@pytest.mark.parametrize("name", PLAYERS)
def test_new_players_render_and_recall(name):
    events = [(0, 2, 61, 71), (2, 3, 65, 101), (5, 2, 69, 84)]
    for sr in (22050, 48000):
        def render():
            return sounds.render_notes("live:" + name, events, .12, 1.2, sr, expressive=True)

        x = render()
        assert x.shape[1] == 2 and x.dtype == np.float32
        assert .02 < np.max(np.abs(x)) < 1 and np.isfinite(x).all()
        assert not x[round(1.3 * sr):].any()
        np.testing.assert_array_equal(x, render())


def test_velocity_and_alternate_takes():
    counts = {}
    a, b, c = [session._stroke("banjo", 55, False, counts) for _ in range(3)]
    assert a != b and a == c
    assert not np.array_equal(session._wave(a, 0, 44100)[:1024], session._wave(b, 0, 44100)[:1024])
    # Remove the player's velocity gain. The underlying recording must change.
    def tone(v):
        x = session.play("stage73", [(0, 62, v, .3, None)], 44100, 8192)
        return x / np.max(np.abs(x))

    np.testing.assert_allclose(tone(60), tone(95), atol=1e-6)
    assert not np.allclose(tone(95), tone(96))


def test_older_bank_compatibility(monkeypatch):
    legacy = {k: v for k, v in session._zones().items() if k not in PLAYERS}
    monkeypatch.setattr(session, "_zones", lambda: legacy)
    for name in PLAYERS:
        assert session.play(name, [(0, 60, 80, .5, None)], 22050, 8192).any()
