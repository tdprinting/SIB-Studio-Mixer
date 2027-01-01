"""Short treble accents should not turn a clap, a rim shot or a held string into a bell lead."""
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.beatgen import (director, director_memory, director_register as hand, director_taste,
                                     engine, reference_music as music, study_book, take_study, workstation)


def study(**kw):
    return dict(bpm=120., style="trap", root=0, scale="minor",
                shape=dict(version=1, bars=[[5, 5, 4, 5, 0]]*16,
                           sections=[[0, 4, 0, 0], [4, 8, 1, 0], [12, 4, 2, 0]]), **kw)


def pulses(pitches, decay, *, noise=False):
    sr = 22050
    x = np.zeros(32*sr, dtype=np.float32)
    rng = np.random.default_rng(44)
    t = np.arange(round(.31*sr))/sr
    for i in range(64):
        sample = rng.normal(0, .7, len(t)) if noise else np.sin(t*2*np.pi*pitches[i % len(pitches)])
        start = round(i*sr/2)
        x[start:start+len(t)] += sample*np.exp(-t/decay)
    return x


@pytest.mark.parametrize("notes,tail,noise,want", [
    ([523, 659, 784], .05, False, True),
    ([523, 659, 784], .48, False, False),
    ([262, 330, 392], .05, False, False),
    ([784], .05, False, False),
    ([], .04, True, False)])
def test_upper_attacks_do_not_change_existing_analysis(notes, tail, noise, want):
    x = pulses(notes, tail, noise=noise)
    measured = {}
    args = (x, dict(bpm=120., offset=0.), study()["shape"], 0.)
    before = music.analyse(*args)
    assert music.analyse(*args, performance=measured) == before
    assert measured == ({"upper_touch": True} if want else {})


def test_chunk_joins_and_last_frame():
    assert not music._upper_touch([])
    for count in (1, 4, 5, 20):
        blocks = []
        centers = np.arange(count*16)*680
        samples = np.zeros(len(centers)*680, dtype=np.float32)
        assert not music._touch(samples, centers, 680., upper=blocks).any()
        assert sum(len(b[0]) for b in blocks) == count*16-1
        assert not music._upper_touch(blocks)
    assert music._strikes(np.zeros((2, 513)))[0].size == 0


@pytest.mark.parametrize("text,register", [
    ("A high bell melody", "high"), ("A lower piano lead", "low"),
    ("High octave đàn tranh theme", "high"), ("High dan tranh lead", "high"),
    ("High pitched kalimba riff", "high"), ("Low electric piano melody", "low"),
    ("A melody played in a higher register", "high"),
    ("Avoid a high bell lead", "native"), ("No high melody", "native"),
    ("High hats, lower bass and piano", None), ("high piano chords", None),
    ("Low-pass the lead", None), ("High energy hook", None)])
def test_brief(text, register):
    assert director.brief(text).get("register") == register


def test_study_upgrade_is_reversible_by_backup_without_copying_private_metadata():
    old = study()
    new = study(upper_touch=True)
    assert director_memory.guide({**new, "filename": "private.wav", "pitch": [523., 659.]}) == new
    for v in (None, False, "true", 1, [1], 42):
        assert director_memory.guide(study(upper_touch=v)) == old
    assert "upper_touch" not in director_memory.guide(dict(bpm=140, style="trap", upper_touch=True))
    box = SimpleNamespace(data=dict(guides=[old]))
    backup = study_book.export_text(box)
    upgrade = study_book.export_text(SimpleNamespace(data=dict(guides=[new])))
    assert study_book.change(box, "import", upgrade) == 1
    assert study_book.change(box, "import", backup) == 0
    assert study_book.change(box, "import", upgrade) == 0
    assert study_book.guides(box) == [new]
    assert study_book.import_text(backup) == [old]
    assert "Short high accents" in study_book.preview(new)


LOW = [(0, 5, 60, 86), (3.8, 3, 64, 75), (10, 4, 67, 80)]
HIGH = [(t, n, k+12, v) for t, n, k, v in LOW]
PLAN = dict(style="trap", sounds=dict(melody="live:vibes"))


def test_phrase_moves_as_one_and_damping_follows_the_hand():
    assert hand.place(PLAN, LOW, dict(register="high")) == HIGH
    assert hand.place(PLAN, HIGH, dict(register="low", upper_touch=True)) == LOW
    clipped = hand.place(PLAN, LOW, dict(upper_touch=True))
    assert [n[1] for n in clipped] == [1.85, 1.85, 1.18]
    assert [(t, k, v) for t, _, k, v in clipped] == [(t, k, v) for t, _, k, v in HIGH]
    assert hand.place(PLAN, LOW, dict(upper_touch=True, gate="ring")) == HIGH
    assert hand.place(PLAN, LOW, dict(upper_touch=True, hold_first=True)) == HIGH
    assert hand.place(PLAN, LOW, dict(upper_touch=True, register="native")) is LOW
    assert hand.place(PLAN, LOW, dict(upper_touch=True, keep=True)) is LOW
    wide = LOW+[(15, 2, 74, 78)]
    assert hand.place(PLAN, wide, dict(register="high")) is wide
    assert hand.place(PLAN, LOW, dict(register="low")) is LOW


@pytest.mark.parametrize("locked", [
    dict(style="country"), dict(design=dict(keyboard_ranges=True)), dict(density="original"),
    dict(instrument_clip=True), dict(songbook=True), dict(sketch=True), dict(vocal_fit=True),
    dict(vocal_hook=True), dict(sounds=dict(melody="live:flute")), dict(edited_parts=["melody"]),
    dict(custom_sections=[1]), dict(reference=True)])
def test_protect_the_performance(locked):
    plan = {**PLAN, **locked}
    assert hand.place(plan, LOW, dict(register="high", upper_touch=True)) is LOW
    score = dict(drums=[], chords=[], bass=[], counter=[], melody=HIGH)
    assert "register" not in director_taste.describe(plan, score, 64)
    assert director_taste.describe(PLAN, score, 64)["register"] == 2


def test_from_an_editable_song_uses_only_audible_short_notes(monkeypatch):
    plan, = workstation.compose(False, director="pulse", reference=study(), palette="session",
                                idea="Full trap song. Four note piano hook.", length="auto_song",
                                sounds=dict(melody="live:grand"), seed=3803)
    score, bars = engine.arrange(plan)
    assert bars == 16 and hand.eligible(plan)
    monkeypatch.setattr(engine, "arrange", lambda p: (score, bars))
    score["melody"] = [(4*i, 1.1, 72+4*(i%2), 93) for i in range(4*bars)]
    assert take_study.read(plan)["upper_touch"]
    assert not take_study.read(plan, mutes={"melody"}).get("upper_touch")
    score["melody"] = [(t, 4, k, v) for t, _, k, v in score["melody"]]
    assert not take_study.read(plan).get("upper_touch")
