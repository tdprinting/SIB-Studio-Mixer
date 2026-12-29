"""The portable GM player must work with just the checked-in bank and local audio libraries."""
from hashlib import sha256
import json
import socket
import subprocess
from zipfile import ZipFile

import numpy as np
import pytest

from sib_studio.core.beatgen import gm_bank as gm


RATES = (16000, 24000, 44100)
NOTICE_SHA256 = "5ad8d737e13c7f01f5b9674872a82a92b4ba253603e8ed14b9db12293550b4b9"


def test_bank_contents_and_license():
    assert gm.installed()
    assert set(gm.GM_NAMES) == set(range(128))
    assert set(gm.KIT_NAMES) == {0, 8, 16, 24, 25}
    assert gm.preset_name(0, 0) == "Grand Piano"
    assert gm.preset_name(128, 25) == "TR-808"
    assert not gm.available(1, 0)
    with pytest.raises(ValueError):
        gm.render([], .1, 16000, bank=1)
    assert gm.BANK.stat().st_size < 40_000_000
    with ZipFile(gm.BANK) as z:
        notice = z.read(gm.LICENSE.name)
        assert sha256(notice).hexdigest() == NOTICE_SHA256
        assert z.read(gm.CREDITS.name).endswith(notice)
        # Git can translate newlines in standalone text files on Windows.
        assert gm.LICENSE.read_bytes().replace(b"\r\n", b"\n") == notice.replace(b"\r\n", b"\n")
        assert gm.CREDITS.read_bytes().replace(b"\r\n", b"\n").endswith(notice.replace(b"\r\n", b"\n"))
        groups = json.loads(z.read("packs.json"))
        assert len(groups) == 1104
        assert set(groups) == {f for f in z.namelist() if f.endswith(".ogg")}
        referenced = set()
        for slot in json.loads(z.read("index.json"))["names"]:
            rows = json.loads(z.read(slot+".json"))
            assert rows
            referenced.update(f"gm/{row[4]}.ogg" for row in rows)
        assert referenced == set(groups)


@pytest.mark.parametrize("sr", RATES)
def test_every_gm_program_and_kit_offline(monkeypatch, sr):
    def external(*args, **kwargs):
        pytest.fail("GM playback attempted to use a process or network")
    monkeypatch.setattr(socket.socket, "connect", external)
    monkeypatch.setattr(socket, "create_connection", external)
    monkeypatch.setattr(subprocess, "Popen", external)
    gm.clear_cache()
    for bank, presets in ((0, range(128)), (128, (0, 8, 16, 24, 25))):
        for preset in presets:
            events = ([(.025, 36, 96, .2), (.225, 38, 96, .2), (.425, 42, 96, .2)]
                      if bank else [(.025, 60, 96, .4)])
            a = gm.render(events, .5, sr, bank, preset, drums=bank == 128)
            assert a.shape == (sr*3, 2) and a.dtype == np.float32
            assert not a[:int(.025*sr)].any()
            assert np.isfinite(a).all()
            assert .001 < np.max(np.abs(a)) < 1., (sr, bank, preset)
            assert gm._cache_bytes <= 8*1024**2
    assert gm._cache_bytes == sum(x.nbytes for x in gm._cache.values())
    gm.clear_cache()
    assert not gm._cache and not gm._cache_bytes


def test_all_gm_percussion_keys_and_chokes():
    sr = 16000
    for kit in gm.KIT_NAMES:
        for key in range(35, 82):
            hit = gm.render([(0, key, 110, .2)], .15, sr, 128, kit, True, tail_s=0)
            assert np.max(np.abs(hit)) > .001, (kit, key)
        # Subtract the pedal-only render; the open hat should have faded out.
        opened, pedal = (0., 46, 110, .2), (.09, 44, 110, .2)
        def drums(events):
            return gm.render(events, .4, sr, preset=kit, drums=True, tail_s=0)
        residual = drums([pedal, opened]) - drums([pedal])
        assert np.max(np.abs(residual[:int(.09*sr)])) > .01
        assert not residual[int(.10*sr):].any()


