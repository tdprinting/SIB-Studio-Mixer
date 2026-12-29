"""Offline checks for the pinned studio samples and the session extension's zone helpers."""
from io import BytesIO
import json
from zipfile import ZipFile

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import recorded_tone, session, studio_players as studio
from tools import build_studio_players as builder


def test_studio_bank_coverage_pins_credits_and_mobile_members():
    assert studio.BANK.stat().st_size < 30_000_000
    with ZipFile(studio.BANK) as bank:
        index = json.loads(bank.read("index.json"))
        sources = json.loads(bank.read("sources.json"))
        assert sources["revisions"] == dict(builder.PINS.values())
        assert b"CC0 1.0" in bank.read("CC0.txt")
        assert b"Attribution 3.0 Unported" in bank.read("CC-BY-3.0.txt")
        credit = bank.read("STUDIO_PLAYERS.md").decode()
        for text in ("Greg Sullivan", "kinwie", "Roberto", "setBfree", "ferrosintesis", builder.REV,
                     "creativecommons.org/licenses/by/3.0/"):
            assert text in credit
        assert set(index) == {"mando", "drawbar", "cp80", "pianet", "wurli", "pianet_release"}
        assert {g: len(rows) for g, rows in index.items()} == {
            "mando": 40, "drawbar": 16, "cp80": 81, "pianet": 33, "pianet_release": 16, "wurli": 47}
        files = set()
        for group, rows in index.items():
            source = sources["recordings"][group]
            assert source["source"] in sources["revisions"]
            assert source["license"] == ("CC0-1.0" if group in ("drawbar", "mando") else "CC-BY-3.0")
            assert len(source["preparation"]) == len(source["takes"]) == len(rows)
            for (key, layer, file), (_, root, level) in zip(rows, source["takes"]):
                assert (key, layer) == (root, level)
                assert file.startswith(f"studio/{group}/") and file.endswith(".flac")
                files.add(file)
        # Upper Wurlitzer notes share a recording across two dynamics.
        assert len(files) == 228
        assert files == {f for f in bank.namelist() if f.endswith(".flac")}


def _pitch_error(x, sr, key, group):
    # Measure a different window to the build-time correction. G3 mandolin
    # can have a stronger octave, while the 16' drawbar plays below the root.
    end = .38 if group == "mando" or key > 87 else 1.3 if group == "drawbar" else .56
    y = x[round(sr*.025):round(sr*end)]
    spectrum = abs(np.fft.rfft(y*np.hanning(len(y)), 65536))
    cents = np.arange(-65, 66)
    centers = 440*2**((key-69+cents/100)/12)*65536/sr
    harmonics = (.5, 1, 1.5, 2, 3, 4, 5, 6) if group == "drawbar" else (1, 2, 3, 4, 5)
    axis = np.arange(len(spectrum))
    scores = sum(np.interp(h*centers, axis, spectrum, right=0.) for h in harmonics)
    return cents[scores.argmax()]


def test_every_take_is_clean_on_time_and_tuned():
    with ZipFile(studio.BANK) as bank:
        for group, rows in json.loads(bank.read("index.json")).items():
            levels = []
            for key, _, file in rows:
                with sf.SoundFile(BytesIO(bank.read(file))) as src:
                    assert src.channels == 1 and src.samplerate == 24000 and src.subtype == "PCM_16"
                    x, sr = src.read(), src.samplerate
                peak = np.max(abs(x))
                assert np.isfinite(x).all() and x[0] == x[-1] == 0
                assert .01 < peak <= .90
                assert np.argmax(abs(x) >= peak*.15) < .004*sr, file
                if group == "pianet_release":
                    assert len(x) <= sr*.19 and peak <= .101
                    continue
                assert abs(_pitch_error(x, sr, key, group)) <= (15 if group == "mando" else 9), file
                levels.append(np.sqrt(np.mean(x[:round(.45*sr)]**2)))
            if levels:
                assert .15 <= np.median(levels) <= .191


@pytest.mark.parametrize("group,limits", [
    ("cp80", (50, 82, 104)), ("pianet", (83,)), ("wurli", (38, 66, 90)),
])
def test_each_velocity_boundary_uses_a_distinct_real_strike(group, limits):
    index = session._load_zones(studio.BANK)
    with ZipFile(studio.BANK) as bank:
        for limit in limits:
            takes = [studio.take(group, 61, v, {}, index) for v in (limit-1, limit)]
            assert takes[0][1] != takes[1][1]
            a, b = [sf.read(BytesIO(bank.read(file)), frames=4096)[0] for _, file in takes]
            assert abs(np.corrcoef(a, b)[0, 1]) < .999
    for note in range(32, 94):
        for layer, v in enumerate((1, *limits)):
            key, file = studio.take(group, note, v, {}, index)
            assert file in index[group][key][layer]
            assert abs(note-key) == min(abs(note-k) for k, layers in index[group].items() if layer in layers)


def test_mandolin_alternates_in_recorded_order_per_played_note():
    index = session._load_zones(studio.BANK)
    assert sorted(index["mando"]) == [55, 60, 62, 67, 69, 74, 76, 81, 86, 88]
    counts = {}
    for key, layers in index["mando"].items():
        files = layers[0]
        assert len(set(files)) == 4
        assert [studio.take("mando", key, v, counts, index)[1] for v in (60, 89, 115, 50, 70)] == files+[files[0]]
    assert studio.take("mando", 61, 92, counts, index) == (60, index["mando"][60][0][0])


@pytest.mark.parametrize("sr", (24000, 44100))
def test_pianet_key_noise_respects_gate_and_drawbar_can_hold(monkeypatch, sr):
    index = session._load_zones(studio.BANK)
    with ZipFile(studio.BANK) as bank:
        # Substitute the mobile pack reader and bypass the desktop audio cache.
        monkeypatch.setattr(session, "_sample_bytes", bank.read)
        wave = session._wave.__wrapped__
        gains = []
        for gate in (sr//4, sr+sr//4):
            phrase = np.zeros((gate+round(.08*sr), 1), dtype=np.float32)
            studio.key_return(phrase, gate, 69, 100, sr, index, wave)
            assert not phrase[:gate].any() and not phrase[-1].any()
            assert abs(phrase[gate, 0]) < 1.e-7  # Polyphase resampling roundoff.
            gains.append(np.max(abs(phrase)))
        assert gains[0] > .005
        assert gains[1]/gains[0] == pytest.approx(10**(-6/20), rel=1.e-5)
        root, file = studio.take("drawbar", 72, 94, {}, index)
        x = wave(file, 72-root, sr)
        y = recorded_tone.sustain(x, sr, len(x)+sr)
        np.testing.assert_array_equal(x[:sr], y[:sr])
        assert .1 < np.std(y[-sr:]) < .3
