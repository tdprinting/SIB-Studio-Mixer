"""Lead throws use the played subdivision; room, dry performance and old takes stay put."""
import numpy as np
import pytest

from sib_studio.core.beatgen import drums, echo_pocket, mixing, motion, sends, studio_depth


SR = 12000
STEP = 1500


def take(mode="dub"):
    return dict(style="boombap", bpm=120., swing=.24, writing=1, arrangement_seed=17,
                sounds={"drums": "kit:boombap", "melody": "live:vibes"},
                rhythm={"groove_version": 2}, rap={"flow": "swing", "phrasing": 2},
                design={"version": 2, "studio_depth": 1, "echo_pocket": 1},
                effect=dict(mode=mode, depth=1., phase=0, period=3, version=1))


def old(p):
    return dict(p, design={k: v for k, v in p["design"].items() if k != "echo_pocket"})


def line(*steps):
    return {"melody": [(t, 1.2, 68, 96) for t in steps]}


def pluck(x, start):
    x[start:start+600] = (.25*np.cos(np.arange(600)*.37))[:, None]


@pytest.mark.parametrize("start,division", [(0, 16), (1, 16), (2, 8)])
def test_throws_follow_each_swung_destination_and_keep_source(start, division):
    p = take()
    p["design"]["swing_division"] = division
    swing = drums.swing_for(p)
    def frame(t):
        return round(drums.apply_swing(t, swing)*STEP)
    x = np.zeros((16*STEP, 2), "f")
    pluck(x, frame(start))
    ref = x.copy()
    ev = line(start)
    form = [("Loop", 1, 1., {"melody"})]
    for plan in (old(p), p):
        for y in (motion.process(x, SR, plan, "melody", score=ev),
                  studio_depth.print_space(x, SR, plan, "melody", ev, form)):
            wet = y-x
            for k in (3, 6):
                dest = frame(start+k) if plan is p else frame(start)+k*STEP
                # A filtered prior repeat can leave float32 subnormals.
                assert np.max(abs(wet[dest-100:dest+1])) < 1.e-8
                assert np.max(abs(wet[dest+1:dest+100])) > .001
    np.testing.assert_array_equal(x, ref)


@pytest.mark.parametrize("mode", ["dub", "octave"])
def test_an_earlier_release_and_an_empty_bar_cannot_trigger_an_answer(mode):
    p = take(mode)
    x = np.zeros((32*STEP, 2), "f")
    x[:18*STEP] = .36  # a previous sustained note, louder than the real pick
    pluck(x, 18*STEP)
    ev = line(18)
    out = motion.process(x, SR, p, "melody", score=ev)
    dest = round((21.24 if mode == "dub" else 22)*STEP)
    np.testing.assert_array_equal(out[:dest], x[:dest])
    assert np.max(abs(out[dest:dest+500]-x[dest:dest+500])) > .005
    np.testing.assert_array_equal(motion.process(x, SR, p, "melody", score=line()), x)
    assert np.any(motion.process(x, SR, old(p), "melody", score=ev)[:dest] != x[:dest])


def test_collision_dip_is_linked_and_does_not_erase_the_dub_or_touch_the_pick():
    x = np.zeros((16*STEP, 2), "f")
    pluck(x, 0)
    j = round(3.24*STEP)
    pluck(x, j)
    ref = x.copy()
    p = take()
    clear = motion.process(x, SR, p, "melody", score=line(0))-x
    busy = motion.process(x, SR, p, "melody", score=line(0, 3))-x
    window = slice(j, j+360)
    assert np.std(busy[window]) > .0001
    np.testing.assert_allclose(busy[window], .19*clear[window], atol=4.e-8)
    np.testing.assert_array_equal(busy[6*STEP:7*STEP], clear[6*STEP:7*STEP])
    np.testing.assert_array_equal(x, ref)


