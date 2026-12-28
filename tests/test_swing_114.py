"""Swing must move audio, MIDI, hat chokes and kick-driven envelopes together."""
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import drums, engine, mixing, performance, sounds


def _plan(swing=.33, legacy=False):
    return dict(swing=swing, rhythm={} if legacy else {"groove_version": 2},
                sounds={"drums": "kit:ref", "bass": "synth:808", "chords": "synth:pad"},
                bpm=120, seed=5, length="loop", style="lofi", humanize=0.)


@pytest.mark.parametrize("amount", [0., .055, .25, .33, .45])
def test_continuous_subdivisions_and_drum_rolls(amount):
    sw = drums.swing_for(_plan(amount))
    times = [drums.apply_swing(i/1000, sw) for i in range(4001)]
    assert np.min(np.diff(times)) > .0004
    for anchor in range(4):
        for jitter in (-.08, 0, .08):
            assert drums.apply_swing(anchor+jitter, sw) == pytest.approx(
                anchor+jitter + (amount if anchor % 2 else 0))
    for div in (2, 3, 4):
        events = [(s+i/div, "hat", 72+i) for s in (0, 1) for i in range(div)]
        shifted = drums.swing_hits(events, sw)
        assert all(a[0] < b[0] for a, b in pairwise(shifted))
        assert shifted[div][0] == pytest.approx(1+amount)
        assert shifted[-1][0] < 2


def test_hand_triplets_stay_straight_without_exempting_unrelated_hits():
    sw = drums.swing_for(_plan(.45))
    hits = [(round(6+2*j/3, 4), "hat", 64+j) for j in range(3)]
    assert drums.swing_hits(hits + [(7, "kick", 99)], sw) == hits + [(7.45, "kick", 99)]
    fill = [hits[0], (6.6667, "snare", 80), (7.3333, "snare", 90)]
    assert drums.swing_hits(fill, sw) == fill
    assert drums.swing_hits([(7.3333, "hat", 80)], sw)[0][0] > 7.3333


@pytest.mark.parametrize("legacy", [True, False])
def test_audio_midi_and_duck_share_kick_clock(monkeypatch, tmp_path, legacy):
    p = _plan(legacy=legacy)
    sr = 24000
    steps = [1., 1.25, 1.5, 1.75]
    hits = [(t, "kick", 80+i) for i, t in enumerate(steps)]
    bass = [(t, .08, 36, 100, None) for t in steps]
    ev = dict(drums=hits, bass=bass)
    monkeypatch.setattr(engine, "arrange", lambda plan: (ev, 1))
    monkeypatch.setattr(drums, "synth_808", lambda *a, **kw: np.ones(1, np.float32))
    # A single sample per hit isolates scheduling from the natural attack time.
    samples = {"808": np.ones(1, np.float32), "kick": np.ones(1, np.float32)}
    raw, _ = engine.render_raw(p, sr, samples=samples, parts=["drums", "bass"])
    expected = ([1.33, 1.25, 1.5, 1.75] if legacy else
                [drums.apply_swing(t, drums.swing_for(p)) for t in steps])
    frames = sorted(int(t*.125*sr) for t in expected)
    assert np.flatnonzero(raw["drums"]["kick"][:, 0]).tolist() == frames
    # Legacy sample playback processes the reversed pair in written order.
    # Its earlier second note chokes the first. Only new sessions correct it.
    assert np.flatnonzero(raw["bass"][:, 0]).tolist() == (
        [3750, 4500, 5250] if legacy else frames)

    duck_times = []
    def capture_duck(kicks, n, *args, **kwargs):
        duck_times.extend(kicks)
        return np.ones((n, 1), np.float32)

    monkeypatch.setattr(mixing, "_duck", capture_duck)
    monkeypatch.setattr(mixing, "drums_bus", lambda a, *_: a["kick"])
    # The drum-only pass no longer allocates song-length envelopes for
    # other buses. Check the actual consumers in the sequential mix too.
    engine.process_stems(p, {"drums": raw["drums"]}, ev, sr, .125)
    assert not duck_times
    engine.process_stems(p, {"bass": raw["bass"]}, ev, sr, .125)
    assert duck_times == pytest.approx([t*.125 for t in expected])
    duck_times.clear()
    monkeypatch.setattr(mixing, "music_bus", lambda a, *args, **kw: a)
    engine.process_stems(p, {"chords": raw["bass"]}, ev, sr, .125)
    assert duck_times == pytest.approx([t*.125 for t in expected])

    tracks = {}
    original = engine._track
    def capture(name, msgs, program):
        tracks[name] = msgs
        return original(name, msgs, program)

    monkeypatch.setattr(engine, "_track", capture)
    engine.write_midi(p, tmp_path / "swing.mid")
    ticks = sorted(int(t * 120) for t in expected)
    for name in ("bass", "drums"):
        assert [t for t, _, msg in tracks[name] if msg[0] & 0xf0 == 0x90] == ticks
    ends = [t for t, _, msg in tracks["drums"] if msg[0] == 0x89]
    if legacy:
        assert ends == [t + 60 for t in ticks]
    else:
        assert all(start < stop < nxt for start, stop, nxt in zip(ticks, ends, ticks[1:]))


def test_performed_bass_swing_once_and_old_edited_pattern():
    notes = [(1.25, .1, 36, 96, None), (1.5, .2, 40, 87, None)]
    p = dict(_plan(), player_feel="flowing", humanize=.5, sounds={"bass": "live:bass"})
    take, swing, _ = performance.perform(p, "bass", notes)
    assert swing == 0
    assert [n[0] for n in take] == [drums.apply_swing(n[0], drums.swing_for(p)) for n in notes]
    legacy = dict(p, rhythm={"version": 1}, edited_parts=["bass"])
    written, sw, _ = performance.perform(legacy, "bass", notes)
    assert written is notes and drums.apply_swing(1.25, sw) == 1.25
    assert drums.apply_swing(1., sw) == 1.33


def test_rendered_triplets_and_open_hat_choke():
    p = _plan(.4)
    sw = drums.swing_for(p)
    sr = 24000
    sample = np.ones(1, np.float32)
    hits = [(0, "openhat", 120), (1.25, "hat", 80)]
    hits += [(round(4+2*i/3, 4), "hat", 80) for i in range(3)]
    out = sounds.render_drums("ref", hits, .125, 1, sr, sw,
                              {"openhat": np.ones(sr, np.float32), "hat": sample})
    stop = int(drums.apply_swing(1.25, sw) * .125 * sr)
    frames = [stop] + [int(t*.125*sr) for t, _, _ in hits[2:]]
    assert np.flatnonzero(out["hat"][:, 0]).tolist() == frames
    assert out["openhat"][stop-1, 0] > .5
    assert not out["openhat"][stop+round(.004*sr):].any()
