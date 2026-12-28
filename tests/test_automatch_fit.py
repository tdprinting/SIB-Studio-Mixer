"""Auto-Match fits the vocals to the beat and never changes the beat."""
import copy
import os
import tempfile

import numpy as np
from scipy import signal

from sib_studio.core import automatch
from sib_studio.core.audio_io import save_audio
from sib_studio.core.project import Project

SR = 44100


def _beat(gap=(2700, 3500), dark=False, seconds=8):
    """Noise beat with a kick every beat, a hole in the spectrum (the vocal pocket) and optionally a dark top."""
    rng = np.random.default_rng(1)
    n = seconds * SR
    x = rng.standard_normal(n) * 0.1
    x = signal.sosfilt(signal.butter(4, gap, "bandstop", fs=SR, output="sos"), x)
    if dark:
        x = signal.sosfilt(signal.butter(8, 7000, "lowpass", fs=SR, output="sos"), x)
    t = np.arange(4000) / SR
    for k in range(0, n - 4000, SR * 60 // 90):
        x[k:k + 4000] += 0.6 * np.sin(2 * np.pi * 55 * t) * np.exp(-t * 15)
    return np.stack([x, x], 1).astype(np.float32)


def _vocal(seconds=8):
    t = np.arange(seconds * SR) / SR
    v = 0.25 * np.sin(2 * np.pi * (200 + 5 * np.sin(2 * np.pi * 5 * t)) * t)
    v += 0.05 * np.sin(2 * np.pi * 3000 * t) + 0.02 * np.random.default_rng(2).standard_normal(len(t))
    v *= (np.sin(2 * np.pi * 2 * t) > -0.2)
    return v.astype(np.float32)


def _project(d, beat):
    save_audio(os.path.join(d, "beat.wav"), beat, SR)
    save_audio(os.path.join(d, "v.wav"), _vocal(), SR)
    p = Project("Fit", SR, folder=os.path.join(d, "proj"))
    bt = p.add_track("Beat", "beat")
    p.import_audio_to_track(os.path.join(d, "beat.wav"), bt)
    lead = p.add_track("Lead", "vocal", "Lead")
    p.import_audio_to_track(os.path.join(d, "v.wav"), lead)
    return p, bt, lead


def test_beat_is_never_changed_and_vocal_lands_in_the_pocket():
    with tempfile.TemporaryDirectory() as d:
        p, bt, lead = _project(d, _beat(gap=(2700, 3500)))
        before = (copy.deepcopy(bt.fx), bt.volume_db, bt.pan, [(c.start, c.length) for c in bt.clips])
        rep = automatch.auto_match(p)
        assert (bt.fx, bt.volume_db, bt.pan, [(c.start, c.length) for c in bt.clips]) == before
        assert not any(e["id"] == "beat_carve" and e["enabled"] for e in bt.fx)   # off by default
        eq = next(e for e in lead.fx if e["id"] == "eq")["params"]
        assert 2600 <= eq["presence_freq"] <= 3600, eq["presence_freq"]   # boost sits in the beat's hole
        assert any("Fit to beat" in c for c in rep["changes"])


def test_dark_beat_softens_the_vocal_top_end():
    with tempfile.TemporaryDirectory() as d:
        p, bt, lead = _project(d, _beat(dark=True))
        rep = automatch.auto_match(p)
        assert rep["pocket"]["rolloff_hz"] < 13000 and rep["pocket"]["tilt"] < 0
        eq = next(e for e in lead.fx if e["id"] == "eq")["params"]
        assert eq["lpf_on"] and 9000 <= eq["lpf_freq"] <= 18000


def test_fit_can_be_turned_off_and_old_carve_argument_still_works():
    with tempfile.TemporaryDirectory() as d:
        p, bt, lead = _project(d, _beat())
        rep = automatch.auto_match(p, fit_to_beat=False, carve=True)
        assert "pocket" not in rep and not any(e["id"] == "beat_carve" and e["enabled"] for e in bt.fx)
