"""Checks for the Director's recorded acoustic hammers and picked guitar."""
from __future__ import annotations

import numpy as np
import pytest

from sib_studio.core.beatgen import director_color as color, guitar, recorded_tone as tone, session


def _wave(sr):
    t = np.arange(sr, dtype=np.float64)/sr
    body = np.sin(2*np.pi*220*t)
    ring = np.sin(2*np.pi*2200*t)
    x = ((.23*body+.14*ring)*np.exp(-t)).astype(np.float32)[:, None]
    x.setflags(write=False)
    return x


def _ring(x, sr):
    # Ratio of the ringing partial to the block's fundamental.
    mono = x[round(.06*sr):round(.26*sr)].mean(axis=1)
    spectrum = abs(np.fft.rfft(mono))
    return spectrum[440]/spectrum[44]


@pytest.mark.parametrize("sr", (16000, 24000, 44100))
def test_single_hammer_has_continuous_tone_and_a_gentler_felt_attack(sr):
    source = _wave(sr)
    original = source.copy()
    index = {"grand": {57: {0: ["soft"], 1: ["hard"]}}}
    reads = []

    def read(file, shift, rate):
        reads.append((file, shift, rate))
        return source

    def play(instrument, velocity):
        return color.perform(instrument, [(0., 57, velocity, .48, None)], sr, sr, 0, (),
                             index, read, session._piano_release, tone.piano_image)

    light, middle, strong = [play("grand", v) for v in (47, 70, 94)]
    felt = play("felt", 70)
    assert reads == [("hard", 0, sr)]*4
    assert np.array_equal(source, original)
    assert np.std(light) < np.std(middle) < np.std(strong)
    assert _ring(strong, sr) > 1.7*_ring(light, sr)
    assert _ring(felt, sr) < .75*_ring(middle, sr)
    assert np.std(felt[:sr//40]) < .86*np.std(middle[:sr//40])
    assert not middle[:2].any() and np.isfinite(middle).all()
    assert np.std(middle.mean(axis=1)) > .9*np.std(middle)


def test_old_bank_uses_available_layer_and_skips_preceding_audio():
    sr = 24000
    source = _wave(sr)
    index = {"piano": {57: {0: ["soft"]}}}
    events = [(0., 57, 71, .2, None), (1., 57, 71, .2, None)]
    reads = []

    def read(file, shift, rate):
        reads.append(file)
        return source

    def play(first=0, skip=()):
        return color.perform("piano", events, sr, sr*2, first, skip, index, read,
                             session._piano_release, tone.piano_image)

    full, cropped, skipped = play(), play(1), play(skip=(0, 1))
    assert reads == ["soft"]*3
    assert np.array_equal(full[sr:], cropped[sr:])
    assert np.std(cropped[sr:]) > .005 and not cropped[:sr].any() and not skipped.any()


@pytest.mark.parametrize("sr", (16000, 44100))
def test_bridge_pickup_follows_finger_pressure_without_spilling_or_changing_mutes(sr):
    source = _wave(sr)
    index = {"bridgegtr": {57: {0: ["pick"]}}}
    original = np.repeat(source, 2, axis=1)
    original[round(sr*.6):] = 0.

    def play(pressure, mode="plain", skip=(), bank=index):
        touch = guitar.Touch(-1, mode=mode, expressive=True, picked_lead=True, pick_pressure=pressure)
        event = (0., 57, 74, .4, touch)
        return color.pickup(original.copy(), [event], sr, 0, skip, bank, lambda *_: source)

    light, accented = play(.18), play(.84)
    assert _ring(accented, sr) > 1.7*_ring(light, sr)
    assert np.std(light.mean(axis=1)) > .85*np.std(light)
    assert not light[round(sr*.78):].any()
    assert np.array_equal(play(.5, "mute"), original)
    assert np.array_equal(play(.5, skip=(0,)), original)
    assert np.array_equal(play(.5, bank={}), original)
