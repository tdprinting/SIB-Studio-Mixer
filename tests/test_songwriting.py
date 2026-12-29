"""The written song must change musically, not just in velocity or labels."""
import json
from copy import deepcopy
from itertools import pairwise

import pytest
from sib_studio.core.beatgen import engine as E, drums, producer, theory


def sections(p, part):
    score, _ = E.arrange(p)
    start = 0
    for name, count, _, enabled in E.sections(p):
        end = start + count*16
        notes = [(round(t-start,4), *args) for t,*args in score[part] if start <= t < end]
        yield name, notes
        start = end


@pytest.mark.parametrize("style", list(drums.STYLES))
def test_full_song_voice_leading_and_development(style):
    p = producer.shortlist(idea="full song with piano", style=style, seed=317)[0]
    snapshot = deepcopy(p)
    ev, bars = E.arrange(p)
    assert p == snapshot
    assert p["length"] == "auto_song" and bars == sum(n for _,n,_,_ in E.sections(p))
    assert E.arrange(E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p))))) == (ev,bars)
    keys = set(theory.scale_notes(p["root"], p["scale"]))
    for part in E.PARTS[1:]:
        for s,d,m,v,*_ in ev[part]:
            assert 0 <= s < s+d <= bars*16+.0001 and m%12 in keys and 0 < v <= 127
    for a,b in pairwise(ev["melody"]):
        assert a[0]+a[1] <= b[0]+.001
    replies = ev["counter"]
    if E.songcraft.active(p, "hook_harmony"):
        # Deliberate harmony belongs to the last return. The ordinary
        # responses must still occupy real rests, including in that hook.
        dry = E.arrange(E.songcraft.change(p, "hook_harmony", False))[0]
        assert E.score_changes(dry, ev) <= {"counter"}
        replies = dry["counter"]
        assert all(n in ev["counter"] for n in replies)
        first = sum(n for _,n,*_ in E.sections(p))
        for label,n,*_ in reversed(E.sections(p)):
            first -= n
            if label == "Hook":
                break
        for s,d,m,v in ev["counter"]:
            if (s,d,m,v) not in replies:
                assert first*16 <= s < (first+n)*16
                assert any(t < s < t+ln and abs(k-m) in (3,4,8,9,15,16)
                           for t,ln,k,_ in ev["melody"])
    for s,d,*_ in replies:
        assert not any(s < t+ln-.001 and t < s+d-.001 for t,ln,*_ in ev["melody"])
    hooks = [ns for name,ns in sections(p,"melody") if name=="Hook"]
    assert len(hooks)==3
    assert all([n for n in h if n[0]<16] == [n for n in p["melody"] if n[0]<16] for h in hooks)
    assert len({tuple((s,m) for s,d,m,v in h) for h in hooks})==3
    for part in ("drums", "chords", "bass"):
        verses = [ns for name,ns in sections(p,part) if name=="Verse"]
        assert len(verses)==2
        assert [(a[0],a[1 if part=="drums" else 2]) for a in verses[0]] != [
            (a[0],a[1 if part=="drums" else 2]) for a in verses[1]]
    start = 0
    for role, size, en, parts in E.sections(p):
        end = start+size*16
        if "drums" in parts:
            kicks = {s for s,v,_ in ev["drums"] if v=="kick" and start<=s<end}
            assert {s for s,*_ in ev["bass"] if start<=s<end} <= kicks
        if role == "Bridge":
            assert any(start<=s<end for s,*_ in ev["counter"])
        start=end
    assert ev["melody"][-1][2] % 12 == p["root"]


@pytest.mark.parametrize("form", ["song","verse_first","bridge_switch","short","auto_song"])
def test_build_song_keeps_first_call_and_full_midi(tmp_path,form):
    base = producer.shortlist(idea="soulful R&B",seed=45)[1]
    p = producer.expand(base,form)
    assert base["length"]=="loop" and p["sounds"]==base["sounds"]
    hook = next(ns for name,ns in sections(p,"melody") if name=="Hook")
    assert [n for n in hook if n[0]<64]==base["melody"]
    assert [(s%64,m) for s,_,m,v in hook if s>=64] != [(s,m) for s,_,m,v in base["melody"]]
    path=tmp_path/"song.mid"
    E.write_midi(p,path)
    data=path.read_bytes()
    for _,label in E.section_markers(p):
        assert b"\xff\x06"+bytes([len(label)])+label.encode() in data


def test_second_half_of_eight_bars_and_legacy_recall():
    p = E.make_plan("8 bar loop",seed=7)
    assert p["length"]=="loop8"
    song,bars = E.arrange(p)
    assert bars == 8 and song["melody"]==p["melody"]
    legacy = dict(p)
    del legacy["writing"]
    ns=E.arrange(legacy)[0]["melody"]
    assert [(s-64,m) for s,_,m,v in ns if s>=64]==[(s,m) for s,_,m,v in ns if s<64]


def test_editing_and_beat_spacing():
    p=E.make_plan("full song in F# minor", style="drill",seed=43,progression=[0,2,4,5])
    p=E.update_chord_bar(p,1,degree=3)
    assert p["fixed_harmony"]
    for s,d,m,v in p["melody"]:
        if s%4==0:
            assert m%12 in {n%12 for t,_,n,_ in p["chords"] if t//16==s//16}
    custom=dict(p,custom_sections=[["Verse",4,.7,["chords"]],["Hook",4,1.,["drums","bass"]]])
    ev,bars=E.arrange(custom)
    assert bars==8 and not ev["melody"] and not ev["counter"]
    assert ev["chords"] and max(t+d for t,d,*_ in ev["chords"])<=62
    assert min(t for t,*_ in ev["drums"])>=64
    assert E.make_plan("full song",length="loop",seed=1)["length"]=="loop"
    assert E.suggested_length("full song verse-first")=="verse_first"
    assert E.suggested_length("trap with piano")=="loop"


def test_inversions_do_not_jump_up_an_octave_on_high_roots():
    for root in range(12):
        prev = None
        for degree in (0,5,6,4,1,3,0):
            raw = theory.voice_chord(root, "minor", degree, "rnb")
            keys = theory.voice_lead(prev, raw)
            assert len(set(keys)) == 4 and min(keys)>=45 and max(keys)<=81
            if prev:
                assert abs(sum(keys)-sum(prev))/4 <= 6
            prev = keys
