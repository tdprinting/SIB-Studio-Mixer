"""The keyboard's answer must fit an existing rest on the performed clock."""
from copy import deepcopy
from dataclasses import replace
import json

import pytest

from sib_studio.core.beatgen import (
    arrangement, director_jazz as jazz, director_moves, drums, engine, producer, session, theory, workstation,
)


def _plan():
    return dict(idea="Swinging jazz piano lead, stage 73 chords and tenor sax replies.",
                director=dict(version=1, signature="jazz"), design=dict(manual_answer=1),
                root=7, scale="minor", seed=719, length="auto_song", swing=.18, bpm=91,
                sounds=dict(chords="live:stage73", melody="live:grand", counter="live:sax"),
                melody=[(4, 2, 67, 86), (6, 2, 74, 78)])


def _band(p, role="Hook", visit=0):
    count = 4
    root = p["root"]
    scale = theory.scale_notes(root, p["scale"])
    third = (scale[2]-root) % 12
    low = 48+root
    chord = {root, scale[2], scale[4]}
    score = dict(drums=[], bass=[], chords=[], melody=[], counter=[])
    rows, chart = [], []
    for i in range(count):
        row = [2, 2, 2, 2, 2, 16]
        if role == "Verse":
            row[3:5] = [0, 0]
        rows.append(row)
        chart.append((arrangement.Bar(role, visit, i, count, False, False, .76, 16,
                                      root_pc=root, absolute=i), chord, set(score)))
        score["drums"].append((16*i+8, "snare", 102))
        score["bass"].append((16*i, 14, low-24, 98, None))
        score["chords"].extend([(16*i, 2, low+third, 77), (16*i, 2, low+7, 83),
                                (16*i+8, 2, low+7, 69)])
    if role == "Hook":
        score["melody"] = list(p["melody"])
        score["counter"] = [(56, 3.5, low+12+third, 68)]
    return score, chart, rows


def _extra(p, band):
    out, chart, rows = band
    old = deepcopy(out)
    jazz.apply(p, out, chart, rows)
    assert old["drums"] == out["drums"] and old["bass"] == out["bass"]
    assert all(set(old[k]) <= set(v) for k, v in out.items())
    return {k: [n for n in v if n not in old[k]] for k, v in out.items()}


def test_only_an_affirmative_brief_with_a_keyboard_is_eligible():
    p = _plan()
    for words in ("Jazzy", "Jazz piano lead", "neo soul", "Neo-Soul", "NeoSoul", "Gospel piano", "soulful keys"):
        assert jazz.requested(dict(p, idea=words))
    for words in ("reggae", "soulful boom bap", "Piano", "Jazzmaster", "no jazz piano",
                  "not jazzy", "without any neo-soul", "avoid gospel piano", "Jazz but no piano runs",
                  "Jazz but keep the hook", "Jazzy single bass, two chord vamp"):
        assert not jazz.requested(dict(p, idea=words))
    neither = dict(p, sounds=dict(p["sounds"], melody="live:guitar", chords="live:strings"))
    assert not jazz.requested(neither)
    assert not any(_extra(neither, _band(neither)).values())


def test_color_and_answer_are_diatonic_across_keys_and_resolve_on_the_real_swing_clock():
    for key in range(12):
        for scale in theory.SCALES:
            p = dict(_plan(), scale=scale, root=key, swing=.36, bpm=88 if key % 2 else 152)
            if key % 3 == 0:
                p["design"]["swing_division"] = 8
            band = _band(p)
            extra = _extra(p, band)
            tones = theory.scale_notes(key, scale)
            sw = drums.swing_for(p)
            count = sum(map(len, extra.values()))
            assert count <= 8
            for notes in extra.values():
                for t, length, pitch, level in notes:
                    assert pitch % 12 in tones and 53 <= pitch <= 81 and 0 < level < 100
                    assert length > .4 and drums.apply_swing(t % 16, sw)+length < 16
                for first, nxt in zip(notes, notes[1:]):
                    assert drums.apply_swing(first[0], sw)+first[1] < drums.apply_swing(nxt[0], sw)
            if scale in ("major", "minor", "dorian"):
                assert 2 <= len(extra["melody"]) <= 4
                assert extra["melody"][-1][2] % 12 in band[1][1][1]


