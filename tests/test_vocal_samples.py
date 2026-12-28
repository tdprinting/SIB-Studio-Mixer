"""Check the solo voice bank, articulation selection and rendered phrasing."""
from io import BytesIO
import json
from zipfile import ZipFile

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import session, sounds


VOWELS = {"voxair": "u", "voxair_oh": "o", "voxair_ah": "a"}


def test_vowel_recordings_have_provenance_and_sing_at_their_roots():
    with ZipFile(session.BANK) as bank:
        index = json.loads(bank.read("index.json"))
        sources = json.loads(bank.read("sources.json"))
        assert "twang" in index
        for group, vowel in VOWELS.items():
            spec = sources["recordings"][group]
            assert spec["license"] == "CC-BY-4.0"
            assert spec["origin"] == "https://zenodo.org/records/1442513"
            assert sources["revisions"][spec["source"]] == "c48ab544e94e9788fec11be52b365026bb4a017c"
            assert [key for key, *_ in index[group]] == [60, 72, 77]
            assert len(spec["takes"]) == 3
            for (key, layer, file), (path, original, _) in zip(index[group], spec["takes"]):
                assert path == f"source/vocalset/f5_long_straight_{vowel}.wav"
                assert original == key and layer == 0
                y, sr = sf.read(BytesIO(bank.read(file)))
                assert sr == 44100 and len(y) > 2 * sr
                assert y[0] == y[-1] == 0
                assert np.std(y[:sr//20]) > .015
                assert .12 < np.std(y) < .16
                # Check the body of each note while allowing natural pitch motion.
                x = y[sr//5:sr]
                spectrum = np.abs(np.fft.rfft(x * np.hanning(len(x)), 131072))
                f0 = 440 * 2 ** ((key - 69) / 12)
                bins = np.arange(len(spectrum)) * sr / 131072
                nearby = abs(bins - f0) < .1 * f0
                peak = bins[nearby][np.argmax(spectrum[nearby])]
                assert spectrum[nearby].max() > .15 * spectrum.max()
                assert abs(1200 * np.log2(peak / f0)) < 27, file


@pytest.mark.parametrize("velocity,group", [
    (72, "voxair"), (73, "voxair_oh"), (92, "voxair_oh"), (93, "voxair_ah"),
])
def test_velocity_opens_the_same_singers_vowel(velocity, group):
    assert session.ROLE["voxair"] == "voxair"
    sr = 22050
    file = session._zones()[group][72][0][0]
    expected = session._wave(file, -2, sr)[:4000, 0] * (velocity/115.) ** 1.28
    notes = [(1., 4., 70, velocity)]
    y = sounds.render_notes("live:voxair", notes, .2, 1.5, sr)
    assert not y[:4410].any()
    np.testing.assert_allclose(y[4410:8410, 0], expected, atol=1e-6)
    assert not y[int(1.19 * sr):].any()


def test_expressive_vowel_repetition_is_smooth_and_repeatable():
    sr = 48000
    notes = [(0., 64, 67, .5, None), (.5, 64, 77, .45, None)]
    y = session.play("voxair", notes, sr, sr * 2, expressive=True)
    np.testing.assert_array_equal(y, session.play("voxair", notes, sr, sr * 2, expressive=True))
    assert np.isfinite(y).all() and .05 < abs(y).max() < .9
    assert np.std(y[sr//2:sr//2 + 480]) > .01
    assert not y[int(sr * 1.14):].any()


def test_older_bank_falls_back_to_acoustic_flute(monkeypatch):
    older = {name: keys for name, keys in session._zones().items() if name not in VOWELS}
    monkeypatch.setattr(session, "_zones", lambda: older)
    notes = [(0., 72, 68, .6, None)]
    np.testing.assert_array_equal(session.play("voxair", notes, 22050, 22050),
                                  session.play("flute", notes, 22050, 22050))
