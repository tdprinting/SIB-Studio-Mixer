"""Follow the pre-hook chart through the editor, actual players and MIDI."""
from collections import Counter
from copy import deepcopy
from itertools import groupby

import pytest

from sib_studio.core.beatgen import (
    compare, country, engine as E, pre_hook, producer, rap, songcraft, theory,
)
from sib_studio.core.beatgen.brain import BeatBrain


def song(brief, scale="major", **kwargs):
    return E.make_plan(f"{brief}, first pre-hook 4 bars, second pre-hook 16 bars",
                       length="auto_song", seed=4325, root=5, scale=scale, flow="auto", **kwargs)


def visits(plan):
    cursor = 0
    for name, size, _, parts in E.sections(plan):
        if name == "Pre-Hook":
            yield cursor, cursor + size, parts
        cursor += size


def chord_table(plan):
    root, mode, style = plan["root"], plan["scale"], plan["style"]
    return {theory.chord_symbol(root, mode, n, q, style).split(" · ")[1]:
            (theory.degree_pitch(root, mode, n) % 12,
             {m % 12 for m in theory.voice_chord(root, mode, n, style, quality=q)})
            for n in range(7) for q in theory.CHORD_QUALITIES}


@pytest.mark.parametrize("brief,mode", [
    ("atmospheric rap instrumental", "minor"), ("psychedelic trap with a sung hook", "major"),
    ("country with a singer", "dorian"), ("country beat with banjo and train drums", "phrygian"),
    ("country shuffle", "major"), ("country trap instrumental", "minor"),
    ("R&B instrumental with harp and electric bass", "harmonic minor"), ("hard trap beat switch", "minor"),
])
def test_pre_hook_turnarounds_match_the_band_recall_and_auditions(brief, mode, tmp_path):
    p = song(brief, mode)
    assert songcraft.active(p, "pre_hook_changes")
    original = deepcopy(p)
    score, count = E.arrange(p)
    off = songcraft.change(p, "pre_hook_changes", False)
    before = E.arrange(off)[0]
    assert p == original and songcraft.change(off, "pre_hook_changes", True) == p
    if p["style"] == "country":
        # A different bass walk can add a quiet kick or displace a
        # ghost stroke. The main backbeat and downbeats stay put.
        for x,y in ((score, before), (before, score)):
            for t, name, v in Counter(x["drums"]) - Counter(y["drums"]):
                assert t % 16 in (12, 14) and name in ("kick", "snare") and v <= 62
                if name == "kick":
                    assert any(u == t for u,*_ in x["bass"])
    else:
        assert score["drums"] == before["drums"]
    chart = E.song_chords(p)
    assert len(chart) == count and chart != E.song_chords(off)
    assert compare.chart(p, "Hook") == compare.chart(off, "Hook")
    tables = chord_table(p)
    spans = list(visits(p))
    assert [b-a for a,b,_ in spans] == [4, 16]
    endings = []
    for (start, end, parts), label in zip(spans, ("Pre-Hook", "Pre-Hook 2 ending")):
        assert tuple(compare.chart(p, label)) == chart[end-4:end]
        path = [tables[s][0] for s in chart[start:end]]
        endings.append(path[-4:])
        assert path[-1] != tables[chart[end]][0]
        assert max(len(list(group)) for _,group in groupby(path)) <= 2
        assert len({tuple(path[i:i+4]) for i in range(0, len(path), 4)}) == len(path)//4
        for i in range(start, end):
            root, allowed = tables[chart[i]]
            keys = {m % 12 for t,d,m,v in score["chords"] if t//16 == i}
            assert keys and keys <= allowed
            if "bass" in parts and country.enabled(p) not in (None, "trap"):
                assert [m % 12 for t,d,m,*_ in score["bass"] if t == i*16] == [root]
    assert endings[0] != endings[1]
    E.save_plan_json(p, tmp_path / "turn.sibbeat.json")
    q = E.load_plan_json(tmp_path / "turn.sibbeat.json")
    assert E.arrange(q) == (score, count) and E.song_chords(q) == chart
    E.write_midi(p, tmp_path / "written.mid")
    E.write_midi(q, tmp_path / "reopened.mid")
    assert (tmp_path / "written.mid").read_bytes() == (tmp_path / "reopened.mid").read_bytes()


@pytest.mark.parametrize("brief", ["country music", "psychedelic trap", "R&B late at night"])
def test_numbered_masks_keep_the_silent_players_chart_and_bass_cues(brief):
    p = song(brief + ", only bass in the second pre-hook")
    assert songcraft.active(p, "pre_hook_changes")
    q = songcraft.change(p, "pre_hook_changes", False)
    (a,b,_), (c,d,parts) = visits(p)
    assert parts == {"bass"}
    assert E.song_chords(p)[a:b] != E.song_chords(q)[a:b]
    assert E.song_chords(p)[c:d] == E.song_chords(q)[c:d]
    def played(plan):
        return {k: [r for r in lane if c <= r[0]//16 < d] for k,lane in E.arrange(plan)[0].items()}
    take = played(p)
    assert take == played(q) and take["bass"] and not take["chords"]
    assert not songcraft.available(song(brief + ", no chords in the pre-hook"), "pre_hook_changes")


def test_new_chords_keep_the_fingerpicked_opening_rests_and_refit_the_guitar():
    p = song("atmospheric rap instrumental", "minor")
    assert rap.steady(p)
    p = songcraft.change(p, "pre_hook_theme", False)
    q = songcraft.change(p, "pre_hook_changes", False)
    rows = [E.arrange(plan)[0]["melody"] for plan in (p, q)]
    chart, table = E.song_chords(p), chord_table(p)
    for start, end, _ in visits(p):
        now, old = [[r for r in line if start <= r[0]//16 < end] for line in rows]
        assert now and min(r[0] for r in now) >= (start+2)*16
        assert [t for t,*_ in now] == [t for t,*_ in old]
        assert all(m % 12 in table[chart[int(t//16)]][1] for t,d,m,v in now)
    for option in ("pre_hook_theme", "hook_dynamics", "studio_depth"):
        assert E.song_chords(songcraft.change(p, option, not songcraft.active(p, option))) == chart
    for part in ("drums", "bass", "melody", "counter"):
        assert E.song_chords(E._reroll(p, part, None, 4316)) == chart


def test_extending_the_build_keeps_its_cadence_and_cue():
    p = song("country shuffle")
    form = [(name, 8 if name == "Pre-Hook" else n, level, parts) for name,n,level,parts in E.sections(p)]
    q = producer.fit_lengths(p, form)
    assert q is not None and not q.get("custom_sections")
    assert [E.song_chords(p)[b-4:b+1] for a,b,_ in visits(p)] == [
        E.song_chords(q)[b-4:b+1] for a,b,_ in visits(q)]


def test_explicit_charts_extensions_earlier_plans_and_user_edits():
    p = song("country shuffle with ninth chords")
    assert songcraft.active(p, "pre_hook_changes")
    assert all(label.endswith(("7", "9")) for start,end,_ in visits(p)
               for label in E.song_chords(p)[start:end])
    off = songcraft.change(p, "pre_hook_changes", False)
    old = dict(p, design={k:v for k,v in p["design"].items() if k != "cadence_palette"})
    assert not songcraft.available(old, "pre_hook_changes") and E.arrange(old) == E.arrange(off)
    for q in (song("country music with classic changes"), song("country", progression=[0, 3, 4, 5]),
              song("country", chord_qualities=["triad"]), song("country", density="original"),
              dict(p, edited_parts=["chords"]), E.update_chord_bar(p, 1, degree=4),
              dict(p, custom_sections=[["Pre-Hook", 4, .7, E.PARTS], ["Hook", 8, 1., E.PARTS]])):
        assert not songcraft.available(q, "pre_hook_changes")
        assert E.arrange(q) == E.arrange(dict(q, design=dict(q["design"], pre_hook_changes=1)))
    explicit = song("country music, chords: F C Dm Bb")
    assert not songcraft.available(explicit, "pre_hook_changes")
    assert all(E.song_chords(explicit)[a:a+4] == ("F", "C", "Dm", "Bb") for a,b,_ in visits(explicit))
    for words in ("same pre-hook chords", "avoid pre-hook chord changes", "no pre-chorus changes"):
        q = song("country music, " + words)
        assert songcraft.available(q, "pre_hook_changes") and not songcraft.active(q, "pre_hook_changes")
        assert songcraft.active(q, "pre_hook_theme")
    q = song("country music, no pre-chorus theme")
    assert songcraft.active(q, "pre_hook_changes") and not songcraft.active(q, "pre_hook_theme")


def test_learned_changes_and_reference_charts_keep_their_own_writer(tmp_path):
    brain = BeatBrain(str(tmp_path / "brain.json"))
    brain.data["styles"]["country"] = {"weight": 90}
    brain.data["progressions"]["happy"] = {"0-5-2-3": 20}
    for p in (song("country music", mood="happy", brain=brain),
              song("country music", reference={"bpm": 108, "swing": .15})):
        assert "cadence_palette" not in p["design"]
        assert not songcraft.available(p, "pre_hook_changes")


@pytest.mark.parametrize("scale", country.MODAL_GRIPS)
@pytest.mark.parametrize("band", ["train", "radio", "trap", "brushes", "shuffle", "highway", "porch"])
def test_modal_bands_keep_the_characteristic_grip_and_perfect_fifths(scale, band):
    color, away, _ = country.MODAL_GRIPS[scale]
    for seed in range(4310, 4406):
        hook = country.modal_changes(scale, seed, band, 8)
        assert hook[:4] == country.modal_changes(scale, seed, band, 4) and hook[:4] != hook[4:]
        assert color in hook[:4]
        assert max(len(list(group)) for _,group in groupby(hook * 2)) <= 2
        first, second = [pre_hook._modal(scale, band, hook[0], seed, visit) for visit in (0, 1)]
        assert first[-4:] != second[-4:] and hook[0] not in (first[-1], second[-1])
        grips = set(hook).union(first, second)
        if band == "train":
            assert grips == {0, color, away}
        assert all(theory.degree_pitch(0, scale, n+4)-theory.degree_pitch(0, scale, n) == 7 for n in grips)
