"""Tempo-locked grain texture, effect placement, and the shared mixer controls."""
from copy import deepcopy
import json

import numpy as np
import pytest

from mobile import studio
from sib_studio.core.beatgen import compare, engine as E, granular, motion, producer, workstation as W


@pytest.mark.parametrize("phrase, sound", [
    ("granular piano", "live:grand"),
    ("granular freeze on the Tape Keys", "synth:tapekeys"),
    ("granular texture from a clean guitar", "live:clean"),
    ("granular wash on Stage 73", "live:stage73"),
    ("granular Drift Pad", "synth:drift"),
    ("granular Halo Pad", "synth:halo"),
])
def test_granular_source_stays_on_chords_when_recasting(phrase, sound):
    for words in (phrase, phrase+" and flute", "flute and "+phrase):
        p = E.make_plan("hazy trap beat with "+words, seed=941)
        for q in (p, producer.change_instruments(p, "session")):
            assert q["effect"]["mode"] == "granular"
            assert q["sounds"]["chords"] == sound
            if "flute" in words:
                assert "live:flute" in q["sounds"].values()


def test_granular_exclusions_and_per_part_bypass():
    assert not E.parse_idea("no granular piano, avoid the granular freeze on Stage 73")["roles"]
    assert granular.request("granular wash off")[0] is False
    for seed in range(20):
        for omit in ("no granular", "no effects", "dry chords", "no chord echo"):
            p = E.make_plan("after hours, "+omit, seed=seed)
            assert motion.effective(p) != "granular"
        for idea in ("country instrumental", "acoustic country ballad"):
            assert E.make_plan(idea, seed=seed)["effect"]["mode"] != "granular"
    p = E.make_plan("after hours with granular piano", seed=894)
    for choices in (dict(dry=["chords"]), dict(no_echo=["chords"]), dict(echo=False)):
        q = E.sends.change(p, **choices)
        assert motion.effective(q) == "off" and q["effect"] == p["effect"]
    for choices in (dict(dry=["melody"]), dict(no_echo=["drums"]), dict(room="off"), dict(octave=False)):
        assert motion.effective(E.sends.change(p, **choices)) == "granular"


@pytest.mark.parametrize("name, lead, harmony, placement", [
    ("Afterimage", "live:glass", "synth:drift", "hooks"),
    ("Night ferry", "live:nylon", "synth:tapekeys", "outside"),
])
def test_open_verses_and_complete_hooks_survive_all_three_takes(name, lead, harmony, placement):
    preset = next(s for s in W.catalog()["presets"] if s["name"].endswith(name))
    options = {k:preset[k] for k in ("idea","style","mood","bpm","flow","chord_rhythm")}
    takes = studio.compose(dict(takes=True,options=dict(options,seed=233)))
    for p in takes:
        assert p["effect"]["placement"] == placement and motion.effective(p) == "granular"
        assert p["sounds"]["chords"] == harmony and p["sounds"]["melody"] == lead
        assert not E.voices.used(p) and not p["design"].get("section_parts")
        assert any({"drums", "chords", "bass"} <= parts for role, _, _, parts in E.sections(p) if role=="Hook")
        assert E.reroll(p, "drums")["effect"] == p["effect"]
    # The ordinary instruction for an isolated instrument still applies.
    assert E.prompt.section_requests("chords only in the hook")[1][0]["only"] == ["chords"]
    for length in ("loop","loop8"):
        loop = E.make_plan(**options,seed=233,length=length)
        assert motion.spans(loop["effect"], E.sections(loop)) == [(0,loop["loop_bars"]*16)]


def tone(sr, frames, hz):
    x = .25*np.sin(np.arange(frames)*2*np.pi*hz/sr)
    return np.column_stack((x,x)).astype("f")


