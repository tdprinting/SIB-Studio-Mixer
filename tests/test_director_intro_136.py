"""The band can imply a pulse before the first kick, without touching a verse."""
from copy import deepcopy
import json

import numpy as np
import pytest

from mobile import studio
from sib_studio.core.beatgen import (brain, director_hands, director_moves, director_releases,
                                     director_score, engine, reference_intro as intro, study_book,
                                     take_study, workstation)


def guide(players="handoff", second="keys"):
    return dict(style="trap", bpm=132, root=7, scale="minor", intro=[4, 3, 2, 2],
                shape=dict(version=1, bars=[[0, 1, 1, 2, 2]]*8+[[6, 5, 5, 6, 0]]*16,
                           sections=[[0, 8, 0, 0], [8, 8, 2, 1], [16, 8, 1, 0]]),
                staging=dict(version=1, kind=players, cues=[[0, 4, "expose"], [4, 4, second]]))


def make(extra="", *, lead="live:grand", bed="live:strings", **kw):
    return workstation.compose(False, idea="Full rap beat, four note leaping theme. "+extra,
                               director="pulse", palette="session", length="auto_song",
                               reference=kw.pop("reference", guide()),
                               sounds=dict(melody=lead, chords=bed), seed=56461, **kw)[0]


@pytest.mark.parametrize("bad", [True, [1, 2], [0, 0, 0, 0], [9, 0, 0, 0], [2, True, 1, 1],
                                 [4, 3, 3, 1], [4, 3, 1, -1], [1, 8, 1, 4], "recording.mp3"])
def test_only_bounded_anonymous_counts(bad):
    assert not intro.valid(bad)
    assert "intro" not in study_book.one(dict(guide(), intro=bad))


def test_read_exposed_phrase_only_and_do_not_learn_silence():
    sr = 22050
    x = np.zeros(10*sr, np.float32)
    shape = guide()["shape"]
    clock = {"offset": 0, "bpm": 120}
    assert not intro.measure(x, clock, shape)
    for i in range(16):
        t = np.arange(round(.22*sr))/sr
        pos = round(i*.5*sr)
        x[pos:pos+len(t)] = np.sin(2*np.pi*523*t)*np.exp(-t*13)
    heard = intro.measure(x, clock, shape)
    assert intro.valid(heard) and heard[0] == 4 and heard[2:] == [2, 2]
    # The band starts after the fourth measure. Later events cannot vote.
    x[9*sr:] = .6
    assert intro.measure(x, clock, shape) == heard
    shape["bars"][1] = [7, 6, 4, 6, 0]
    assert not intro.measure(x, clock, shape)


def test_held_over_tones_count_only_when_played():
    shape = guide()["shape"]
    rows = [dict(chords=[(0, 4, 98, 16., False)], counter=[], melody=[]) for _ in range(4)]
    assert not intro.from_score(rows, shape)
    for row in rows:
        row["melody"] = [(2, 9, 90, .9, True), (3, 11, 91, .8, True), (7, 7, 78, 2., True)]
    assert intro.from_score(rows, shape) == [2, 8, 0, 0]


def test_study_upgrade_keeps_order_and_desktop_phone_play_the_same_notes(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "TMP", tmp_path)
    old = guide()
    old.pop("intro")
    book = brain.BeatBrain(str(tmp_path/"book.json"))
    assert study_book.change(book, "save", old) == 1
    newer = brain.BeatBrain(str(tmp_path/"new.json"))
    study_book.change(newer, "save", guide())
    text = study_book.export_text(newer)
    assert study_book.change(book, "import", text) == 1
    assert study_book.change(book, "import", text) == 0
    assert len(study_book.guides(book)) == 1
    g = study_book.guides(book)[0]
    assert g["intro"] == guide()["intro"]
    options = dict(idea="Full dark trap, grand piano lead and strings chords", director="pulse",
                   seed=46878, palette="session")
    phone, = studio.compose(dict(options=options, study=1, studyExpected=g), book)
    study_book.pin(options, book, 1)
    desktop, = workstation.compose(False, **options)
    assert phone["director"]["prelude"] == desktop["director"]["prelude"] == g["intro"]
    assert engine.arrange(phone) == engine.arrange(desktop)


