"""The pocket belongs to the song. Respect manual timing and solo space."""
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, pocket_mix


def beat(**kwargs):
    options = dict(style="trap", idea="hard trap instrumental", length="auto_song",
                   beat_vocals=False, flow="push", seed=7733, environment="off", bpm=144,
                   sounds={"bass":"synth:808","chords":"live:c5grand","melody":"live:bridgegtr"})
    return E.make_plan(**{**options, **kwargs})


def phrase(p, first=None, second=None, hand=True):
    notes = [(0., 14., 34, 100, first), (16., 14., 34, 100, second)]
    hits = [(0., "kick", 100), (16., "kick", 100)]
    if hand:
        hits.extend([(8., "snare", 90), (24., "snare", 90)])
    chart = [(SimpleNamespace(i=i,role="Verse",visit=0),None,{"drums","bass"}) for i in range(2)]
    pocket_mix.releases(p,notes,hits,chart)
    return notes


def test_gate_moves_only_the_release_and_is_owned_by_the_chart():
    p = beat()
    assert pocket_mix.enabled(p) and p["rhythm"]["sub"]
    notes = phrase(p)
    assert min(n[1] for n in notes) < 12
    assert [n[:1]+n[2:] for n in notes] == [(0.,34,100,None), (16.,34,100,None)]
    assert phrase(dict(p,seed=108)) == notes
    assert phrase(dict(p,sounds=dict(p["sounds"],bass="live:bass"))) == notes
    assert [n[1] for n in phrase(p,first=39)] == [14.,14.]
    for idea in ("legato sub bass", "long 808s", "808s that sustain", "808 slides", "no 808 slides"):
        assert [n[1] for n in phrase(dict(p,idea=idea))] == [14.,14.]
    for edits in ({"edited_parts":["bass"]}, {"edited_parts":["drums"]}, {"reference":{"bpm":144}},
                  {"sketch":{"follow":1}}, {"density":"original"}, {"rhythm":dict(p["rhythm"],bass="lock")}):
        assert [n[1] for n in phrase(dict(p,**edits))] == [14.,14.]


@pytest.mark.parametrize("sr",[16000,24000,44100])
def test_dynamic_body_trim_releases_in_a_break_without_clicks(sr):
    p = beat()
    size = round(sr*16*15/p["bpm"])
    left = .14*np.sin(2*np.pi*325*np.arange(3*size)/sr)
    source = np.column_stack((left,left)).astype(np.float32)
    score = dict(chords=[(i*16,14.,60,90) for i in range(3)],
                 drums=[(16,"kick",100)], bass=[(16,10,35,90,None)])
    x = source.copy()
    pocket_mix.shape(x,sr,p,"chords",score)
    assert np.isfinite(x).all() and np.max(np.abs(np.diff(x[:,0]))) < .025
    np.testing.assert_array_equal(x[:size-2*sr//100],source[:size-2*sr//100])
    np.testing.assert_array_equal(x[2*size+sr//50:],source[2*size+sr//50:])
    middle = slice(size*3//2, size*7//4)
    assert .29 < np.linalg.norm(x[middle])/np.linalg.norm(source[middle]) < .8
    for plan in (dict(p,edited_parts=["chords"]),dict(p,design={}),dict(p,density="original")):
        bypass = source.copy()
        pocket_mix.shape(bypass,sr,plan,"chords",score)
        np.testing.assert_array_equal(bypass,source)


def test_reused_stems_follow_the_bed_and_respect_the_edit_flag():
    p = beat()
    score = E.arrange(p)[0]
    cache = {k:object() for k in E.PARTS}
    assert {"melody","chords"} <= E.reusable_units(p,p,score,score,(),cache).keys()
    for part in ("drums","bass"):
        after = deepcopy(score)
        after[part] = []
        reuse = E.reusable_units(p,p,score,after,(),cache)
        assert not {"melody","chords"}.intersection(reuse)
    for part in ("melody","chords"):
        q = dict(p,edited_parts=[part])
        assert part not in E.reusable_units(p,q,score,score,(),cache)


def test_new_presets_are_real_instrument_combinations_across_multiple_seeds():
    expected = {"Cold iron": ("nightwire", "chimes", "c5grand"),
                "Platform nine": ("dustcut", "bridgegtr", "wurli"),
                "Open windows": ("flashpop", "c5grand", "bridgegtr"),
                "Palm shadows": ("dustcut", "pianet", "bridgegtr"),
                "Ink water": ("nightwire", "handpan", "c5grand")}
    rows = {r["name"].split(" · ")[-1]:r for r in E.BEAT_PRESETS}
    for name, (kit, lead, chords) in expected.items():
        row = rows[name]
        for seed in (12, 433, 7111):
            opts = {k:row[k] for k in ("idea","style","mood","bpm","flow","chord_rhythm") if k in row}
            p = E.make_plan(**opts,seed=seed,beat_vocals=False,environment="off")
            assert p["sounds"]["drums"] == "kit:"+kit
            assert p["sounds"]["melody"] == "live:"+lead
            assert p["sounds"]["chords"] == "live:"+chords
            assert p["length"] == "auto_song" and not E.voices.active(p)
            assert all(E.S.available(s) for s in p["sounds"].values())
