"""Check the rap rhythm section before and after applying playback swing."""
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import drums, rap_drums as R
from sib_studio.core.beatgen.arrangement import Bar


LANES = (("bay", 1), ("soul", 1), ("bars", 1), ("orbit", 1), ("orbit", 2))


def _plan(lane, version, seed):
    return dict(energy=1., humanize=.4, bpm=135, swing=.45, glide=.6,
                root=0, scale="minor", loop_bars=4, progression=[0,3,4,5],
                sounds=dict(chords="live:nylon"), rap=dict(lane=lane, version=version, seed=seed),
                rhythm=dict(groove_version=2, fills="auto", seed=seed, bass="auto", sub=True))


def _play(p, role, i, visit=0, cut=16):
    bar = Bar(role, visit, i, 8, role=="Hook" and visit==1, role=="Verse", 1., cut)
    return R.play(p, bar, [(0,12,36,100,None)], 0, 3, True, True,
                  "Hook" if role=="Verse" else "Verse")


@pytest.mark.parametrize("lane,version", LANES)
def test_two_bar_call_recurs_with_bass_and_seed_variation(lane, version):
    patterns = set()
    for seed in range(24):
        p = _plan(lane, version, seed)
        call = R.kick_call(lane, seed, version==2)
        for role in ("Hook", "Verse"):
            for visit in (0, 1):
                pair = []
                for i in (0, 2):
                    kit, bass = _play(p, role, i, visit)
                    kicks = tuple(t for t,v,_ in kit if v=="kick")
                    if not (role=="Verse" and visit and lane=="orbit" and version==1):
                        assert kicks[:2] == call[:2]
                    assert all(t in kicks for t,*_ in bass)
                    pair.append((kicks, tuple(t for t,*_ in bass)))
                assert pair[0] == pair[1]
        patterns.add(tuple(t+16*i for i in (0,1) for t,v,_ in _play(p,"Hook",i)[0] if v=="kick"))
    assert len(patterns) >= 12


@pytest.mark.parametrize("lane,version", LANES)
def test_downbeats_backbeat_and_fills_survive_section_changes(lane, version):
    p = _plan(lane, version, 23)
    swing = drums.swing_for(p)
    for fills in ("off", "less", "auto", "more"):
        p["rhythm"]["fills"] = fills
        for role,visit in (("Verse",0), ("Pre-Hook",0), ("Hook",0), ("Bridge",0), ("Verse",1)):
            for i in range(8):
                kit,bass = _play(p, role, i, visit)
                hits = drums.swing_hits(kit, swing)
                assert (0, "kick") in [(s,v) for s,v,_ in hits]
                assert bass[0][0] == 0
                hats = sorted(t for t,v,_ in hits if v in ("hat", "openhat"))
                # The first Bars verse leaves half a bar clear for a pickup.
                stop = 8 if lane=="bars" and role=="Verse" and not visit and i==3 else 16
                assert set(range(0, stop, 4)) <= set(hats)
                assert all(b-a > .45 for a,b in pairwise(hats))
                assert max(t for t,*_ in hits) < stop
                switch = lane=="orbit" and version==1 and role=="Verse" and visit and i<4
                accents = (8,) if lane in ("bars","orbit") and not switch else (4,12)
                assert {t for t in accents if t<stop} <= {
                    round(t) for t,v,w in hits if v in ("snare", "clap") and w>=70}


def test_user_gap_and_old_rhythm_are_preserved():
    p = _plan("bars", 1, 23)
    p["rhythm"]["fills"] = "more"
    kit, bass = _play(p, "Verse", 7, visit=1, cut=6)
    sw = drums.swing_for(p)
    assert max(t for t,*_ in drums.swing_hits(kit, sw)) < 6
    assert all(drums.apply_swing(t, sw)+d <= 6 for t,d,*_ in bass)
    assert _play(p, "Verse", 7, visit=1, cut=0) == ([], [])
    old = _plan("bay", 1, 23)
    del old["rhythm"]["groove_version"]
    verse = _play(old, "Verse", 0, visit=1)
    assert [t for t,v,_ in verse[0] if v=="kick"] == [6,11]
    old["rhythm"]["groove_version"] = 1
    assert _play(old, "Verse", 0, visit=1) == verse
