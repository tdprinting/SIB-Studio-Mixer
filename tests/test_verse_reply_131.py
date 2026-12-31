"""A verse can breathe while carrying its pulse into beat four."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import arrangement, song_pocket, workstation


def _fixture():
    plan = workstation.compose(False, idea="boom bap with double bass and acoustic guitar", style="boombap",
                               bpm=87, swing=.28, seed=75393, length="auto_song")[0]
    plan["rhythm"] = dict(plan["rhythm"], sub=False, fills="auto", bass="auto")
    chart = []
    out = {"drums": [], "bass": []}
    for i in range(8):
        root = 36 if i < 4 else 34
        bar = arrangement.Bar("Verse", 0, i, 8, False, False, .8, 16, root_pc=root % 12)
        chart.append((bar, {root % 12}, {"drums", "bass"}))
        for step in ((0, 10) if i == 3 else (0,) if i % 2 else (0, 3)):
            out["drums"].append((16*i+step, "kick", 100))
            out["bass"].append((16*i+step, 3., root, 87, None))
        for step in (4, 12):
            out["drums"].append((16*i+step, "snare", 96))
        for step in (0, 8, 10.1) if i >= 4 else (0, 8):
            out["drums"].append((16*i+step, "hat", 50))
    out["drums"].sort()
    return plan, chart, out


def test_answer_borrows_late_kick_and_swing_from_the_same_player():
    plan, chart, out = _fixture()
    before = deepcopy(out)
    song_pocket.arrange(plan, out, chart)
    for i in (1, 3, 5):
        assert [(t % 16, m) for t, _, m, *_ in out["bass"] if t//16 == i] == [
            (0, 36 if i < 4 else 34), (10, 36 if i < 4 else 34)]
        assert [t % 16 for t, k, _ in out["drums"] if t//16 == i and k == "kick"] == [0, 10]
        hats = [t % 16 for t, k, _ in out["drums"] if t//16 == i and k == "hat"]
        assert hats == pytest.approx([0, 8, 10.1])
    for part in out:
        assert [row for row in out[part] if row[0] >= 112] == [row for row in before[part] if row[0] >= 112]
    assert [row for row in out["drums"] if row[1]=="snare"] == [
        row for row in before["drums"] if row[1]=="snare"]


def test_no_invented_pickup_no_duplicate_backbeat_and_no_written_bass_change():
    plan, chart, template = _fixture()
    for option in ("absent", "snare", "edits", "fills", "spacious"):
        out = deepcopy(template)
        p = deepcopy(plan)
        if option == "absent":
            out["drums"].remove((58, "kick", 100))
        elif option == "snare":
            out["drums"].append((26, "snare", 92))
            out["drums"].sort()
        elif option == "edits":
            p["edited_parts"] = ["bass"]
        elif option == "fills":
            p["rhythm"]["fills"] = "off"
        else:
            p["density"] = "open"
        song_pocket.arrange(p, out, chart)
        assert not any(note[0] == 26 for note in out["bass"])
        if option == "edits":
            assert out["bass"] == template["bass"]
        else:
            assert not any(t == 26 and k == "kick" for t, k, _ in out["drums"])
