"""Generated notes, control curves and printed audio must agree on the same take."""
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import ambience, balance, engine as E, mixing, producer, sketching
from sib_studio.core.beatgen.arrangement import Bar


def clip_plan(style="rnb", seed=7292, **kw):
    phrase = tuple((16*b+t, d, 65 + 2*(b%2), v) for b in range(4)
                   for t,d,v in [(0,5,96),(6,2.8,84),(10,1.7,91),(12,1.2,79),(14,1.2,88)])
    support = tuple(tuple(float(i == m%12) for i in range(12)) for _,_,m,_ in phrase)
    sketch = sketching.Sketch(94, melody=phrase, phrase_bars=4, source_bpm=94,
                              support=support, player="live:stage73")
    return E.make_plan(style=style, seed=seed, sketch=sketch, root=0, scale="major",
                       progression=[3,4,3,4], **kw)


def test_late_writers_resolve_one_foot_and_cymbal_without_burying_triplets():
    plan = clip_plan()
    bar = Bar("Hook", 0, 0, 8, False, False, 1., 16)
    played = [(0,"kick",117),(6,"kick",91),(7,"kick",108),(7,"kick",77),
              (4.04,"clap",99),(4,"snare",68),(14,"rim",72),(14,"shaker",65),
              (14,"openhat",71),(10,"hat",80),(10.6667,"hat",72),(11.3333,"hat",63)]
    result = balance.hands(plan, bar, balance.feet(plan, bar, played))
    assert [t for t,v,_ in result if v=="kick"] == [0,6]
    assert [v for _,v,_ in result if v in balance.BACK] == ["clap"]
    assert [v for t,v,_ in result if t==14] == ["openhat"]
    assert [t for t,v,_ in result if v=="hat"] == [10,10.6667,11.3333]
    for override in (dict(edited_parts=["drums"]),dict(reference={"bpm":94}),dict(density="original")):
        p = dict(plan, **override)
        assert balance.hands(p, bar, balance.feet(p,bar,played)) == played