@pytest.mark.parametrize("sr", RATES)
def test_sustain_pitch_velocity_and_gate(sr):
    def play(note, velocity, length):
        return gm.render([(0, note, velocity, length)], 2.2, sr, preset=79, tail_s=.2)

    for key, hz in ((69, 440.), (81, 880.)):
        held = play(key, 105, 2.1)
        # Compare the early note with the sustained loop across render blocks.
        for start in (.45, 1.5):
            y = held[round(start*sr):round(start*sr)+sr//2].mean(axis=1)
            assert np.sqrt(np.mean(y**2)) > .001
            spectrum = np.abs(np.fft.rfft(y*np.hanning(len(y)), sr))
            assert abs(spectrum.argmax()-hz) < hz*.012
        soft = play(key, 45, 2.1)
        assert np.linalg.norm(soft) < .7*np.linalg.norm(held)
        short = play(key, 105, .2)
        np.testing.assert_allclose(short[:int(.18*sr)], held[:int(.18*sr)], atol=1.e-6)
        assert np.max(np.abs(short[int(.20*sr):int(.21*sr)])) > .0001
        assert np.max(np.abs(short[sr:])) < .001


def test_piano_uses_recorded_velocity_layers_and_keeps_very_soft_keys_playable():
    piano = gm._zones(0, 0)
    soft = gm._select(piano, 60, 1, False)
    loud = gm._select(piano, 60, 120, False)
    assert soft and loud
    assert {z.sample for z in soft}.isdisjoint(z.sample for z in loud)
    peaks = []
    for velocity in (1, 40, 80, 120):
        note = gm.render([(0, 60, velocity, .3)], .3, 16000, tail_s=0)
        peaks.append(float(np.max(np.abs(note))))
    assert 0 < peaks[0] < peaks[1] < peaks[2] < peaks[3]


def test_vorbis_seam_matches_the_step_into_the_original_loop():
    zone = gm._select(gm._zones(0, 79), 69, 105, False)[0]
    step = zone.rate/16000 * 2**(((69-zone.root)*100+zone.tune)/1200.)
    x = gm._sample(zone, step)
    assert not x.flags.writeable and 1 < zone.loop < zone.end <= len(x)
    # Keep the original period. The final pre-wrap sample has been blended
    # to the phase of the frame just before the original loop starts.
    assert x[zone.end-1] == pytest.approx(x[zone.loop-1], abs=1.e-6)


def test_wrap_interpolates_across_the_loop_not_into_the_tail():
    # Loop [2, 5) has three frames. Sentinel frames make an off-by-one audible.
    x = np.array([0, 1, 2, 3, 4, 99, 99], np.float32)
    pos = np.array([1., 3.75, 4., 4.5, 5., 8., 11.25])
    np.testing.assert_array_equal(gm._interpolate(x, pos, 2, 5), [1., 3.75, 4., 3., 2., 2., 2.25])


def test_repeated_notes_keep_independent_gates_and_buffer_ends(monkeypatch):
    events = [(.6, 69, 95, .7), (0, 69, 95, .7), (.25, 69, 95, .15), (.92, 69, 95, .7)]
    def render(rows):
        return gm.render(rows, 1., 24000, preset=79, tail_s=0)
    individual = sum(render([event]) for event in events)
    calls = []
    voice = gm._voice
    def track(out, starts, *args):
        calls.append(len(starts))
        voice(out, starts, *args)
    monkeypatch.setattr(gm, "_voice", track)
    together = render(events)
    assert sorted(calls) == [1, 3]
    np.testing.assert_allclose(together, individual, atol=1.e-6)
    assert not together[-1].any()


def test_mobile_split_is_lazy_and_matches_native(tmp_path, monkeypatch):
    events = [(0., 60, 100, .4), (.12, 64, 85, .2), (.3, 60, 100, .4)]
    native = gm.render(events, .8, 24000)
    assert not np.array_equal(native[:, 0], native[:, 1])
    packs = tmp_path / "packs"
    with ZipFile(tmp_path / "engine.zip", "w") as engine:
        groups = gm.split_packs(engine, packs)
    mobile = tmp_path / gm.BANK.name
    with ZipFile(tmp_path / "engine.zip") as engine:
        mobile.write_bytes(engine.read("sib_studio/data/"+mobile.name))
        notice = engine.read("sib_studio/data/"+gm.LICENSE.name)
    assert sha256(notice).hexdigest() == NOTICE_SHA256
    assert (tmp_path / gm.CREDITS.name).read_bytes().endswith(notice)
    assert mobile.stat().st_size < 500_000
    with ZipFile(mobile) as mini:
        assert mini.read(gm.LICENSE.name) == notice
        assert not any(name.endswith(".ogg") for name in mini.namelist())
    for group in set(groups.values()):
        pack = packs / (group+".zip")
        assert pack.stat().st_size < 1_100_000
        with ZipFile(pack) as z:
            assert z.read(gm.LICENSE.name) == notice
            assert {f for f in z.namelist() if f.endswith(".ogg")} == {
                file for file, name in groups.items() if name == group}
    requested = []
    def read(file):
        requested.append(file)
        with ZipFile(packs / (groups[file]+".zip")) as z:
            return z.read(file)
    monkeypatch.setattr(gm, "BANK", mobile)
    gm.set_reader(read)
    try:
        assert gm._names() == (gm.GM_NAMES, gm.KIT_NAMES)
        assert not gm.render([], .1, 24000).any()
        assert not requested
        np.testing.assert_array_equal(gm.render(events, .8, 24000), native)
        assert 0 < len(requested) < 12
        reads = len(requested)
        np.testing.assert_array_equal(gm.render(events, .8, 24000), native)
        assert len(requested) == reads
    finally:
        gm.set_reader()
