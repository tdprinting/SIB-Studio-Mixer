"""The written hook, its performance and the saved song should tell the same story."""
import json

import pytest

from sib_studio.core.beatgen import director_theme as theme, engine, producer, session, workstation


def test_a_rising_call_can_leave_the_two_note_oscillation():
    options = theme._openings([2, 8, 10, 24], [{3, 6, 10}, {3, 6, 11}],
                              [53, 54, 56, 58, 59, 61, 63, 65, 66, 68], 63, "rise")
    first = options[0]
    assert first[0] < min(first[1], first[-1])
    assert len(set(first)) >= 3


def test_low_vibes_move_as_a_phrase_or_stay_whole():
    line = [([0, 8, 14], (63, 58, 54)), ([36, 48], (53, 56))]
    higher = theme._register(line, "live:vibes", (52, 85))
    assert higher == [([0, 8, 14], (75, 70, 66)), ([36, 48], (65, 68))]
    assert theme._register(line, "live:clean", (52, 85)) == line
    assert theme._register(line, "live:vibes", (52, 74)) == line
    assert theme._register(higher, "live:vibes", (52, 85)) == higher


def _compose(seed, idea, *, sound="grand", chords="felt", mode="lift", style="trap", bpm=117):
    if not session.installed():
        pytest.skip("Needs the session players")
    plan, = workstation.compose(False, director=mode, style=style, idea=idea, seed=seed,
                                sounds=dict(melody="live:"+sound, chords="live:"+chords),
                                root=3, scale="minor", mood="dark", length="auto_song",
                                bpm=bpm, beat_vocals=False, environment="off")
    return plan


_VAMP = "A dark four note stepwise piano riff, a one-chord vamp, a big final hook"


@pytest.mark.parametrize("seed,idea,players", [
    (95193, _VAMP, {}),
    (22480, "A dark melodic trap beat with room for two verses",
     dict(mode="auto", style="melodic_trap", bpm=137, sound="clean")),
    (68193, "A dark piano instrumental", dict(mode="auto", bpm=103)),
    (914735, "", dict(mode="auto", bpm=142, sound="vibes", chords="stage73")),
    (22622, "Five note falling vibes hook, very sparse verses, let the notes ring",
     dict(mode="space", style="melodic_trap", bpm=144, sound="vibes", chords="cp80")),
    (97213, "A four note rising guitar hook. Two chord center and rolling keys",
     dict(mode="pulse", style="boombap", bpm=92, sound="clean", chords="grand")),
    (95188, "A four note repeated note piano riff", {}),
])
def test_preview_retains_the_opening_and_the_loop_is_singable(seed, idea, players):
    plan = _compose(seed, idea, **players)
    _, gesture, count = plan["director"]["theme"]
    preview = producer._preview(plan, ranking=True)[0]["melody"]
    opening = [m for t, _, m, _ in preview if t < 32]
    assert len(opening) == count
    assert theme._matches(gesture, opening)
    if "stepwise" in idea:
        assert count == 4 and 0 < abs(opening[1]-opening[0]) <= 2
    if "repeated note" in idea:
        assert count == 4 and opening[1] == opening[0]
    if "falling" in idea:
        assert count == 5 and opening[0] > max(opening[1], opening[-1])
    if "rising" in idea:
        assert count == 4 and opening[0] < min(opening[1], opening[-1])
    line = plan["melody"]
    assert all(t+.15 <= t+d <= u for (t, d, *_), (u, *_) in zip(line, line[1:]))
    pitches = [m for _, _, m, _ in line]
    assert max(abs(a-b) for a, b in zip(pitches, pitches[1:]+pitches[:1])) <= 7


def test_piano_vamp_develops_then_survives_saving_without_recomposing(monkeypatch):
    plan = _compose(95188, _VAMP)
    pitches = [m for _, _, m, _ in plan["melody"]]
    assert max(pitches)-min(pitches) >= 6
    assert pitches.count(max(pitches)) < 4
    assert _compose(95188, _VAMP)["melody"] == plan["melody"]
    saved = json.dumps(engine.serializable_plan(plan))
    played = engine.arrange(plan)[0]

    def reject(*args, **kwargs):
        pytest.fail("A saved performance was recomposed")

    monkeypatch.setattr(theme, "develop", reject)
    restored = engine.deserialize_plan(json.loads(saved))
    assert engine.arrange(restored)[0] == played
