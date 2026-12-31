"""Country articulation belongs to the original player's audio and MIDI stem."""
from copy import deepcopy
from io import BytesIO
import json
from zipfile import ZipFile

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import (
    country_player, engine, mixing, performance, sends, session, studio_depth, workstation,
)


def band(feel="shuffle", lead="solo", **extra):
    options = dict(idea="Full country instrumental", style="country", country_feel=feel,
                   length="auto_song", seed=86153, humanize=.4, density="balanced",
                   sounds={"melody": "live:"+lead, "chords": "live:steelgtr"})
    return workstation.compose(False, **{**options, **extra})[0]


def test_short_bow_bank_has_two_strengths_and_two_real_strokes_per_key():
    with ZipFile(session.BOW_BANK) as z:
        manifest = json.loads(z.read("sources.json"))
        assert manifest["sources"]["vsco"]["license"] == "CC0-1.0"
        assert b"CC0 1.0 Universal" in z.read("CC0.txt")
        roots = session._players()["fiddle_short"]
        assert set(roots) == {55, 57, 60, 64, 67, 69, 72, 76, 79, 81, 84}
        assert set(manifest["outputs"].values()) == set(manifest["samples"])
        assert set(manifest["outputs"]) == {n for n in z.namelist() if n.endswith(".flac")}
        for layers in roots.values():
            assert set(layers) == {0, 1}
            for files in layers.values():
                assert len(set(files)) == len(files) == 2
                assert z.read(files[0]) != z.read(files[1])
                for file in files:
                    assert session._sample_bytes(file) == z.read(file)
                    x, sr = sf.read(BytesIO(z.read(file)))
                    assert sr == 44100 and x.shape[1] == 2
                    assert np.max(abs(x[[0, -1]])) == 0.
                    assert .2 <= np.max(abs(x)) <= .9
                    assert np.std(x[:int(.04*sr)]) > .01


@pytest.mark.parametrize("feel", ["train", "shuffle", "brushes", "trap"])
def test_the_bow_lifts_on_short_notes_but_keeps_the_slur(feel):
    p = band(feel)
    melody = [(0, 1, 67, 73), (4, 5.97, 69, 94), (10, 5, 71, 76)]
    def play(q):
        return country_player.inflect(q, "melody", melody, .64)
    notes = play(p)
    assert [n[4].mode for n in notes] == ["spiccato", "accent", "slur"]
    assert not notes[0][4].depth and not notes[0][4].pressure
    assert notes[0][1]*15/p["bpm"] <= .2051
    old = deepcopy(p)
    del old["design"]["country_performance"]
    assert play(old)[0][4].mode == "bow"
    assert play(old)[1][4].depth > notes[1][4].depth
    assert play(dict(p, edited_parts=["melody"])) == melody
    assert play(dict(p, humanize=0))[0][4].mode == "bow"
    assert play(engine.deserialize_plan(engine.serializable_plan(p))) == notes


def test_alternate_bows_use_preview_history_and_can_fall_back_to_a_sustain():
    p = band()
    sr = 24000
    notes = country_player.inflect(p, "melody", [(4*i, 1, 67, 76) for i in range(4)], .6)
    events = [(i*.5, k, v, .14, touch) for i, (_, _, k, v, touch) in enumerate(notes)]
    zones = session._players()

    def render(index, rows, first=0):
        return country_player.play("solo", rows, sr, 2*sr, index, session._stroke, session._wave, first=first)
    full = render(zones, events)
    shift = [(t-.5, *row) for t, *row in events]
    second = render(zones, shift, 1)
    np.testing.assert_array_equal(second[:sr], full[sr//2:3*sr//2])
    assert not np.array_equal(second[:sr//2], full[:sr//2])
    backup = render({"solo": zones["solo"]}, events)
    assert np.isfinite(backup).all() and np.std(backup) > .003


def test_steel_reserves_wide_slides_for_held_notes():
    p = band("brushes", "pedalsteel", bpm=82)
    score = [(4*i, 3.92, 64+5*(i % 2), 88) for i in range(32)]
    notes = performance.perform(p, "melody", score)[0]
    slides = [t for t, _, _, _, touch in notes if touch.mode == "gliss"]
    assert 1 <= len(slides) <= 5
    assert all(y-x >= 28 for x, y in zip(slides, slides[1:]))
    assert all(t+d <= u for (t, d, *_), (u, *_) in zip(notes, notes[1:]))


def test_shared_acoustic_room_is_optional_and_does_not_add_an_ambience_track():
    p = band("brushes")
    sr = 24000
    direct = np.zeros((sr, 2), np.float32)
    direct[0] = (.11, .11)
    impulse = studio_depth.tracking_room(sr, True)
    assert impulse is studio_depth.tracking_room(sr, True)
    assert not impulse.flags.writeable
    assert p["ambience"]["scene"] == "off"

    def sound(plan):
        return mixing.music_bus(direct.copy(), sr, plan, "melody", np.ones_like(direct))
    current = sound(p)
    q = deepcopy(p)
    del q["design"]["country_performance"]
    assert np.max(abs(current-sound(q))) > .00001
    assert np.isfinite(current).all() and np.std(current[:, 1]-current[:, 0]) > .000001
    for room in ("off", "close", "hall"):
        a = dict(p, design=dict(p["design"], sends={"room": room}))
        b = dict(q, design=dict(q["design"], sends={"room": room}))
        assert sends.route(a, "melody").room == room
        np.testing.assert_array_equal(sound(a), sound(b))


@pytest.mark.parametrize("feel", ["train", "brushes"])
def test_automatic_wire_choice_does_not_overrule_the_named_or_excluded_kit(feel):
    assert band(feel)["sounds"]["drums"] == "kit:brushroom"
    locked = band(feel, sounds={"drums": "kit:country"})
    assert locked["sounds"]["drums"] == "kit:country"
    assert band(feel, idea="Country song without the Brush room kit")["sounds"]["drums"] != "kit:brushroom"
