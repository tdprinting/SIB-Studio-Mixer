"""Acoustic country hands, with the 1.31.2 score as a compatibility fixture."""
from collections import Counter
from copy import deepcopy
from dataclasses import replace

import pytest

from sib_studio.core.beatgen import drums, engine, performance, song_bed, workstation
from test_country_rhythm_guitar import band, notes
from test_groove_120 import midi_tracks


def compare_hands(plan, output, chart):
    before, after = deepcopy(output), deepcopy(output)
    song_bed.arrange(plan, before, chart)
    new = dict(plan, design=dict(plan["design"], country_performance=1))
    song_bed.arrange(new, after, chart)

    def strings(track):
        return Counter((int(t//16), m, track.fingers[t, m]) for t, d, m, v in track)

    assert strings(before["chords"]) == strings(after["chords"])
    assert all(after[p] == before[p] == output[p] for p in output if p != "chords")
    assert all(0 < d <= 16 and 0 < v <= 127 for t, d, m, v in after["chords"])
    return before, after


@pytest.mark.parametrize("feel", ["train", "porch", "shuffle", "highway", "brushes", "radio"])
def test_a_thumb_and_brush_replace_two_pairs_without_an_extra_string(feel):
    p, output, chart = band("strum", feel)
    old, new = compare_hands(p, output, chart)
    response = 10 if feel == "shuffle" else 8
    assert [round(t) for t, *_ in notes(old, 0)] == [0, 0, response, response]
    first = notes(new, 0)
    assert [round(t) for t, *_ in first] == [0, 4, 4, response]
    assert first[0][1] < 4 and first[0][2] == first[1][2] < first[2][2] == first[3][2]
    assert first[0][3] > first[1][3] > first[3][3]
    # Next time through, a slower downstroke and a quicker upstroke.
    a, b, c, d = notes(new, 2)
    assert a[2] < b[2] == c[2] and c[2] > d[2]
    assert 0 < d[0]-c[0] < b[0]-a[0] < .42
    assert notes(old, 2)[1][0] == .062  # the previous 10 ms spread at 93 BPM
    assert all(notes(new, i) == notes(new, i+4) for i in range(4))


def test_verse_brush_uses_a_free_backbeat_and_only_waits_if_bass_carries_the_one():
    p, output, chart = band("strum", "shuffle", "Verse")
    output["melody"] = [(20, 1, 70, 85), (84, 6, 60, 85)]
    output["bass"] = [row for row in output["bass"] if row[0] != 96]
    _, new = compare_hands(p, output, chart)
    assert [round(t) for t, *_ in notes(new, 1)] == [0, 6]
    assert [round(t) for t, *_ in notes(new, 5)] == [0, 0]
    assert [round(t) for t, *_ in notes(new, 2)] == [4, 4]
    assert notes(new, 6)[0][0] == 0


def test_alternating_thumb_owns_one_and_three_until_the_lead_needs_the_string():
    p, output, chart = band()
    output["melody"] = [(24, 5, 57, 88)]
    old, new = compare_hands(p, output, chart)
    assert notes(old, 5)[-1][0] == 10
    first, top, reply = notes(new, 5)
    assert (first[0], top[0], reply[0]) == (0, 6, 8)
    assert first[2] < reply[2] < top[2] and first[3] > reply[3] > top[3]
    assert first[1] < notes(old, 5)[0][1]
    assert notes(new, 1)[-1][2] != 57


def test_hand_respects_manual_choices_old_versions_short_bars_and_solos():
    p, out, chart = band("strum")
    for q in (dict(p, humanize=0), dict(p, custom_sections=[["Hook", 8, 1., list(out)]]),
              dict(p, design=dict(p["design"], manual_comp=1)), dict(p, edited_parts=["chords"]),
              dict(p, guitar=dict(p["guitar"], mode="written")), dict(p, density="original"),
              dict(p, playing=dict(p["playing"], country="trap"))):
        old, new = compare_hands(q, out, chart)
        assert old == new and old["chords"].fingers == new["chords"].fingers
    from sib_studio.core.beatgen import guitar
    chart[0] = replace(chart[0][0], cut=7), *chart[0][1:]
    out["melody"] = guitar.Notes()
    out["melody"].solos = {1}
    old, new = compare_hands(p, out, chart)
    assert all(notes(old, i) == notes(new, i) for i in (0, 1))


def test_country_brush_survives_phone_reopen_and_midi_export(tmp_path):
    from mobile import studio
    p, = workstation.compose(False, idea="country shuffle with strummed acoustic guitar and fiddle",
                             seed=5213, bpm=106, length="auto_song",
                             sounds={"chords": "live:steelgtr", "melody": "live:solo"})
    assert p["design"]["country_performance"] == 1
    score = engine.arrange(p)[0]["chords"]
    assert score.fingers and any(4 < t % 16 < 4.45 for t, *_ in score)
    engine.save_plan_json(p, tmp_path/"brush.sibbeat.json")
    phone = studio.portable(engine.load_plan_json(tmp_path/"brush.sibbeat.json"))
    again = engine.arrange(phone)[0]["chords"]
    assert again == score and again.fingers == score.fingers
    played, swing, _ = performance.perform(phone, "chords", again)
    engine.write_midi(p, tmp_path/"brush.mid")
    heard = [(t, data[0], data[1]) for _, events in midi_tracks(tmp_path/"brush.mid")
             for t, cmd, data in events if cmd == 0x91]
    assert sorted(heard) == sorted((int(drums.apply_swing(t, swing)*120), m, v)
                                   for t, _, m, v, _ in played)