@pytest.mark.parametrize("style", ["trap","boombap","rnb","melodic_trap","country","drill"])
def test_song_lock_and_clip_anchors_across_density_changes(style):
    p = clip_plan(style, custom_sections=[["Hook",4,1.,E.PARTS],["Verse",8,.73,E.PARTS],
                                          ["Bridge",4,.63,["chords","counter"]]])
    original = deepcopy(p)
    scores = {}
    for mode in balance.DENSITY:
        q = E.set_rhythm(dict(p,density=mode), "bass", "lock")
        ev, bars = E.arrange(q)
        assert bars == 16
        assert [n[:3] for n in ev["melody"] if n[0]<64] == [n[:3] for n in p["melody"] if n[0]<64]
        kicks = [t for t,v,_ in ev["drums"] if v == "kick"]
        assert kicks == [n[0] for n in ev["bass"]]
        assert max(t for t,*_ in ev["drums"]) < 192
        if mode != "original":
            cymbals = sorted(t for t,v,_ in ev["drums"] if v in balance.CYMBALS)
            assert all(b-a >= .27 for a,b in pairwise(cymbals) if a//16 == b//16)
            assert all(b-a >= 1.75 for a,b in pairwise(kicks) if a//16 == b//16)
            bridge = [n for n in ev["counter"] if n[0]>=192]
            assert bridge and all(d > 0 and t+d <= 256 for t,d,*_ in bridge)
        scores[mode] = ev
    assert len(scores["open"]["drums"]) < len(scores["full"]["drums"])
    assert p == original


def test_rest_and_room_follow_held_notes_and_ignore_manual_parts():
    p = clip_plan()
    ev = dict(melody=[(15.,7.,70,100)],counter=[])
    # Right after a control block boundary, check that gain is applied once.
    a = np.ones((102401,2),np.float32)
    balance.make_room(a,10000,p,"chords",ev,.4)
    assert a[50000,0] == 1 and a[65500,0] < .8 and a[-1,0] == 1
    assert np.max(np.abs(np.diff(a[:,0]))) < .001
    b = np.ones_like(a)
    balance.make_room(b,10000,dict(p,edited_parts=["chords"]),"chords",ev,.4)
    assert np.all(b == 1)
    ev["melody"] = [(23.,5.,65,79)]
    balance.make_room(b,10000,p,"chords",ev,.4)
    assert b[-1,0] == pytest.approx(b[-2,0])


def test_drums_preserve_accent_contrast_and_mix_before_the_fader():
    sr = 12000
    p = clip_plan(length="loop")
    step = 15/p["bpm"]
    loud = np.repeat(np.tile([.78,.51,.14,.08],8),sr//10).astype("f")[:,None]
    managed = loud.copy()
    balance.calibrate(managed,sr,p,"drums")
    assert np.max(managed)<.4
    np.testing.assert_allclose(managed/loud,(managed/loud)[0,0],rtol=1.e-6)
    raw, ev = E.render_raw(p,sr)
    unit = E.process_stems(p,raw,ev,sr,step,False)
    q = dict(p,gains=dict(p["gains"],drums=.36,melody=0.,chords=.67))
    out = E.process_stems(q,raw,ev,sr,step)
    for k,y in out.items():
        np.testing.assert_allclose(y,unit[k]*q["gains"][k],atol=1.e-6)
    changed = dict(ev,melody=[])
    cached = E.reusable_units(p,q,ev,changed,["melody"],unit)
    assert set(cached) == {"bass","drums"}


def test_ranking_distinguishes_many_instruments_from_a_guitar_strum():
    score = dict(chords=[(2,4,60,80),(2.12,4,64,71),(2.25,4,67,75)],drums=[(2,"kick",115)],
                 bass=[(2,2,36,97,None)],melody=[(2,3,72,88)],counter=[])
    assert producer._crowding(score,64) == 0
    assert producer._crowding(dict(score, counter=[(2,2,75,90)]),64) > 0


@pytest.mark.parametrize("scene", sorted(set(ambience.SCENES)-{"auto","off"}))
def test_scene_recall_level_and_automatic_space(scene, tmp_path):
    sections=[["Intro",2,.32,["chords"]],["Hook",2,1.,["melody"]],["Outro",2,.4,[]]]
    p = E.make_plan(style="country", bpm=120, seed=108, custom_sections=sections, environment=scene)
    path = tmp_path/"song.sibbeat.json"
    E.save_plan_json(p,path)
    def sound(q):
        return mixing.transition_track(q,E.sections(q),.125,12*22050,22050)
    y = sound(p)
    assert y.shape == (12*22050,2) and y.dtype == np.float32 and np.isfinite(y).all()
    assert np.max(abs(y)) < .065 and np.std(y[:,0]-y[:,1]) > .0003
    assert np.std(y[22050:3*22050]) > 1.4*np.std(y[5*22050:7*22050]) > 0
    assert not y[8*22050:].any()
    np.testing.assert_array_equal(y, sound(E.load_plan_json(path)))
    np.testing.assert_allclose(y*.5,sound(ambience.change(p,level="low")),atol=1.e-7)
    assert sound(ambience.change(p,scene="off")) is None
    changed = ambience.change(p,shuffle=True)
    assert np.std(y-sound(changed)) > .0004
    assert E.arrange(p) == E.arrange(changed)
    assert E.reroll(p,"bass")["ambience"] == p["ambience"]


def test_lofi_keeps_tape_color_without_automatic_surface_noise(tmp_path):
    from sib_studio.core.beatgen import workstation
    p = workstation.compose(False, idea="lo-fi piano with vinyl", style="lofi", length="loop", seed=310)[0]
    assert p["lofi"] and p["ambience"]["scene"] == "off"
    assert "vinyl" in workstation.catalog()["createScenes"]

    def track(plan, sr=24000):
        return mixing.transition_track(plan, E.sections(plan), 15 / plan["bpm"], sr*4, sr)

    assert track(p) is None
    q = ambience.change(p, "vinyl")
    assert E.arrange(q) == E.arrange(p)
    surface = track(q)
    assert 0 < abs(surface).max() < .025
    # Same dust pattern and level when switching from preview to master.
    master = track(q, 44100)
    assert master.std() == pytest.approx(surface.std(), rel=.01)
    assert np.corrcoef(master[::147, 0], surface[::80, 0])[0, 1] > .99
    assert track(ambience.change(q, "off")) is None
    path = tmp_path/"vinyl.sibbeat.json"
    E.save_plan_json(q, path)
    np.testing.assert_array_equal(track(E.load_plan_json(path)), surface)
    assert not E.voices.vocal_parts(q)


def test_pre_switch_lofi_preserves_existing_surface_until_scene_edit(tmp_path):
    p = E.make_plan(style="lofi", length="loop", seed=19, environment="off")
    p["ambience"].pop("surface_control")
    path = tmp_path/"record.sibbeat.json"
    E.save_plan_json(p, path)
    old = E.load_plan_json(path)
    sections = E.sections(old)

    def sound(plan):
        return mixing.transition_track(plan, sections, 15 / plan["bpm"], 48000, 24000)

    before = sound(old)
    assert np.max(abs(before)) > .04
    np.testing.assert_array_equal(before, sound(ambience.change(old, level="low")))
    np.testing.assert_array_equal(before, sound(ambience.change(old, shuffle=True)))
    assert sound(ambience.change(old, scene="off")) is None
    assert np.max(abs(sound(ambience.change(old, scene="vinyl")))) < .025
    np.testing.assert_array_equal(before, sound(old))


def test_scene_prompt_overrides_auto_but_respects_explicit_selection():
    p = E.make_plan("rainy dark trap",seed=21)
    assert p["ambience"]["scene"]=="rain"
    assert E.make_plan("rainy dark trap",seed=21,environment="off")["ambience"]["scene"]=="off"
    assert E.make_plan("trap",length="loop",seed=15)["ambience"]["scene"]=="off"
    assert E.make_plan("atmospheric country",seed=13)["ambience"]["scene"] in ("wind","night","fire")


def test_producer_honors_density_before_ranking_and_keeps_it_on_reroll():
    for mode in balance.DENSITY:
        plan = E.make_plan(style="trap", seed=911, density=mode)
        assert plan["density"] == E.reroll(plan, "drums")["density"] == mode
    takes = producer.shortlist(style="trap", seed=47, density="open", environment="city")
    assert all(t["density"] == "open" and t["ambience"]["scene"] == "city" for t in takes)


def test_jersey_turn_replaces_pickup_and_preserves_three_kick_figure():
    p = E.make_plan(style="jersey", length="loop", seed=14)
    bar = Bar("Loop",0,3,4,False,False,1.,16)
    original = [(t,"kick",96) for t in (0,4,8,11,14)]
    pattern = E.rhythm._kicks(p,bar,original,False)
    assert pattern == [0,4,8,12,13.3333,14.6667]
    assert 11 in E.rhythm._kicks(dict(p,density="original"),bar,original,False)
    played = E.arrange(E.set_rhythm(p,"bass","lock"))[0]
    assert [t for t,*_ in played["bass"]] == [t for t,v,_ in played["drums"] if v=="kick"]


def test_muted_hook_has_no_drum_transition_or_hidden_impact():
    p = E.make_plan(style="trap",bpm=120,seed=8,environment="off",sounds={"drums":"kit:sib"},
                    custom_sections=[["Intro",1,.32,["melody"]],["Hook",1,1.,["bass"]]])
    def sound():
        return mixing.transition_track(p,E.sections(p),.125,4*16000,16000)
    assert not sound().any()
    p["custom_sections"][1][-1].append("drums")
    fx = sound()
    assert fx[:32000].any() and not fx[32000:].any()