def test_four_bars_pass_the_answer_on_then_leave_room_for_the_verse():
    p = _plan()
    hook = _extra(p, _band(p))
    returning = _extra(p, _band(p, visit=1))
    assert [int(t//16) for t, *_ in hook["melody"]] == [1]*4
    assert [int(t//16) for t, *_ in hook["counter"]] == [3]*2
    assert all(t+d < 56 for t, d, *_ in hook["counter"])
    assert hook["melody"] != returning["melody"]
    verse = _extra(p, _band(p, "Verse"))
    assert not (verse["melody"] or verse["counter"])
    assert 2 <= len(verse["chords"]) <= 5 and all(t < 48 for t, *_ in verse["chords"])
    for key in ("opening", "riff"):
        p["director"][key] = 3 if key == "opening" else 1
        assert not _extra(p, _band(p))["melody"]
        del p["director"][key]


def test_horn_needs_a_seat_and_a_gap_even_when_the_note_begins_on_beat_one():
    p = _plan()
    for allowed, taken in ((True, False), (True, True), (False, False)):
        out, chart, rows = _band(p)
        out["counter"] = [(48, 3, 70, 72)]
        if taken:
            out["melody"].append((52, 12, 67, 89))
        if not allowed:
            chart[3][2].remove("counter")
        horn = _extra(p, (out, chart, rows))["counter"]
        assert len(horn) == (2 if allowed and not taken else 0)
        assert all(t > 52 for t, *_ in horn)
    out, chart, rows = _band(p)
    out["counter"] = []
    p["design"] = {}
    assert not _extra(p, (out, chart, rows))["counter"]


def test_a_tie_and_an_existing_turn_leave_their_neighboring_space_intact():
    p = _plan()
    out, chart, rows = _band(p)
    out["melody"] = [(12, 19.3, 72, 80)]
    assert not [n for n in _extra(p, (out, chart, rows))["melody"] if n[0] < 32]
    out, chart, rows = _band(p, "Verse")
    out["melody"] = [(53, 2.5, 74, 80), (56, 3, 70, 79)]
    rows[3][3] = 2
    assert not [n for n in _extra(p, (out, chart, rows))["chords"] if 16 <= n[0] < 32]


def test_rest_solo_cuts_and_congestion_win():
    class Track(list):
        solos = {0}
    p = _plan()
    out, chart, rows = _band(p)
    out["melody"] = Track(out["melody"])
    rows[1][-1] = 12
    b, ch, seats = chart[2]
    chart[2] = (replace(b, cut=7), ch, seats)
    rows[3][4] = 0
    assert not any(_extra(p, (out, chart, rows)).values())
    out, chart, rows = _band(p)
    out["chords"].extend((i, 1, 62, 69) for i in range(1, 64, 2))
    assert not any(_extra(p, (out, chart, rows)).values())
    for name in ("floor", "bare", "tail", "fade"):
        p["director"]["staging"] = dict(cues=[[0, 4, name]])
        assert not any(_extra(p, _band(p)).values())


def test_saved_chart_edits_and_legacy_songs_are_authoritative():
    p = _plan()
    for key in ("manual_comp", "omit_colors", "chord_request", "player_edits", "section_parts", "omit_parts"):
        q = dict(p, design={key: 1})
        assert not any(_extra(q, _band(q)).values())
    cases = [dict(edited_parts=[k]) for k in ("melody", "counter", "chords", "bass")]
    for change in cases + [dict(director=dict(version=1)), dict(director={}), dict(custom_sections=[1]),
                           dict(fixed_harmony=True), dict(vocal_hook={"mode": "hum"}), dict(density="original")]:
        q = dict(p, **change)
        assert not any(_extra(q, _band(q)).values())


def test_the_existing_song_clock_edits_and_saved_plan_all_use_the_same_notes():
    if not session.installed():
        pytest.skip("Needs session players")
    idea = "Swinging jazz piano lead, Stage 73 chords, tenor sax replies. Room to sing."
    p = workstation.compose(False, idea=idea, style="melodic_trap", seed=934520, root=10, scale="dorian",
                            length="auto_song", beat_vocals=False, director="auto", palette="session")[0]
    assert p["director"]["signature"] == "jazz"
    frozen = json.loads(json.dumps(engine.serializable_plan(p)))
    played = engine.arrange(p)
    old = deepcopy(p)
    del old["director"]["signature"]
    baseline = engine.arrange(old)
    assert played != baseline
    assert all(played[0][k] == baseline[0][k] for k in ("drums", "bass"))
    assert engine.song_chords(p) == engine.song_chords(old)
    assert not engine.voices.active(p)
    assert producer._preview(p, ranking=True) == producer._preview(p)
    assert engine.arrange(engine.deserialize_plan(frozen)) == played
    assert engine.arrange(engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(old))))) == baseline
    muted = engine.arrange(director_moves.apply(p, "mute chords in the verse"))[0]
    start = 0
    for role, size, *_ in engine.sections(p):
        if role == "Verse":
            assert not any(start <= t//16 < start+size for t, *_ in muted["chords"])
        start += size
