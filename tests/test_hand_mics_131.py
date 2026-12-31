"""Focused trap backbeats keep a kit's attack and leave the written time alone."""
import numpy as np
import pytest

from sib_studio.core.beatgen import backbeat, balance, engine as E, producer, texture, workstation


def _take(kit, energy=.84, request=""):
    plan = workstation.compose(False, idea="dark melodic trap beat " + request,
                               seed=833, root=6, bpm=140, length="auto_song", style="melodic_trap",
                               energy=energy, sounds={"drums": "kit:" + kit})[0]
    plan["rhythm"]["soft_snare"] = False
    return plan


@pytest.mark.parametrize("kit,energy,mode", [
    ("dryroom", 1.1, "written"), ("softroom", .84, "snare"), ("crossstick", .97, "snare"),
    ("nightwire", 1.11, "hooks"), ("dustcut", .91, "written"), ("dustcut", 1.08, "hooks"),
])
def test_focused_bounce_keeps_the_kit_mic_and_the_kick(kit, energy, mode):
    plan = _take(kit, energy)
    p = producer._take(plan, "Bounce")
    assert backbeat.style(p) == mode
    assert backbeat.style(E.deserialize_plan(E.serializable_plan(p))) == mode
    assert all(backbeat.style(producer._take(plan, label)) == "written" for label in ("Space", "Hook"))
    played, bands = E.arrange(p)
    stack, other = E.arrange(backbeat.change(p, "hooks"))
    assert bands == other and played["bass"] == stack["bass"]
    assert [n for n in played["drums"] if n[1] not in balance.BACK] == [
        n for n in stack["drums"] if n[1] not in balance.BACK]


def test_no_blanket_stack_or_override_of_request():
    p = _take("nightwire", 1.12)
    p["rhythm"]["soft_snare"] = True
    assert backbeat.style(producer._take(p, "Bounce")) == "written"
    for request, mode in (("classic backbeat", "written"), ("rim clicks", "rim"),
                          ("layered backbeat on hooks", "hooks")):
        take = producer._take(_take("crossstick", request=request), "Bounce")
        assert backbeat.style(take) == mode


def test_same_round_robin_cannot_double_identical_noise_under_a_layered_clap():
    rate = 24000
    # Null the recording to measure only the two noise layers.
    source = np.zeros(rate, np.float32)
    treatment = dict(seed=34, tone=2, route="haze", close_mics=True, recorded_kit="float")
    kit = {**treatment, "hand_kit": "nightwire"}
    cache = {}
    def hit(name, config):
        return texture.hit(source, name, rate, config, 0, cache, False)[:2400]
    snare = hit("snare", kit)
    assert np.array_equal(snare, hit("snare", treatment))
    assert np.corrcoef(snare, hit("clap", treatment))[0, 1] > .85
    palm = hit("clap", kit)
    assert abs(np.corrcoef(snare, palm)[0, 1]) < .2
    assert np.array_equal(palm, texture.hit(source, "clap", rate, kit, 0, {}, False)[:2400])


def test_tips_and_brushes_retain_their_cymbal_body_while_bright_hats_stay_bright():
    sr = 24000
    source = np.random.default_rng(123).standard_normal(sr).astype(np.float32) * .05
    config = dict(seed=88, tone=0, route="haze", close_mics=True, recorded_kit="float")
    cache = {}
    def hat(kit):
        return texture.hit(source, "hat", sr, dict(config, hand_kit=kit), 2, cache, False)
    def decay(x):
        power = np.cumsum(x**2)
        return np.searchsorted(power, .9 * power[-1])
    old = hat(None)
    assert np.array_equal(old, hat("nightwire"))
    assert all(decay(hat(k)) > decay(old)*1.25 for k in ("softroom", "dryroom", "melodic_trap"))
