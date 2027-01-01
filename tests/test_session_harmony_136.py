"""Automatic voicings and recorded bass movement must agree with the chart."""
from types import SimpleNamespace

from sib_studio.core.beatgen import bass_register, chord_palette, theory


def test_harmonic_minor_colors_and_legacy_playback():
    scale = "harmonic minor"
    def color(degree, q, version=1):
        return chord_palette.available_color("rnb", scale, degree, q, minor_resolution=version)

    assert color(5, "add9") == color(5, "sus2") == "triad"
    assert color(5, "auto") == "7th"
    assert color(0, "auto") == "add9"
    assert color(0, "7th") == "triad"
    assert color(4, "7th") == "7th"
    assert color(0, "7th", 2) == "7th"
    assert color(5, "9th", 0) == "9th"
    # Avoid implying simultaneous major and minor thirds on VI.
    for degree in (0, 5):
        for q in ("9th", "add9", "sus2", "auto"):
            pcs = {(m-theory.degree_pitch(0, scale, degree)) % 12 for m in
                   theory.voice_chord(0, scale, degree, style="rnb", quality=color(degree, q))}
            assert not {3, 4} <= pcs


def test_country_approach_needs_space_and_three_sounding_roots():
    plan = dict(design=dict(country_walk=1, voice_leading=1), playing={"country": "porch"},
                style="country", scale="major", rhythm={"bass": "auto"})
    def bar(i, pc):
        b = SimpleNamespace(role="Verse", i=i, last=False, root_pc=pc)
        return b, {pc, (pc+4) % 12, (pc+7) % 12}, {"chords", "bass"}

    chart = [bar(0, 0), bar(1, 7), bar(2, 9)]
    notes = [(t, 6, m, 98, None) for t, m in [(0, 36), (16, 31), (24, 38), (32, 33)]]
    voices = dict(chords=[(16, 14, 55, 96)])
    walk = bass_register.connect(plan, notes, chart, voices)
    assert [n[2] for n in walk] == [36, 35, 31, 33]
    assert bass_register.downbeats(walk) == {0: 0, 1: 11, 2: 9}
    assert bass_register.connect(plan, notes, chart, {}) == notes
    for voice in ([(16, 4, 39, 92)], [(15, 4, 60, 80)]):
        assert bass_register.connect(plan, notes, chart, dict(voices, melody=voice)) == notes
    for override in (dict(fixed_harmony=True), dict(edited_parts=["bass"]), dict(edited_parts=["chords"]),
                     dict(design={"voice_leading": 1}), dict(reference={"bpm": 110})):
        assert bass_register.connect(dict(plan, **override), notes, chart, voices) == notes
