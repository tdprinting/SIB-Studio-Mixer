"""The session players share a clock and retain a useful mono mix."""
import numpy as np
import pytest

from sib_studio.core.beatgen import guitar, session, studio_players


SR = 16000


def play(name, events, seconds=1.5, *, expressive=True, **kwargs):
    return session.play(name, events, SR, round(seconds*SR), natural=False,
                        expressive=expressive, **kwargs)


def grip(string, mode="plain"):
    return guitar.Touch(string, mode, balanced=True, expressive=True)


def test_c5_position_follows_the_key_across_layers_and_folds_back_to_mono():
    for key in (48, 60, 72):
        for vel in (53, 81, 99):
            event = [(0., key, vel, .31, None)]
            dry = play("c5grand", event, expressive=False)
            placed = play("c5grand", event)
            assert np.array_equal(dry[:, 0], dry[:, 1])
            left, right = np.std(placed, axis=0)
            assert (right-left)/(right+left) == pytest.approx(
                studio_players.grand_position(key), abs=1.e-5)
            assert np.std(placed) == pytest.approx(np.std(dry), rel=1.e-4)
            assert np.std(placed.mean(axis=1)) > .97*np.std(dry)
            assert np.max(np.abs(placed)) < 1
    assert studio_players.grand_position(48) < 0 < studio_players.grand_position(72)


def test_c5_damper_follows_staccato_and_leaves_the_high_strings_sounding():
    def press(note, gate):
        return session.play("c5grand", [(0.,note,81,gate,None)], SR, 2*SR,
                            expressive=True, natural=True)
    low = press(48, .10)
    high = press(76, .10)
    hold = press(48, .68)
    assert np.array_equal(low[:SR//10], hold[:SR//10])
    assert not np.any(low[round(.33*SR):])
    assert np.std(high[round(.33*SR):round(.35*SR)]) > .0001
    assert np.std(hold[round(.76*SR):round(.84*SR)]) > .001


def test_bridge_backing_uses_a_second_real_pick_only_for_the_attack():
    zones = session._load_zones(studio_players.COLORS)
    files = zones["bridgegtr"][64][0]
    event = [(0., 64, 76, .37, grip(5))]
    args = ("bridgegtr", event, SR, SR)
    actual = guitar.play(*args, zones, session._stroke, session._wave)
    single = {"bridgegtr": {64: {0: [files[0]]}}}
    solo = guitar.play(*args, single, session._stroke, session._wave)
    assert not np.array_equal(actual[:SR//20], solo[:SR//20])
    assert np.array_equal(actual[SR//10:], solo[SR//10:])
    assert np.std(actual.mean(axis=1)) > .93*np.std(actual)
    assert np.max(abs(actual)) < 1
    # A single lead with a bend stays centered.
    lead = play("bridgegtr", [(0.,64,76,.37,guitar.Touch(-1,"bend",-1.,.09))])
    assert np.array_equal(lead[:, 0], lead[:, 1])


def test_grip_has_width_with_no_change_to_the_string_cutoff():
    events = [(i*.012, key, 71, .32, grip(i))
              for i,key in enumerate((40,47,52,55,59,64))]
    chord = play("bridgegtr", events)
    assert .65 < np.corrcoef(chord.T)[0, 1] < .985
    assert np.std(chord.mean(axis=1)) > .95*np.std(chord)
    # A new attack stops a string, while a neighbouring string can ring.
    first = (0., 55, 71, .48, grip(3))
    other = (.125, 64, 82, .18, grip(5))
    stop = (.25, 59, 74, .15, grip(3, "mute"))
    pair = play("bridgegtr", [first, stop])
    assert np.all(pair[SR//4-1] == 0.)
    assert np.array_equal(pair[SR//4:], play("bridgegtr", [stop])[SR//4:])
    assert np.allclose(play("bridgegtr", [first, other, stop]),
                       pair + play("bridgegtr", [other]), atol=1e-6)


def test_bridge_history_and_skipped_voicing_advance_only_the_primary_round_robin():
    rows = [(i*.75, 52, 71, .16, grip(2)) for i in range(5)]
    full = play("bridgegtr", rows, seconds=3.75)
    assert not np.array_equal(full[:SR//2], full[SR*3//4:SR*5//4])
    assert np.array_equal(full[:SR//2], full[SR*3:SR*3+SR//2])
    history = [(0., *row[1:]) for row in rows[:2]]
    remaining = [(row[0]-1.5, *row[1:]) for row in rows[2:]]
    preview = play("bridgegtr", history+remaining, seconds=2.25, first=2)
    assert np.array_equal(preview, full[SR*3//2:])
    skipped = play("bridgegtr", rows, seconds=3.75, skip={0,1})
    assert not np.any(skipped[:SR*3//2])
    assert np.array_equal(skipped[SR*3//2:], preview)


def test_pickbass_release_tracks_the_gesture_and_leaves_the_attack_alone():
    gate = SR//4
    for key in (30, 39, 45):
        event = [(0., key, 94, .25, None)]
        dry = play("pickbass", event, expressive=False)
        held = play("pickbass", event)
        assert np.array_equal(held[:, 0], held[:, 1])
        assert np.array_equal(held[:gate], dry[:gate])
        assert not np.any(dry[gate+round(.095*SR):])
        assert np.std(held[gate+round(.095*SR):gate+round(.11*SR)]) > 1.e-4
        release = studio_players.bass_release(.25, key, SR)
        assert not np.any(held[gate+release-1:])
        assert np.max(abs(held)) < 1
        assert np.all(np.isfinite(held))
    assert studio_players.bass_release(.1, 33, SR) < studio_players.bass_release(.5, 33, SR)
    assert studio_players.bass_release(.3, 41, SR) < studio_players.bass_release(.3, 30, SR)


def test_bass_damps_before_the_next_pick_even_for_a_written_overlap():
    stop = SR//4
    next_note = (.25, 38, 97, .25, None)
    take = play("pickbass", [(0., 33, 89, .5, None), next_note])
    assert np.max(abs(take[stop-3:stop])) < .0002
    assert np.array_equal(take[stop:], play("pickbass", [next_note])[stop:])
    long_note = play("pickbass", [(0., 39, 87, 3., None)], seconds=3.5)
    assert np.std(long_note[round(SR*2.6):SR*3]) > .001
    assert not np.any(long_note[round(SR*3.2):])


@pytest.mark.parametrize("name,key", [("pickbass", 36), ("c5grand", 63)])
def test_region_playback_matches_after_an_earlier_different_gate(name, key):
    notes = [(0., key, 87, .09, None), (.75, key, 93, .34, None)]
    full = session.play(name, notes, SR, 2*SR, expressive=True, natural=True)
    prefix = [notes[0], (0., *notes[1][1:])]
    part = session.play(name, prefix, SR, round(1.25*SR),
                        expressive=True, natural=True, first=1)
    assert np.array_equal(full[round(.75*SR):], part)
