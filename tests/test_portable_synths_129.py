"""Offline catalog, operator voices and the five on-demand Surge instruments."""
import json
from zipfile import ZipFile

import numpy as np
import pytest

from sib_studio.core.beatgen import portable_synths as bank, sounds


IDS = [f"dexed:{i}" for i in range(32)]+["surge:"+name for name in sounds.SURGE_RECIPES]


def pitch(audio, sr):
    mid = audio.mean(axis=1)
    return np.argmax(abs(np.fft.rfft(mid*np.hanning(len(mid)), n=sr)))


def test_ids_are_the_desktop_catalog_and_only_those_ids():
    assert [patch.name for patch in bank.FM_PATCHES] == sounds.DEXED_NAMES
    assert len(IDS) == 37 and all(map(bank.can_play, IDS))
    for sid in ("dexed:-1", "dexed:32", "dexed:3.0", "surge:", "surge:piano", "live:pad", None):
        assert not bank.can_play(sid)
    with pytest.raises(ValueError):
        bank.render("dexed:32", [], 16000, 32)


@pytest.mark.parametrize("sid", IDS)
@pytest.mark.parametrize("sr", [16000, 24000, 44100])
def test_portable_notes_are_pitched_velocity_sensitive_and_repeatable(sid, sr):
    at = sr//16
    gate = sr//2
    frames = 2*sr
    def note(v):
        return bank.render(sid, [(.0625, 69, v, .5, None)], sr, frames)
    x = note(115)
    assert x.shape == (frames, 2) and x.dtype == np.float32 and np.isfinite(x).all()
    assert not x[:at+1].any() and not x[-1].any()
    assert .12 < np.max(abs(x)) < .95
    direct = x[at:at+gate]
    assert np.std(direct) > 1.8*np.std(note(50)[at:at+gate]) > .01
    assert np.std(direct.mean(axis=1)) > .80*np.std(direct)
    if sid == "dexed:31":  # Take Off is a rising engine, intentionally sweeping.
        assert pitch(direct[:sr//8], sr) < pitch(direct[-sr//8:], sr)
    else:
        assert abs(pitch(direct, sr)-440) <= 1
    np.testing.assert_array_equal(x, note(115))


@pytest.mark.parametrize("sid", ["dexed:30", "dexed:31"])
def test_effects_leave_headroom_for_loud_noise_bursts(sid):
    for midi in (47, 72, 89):
        audio = bank.render(sid, [(0., midi, 127, .45)], 16000, 15000)
        assert .3 < np.max(abs(audio)) < .95


def test_surge_uses_the_index_without_opening_other_mobile_packs(tmp_path, monkeypatch):
    assert bank.BANK.stat().st_size < 40*1024*1024
    mini = tmp_path/bank.BANK.name
    with ZipFile(bank.BANK) as source, ZipFile(mini, "w") as dest:
        groups = json.loads(source.read("index.json"))
        assert set(groups) == set(sounds.SURGE_RECIPES)
        names = set(source.namelist())
        for group, rows in groups.items():
            assert len({k for k, _, _ in rows}) >= 12
            for key in {k for k, _, _ in rows}:
                assert len({v for k, v, _ in rows if k == key}) >= 2
            assert all(f in names and f.startswith(f"studio-synths/{group}/") for _, _, f in rows)
        for name in names:
            if not name.endswith(".flac"):
                dest.writestr(name, source.read(name))
    reads = []
    full = bank.BANK
    def fetch(file):
        reads.append(file)
        with ZipFile(full) as z:
            return z.read(file)
    monkeypatch.setattr(bank, "BANK", mini)
    monkeypatch.setattr(bank, "_sample_bytes", fetch)
    bank._index.cache_clear()
    bank._wave.cache_clear()
    try:
        assert all(map(bank.can_play, IDS)) and not reads
        bank.render("dexed:10", [(0., 69, 92, .14)], 16000, 4800)
        assert not reads
        for v in (54, 114, 54):
            bank.render("surge:lead", [(0., 61, v, .14)], 16000, 4800)
        assert len(reads) == len(set(reads)) == 2
        assert all(name.startswith("studio-synths/lead/") for name in reads)
    finally:
        bank._index.cache_clear()
        bank._wave.cache_clear()


@pytest.mark.parametrize("sid", ["dexed:14", "surge:bass"])
def test_numeric_glide_reaches_target_through_the_release(sid):
    sr = 16000
    x = bank.render(sid, [(0., 57, 100, .40, 69)], sr, sr)
    assert abs(pitch(x[800:4000], sr)-220) <= 1
    assert abs(pitch(x[6400:7360], sr)-440) <= 1


def test_whine_portamento_joins_connected_notes_only():
    sr = 16000
    x = bank.render("surge:whine", [(0., 57, 105, .2), (.2, 69, 105, .4)], sr, sr)
    assert np.max(abs(np.diff(x[3198:3300], axis=0))) < .05
    assert 220 < pitch(x[3400:3940], sr) < 330
    assert abs(pitch(x[5500:8000], sr)-440) <= 1
    gap = bank.render("surge:whine", [(0., 57, 105, .14), (.4, 69, 105, .4)], sr, sr)
    assert abs(pitch(gap[6500:7140], sr)-440) <= 1


@pytest.mark.parametrize("name", ["pad", "lead", "whine", "bass"])
def test_a_held_surge_note_loops_the_body_and_never_restarts_the_attack(name):
    sr = 16000
    rows = bank._index()[0][name]
    root, _, file = min(rows, key=lambda row: (abs(row[0]-69), abs(row[1]-114)))
    wave, loop = bank._wave(file, 69-root, sr)
    edge = len(wave)
    x = bank.render("surge:"+name, [(0., 69, 114, edge/sr+.30)], sr, edge+sr//2)
    assert loop > sr//2
    assert np.std(x[edge:edge+1600]) > .04
    assert abs(pitch(x[edge-1600:edge+1600], sr)-440) <= 1
    # The repeat joins two consecutive samples of the crossfaded source.
    np.testing.assert_allclose(x[edge-1:edge+1], x[edge-loop-1:edge-loop+1], atol=1.e-6)