@pytest.mark.parametrize("sr,bpm", [(8000,220), (12000,137.5), (16000,40), (24000,137.25), (44100,79)])
def test_grains_carry_the_chord_without_sub_or_folded_highs(sr,bpm):
    p = E.make_plan("late night rap beat with granular piano", seed=4334, bpm=bpm, length="loop")
    n = round(240*sr/bpm)
    x = np.vstack((tone(sr,n,523.), np.zeros((n,2), "f")))
    original = x.copy()
    wet = motion.process(x,sr,p,"chords")-x
    assert not wet[:round(.07*sr)].any() and not wet[n-1:].any()
    assert .01 < np.max(abs(wet)) < .1
    mono = wet[:n].mean(axis=1)
    assert .1 < np.std(wet[:n,0]-wet[:n,1])/(2*np.std(mono)) < .55
    spectrum = abs(np.fft.rfft(mono))**2
    f = np.fft.rfftfreq(n,1/sr)
    assert spectrum[(abs(f-523)<26)|(abs(f-1046)<26)].sum() > .96*spectrum.sum()
    assert 515 < f[spectrum.argmax()] < 531
    for hz in (80.,sr*.498):
        other = tone(sr,n,hz)
        assert np.std(motion.process(other,sr,p,"chords")-other) < .02*np.std(mono)
    np.testing.assert_array_equal(original,x)
    np.testing.assert_allclose(motion.process(x*.25,sr,p,"chords"),(wet+x)*.25,atol=5.e-7)
    assert not np.array_equal(wet+x,motion.process(x,sr,E.sends.change(p,octave=False),"chords"))
    assert not (motion.process(x,sr,p,"chords",score={"chords":[]})-x).any()
    assert np.std(motion.process(x,sr,E.sends.change(p,duck=False),"chords")-x) > np.std(wet)


@pytest.mark.parametrize("mode,part", motion.PART.items())
def test_print_mix_is_linear_and_the_section_edges_are_dry(mode,part):
    sr,bpm=12000,153.25
    form=[["Verse",1,.8,E.PARTS],["Hook",2,1.,E.PARTS],["Bridge",1,.65,E.PARTS]]
    p = motion.change(E.make_plan("after hours instrumental",seed=214,bpm=bpm,
                                  length="auto_song",custom_sections=form),mode)
    first,last = round(sr*240/bpm),round(sr*720/bpm)
    a = np.random.default_rng(402).normal(0.,.08,(round(sr*960/bpm),2)).astype("f")
    saved = a.copy()
    base = motion.process(a,sr,p,part)
    assert not np.array_equal(base,a)
    for percent in (25,50,75):
        q = motion.set_print(p, amount=percent)
        test = motion.process(a,sr,q,part)
        reference = a + (base-a)*(percent*.01)
        np.testing.assert_allclose(test,reference,atol=1.e-7)
        q = motion.set_print(q,placement="hooks")
        test = motion.process(a,sr,q,part)
        np.testing.assert_array_equal(test[:first+1],a[:first+1])
        np.testing.assert_array_equal(test[last-1:],a[last-1:])
        sl = slice(first+sr//20,last-sr//20)
        np.testing.assert_allclose(test[sl],reference[sl],atol=1.e-7)
        assert motion.set_print(q, amount=100, placement="all") == p
    np.testing.assert_array_equal(a,saved)


def test_preview_and_full_print_share_the_section_clock_and_saved_mix(tmp_path):
    sr,bpm=12000,113.25
    form=[["Intro",3,.52,E.PARTS],["Verse",4,.8,E.PARTS],["Hook",8,1.,E.PARTS]]
    p = E.make_plan("after hours with granular piano",seed=5134,bpm=bpm,length="auto_song",custom_sections=form)
    original = deepcopy(p)
    q = studio.edit(p,dict(settings={"effect_placement":"hooks","effect_amount":50}))
    q = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(q))))
    assert p == original and q["effect"]["amount"] == 50 and q["effect"]["placement"] == "hooks"
    score = E.arrange(p)[0]
    assert score == E.arrange(q)[0]
    cache = {k:object() for k in E.PARTS}
    assert set(E.reusable_units(p,q,score,score,[],cache)) == set(E.PARTS)-{"chords"}
    E.write_midi(p,tmp_path/"before.mid")
    E.write_midi(q,tmp_path/"after.mid")
    assert (tmp_path/"before.mid").read_bytes() == (tmp_path/"after.mid").read_bytes()
    step = 15./bpm
    x = np.random.default_rng(238).normal(0.,.05,(round(sr*240*15/bpm),2)).astype("f")
    full = motion.process(x,sr,q,"chords")
    for label in ("Verse","Hook","Hook ending"):
        region = compare.passages(q)[label]
        view = compare.excerpt_plan(q, region)
        samples = slice(round(region[0]*step*sr), round((region[0]+64)*step*sr))
        actual = motion.process(x[samples],sr,view,"chords")
        np.testing.assert_array_equal(actual,full[samples])
        assert np.array_equal(actual,x[samples]) == (label=="Verse")
    off = W.apply_settings(q,{"effect":"off"})
    assert "effect_amount" not in {f["key"] for f in W.settings(off)["Effects & sends"]}
    for changes in ({"effect_amount":25}, {"effect":"off","effect_placement":"all"}):
        with pytest.raises(ValueError):
            W.apply_settings(off,changes)
    assert W.apply_settings(off,{"effect":"granular"}) == q
