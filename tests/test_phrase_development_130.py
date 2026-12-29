"""Listening regressions for rendered 1.30 presets, checked at the shared score."""
from copy import deepcopy
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    engine as E, phrase_development as phrases, pocket_mix, producer, workstation as W,
)


def cue(index):
    p = dict(W.PRESET_DEFAULTS, **E.BEAT_PRESETS[-5+index])
    values = dict(seed=3200+index, beat_vocals=False, environment="off", length="auto_song")
    for k in ("idea","style","mood","emotion","arc","flow","progression","chord_rhythm","bpm"):
        if p.get(k):
            values[k] = p[k]
    for k in ("humanize","glide","swing","drive","energy"):
        if p[k] >= 0 and not (k == "energy" and p[k] == 100):
            values["bass_drive" if k == "drive" else k] = p[k]/100
    return E.make_plan(**values)


def old(p):
    q = deepcopy(p)
    del q["design"]["phrase_development"]
    return q


def spans(p, role):
    start = 0
    for name, bars, *_ in E.sections(p):
        if name == role:
            yield start,start+bars*16
        start += bars*16


def section(score, key, span):
    first, last = span
    return [(round(t-first,4), *tail) for t,*tail in score[key] if first<=t<last]


@pytest.mark.parametrize("index", range(5))
def test_no_drifts_and_expressive_score_roundtrips(index):
    p = cue(index)
    frozen=deepcopy(p)
    ev, bars=E.arrange(p)
    assert p==frozen
    assert E.arrange(E.deserialize_plan(json.loads(json.dumps(p)))) == (ev,bars)
    assert all(0 <= t < bars*16 and d > 0 and 1 <= v <= 127
               for key in ("melody","counter","chords","bass") for t,d,m,v,*_ in ev[key])
    assert all(t <= u for (t,*_), (u,*_) in zip(ev["melody"],ev["melody"][1:]))
    # The preview used to choose a winner must hear exactly the finished hook.
    a=producer._preview(p,ranking=True)
    b=producer._preview(p)
    assert a==b and producer._features(p,preview=a)==producer._features(p,preview=b)
    first=next(spans(p,"Hook"))
    before=E.arrange(old(p))[0]
    assert section(ev,"melody",(first[0],first[0]+32))==section(before,"melody",(first[0],first[0]+32))


