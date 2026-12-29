"""Preview ownership and desktop click timing, without opening an audio device."""
import numpy as np
import pytest

from sib_studio.core.beatgen import drums, sounds
from sib_studio.gui.audio_engine import AudioEngine


@pytest.mark.parametrize("sr", [24000, 44100, 48000])
def test_anticipated_hat_keeps_attack_phase_triplet_and_round_robin(sr):
    step = 15 / 137.25
    swing = drums.swing_for({"swing": .32, "rhythm": {"groove_version": 2}})
    hits = [(t, "hat", 93) for t in (3, 8, 15.99653, 16 + 2/3, 16 + 4/3, 19)]
    whole = sounds.render_drums("sib", hits, step, 32*step, sr, swing)["hat"]
    part = sounds.render_drums("sib", hits[::-1], step, 16*step, sr, swing, window=(16, 32))["hat"]
    origin = round(16*step*sr)
    assert whole[origin:origin + sr//100].any()
    np.testing.assert_array_equal(part, whole[origin:origin + len(part)])


def test_only_the_selected_bars_strokes_sound_even_in_the_release_tail():
    sr, step = 24000, 15/144
    # The previous snare would still be ringing; the next clap anticipates beat one.
    hits = [(15.919, "snare", 127), (15.921, "hat", 127),
            (31.919, "kick", 127), (31.921, "clap", 127), (32, "hat", 127)]
    samples = {v: np.arange(1, 481, dtype="f") for _, v, _ in hits}
    part = sounds.render_drums("ref", hits, step, 16*step, sr, samples=samples, window=(16, 32))
    assert set(part) == {"hat", "kick"}
    origin = round(16*step*sr)
    for t, voice, _ in hits[1:3]:
        i = int(t*step*sr) - origin
        expected = np.zeros(len(part[voice]), "f")
        expected[max(0, i):i+480] = samples[voice][max(0, -i):]
        np.testing.assert_array_equal(part[voice][:, 0], expected)


def test_excluding_the_next_pickup_does_not_retime_the_last_roll():
    sr, step = 24000, 15/130
    swing = drums.swing_for({"swing": .32, "rhythm": {"groove_version": 2}})
    hits = [(t, "hat", 120) for t in (30, 30 + 2/3, 30 + 4/3, 31.94)]
    samples = {"hat": np.ones(1, "f")}
    whole = sounds.render_drums("ref", hits, step, 32*step, sr, swing, samples)["hat"]
    part = sounds.render_drums("ref", hits, step, 16*step, sr, swing, samples, window=(16, 32))["hat"]
    frames = np.flatnonzero(whole[:, 0])
    assert len(frames) == 4
    np.testing.assert_array_equal(np.flatnonzero(part[:, 0]) + round(16*step*sr), frames[:3])


def _engine(sr, bpm, origin):
    e = AudioEngine()
    e.configure(sr=sr)
    e.bpm, e.beat_offset = bpm, origin
    # Distinct accents and short tails reveal doubled or truncated callbacks.
    e._click_hi = np.array([.75, .5, .25], "f")
    e._click_lo = np.array([.375, .25, .125], "f")
    return e


def _frame(e, beat):
    return round(e.beat_offset + beat * 60 * e.sr / e.bpm)


def _clicks(e, first, end):
    expected = np.zeros(_frame(e, end) - _frame(e, first), "f")
    for k in range(first, end):
        i = _frame(e, k) - _frame(e, first)
        expected[i:i+3] = e._click_hi if k % e.beats_per_bar == 0 else e._click_lo
    return expected


def _play(e, count, block):
    out = np.empty((count, 2), "f")
    for start in range(0, count, block):
        buf = out[start:start+block]
        e._out_cb(buf, len(buf), None, None)
    assert e.error is None
    np.testing.assert_array_equal(out[:, 0], out[:, 1])
    return out[:, 0]


@pytest.mark.parametrize("sr,bpm,block,origin,first", [
    (44100, 136, 512, 0, 0), (44100, 152, 512, 713, 0), (44100, 143, 257, 713, 4),
    (48000, 137.25, 64, 1234, 8), (24000, 143, 997, 91, 4),
])
def test_clicks_follow_absolute_frames_through_seek_and_loop(sr, bpm, block, origin, first):
    e = _engine(sr, bpm, origin)
    e.playing = e.metronome = True
    e.metronome_rec_only = False
    e.pos = origin
    _play(e, 1, block)  # Leave a click tail pending across the seek.
    start, end = _frame(e, first), _frame(e, first + 8)
    e.set_loop((start, end), True)
    e.seek(start)
    cycle = _clicks(e, first, first + 8)
    np.testing.assert_array_equal(_play(e, 2*len(cycle), block), np.tile(cycle, 2))
    assert e.pos == start
    e.seek(start + 1)
    assert not _play(e, block, block).any()


@pytest.mark.parametrize("sr,bpm,block,origin,beat,bars", [
    (44100, 136, 512, 0, 0, 1), (44100, 143, 257, 971, 4, 2),
    (48000, 143, 128, 713, 8, 1), (24000, 137.25, 997, 1234, 12, 1),
])
def test_count_in_uses_absolute_grid_and_stops_at_record_start(monkeypatch, sr, bpm, block,
                                                             origin, beat, bars):
    e = _engine(sr, bpm, origin)
    monkeypatch.setattr(e, "_open", lambda need_input: None)
    monkeypatch.setattr(e, "_begin_capture", lambda: None)
    e.record(_frame(e, beat), count_in_bars=bars)
    first = beat - bars*e.beats_per_bar
    assert e.pos == _frame(e, first)
    assert e.rec_start == _frame(e, beat)
    expected = _clicks(e, first, beat)
    np.testing.assert_array_equal(_play(e, len(expected) + block, block), np.pad(expected, (0, block)))
    assert not e.counting_in
