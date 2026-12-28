"""Tests for the 1.2 features: beat library, project browser, writing help, checklist, pitch editing."""
import os
import sys
import tempfile
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sib_studio.core import beats, projects, writing, checklist, pitch_edit as E, pitch as P
from sib_studio.core.audio_io import save_audio
from sib_studio.core.project import Project

SR = 44100


def _sung(notes, dur=0.5, vib=0.0):
    out = []
    for m in notes:
        t = np.arange(int(SR * dur)) / SR
        f = 440 * 2 ** ((m + vib * np.sin(2 * np.pi * 5.5 * t) - 69) / 12)
        ph = 2 * np.pi * np.cumsum(f) / SR
        out += [0.3 * (np.sin(ph) + 0.4 * np.sin(2 * ph)), np.zeros(int(SR * 0.08))]
    return np.concatenate(out).astype(np.float32)


def test_beat_library_roundtrip(monkeypatch):
    with tempfile.TemporaryDirectory() as d:
        monkeypatch.setenv("APPDATA", d)
        src = os.path.join(d, "my beat.wav")
        t = np.arange(SR * 4) / SR
        kick = (np.sin(2 * np.pi * 60 * t) * (np.mod(t, 0.5) < 0.08)).astype(np.float32)
        save_audio(src, kick, SR)
        meta = beats.add_beat(src, name="Test Beat", producer="Me", tags=["dark"])
        assert meta["name"] == "Test Beat" and os.path.isfile(beats.audio_path(meta))
        assert beats.is_library_file(beats.audio_path(meta))
        assert [m["name"] for m in beats.list_beats(search="dark")] == ["Test Beat"]
        assert beats.list_beats(search="nothing-matches") == []
        beats.delete_beat(meta["id"])
        assert beats.list_beats() == []


def test_key_fit():
    assert beats.key_fit(0, "Major", 0, "Major")
    assert beats.key_fit(9, "Minor", 0, "Major")        # relative minor
    assert not beats.key_fit(1, "Major", 0, "Major")


def test_project_summary():
    with tempfile.TemporaryDirectory() as d:
        p = Project("Song A", folder=os.path.join(d, "Song A"))
        p.title = "Song A"
        p.lyrics = {"text": "[Hook]\nline one here\nline two there", "concept": "test"}
        p.save()
        found = projects.find_projects([d])
        assert len(found) == 1
        s = projects.summarize(found[0])
        assert s["title"] == "Song A"
        assert projects.status_line(s)


def test_writing_rhymes_and_ideas():
    text = "[Verse]\nI been on the grind all night\nStacking up my paper till the"
    tgt, _line = writing.rhyme_target(text, 2, "Previous line")
    assert tgt == "night"
    words = [w for w, *_ in writing.ranked_rhymes("night", limit=30)]
    assert "light" in words or "right" in words
    sg = writing.suggestions("came up from nothing, money and loyalty", text, 2)
    assert sg["themes"] and sg["target"] == "night"


def test_checklist_progress():
    with tempfile.TemporaryDirectory() as d:
        p = Project("S", folder=os.path.join(d, "S"))
        st = checklist.status(p)
        assert st["done"] == 0 and st["next"]["step"].id == "beat"
        checklist.set_tick(p, "beat", True)
        assert checklist.status(p)["next"]["step"].id != "beat"
        checklist.set_tick(p, "beat", None)
        assert checklist.status(p)["next"]["step"].id == "beat"


def test_tune_styles():
    for name in E.STYLE_ORDER:
        assert E.matching_style(E.style_params(name)) == name
    hard, soft = E.strength_to_params(100), E.strength_to_params(0)
    assert hard["retune_ms"] == 0 and soft["retune_ms"] > 40


def test_note_editing_fixes_pitch():
    x = _sung([57.3, 59.7, 61.8, 57.0], vib=0.3)
    tr = P.detect_pitch(x, SR)
    notes = E.segment_notes(tr)
    assert len(notes) == 4
    E.snap_targets(notes, 0, "Chromatic", 1.0)
    for nt in notes:
        nt.vibrato = 0.2
    y = E.render(x, SR, tr, notes)
    tr2 = P.detect_pitch(y, SR)
    m = tr2.midi()
    for nt in notes:
        sel = (tr2.times > nt.t0 + 0.08) & (tr2.times < nt.t1 - 0.08)
        assert abs(np.nanmedian(m[sel]) - nt.target) < 0.12


def _two_track_song():
    from sib_studio.core.project import Clip
    p = Project("Mix", folder=tempfile.mkdtemp(), sr=SR)
    p.master_fx = []
    t = np.arange(SR) / SR
    for name, f, kind in (("Vox", 330, "vocal"), ("Beat", 110, "beat")):
        tr = p.add_track(name, kind)
        tr.fx = []
        fid = p.pool.add_array(np.stack([np.sin(2 * np.pi * f * t) * 0.2] * 2, 1).astype(np.float32), name)
        tr.clips.append(Clip(fid, 0, len(t), 0, name=name))
    return p


def test_sends_are_post_fader():
    p = _two_track_song()
    v = p.tracks[0]
    v.sends["reverb"] = 0.0
    tail = lambda m: float(np.sqrt(np.mean(m[SR + SR // 4:] ** 2)))
    loud = tail(p.mixdown())
    v.volume_db = -30.0
    assert tail(p.mixdown()) < loud * 0.1             # turning the vocal down turns its reverb down too


def test_wet_stems_add_up_to_the_mix():
    p = _two_track_song()
    p.tracks[0].sends["reverb"] = -6.0
    p.tracks[0].pan, p.tracks[1].volume_db = -0.4, -3.0
    p.add_track("Muted", "vocal").mute = True
    mix = p.mixdown(master=False)
    stems = dict(p.stems())
    assert "Muted" not in stems and any("bus" in k.lower() for k in stems)
    total = sum(stems.values())
    assert np.abs(total - mix).max() < 1e-4


def test_live_checkpoints_match_a_fresh_render():
    """Re-rendering after a knob change starts from a saved checkpoint; the result must be bit-identical."""
    from sib_studio.core.project import Clip
    rng = np.random.default_rng(3)
    x = (rng.standard_normal((3 * SR, 2)) * 0.05).astype(np.float32)

    def song():
        p = Project("Live", folder=tempfile.mkdtemp(), sr=SR)
        p.master_fx = []
        t = p.add_track("Lead", "vocal")
        fid = p.pool.add_array(x.copy(), "v")
        t.clips.append(Clip(fid, 0, len(x), 0, name="v"))
        return p, t

    p, t = song()
    p.render_track(t)
    eq = next(e for e in t.fx if e["id"] == "eq")
    k = next(k for k in eq["params"] if "gain" in k.lower())
    for g in (3.0, -2.0):
        eq["params"][k] = g
        p.invalidate(t)
        _, y = p.render_track(t)
        assert p._stage_cache.get(t.id)                       # a checkpoint was kept for the edited effect
        q, u = song()
        u.fx = [dict(e, params=dict(e["params"])) for e in t.fx]
        _, ref = q.render_track(u)
        assert np.array_equal(y, ref)
    # the quick window preview lines up with the full render
    _, y = p.render_track(t)
    s0, w = p.render_track_window(t, SR, 2 * SR)
    assert s0 == SR and len(w) == SR
    assert np.sqrt(np.mean((w - y[SR:2 * SR]) ** 2)) < 0.05 * np.sqrt(np.mean(y[SR:2 * SR] ** 2))
