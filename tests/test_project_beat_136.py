"""Reopen a performance, including Director edits, without substituting the printed backing."""
from copy import deepcopy
from pathlib import Path
import json

import numpy as np
import pytest

from mobile import studio
from sib_studio.core.beatgen import director_moves, engine, flow_coach, project_beat, workstation
from sib_studio.core.project import Clip, Project, UndoStack


@pytest.fixture(scope="module")
def take():
    plan, = workstation.compose(False, idea="Late night trap with clean guitar replies", director="auto",
                                seed=4391, length="auto_song", beat_vocals=False)
    return director_moves.apply(plan, "Lower bass 2 dB in the first hook")


def test_full_document_timeline_editor_and_phone_stay_in_sync(tmp_path, take):
    p = Project("Side door", 44100, folder=str(tmp_path))
    p.bpm = take["bpm"]
    track = p.add_track("Beat", "beat")
    key = p.pool.add_array(np.zeros((1000, 2), np.float32), "Backing")
    track.clips.append(Clip(key, 0, 1000))
    p.beat_flow = flow_coach.bind(flow_coach.snapshot(take), [key])
    p.lyrics.update(text="[Hook]\nJust two notes", timings={"1": 0})
    p.beat_plan = project_beat.capture(take)
    assert p.beat_plan and p.beat_plan == engine.serializable_plan(take)
    p.save()
    q = Project.open(p.saved_path)
    opened = project_beat.restore(q)
    assert opened["directions"] == take["directions"]
    phone = studio.read_plan(json.loads(Path(p.saved_path).read_text(encoding="utf8"))["beat_plan"])
    assert engine.arrange(take) == engine.arrange(opened) == engine.arrange(phone)
    assert flow_coach.project_map(q) == flow_coach.clean_snapshot(flow_coach.snapshot(phone))
    before = deepcopy(q.to_dict())
    opened["sounds"]["melody"] = "synth:bell"
    opened["directions"]["moves"].clear()
    assert q.to_dict() == before
    stack = UndoStack(q)
    stack.push()
    q.beat_plan = None
    q.lyrics["text"] += "\nAnother line"
    stack.do_undo()
    assert project_beat.restore(q)["directions"] == take["directions"]
    assert q.lyrics["text"].endswith("Another line")
    stack.do_redo()
    assert q.beat_plan is None and "beat_plan" not in q.to_dict()


@pytest.mark.parametrize("extra", [
    dict(instrument_clip={"audio":"do not include"}), dict(reference={"samples":np.ones(20)}),
    dict(embedded_kit={"audio":"hidden"}), dict(kit_source={"path":"private"}),
    dict(idea="é"*300000), dict(_audition={"first":0}), dict(_fallbacks={"melody":["a", "b"]}),
    dict(sounds={"drums":"kit:ref"})])
def test_no_source_audio_or_unreliable_player_is_silently_saved(take, extra):
    p = dict(take, **extra)
    assert project_beat.capture(p) is None
    assert project_beat.stored(p) is None


def test_damaged_or_old_optional_score_does_not_block_open(tmp_path, take, monkeypatch):
    invalid = dict(project_beat.capture(take), bpm=0)
    path = tmp_path/"Test.sibproj"
    path.write_text(json.dumps(dict(name="Test", beat_plan=invalid, lyrics={"text":"Stay here"})), encoding="utf8")
    monkeypatch.setattr(engine, "render_mix", lambda *a: pytest.fail("Unrequested render"))
    p = Project.open(path)
    assert p.lyrics["text"] == "Stay here"
    with pytest.raises(ValueError):
        project_beat.restore(p)
    p.load_state({"name":"Earlier version"})
    assert p.beat_plan is None
    with pytest.raises(ValueError):
        project_beat.restore(p)
