"""Repeatable take variation, stem isolation and backwards compatibility."""
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import engine as E, singing as V, vocal_phrasing as phrase
from sib_studio.core.beatgen import live_vocals


def song(seed=467, bpm=82):
    preset = next(p for p in E.BEAT_PRESETS if p["name"] == "R&B · Slow fade")
    return E.make_plan(preset["idea"], style=preset["style"], mood=preset["mood"],
                       root=5, scale="minor", seed=seed, bpm=bpm, length="loop8")


def test_new_sounds_use_the_right_singers():
    bank = V._index()["recordings"]
    for singer in ("f3", "f5", "f8"):
        for suffix in (("ya", "oh") if singer == "f5" else ("ya","oh","mm","em","ay","na")):
            key = singer+"_"+suffix
            assert bank[key]["wav"].startswith(singer+"_")
            audio, sr, pitch = V._recording(key)
            assert .16*sr < len(audio) < 2*sr
            assert 57 < np.median(pitch) < 75


def test_start_and_end_are_score_aligned_and_reproducible():
    notes = [(1, 3, 65, 87, "lead"), (4, 1, 67, 82, "lead"), (5, 5, 64, 85, "lead")]
    take = live_vocals.identity(61, notes)
    old = V._line(notes, .15)
    new = V._line(notes, .15, take)
    repeat = V._line(notes, .15, take)
    np.testing.assert_array_equal(old[0], new[0])
    assert old[3:] == new[3:]
    for i in (1, 2):
        np.testing.assert_array_equal(new[i], repeat[i])
        assert not np.array_equal(old[i], new[i])
    assert np.max(abs(new[1]-old[1])) < 1.25
    assert np.max(abs(new[1][(new[0]>.68)&(new[0]<1.31)]-64)) < .32
    assert take != live_vocals.identity(61, [(t+64,*n) for t,*n in notes])


@pytest.mark.parametrize("rate", [16000, 44100, 48000])
@pytest.mark.parametrize("singer", ["f3","f5","f8"])
def test_vowel_transitions_and_tapers(rate, singer):
    role = "lead" if singer == "f5" else "reply"
    for index, m in enumerate((60, 67, 64, 62)):
        notes = [(0,2,m+1,89,role),(2,4,m,84,role)]
        key = {"f3":"soft","f8":"alto","f5":"round"}[singer]
        data = V._vowel(notes, .175, rate, key, True, 12)
        shaped = phrase.articulate(data.copy(), notes, .175, rate, index, "duet", singer)
        assert len(data) == len(shaped)
        assert np.max(abs(shaped)) < 1 and np.std(shaped-data) > .002
        assert max(abs(shaped[0]), abs(shaped[-1])) < 1.e-5
        assert np.max(np.abs(np.diff(shaped))) < .55


@pytest.mark.parametrize("bpm,seed", [(62,441), (82,467), (146,492), (185,514)])
def test_live_switch_is_audio_only_and_stems_stay_aligned(tmp_path, bpm, seed):
    p = song(seed,bpm)
    assert p["vocal_hook"]["live"]
    old = phrase.switch(p, "live", False)
    E.write_midi(p, tmp_path/"on.mid")
    E.write_midi(old, tmp_path/"off.mid")
    assert (tmp_path/"on.mid").read_bytes() == (tmp_path/"off.mid").read_bytes()
    ev, bars = E.arrange(p)
    step = 15/bpm
    args = (V.perform(p, ev["counter"])[0],step,bars*step*16,16000)
    a = V.render(p, *args)
    b = V.render(old, *args)
    assert a.shape == b.shape and np.max(abs(a)) < 1
    assert np.std(a-b) > .01
    E.save_plan_json(p, tmp_path/"song.json")
    np.testing.assert_array_equal(V.render(E.load_plan_json(tmp_path/"song.json"), *args), a)
    clips = [V.render(p, *args, only=k) for k in E.refrain.available(p)]
    np.testing.assert_allclose(sum(clips), a, atol=2.e-7)
    assert not phrase.supports(dict(p,edited_parts=["counter"]),"live")
    assert not phrase.supports(E.voices.change(p,"chop"),"live")


def test_previous_duet_audio_stays_the_same():
    folder = Path(__file__).resolve().parents[1]/"docs/audio/Studio 1.18"
    p = E.load_plan_json(folder/"Thin Walls.sibbeat.json")
    assert not p["vocal_hook"].get("live")
    assert phrase.switch(phrase.switch(p,"live",True),"live",False) == p
    ev, _ = E.arrange(p)
    notes = V.perform(p, ev["counter"])[0]
    sample = V.render(p, notes, 15/p["bpm"], 23., 44100, only="reply")
    with sf.SoundFile(folder/"Vocal layers"/"Thin Walls - Answer singer.wav") as wav:
        ref = wav.read(len(sample),dtype="float32")
    np.testing.assert_allclose(ref, sample, atol=2.e-7)
