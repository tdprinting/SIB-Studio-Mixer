"""Long backing bows keep a quiet, sustained body through a keyboard phrase."""
import numpy as np
import pytest

from sib_studio.core.beatgen import engine, recorded_tone as tone, session, songcraft


def _take(style, idea="dark strings under a piano"):
    return engine.make_plan(idea, style=style, focused=True, bpm=142, seed=203, flow="auto",
                            length="loop", sounds={"chords": "live:strings", "melody": "live:grand"})


@pytest.mark.parametrize("style,mode,prior", [
    ("melodic_trap", tone.SECTION_BOW, 1), ("drill", tone.SECTION_BOW_PLAIN, 0),
])
def test_only_a_focused_sustained_backing_uses_section_bows(style, mode, prior):
    p = _take(style)
    old = dict(p, design={k: v for k, v in p["design"].items() if k != "song_pocket"})
    assert tone.alignment(old, "chords") == prior
    assert tone.alignment(p, "chords") == mode
    assert tone.alignment(engine.deserialize_plan(engine.serializable_plan(p)), "chords") == mode
    assert tone.alignment(dict(p, edited_parts=["chords"]), "chords") == 0
    assert tone.alignment(dict(p, humanize=0), "chords") == prior
    assert tone.alignment(dict(p, chord_rhythm="stabs"), "chords") == prior
    assert tone.alignment(_take(style, "piano over staccato strings"), "chords") == prior
    assert tone.alignment(p, "melody", "live:strings") == tone.alignment(old, "melody", "live:strings")
    if prior:
        assert tone.alignment(songcraft.change(p, "studio_depth", False), "chords") == 0
    # Short articulations stay on the original zones, including a low
    # detached stroke below the last recorded violin key.
    events = [(0., 49, 66, .21, None), (.3, 66, 70, .19, None)]
    def short(align):
        return session.play("strings", events, 16000, 16000, True, bool(prior), align=align)
    np.testing.assert_array_equal(short(mode), short(prior))


def test_low_support_uses_existing_soft_cello_or_the_original_violin(monkeypatch):
    zones = {"strings": {55: {0: ["bow"]}}, "cello": {50: {0: ["soft"], 1: ["loud"]}}}
    monkeypatch.setattr(session, "_players", lambda: zones)
    reads = []
    def wave(file, shift, sr):
        reads.append((file, shift))
        return np.zeros((sr, 2), dtype=np.float32)

    monkeypatch.setattr(session, "_wave", wave)
    def play():
        session.play("strings", [(0., 51, 88, .72, None)], 16000, 16000,
                     True, True, align=tone.SECTION_BOW)

    play()
    assert reads == [("soft", 1)]
    def unavailable(*args):
        raise OSError("download required")

    with monkeypatch.context() as scope:
        scope.setattr(session, "_wave", unavailable)
        with pytest.raises(OSError, match="download required"):
            play()
    del zones["cello"]
    play()
    assert reads[-1] == ("bow", -4)


@pytest.mark.parametrize("sr", [16000, 24000, 44100])
def test_pressure_is_even_across_the_lower_string_boundary_and_release_is_preserved(sr):
    levels = []
    for key in (48, 51, 54, 55, 57, 59, 62):
        events = [(0., key, 72, 1.55, None)]
        x = session.play("strings", events, sr, 2*sr, True, True, align=tone.SECTION_BOW)
        def db(a, b):
            return 10*np.log10(np.mean(x[round(a*sr):round(b*sr)]**2))

        assert np.isfinite(x).all() and x.dtype == np.float32
        assert db(.01, .04) < db(.16, .40)-10
        assert abs(db(1.15, 1.45)-db(.16, .4)) < 3
        assert x[round(1.55*sr):round(1.7*sr)].any() and not x[round(1.81*sr):].any()
        levels.append(db(.12, 1.48))
    assert min(levels) > -29 and np.ptp(levels) < 3.5


def test_section_bows_render_identically_across_audition_windows():
    p = _take("melodic_trap")
    sr = 16000
    bar = 240*sr/p["bpm"]
    arranged = ({"chords": [(t, d, m, 73) for i in range(4)
                             for t, d, m in ((16*i, 13, 51), (16*i+2, 17, 57), (16*i+9, 1.7, 67))]}, 4)

    def render(region=None):
        return engine._play_score(p, sr, None, None, ("chords",), arranged, region=region)[0]["chords"]

    full = render()
    for i in (1, 2, 3):
        clip = render((16*i, ("Loop", 1, 1., {"chords"})))
        start = round(i*bar)
        # Leave room for the next bar's early attacks, which belong to
        # its player alone. Include the previous upper bow's release.
        width = round(bar-.04*sr)
        assert clip[:sr//5].any()
        np.testing.assert_array_equal(clip[:width], full[start:start+width])
