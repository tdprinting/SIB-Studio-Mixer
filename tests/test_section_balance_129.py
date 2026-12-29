"""Balance vocal and instrumental verses and keep exposed players centered."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import compare, engine as E, production_mix as mix, refrain, songcraft, studio_depth


def previous(plan):
    copy = deepcopy(plan)
    copy["design"].pop("section_balance", None)
    return copy


def tone(frames, side, sr=12000):
    phase = np.arange(frames, dtype=float)*(2*np.pi/sr)
    mid = np.sin(500*phase)*.09
    difference = np.sin(750*phase)*.09*side
    return np.column_stack((mid+difference, mid-difference)).astype("f")


def width(clip):
    mid, side = studio_depth.stereo_energy(clip)
    return np.sqrt(side/mid)


def test_a_wide_string_bridge_cannot_hide_behind_a_centered_second_keyboard():
    step = 1200
    n = 16*step*8
    form = [("Bridge", 8, .48, {"chords", "counter"}), ("Verse", 8, .77, set(E.PARTS)),
            ("Hook", 8, .98, set(E.PARTS))]
    audio = np.concatenate((tone(n, 1.24), tone(n, .18), tone(n, 1.04)))
    source = audio.copy()
    mix._section_width(audio, "chords", form, step)
    assert width(audio[:n-2*step]) == pytest.approx(.74, abs=.001)
    np.testing.assert_array_equal(audio[n+2*step:2*n-2*step], source[n+2*step:2*n-2*step])
    assert width(audio[2*n+2*step:]) == pytest.approx(.84, abs=.001)
    np.testing.assert_allclose(audio.sum(axis=1), source.sum(axis=1), atol=3e-8)
    assert np.isfinite(audio).all()


def test_side_ride_has_smooth_edges_across_chunks_and_a_constant_direct_signal():
    n = 600000
    y = np.tile(np.array([.58, -.22], dtype="f"), (3*n, 1))
    mix._ride(y, [(0, 1.), (n, .5), (2*n, .86)], 150000, sides=True)
    np.testing.assert_allclose(y.sum(axis=1), .36, atol=6e-8)
    assert np.max(abs(np.diff(y[:, 0]))) < 1.2e-6
    np.testing.assert_allclose(y[[0,n,3*n//2,2*n,-1],0], [.58, .48, .38, .452, .524], atol=2e-6)


@pytest.mark.parametrize("part,players,ratio", [
    ("melody", {"melody_soft"}, .68), ("counter", {"counter", "bass"}, .84),
    ("counter", {"counter"}, .74), ("chords", {"bass"}, 1.),
])
def test_the_width_of_the_player_depends_on_the_section(part, players, ratio):
    n = 19200
    form = [("Verse", 1, .7, players)]
    audible = tone(n, 1.)
    mix._section_width(audible, part, form, n/16)
    assert width(audible) == pytest.approx(ratio, abs=.001)
    for dry in (tone(n, .11), tone(n, 0.), tone(n, 1.4)*1e-6, np.zeros((n, 2), dtype="f")):
        source = dry.copy()
        mix._section_width(dry, part, form, n/16)
        np.testing.assert_array_equal(dry, source)


@pytest.mark.parametrize("idea,player", [
    ("late-night R&B instrumental", "melody"),
    ("country instrumental", "melody"),
    ("country song with pedal steel, guitar and a singer", "counter"),
    ("atmospheric rap beat with melodic verses", "melody"),
    ("psychedelic trap beat", None),
    ("country backing beat", None),
])
def test_verse_balance_follows_the_performed_foreground(idea, player):
    p = E.make_plan(idea, seed=4322, flow="auto", length="auto_song")
    score = E.arrange(p)[0]
    assert mix._verse_player(p, score) == (player, score[player] if player else ())
    if player:
        assert mix._verse_player(dict(p, edited_parts=[player]), score) == (None, ())
    if player == "counter":
        silent = refrain.toggle(refrain.toggle(p, "lead", False), "harmony", False)
        assert mix._verse_player(silent, score) == ("counter", [])
        assert score["counter"]
    assert mix._verse_player(p, None) == (None, ())


def test_verse_ride_tracks_the_phrase_and_leaves_the_hook_and_rhythm_section_intact():
    p = E.make_plan("late-night R&B instrumental", seed=4322, flow="auto", length="auto_song")
    old = previous(p)
    sr, step = 12000, 1200
    n = step*64
    form = [("Verse", 4, .72, set(E.PARTS)), ("Hook", 4, 1., set(E.PARTS))]
    phrase = {"melody": [(16*i, 8., 68, 81) for i in range(4)]}

    def play(plan, part, notes, sections=form):
        y = tone(n*2, .22)
        mix.ride(y, sr, plan, part, sections, step/sr, score=notes)
        return y

    for part in E.PARTS:
        dry = play(old, part, phrase)
        y = play(p, part, phrase)
        if part not in ("chords", "melody"):
            np.testing.assert_array_equal(y, dry)
            continue
        delta = 20*np.log10(np.std(y[:n-3*step])/np.std(dry[:n-3*step]))
        assert delta == pytest.approx(-1.48 if part == "chords" else -.85, abs=.01)
        np.testing.assert_array_equal(y[n+3*step:], dry[n+3*step:])
        np.testing.assert_array_equal(play(p, part, {"melody": [(45, 4., 64, 89)]}), dry)
        for plan in (dict(p, edited_parts=[part]), mix.change(p, False),
                     songcraft.change(p, "studio_depth", False), songcraft.change(p, "verse_theme", False)):
            np.testing.assert_array_equal(play(plan, part, phrase), play(previous(plan), part, phrase))
        for players in ({"chords", "melody"}, {"melody", "bass", "drums"}):
            simple = [("Verse", 4, .72, players), form[-1]]
            np.testing.assert_array_equal(play(p, part, phrase, simple), play(old, part, phrase, simple))


def test_section_balance_only_invalidates_the_three_music_buses():
    p = E.make_plan("psychedelic trap instrumental with an eight-bar beat switch", seed=4322, flow="auto")
    old = previous(p)
    assert p["design"]["section_balance"] == 1
    score = E.arrange(p)[0]
    assert not E.score_changes(score, E.arrange(old)[0]) and not E.performance_changes(p, old)
    cached = {part: object() for part in E.PARTS}
    for a, b in ((p, old), (old, p)):
        reuse = E.reusable_units(a, b, score, score, (), cached)
        assert reuse == {k: cached[k] for k in ("bass", "drums")}
    assert E.reusable_units(p, deepcopy(p), score, score, (), cached) == cached
    loop = [("Loop", 4, 1., set(E.PARTS))]
    dry = tone(96000, 1.3)
    wet = dry.copy()
    mix.ride(dry, 12000, old, "chords", loop, .125, score=score)
    mix.ride(wet, 12000, p, "chords", loop, .125, score=score)
    np.testing.assert_array_equal(dry, wet)


def test_a_quiet_bridge_tune_can_take_over_from_the_hook_without_lifting_the_whole_track():
    p = E.make_plan("psychedelic trap instrumental with an eight-bar beat switch", seed=4322, flow="auto")
    assert mix.bridge_lead(p)
    old = deepcopy(p)
    old["design"].pop("bridge_balance")
    assert not mix.bridge_lead(old)
    sr, step = 12000, 1200
    n = 64*step
    sections = [("Hook", 4, 1., set(E.PARTS)), ("Bridge", 4, .5, {"counter", "chords"}),
                ("Hook", 4, 1., set(E.PARTS))]
    phrase = [(64+8*i, 5., 67, 78) for i in range(8)]
    def play(plan, part="counter", notes=phrase, peak=None, form=sections, volume=.23):
        y = tone(3*n, .1)
        y[n:2*n] *= volume
        if peak:
            y[n+n//2] = peak
        mix.ride(y, sr, plan, part, form, step/sr, score={"counter": notes})
        return y

    dry, wet = play(old), play(p)
    np.testing.assert_array_equal(dry[:n-3*step], wet[:n-3*step])
    np.testing.assert_array_equal(dry[2*n+3*step:], wet[2*n+3*step:])
    center = slice(n+3*step, 2*n-3*step)
    lift = 20*np.log10(np.std(wet[center])/np.std(dry[center]))
    assert 5. < lift <= 7.501
    assert np.max(np.abs(play(p, peak=.39))) <= .42001
    for part in ("bass", "drums", "melody", "chords"):
        np.testing.assert_array_equal(play(old, part), play(p, part))
    for options in (dict(notes=[]), dict(notes=phrase[:2]), dict(volume=1.4),
                    dict(form=[sections[0], ("Bridge", 4, .6, set(E.PARTS)), sections[2]])):
        np.testing.assert_array_equal(play(old, **options), play(p, **options))
    for q in (dict(p, edited_parts=["counter"]), dict(p, edited_parts=["chords"]),
              songcraft.change(p, "bridge_theme", False), songcraft.change(p, "studio_depth", False),
              mix.change(p, False), previous(p)):
        control = deepcopy(q)
        control["design"].pop("bridge_balance")
        np.testing.assert_array_equal(play(control), play(q))


def test_bridge_audition_and_bus_cache_follow_the_featured_instrument():
    p = E.make_plan("late-night R&B instrumental", seed=4324, flow="auto")
    assert mix.bridge_lead(p)
    old = deepcopy(p)
    old["design"].pop("bridge_balance")
    assert E.arrange(p) == E.arrange(old)
    clip = compare.excerpt_plan(p, compare.passages(p)["Bridge"])
    assert mix.bridge_lead(clip)
    assert not mix.bridge_lead(compare.excerpt_plan(old, compare.passages(old)["Bridge"]))
    assert not mix.bridge_lead(compare.excerpt_plan(p, compare.passages(p)["Hook"]))
    assert "_audition" not in E.serializable_plan(clip)
    score = E.arrange(p)[0]
    cached = {part: object() for part in E.PARTS}
    for a,b in ((p, old), (old, p)):
        assert E.reusable_units(a,b,score,score,(),cached) == {
            k: v for k,v in cached.items() if k != "counter"}
