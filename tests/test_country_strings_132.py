"""Recorded Country steel strings, old recordings and hand timing on the shared engine."""
from collections import Counter
from dataclasses import replace
from io import BytesIO
import json
from zipfile import ZipFile

import numpy as np
import pytest
import soundfile as sf

from mobile import studio
from sib_studio.core.beatgen import (
    arrangement, country_player, engine as E, fretboard, guitar, performance,
    session, song_bed, workstation,
)


def test_steel_bank_covers_every_grip_with_at_most_one_semitone_of_transposition():
    with ZipFile(session.STRING_BANK) as bank, session.read_banks():
        sources = json.loads(bank.read("sources.json"))
        assert sources["license"] == "CC0-1.0" and b"CC0 1.0 Universal" in bank.read("CC0.txt")
        assert len(set(sources["outputs"].values())) == len(sources["outputs"]) == 108
        assert set(sources["outputs"]) == {f for f in bank.namelist() if f.endswith(".flac")}
        for i, open_pitch in enumerate(fretboard.TUNING):
            roots = session._players()[f"steel_string_{i}"]
            assert set(roots) == {open_pitch+k for k in (0, 2, 5, 8, 11, 14)}
            assert all(min(abs(open_pitch+f-m) for m in roots) <= 1 for f in range(16))
            for note, layers in roots.items():
                assert set(layers) == {0, 1, 2}
                strikes = []
                for layer, files in layers.items():
                    assert files == [f"frets/{i}-{note}-{layer}.flac"]
                    raw = session._sample_bytes(files[0])
                    assert raw == bank.read(files[0])
                    x, sr = sf.read(BytesIO(raw))
                    assert sr == 44100 and x.ndim == 1 and 2*sr <= len(x) <= 3.5*sr
                    assert np.max(np.abs(x[[0, -1]])) == 0.
                    assert .15 <= np.max(np.abs(x)) <= .9 and np.std(x[:2205]) > .005
                    strikes.append(raw)
                assert len(set(strikes)) == 3


def test_same_pitch_on_a_different_string_and_strength_has_its_own_attack_and_an_older_fallback():
    sr = 24000
    recorded = session._players()
    legacy = {k: v for k, v in recorded.items() if not k.startswith("steel_string_")}

    def sound(index, string, layer):
        touch = guitar.Touch(string, steel_layer=layer, expressive=True, balanced=True)
        # The G on the D string and the open G are both sampled at pitch.
        event = (0., 55, 70, .32, touch)
        return guitar.play("steelgtr", [event], sr, sr, index, session._stroke, session._wave)

    with session.read_banks():
        played = [sound(recorded, string, layer) for string in (2, 3) for layer in (0, 1, 2)]
        assert all(.01 < np.std(x[:sr//4]) < .26 for x in played)
        assert len({wave.tobytes() for wave in played}) == 6
        assert np.array_equal(sound(legacy, 2, 1), sound(recorded, 2, -1))
        assert not np.array_equal(played[0], sound(legacy, 2, -1))


@pytest.mark.parametrize("bpm", [68, 104, 124, 210])
def test_downstroke_opens_from_the_beat_with_no_timing_collapse_at_high_tempo(bpm):
    bar = arrangement.Bar("Hook", 0, 0, 8, False, False, .93, 16)
    strings = {40: 0, 47: 1, 52: 2, 56: 3, 59: 4, 64: 5}

    def sweep(part, up=False):
        gap = country_player.hand_spacing(part, 0., up, 5, "porch")
        notes, fingers = [], {}
        song_bed._stroke(notes, tuple(strings), 16., 23., 70, 0., strings, fingers, bpm,
                         [], up, spacing_ms=gap, brush=True)
        assert len(notes) == 6 and notes[0][0] == 16 and notes[-1][0] <= 16.4
        assert [fingers[t, m] for t, d, m, v in notes] == sorted(strings.values(), reverse=up)
        assert all(abs(t+d-23) < .00002 for t, d, m, v in notes)
        gaps = np.diff([t for t, *_ in notes])
        assert np.all(gaps > 0) and np.all(np.diff(gaps) < 0)
        return notes[-1][0]-16

    down = sweep(bar)
    assert 0 < sweep(bar, True) <= down
    assert sweep(replace(bar, final_hook=True)) <= down


def test_steel_strings_survive_transfer_and_never_recast_a_manual_or_older_chart():
    p = workstation.compose(False, style="country", country_feel="radio", seed=781, bpm=104,
                            sounds={"chords": "live:steelgtr"})[0]
    assert guitar.country_acoustic(p)
    old = dict(p, design={k: v for k, v in p["design"].items() if k != "country_strings"})
    assert not guitar.country_acoustic(old)
    assert E.performance_changes(old, p) == {"chords"}
    for changes in ({"edited_parts": ["chords"]}, {"sketch": {"source": "take"}},
                    {"humanize": 0.}, {"custom_sections": E.sections(p)},
                    {"guitar": dict(p["guitar"], mode="written")}):
        assert not guitar.country_acoustic(dict(p, **changes))
    assert guitar.country_acoustic(dict(p, edited_parts=["drums"]))

    def read(plan):
        parts = E.arrange(plan)[0]
        score = parts["chords"]
        take = performance.perform(plan, "chords", score)[0]
        assert len(score) and all(0 <= m-fretboard.TUNING[touch.string] <= 15 for _, _, m, _, touch in take)
        return Counter((int(t//16), m, score.fingers[t, m]) for t, _, m, _ in score), take
    earlier, before = read(old)
    current, played = read(p)
    assert earlier == current and all(n[-1].steel_layer == -1 for n in before)
    assert {n[-1].steel_layer for n in played} == {0, 1, 2}
    assert read(studio.portable(E.deserialize_plan(E.serializable_plan(p)))) == (current, played)
