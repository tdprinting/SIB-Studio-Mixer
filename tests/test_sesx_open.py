"""Audition .sesx files open like SIB projects: imported once into SIB's own copy, then reopened from it."""
import os
import time

import numpy as np

from sib_studio.core import audition, audition_import
from sib_studio.core.audio_io import save_audio
from sib_studio.core.project import Project

SR = 44100


def _session(tmp_path):
    t = np.arange(SR * 3) / SR
    save_audio(str(tmp_path / "beat.wav"), np.stack([np.sin(2 * np.pi * 110 * t)] * 2, 1).astype(np.float32) * 0.3, SR)
    save_audio(str(tmp_path / "v.wav"), (0.2 * np.sin(2 * np.pi * 220 * t)).astype(np.float32), SR)
    p = Project("Song", SR, folder=str(tmp_path / "src"))
    p.import_audio_to_track(str(tmp_path / "beat.wav"), p.add_track("Beat", "beat"))
    p.import_audio_to_track(str(tmp_path / "v.wav"), p.add_track("Lead", "vocal", "Lead"))
    return audition.export_session(p, str(tmp_path / "aud"), "both", False)


def test_sesx_opens_like_a_project_and_keeps_sib_edits(tmp_path, monkeypatch):
    monkeypatch.setattr(audition_import, "default_projects_dir", lambda: str(tmp_path / "projects"))
    ses = _session(tmp_path)
    assert audition_import.session_state(ses) == "new"
    p, report = audition_import.open_session(ses)
    assert report and len(p.tracks) >= 2 and os.path.isfile(p.saved_path)
    assert audition_import.session_state(ses) == "current"
    # edit in SIB, save, reopen the .sesx: SIB's copy comes back (no re-import)
    p.tracks[0].volume_db = -7.5
    p.save()
    q, report2 = audition_import.open_session(ses)
    assert report2 is None and q.tracks[0].volume_db == -7.5


def test_session_saved_in_audition_later_can_be_reimported_without_losing_the_old_copy(tmp_path, monkeypatch):
    monkeypatch.setattr(audition_import, "default_projects_dir", lambda: str(tmp_path / "projects"))
    ses = _session(tmp_path)
    p, _ = audition_import.open_session(ses)
    future = time.time() + 60
    os.utime(ses, (future, future))                      # "saved in Audition" after SIB's copy
    assert audition_import.session_state(ses) == "changed"
    q, report = audition_import.open_session(ses, reimport=True)
    assert report
    olds = [d for d in os.listdir(tmp_path / "projects") if "(old " in d]
    assert len(olds) == 1                                   # previous SIB copy kept, renamed
