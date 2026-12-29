"""Synthetic, isolated PCM only. Pitch, syllable and breath times share sample zero."""
from dataclasses import asdict
from math import ceil
import json

import numpy as np
import pytest

from sib_studio.core.vocal_analysis import analyze


def _take(pitches, rate=12000, spacing=.5, held=.31, pickup=.37, jitter=0., loudness=None):
    rng = np.random.default_rng(81)
    starts = pickup + spacing*np.arange(len(pitches)) + rng.uniform(-jitter, jitter, len(pitches))
    audio = rng.normal(0, .0015, round(rate*(starts[-1]+held+.25)))
    for i, (pitch, t) in enumerate(zip(pitches, starts)):
        if pitch is None:
            continue
        clock = np.arange(round(rate*held))/rate
        ramp = np.clip(clock/.012, 0, 1)*np.clip((held-clock)/.024, 0, 1)
        if pitch:
            hz = 440*2**((pitch+.17*np.sin(2*np.pi*5*clock)-69)/12)
            angle = 2*np.pi*np.cumsum(hz)/rate
            wave = np.sin(angle) + .42*np.sin(2*angle) + .19*np.sin(3*angle)
        else:
            wave = rng.standard_normal(len(clock))
        offset = round(t*rate)
        gain = loudness[i] if loudness else (.28 if i % 2 == 0 else .17)
        audio[offset:offset+len(clock)] += wave*ramp*gain
    return np.float32(audio), rate


@pytest.mark.parametrize("rate", [8000, 44100, 48000])
def test_sung_line_keeps_original_time_with_an_inverted_channel(rate):
    pitches = [60, 64, 67, 72]
    audio, sr = _take(pitches, rate, spacing=.6)
    stereo = (np.column_stack((audio, -audio))*32767).astype(np.int16)
    stereo.setflags(write=False)
    fractions = []
    result = analyze(stereo, sr, progress=lambda _, f: fractions.append(f))
    assert result.duration == len(stereo)/sr
    assert [n.midi for n in result.notes] == pitches
    assert (result.root, result.scale) == (0, "major")
    assert result.pitch_confidence > .75 and result.key_confidence > .6
    assert result.bpm == pytest.approx(100., abs=1.)
    expected = .37+.6*np.arange(4)
    assert np.allclose([n.start for n in result.notes], expected, atol=.035)
    assert np.allclose([o.time for o in result.onsets], expected, atol=.025)
    assert fractions == sorted(fractions) and fractions[-1] == 1
    # The result can be stored with a beat without including the audio.
    assert len(json.dumps(asdict(result), allow_nan=False)) < 4000


def test_a_minor_two_lines_keep_a_breath_and_the_quieter_delivery():
    pitches = [57, 60, 64, 67, None, None, 65, 64, 60, 57]
    result = analyze(*_take(pitches, loudness=[.12]*6+[.34]*4))
    assert (result.root, result.scale) == (9, "minor")
    assert result.key_confidence > .5 and result.pitch_confidence > .75
    assert [n.midi for n in result.notes] == [n for n in pitches if n]
    first, last = result.phrases
    assert first.energy < last.energy
    assert first.start == pytest.approx(.37, abs=.025)
    assert first.end == pytest.approx(2.18, abs=.035)
    assert last.start == pytest.approx(3.37, abs=.025)
    assert result.breaths == ((first.end, last.start),)
    assert len(result.envelope) == ceil(result.duration/result.hop)
    assert min(result.envelope) == 0 < max(result.envelope) <= 1
    assert result.envelope[round(2.7/result.hop)] == 0


def test_unpitched_rap_accent_grid_and_double_time_hint():
    audio, sr = _take([0]*16, spacing=60/192, held=.11, jitter=.008)
    a, b = analyze(audio, sr), analyze(audio, sr, bpm_hint=192)
    assert len(a.onsets) == 16 and a.onsets == b.onsets
    assert a.onsets[0].strength > a.onsets[1].strength
    assert a.bpm == pytest.approx(96, abs=1.5)
    assert b.bpm == pytest.approx(192, abs=2)
    assert a.tempo_confidence > .55
    assert a.notes == () and a.pitch_confidence == a.key_confidence == 0.
    assert a.scale is a.root is None


@pytest.mark.parametrize("bpm", [92, 111, 138])
def test_offbeats_do_not_turn_every_third_sixteenth_into_a_quarter(bpm):
    syllables = [None]*49
    for i in (0, 2, 4, 5, 7, 10, 13, 14, 16, 20, 24, 26, 27, 29, 32, 35, 38, 40, 41, 44, 47, 48):
        syllables[i] = 0
    result = analyze(*_take(syllables, spacing=15/bpm, held=.074, jitter=.006))
    assert min(abs(result.bpm*factor-bpm) for factor in (.5, 1, 2)) < 1.5
    assert result.tempo_confidence > .35


def test_held_note_crossing_an_analysis_block_has_no_false_reentry():
    audio, rate = _take([57], held=8.25)
    result = analyze(audio, rate, bpm_hint=83)
    assert len(result.notes) == len(result.onsets) == len(result.phrases) == 1
    assert result.notes[0].start < 8 < result.notes[0].end
    assert result.bpm == 83 and result.tempo_confidence == 0
    assert result.pitch_confidence > .8 and result.key_confidence == 0
    assert result.root is result.scale is None


def test_connected_singing_detects_changes_without_a_stop_between_syllables():
    pitches = [55, 58, 62, 67]
    sr = 12000
    contour = np.repeat(pitches, sr//2)
    phase = np.cumsum(440*2.**((contour-69)/12))*2*np.pi/sr
    data = np.float32(.24*np.sin(phase)+.06*np.sin(phase*2))
    result = analyze(data, sr)
    assert [n.midi for n in result.notes] == pitches
    assert np.allclose([o.time for o in result.onsets], [0., .5, 1., 1.5], atol=.035)
    assert len(result.phrases) == 1 and not result.breaths
    assert (result.root, result.scale) == (7, "minor")


def test_uneven_spoken_spacing_keeps_the_tempo_hint_and_raw_attacks():
    audio, sr = _take([0]*18, spacing=.34, held=.08, jitter=.105)
    a = analyze(audio, sr, bpm_hint=87)
    assert a.tempo_confidence < .3 and a.bpm == 87
    assert len(a.onsets) == 18
    assert np.ptp(np.diff([o.time for o in a.onsets])) > .15


def test_absent_and_unsupported_input_does_not_create_an_arbitrary_melody():
    for source in (np.zeros(24000), np.ones(24000), np.zeros((24000, 3)), np.zeros(100)):
        with pytest.raises(ValueError):
            analyze(source, 12000)
    with pytest.raises(ValueError):
        analyze(np.zeros(24000), 12000, bpm_hint=240)
