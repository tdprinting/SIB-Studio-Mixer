"""Metered stem balance before the faders and the mastering chain."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import auto_mix, engine as E, finisher, session_mix


def _players(sr=12000):
    time = np.arange(4*sr)/sr

    def note(hz):
        return np.sin(2*np.pi*hz*time)

    def stereo(mid, side=0.):
        return np.column_stack((mid+side, mid-side)).astype(np.float32)

    drums = stereo(.24*note(76)*np.exp(-19*(time % .5)))
    bass = stereo(.125*note(56))
    melody = stereo(.096*note(640), .012*note(720))
    melody[int(2.2*sr):int(2.6*sr)] = 0.
    plan = dict(style="melodic_trap", bpm=120, length="loop",
                custom_sections=[("Loop", 2, 1., set(E.PARTS))],
                design=dict(session_mix=1, mix_pass=1, studio_finisher=1))
    return plan, dict(drums=drums, bass=bass, melody=melody,
                      chords=stereo(.066*note(375), .014*note(520)),
                      counter=stereo(.045*note(432)))


def _energy(y):
    return np.mean(y*y)


@pytest.mark.parametrize("sr", [12000, 24000, 44100])
def test_session_mix_retains_audible_motif_and_room_and_uses_original_buses(sr):
    p, x = _players(sr)
    originals = deepcopy(x)
    old = dict(p, design={"mix_pass": 1, "studio_finisher": 1})
    earlier = dict(auto_mix.refine(old, sr, x.items()))
    meters = {}
    result = dict(auto_mix.refine(p, sr, x.items(), meters=meters))
    stream = dict(auto_mix.refine(p, sr, deepcopy(x).items(), consume=True))
    remix = dict(auto_mix.refine(p, sr, x.items(), meters=meters))
    for k in x:
        np.testing.assert_array_equal(result[k], stream[k])
        np.testing.assert_array_equal(result[k], remix[k])
        np.testing.assert_array_equal(originals[k], x[k])
    for k in ("drums", "bass"):
        np.testing.assert_array_equal(result[k], earlier[k])
    lead = result["melody"]
    assert .20 < _energy(lead)/_energy(earlier["melody"]) < .67
    assert not lead[int(2.2*sr):int(2.6*sr)].any()
    dry = dict(p, design=dict(p["design"], sends={"dry": ["melody"]}))
    close = dict(auto_mix.refine(dry, sr, x.items()))["melody"]
    np.testing.assert_allclose(lead.mean(axis=1), close.mean(axis=1), atol=1.e-7)
    assert _energy(lead[:, 0]-lead[:, 1]) > 1.5*_energy(close[:, 0]-close[:, 1])
    np.testing.assert_array_equal(result["counter"][:, 0], result["counter"][:, 1])


def test_session_mix_requires_rhythm_and_respects_profiles_player_edits_and_singers():
    p, x = _players()
    for off in (finisher.change(p, profile="off"), finisher.change(p, unmask=False),
                dict(p, edited_parts=list(x))):
        result = dict(auto_mix.refine(off, 12000, x.items()))
        assert all(result[k] is x[k] for k in x)
    for muted in ("drums", "bass"):
        units = {k: y for k, y in x.items() if k != muted}
        old = dict(p, design=dict(p["design"], session_mix=0))
        before = dict(auto_mix.refine(old, 12000, units.items()))
        after = dict(auto_mix.refine(p, 12000, units.items()))
        for k in units:
            np.testing.assert_array_equal(before[k], after[k])
    edited = dict(p, edited_parts=["melody"])
    assert dict(auto_mix.refine(edited, 12000, x.items()))["melody"] is x["melody"]
    singer = dict(p, sounds={"counter": "live:voxair"}, vocal_hook={"mode": "answer"})
    assert dict(auto_mix.refine(singer, 12000, x.items()))["counter"] is x["counter"]
    solo = {k: x[k] for k in ("drums", "bass", "chords")}
    assert _energy(dict(auto_mix.refine(p, 12000, solo.items()))["chords"]) < _energy(x["chords"])


def test_session_mix_zero_fader_equals_mute_and_other_faders_remain_linear():
    p, x = _players()

    def mix(**levels):
        capture = {}
        y, _ = E._sum_buses(dict(p, gains=levels), x, None, 12000, .125, None, capture=capture)
        return y, capture

    y, full = mix()
    half, low = mix(melody=.5)
    np.testing.assert_array_equal(low["melody"], .5*full["melody"])
    np.testing.assert_allclose(half, y-.5*full["melody"], atol=1.e-7)
    silent, _ = mix(melody=0.)
    muted, _ = E._sum_buses(p, x, None, 12000, .125, {"melody"})
    np.testing.assert_array_equal(silent, muted)


def test_session_mix_tracking_and_print_share_stem_balance_and_bypass_is_reversible():
    p, x = _players()
    source = deepcopy(x)
    tracking = E.recording_mix(p, x, None, 12000)
    stems = E.aligned_stems(p, x, None, 12000)
    printed = sum(stems.values())
    ratio = np.max(np.abs(tracking))/np.max(np.abs(printed))
    np.testing.assert_allclose(tracking, ratio*printed, atol=5.e-7)
    off = finisher.change(p, profile="off")
    before = finisher.ab_bypass_mix(p, x, None, 12000, .125)
    np.testing.assert_array_equal(before, E.master_from_processed(off, x, None, 12000, .125))
    assert not np.array_equal(E.recording_mix(off, x, None, 12000), tracking)
    for k in x:
        np.testing.assert_array_equal(source[k], x[k])


def test_existing_sides_only_above_bass_and_no_edge_at_block_boundary():
    sr = 24000
    t = np.arange(4*sr)/sr
    low = np.sin(2*np.pi*55*t)
    hi = np.sin(2*np.pi*1300*t)
    side = .08*(low+hi)
    audio = np.column_stack((.04+side, .04-side)).astype(np.float32)
    stage = session_mix.Balance({}, sr, 1, -20., 10)
    stage.spread(audio, .8)
    # Compare at the internal block boundary too. A reset would leave
    # a discontinuity, and spreading the bass would add a second wave.
    np.testing.assert_allclose(audio[sr:-sr].mean(axis=1), .04, atol=1.e-7)
    np.testing.assert_allclose(audio[sr:-sr, 0], .04+.08*(low+1.8*hi)[sr:-sr], atol=.00045)
