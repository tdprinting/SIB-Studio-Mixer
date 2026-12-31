"""Synthetic phone inputs, portable substitutions and preview metadata."""
import numpy as np
import pytest
import soundfile as sf

from mobile import studio
from sib_studio.core.beatgen import engine as E


def beat():
    return E.make_plan("dark trap", length="loop", seed=27, beat_vocals=False, environment="off")


@pytest.mark.parametrize("data", [None, [], {}, {"bpm": 100}, {"bpm": None, "loop_bars": 4},
                                   {"bpm": 100, "loop_bars": 4, "sounds": None}])
def test_unrelated_json_gives_an_actionable_import_error(data, tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "TMP", tmp_path)
    with pytest.raises(ValueError, match=r"\.sibbeat\.json"):
        studio.handle({"action": "inspect", "plan": data})


def test_parked_reply_substitution_is_reported_without_changing_the_editable_beat():
    plan = beat()
    plan["sounds"]["counter"] = "synth:external"
    plan = E.voices.change(plan, "refrain")
    data = studio.data_for(plan)
    assert data["substitutions"]["counter"] == studio.portable(plan)["vocal_hook"]["sound"]
    assert data["substitutions"]["counter"] != "synth:external"
    assert data["plan"]["vocal_hook"]["sound"] == "synth:external"
    assert data["plan"]["sounds"]["counter"] == E.voices.VOICE


def test_monitor_and_note_credits_match_the_audible_substitution(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "TMP", tmp_path)
    plan = beat()
    plan["sounds"]["melody"] = "live:c5grand"
    original = E.S.portable_sound
    monkeypatch.setattr(E.S, "portable_sound",
                        lambda sid, part: "synth:piano" if sid == "live:c5grand" else original(sid, part))
    heard = studio.portable(plan)
    assert E.credits.for_plan(heard) != E.credits.for_plan(plan)
    short = np.full((480, 2), .1, np.float32)
    monkeypatch.setattr(studio.compare, "render", lambda *a, **kw: [short] * 3)
    monkeypatch.setattr(E, "audition_notes", lambda *a, **kw: short)
    studio.matched([plan] * 3, "Loop")
    studio.handle({"action": "listen", "plan": E.serializable_plan(plan), "track": "melody",
                   "notes": [[0, 2, 62, 85]]})
    for name in ["output.wav", "stereo-0.wav", "mono-1.wav", "speaker-2.wav"]:
        with sf.SoundFile(tmp_path / name) as audio:
            assert audio.comment == E.credits.for_plan(heard)
