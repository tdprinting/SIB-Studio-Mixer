"""Played low strings belong to the instrument, including the MIDI wheel."""
import json

import numpy as np
import pytest

from sib_studio.core.beatgen import (director_moves, engine as E, fretboard, performance,
                                     session, workstation as W)
from sib_studio.core.beatgen import director_strings, director_score

def song(idea="picked clean guitar lead",seed=412,style="boombap",key=4):
    arr=[[0,0,1,2,0] for _ in range(4)]+[[6,6,5,6,0] for _ in range(12)]
    reference=dict(style=style,bpm=91.,root=key,scale="minor",
                   staging=dict(version=1, kind="pluck", cues=[[0,4,"expose"]]),
                   music=dict(pace="pedal"),
                   shape=dict(version=1, bars=arr, sections=[[0,4,0,0],[4,4,1,1],[8,8,2,2]]))
    return W.compose(False,director="pulse",idea=f"Full rap beat, rising hook, {idea}, grand piano chords, strings answering and punchy drums",
                     style=style, reference=reference, seed=seed, root=key, scale="minor",
                     length="auto_song",palette="session")[0]

@pytest.mark.parametrize("word", ["fingerpicked nylon guitar lead", "picked clean guitar lead",
                                  "fingerpick the intro, clean guitar lead"])
def test_thumb_uses_a_playable_lower_string_only_in_the_exposed_intro(word, tmp_path):
    p = song(word)
    assert p["director"]["string_touch"] == "finger"
    keep = json.loads(json.dumps(E.serializable_plan(p)))
    restored = E.deserialize_plan(keep)
    capture = []
    original, bars = E.arrange(p, capture_kit=capture.append)
    again, n = E.arrange(restored)
    assert original == again and n == bars == 16
    lead = original["melody"]
    assert lead.fingers == again["melody"].fingers and len(lead.fingers) >= 3
    previous = dict(p, director=dict(p["director"]))
    del previous["director"]["string_touch"]
    old, _ = E.arrange(previous)
    assert [nt for nt in lead if (nt[0], nt[2]) not in lead.fingers] == old["melody"]
    assert all(original[k] == old[k] for k in E.PARTS if k != "melody")
    for (at, key), string in lead.fingers.items():
        assert 0 <= at < 64 and 0 <= key-fretboard.TUNING[string] <= 16
        assert key % 12 in capture[0].chart[int(at//16)][1]
    events = performance.perform(p, "melody", lead)[0]
    assert any(t < second < t+d and high.string < 0
               for t, d, _, _, touch in events if touch.string >= 0
               for second, _, _, _, high in events)
    midi = tmp_path/"strings.mid"
    E.write_midi(restored, str(midi))
    data = midi.read_bytes()
    # The lower strings use channel 11. They stay in tune under upper bends.
    for _, _, note, velocity, touch in events:
        if touch.string >= 0:
            assert bytes((0x9A, note, velocity)) in data and bytes((0x8A, note, 0)) in data
    silent = director_moves.apply(p, "Mute melody in the intro")
    silenced = E.arrange(silent)[0]["melody"]
    assert not silenced.fingers and all(t >= 64 for t, *_ in silenced)
    unmuted = director_moves.undo(silent)
    assert E.arrange(unmuted)[0]["melody"].fingers == lead.fingers


def test_palm_mute_has_shorter_releases_and_makes_no_extra_notes():
    p = song("palm muted electric guitar lead")
    lead = E.arrange(p)[0]["melody"]
    assert p["director"]["string_touch"] == "palm" and not lead.fingers
    notes = performance.perform(p, "melody", lead)[0]
    assert any(touch.mode == "palm" for *_, touch in notes)
    assert all(d/float(p["bpm"])*15 <= .581 for _, d, _, _, touch in notes if touch.mode == "palm")
    assert all(touch.mode != "palm" for *_, touch in
               performance.perform(dict(p, octaves={"melody": -1}), "melody", lead)[0])


@pytest.mark.parametrize("word", ["picked clean guitar lead, no extra notes",
                                  "single notes on picked clean guitar lead",
                                  "clean guitar lead without fingerpicking"])
def test_protected_notes(word):
    p = song(word)
    assert "string_touch" not in p["director"]
    assert not E.arrange(p)[0]["melody"].fingers


def test_earlier_edits_and_output_guards():
    p = song()
    for mod in (dict(custom_sections=E.sections(p)), dict(octaves={"melody": -1}),
                dict(edited_parts=["chords"]), dict(edited_parts=["bass", "melody"]),
                dict(humanize=0), dict(instrument_clip={"enabled": True}), dict(style="country")):
        assert not director_strings.active(dict(p, **mod))
    with pytest.raises(ValueError, match="guitar"):
        director_score.check(dict(p["director"], string_touch="unknown"))


@pytest.mark.skipif(not session.installed(), reason="recorded players needed")
def test_ringing_string_subset_uses_real_wave_and_crop_history():
    p = song()
    sr = 16000
    region = (0, E.sections(p)[0])
    stems, _ = E.render_raw(p, sr, parts=["melody"], region=region)
    full = E.render_raw(p, sr, parts=["melody"])[0]["melody"]
    end = round(sr*3.8*240/p["bpm"])
    assert np.isfinite(stems["melody"]).all() and np.max(np.abs(stems["melody"])) > .04
    np.testing.assert_allclose(stems["melody"][:end], full[:end], atol=2.e-6)
