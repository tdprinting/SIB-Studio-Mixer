"""Clock, voicing and opt-in checks for one automatic keyboard player."""
from copy import deepcopy
import json

import pytest

from sib_studio.core.beatgen import (
    arrangement, director_band, drums, engine, keys_player, producer, session, workstation,
)


def _fixture(kind="jazz", sound="live:stage73", *, root=7, role="Intro", swing=0.):
    # A written, diatonic neighbour between the minor third and root.
    shape = [(0, 1.6, 63+root, 83), (2, 2., 62+root, 67), (6, 3.5, 60+root, 80)]
    if kind != "riff":
        shape = [(0, 4., 55+root, 81), (6, 4., 60+root, 78)]
    p = dict(seed=141, style="boombap" if kind == "soul" else "trap", swing=swing,
             bpm=101, root=root, scale="minor", length="auto_song", density="balanced", loop_bars=4,
             melody=[(t+16*j, duration, m, v) for j in range(4) for t, duration, m, v in shape],
             counter=[], sounds=dict(chords=sound, melody="live:grand", counter="live:sax"),
             design=dict(song_pocket=1, session_touch=1, swing_division=8),
             director=dict(version=1, mode="space", theme=["skip", "fall", len(shape)],
                           staging=dict(version=1, kind="handoff", cues=[[0, 4, "keys"]])))
    d = p["director"]
    if kind == "jazz":
        d["signature"] = "jazz"
    if kind == "riff":
        d["riff"] = 1
    director_band.configure(p, {})
    chart, rows = [], []
    for i in range(4):
        pc = (root+([0, 3, 5, 7][i] if kind == "soul" else 0)) % 12
        guide = [(pc+10) % 12] if kind == "jazz" else [(pc+2) % 12] if i == 3 and kind == "riff" else []
        chord = {pc, (pc+3) % 12, (pc+7) % 12, *guide}
        bar = arrangement.Bar(role, 0, i, 4, False, False, .9, 16, tuple(guide), pc, True, i)
        chart.append((bar, chord, {"chords", "melody", "bass"}))
        rows.append([2, 2, 2, 2, 2, 16])
    return p, chart, rows


def _player(p, chart, rows):
    source = director_band._by_bar(p["melody"], p["loop_bars"])
    return keys_player.prepare(p, chart, rows, source, drums.swing_for(p))


def _hands(fixture):
    p, chart, rows = fixture
    write = _player(p, chart, rows)
    last = None
    for (bar, chord, _), row in zip(chart, rows):
        # A muted melody is still present in the score before staging.
        front = [(0, 13, m) for m in range(55, 71)]
        notes, last = write(bar, chord, [], front, last, row[-1])
        yield notes


@pytest.mark.parametrize("brief", [
    "Rolling keys", "Piano arpeggios", "Short clipped Stage 73 chords", "Organ stabs", "A one-chord vamp",
])
def test_an_explicit_hand_or_chart_keeps_its_original_performance(brief):
    plan, _, _ = _fixture()
    assert plan["director"]["band"]["comping"] == 1
    plan["idea"] = brief
    director_band.configure(plan, {})
    assert "comping" not in plan["director"]["band"]
    assert plan["director"]["band"]["performance"] == 1


def test_pins_manual_notes_and_legacy_versions_do_not_opt_in():
    plan, chart, rows = _fixture()
    for key in ("player_edits", "section_parts", "manual_comp", "chord_request", "keyboard_ranges", "omit_colors"):
        assert _player(dict(plan, design=dict(plan["design"], **{key: 1})), chart, rows) is None
    for part in ("bass", "melody", "counter", "chords"):
        assert _player(dict(plan, edited_parts=[part]), chart, rows) is None
    assert _player(dict(plan, fixed_harmony=True), chart, rows) is None
    assert _player(dict(plan, director=dict(plan["director"], preserve=1)), chart, rows) is None
    for marker in (0, True, None, 2):
        plan["director"]["band"]["comping"] = marker
        assert _player(plan, chart, rows) is None
    plan["director"]["band"].pop("comping")
    assert _player(plan, chart, rows) is None
    tape, _, _ = _fixture(sound="synth:tapekeys")
    assert "comping" not in tape["director"]["band"]


def test_jazz_voices_the_seventh_and_leaves_the_end_of_the_phrase_to_the_answer():
    fixture = _fixture()
    line = list(_hands(fixture))
    grip = [n for n in line[0] if n[0] < .25]
    assert len(grip) == 3 and {n[2] % 12 for n in grip} >= {5, 10}
    assert grip[-1][3] > grip[0][3]
    assert len([n for n in line[0] if 6 <= n[0] < 6.2]) == 2
    assert 1 <= line[1][0][0]-16 <= 2
    assert max(t+d-48 for t, d, *_ in line[3]) < 6
    p, chart, rows = fixture
    p["melody"][1] = (8, 3., 67, 76)
    assert any(8 <= n[0] < 8.2 for n in next(_hands(fixture)))


