"""A slow performance should keep its rhythmic accents after a chord change."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import after_hours, compare, engine as E, night_phrasing, performance


def song(text, seed, root, scale, bpm, swing, humanize, density):
    return E.make_plan(text, seed=seed, length="auto_song", flow="auto", root=root, scale=scale,
                       bpm=bpm, swing=swing, humanize=humanize, density=density)


def earlier(p):
    q = dict(p, design={k:v for k,v in p["design"].items() if k not in ("night_resolution", "inner_releases")})
    if p.get("vocal_hook"):
        q["counter"] = E.voices.write(q)
    if "bass_cues" in q["design"]:
        q["design"]["bass_cues"] = after_hours.suspension_cues(q)
    return q


def notes(score, part, bar):
    return [(t%16, d, m, v) for t,d,m,v,*_ in score[part] if t//16 == bar]


def test_wind_pickup_keeps_connected_register_at_slow_tempo():
    p = song("moody R&B with piano, ocarina and vocal chops", 8416, 3, "major", 64, .11, .94, "full")
    line = E.arrange(p)[0]["melody"]
    assert [n[2] % 12 for n in line[:2]] == [7, 5]
    assert line[0][2]-line[1][2] == 2
    played, _, _ = performance.perform(p, "melody", line)
    assert (played[1][0]-sum(played[0][:2])) * 15/p["bpm"] < .235


@pytest.mark.parametrize("seed,bar,text,root,bpm,swing,density", [
    (8424, 14, "R&B instrumental with vocal chops, singing glasses and electric bass", 4, 67, .45, "open"),
    (8452, 49, "R&B beat with vocal chops", 10, 91, .11, "balanced"),
])
def test_raised_ninth_keeps_sampled_retriggers_and_avoids_the_omitted_fifth(
        seed, bar, text, root, bpm, swing, density, tmp_path):
    p = song(text, seed, root, "harmonic minor", bpm, swing, .26, density)
    copy = deepcopy(p)
    old = earlier(p)
    before, after = (E.arrange(plan)[0] for plan in (old,p))
    a, b = (notes(score, "counter", bar) for score in (before, after))
    assert a != b
    assert [(t,d,v) for t,d,_,v in a] == [(t,d,v) for t,d,_,v in b]
    assert all(after["counter"].roles[16*bar+t, m] == "cut" for t,_,m,_ in b)
    if seed == 8424:
        assert a[0][2] == a[1][2] == 64 and b[0][2] == b[1][2] == 71
    else:
        assert b[-1][2] == 66 and a[-1][2] == 65
    assert p == copy and E.song_chords(p) == E.song_chords(old)
    assert E.song_chords(p)[bar].endswith("maj7(#9)")
    recalled = E.deserialize_plan(E.serializable_plan(p))
    assert not E.score_changes(after, E.arrange(recalled)[0])
    for name, plan in (("take",p), ("copy",recalled)):
        E.write_midi(plan, tmp_path/name)
    assert (tmp_path/"take").read_bytes() == (tmp_path/"copy").read_bytes()
    passage = "Hook" if seed == 8424 else "Final hook ending"
    start, _ = compare.passages(p)[passage]
    assert start <= bar*16 < start+64
    excerpt = E.arrangement.excerpt(after, [(start,64)])
    assert notes(excerpt, "counter", bar-start//16) == b


def test_connected_run_resolves_early_and_keeps_the_release_and_other_syllables():
    p = song("slow R&B with a singer", 8447, 9, "phrygian", 72, 0., 0., "open")
    a, b = (notes(E.arrange(q)[0], "counter", 4) for q in (earlier(p),p))
    assert a[0][1] == 2. and b[0][1] == .75
    assert a[0][0] == b[0][0] and a[2:] == b[2:]
    assert [m for t,d,m,v in a] == [m for t,d,m,v in b]
    # The singer accents the first vowel; an earlier offbeat arrival is softer.
    assert a[0][3] == b[0][3] and b[1][3] < a[1][3]
    assert b[1][0] == sum(b[0][:2])
    assert sum(b[1][:2]) == pytest.approx(sum(a[1][:2]))


def test_suspension_is_saved_with_the_bassist_and_survives_singer_and_lead_edits():
    p = song("slow R&B with a wordless duet and a piano", 8379, 10, "minor", 64, .03, .26, "full")
    assert [0,6,3.5,5,True] in p["design"]["bass_cues"]
    old, new = (E.arrange(q)[0] for q in (earlier(p),p))
    assert [m for _,_,m,_ in notes(old,"bass",8)] == [34,37,41,34]
    assert [m for _,_,m,_ in notes(new,"bass",8)] == [34,37,34,34]
    assert [(t,d,v,g) for t,d,m,v,g in old["bass"]] == [(t,d,v,g) for t,d,m,v,g in new["bass"]]
    assert old["drums"] == new["drums"]
    for q in (E.voices.change(p,"off"), E.apply_note_edits(p, {"melody":[(0,4,72,80)]}),
              E.reroll(p,"melody"), E.deserialize_plan(E.serializable_plan(p))):
        assert q["design"]["bass_cues"] == p["design"]["bass_cues"]
        assert E.arrange(q)[0]["bass"] == new["bass"]


def test_owned_harmony_and_score_bypass_automatic_chop_retuning(monkeypatch):
    p = song("R&B beat with vocal chops", 8452, 10, "harmonic minor", 91, .11, .26, "balanced")
    def fail(*args):
        pytest.fail("A hand-edited performance reached the vocal arranger")
    monkeypatch.setattr(night_phrasing, "_cuts", fail)
    for q in (dict(p, fixed_harmony=True), dict(p, custom_sections=E.serialize_sections(p)),
              E.apply_note_edits(p, {"chords":[(2,4,55,90)]})):
        E.arrange(q)