def test_cold_iron_keeps_its_call_and_the_keys_support_the_first_verse():
    p=cue(0)
    now=E.arrange(p)[0]
    before=E.arrange(old(p))[0]
    verse=next(spans(p,"Verse"))
    def counts(events):
        return {int(n[0]//16) for n in section(events,"chords",verse)}
    assert len(counts(now)) > len(counts(before))
    assert any(section(now,"melody",span)!=section(before,"melody",span) for span in list(spans(p,"Hook"))[1:])
    assert now["drums"]==before["drums"] and now["bass"]==before["bass"]


def test_bay_bass_sustains_some_notes_and_keeps_the_kick_grid():
    p=cue(3)
    v=next(spans(p,"Verse"))
    now, before=[E.arrange(q)[0] for q in (p, old(p))]
    a,b=[section(score,"bass",v) for score in (now,before)]
    assert [n[0] for n in a] == [n[0] for n in b]
    assert sum(d for _,d,*_ in a)>sum(d for _,d,*_ in b)+4
    assert all(t+d<u for (t,d,*_), (u,*_) in zip(a,a[1:]))
    assert now["drums"]==before["drums"]


def test_bay_rhythm_guitar_connects_the_last_bar_and_releases_before_the_hook():
    p=cue(3)
    start,end=next(spans(p,"Verse"))
    now=E.arrange(p)[0]
    closing=section(now,"chords",(end-16,end))
    assert closing and all(0<t and t+d<16 for t,d,*_ in closing)
    muted=E.arrange(dict(p,idea=p["idea"]+", stop time"))[0]
    assert not section(muted,"chords",(end-16,end))


def test_auto_pop_breaks_no_longer_mute_the_band_before_every_hook():
    p=cue(2)
    assert p["transitions"]["hook_drop_beats"] == 0.
    p=E.make_plan("pop",style="pop",length="auto_song",seed=3202,
                  transitions={"hook_drop_beats":1.})
    assert p["transitions"]["hook_drop_beats"] == 1.


def test_bass_pick_sits_behind_the_voice_without_moving_the_manual_fader():
    p=cue(3)
    assert p["sounds"]["bass"]=="live:pickbass"
    t=np.arange(24000)/24000
    x=np.column_stack((np.sin(2*np.pi*64*t),np.sin(2*np.pi*3400*t))).astype(np.float32)
    y=x.copy()
    pocket_mix._tone(y,24000,p,"bass")
    low, high=np.std(y,axis=0)/np.std(x,axis=0)
    assert .77 < low < .87 and .54 < high < low-.1
    for q in (old(p),dict(p,edited_parts=["bass"])):
        y=x.copy()
        pocket_mix._tone(y,24000,q,"bass")
        np.testing.assert_equal(y,x)


def test_soul_break_returns_as_a_paired_accent_and_explicit_bass_break_wins():
    p=cue(1)
    v=next(spans(p,"Verse"))
    a=E.arrange(p)[0]
    b=E.arrange(dict(p,idea=p["idea"]+", bass break"))[0]
    low=section(a,"bass",v)
    assert len([t for t,*_ in low if 96<=t<112])==1
    assert not [t for t,*_ in low if 80<=t<96]
    assert {t for t,*_ in low} <= {t for t,k,_ in section(a,"drums",v) if k=="kick"}
    assert not [t for t,*_ in section(b,"bass",v) if 64<=t<128]


def test_ranking_values_a_return_and_an_answer_and_leaves_space_mode_alone():
    p=cue(0)
    line=[(0,4,65,77),(6,4,62,72),(16,5,65,78),(22,4,67,72)]
    repeat=[(t+i,*tail) for i in (0,32,64,96) for t,*tail in line]
    variation=repeat[:-1]+[(120,6,65,71)]
    def rate(x,notes):
        return phrases.contrast(x,{"melody":notes},128)
    assert rate(p,variation) > rate(p,repeat)+.5
    for q in (old(p),dict(p,take="Space"),dict(p,edited_parts=["melody"]),dict(p,reference={"key":2})):
        assert rate(q,repeat)==0


def test_tubular_bell_tamed_after_calibration_and_does_not_rewrite_old_mixes():
    p=cue(0)
    n=200000
    phase=2*np.pi*np.arange(n)/24000
    dry=np.repeat(np.sin(phase*4100).astype(np.float32)[:,None],2,axis=1)
    y=dry.copy()
    pocket_mix._tone(y,24000,p,"melody")
    assert .42 < np.std(y)/np.std(dry) < .7
    assert np.allclose(y[:,0],y[:,1])
    assert abs(y[131072]-y[131066]).max() < .12
    untouched=dry.copy()
    pocket_mix._tone(untouched,24000,old(p),"melody")
    assert np.array_equal(untouched,dry)


def test_pulse_audit_hears_cross_sticks_and_still_catches_a_lost_beat():
    from tools.audit_beat_generation import check_pulse
    plan = cue(4)
    score, _ = E.arrange(plan)
    assert "half-time bars" in check_pulse(plan, score)
    start, *_ = next(spans(plan, "Hook"))
    # In the second bar the first foot and bass both wait until step 6.
    t = start + 16
    hits = [s for s, voice, _ in score["drums"] if voice == "kick" and t <= s < t+16]
    assert min(hits) == t+6
    lost = dict(score, bass=[n for n in score["bass"] if n[0] != t+6])
    with pytest.raises(ValueError, match="missing the pulse"):
        check_pulse(plan, lost)
    accent = next(n for n in score["drums"] if n[1] == "rim" and n[2] >= 65)
    for part in ([n for n in score["drums"] if n != accent], [*score["drums"], accent]):
        with pytest.raises(ValueError, match="backbeats"):
            check_pulse(plan, dict(score, drums=part))
