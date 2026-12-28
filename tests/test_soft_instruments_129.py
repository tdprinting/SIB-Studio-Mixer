"""Muted hammers, moving vowels and brass retain their pitch and dynamics in mono."""
import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, producer, session, sounds


@pytest.mark.parametrize("sr", [12000, 44100, 48000])
def test_felt_uses_the_quiet_hammer_without_changing_the_recording(sr):
    assert "felt" not in session.INSTRUMENTS and "live:felt" in dict(sounds.catalog())
    def play(name, v=90):
        return session.play(name, [(0., 69, v, .48, None)], sr, sr, True, True, align=True)
    original = play("grand")
    quiet = play("felt", 56)
    muted = play("felt")
    np.testing.assert_array_equal(play("grand"), original)
    np.testing.assert_array_equal(play("felt"), muted)
    assert np.isfinite(muted).all() and muted.dtype == np.float32 and muted.shape == (sr, 2)
    assert not muted[0].any() and not muted[-1].any()
    assert np.max(abs(muted)) < np.max(abs(original)) < 1.
    assert np.std(muted) > 1.6*np.std(quiet)
    def attack(x):
        return np.std(x[:int(.008*sr)])/np.std(x[int(.01*sr):int(.08*sr)])
    assert attack(quiet) < attack(muted) < .6*attack(original)
    p = np.abs(np.fft.rfft(muted.mean(axis=1)))**2
    reference = np.abs(np.fft.rfft(original.mean(axis=1)))**2
    assert abs(np.argmax(p)-440) <= 1
    assert p[2100:].sum()/p.sum() < .15*reference[2100:].sum()/reference.sum()


@pytest.mark.parametrize("name", ["velvet", "halo"])
def test_low_stabs_and_sustains_fit_a_channel_for_all_three_attacks(name):
    for midi in (24, 29, 34, 38, 43, 48, 56, 63, 69, 78, 86):
        for take in range(3):
            note = sounds.synth_note_stereo(name, midi, .43, 127, 24000, seed=take)
            assert .25 < np.max(abs(note)) < .96
            assert np.std(note.mean(axis=1)) > .91*np.std(note)


def test_hybrid_instruments_are_automatic_excludable_and_editable(tmp_path):
    band = {"melody": "live:felt", "chords": "synth:halo", "counter": "synth:velvet"}
    for idea in ("psychedelic trap", "atmospheric rap", "after hours", "Travis Scott type beat"):
        sounds_used = set()
        for i in range(48):
            p = E.make_plan(idea, seed=i, length="loop")
            sounds_used.update(p["sounds"].values())
            q = E.make_plan(idea+", without felt piano, synth brass or pads", seed=i, length="loop")
            assert not set(band.values()).intersection(q["sounds"].values())
        assert set(band.values()) <= sounds_used
    text = "late night rap, Velvet Brass replies, Halo Pad chords and felt grand on lead"
    p = E.make_plan(text, seed=23, length="loop8")
    dry = producer.change_instruments(p, "acoustic")
    assert all(dry["sounds"][k].startswith("live:") for k in band)
    for q in (p, E.deserialize_plan(E.serializable_plan(p)), E.reroll(p, "bass"),
              producer.change_instruments(dry, "restore")):
        assert {part: q["sounds"][part] for part in band} == band
    midi = tmp_path / "Soft instruments.mid"
    E.write_midi(p, midi)
    raw = midi.read_bytes()
    for channel, gm in enumerate((91, 0, 62), 1):
        assert bytes((0xc0+channel, gm)) in raw
