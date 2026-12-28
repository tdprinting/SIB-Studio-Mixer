"""A soloist, the two singers and the fretted parts share a performed clock."""
import pytest

from sib_studio.core.beatgen import drums, engine as E, performance


def take(seed, scale):
    i = seed-4310
    return E.make_plan("slow R&B song with a wordless duet", seed=seed, scale=scale, root=i % 12,
                       length="auto_song", flow="auto", swing=(.45, 0., .13)[i % 3],
                       humanize=(0., .26, .54, .94)[i//3 % 4])


def played(plan, score, bar, part):
    notes, sw, _ = performance.perform(plan, part, score[part])
    for t, d, m, v, *extras in notes:
        at = drums.apply_swing(t, sw)-bar*16
        if -.32 <= at < 15.68:
            yield at, at+d, m, extras[0] if extras else None


def touches(plan, score, bar, other):
    return max([0.] + [min(b,y)-max(a,x) for a,b,m,_ in played(plan, score, bar, "melody")
                       for x,y,n,_ in played(plan, score, bar, other) if abs(m-n) in (1,13)])


@pytest.mark.parametrize("seed,bar,scale", [(4334,31,"phrygian"), (4399,41,"harmonic minor")])
def test_harmony_can_release_before_a_solo_or_enter_after_its_passing_fret(seed, bar, scale):
    p = take(seed, scale)
    early = dict(p, design=dict(p["design"], harmony_performance=0))
    a, b = (E.arrange(q)[0] for q in (early,p))
    assert bar in b["melody"].solos
    assert a["melody"] == b["melody"]
    assert touches(early, a, bar, "counter") > 1.8
    assert not touches(p, b, bar, "counter")
    def voices(score, role):
        line = score["counter"]
        return [(t % 16, d, m) for t,d,m,_ in line if t//16 == bar and line.roles[t,m] == role]
    assert voices(a, "lead") == voices(b, "lead")
    [(t,d,m)] = voices(b, "low")
    assert d > 1. and m == 61
    if seed == 4334:
        assert t+d < 8 and t == voices(a, "low")[0][0]
    else:
        assert t > 6 and t+d == pytest.approx(sum(voices(a, "low")[0][:2]))
    assert not E.score_changes(E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0], b)


@pytest.mark.parametrize("seed,bar,scale,part", [
    (4332,27,"phrygian","chords"), (4391,35,"dorian","chords"), (4319,22,"harmonic minor","chords"),
    (4326,11,"harmonic minor","counter"), (4385,11,"phrygian","counter"),
])
def test_ring_time_includes_a_plucked_guitar_and_keys_before_a_vocal_cut(seed, bar, scale, part):
    p = take(seed, scale)
    earlier = dict(p, design=dict(p["design"], ring_clearance=0))
    a, b = (E.arrange(q)[0] for q in (earlier,p))
    assert touches(p, a, bar, part) > 1.2
    assert touches(p, b, bar, part) < .8
    assert a["counter"] == b["counter"] and a["counter"].roles == b["counter"].roles
    assert [n[::2] for n in a["chords"]] == [n[::2] for n in b["chords"]]
    assert E.arrange(dict(p, player_feel="driving"))[0] == b


@pytest.mark.parametrize("seed,root,pickup", [(4318,39,35), (4379,40,36)])
def test_modal_bridge_walks_under_the_low_chord_tone_into_the_next_root(seed, root, pickup):
    p = take(seed,"harmonic minor")
    a = E.arrange(p)[0]
    bass = [(t % 16, m) for t,d,m,*_ in a["bass"] if t//16 == 43]
    assert bass == [(0,root),(11,pickup)]
    assert [m for t,d,m,*_ in a["bass"] if t == 44*16] == [pickup+2]
    assert any(m == pickup+11 for t,d,m,_ in a["chords"] if t//16 == 43)
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == a
