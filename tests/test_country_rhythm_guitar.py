"""Country accompaniment timing on the shared audio, editor and MIDI score."""
from copy import deepcopy
from dataclasses import replace

import pytest

from sib_studio.core.beatgen import drums, fretboard, guitar, song_bed
from sib_studio.core.beatgen.arrangement import Bar


def band(mode="pick", feel="brushes", role="Hook"):
    plan = dict(style="country", seed=33, bpm=93, swing=.25, density="balanced",
                design={"song_pocket": 1, "country_touch": 1, "swing_division": 8},
                sounds={"chords": "live:guitar", "melody": "live:solo"},
                guitar={"mode": mode, "comp": True}, playing={"country": feel, "comp": True})
    grip = {45: 1, 52: 2, 57: 3, 60: 4, 64: 5}
    output = {"chords": guitar.Notes(), "melody": [], "bass": [], "counter": [], "drums": []}
    chart = []
    for i in range(8):
        bar = Bar(role, i//4, i % 4, 4, False, False, .82, 16, root_pc=9, absolute=i, guides=(0,))
        chart.append((bar, {9, 0, 4}, set(output)))
        output["bass"].extend([(16*i, 6, 33, 84, None), (16*i+8, 5, 40, 79, None)])
        for m, string in grip.items():
            t = i*16 + 2*string
            output["chords"].append((t, 3., m, 76))
            output["chords"].fingers[t, m] = string
    return plan, output, chart


def notes(output, i):
    return [(round(t-i*16, 4), d, m, v) for t, d, m, v in output["chords"] if int(t//16) == i]


@pytest.mark.parametrize("mode,feel", [("pick", "brushes"), ("auto", "porch"),
                                       ("strum", "shuffle"), ("strum", "train")])
def test_country_uses_existing_strings_across_the_bar_then_lifts_for_a_turn(mode, feel):
    p, out, chart = band(mode, feel)
    prior = deepcopy(out)
    song_bed.arrange(p, out, chart)
    assert all(out[k] == prior[k] for k in prior if k != "chords")
    current = out["chords"]
    assert set(current.fingers) == {(t, m) for t, _, m, _ in current}
    assert all(0 <= m-fretboard.TUNING[s] <= 15 for (t, m), s in current.fingers.items())
    assert all(m % 12 in (9, 0, 4) and d > .35 for t, d, m, _ in current)
    for i in range(4):
        cell = notes(out, i)
        assert cell == notes(out, i+4)
        assert cell[0][0] == 0 and any(m % 12 == 0 for _, _, m, _ in cell)
        end = max(drums.apply_swing(t, drums.swing_for(p))+d for t, d, m, v in cell)
        assert (12 <= end <= 14.51 if i < 3 else 10 <= end < 12)
        if mode == "pick":
            assert len(cell) == 3 and cell[-1][0] in (8, 10)
            assert cell[-1][-1] < cell[1][-1] < cell[0][-1]
        else:
            assert len({round(t) for t, *_ in cell}) == (1 if i % 2 else 2)
            assert 0 < cell[1][0] < .45
            if not i % 2:
                assert round(cell[-1][0]) == (10 if feel == "shuffle" else 8)


def test_picked_response_clears_the_fiddle_and_retains_the_written_guide():
    p, out, chart = band()
    # Limit the fretting hand to a single triad. A long C over beat two
    # must be passed back to the finger that plays after it releases.
    out["chords"].fingers = {k: v for k, v in out["chords"].fingers.items() if k[1] in (52, 57, 60)}
    out["melody"] = [(3, 4.75, 60, 90), (8, 2, 67, 81)]
    song_bed.arrange(p, out, chart, gestures={6: "lift", 7: "close"})
    cell = notes(out, 0)
    assert [m for _, _, m, _ in cell] == [52, 57, 60]
    assert cell[-1][0] == 10
    for i in (2, 3):
        a, b = notes(out, i), notes(out, i+4)
        assert [(t, m) for t, _, m, _ in a] == [(t, m) for t, _, m, _ in b]
        assert a != b


def test_short_bars_solos_player_masks_and_explicit_modes_keep_the_written_space():
    p, out, chart = band("strum", "porch", "Verse")
    chart[1] = replace(chart[1][0], cut=6.5), *chart[1][1:]
    chart[2] = *chart[2][:2], {"drums", "bass"}
    out["melody"] = guitar.Notes()
    out["melody"].solos = {3}
    base, prior = deepcopy(out), deepcopy(out)
    song_bed.arrange(dict(p, design={"song_pocket": 1}), prior, chart)
    song_bed.arrange(p, out, chart)
    assert notes(out, 0) != notes(prior, 0)
    assert all(t < .5 for t, *_ in notes(out, 0))
    assert all(notes(out, i) == notes(prior, i) for i in (1, 2, 3))
    assert not notes(out, 2)
    trap = deepcopy(base)
    song_bed.arrange(dict(p, playing={"country": "trap", "comp": True}), trap, chart)
    assert trap["chords"] == prior["chords"]
    for q in (dict(p, edited_parts=["chords"]), dict(p, guitar={"mode": "written"}),
              dict(p, design={"song_pocket": 1, "manual_comp": 1}), dict(p, design={"country_touch": 1})):
        same = deepcopy(base)
        song_bed.arrange(q, same, chart)
        assert same["chords"] == base["chords"] and same["chords"].fingers == base["chords"].fingers


def test_focused_country_score_retains_plucks_in_preview_save_and_midi(tmp_path, monkeypatch):
    from sib_studio.core.beatgen import arrangement, compare, engine, performance, workstation
    p, = workstation.compose(False, idea="country ballad with fiddle and fingerpicked acoustic guitar",
                             length="auto_song", bpm=87, seed=223196931,
                             sounds={"chords": "live:guitar", "melody": "live:solo"})
    assert p["guitar"]["mode"] == "pick" and song_bed.active(p)
    score, _ = engine.arrange(p)
    chords = score["chords"]
    assert any(t % 16 >= 8 and d > 3 for t, d, *_ in chords)
    engine.save_plan_json(p, tmp_path/"country.sibbeat.json")
    restored = engine.load_plan_json(tmp_path/"country.sibbeat.json")
    again = engine.arrange(restored)[0]["chords"]
    assert again == chords and again.fingers == chords.fingers
    start = compare.passages(p)["Hook"][0]
    heard = arrangement.excerpt(score, [(start, 64)])["chords"]
    shown = engine.pattern_for_editing(restored)["chords"]
    assert heard and heard == [row for row in shown if row[0] < 64]
    performed, swing, _ = performance.perform(p, "chords", chords)
    assert all(0 <= touch.string < 6 for *_, touch in performed)
    written, track = [], engine._track

    def intercept(name, msgs, program, **kwargs):
        if name == "chords":
            written.extend((t, m[1], m[2]) for t, _, m in msgs if m[0] == 0x91)
        return track(name, msgs, program, **kwargs)

    monkeypatch.setattr(engine, "_track", intercept)
    engine.write_midi(restored, tmp_path/"guitar.mid")
    assert sorted(written) == sorted((int(drums.apply_swing(t, swing)*120), m, v)
                                     for t, _, m, v, _ in performed)
