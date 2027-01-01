"""Synthetic guide controls for the automatic, straight backbeat."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import (arrangement, director_hands as hands,
                                     director_presence as presence, director_score, session)


def _plan(bright=False):
    g = {k: [0.]*16 for k in ("kick", "snare", "clap", "hat")}
    g["kick"][0], g["kick"][11] = .9, .63
    g["hat"][4] = g["hat"][12] = .42
    g["snare"][4] = g["snare"][12] = .87
    for s in ((6, 9) if bright else (7,)):
        g["hat"][s], g["snare"][s] = .31, .13
    d = dict(mode="pulse", version=1, pocket=2, hand_response=1, source="library", half=False, staging=True,
             balance=[-15., -23., -25., -24., -18. if bright else -27., 5.],
             groove=g, kit_profile=dict(hand=[1., -3., -14. if bright else -8.]))
    return dict(director=d, seed=61, palette="session", density="balanced", swing=.11, bpm=96,
                style="boombap", sounds=dict(drums="kit:dryroom"), design=dict(session_mix=1),
                rhythm=dict(fills="auto", bass="auto", seed=61, sub=True))


def test_require_coincident_hand_and_hat_and_bright_automatic_kit():
    p = _plan()
    old = dict(p, director=p["director"].copy())
    del old["director"]["hand_response"]
    assert presence.profile(old) is None
    assert presence.profile(old, writing=True) == presence.profile(p) == (0., (7,))
    assert presence.profile(_plan(True)) == (1., (6, 9))
    for change in (dict(source=None), dict(mode="classic"), dict(mode="space"), dict(pocket=1),
                   dict(half=True), dict(staging=False), dict(kit_profile={}), dict(groove=None),
                   dict(balance=[-11., -24., -26., -25., -27., 3.])):
        assert not presence.profile(dict(p, director=dict(p["director"], **change)))
    for change in (dict(treatment={"enabled": False}), dict(palette="acoustic"), dict(humanize=0),
                   dict(kit_source={"id": 7}), dict(edited_parts=["drums"]), dict(style="country"),
                   dict(take="Space"), dict(idea="quiet drums"), dict(idea="short claps"),
                   dict(sounds={"drums": "kit:softroom"}), dict(sounds={"drums": "kit:ref"}),
                   dict(rhythm={"soft_snare": True})):
        assert not presence.profile(dict(p, **change))
    for override in (dict(backbeat="off"), dict(backbeat="stack"), dict(hand_mic="clap"),
                     dict(omit_hits=True), dict(session_mix=0)):
        assert not presence.profile(dict(p, design=dict(p["design"], **override)))
    for voice, step, value in (("hat", 7, .05), ("snare", 7, .05),
                               ("snare", 4, .25), ("kick", 7, .77)):
        q = deepcopy(p)
        q["director"]["groove"][voice][step] = value
        assert not presence.profile(q)


def test_pinned_answers_obey_window_role_mutes_and_backbeat_edits():
    p = _plan()
    chart = [(arrangement.Bar("Hook", 0, i, 8, False, False, 1., 16), (), {"drums", "bass"})
             for i in range(8)]
    base = [(0, "kick", 116), (2, "hat", 58), (4, "snare", 105), (12, "snare", 110)]
    src = dict(drums=[(16*i+s, k, v) for i in range(8) for s, k, v in base], bass=[])

    def replies(q, level=director_score.PLAY, stop=16):
        rows = [[level, 2, 2, 2, 2, stop] for _ in chart]
        out = deepcopy(src)
        director_score.kit(q, out, chart, rows)
        return [(t, k) for t, k, _ in out["drums"] if k == "rim"]

    r = replies(p)
    assert r and all(t%16 == 7 and t < 7*16 for t, _ in r)
    assert not replies(p, stop=14)
    for level in (director_score.REST, director_score.HANDS, director_score.NO_HATS, director_score.SOFT):
        assert not replies(p, level)
    for key, value in (("backbeat", "clap"), ("hat_style", "straight"), ("hat_request", "eighths")):
        assert not replies(dict(p, design=dict(p["design"], **{key: value})))
    assert not replies(dict(p, rhythm=dict(p["rhythm"], fills="off")))
    assert not replies(dict(p, edited_parts=["drums"]))
    assert replies(dict(p, rhythm=dict(p["rhythm"], hook_edits=[{"kick": [1]}]))) == r


def test_leave_ghosts_rolls_and_quiet_bars_alone():
    bar = arrangement.Bar("Hook", 0, 0, 8, False, False, 1., 16)
    profile = presence.profile(_plan())
    base = [(4, "snare", 106), (12, "snare", 102)]
    for row in (base[:1], [(4, "snare", 72), base[1]], base+[(7, "clap", 43)],
                base+[(7, "kick", 93)], base+[(7.5, "hat", 33)], base+[(7, "perc", 39)]):
        expected = list(row)
        assert presence.reply(row, profile, bar, {"snare", "clap"}) == expected
    out = presence.reply(base, profile, bar, {"snare", "clap"})
    assert len(out) == 3 and out[-1][:2] == (7, "rim")


def test_paired_pickup_alternates_the_kit_and_leans_into_the_second():
    profile = presence.profile(_plan(True))
    voices = {"clap", "snare"}
    for k in voices:
        base = [(4, k, 108), (12, k, 112)]
        for i in (0, 1):
            bar = arrangement.Bar("Hook", 0, i, 8, False, False, 1., 16)
            hits = presence.reply(base, profile, bar, voices)
            assert hits[:2] == base and len(hits) == 4
            lead, answer = sorted(hits[2:])
            assert lead[0] == 6 and answer[0] == 9
            assert lead[1] != k == answer[1]
            assert lead[2] + 4 < answer[2] < 108


@pytest.mark.parametrize("sr", [8000, 24000, 44100, 48000])
@pytest.mark.parametrize("bright", [False, True])
def test_release_is_deterministic_bounded_and_keeps_soft_notes(monkeypatch, sr, bright):
    monkeypatch.setattr(session, "installed", lambda: True)
    p = _plan(bright)
    player = hands.player(p)
    assert len(player) == 7
    assert hands.room(player) == hands.room(player[:6])
    for key in ("hat", "kick"):
        q = dict(p, rhythm=dict(p["rhythm"], hook_edits=[{key: [3]}]))
        assert hands.player(q) == player
    q = dict(p, rhythm=dict(p["rhythm"], hook_edits=[{"snare": [3]}]))
    assert hands.player(q) is None
    t = np.arange(round(sr*.29), dtype=np.float32)/sr
    x = np.random.default_rng(54).standard_normal(len(t)).astype(np.float32)*.2*np.exp(-45*t)
    saved, cache = x.copy(), {}

    def play(step=4, vel=104, voice="snare", tone=player):
        return hands.play(x, sr, step, voice, vel, 2, tone, cache)

    a, b = play(tone=player[:6]), play()
    assert np.all(np.isfinite(b)) and not b[round(.23*sr):].any()
    assert np.max(abs(b)) <= np.max(abs(a))*(1.351 if bright else 1.001)
    tail = slice(round(.073*sr), round(.138*sr))
    assert np.linalg.norm(b[tail]) > 1.8*np.linalg.norm(a[tail])
    for edit in (dict(vel=40), dict(vel=74), dict(step=3), dict(voice="rim")):
        np.testing.assert_array_equal(play(**edit), play(tone=player[:6], **edit))
    cache.clear()
    np.testing.assert_array_equal(play(), b)
    np.testing.assert_array_equal(x, saved)
