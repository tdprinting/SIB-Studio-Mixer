"""The kit can keep time over a release, including audition and full-song playback."""
from copy import deepcopy
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import (director_moves as moves, director_score, drums, engine,
                                     reference_releases as rr, director_releases as cuts,
                                     workstation)
from mobile import studio


def _ref():
    return dict(style="rage", bpm=86, root=7, half=False, scale="minor",
                shape=dict(version=1, bars=[[6, 6, 4, 6, 0]]*16,
                           sections=[[0, 4, 0, 0], [4, 8, 2, 0], [12, 4, 1, 0]]),
                releases=[[4, "hand"], [5, "hand"], [8, "hand"], [9, "hand"], [13, "bass"]])


def _song(extra="", **kwargs):
    return workstation.compose(False, seed=56773, style="rage", director="pulse", palette="session",
                               reference=kwargs.pop("reference", _ref()), length="auto_song",
                               idea="Full rap beat, punchy drums, open trumpet lead, distorted synth chords. "+extra,
                               **kwargs)[0]


@pytest.mark.parametrize("kind", ["hand", "bass", "kit"])
def test_relative_drop_over_bright_backbeat(kind):
    n, sr = 12, 80
    sub, body, top = np.ones((3, 16*n, 10), dtype="f")
    for i in (1, 5, 9):
        a = 16*i+12
        sub[a:a+4] = .027
        if kind == "hand":
            top[a+1:a+4] = .02
            body[a+1:a+4] = .12
        if kind == "kit":
            body[a:a+4] = .15
    for gain in (.003, 1., 8.):
        lesson = rr.measure(*(gain*x.reshape(-1) for x in (sub, body, top)), sr, dict(bpm=120), n)
        assert lesson == [[i, kind] for i in (1, 5, 9)]
    sub[5*16:] = 1.
    assert not rr.measure(sub.ravel(), body.ravel(), top.ravel(), sr, dict(bpm=120), n)
    assert not rr.measure(np.full(1600, np.nan), top.ravel(), body.ravel(), sr, dict(bpm=120), n)


def test_study_and_score_only_store_bounded_decisions():
    for data in (True, [], [[1, "scratch"]], [[-1, "hand"]], [[3, "bass"], [3, "bass"]],
                 [[False, "hand"]], [[15, "hand"]], [[1, {}]], [[1.2, "kit"]], [[1, "file.wav"]]):
        assert not rr.valid(data, 16)
    p = _song()
    assert p["director"]["releases"] == _ref()["releases"]
    assert engine.arrange(p) == engine.arrange(studio.read_plan(json.loads(json.dumps(engine.serializable_plan(p)))))
    broken = deepcopy(p)
    broken["director"]["releases"][0][0] = 90000
    with pytest.raises(ValueError):
        director_score.check(broken["director"])
    assert not p.get("vocal_hook") and p["ambience"]["scene"] == "off"


def test_releases_keep_backbeats_and_belong_to_the_score():
    p = _song()
    b = deepcopy(p)
    b["director"].pop("releases")
    old, _ = engine.arrange(b)
    after, _ = engine.arrange(p)
    def hands(events):
        return [n for n in events["drums"] if n[1] in director_score._HAND]
    assert hands(old) == hands(after) and hands(after)
    for t, k, _ in after["drums"]:
        i, _, step = drums._slot(t, k)
        assert i not in (4, 5, 8, 9) or step < 12 or k in director_score._HAND
    for part in ("bass", "melody", "chords", "counter"):
        for note in after[part]:
            t = drums.apply_swing(note[0], drums.swing_for(p)) if part == "bass" else note[0]
            for i in (4, 5, 8, 9):
                assert t >= (i+1)*16 or t+note[1] <= i*16+12.001
    # The user's bus fader should never recast the players.
    assert engine.arrange(moves.propose(p, "Lower chords 2 dB")[0])[0] == after


@pytest.mark.parametrize("words", ["No DJ scratches", "Without any record scratches", "No effects",
                                   "DJ scratches, dry mix", "A guitar with a scratched finish"])
def test_no_measured_study_ever_enables_a_turntable(words):
    assert not any(k.startswith("scratch") for _, k in _song(words)["director"].get("releases", ()))


@pytest.mark.parametrize("words", ["no stops", "play through", "continuous bass", "no bass gaps"])
def test_keep_playing_respects_the_artist(words):
    assert not _song(words)["director"].get("releases")


def test_sampler_uses_the_current_instrument_and_the_correct_clock():
    p = _song("DJ scratch answers")
    assert [i for i, m in p["director"]["releases"] if m.startswith("scratch")] == [4, 8]
    sr = 12000
    p["bpm"] = 120
    frames = 2*sr
    p["director"]["releases"] = [[4, "scratch"], [5, "hand"], [8, "scratch"]]
    x = np.sin(np.arange(16*frames)*2*np.pi*421/sr).astype("f")
    audio = np.stack([x, x*.73], axis=1)
    out = moves.ride(p, sr, "chords", audio, consume=False)
    assert np.array_equal(audio[:, 0], x)
    assert np.array_equal(out[:4*frames], audio[:4*frames])
    assert np.isfinite(out).all() and np.max(np.abs(out)) <= 1.001
    for bar in (4, 8):
        response = out[bar*frames+int(.75*frames):(bar+1)*frames]
        assert np.max(np.abs(response[:sr//5])) == 0
        assert np.max(np.abs(response[sr//5:sr//2-300])) > .2
        assert np.max(np.abs(np.diff(response[:, 0]))) < .65
        excerpt = dict(p, custom_sections=[["Hook", 4, 1., engine.PARTS]],
                       _audition=dict(start=bar*16, generated_form=True))
        clip = audio[bar*frames:(bar+4)*frames]
        result = moves.ride(excerpt, sr, "chords", clip, consume=False)
        assert np.array_equal(result, out[bar*frames:(bar+4)*frames])
    assert not np.any(out[5*frames+int(.75*frames):6*frames-300])
    assert not np.any(moves.ride(p, sr, "chords", np.zeros_like(audio), consume=True))
    for change in (dict(edited_parts=["chords"]), dict(vocal_hook={"mode": "duet"}),
                   dict(vocal_fit=True), dict(custom_sections=[["Hook", 16, 1., engine.PARTS]])):
        assert moves.ride(dict(p, **change), sr, "chords", audio, consume=False) is audio


@pytest.mark.parametrize("text,mode", [("Drop bass on beat four", "bass"), ("Cut the band on beat four", "kit"),
                                      ("DJ scratch answers", "scratch")])
def test_new_cues_work_without_personal_studies(text, mode):
    p = _song(text, reference=None)
    assert mode in dict(p["director"]["releases"]).values()
    assert not p.get("vocal_hook") and p["ambience"]["scene"] == "off"
