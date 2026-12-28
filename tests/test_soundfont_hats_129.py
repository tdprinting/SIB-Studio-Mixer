"""Run the real drum SoundFont player using a temporary, single-tone test bank."""
import struct

import numpy as np
import pytest

from sib_studio.core.beatgen import drums, hi_hats, sounds


def _tone_bank(path):
    """One key-tracking sample on the standard percussion kit, bank 128."""
    def chunk(code, body):
        return code + struct.pack("<I", len(body)) + body + b"\x00"*(len(body) % 2)

    def records(fmt, *rows):
        return b"".join(struct.pack("<"+fmt, *row) for row in rows)

    sr = sounds.SF_RATE
    t = np.arange(3528)/sr
    tone = (.75*32767*np.sin(2*np.pi*3200*t)*np.sin(np.pi*t/.08)**2).astype("<i2")
    info = (b"INFO" + chunk(b"ifil", struct.pack("<HH", 2, 1))
            + chunk(b"isng", b"EMU8000\0") + chunk(b"INAM", b"SIB test kit\0\0"))
    samples = b"sdta" + chunk(b"smpl", tone.tobytes()+bytes(92))
    table = b"pdta" + b"".join([
        chunk(b"phdr", records("20sHHHIII", (b"Standard", 0, 128, 0, 0, 0, 0), (b"EOP", 0, 0, 1, 0, 0, 0))),
        chunk(b"pbag", records("HH", (0, 0), (1, 0))),
        chunk(b"pmod", bytes(10)),
        chunk(b"pgen", records("HH", (41, 0), (0, 0))),
        chunk(b"inst", records("20sH", (b"Test", 0), (b"EOI", 1))),
        chunk(b"ibag", records("HH", (0, 0), (1, 0))),
        chunk(b"imod", bytes(10)),
        chunk(b"igen", records("HH", (53, 0), (0, 0))),
        chunk(b"shdr", records("20sIIIIIBbHH",
                               (b"Tone", 0, len(tone), 8, len(tone)-8, sr, 42, 0, 0, 1),
                               (b"EOS", 0, 0, 0, 0, 0, 0, 0, 0, 0))),
    ])
    path.write_bytes(chunk(b"RIFF", b"sfbk"+b"".join(chunk(b"LIST", v) for v in (info, samples, table))))


@pytest.mark.parametrize("rate,mode", [(24000, "down"), (44100, "up"), (48000, "down")])
def test_soundfont_hat_roll_pitch_and_timing(rate, mode, tmp_path, monkeypatch):
    pytest.importorskip("tinysoundfont")
    path = tmp_path/"test.sf2"
    _tone_bank(path)
    monkeypatch.setattr(sounds, "soundfont_path", lambda: str(path))
    monkeypatch.setattr(sounds.SoundFontBank, "_inst", None)
    assert sounds.have_soundfont()
    hits = [(0., "hat", 93), (14., "openhat", 80), (22., "kick", 111), (26., "hat", 93)]
    hits.extend((22+2*j/3, "hat", 93) for j in range(3))
    sw = drums.swing_for({"swing": .4, "rhythm": {"groove_version": 2}})
    step = 15./66.5
    def render(pitch, **options):
        return sounds.render_drums("standard", hits, step, 32*step, rate, sw, hat_pitch=pitch, **options)
    tuned, plain = render(mode), render("flat")
    offset = round(16*step*rate)
    part = render(mode, window=(16, 32))["hat"]
    shifts = hi_hats.roll_pitches(hits, sw, mode)
    for other in ("openhat", "kick"):
        np.testing.assert_array_equal(tuned[other], plain[other])
    for t, key, _ in drums.swing_hits(hits, sw):
        if key != "hat":
            continue
        i = int(t*step*rate)
        n = round(.139*rate)
        attack = tuned[key][i:i+n]
        assert np.max(abs(attack)) > .01
        pitch = np.argmax(abs(np.fft.rfft(attack[:, 0], n=rate)))
        assert pitch == pytest.approx(3200*2**(shifts.get(t, 0)/12.), abs=1.)
        if t in shifts:
            np.testing.assert_array_equal(attack, part[i-offset:i-offset+n])
            reference = plain[key][i:i+n]
            assert np.sum(attack**2)/np.sum(reference**2) == pytest.approx(1., abs=.02)


def test_soundfont_drum_retrigger_keeps_the_second_attack(tmp_path):
    pytest.importorskip("tinysoundfont")
    path = tmp_path/"test.sf2"
    _tone_bank(path)
    bank = sounds.SoundFontBank(str(path))
    hits = [(.19, 36, 93, .2), (.005, 36, 93, .2), (.055, 42, 73, .2)]
    rendered = bank.render(hits, .34, 128, 0, drums=True, tail_s=.1)
    i, n = round(.19*sounds.SF_RATE), round(.098*sounds.SF_RATE)
    solo = bank.render(hits[:1], .34, 128, 0, drums=True, tail_s=.1)
    assert np.max(abs(solo[i:i+n])) > .01
    np.testing.assert_array_equal(rendered[i:i+n], solo[i:i+n])
