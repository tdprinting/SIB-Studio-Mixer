"""The player recalls this take's theme outside the hook, including under edits."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import drums, engine as E, motif, performance, songcraft


def without_reprise(p):
    older = deepcopy(p)
    older["design"].pop("theme_reprise", None)
    return older


def outside(score, section, name):
    return [note for note in score[name] if section[int(note[0]//16)] not in ("Intro", "Outro")]


@pytest.mark.parametrize("text,seed", [
    ("late night rap instrumental with a quick intro, 808 and clean guitar", 4404),
    ("psychedelic trap, staged intro with flute and strings", 4322),
    ("dark R&B instrumental with clean guitar", 4350),
    ("country rock instrumental with twang guitar", 4357),
    ("country ballad with pedal steel", 4353),
    ("country song with a fiddle, sung verses and sung refrain", 4384),
    ("psychedelic trap beat switch, 808 and Tape Keys", 4343),
])
def test_opening_and_close_recall_a_hook_without_moving_its_performance(text, seed, tmp_path):
    p = E.make_plan(text, length="auto_song", seed=seed, swing=.31, flow="auto")
    assert p["design"]["theme_reprise"] == 1
    saved = deepcopy(p)
    old = without_reprise(p)
    score, size = E.arrange(p)
    plain, _ = E.arrange(old)
    sections = [name for name, n, *_ in E.sections(p) for _ in range(n)]
    assert len(sections) == size
    assert E.song_chords(p) == E.song_chords(old)
    assert score["melody"] != plain["melody"]
    for key in E.PARTS:
        assert outside(score, sections, key) == outside(plain, sections, key)
    for part in ("bass", "drums", "counter"):
        assert score[part] == plain[part]
    assert getattr(plain["counter"], "roles", None) == getattr(score["counter"], "roles", None)
    assert getattr(plain["chords"], "fingers", None) == getattr(score["chords"], "fingers", None)
    for role, n, _, parts in E.sections(p):
        if role == "Intro" and "melody" in parts and n == 1:
            assert all(t+d < 15 for t,d,*_ in score["melody"] if t < 16)
    for key in ("melody","counter"):
        solos = getattr(score[key], "solos", ())
        assert solos == getattr(plain[key], "solos", ())
        assert [n for n in score[key] if n[0]//16 in solos] == [n for n in plain[key] if n[0]//16 in solos]
    assert p == saved
    E.save_plan_json(p, tmp_path/"idea.sibbeat.json")
    restored = E.load_plan_json(tmp_path/"idea.sibbeat.json")
    assert E.arrange(restored) == (score,size)
    E.write_midi(restored, tmp_path/"a.mid")
    E.write_midi(p, tmp_path/"b.mid")
    E.write_midi(old, tmp_path/"before.mid")
    assert (tmp_path/"a.mid").read_bytes() == (tmp_path/"b.mid").read_bytes()
    assert (tmp_path/"a.mid").read_bytes() != (tmp_path/"before.mid").read_bytes()
    assert E.arrange(songcraft.change(p, "hook_dynamics", False)) == E.arrange(
        songcraft.change(old, "hook_dynamics", False))


def test_extract_the_tune_instead_of_quoting_a_grace_note_or_harmony():
    choir = E.singing.Score()
    choir.place([(0, 4, 60, 83, "lead"), (1, 3, 67, 60, "high"), (4, .9, 62, 70, "lead"),
                 (5, 6, 64, 92, "lead")], 16, 16)
    assert motif._cell({"counter": choir}, 1, True) == (0,60,64,5,83,92)
    assert motif._fit((60,64), {0,4,7}, 56, 79, None, set()) == (60,64)
    assert motif._fit((60,64), {0,4,7}, 56, 79, None, {63}) != (60,64)
    # A singer gets the entrance and an uninterrupted sustained vowel.
    line = [(0, 6, 72, 78), (6, 5, 69, 74), (12, 3, 72, 68)]
    assert motif._clear(line, [(5, 6, 69, 92)], 0) == [(0, 4.62, 72, 78), (12, 3, 72, 68)]
    # Do not finish a one-bar hook with a note taken from the following verse.
    assert motif._cell({"melody": [(0, 4, 67, 92), (16, 4, 64, 85)]}, 0, False, 1) is None


def test_automatic_staged_opening_builds_from_the_chords_and_keeps_the_halftime_entrance():
    p = E.make_plan("full hard trap rap beat, staged intro with piano and an 808",
                    flow="push", seed=92117, length="auto_song")
    assert E.sections(p)[0][:2] == ("Intro", 8)
    score, _ = E.arrange(p)
    assert [n for n in score["chords"] if n[0] < 32]
    assert min(n[0] for n in score["melody"]) >= 32
    assert any(32 <= t < 48 for t, *_ in score["melody"])
    assert all(t >= 64 and (t >= 128 or name != "kick") for t, name, _ in score["drums"])
    for part in ("drums", "bass"):
        assert score[part] == E.arrange(without_reprise(p))[0][part]


def test_wordless_answers_have_their_own_entrance_and_keep_their_syllables():
    for seed in (92110, 92113, 92114, 92115, 92117):
        p = E.make_plan("psychedelic trap with a vocal hook", seed=seed, length="auto_song", flow="auto")
        assert p["vocal_hook"]["mode"] == "answer"
        score, _ = E.arrange(p)
        plain, _ = E.arrange(without_reprise(p))
        assert plain["counter"] == score["counter"]
        assert plain["counter"].roles == score["counter"].roles
        sections = [name for name, n, *_ in E.sections(p) for _ in range(n)]
        for t, d, *_ in score["melody"]:
            if sections[int(t//16)] in ("Intro", "Outro"):
                assert all(min(t+d, u+e) <= max(t, u)+.01 for u,e,*_ in score["counter"])


def test_banjo_quotes_the_roll_on_new_grips_without_rewriting_the_chorus():
    entrances = set()
    endings = set()
    for seed in range(92110, 92126):
        p = E.make_plan("country train beat with banjo", seed=seed, length="auto_song")
        score, size = E.arrange(p)
        plain, _ = E.arrange(without_reprise(p))
        sections = [name for name, n, *_ in E.sections(p) for _ in range(n)]
        assert outside(score, sections, "melody") == outside(plain, sections, "melody")
        line = score["melody"]
        hook = sections.index("Hook")
        def bar(k):
            return [(t%16, m) for t,d,m,v in line if int(t//16) == k]
        def fingers(row):
            pitches = sorted({m for _, m in row})
            return [pitches.index(m) for _,m in row]
        entrance, close = bar(3), bar(size-2)
        for group in (entrance, close):
            assert 3 <= len(group) <= 5
            assert fingers(group) == fingers(bar(hook)[:len(group)])
            assert all(b[0]-a[0] == 2 for a,b in pairwise(group))
        entrances.add(tuple(t for t,_ in bar(0)+bar(1)+entrance))
        endings.add(tuple(t for t,_ in close))
    assert len(entrances) >= 7
    assert len(endings) >= 4


def test_respects_handwritten_notes_section_masks_and_the_original_roll():
    p = E.make_plan("country ballad with fiddle", seed=313, custom_sections=[
        ["Intro", 4, .5, ["chords"]], ["Hook", 8, 1., E.PARTS], ["Outro",4,.4,["bass","melody_soft"]]])
    assert E.arrange(p) == E.arrange(without_reprise(p))
    q = dict(p, custom_sections=None)
    for part in ("chords", "counter", "melody"):
        edited = E.apply_note_edits(q, {part:[(1, 18, 66, 80), (22, 4, 70, 78)]})
        assert E.arrange(edited) == E.arrange(without_reprise(edited))
    for bypass in (dict(q, density="original"), dict(q, sounds=dict(q["sounds"], melody="live:banjo")),
                   dict(q, reference={"bpm": 112}),dict(q, instrument_clip={"enabled":True})):
        assert E.arrange(bypass) == E.arrange(without_reprise(bypass))


@pytest.mark.parametrize("humanize", [0., 1.])
def test_inside_the_players_range_and_gates_after_swing(humanize):
    endings = set()
    for seed in range(24):
        p = E.make_plan("country instrumental with a harmonica", bpm=174, seed=seed, swing=.45,
                        humanize=humanize, sounds={"melody":"live:harmonica"})
        score, size = E.arrange(p)
        written = score["melody"]
        notes, swing, _ = performance.perform(p, "melody", written)
        assert all(drums.apply_swing(t, swing)+d < drums.apply_swing(u,swing)+.001
                   for (t,d,*_), (u,*_) in pairwise(notes))
        assert all(0 < v <= 127 and d*15000/p["bpm"]>=44.9 for t,d,m,v,*_ in notes)
        if not humanize:
            assert notes == written
        last = [n for n in written if size*16-32 <= n[0] < size*16-16]
        if last:
            assert all(60 <= m <= 79 for t,d,m,v in last)
            endings.add(tuple(n[0] % 16 for n in last))
    assert len(endings) >= 4
