"""Check the music a performer hears, including changes at section boundaries."""
from itertools import pairwise
import numpy as np
import pytest
from sib_studio.core.beatgen import engine as E


@pytest.mark.parametrize("idea,style,players", [
    ("Country, harmonica, acoustic guitar and fiddle","country",("harmonica","guitar","solo")),
    ("train beat country, strumstick and nylon guitar","country",("stickgtr","nylon")),
    ("rap, open trumpet and jazz guitar","boombap",("brass","jazzgtr")),
    ("trap, nylon guitar and French horn","trap",("nylon","horn")),
    ("R&B, jazz guitar and FM piano","rnb",("jazzgtr","fmkeys")),
])
def test_prompt_and_editor(idea, style, players):
    p = E.make_plan(idea, length="loop", seed=23)
    assert p["style"]==style
    assert all(p["sounds"][k]=="live:"+n for k,n in zip(("melody","chords","counter"), players))
    score,_=E.arrange(p)
    assert score["chords"] == E.pattern_for_editing(p)["chords"]
    custom = dict(p, edited_parts=["chords"], chords=[(3,2,61,90)])
    assert E.arrange(custom)[0]["chords"] == custom["chords"]
    q=E.make_plan(idea, length="loop", seed=23,chord_rhythm="broken")
    assert not q["playing"]["comp"]
    # The score clips a held note to the bar line, even on an explicit
    # broken rhythm. Keep its original pitch, attack and velocity.
    expected = [(s,min(d,16-s%16),m,v) for s,d,m,v in q["chords"]]
    np.testing.assert_allclose(E.arrange(q)[0]["chords"], expected, rtol=0, atol=.00005)
    assert E.reroll(p,"melody")["playing"]==p["playing"]


def test_two_country_grooves_and_walk_into_next_chord():
    for train in (False,True):
        p=E.make_plan("country "+("train beat" if train else "back porch"),seed=4,
                      root=7,scale="major",length="loop",progression=[0,3,0,4])
        assert p["playing"]["train"] is train
        ev,_=E.arrange(p)
        assert [t for t,v,_ in ev["drums"] if v=="kick" and t<16][:2]==([0,4] if train else [0,8])
        assert {t:m%12 for t,d,m,*_ in ev["bass"] if t<13}=={0:7,8:2}
        assert sum(4<=t<5 for t,*_ in ev["chords"])>=3
        assert sum(0<=t<1 for t,*_ in ev["chords"])==1
        assert sum(v=="snare" and t<16 for t,v,w in ev["drums"])>=(10 if train else 2)
        assert not any(v in ("ltom","htom") for t,v,w in E.arrange(E.set_rhythm(p,"fills","off"))[0]["drums"])


def test_different_meter_subdivisions_and_chord_tails():
    def get(style):
        p = E.make_plan(style=style,seed=23,length="loop",swing=.24)
        return E.arrange(p)[0]
    rap, soul, trap = map(get, ("boombap","rnb","trap"))
    assert any(v=="hat" and t%2>.05 and t%2<.3 for t,v,_ in rap["drums"])
    assert max(d for t,d,*_ in rap["chords"])<3
    assert max(d for t,d,*_ in soul["chords"])>12
    hats=[t for t,v,_ in trap["drums"] if v=="hat"]
    assert any(abs(b-a-2/3)<.001 for a,b in pairwise(hats))
    assert E.make_plan("fast trap rap",seed=7)["style"]=="trap"
    assert E.make_plan("fast Joyner Lucas rap",seed=7)["direction"]=="pressure"
    assert "playing" not in E.make_plan("R&B",reference={"bpm":79},seed=7)
