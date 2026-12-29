"""The hook can enter away from home without changing the key of the band."""
from itertools import groupby, pairwise
import random

import pytest

from sib_studio.core.beatgen import (
    chord_palette, engine as E, flow, harmonic_paths as paths, songcraft, theory as T,
)
from sib_studio.core.beatgen.brain import BeatBrain
from sib_studio.core.beatgen.sketching import Sketch


STYLES = ("rnb", "boombap", "westcoast", "trap", "melodic_trap")


def test_writer_is_local_repeatable_and_returns_editable_degrees():
    state = random.getstate()
    options = dict(mood="dark", feel="late", lane="orbit")
    chart = paths.write("trap", "minor", 0, **options)
    chart[1] = -1
    again = paths.write("trap", "minor", 0, **options)
    assert -1 not in again and again[:4] == paths.write("trap", "minor", 0, bars=4, **options)
    assert again == paths.write("trap", "minor", 0, **options)
    assert paths.write("country", "major", 0) is None
    assert paths.write("pop", "minor", 0) is None
    assert paths.write("trap", "unknown", 0) is None
    assert paths.write("rnb", "minor", 0, bars=3) is None
    assert state == random.getstate()


@pytest.mark.parametrize("style", STYLES)
@pytest.mark.parametrize("scale", T.SCALES)
def test_cadence_and_auto_colors_are_in_the_players_key(style, scale):
    for seed in range(24):
        root = seed % 12
        feel = None if style == "rnb" else flow.MODES[seed % 4]
        chart = paths.write(style, scale, seed, feel=feel)
        assert len(chart) == 8 and all(0 <= d < 7 for d in chart)
        assert paths.write(style, scale, seed, feel=feel, bars=4) == chart[:4]
        assert 0 in chart[:4] and chart[0] == chart[4] != chart[-1]
        assert chart[2:4] != chart[6:]
        assert max(len(list(run)) for _, run in groupby(chart * 2)) <= 3
        if style == "rnb":
            assert chart[:2] == chart[4:6]
        if scale == "dorian":
            assert {1, 3}.intersection(chart[:4])
        if scale == "phrygian":
            assert (1, 0) in pairwise(chart[:5])
        if scale == "harmonic minor":
            assert (4, 0) in pairwise(chart[:5])

        colors = flow.colors(feel, chart) if feel and scale == "minor" else ["auto"] * 8
        colors = songcraft.chord_colors(style, scale, chart, colors)
        colors = chord_palette.arrange(style, scale, chart, colors, seed)
        chords = []
        for degree, quality in zip(chart, colors):
            bass, _, fifth = T.chord(root, scale, degree)
            assert fifth - bass == 7
            pitches = {m % 12 for m in T.voice_chord(root, scale, degree, style=style, quality=quality)}
            assert pitches <= set(T.scale_notes(root, scale))
            assert bass % 12 in pitches and (bass+1) % 12 not in pitches
            assert "(#9)" not in T.chord_symbol(root, scale, degree, quality, style)
            chords.append(pitches)
        if style == "rnb":
            assert any(chords[i] & chords[(i+1) % 8] for i, (a, b) in
                       enumerate(pairwise(chart + chart[:1])) if a != b)


def test_same_seed_does_not_force_the_same_flow_or_bass_line():
    charts = {}
    for style in STYLES:
        rows = charts[style] = [tuple(paths.write(style, "minor", i)) for i in range(96)]
        assert len(set(rows)) >= 60
        assert len({p[:4] for p in rows}) >= 35
        assert len({p[-2:] for p in rows}) >= 18
        assert len({p[0] for p in rows}) >= 4
    assert sum(a == b for a, b in zip(charts["trap"], charts["boombap"])) < 5
    assert sum(len(set(p)) == 2 for p in charts["trap"]) > 15
    assert sum(len(set(p)) >= 4 for p in charts["rnb"]) > 55
    assert sum(len({tuple(paths.write("trap", "minor", i, feel=f)) for f in flow.MODES}) >= 3
               for i in range(24)) >= 20


