"""A performer handoff uses the saved band, measured bars and real mix routes."""
from copy import deepcopy
import json

import numpy as np
import pytest

from mobile import studio
from sib_studio.core.beatgen import (compare, director_engineer as engineer, director_memory, director_moves,
                                     director_story as story, engine, producer, workstation)


def build(*, stage=None, **kwargs):
    ref = dict(bpm=142, style="trap", root=4, scale="minor",
               shape=dict(version=1, bars=[[6, 5, 5, 6, 0] for _ in range(30)],
                          sections=[[0, 4, 0, 0], [4, 10, 1, 0], [14, 8, 2, 1], [22, 8, 2, 1]]))
    if stage is not None:
        ref["staging"] = stage
    opts = dict(director="auto", seed=1023, idea="dark trap, glass hook with stage 73 chords", reference=ref)
    opts.update(kwargs)
    return workstation.compose(False, **opts)[0]


@pytest.mark.parametrize("kind,text", [
    ("handoff", "trade the melody"), ("stair", "two stage hook"),
    ("bass", "bass-led verses"), ("pulse", "keep time in the bridge"),
    ("echo", "echo the lead"), ("pluck", "strip back the chords"), ("stabs", "percussive chord stabs"),
])
def test_arcs_are_requested_and_retained(kind, text):
    p = build(idea="trap full song with a piano hook, "+text)
    assert p["director"]["staging"]["kind"] == kind
    heard = engine.arrange(p)
    assert heard == engine.arrange(engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(p)))))
    assert producer._preview(p, ranking=True) == producer._preview(p)


def test_measured_bass_and_answer_are_local_and_manual_notes_survive():
    script = dict(version=1, kind="bass", cues=[[4, 4, "floor"], [8, 4, "keys"], [18, 2, "answer"]])
    p = build(stage=script)
    assert p["director"]["staging"] == script
    q = deepcopy(p)
    del q["director"]["staging"]
    original = engine.arrange(q)[0]
    score, _ = engine.arrange(p)
    def between(events, start, end):
        return [n for n in events if start*16 <= n[0] < end*16]
    assert between(score["bass"], 4, 8)
    for bar in range(4, 8):
        if between(score["bass"], bar, bar+1):
            assert not between(score["chords"], bar, bar+1)
    assert between(score["chords"], 8, 12)
    assert between(score["counter"], 18, 20)
    assert not between(score["melody"], 18, 20)
    for lane in score:
        assert between(score[lane], 22, 30) == between(original[lane], 22, 30)
    # A grid edit cannot undo unrelated decisions.
    edited = dict(p, edited_parts=["drums"])
    assert between(engine.arrange(edited)[0]["counter"], 18, 20) == between(score["counter"], 18, 20)


def test_reject_overlapping_out_of_scope_or_unbounded_cues():
    p = build()
    for cues in ([[4, 4, "keys"], [7, 2, "answer"]], [[0, 8, "voice"]], [[1, True, "echo"]], [[29, 2, "echo"]]):
        forged = deepcopy(p)
        forged["director"]["staging"] = dict(version=1, kind="echo", cues=cues)
        with pytest.raises(ValueError):
            engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(forged))))
    safe = dict(style="trap", bpm=130, shape=dict(version=1, bars=[[5]*4+[0]]*16,
                sections=[[0, 8, 1, 0], [8, 8, 2, 1]]),
                staging=dict(version=1, kind="echo", cues=[[0, 1, "expose"]], name="personal information"))
    assert 'personal information' not in json.dumps(director_memory.guide(safe))


def test_phrase_map_uses_the_played_clock_for_partial_endings():
    p = build()
    scope = director_moves.inspect(p)["map"]
    assert len(scope["levels"]) == 30
    assert ["Verse · 5–8", 4] in scope["phrases"]
    assert ["Verse · 11–14", 10] in scope["phrases"]
    for title, first in scope["phrases"]:
        assert engineer._region(p, title)[0] == first*16
    with pytest.raises(ValueError):
        engineer.review(p, "Verse · 99–102")
    muted = director_moves.apply(p, "mute hats in the verse")
    chart = director_moves.inspect(muted)["map"]
    assert chart["levels"][:4] == scope["levels"][:4]
    assert chart["levels"][14:] == scope["levels"][14:]


def test_phone_plays_exact_last_four_even_on_an_uneven_verse(monkeypatch, tmp_path):
    p = build()
    monkeypatch.setattr(studio, "TMP", tmp_path)
    seen = []
    def monitor(plans, position, sr, **kwargs):
        assert len(plans) == 1
        seen.append(compare._region_at(plans[0], position)[0]//16)
        return [np.ones((100, 2), dtype=np.float32)*.05]
    monkeypatch.setattr(compare, "render", monitor)
    studio.handle(dict(action="audition", plan=engine.serializable_plan(p), listenMix="Verse · 11–14"))
    assert seen == [10] and (tmp_path/"output.wav").exists()

@pytest.mark.parametrize("bars", [1, 2, 3])
def test_short_section_has_its_own_preview(bars):
    p = build()
    p["custom_sections"] = [("Intro", bars, .62, {"melody", "chords", "drums", "bass"}),
                            ("Hook", 8, .96, {"drums", "bass", "chords", "melody"})]
    view = director_moves.inspect(p)["map"]
    title, start = view["phrases"][0]
    assert start == 0 and view["short"] == {"0": bars}
    expected = round(240 * bars * 24000 / p["bpm"])
    a = engineer.listen(p, title)
    assert len(a) == expected
    assert engineer.review(p, title)["detail"]
    ab = director_moves.audition(p, "lower chords 3 dB in bar 1")
    assert len(ab) == 2 * expected + round(.44 * 24000)
    assert np.any(ab[:expected] != ab[-expected:])


def test_waiting_reply_leaves_hook_landing_with_its_lead():
    from sib_studio.core.beatgen import director_score, flow_coach
    p = build(idea="Full trap song, four note vibraphone lead, stage 73 chords and clean guitar replies, "
                   "two stage hook")
    d = p["director"]
    assert d["keep_landing"] == 1
    assert d["parts"][17][3] and not d["parts"][17][4]
    old = deepcopy(p)
    del old["director"]["keep_landing"]
    cap = []
    after, n = engine.arrange(p, capture_kit=cap.append)
    before, m = engine.arrange(old)
    assert m == n == 30
    assert before["drums"] == after["drums"] and before["bass"] == after["bass"]
    def bar(take, name):
        return [t for t in take[name] if 17*16 <= t[0] < 18*16]
    assert not bar(before, "melody") and not bar(before, "counter")
    assert bar(after, "melody") and not bar(after, "counter")
    phone = studio.read_plan(json.loads(json.dumps(engine.serializable_plan(p))))
    assert engine.arrange(phone) == (after, n)
    assert flow_coach.snapshot(phone) == flow_coach.snapshot(p)
    assert producer._preview(p, ranking=True) == producer._preview(p)
    ctx, _, seats = cap[-1].chart[17]
    assert director_score.lead_finishes(p, ctx, seats, d["parts"])
    assert not director_score.lead_finishes(old, ctx, seats, d["parts"])
    for part in ("melody", "counter"):
        edited = dict(p, edited_parts=[part])
        assert not director_score.lead_finishes(edited, ctx, seats, d["parts"])
    for lane, value in ((3, 0), (4, 2), (5, 0)):
        rows = deepcopy(d["parts"])
        rows[17][lane] = value
        assert not director_score.lead_finishes(p, ctx, seats, rows)
    for value in (False, True, "yes", 2):
        with pytest.raises(ValueError, match="melody ending"):
            director_score.check(dict(d, keep_landing=value))
