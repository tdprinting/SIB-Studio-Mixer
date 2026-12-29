"""A band's instrumental break can quote the hook without re-writing its neighbors."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import compare, drums, engine as E, motif, producer, registers, songcraft


def band(idea, seed=4325, bars=8, **kw):
    return E.make_plan(f"{idea}, {bars}-bar bridge", length="auto_song", flow="auto", seed=seed, **kw)


def locate(plan):
    roles = [role for role,n,*_ in E.sections(plan) for _ in range(n)]
    first = roles.index("Bridge")
    return roles.index("Hook"), first, first + roles.count("Bridge")


def original(p):
    return songcraft.change(p, "bridge_theme", False)


@pytest.mark.parametrize("idea", [
    "Drake type beat", "Travis Scott type beat",
    "atmospheric rap instrumental with glass, strings, flute",
    "dark trap beat switch to Felt piano", "R&B instrumental with felt piano and harp",
    "hard trap instrumental with piano, strings and glass",
    "country instrumental with fiddle, steel-string guitar and harmonica",
    "country shuffle instrumental with harmonica, acoustic guitar and fiddle",
    "country trap with banjo, acoustic guitar, harmonica and a sliding 808",
])
def test_a_second_player_quotes_the_hook_in_its_own_register(idea, tmp_path):
    p = band(idea)
    assert songcraft.active(p, "bridge_theme")
    untouched = deepcopy(p)
    hook, lo, hi = locate(p)
    base, n = E.arrange(original(p))
    score, size = E.arrange(p)
    assert p == untouched and n == size
    assert score["counter"] != base["counter"]
    assert E.score_changes(score, base) <= {"counter", "chords"}
    for part in ("chords", "counter"):
        def outside(source):
            return [note for note in source[part] if not lo*16 <= note[0] < hi*16]
        assert outside(score) == outside(base)
    cue, first, second, gap, *_ = motif._cell(score, hook, False)
    line = [n for n in score["counter"] if lo*16 <= n[0] < hi*16]
    low, high = registers.bounds(p["sounds"]["counter"])
    assert line[0][0] % 16 == min(round(cue) % 8, 11-gap)
    assert line[1][0]-line[0][0] == gap and (line[1][2]-line[0][2])*(second-first) > 0
    assert all(low <= m <= high and d > 0 for t,d,m,v in line)
    swing = drums.swing_for(p)
    for (a,d,m,_), (b,_,k,_) in pairwise(line):
        rest = drums.apply_swing(b, swing)-drums.apply_swing(a, swing)-d
        assert rest >= -.001
        assert abs(k-m) <= 7 or rest >= 3.5
        assert k != m or rest >= 1.3
    assert [t-lo*16 for t,*_ in line if t < (lo+4)*16] != [
        t-(lo+4)*16 for t,*_ in line if t >= (lo+4)*16]
    E.save_plan_json(p, tmp_path/"take.sibbeat.json")
    q = E.load_plan_json(tmp_path/"take.sibbeat.json")
    assert E.arrange(q) == (score, size)
    E.write_midi(p, tmp_path/"first.mid")
    E.write_midi(q, tmp_path/"restored.mid")
    assert (tmp_path/"first.mid").read_bytes() == (tmp_path/"restored.mid").read_bytes()


@pytest.mark.parametrize("idea,seed,bars", [
    ("atmospheric rap instrumental with glass, strings, flute", 4328, 16),
    ("atmospheric rap instrumental with glass, strings, flute", 4330, 4),
    ("psychedelic trap with Prism Pluck, Halo Pad, cello and a deep 808", 4328, 16),
    ("R&B instrumental with felt piano and harp", 4332, 8),
    ("country instrumental with fiddle, steel-string guitar and harmonica", 4322, 16),
    ("country beat, piano and banjo", 4330, 4),
    ("late night rap with harp, Stage 73 and Silk Lead", 4404, 8),
    ("dark trap beat switch to Felt piano", 4407, 4),
])
def test_connect_from_the_original_register_and_preserve_the_next_harmony(idea, seed, bars):
    i = seed-4320
    p = band(idea, seed, bars, root=i%12,
             scale=("major","minor","harmonic minor","dorian","phrygian")[(i//2)%5],
             swing=(.05,.19,.45,.31,0.)[i%5], humanize=(0.,.37,.87,.5)[i%4],
             density=("balanced","open","full","balanced","balanced")[(i//3)%5])
    assert songcraft.active(p, "bridge_theme")
    _, lo, hi = locate(p)
    score, old = (E.arrange(q)[0] for q in (p, original(p)))
    for part in E.PARTS:
        assert [n for n in score[part] if not lo*16 <= n[0] < hi*16] == [
            n for n in old[part] if not lo*16 <= n[0] < hi*16]
    assert score["counter"] != old["counter"]
    if songcraft.available(p, "hook_harmony"):
        alt = E.arrange(songcraft.change(p, "hook_harmony", not songcraft.active(p, "hook_harmony")))[0]
        assert [n for n in score["counter"] if lo*16 <= n[0] < hi*16] == [
            n for n in alt["counter"] if lo*16 <= n[0] < hi*16]


@pytest.mark.parametrize("bars", [4,8,12,16])
def test_audition_uses_the_arranged_ending_and_honors_the_stop(bars):
    p = band("after hours instrumental with glass, strings, flute, two beat pause before the final hook", bars=bars)
    p = producer.restructure(p, "late")
    _, lo, hi = locate(p)
    assert hi-lo == bars
    passage = "Bridge ending" if bars > 4 else "Bridge"
    assert ("Bridge ending" in compare.shared([p, original(p)])) == (bars > 4)
    region = compare.passages(p)[passage]
    assert region[0] == (hi-4)*16
    assert list(compare.chart(p, passage)) == list(E.song_chords(p)[hi-4:hi])
    audition = compare.excerpt_plan(p, region)["_audition"]
    assert audition["local"] == bars-4 and audition["drop_steps"] == 8
    stop = hi*16 - audition["drop_steps"]
    line = [n for n in E.arrange(p)[0]["counter"] if lo*16 <= n[0] < hi*16]
    assert line and all(drums.apply_swing(t, drums.swing_for(p))+d <= stop for t,d,*_ in line)


def test_opt_out_restore_and_edited_player_ownership():
    p = band("atmospheric rap instrumental with glass, strings, flute")
    assert songcraft.active(p, "bridge_theme")
    old = original(p)
    assert "bridge_theme" not in old["design"]
    assert songcraft.change(old, "bridge_theme", True) == p
    assert not songcraft.active(band("atmospheric rap instrumental, plain bridge"), "bridge_theme")
    for part in ("melody", "chords", "counter"):
        assert E.arrange(dict(p, edited_parts=[part])) == E.arrange(dict(old, edited_parts=[part]))
    for opts in (dict(density="original"), dict(sketch={"follow":True}), dict(instrument_clip=True),
                 dict(reference={"bpm":105}), dict(length="loop"), dict(length="loop8"),
                 dict(custom_sections=[["Hook",8,1.,E.PARTS], ["Bridge",4,.6,["chords"]]])):
        assert not songcraft.active(dict(p, **opts), "bridge_theme")
    for idea in ("country ballad with pedal steel solo", "country shuffle with a singer",
                 "atmospheric rap, no counter in the bridge", "trap song with a sung hook",
                 "atmospheric rap, only drums and bass in the bridge"):
        assert not songcraft.available(band(idea), "bridge_theme")