@pytest.mark.parametrize("idea", ["R&B beat", "rap beat", "trap beat", "melodic trap beat"])
def test_auto_players_and_chart_share_the_new_loop(idea, monkeypatch):
    options = dict(idea=idea, length="loop8", seed=24, palette="classic")
    original = E.make_plan(**options)
    rap = original.get("rap", {})
    chart = paths.write(original["style"], original["scale"], original["seed"],
                        mood=original["mood"], feel=rap.get("flow"), lane=rap.get("lane"))
    # Inject at the existing automatic writer for this fixture. Supplying
    # progression= would mark it fixed and skip the normal color decisions.
    with monkeypatch.context() as mp:
        mp.setattr(E.after_hours if original["style"] == "rnb" else flow, "harmony", lambda *args: chart)
        p = E.make_plan(**options)
    assert p["progression"] == chart and not p["fixed_harmony"]
    assert all(p[k] == original[k] for k in ("root", "scale", "bpm", "drum_events"))
    score = E.arrange(p)[0]
    names = E.song_chords(p)
    for i, (degree, quality) in enumerate(zip(chart, p["chord_qualities"])):
        bass = next(m for t, _, m, *_ in score["bass"] if t // 16 == i)
        assert bass % 12 == T.degree_pitch(p["root"], p["scale"], degree) % 12
        assert names[i] == T.chord_symbol(p["root"], p["scale"], degree, quality, p["style"]).split(" · ")[1]
        assert all((m-bass) % 12 != 1 for t, _, m, _ in p["chords"] if t // 16 == i)
    recalled = E.deserialize_plan(E.serializable_plan(p))
    assert E.arrange(recalled)[0] == score


def test_fixed_learned_and_reharmonized_sources_bypass_the_writer(monkeypatch, tmp_path):
    def unexpected(*args, **kwargs):
        pytest.fail("Automatic writer reached an existing harmony source")
    monkeypatch.setattr(paths, "write", unexpected)
    settings = dict(seed=8, palette="classic", root=0, scale="major", length="loop8")
    explicit = E.make_plan("R&B beat, chords: Cmaj7 Dm7 Em7 Fmaj7", **settings)
    assert explicit["progression"] == [0, 1, 2, 3] and explicit["chord_qualities"] == ["7th"] * 4
    assert E.make_plan("rap beat", progression="pop_hit", **settings)["progression"] == [0, 4, 5, 3]
    written = E.make_plan("trap beat", progression=[6, 6, 1, 0], chord_qualities=["triad"], **settings)
    assert written["progression"] == [6, 6, 1, 0] and written["fixed_harmony"]
    # A chord reroll passes progression=None even for an older saved take.
    original = E.deserialize_plan(E.serializable_plan(written))
    E._reroll(original, "chords", None, seed=11)
    assert original["progression"] == written["progression"]
    support = tuple(float(pc in (0, 4)) for pc in range(12))
    sketch = Sketch(88, melody=tuple((16*i, 5, 60, 85) for i in range(4)), phrase_bars=4,
                    doubles=tuple((16*i, 64) for i in range(4)), support=(support,)*4, player="live:stage73")
    source = E.make_plan("R&B beat", sketch=sketch, **settings)
    assert len(set(source["progression"])) > 1
    assert all({0, 4} <= {m % 12 for m in T.chord(0, "major", d)} for d in source["progression"][:4])
    brain = BeatBrain(str(tmp_path / "brain.json"))
    brain.data["styles"]["rnb"] = {"weight": 90}
    brain.data["progressions"]["romantic"] = {"0-5-2-3": 20}
    for opts in (dict(brain=brain), dict(reference={"bpm": 88}), dict(sounds={"drums": "kit:ref"}),
                 dict(density="original"), dict(chord_qualities=["7th"])):
        E.make_plan("R&B beat", **settings, **opts)