@pytest.mark.parametrize("player,keys", [
    ("live:grand", "live:strings"), ("live:vibes", "live:stage73"),
    ("live:pizz", "live:piano"), ("live:grand", "live:grand")])
def test_only_reinforce_spaces_before_the_band(player, keys):
    p = make(lead=player, bed=keys)
    q = deepcopy(p)
    assert q["director"].pop("prelude") == [4, 3, 2, 2]
    original = engine.arrange(q)[0]
    captured = []
    played = engine.arrange(p, capture_kit=captured.append)[0]
    assert played != original
    assert played == engine.arrange(engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(p)))))[0]
    assert "intro" in take_study.read(p)
    for part in engine.PARTS:
        assert [n for n in played[part] if n[0] >= 128] == [n for n in original[part] if n[0] >= 128]
        if part in ("melody", "chords"):
            for note in played[part]:
                if note not in original[part]:
                    at, dur, pitch, v = note[:4]
                    assert 0 <= at < 128 and .1 < dur <= 16 and 25 <= v <= 99
                    assert pitch % 12 in captured[0].chart[int(at//16)][1]
        else:
            assert played[part] == original[part]
    assert not any(t < 128 for t, *_ in engine.arrange(
        director_moves.apply(p, "Mute chords in the intro"))[0]["chords"])
    for bad in ([True, 3, 2, 2], [2, 1, 1, 3], None, "x"):
        malformed = dict(p["director"], prelude=bad)
        with pytest.raises(ValueError):
            director_score.check(malformed)


def test_manual_intro_brief_and_bypasses():
    old = guide()
    old.pop("intro")
    p = make("Interlocking intro", reference=old)
    assert p["director"]["prelude"] == [4, 4, 2, 2]
    assert p["director"]["staging"]["cues"][0] == [0, 8, "expose"]
    for request in ("Sparse intro", "Keep the melody", "Hold the first note",
                    "No melodic fills", "No interlocking intro", "Solo piano intro"):
        assert "prelude" not in make(request)["director"]
    bare = make("Sparse intro")
    assert all(not row[0] and not row[1] for row in bare["director"]["parts"][:8])


def test_scratch_reply_stays_inside_bar_and_cannot_be_enabled_by_a_study():
    sr = 12000
    frames = 2*sr
    silence = np.zeros((frames, 2), dtype=np.float32)
    director_releases._intro_reply(silence, sr, frames, 0, 1)
    assert not silence.any()
    audio = silence.copy()
    audio[:1200] = .15*np.sin(2*np.pi*1450*np.arange(1200)/sr)[:, None]
    original = audio.copy()
    director_releases._intro_reply(audio, sr, frames, 0, 1)
    assert np.isfinite(audio).all() and audio[-2000:].any() and not audio[-1].any()
    assert np.array_equal(audio[:2400], original[:2400])
    p = make(lead="live:brass", bed="synth:lead")
    assert not p["director"].get("intro_cuts")
    with pytest.raises(ValueError):
        director_score.check(dict(p["director"], intro_cuts=[0, 2]))


@pytest.mark.parametrize("sr", [12000, 24000, 44100])
def test_strong_hand_retains_attack_and_body(sr):
    t = np.arange(round(.22*sr))/sr
    def test(hz):
        x = (.15*np.sin(2*np.pi*t*hz)*np.exp(-t*17)).astype("f")
        y = x.copy()
        director_hands._soften_wire(y, sr, t, round(.04*sr))
        assert abs(y).max() <= abs(x).max()
        assert x[0] == y[0] and np.array_equal(y[t>=.14], x[t>=.14])
        return np.linalg.norm(y)/np.linalg.norm(x)
    assert .55 < test(4300) < .90
    assert test(360) == 1.