def test_full_intro_holds_a_lower_finger_and_answers_once_before_the_next_bar():
    fixture = _fixture()
    p, chart, rows = fixture
    dry = list(_hands(fixture))
    p["director"]["prelude"] = [4, 4, 2, 2]
    full = list(_hands(fixture))
    assert full[0][0][1] >= 9 and full[0][0][1] > dry[0][0][1] + 3.
    assert len([n for n in full[0] if n[0] >= 11]) == 1
    assert not any(n[0] >= 48+11 for n in full[-1])
    assert all(t+d <= i*16+15.82 for i, hand in enumerate(full) for t, d, *_ in hand)
    for cue in ("staccato intro", "short chords", "a dry piano"):
        assert list(_hands((dict(p, idea=cue), chart, rows))) == dry
    for brief in ([3, 4, 2, 2], [4, 2, 2, 2], [4, 4, 2, 1]):
        p["director"]["prelude"] = brief
        assert list(_hands(fixture)) == dry


def test_the_exposed_riff_keeps_the_saved_passing_note_and_never_rewrites_the_lead():
    fixture = _fixture("riff")
    p, chart, rows = fixture
    before = deepcopy(p)
    result = list(_hands(fixture))
    for line in result[:2]:
        assert [(t % 16, m) for t, d, m, _ in line if m >= 67] == [(0, 70), (2, 69), (6, 67)]
        assert max(v for t, _, m, v in line if m < 67) < min(v for t, _, m, v in line if m >= 67)
    assert p == before
    # A passing pitch must come from the actual score and resolve on this chord.
    p["melody"][1] = (2, 2., 68, 68)
    bar, pcs, _ = chart[0]
    assert _player(p, chart, rows)(bar, pcs, [], [], None, 16) is None


@pytest.mark.parametrize("sound", ["live:fmkeys", "live:organ", "live:drawbar"])
def test_connected_voicings_and_a_shorter_verse_leave_the_drums_room(sound):
    intro = list(_hands(_fixture("soul", sound)))
    assert all(len([t for t, *_ in line if t % 16 < .2]) == 3 for line in intro)
    tops = [max(m for t, _, m, _ in line if t % 16 < .2) for line in intro]
    assert max(abs(x-y) for x, y in zip(tops, tops[1:])) <= 5
    assert all(max(n[1] for n in line) > 13 for line in intro)
    verse = list(_hands(_fixture("soul", sound, role="Verse")))
    assert max(n[1] for line in verse for n in line) < 9
    assert sum(map(len, verse)) < sum(map(len, intro))


def test_rests_breaks_and_active_players_are_real_constraints():
    p, chart, rows = _fixture()
    bar, chord, _ = chart[0]
    p["director"]["breaks"] = [[0, 1]]
    assert _player(p, chart, rows)(bar, chord, [], [], None, 16) is None
    p["director"].pop("breaks")
    p["director"]["staging"]["cues"] = []
    voice = _player(p, chart, rows)
    assert voice(bar, chord, [], [], None, 3) is None
    front = [(0, 12, 63)]
    bass = [(0, 3, 31), (5, 8, 52)]
    line, _ = voice(bar, chord, bass, front, None, 8)
    for t, dur, m, _ in line:
        assert abs(m-63) not in (0, 1, 13)
        assert m >= 58 or t+dur <= 5 or t >= 8
        assert t+dur < 8


def test_the_score_writer_respects_a_muted_bar_a_solo_and_an_empty_seat():
    class Lead(list):
        solos = {2}

    p, chart, rows = _fixture()
    out = dict(chords=[(16*i, 4., 55, 71) for i in range(4)], counter=[], bass=[], melody=Lead(p["melody"]))
    rows[1][2] = 0
    chart[3][2].discard("chords")
    before = out["chords"][:]
    director_band.play(p, out, chart, rows)
    assert len([n for n in out["chords"] if n[0] < 16]) > 1
    assert [n for n in out["chords"] if n[0] >= 16] == before[1:]


def test_guide_and_swing_clock_in_all_keys():
    for kind in ("jazz", "soul"):
        for pc in range(12):
            p, chart, rows = fixture = _fixture(kind, root=pc, swing=.32)
            rows[2][-1] = 9
            sw = drums.swing_for(p)
            for i, notes in enumerate(_hands(fixture)):
                bar, chord, _ = chart[i]
                assert 1 < len(notes) <= 6
                assert set(bar.guides) <= {m % 12 for _, _, m, _ in notes} <= chord
                spans = [(drums.apply_swing(t-16*i, sw), dur, m) for t, dur, m, _ in notes]
                for t, dur, m in spans:
                    assert 0 < dur and 0 <= t < t+dur < rows[i][-1] and 45 <= m <= 74
                    ringing = [pitch for start, d, pitch in spans if start <= t < start+d]
                    assert len(ringing) <= 3 and len(set(ringing)) == len(ringing)


@pytest.mark.skipif(not session.installed(), reason="Session players required")
def test_preview_and_reopen_use_the_same_keyboard_score():
    p, = workstation.compose(False, style="trap", seed=607132, bpm=105, length="auto_song", root=7,
                             scale="minor", director="space", beat_vocals=False, environment="off",
                             idea="Full trap. Three note falling one-bar piano riff. Grand piano lead, Stage 73 chords.")
    assert p["director"]["band"]["comping"] == 1
    saved = engine.serializable_plan(p)
    before = engine.arrange(p)
    assert engine.serializable_plan(p) == saved
    assert before == engine.arrange(engine.deserialize_plan(json.loads(json.dumps(saved))))
    assert producer._preview(p, ranking=True) == producer._preview(p)
