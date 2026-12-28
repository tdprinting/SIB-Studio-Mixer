"""Musical time, handovers and repeatability of written verse and reply phrases."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import drums, engine as E, performance, songcraft, voices


def song(name, seed, **kw):
    preset = next(p for p in E.BEAT_PRESETS if p["name"].endswith(name))
    args = {k: preset[k] for k in ("idea", "style", "flow", "bpm", "mood", "chord_rhythm") if k in preset}
    args.update(length="auto_song", seed=seed, swing=.24)
    return E.make_plan(**dict(args, **kw))


def sections(plan, role):
    pos = 0
    for name, size, _, parts in E.sections(plan):
        if name == role:
            yield pos, pos+16*size, parts
        pos += 16*size


def notes(score, part, region):
    start, stop, _ = region
    return [(t-start, *row) for t, *row in score[part] if start <= t < stop]


def original(plan):
    p = deepcopy(plan)
    p["design"].pop("phrase_rhythm")
    return p


@pytest.mark.parametrize("title", ["Paper moon", "Open fields", "Red dirt", "Long way home", "Westbound"])
def test_country_verse_has_a_returning_rhythm_and_leaves_the_turnaround_clear(title):
    openings = set()
    for seed in range(4310, 4334):
        p = song(title, seed)
        score, _ = E.arrange(p)
        lane = "counter" if voices.active(p) else "melody"
        assert songcraft.active(p, "verse_lead")
        first = notes(score, lane, next(sections(p, "Verse")))
        assert {int(t//16) for t,*_ in first} >= set(range(4))
        openings.add(tuple(t for t,*_ in first if t < 32))
        assert first[0][0] == next(t%16 for t,*_ in first if 32 <= t < 48)
        assert all(t%16+d <= 10.001 for t,d,*_ in first if int(t//16)%2)
        assert all(a[0]+a[1] <= b[0]+.001 for a,b in pairwise(first))
        if lane == "counter":
            assert all(abs(b[2]-a[2]) <= 9 for a,b in pairwise(first))
        else:
            assert all(60 <= n[2] <= 81 for n in first)
    assert len(openings) >= 12


@pytest.mark.parametrize("idea,lead", [
    ("country music with vocals", True),
    ("country ballad with a singer", True),
    ("country song with harmonized vocals", True),
    ("country music with a vocal hook", False),
    ("country ballad with vocals, instrumental verses", False),
    ("country beat with vocal harmonies", False),
    ("country music with sung verses and a vocal hook", True),
])
def test_verse_singer_follows_the_prompt_and_switch(idea, lead):
    p = E.make_plan(idea, seed=4317)
    assert voices.active(p)
    assert songcraft.active(p, "verse_lead") == lead
    for setting in (True, False):
        q = songcraft.change(p, "verse_lead", setting)
        ev, _ = E.arrange(q)
        assert bool(notes(ev, "counter", next(sections(q, "Verse")))) == setting
        assert any(notes(ev, "counter", region) for region in sections(q, "Hook"))


def test_a_banjo_instrumental_carries_its_three_finger_roll_through_the_verse():
    def fingering(line):
        pitches = sorted({m for _,d,m,v in line})
        return [pitches.index(m) for _,d,m,v in line]
    openings = set()
    for seed in range(4310, 4326):
        p = E.make_plan("country train beat instrumental with banjo, acoustic guitar and fiddle",
                        seed=seed, length="auto_song")
        assert p["sounds"]["melody"] == "live:banjo"
        ev, _ = E.arrange(p)
        verse = notes(ev, "melody", next(sections(p, "Verse")))
        first = [n for n in verse if n[0] < 16]
        assert 3 <= len(first) <= 5
        assert fingering(first) == fingering(p["melody"][:len(first)])
        assert all(b[0]-a[0] == 2 for a,b in pairwise(first))
        openings.add(tuple(t for t,*_ in verse if t < 32))
    assert len(openings) >= 5


@pytest.mark.parametrize("title", ["Harbor lights", "Night glass", "Blacktop", "Low beams", "Crossfade"])
def test_rap_verse_keeps_the_original_vocal_windows_and_brings_back_a_different_answer(title):
    rhythms, responses = set(), set()
    for seed in range(4310, 4334):
        p = song(title, seed)
        older = original(p)
        score, _ = E.arrange(p)
        plain, _ = E.arrange(older)
        first = next(sections(p, "Verse"))
        verse = notes(score, "melody", first)
        before = notes(plain, "melody", first)
        assert {t//16 for t,*_ in verse} == {t//16 for t,*_ in before}
        assert 0 < len(verse) <= len(before)
        assert score["bass"] == plain["bass"] and score["drums"] == plain["drums"]
        rhythms.add(tuple(t for t,*_ in verse if t < 128))
        exchange = next(r for r in sections(p, "Hook") if "counter" in r[2] and r[1]-r[0] >= 128)
        assert notes(score, "melody", exchange) == notes(plain, "melody", exchange)
        responses.add(tuple(t for t,*_ in notes(score, "counter", exchange)))
    assert len(rhythms) >= 9
    assert len(responses) >= 8


@pytest.mark.parametrize("title", ["Paper moon", "Open fields", "Freight yard", "Night glass", "Blue hour"])
def test_clips_manual_notes_and_recall_keep_ownership_of_the_tune(title):
    p = song(title, 4317, swing=.45, humanize=.8)
    saved = deepcopy(p)
    score, size = E.arrange(p)
    recalled = E.deserialize_plan(E.serializable_plan(p))
    assert E.arrange(recalled)[1] == size
    assert not E.score_changes(E.arrange(recalled)[0], score)
    assert saved == p
    for part in ("melody", "counter"):
        q = dict(p, edited_parts=[part])
        assert E.arrange(q)[0][part] == E.arrange(original(q))[0][part]
        line, swing, _ = performance.perform(p, part, score[part])
        assert all(d*15/p["bpm"] >= .04499 for _,d,*_ in line)
        if not (part == "counter" and voices.active(p)):
            assert all(drums.apply_swing(t, swing)+d <= drums.apply_swing(u, swing)+.001
                       for (t,d,*_), (u,*_) in pairwise(line))
    for key in ("sketch", "reference", "instrument_clip"):
        protected = dict(p, **{key: {"enabled": True}})
        assert not songcraft.active(protected)
        assert not songcraft.active(protected, "verse_lead")
