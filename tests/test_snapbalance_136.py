"""Director automatic kit. Keep the backbeat expressive in open bars."""
import numpy as np
import pytest

from sib_studio.core.beatgen import director_hands as hands, session


@pytest.fixture
def plan(monkeypatch):
    monkeypatch.setattr(session, "installed", lambda: True)
    monkeypatch.setattr(session, "_zones", lambda: {})
    return dict(seed=6802, palette="session", style="trap", density="balanced", swing=0., bpm=120,
                sounds=dict(drums="kit:nightwire"), treatment=dict(enabled=True), design=dict(session_mix=1),
                director=dict(mode="auto", version=1, pocket=2, staging=True,
                              kit_profile=dict(hand=[-3., -7., -15.])))


def _hit(sr=24000, upper=.16, shell=.011, at=.5):
    t = np.arange(round(.2*sr))/sr
    carrier = upper*np.cos(2*np.pi*3600*t) + shell*np.sin(2*np.pi*200*t)
    y = np.zeros((sr, 2), np.float32)
    i = int(at*sr)
    y[i:i+len(t)] = carrier[:, None]
    return y


def _read(y, freq, at=.5):
    sr = len(y)
    i = int(at*sr)
    x = y[i+round(.005*sr):i+round(.035*sr), 0]
    return np.abs(x @ np.exp(2j*np.pi*freq*np.arange(len(x))/sr))*2./len(x)


@pytest.mark.parametrize("sr", [16000, 24000, 44100, 48000])
def test_only_the_exposed_edge_moves(plan, sr):
    x = _hit(sr)
    y = x.copy()
    hands.ease_exposed(y, sr, plan, [(4., "clap", 96)])
    assert y.dtype == np.float32 and np.isfinite(y).all()
    assert np.array_equal(y[:sr//2], x[:sr//2])
    assert np.array_equal(y[round(.595*sr):], x[round(.595*sr):])
    assert np.array_equal(y[:, 0], y[:, 1])
    assert .2 < _read(y, 3600)/_read(x, 3600) < .8
    assert .97 < _read(y, 200)/_read(x, 200) < 1.03
    repeat = x.copy()
    hands.ease_exposed(repeat, sr, dict(plan, gains=dict(drums=.2)), [(4., "clap", 96)])
    assert np.array_equal(y, repeat)


def test_no_change_to_the_rest_of_the_kit(plan):
    x = _hit()
    hit = [(4., "snare", 93)]
    for events in ([], [(4., "clap", 53)], [(4., "kick", 100)],
                   hit+[(4., "kick", 100)], hit+[(4.5, "hat", 80)],
                   hit+[(3.8, "rim", 72)], hit+[(i, "hat", 76) for i in range(7, 16)]):
        y = x.copy()
        hands.ease_exposed(y, len(y), plan, events)
        assert np.array_equal(y, x)
    for dry in (_hit(upper=.001), _hit(shell=.4), _hit()[:12500], np.zeros_like(x)):
        y = dry.copy()
        hands.ease_exposed(y, len(x), plan, hit)
        assert np.array_equal(y, dry)


def test_respect_hand_send_kit_and_authored_parts(plan):
    x = _hit()
    for changes in (dict(director=None), dict(director=dict(plan["director"], pocket=1)),
                    dict(edited_parts=["drums"]), dict(density="original"), dict(humanize=0.),
                    dict(kit_source=dict(kit_id="local")), dict(embedded_kit=dict(kit_id="custom")),
                    dict(rhythm=dict(hook_edits=[dict(clap=[4])])),
                    dict(design=dict(session_mix=1, hand_mic="rim")),
                    dict(design=dict(session_mix=1, sends=dict(dry=["drums"]))),
                    dict(design=dict(session_mix=1, sends=dict(room="wide"))),
                    dict(design=dict(session_mix=1, sends=dict(echo=False))),
                    dict(treatment=dict(enabled=False)), dict(vocal_fit=True),
                    dict(reference=dict(bpm=93)), dict(director=dict(plan["director"], mode="classic")),
                    dict(idea="sharp snare"), dict(idea="short clap"), dict(idea="big snare"),
                    dict(idea="warm snare"), dict(idea="heavy clap")):
        y = x.copy()
        hands.ease_exposed(y, len(x), dict(plan, **changes), [(4., "clap", 103)])
        assert np.array_equal(y, x), changes


def test_swung_hand_and_louder_accents_stay_in_order(plan):
    results = []
    for gain in np.geomspace(.01, .22, 15):
        y = _hit(upper=gain, shell=.07*gain, at=.675)
        hands.ease_exposed(y, len(y), dict(plan, swing=.4), [(5., "rim", 100)])
        results.append(_read(y, 3600, at=.675))
    assert min(np.diff(results)) > 0.
    assert results[-1] < .12

def test_local_bar_shape_does_not_follow_full_bar_into_the_next_rest(plan):
    sr = 24000
    raw = _hit(sr)
    x = np.zeros((4*sr, 2), np.float32)
    x[:sr] = raw
    x[2*sr:3*sr] = raw
    events = [(4., "snap", 98), (20., "snap", 98)] + [(i, "hat", 73) for i in range(7, 16)]
    y = x.copy()
    hands.ease_exposed(y, sr, plan, events)
    assert np.array_equal(y[:2*sr], x[:2*sr])
    assert not np.array_equal(y[2*sr:], x[2*sr:])
    local = raw.copy()
    hands.ease_exposed(local, sr, plan, [(4., "snap", 98)])
    assert np.array_equal(local, y[2*sr:3*sr])
    assert not np.any(y[3*sr:])
