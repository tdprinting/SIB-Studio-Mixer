"""Stable recorded piano tone through the hook, audition and later verses."""
import numpy as np
import pytest

from sib_studio.core.beatgen import engine, session


@pytest.mark.parametrize("name,root", [("grand", 72), ("piano", 67), ("felt", 72)])
def test_one_zone_per_key_preserves_old_alternation_and_soft_felt(monkeypatch, name, root):
    sr = 12000
    group = "grand" if name == "felt" else name
    zones = {group: {k: {0: [f"{k} soft"], 1: [f"{k} bright"]} for k in (root-2, root, root+2)}}
    monkeypatch.setattr(session, "_players", lambda: zones)
    monkeypatch.setattr(session, "_zones", lambda: zones)
    read = []
    source = np.ones((sr, 2), np.float32)
    source.setflags(write=False)

    def wave(file, shift, rate):
        read.append((file, shift))
        return source

    monkeypatch.setattr(session, "_wave", wave)
    events = [(i*.25, root, v, .18, None) for i, v in enumerate((64, 65, 85, 86))]

    def play(**kwargs):
        read.clear()
        session.play(name, events, sr, sr, natural=True, **kwargs)
        return list(read)

    quiet = (f"{root} soft", 0)
    bright = (f"{root} bright", 0)
    adjacent = (f"{root-2} soft", 2)
    assert play(expressive=True) == [quiet, adjacent, quiet, adjacent if name == "felt" else bright]
    assert play(expressive=True, focused=True) == [quiet if name == "felt" else bright]*4
    assert play(expressive=False, focused=True) == play(expressive=False)
    # A reduced bank and a prior window must not cause a second decode
    # or requests for a missing velocity layer.
    del zones[group][root][1]
    assert play(expressive=True, focused=True, first=1, skip={2}) == [quiet, quiet]


@pytest.mark.parametrize("name,key", [("grand", 72), ("grand", 67), ("piano", 67)])
@pytest.mark.parametrize("sr", [12000, 24000, 44100])
def test_landing_repeated_hammers_follow_velocity_without_a_timbre_jump(name, key, sr):
    velocities = (57, 58, 64, 67, 85, 86, 100)
    notes = [(i, key, v, .28, None) for i, v in enumerate(velocities)]
    dry = session.play(name, notes, sr, sr*len(notes), True, True, focused=True)
    assert dry.dtype == np.float32 and np.isfinite(dry).all()
    attacks = dry.reshape(len(notes), sr, 2)[:, round(.004*sr):round(.172*sr)]
    rms = np.sqrt((attacks**2).mean(axis=(1, 2)))
    assert np.all(np.diff(rms) > 0)
    normalized = rms / (np.array(velocities)/115.)**1.28
    assert 20*np.log10(normalized[:4].max()/normalized[:4].min()) < .7
    # Adjacent velocities straddling the old switch play one recording.
    assert np.corrcoef(attacks[4].ravel(), attacks[5].ravel())[0, 1] > .998
    # Hammer pressure still changes the upper partials as well as level.
    brightness = np.std(np.diff(attacks, axis=1), axis=(1, 2))/rms
    assert brightness[-1] > brightness[0]*1.04


def test_focused_hooks_and_later_piano_windows_use_the_same_attack(monkeypatch):
    p = engine.make_plan("atmospheric melodic trap beat", focused=True, seed=203, flow="auto",
                         length="loop", bpm=136, sounds={"chords": "live:felt", "melody": "live:grand"})
    old = dict(p, design={k: v for k, v in p["design"].items() if k != "song_pocket"})
    parts = ("chords", "melody")
    assert set(parts) <= engine.performance_changes(old, p)
    arranged = ({k: [(t, 2.4, 72, 65) for t in (2, 18, 34, 50)] for k in parts}, 4)
    sr = 12000
    bar = 240*sr/p["bpm"]
    routed = []
    play = session.play

    def track(*args, **kwargs):
        routed.append(kwargs.get("focused", False))
        return play(*args, **kwargs)

    monkeypatch.setattr(session, "play", track)

    def render(plan, region=None):
        return engine._play_score(plan, sr, None, None, parts, arranged, region=region)[0]

    render(old)
    assert routed == [False, False]
    routed.clear()
    full = render(p)
    for i in (1, 2, 3):
        clip = render(p, (16*i, ("Loop", 1, 1., set(parts))))
        start = round(i*bar)
        for part in parts:
            np.testing.assert_array_equal(clip[part][:round(bar)], full[part][start:start+round(bar)])
    assert routed and all(routed)