def test_odd_bar_region_matches_song_clock_including_placement_pan_and_amount():
    p = dict(take(), bpm=137.25, custom_sections=[("Verse", 1, .8, {"melody"}), ("Hook", 1, 1., {"melody"})])
    p = motion.set_print(p, placement="hooks")
    step = 15.*SR/p["bpm"]
    origin = round(16*step)
    x = np.zeros((round(32*step), 2), "f")
    pluck(x, 0)
    pluck(x, round(18.03*step))
    ev = line(0, 18.03)
    view = dict(p, custom_sections=p["custom_sections"][1:],
                _audition=dict(start=16, effect_spans=[(16, 32)]))
    y = motion.process(x, SR, p, "melody", score=ev)
    np.testing.assert_array_equal(y[:origin], x[:origin])
    assert np.max(abs(y-x)) > .01
    quiet = motion.process(x, SR, motion.set_print(p, amount=25), "melody", score=ev)
    np.testing.assert_allclose(quiet-x, .25*(y-x), atol=3.e-8)
    cut = motion.process(x[origin:], SR, view, "melody", score=line(2.03))
    np.testing.assert_array_equal(cut, y[origin:])
    whole = studio_depth.print_space(x, SR, p, "melody", line(18.03), p["custom_sections"])
    part = studio_depth.print_space(x[origin:], SR, view, "melody", line(2.03), view["custom_sections"])
    assert np.max(abs(part-x[origin:])) > .01
    np.testing.assert_array_equal(part, whole[origin:])


def test_automatic_echoes_leave_space_for_the_next_note_and_preserve_room_only():
    p = dict(take(), style="rnb", direction="night", rap=None,
             custom_sections=[("Loop", 1, 1., {"melody"})],
             treatment=dict(enabled=True, route="night", tone=2, seed=115, air=1.))
    p = sends.change(p, octave=False, duck=True)
    x = np.zeros((16*STEP, 2), "f")
    j = round(9.24*STEP)
    pluck(x, 0)
    pluck(x, j)
    ref = x.copy()
    ev = line(0, 9)
    def bus(plan):
        src = studio_depth.print_space(x, SR, plan, "melody", ev, plan["custom_sections"])
        return mixing.music_bus(src, SR, plan, "melody", 1., score=ev)
    for q in (sends.change(p, echo=False), sends.change(p, dry=["melody"]),
              dict(p, edited_parts=["melody"])):
        np.testing.assert_array_equal(bus(q), bus(old(q)))
    base = bus(sends.change(p, echo=False))
    new, previous = bus(p)-base, bus(old(p))-base
    assert 0 < np.std(new[j-300:j]) < .45*np.std(previous[j-300:j])
    assert .0001 < np.std(new[6*STEP:7*STEP]) < np.std(previous[6*STEP:7*STEP])
    np.testing.assert_array_equal(x, ref)


def test_attack_protection_is_block_independent_even_on_close_notes():
    clock = echo_pocket.LeadClock(take(), SR, line(43.5, 44, 44.2))
    x = np.ones((68000, 2), "f")
    direct = .2*x
    clip = x[64000:].copy()
    clock.protect(x, direct=direct)
    clock.protect(clip, 64000, direct=direct[64000:])
    np.testing.assert_array_equal(clip, x[64000:])
    assert np.min(x) == pytest.approx(.2+.8*.19)


@pytest.mark.parametrize("mode", ["dub", "octave", "reverse", "slap", "dusk"])
def test_legacy_unscored_edited_and_decorative_effects_keep_their_clock(mode):
    p = take(mode)
    x = np.random.default_rng(2).normal(0., .1, (16*STEP, 2)).astype("f")
    def render(plan, score=line(2)):
        return motion.process(x, SR, plan, "melody", score=score)
    legacy = render(old(p))
    for q in (dict(p, edited_parts=["melody"]), dict(p, style="country"),
              dict(p, design=dict(p["design"], echo_pocket=2)), dict(p, reference={"bpm": 120})):
        np.testing.assert_array_equal(render(q), legacy)
    np.testing.assert_array_equal(render(p, None), legacy)
    if mode in ("reverse", "slap", "dusk"):
        np.testing.assert_array_equal(render(p), legacy)
    assert render(sends.change(p, dry=["melody"])) is x
