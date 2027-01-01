"""Automatic short Session brass calls. Never write extra notes or replace a player."""
import numpy as np
import pytest

from sib_studio.core.beatgen import director_horns as H, director_score, recorded_tone as R, session, sounds


def song(**changes):
    return dict(dict(style="rage", palette="session", design=dict(session_mix=1),
                     director=dict(version=1, mode="pulse", signature="brass", brass_touch=1),
                     idea="Short brass stabs, open trumpet lead, distorted synth chords",
                     sounds=dict(melody="live:brass", chords="synth:lead", counter="live:sax")), **changes)


def test_only_fresh_automatic_calls():
    p = song()
    assert R.alignment(p, "melody") == R.BRASS_PUSH
    assert R.alignment(p, "chords") == R.BRASS_DRIVE
    assert H.voice(p, "counter") is None
    assert H.voice(song(style="trap"), "melody") == R.BRASS_TOUCH
    assert H.voice(song(idea="short brass stabs"), "chords") is None
    assert H.voice(song(idea="soft open trumpet"), "melody") is None
    assert H.voice(song(sounds=dict(melody="live:trumpet")), "melody") is None
    assert H.voice(song(sounds=dict(melody="live:sax")), "melody") is None
    for changes in (dict(style="westcoast"), dict(style="boombap"), dict(palette="acoustic"),
                    dict(director=None), dict(humanize=0.), dict(density="original"), dict(direction="switch"),
                    dict(reference={"bpm": 92}), dict(vocal_fit=True), dict(custom_sections=[1]),
                    dict(design=dict(session_mix=0)), dict(instrument_clip=dict(enabled=True)),
                    dict(edited_parts=["melody","chords"]), dict(treatment=dict(enabled=False)),
                    dict(design=dict(session_mix=1, sends=dict(dry=["melody","chords"]))),
                    dict(design=dict(session_mix=1, sends=dict(room="off")))):
        for part in ("melody", "chords"):
            assert H.voice(song(**changes), part) is None
    for change in (dict(version=0), dict(mode="classic"), dict(signature="jazz"), dict(preserve=True),
                   dict(brass_touch=True), dict(brass_touch=2), dict(brass_touch=None)):
        assert H.voice(song(director=dict(p["director"], **change)), "melody") is None
    for val in (True, 0, 2, "1"):
        with pytest.raises(ValueError, match="brass"):
            director_score.check(dict(p["director"], brass_touch=val))


def bank(sr):
    t = np.arange(round(.36*sr), dtype=np.float32)/sr
    samples = {}
    index = {"brass": {}}
    for root in (57, 69):
        index["brass"][root] = {}
        for layer in (0, 1):
            phase = 2*np.pi*(220 if root == 57 else 440)*t
            x = (.18*np.sin(phase)+(.065 if layer else .003)*np.sin(6*phase))*np.minimum(t*100, 1.)
            file = f"{root}-{layer}"
            samples[file] = np.stack([x, x], axis=1).astype(np.float32)
            samples[file].setflags(write=False)
            index["brass"][root][layer] = [file]
    return index, samples


@pytest.mark.parametrize("sr", [16000, 24000, 44100, 48000])
def test_take_pressure_peak_mono_and_no_bank_mutation(sr):
    index, samples = bank(sr)
    def read(file, shift, rate):
        assert not shift and rate == sr
        return samples[file]
    x = samples['69-0'][:round(.18*sr)]
    def play(i, push):
        return H.call(x, sr, 74, 69, i, push, index, read)
    p, light = play(2, True), play(2, False)
    assert np.array_equal(p, play(2, True)) and not np.array_equal(p, play(3, True))
    for y in (p, light, H.drive(x, sr, 80)):
        assert y.shape == x.shape and y.dtype == np.float32 and np.isfinite(y).all()
        assert np.array_equal(y[:, 0], y[:, 1])
        assert np.max(abs(y)) <= 1.121*np.max(abs(x))
        assert np.all(y[0] == 0.)
    def tone(y, frequency):
        return abs(y[:, 0] @ np.exp(2j*np.pi*frequency*np.arange(len(y))/sr))
    assert tone(p, 220) > 4.*tone(light, 220)
    assert tone(light, 2640) > 1.5*tone(x, 2640)
    assert not H.call(x*0., sr, 100, 69, 0, False, index, read).any()


def test_history_chooses_the_same_take_and_honors_skips(monkeypatch):
    sr = 24000
    index, samples = bank(sr)
    monkeypatch.setattr(session, "_players", lambda: index)
    monkeypatch.setattr(session, "_wave", lambda file, shift, rate: samples[file])
    notes = [(0., 69, 82, .105, None), (.5, 69, 82, .11, None)]
    def run(**opts):
        return session.play("brass", notes, sr, sr, expressive=True, align=R.BRASS_PUSH, **opts)
    later = run(first=1)
    assert not later[:sr//2].any()
    np.testing.assert_array_equal(run()[sr//2:], later[sr//2:])
    np.testing.assert_array_equal(run(skip=(0,)), later)
    assert not run(skip=(0, 1)).any()


def test_drive_requires_the_selected_synth_and_preserves_other_synths():
    sr = 24000
    def note(sound, align):
        return sounds.render_notes(sound, [(0., 3., 57, 74)], .12, .6, sr, align=align)
    plain, driven = note("synth:lead", False), note("synth:lead", R.BRASS_DRIVE)
    assert np.array_equal(driven, note("synth:lead", R.BRASS_DRIVE))
    assert not np.array_equal(plain, driven)
    assert np.max(np.abs(driven)) <= 1.121*np.max(np.abs(plain))
    assert np.array_equal(note("synth:pad", False), note("synth:pad", R.BRASS_DRIVE))
