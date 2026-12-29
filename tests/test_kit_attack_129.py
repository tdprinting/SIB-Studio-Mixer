"""Measured attacks on the actual session-v1 kit renderer, including pad history."""
import numpy as np
import pytest

from sib_studio.core.beatgen import drums, session, sounds


def _plan(kit, *, prepared):
    # Freeze the microphone, effects and tuning across the comparison.
    hard = kit == "wideclap"
    return dict(
        sounds={"drums": "kit:"+kit}, palette="session",
        design=dict(kit_setup=[0, 0, 0, .83], **({"kit_attack": 1} if prepared else {})),
        treatment=dict(enabled=True, seed=4, tone=1, route="trap" if hard else "night",
                       close_mics=True, recorded_kit="push" if hard else "float"),
    )


def _play(kit, events, sr, *, prepared=True, **kw):
    p = _plan(kit, prepared=prepared)
    return sounds.render_drums(kit, events, .1, .16, sr, setup=session.kit_setup(p),
                               treatment=p["treatment"], **kw)


def _attacks(x, sr):
    """First 1 ms RMS window at 25% and 50% of the first 90 ms maximum."""
    mono = x[:round(.090*sr)].mean(axis=1, dtype=np.float64)
    energy = np.cumsum(np.r_[0., mono*mono])
    size = round(.001*sr)
    power = energy[size:]-energy[:-size]
    assert power.max() > 1.e-9
    return [(np.argmax(power >= level**2 * power.max()) + size/2)*1000/sr for level in (.25, .5)]


def test_only_marked_recorded_kits_get_prepared_and_cached_separately():
    old, new = (_plan("wideclap", prepared=b) for b in (False, True))
    tuning = old["design"]["kit_setup"]
    assert session.kit_setup(old) == tuning
    assert session.kit_setup(dict(new, palette="acoustic")) == tuning
    assert session.kit_setup(dict(new, sounds={"drums": "kit:ref"})) == tuning
    assert session.kit_setup(dict(new, design=dict(new["design"], kit_attack=2))) == tuning
    assert session.kit_setup(new) != tuning
    with session.read_banks():
        for voice in ("kick", "snare", "openhat", "hat", "clap"):
            cache = {}
            def hit(setup):
                return session.hit("wideclap", voice, 114, 24000, {}, cache, setup)
            legacy = hit(tuning).copy()
            prepared = hit(session.kit_setup(new))
            assert np.array_equal(prepared, legacy) == (voice in ("kick", "snare", "openhat"))
            np.testing.assert_array_equal(hit(session.kit_setup(old)), legacy)
            assert np.isfinite(prepared).all() and np.max(abs(prepared)) <= 1.


@pytest.mark.parametrize("sr", (24000, 44100))
def test_open_hat_choke_and_soft_pedal_attack_coincide(sr):
    events = [(0., "openhat", 84), (1., "pedal", 64)]
    swing = .23
    i = int(drums.apply_swing(1., swing)*.1*sr)
    with session.read_banks():
        old, new = (_play("rnb", events, sr, prepared=b, swing=swing) for b in (False, True))
    np.testing.assert_array_equal(old["openhat"], new["openhat"])
    assert not new["openhat"][i+round(.004*sr):].any()
    assert not new["accents"][:i+1].any()
    assert _attacks(old["accents"][i:], sr)[1] > 20
    assert _attacks(new["accents"][i:], sr)[1] < 4


@pytest.mark.parametrize("sr", (24000, 44100))
@pytest.mark.parametrize("voice", ("pedal", "shaker", "cabasa", "perc", "hat", "clap"))
def test_both_layers_and_alternate_takes_keep_time_and_level(voice, sr):
    kit = "wideclap" if voice in ("hat", "clap") else "rnb"
    n = 3 if voice == "pedal" else 2
    events = [(1.+16*i, voice, v) for i, v in enumerate([58]*n+[116]*n)]
    with session.read_banks():
        for i, (t, _, _) in enumerate(events):
            pad = drums._slot(t, voice)
            a, b = (next(iter(_play(kit, events, sr, prepared=on, pad=pad).values()))
                    for on in (False, True))
            quarter, half = _attacks(b, sr)
            assert quarter < 5
            assert half < (12 if voice == "pedal" and i >= n else 8)
            assert abs(10*np.log10(np.sum(b*b)/np.sum(a*a))) < 1
            if voice == "hat":
                assert half < 1 and _attacks(a, sr)[1] > 1.5
            if voice == "clap":
                # The direct hand stays centered, and later palms retain width.
                early = b[:round(.006*sr)]
                np.testing.assert_array_equal(early[:, 0], early[:, 1])
                assert np.max(abs(b[:, 0]-b[:, 1])) > .015
                first = round(.01*sr)
                assert np.sum(b[:first]**2) > 1.35*np.sum(a[:first]**2)


@pytest.mark.parametrize("sr", (24000, 44100))
def test_pitched_hat_roll_replays_at_the_same_absolute_sample_on_the_pad(sr):
    events = [(0., "hat", 82), (3., "hat", 55)] + [
        (17.+i/4, "hat", v) for i, v in enumerate((82, 51, 73, 46))]
    kw = dict(hat_pitch="down", swing=.17)
    with session.read_banks():
        song = _play("wideclap", events, sr, **kw)["hat"]
        pad = _play("wideclap", events, sr, pad=(1, "hat", 1), **kw)["hat"]
    at = int(drums.apply_swing(17., kw["swing"])*.1*sr)
    assert abs(pad).max() > .02
    np.testing.assert_array_equal(pad, song[at:at+len(pad)])
