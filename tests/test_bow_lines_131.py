"""Small runs use a connected bow while repeated keys stay detached."""
import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, recorded_tone, session, sounds


def lead(**opts):
    args=dict(style="trap", seed=325105661, bpm=138, root=5, scale="minor", flow="late",
              beat_vocals=False, environment="off", length="auto_song", sounds={"melody":"live:strings"})
    return E.make_plan(**{**args, **opts})


def test_a_human_bow_is_saved_only_for_new_automatic_lines():
    p = lead(idea="dark strings and low piano chords")
    assert recorded_tone.alignment(p, "melody") == 3
    old = dict(p, design={k:v for k,v in p["design"].items() if k != "bow_lines"})
    assert recorded_tone.alignment(old, "melody") == 1
    assert E.performance_changes(old, p) == {"melody"}
    assert E.arrange(old) == E.arrange(p)
    assert recorded_tone.alignment(dict(p, edited_parts=["melody"]), "melody") == 0
    assert recorded_tone.alignment(dict(p, humanize=0), "melody") != 3
    assert recorded_tone.alignment(p, "chords", "live:strings") != 3
    assert recorded_tone.alignment(E.deserialize_plan(E.serializable_plan(p)), "melody") == 3
    for prompt in ("short strings", "staccato violins", "spiccato strings"):
        assert recorded_tone.alignment(lead(idea=prompt), "melody") != 3


@pytest.mark.parametrize("at,key,v,d,linked", [
    (.23,67,73,.204,True), (.23,68,73,.204,False), (.23,71,73,.21,True),
    (.69,67,73,.2,False), (.23,60,73,.19,False), (.23,69,107,.2,False),
    (.01,69,73,.2,False), (.23,67,73,.09,False)])
def test_lift_on_a_leap_rest_attack_ornament_or_restrike(at,key,v,d,linked):
    events=[(0.,68,85,.2,None),(at,key,v,d,None)]
    group, bow=recorded_tone.bow_stroke(events,1,"strings_short",session._players())
    assert bow == linked
    assert group == ("strings_soft" if linked else "strings_short")
    # Missing layers in an older bank use the available articulation.
    assert recorded_tone.bow_stroke(events,1,"strings_short",{})[0]=="strings_short"


@pytest.mark.parametrize("sr", [16000,24000,44100])
def test_audition_counts_previous_bows_without_mistaking_a_rest_for_a_slur(sr):
    # An eighth-note lead-in ends before the crop. Compare the second
    # attack, including the selected round robin, without the old tail.
    step=.125
    earlier=[(1.,1.6,68,85)]
    current=[(3.,1.54,67,66),(5.,1.5,68,73),(8.,1.23,72,76)]
    def render(notes, **kwargs):
        return sounds.render_notes("live:strings",notes,step,2.,sr,expressive=True,natural=True,
                                   align=3,**kwargs)
    muted=render(earlier+current,skip={0})
    crop=render([(t-3,*rest) for t,*rest in current],history=earlier,offset=3)
    i=round(3*step*sr)
    np.testing.assert_allclose(crop[:sr],muted[i:i+sr],atol=2.e-6)
    detached=render([(t-3,*rest) for t,*rest in current],history=[(0.,.4,68,85)],offset=3)
    assert np.std(crop[:sr//5])>.002
    assert np.std(crop[:sr//5]-detached[:sr//5])>.001
    np.testing.assert_array_equal(muted,render(earlier+current,skip={0}))
