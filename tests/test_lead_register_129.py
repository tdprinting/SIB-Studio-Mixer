"""Played intervals, sampled attacks and ownership of high instrumental parts."""
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import (arrangement, compare, drums, engine as E, guitar, performance,
                                     recorded_tone, registers, session, songcraft, theory)


def take(text, name, seed):
    i = seed-7110
    return E.make_plan(text, seed=seed, root=i % 12, length="auto_song", flow="auto",
                       sounds={"melody":"live:"+name},
                       scale=("major","minor","harmonic minor","dorian","phrygian","minor")[i//2%6],
                       density=("balanced","open","full","balanced")[i//4%4],
                       swing=(.45,.04,.15,0.)[i%4], humanize=(0.,.45,.94,.17)[i//3%4])


def without(p, *keys):
    return dict(p, design={k:v for k,v in p["design"].items() if k not in keys})


@pytest.mark.parametrize("name,text,seed", [
    ("glass", "psychedelic trap beat with glass, strings and 808", 7120),
    ("glass", "atmospheric rap beat with stuttering hats, deep 808, singing glass, cello and a flute", 7153),
    ("glass", "moody R&B with an 8 bar pre-hook and electric bass", 7120),
    ("ocarina", "R&B beat with ocarina melody and chopped vocals", 7147),
    ("ocarina", "R&B beat with ocarina melody and chopped vocals", 7128),
])
def test_high_players_connect_the_figure_at_the_original_attacks(name, text, seed, tmp_path):
    p = take(text, name, seed)
    assert p["design"]["lead_register"] == p["design"]["theme_register"] == 1
    # Compare the original phrases. Other writers can add notes between
    # them when they hear a different octave in the opening hook.
    for option in ("hook_harmony","verse_theme","bridge_theme","pre_hook_theme","outro_theme"):
        if songcraft.active(p, option):
            p = songcraft.change(p, option, False)
    old = without(p, "lead_register", "theme_register")
    snapshot = deepcopy(p)
    (a, size), (b, count) = E.arrange(old), E.arrange(p)
    assert p == snapshot and size == count and E.song_chords(p) == E.song_chords(old)
    assert E.score_changes(a,b) <= {"chords","melody"} and b["melody"] != a["melody"]
    assert getattr(a["chords"], "fingers", {}) == getattr(b["chords"], "fingers", {})
    def written(line):
        return [(t,d,m%12,v) for t,d,m,v in line]
    assert written(a["melody"]) == written(b["melody"])
    lo,hi = registers.lead_bounds(p["sounds"]["melody"])
    assert any(m < lo for t,d,m,v in a["melody"])
    assert all(lo <= m <= hi for t,d,m,v in b["melody"])
    played,sw,_ = performance.perform(p, "melody", b["melody"])
    for (t,d,m,*_), (u,_,k,*_) in pairwise(played):
        if (drums.apply_swing(u,sw)-drums.apply_swing(t,sw)-d)*15/p["bpm"] < .235:
            assert abs(k-m) <= 7
    up = E.arrange(theory.set_octaves(p, {"melody":1}))[0]["melody"]
    assert up == [(t,d,m+12,v) for t,d,m,v in b["melody"]]
    q = E.deserialize_plan(E.serializable_plan(p))
    assert E.arrange(q) == (b,count)
    for key,plan in (("old", old), ("new", p), ("recalled", q)):
        E.write_midi(plan, tmp_path/(key+".mid"))
    assert (tmp_path/"old.mid").read_bytes() != (tmp_path/"new.mid").read_bytes()
    assert (tmp_path/"new.mid").read_bytes() == (tmp_path/"recalled.mid").read_bytes()


def test_a_pickup_can_move_toward_a_hook_without_rewriting_it_or_a_solo():
    p = take("psychedelic trap instrumental", "glass", 7120)
    lead = guitar.Notes()
    lead.extend([(12.,3.7,68,72), (16.,6.,70,95), (24.,3.,75,84), (32.,4.,58,90), (48.,4.,60,89)])
    lead.solos.add(2)
    reply = guitar.Notes()
    reply.solos.add(3)
    original = {"melody":lead, "counter":reply}
    chart = [(arrangement.Bar(role,0,i,n,False,False,1.,16),set(),set())
             for role,n in (("Intro",1), ("Hook",3)) for i in range(n)]
    for change in (dict(edited_parts=["melody"]), dict(reference={"bpm":130}), dict(density="original"),
                   dict(sketch={"follow":True}), dict(instrument_clip={"enabled":True}),
                   dict(sounds=dict(p["sounds"],melody="live:banjo"))):
        score = deepcopy(original)
        registers.lead(dict(p, **change), score, chart)
        assert score == original
    score = deepcopy(original)
    registers.lead(p, score, chart)
    assert score["melody"] == lead
    score["melody"][0] = (12.,3.7,56,72)
    registers.lead(p, score, chart)
    assert score["melody"] == lead
    assert score["melody"].solos == {2} and score["counter"].solos == {3}
    owned = E.apply_note_edits(p, {"melody":[(0.,4.,54,90), (6.,2.,88,72)]})
    assert E.arrange(owned) == E.arrange(without(owned, "theme_register", "lead_register"))


@pytest.mark.parametrize("text,seed", [
    ("Travis Scott type beat", 6229),
    ("Travis Scott type beat", 6237),
    ("country music", 6233),
    ("country radio instrumental with a pedal steel guitar and a fiddle", 6261),
    ("country shuffle, harmonica melody, piano and upright bass", 6238),
    ("country trap instrumental", 6233),
])
def test_outro_crossings_are_connected_without_moving_the_verses(text, seed):
    i = seed-6220
    p = E.make_plan(text, seed=seed, length="auto_song", flow="auto", root=i%12,
                    scale=("major","minor","phrygian","dorian","harmonic minor","major")[i//2%6],
                    swing=(0.,.45,.14,.21)[i%4], humanize=(.89,0.,.2,1.)[i//3%4],
                    density=("balanced","full","open","balanced")[i//4%4])
    a,_ = E.arrange(without(p, "theme_register"))
    b,_ = E.arrange(p)
    roles = [k for k,n,*_ in E.sections(p) for _ in range(n)]
    for part in ("melody","chords"):
        def main(track):
            return [row for row in track if roles[int(row[0]//16)] not in ("Intro","Outro")]
        assert main(a[part]) == main(b[part])
    assert E.score_changes(a,b) <= {"melody","chords"}
    def jumps(line):
        played,sw,_ = performance.perform(p, "melody", line)
        end = [note for note,row in zip(played,line) if roles[int(row[0]//16)] == "Outro"]
        return [abs(k-m) for (t,d,m,*_), (u,_,k,*_) in pairwise(end)
                if (drums.apply_swing(u,sw)-drums.apply_swing(t,sw)-d)*15/p["bpm"] < .24]
    # The atmospheric line at 6229 and the cohesive 1.33 country pedal-steel
    # radio line at 6261 now arrive by step even without the register pass.
    if seed == 6229 or (text, seed) == (
        "country radio instrumental with a pedal steel guitar and a fiddle", 6261
    ):
        assert max(jumps(a["melody"])) <= 7
    else:
        assert max(jumps(a["melody"])) > 7
    assert max(jumps(b["melody"]), default=0) <= 7


@pytest.mark.parametrize("sr", [12000, 24000, 44100, 48000])
def test_even_soft_glass_attacks_and_high_ocarina_breath_speak_on_the_beat(sr):
    def inspect(name, key, mode):
        sound = session.play(name,[(0.,key,85,.67,None)],sr,sr,True,True,align=mode)
        assert np.isfinite(sound).all()
        if mode == 2:
            assert not np.any(sound[0])
        power = np.mean(sound.reshape(100,-1)**2,axis=1)
        return int(np.argmax(power > power[:55].max()*.25)), 10*np.log10(power[:10].mean())
    with session.read_banks():
        keys = (68,70,72,75,76,77,78,80,81,82,84,85,86,89)
        old = [inspect("glass", key, True) for key in keys]
        new = [inspect("glass", key, 2) for key in keys]
        assert max(t for t,db in old) >= 11 and max(t for t,db in new) <= 5
        assert np.ptp([db for t,db in new]) < 3.4 < np.ptp([db for t,db in old])
        assert inspect("ocarina",85,True)[0] >= 9
        assert inspect("ocarina",85,2)[0] <= 5
        assert inspect("glass",72,True) == old[2]


def test_new_zone_preparation_is_local_to_the_recorded_player_and_its_cache():
    p = take("hazy trap instrumental with glass and Tape Keys", "glass", 7125)
    old = without(p, "recorded_attack")
    assert recorded_tone.alignment(p,"melody") == 2
    assert recorded_tone.alignment(old,"melody") == 1
    assert recorded_tone.alignment(dict(p,edited_parts=["melody"]),"melody") == 0
    assert recorded_tone.alignment(songcraft.change(p,"studio_depth",False),"melody") == 0
    assert E.arrange(p) == E.arrange(old)
    assert E.performance_changes(old,p) == {"melody"}
    region = compare.passages(p)["Hook"]
    def render(q):
        return E.render_raw(q,12000,parts=["melody"],region=region)[0]["melody"]
    current = render(p)
    assert not np.array_equal(render(old),current)
    np.testing.assert_array_equal(render(E.deserialize_plan(E.serializable_plan(p))),current)
    guest = E.make_plan("late-night rap with flute, keys, glass and a singer", seed=6093)
    assert songcraft.active(guest,"trade_leads") and guest["vocal_hook"]["sound"] == "live:glass"
    assert E.performance_changes(without(guest,"recorded_attack"),guest) == {"melody"}
