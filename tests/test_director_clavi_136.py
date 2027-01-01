"""The new keyboard catalog cannot change the notes in an old Clavisynth song."""
from copy import deepcopy
import json

import pytest

from sib_studio.core.beatgen import (
    arrangement, director_band as band, director_story as story, engine, session, workstation,
)


@pytest.mark.parametrize("marker", [None, True, 0, 2, "1", 1.0, 1])
def test_revoicing_and_stabs_share_the_clavi_opt_in(marker):
    d = dict(version=1, cadence=[1, 4, 0])
    if marker is not None:
        d["band"] = dict(clavi=marker)
    p = dict(director=d, sounds={"chords": "live:clavi"}, seed=1, swing=0)
    bar = arrangement.Bar("Verse", 0, 0, 4, False, False, .8, 16, root_pc=0, absolute=0)
    notes = [(0, 7, 60, 73), (4, 6, 67, 66)]
    chord = {0, 3, 7}
    enabled = type(marker) is int and marker == 1
    parts = dict(melody=[[]], counter=[[]], bass=[[]], chords=[list(notes)], drums=[[(8, "clap", 90)]])
    band.thirds(p, parts, [(bar, chord, set(parts))], set(), 0.)
    assert parts["chords"][0] == ([(0, 7, 60, 73), (4, 6, 63, 66)] if enabled else notes)
    for stabs in (True, False):
        parts["chords"][0] = list(notes)
        story._pulse(parts, bar, chord, stabs, 16, p, 0)
        assert (parts["chords"][0] != notes) == enabled
    assert band.supports_score(dict(p, sounds={"chords": "live:grand"}))


def test_loaded_unmarked_and_missing_bands_keep_the_pre_clavi_score(monkeypatch):
    if not session.installed():
        pytest.skip("Needs session players")
    p, = workstation.compose(False, idea="piano hook over clavinet chords", style="trap",
                             director="auto", length="auto_song", seed=5613, environment="off")
    assert p["director"]["band"]["clavi"] == 1
    assert p["sounds"]["chords"] == "live:clavi"
    for action in ("stabs", "pulse"):
        legacy = deepcopy(p)
        legacy["director"]["staging"] = dict(version=1, kind=action, cues=[[0, 4, action], [12, 4, action]])
        del legacy["director"]["band"]["clavi"]
        for omit in (False, True):
            if omit:
                del legacy["director"]["band"]
            heard = engine.arrange(legacy)
            reloaded = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(legacy))))
            assert heard == engine.arrange(reloaded)
            with monkeypatch.context() as m:
                m.setattr(band, "KEYS", tuple(k for k in band.KEYS if k != "live:clavi"))
                assert engine.arrange(legacy) == heard
