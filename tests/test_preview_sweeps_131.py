"""Four-bar phone and comparison playback follows the saved transition choices."""
import numpy as np

from sib_studio.core.beatgen import compare, engine, mixing, workstation


def _preview(plan, name):
    region = compare.passages(plan)[name]
    excerpt = compare.excerpt_plan(plan, region)
    loop = dict(excerpt, loop_bars=4, custom_sections=None,
                _audition=dict(excerpt["_audition"], role=region[1][0]))
    return region[0], loop


def _print(x, plan, sr):
    return mixing.apply_section_sweeps(x, sr, plan, engine.sections(plan), 15 / plan["bpm"])


def test_filtered_intro_still_works_when_studio_depth_is_disabled():
    p = workstation.compose(False, idea="full dark trap piano instrumental", seed=24,
                            length="auto_song", palette="session")[0]
    assert engine.song_lead.active(p)
    sr = 12000
    x = np.random.default_rng(7).normal(0, .1, (round(64 * 15 / p["bpm"] * sr), 2)).astype("f")
    for enabled in (False, True):
        plan = workstation.apply_settings(p, {"studio_depth": False, "intro_sweep": enabled})
        assert not engine.studio_depth.active(plan)
        start, excerpt = _preview(plan, "Intro")
        assert start == 0 and excerpt["_audition"]["sweep_bars"] == 4
        heard = _print(x, excerpt, sr)
        np.testing.assert_allclose(heard, _print(x, plan, sr), atol=1.e-6)
        if enabled:
            assert np.std(heard-x) > .02
        else:
            np.testing.assert_array_equal(heard, x)
        loop = dict(plan, length="loop", custom_sections=None, loop_bars=4)
        assert _print(x, loop, sr) is x


def test_depth_off_uses_the_full_filter_clock_and_unshifted_bridge_brake():
    sr = 8000
    p = workstation.compose(False, idea="trap with piano", seed=85, length="auto_song", bpm=117)[0]
    p = workstation.apply_settings(p, {"studio_depth": False})
    form = [["Intro", 8, .6, engine.PARTS], ["Bridge", 8, .7, engine.PARTS],
            ["Hook", 4, 1., engine.PARTS], ["Outro", 8, .5, engine.PARTS]]
    p = dict(p, custom_sections=form, transitions=dict(intro_sweep=True, bridge_tape_stop=True,
                                                       hook_drop_beats=2.))
    sps = 15 / p["bpm"]
    n = int((28*16*sps + 2.5)*sr)
    x = np.random.default_rng(93).normal(0, .1, (n, 2)).astype("f")
    saved = x.copy()
    full = _print(x, p, sr)
    for passage in ("Intro", "Intro ending", "Bridge", "Bridge ending", "Outro", "Outro ending"):
        start, excerpt = _preview(p, passage)
        a, b = int(start*sps*sr), int((start+64)*sps*sr)
        heard = _print(x[a:b + round(2.5*sr)], excerpt, sr)
        # A standalone excerpt starts with an empty filter history.
        np.testing.assert_allclose(heard[sr//30:b-a], full[a+sr//30:b], atol=3.e-6)
        if passage == "Bridge ending":
            assert np.std(heard[b-a-sr//3:b-a]) > .001
            assert not heard[b-a:].any()
        if passage == "Outro ending":
            assert not heard[-1].any()
    np.testing.assert_array_equal(x, saved)
