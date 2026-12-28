import numpy as np
import pytest

from sib_studio.core.effects import new_instance, sanitize_instance
from sib_studio.core.fx_audition import render_preview
from sib_studio.core.project import Project, UndoStack


def test_detector_choices_follow_timing_mute_and_automation(tmp_path):
    sr = 8000
    p = Project("Routing", sr=sr, folder=str(tmp_path))
    beat = p.add_track("Beat", "beat")
    lead = p.add_track("Lead", role="Lead")
    adlib = p.add_track("Ad-lib", role="Ad-lib")
    for t, start, length in ((beat, 0, sr * 2), (lead, 0, sr), (adlib, sr, sr)):
        p.add_clip_from_array(t, np.full(length, 0.4, np.float32), start)
        t.fx = []
    duck = new_instance("sidechain_duck", amount_db=-12, release_ms=60, detector_source="lead")
    beat.fx = [duck]
    first = sr // 2
    second = sr + first
    off, y = p.render_track(beat)
    assert off == 0 and y[first, 0] < 0.12 and y[second, 0] > 0.37
    assert p.is_render_fresh(beat)
    lead.automation = [(0, -60)]
    assert not p.is_render_fresh(beat)
    assert p.render_track(beat)[1][first, 0] == pytest.approx(0.4)
    duck["params"]["detector_source"] = f"track:{adlib.id}"
    y = p.render_track(beat)[1]
    assert y[first, 0] == pytest.approx(0.4) and y[second, 0] < 0.12
    detector = render_preview(p, "track", beat, beat.fx, 0, (sr, sr * 2)).buffers[2]
    assert detector[first, 0] == pytest.approx(0.4)
    adlib.mute = True
    assert not p.is_render_fresh(beat)
    assert p.render_track(beat)[1][second, 0] == pytest.approx(0.4)
    duck["params"]["detector_source"] = f"track:{beat.id}"
    np.testing.assert_allclose(p.render_track(beat)[1][:sr * 2], 0.4)


def test_detector_slots_can_use_distinct_tracks_and_survive_project_reload(tmp_path):
    p = Project("Distinct routes", sr=8000, folder=str(tmp_path))
    a, b, c = [p.add_track(name) for name in ("Lead", "Second", "Target")]
    for t in (a, b, c):
        t.fx = []
        p.add_clip_from_array(t, np.full(p.sr, (0.25 if t is a else 0.35), np.float32), 0)
    c.fx = [new_instance("beat_carve", detector_source=f"track:{a.id}"),
            new_instance("sidechain_duck", detector_source=f"track:{b.id}")]
    path = p.save()
    revived = Project.open(path)
    ctx = revived.effect_context(revived.track(c.id).fx, 0, p.sr, exclude_track=c.id)
    np.testing.assert_allclose(ctx["detector_sources"][f"track:{a.id}"], 0.25)
    np.testing.assert_allclose(ctx["detector_sources"][f"track:{b.id}"], 0.35)
    revived.tracks.remove(revived.track(a.id))
    ctx = revived.effect_context(revived.track(c.id).fx, 0, p.sr, exclude_track=c.id)
    assert ctx["detector_sources"][f"track:{a.id}"] is None
    assert sanitize_instance({"id": "beat_carve"})["params"]["detector_source"] == "vocals"


def test_send_envelope_overrides_base_and_invalidates_stems(tmp_path):
    sr = 8000
    p = Project("Send envelope", sr=sr, folder=str(tmp_path))
    t = p.add_track("Vocal")
    t.fx = []
    t.pan = 1
    t.volume_db = -6
    p.add_clip_from_array(t, np.full(sr, .5, np.float32), 300)
    p.sends["delay"]["fx"] = []
    undo = UndoStack(p)
    undo.push("Delay send automation")
    t.set_envelope("delay", [(300, -60), (1000, 0), (2000, 0), (3000, -60)])
    assert p.send_contributors("delay") == [t]
    off, wet = p.render_send("delay")
    assert off == 0 and wet[300, 0] == 0 and wet[1300, 0] == pytest.approx(.5 * 10**(-6/20))
    assert wet[3000, 0] == 0
    np.testing.assert_array_equal(wet[:, 0], wet[:, 1])
    assert any("delay" in name.lower() for name, _ in p.stems())
    assert p.is_send_fresh("delay")
    reopened = Project.open(p.save())
    assert reopened.track(t.id).send_automation == {"delay": [[300, -60], [1000, 0], [2000, 0], [3000, -60]]}
    reopened_wet = reopened.render_send("delay")[1]
    np.testing.assert_array_equal(reopened_wet, wet)
    t.set_envelope("delay", [(0, -60)])
    assert not p.is_send_fresh("delay") and not p.send_contributors("delay")
    undo.do_undo()
    assert not p.track(t.id).send_automation
