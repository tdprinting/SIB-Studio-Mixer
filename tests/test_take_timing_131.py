"""Synthetic recordings with an eighth-note pickup, a plucked attack and polarity reversal."""
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core import vocal_analysis, vocal_fit, vocal_timing
from sib_studio.core.beatgen import humming, instrument, sketching, tapping
from test_humming import _hum
from test_instrument_clip_121 import PITCHES, pluck
from test_tapping import _room
from test_vocal_analysis_130 import _take


@pytest.mark.parametrize("level,start", [(.04, .37), (.13, .37), (.09, .005)])
def test_repeated_vocal_accent_after_a_pickup_lands_on_bar_one(level, start):
    pitches = [57, 62, None, 65, None, 59, None, None]*4
    gains = [level, .35, 0, .21, 0, .2, 0, 0]*4
    x, sr = _take(pitches, spacing=.25, held=.205, pickup=start, loudness=gains)
    analysis = vocal_analysis.analyze(x, sr, bpm_hint=120)
    take = SimpleNamespace(sr=sr, bpm=120, time_sig=4, beat_offset_s=-.187)
    clock = vocal_timing.beat_clock(take, analysis, use_project=False, bpm=120)
    assert clock.pad + start + .25 == pytest.approx(clock.bar, abs=.012)
    bars, pitch = vocal_fit._map(analysis, clock)
    form = vocal_fit._form(take, bars, pitch, clock)
    assert form[0][:2] == ["Intro", 1]
    assert bars[0][2] & (1 << 14) and bars[1][1] & 1
    placed = vocal_timing.place(analysis, clock, sr, len(x))
    stereo = np.column_stack((x, .7*x))
    np.testing.assert_array_equal(placed.render(stereo)[round(clock.pad*sr):], stereo)
    # A user-supplied grid wins. One loud offbeat alone cannot move a bar.
    assert vocal_timing.beat_clock(take, analysis).pad == .187
    one = replace(analysis, onsets=analysis.onsets[:4], phrases=analysis.phrases[:1])
    if level == .13:
        assert vocal_timing.beat_clock(take, one, use_project=False, bpm=120).pad == pytest.approx(1.88)


@pytest.mark.parametrize("lead", [0., .031, .047, .25])
def test_recorded_plucks_keep_the_transient_and_follow_the_grid(lead):
    sr = 24000
    pcm = pluck(PITCHES, lead+np.arange(8)*.5)
    take = instrument.analyze(pcm, sr)
    sketch = instrument.build(take, index=0, bars=2, keep=True, source_bpm=120, clean=False)
    notes = instrument.build(take, index=0, bars=2, source_bpm=120)
    assert sketch.melody == notes.melody
    y, _ = sketching.guide(sketch, sr)
    for t, *_ in sketch.melody:
        start = round(t*sr/8)
        attack = y[start:start+round(.02*sr)]
        assert np.max(abs(attack)) > .45
        assert np.flatnonzero(abs(attack) > .12)[0] <= .009*sr


def test_bowed_or_ringing_audio_keeps_the_original_cut():
    rate = instrument.RATE
    x = np.sin(2*np.pi*330*np.arange(rate)/rate)
    assert instrument._pick_start(x, .2, .4) == round(.209*rate)
    assert instrument._pick_start(x, 0., .4) == 0


def test_opposite_mic_polarity_keeps_the_timing_of_taps_hums_and_plucks(tmp_path):
    for pcm, rate, detect in [(_hum(12000, 61), 12000, humming.detect),
                              (_room(16000), 16000, tapping.detect)]:
        stereo = np.column_stack((pcm, -pcm))
        stereo.setflags(write=False)
        attacks = detect(pcm, rate)
        assert attacks and detect(stereo, rate) == attacks
    pcm = pluck(PITCHES, .25+np.arange(8)*.5).astype("f")
    stereo = np.column_stack((pcm, -pcm))
    take = instrument.analyze(pcm, 24000)
    assert instrument.analyze(stereo, 24000).events == take.events
    path = tmp_path / "stereo.wav"
    sf.write(path, stereo, 24000, subtype="FLOAT")
    restored, rate, limited = instrument.read(path)
    assert rate == 24000 and not limited
    np.testing.assert_array_equal(restored, pcm)


def test_compressed_take_is_checked_for_phase_before_downmix(tmp_path, monkeypatch):
    rate = instrument.RATE
    pcm = np.linspace(-.17, .17, 2*rate, dtype="f")
    stereo = np.column_stack((pcm, -pcm))
    path = tmp_path / "memo.m4a"
    path.write_bytes(b"synthetic decoder fixture")

    def decode(source, sr, channels, seconds, task):
        assert channels == 2 and sr == rate and seconds == 1
        return stereo[:rate], True

    class Pipe:
        returncode = 0

        def __init__(self, command, **kwargs):
            assert command[command.index("-ac")+1] == "2"

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def communicate(self, timeout):
            return stereo.tobytes(), None

        def poll(self):
            return 0

    monkeypatch.setattr(instrument.audio_io, "decode_memo", decode)
    monkeypatch.setattr(instrument.subprocess, "Popen", Pipe)
    for executable in (None, "ffmpeg"):
        monkeypatch.setattr(instrument.audio_io, "find_ffmpeg", lambda: executable)
        take, sr, limited = instrument.read(path, seconds=1)
        assert sr == rate and limited
        np.testing.assert_array_equal(take, pcm[:rate])
