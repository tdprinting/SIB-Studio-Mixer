"""Check translation of the actual drum bus without changing the written hits."""
import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, mixing, production_mix, songcraft


def pair(kit, style="melodic_trap"):
    idea = "country rock instrumental" if style == "country" else ""
    p = E.make_plan(idea, style=style, flow="float" if style == "melodic_trap" else "auto",
                    sounds={"drums":"kit:"+kit}, seed=4321, length="loop")
    old = dict(p, design={k:v for k,v in p["design"].items() if k!="kit_presence"})
    assert not production_mix.kit_presence(old)
    return old, p


@pytest.mark.parametrize("kit, style, profile", (
    ("melodic_trap", "melodic_trap", "velvet"), ("softroom", "melodic_trap", "soft"),
    ("dryroom", "melodic_trap", "dry"), ("rnb", "rnb", "after_hours"),
    ("country", "country", "highway"), ("roadhouse", "country", "highway"),
))
def test_kit_profile_only_invalidates_the_mixed_drums(kit, style, profile):
    old, p = pair(kit, style)
    assert production_mix.kit_presence(p) == profile
    assert production_mix.kit_presence(dict(p, edited_parts=["drums"])) == profile
    for q in (dict(p, palette="acoustic"), dict(p, density="original"),
              dict(p, reference={"bpm":97}), dict(p, sounds=dict(p["sounds"], drums="kit:ref")),
              songcraft.change(p, "studio_depth", False), production_mix.change(p, False)):
        assert production_mix.kit_presence(q) is None
    score = E.arrange(p)[0]
    assert score == E.arrange(old)[0]
    assert not E.performance_changes(p,old)
    cache = {part: object() for part in E.PARTS}
    valid = E.reusable_units(old, p, score, score, (), cache)
    assert valid == {part: bus for part,bus in cache.items() if part!="drums"}


def test_no_extra_makeup_on_loud_claps_and_untargeted_kits():
    def delta(plans, voice, db):
        mic = np.full((800,2), 10**(db/20), dtype="f")
        a,b = (production_mix.strike_gain(p,voice,mic,16000,[(0,127)],1.) for p in plans)
        return 20*np.log10(b/a)
    velvet = pair("melodic_trap")
    assert delta(velvet,"clap",-38) == pytest.approx(2.65)
    assert delta(velvet,"clap",-16) == 0
    assert delta(velvet,"hat",-28) == 0
    assert delta(pair("softroom"),"hat",-22) == pytest.approx(-1.3)
    assert delta(pair("rnb","rnb"),"hat",-41) == pytest.approx(2.4)
    assert delta(pair("rnb","rnb"),"hat",-22) == 0
    assert delta(pair("wideclap"),"clap",-38) == 0
    assert not production_mix.kit_presence(E.make_plan("country ballad",seed=52))


@pytest.mark.parametrize("sr", (8000, 24000, 44100, 48000))
def test_rnb_room_mallet_is_audible_above_the_bass_with_its_original_dynamics(sr):
    old, p = pair("rnb", "rnb")
    p = dict(p, bpm=120)
    t = np.arange(sr//2)/sr
    head = (.40*np.sin(2*np.pi*66*t)+.028*np.sin(2*np.pi*720*t))*np.exp(-t*21)
    x = np.tile(np.r_[head,head*.45].astype("f")[:,None],(1,2))
    def play(test):
        y = x.copy()
        production_mix.kick_attack(test, y, [(0,"kick",115),(4,"kick",58)],sr)
        return y
    y = play(p)
    assert .03 < np.max(abs(y-x)) <= .241
    assert not y[0].any()
    np.testing.assert_array_equal(y[round(.032*sr):sr//2], x[round(.032*sr):sr//2])
    np.testing.assert_allclose(y[sr//2:], y[:sr//2]*.45, atol=1.e-5)
    # The close microphone has its own, brighter transient.
    inside = dict(p, design=dict(p["design"],inside_kick=1))
    np.testing.assert_array_equal(play(inside), play(dict(old, bpm=120)))
    def component(audio, hz, seconds):
        n = round(seconds*sr)
        return abs(np.sum(audio[:n,0]*np.hanning(n)*np.exp(2j*np.pi*hz*t[:n])))
    # Meter the mallet at the attack; use several cycles to check the shell.
    assert 2.5 < component(y,720,.018)/component(x,720,.018) < 3.55
    assert component(y,66,.085) == pytest.approx(component(x,66,.085), rel=.001)


@pytest.mark.parametrize("kit, lift", (("melodic_trap",3.6),("dryroom",4.5),("softroom",5.6)))
def test_close_snare_has_more_wire_relative_to_the_shell(kit, lift):
    sr = 24000
    t = np.arange(sr//4) / sr
    wave = .018*(np.sin(2*np.pi*200*t)+np.sin(2*np.pi*6000*t))
    x = np.repeat(wave.astype("f")[:,None], 2, axis=1)
    def tilt(p):
        bus = mixing.drums_bus({"snare":x}, sr, p, [(0,"snare",110)])
        body = bus[sr//100:sr//20,0]
        power = abs(np.fft.rfft(body*np.hanning(len(body))))
        return 20*np.log10(power[240]/power[8])
    old,p = pair(kit)
    assert tilt(p)-tilt(old) == pytest.approx(lift, abs=.35)


@pytest.mark.parametrize("kit", ("country", "roadhouse"))
def test_only_the_highway_closed_hat_comes_forward(kit):
    sr = 16000
    x = np.random.default_rng(4).normal(0,.005,(sr//4,2)).astype("f")
    old,p = pair(kit,"country")
    for name in ("hat","openhat","snare"):
        dry,wet = (mixing.drums_bus({name:x},sr,q,[(0,name,75)]) for q in (old,p))
        if name=="hat":
            # The first four milliseconds precede the room return.
            assert np.std(wet[:64])/np.std(dry[:64]) == pytest.approx(1.58,abs=.01)
        else:
            np.testing.assert_array_equal(wet,dry)
