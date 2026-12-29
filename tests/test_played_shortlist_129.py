"""The shortlist must hear the same players as the four-bar audition."""
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import compare, drums, engine as E, performance, producer, refrain, variation


@pytest.mark.parametrize("idea,seed", [
    ("country instrumental", 2368), ("psychedelic trap", 2368),
    ("R&B with a wordless duet", 92177), ("slow burn with a duet", 92116),
    ("atmospheric trap, no melody", 2368), ("modern country backing beat", 2368),
])
def test_comparison_remembers_the_hook_the_user_hears(idea, seed):
    p = producer._take(E.make_plan(idea, length="auto_song", seed=seed, flow="auto",
                                   swing=.4, humanize=.8), "Hook")
    saved = deepcopy(p)
    full, _ = E.arrange(p)
    view, width = producer._preview(p)
    start = compare.passages(p)["Hook"][0]
    assert view.start == start
    assert width in (64, 128)
    heard = producer._played_hook(p, view, width)
    for part, notes in heard.items():
        first = sum(t < start for t, *_ in full[part])
        count = sum(start <= t < start+width for t, *_ in full[part])
        events, swing, _ = performance.perform(p, part, full[part])
        expected = []
        for t, d, k, v, *_ in events[first:first+count]:
            a = drums.apply_swing(t, swing)-start
            if min(width, a+d) > max(a, 0):
                expected.append((max(a, 0), min(width, a+d), k, v))
        assert notes == expected
    signature = variation.signature(p)
    assert signature == variation.signature(p, played=view)
    assert signature["kick"] == [t-start for t, k, v in full["drums"]
                                  if k == "kick" and start <= t < start+32]
    assert producer._features(p) == producer._features(p, preview=(view, width))
    assert p == saved


@pytest.mark.parametrize("idea,seed,label", [
    ("Travis Scott hard trap beat switch", 6731, "Hook"),
    ("Drake type rap beat", 6732, "Space"),
    ("R&B with a wordless duet", 6733, "Bounce"),
    ("country shuffle with fiddle and harmonica", 6731, "Hook"),
    ("country ballad with a singer", 6732, "Space"),
    ("late night R&B with vocal chops", 6733, "Bounce"),
    ("dark trap, melodic 808 and 4 bar hook", 6731, "Hook"),
    ("country instrumental with a guitar solo", 6733, "Bounce"),
    ("R&B beat with vocal chops and singing glasses", 6733, "Space"),
    ("slow R&B with a duet, ocarina and grand piano", 6731, "Hook"),
    ("hazy trap beat switch to felt piano, glass melody", 6732, "Bounce"),
    ("R&B with vocal harmonies", 6731, "Hook"),
    ("country trap with vocals and an 808", 6731, "Bounce"),
])
def test_early_ranking_keeps_all_audible_events_and_the_history_signature(idea, seed, label):
    p = producer._take(E.make_plan(idea, seed=seed, length="auto_song", flow="auto",
                                   humanize=.79, swing=.21), label)
    if "harmony" in refrain.available(p):
        p = refrain.toggle(p, "harmony", False)
    saved = deepcopy(p)
    full = producer._preview(p)
    early = producer._preview(p, ranking=True)
    a, width = full
    b, other = early
    assert (width, a.start, a.verse) == (other, b.start, b.verse)
    assert b.start == compare.passages(p)["Hook"][0]
    assert not E.score_changes(a, b)
    assert sum(map(len, b.source.values())) < sum(map(len, a.source.values()))
    assert producer._played_hook(p, a, width) == producer._played_hook(p, b, width)
    assert producer._features(p, preview=full) == producer._features(p, preview=early)
    assert variation.signature(p, played=b) == variation.signature(p)
    assert p == saved


@pytest.mark.parametrize("idea,seed,part", [
    ("hazy trap beat with a flute", 6735, "counter"),
    ("Travis Scott hard trap beat switch", 6732, "melody"),
    ("late-night R&B with electric bass", 6735, "bass"),
])
def test_ranking_finds_the_next_player_entrance_after_a_rest_in_one_pass(idea, seed, part, monkeypatch):
    p = producer._take(E.make_plan(idea, seed=seed, length="auto_song", flow="auto"), "Hook")
    full, width = producer._preview(p)
    stop = full.start + width
    next_note = next(row for row in full.source[part] if row[0] >= stop)
    assert next_note[0] >= stop+64 and performance.needs_next_pitch(p, part)
    if part == "counter":
        # The harp plays the same note again after sitting out sixteen bars.
        # A four-bar lookahead would give the last note a different damper.
        assert next_note[2] == full[part][-1][2]
        cut = E.arrangement.score(p, E.sections(p), through_bar=stop//16+4)[0]
        early = producer._HookScore(cut, full.start, width, full.verse)
        assert producer._played_hook(p, early, width)[part] != producer._played_hook(p, full, width)[part]
    writes = []
    original = E.arrangement.score
    def track(*args, **kwargs):
        result = original(*args, **kwargs)
        writes.append(result[1])
        return result
    monkeypatch.setattr(E.arrangement, "score", track)
    view, _ = producer._preview(p, ranking=True)
    assert len(writes) == 1 and next_note[0]//16 < writes[0] < sum(s[1] for s in E.sections(p))
    assert next_note in view.source[part]
    assert producer._played_hook(p, view, width) == producer._played_hook(p, full, width)


def test_ranking_keeps_full_player_assignments_masks_and_edits():
    p = producer._take(E.make_plan("country song with fiddle, acoustic guitar and pedal steel",
                                   seed=6731, length="auto_song", flow="auto"), "Hook")
    sung = E.voices.change(p, "refrain")
    guest = E.songcraft.change(sung, "trade_leads", True)
    local = E.make_plan("space trap beat switch, no drums in verse two", seed=6732, length="auto_song")
    for plan in (guest, local, dict(p, edited_parts=["counter"])):
        view, _ = producer._preview(plan, ranking=True)
        assert not E.score_changes(view.source, E.arrange(plan)[0])


def test_shortlist_preserves_rank_with_saved_history_and_cancels_during_scoring(tmp_path, monkeypatch):
    from sib_studio.core.beatgen.brain import BeatBrain
    path = tmp_path/"history.json"
    brain = BeatBrain(str(path))
    brief = "late night R&B, wordless duet with electric bass"
    brain.remember_song(E.make_plan(brief, length="auto_song", seed=1337))
    saved = path.read_bytes()
    args = dict(idea=brief, length="auto_song", seed=1301, brain=brain)
    calls = 0
    def cancelled():
        nonlocal calls
        calls += 1
        return calls == 15
    with pytest.raises(InterruptedError):
        producer.shortlist(cancel=cancelled, **args)
    assert calls == 15 and path.read_bytes() == saved
    ranked = producer.shortlist(**args)
    monkeypatch.setattr(producer, "_ranking_score", lambda *args: None)
    assert producer.shortlist(**args) == ranked
    assert path.read_bytes() == saved


def test_cost_uses_the_held_register_and_heard_dynamics():
    p = E.make_plan("atmospheric rap instrumental", seed=5, humanize=0, bpm=126, length="loop")
    score = dict(melody=[(1, 4, 73, 88)], counter=[], bass=[], chords=[])
    def cost(pitch, length=4, level=82):
        return producer._harmonic_cost(p, dict(score, chords=[(1, length, pitch, level)]), 64)
    assert cost(72) > cost(60) > cost(60, level=46) > 0
    assert cost(59) == cost(72, .6) == cost(60, level=26) == 0
    assert producer._harmonic_cost(p, dict(score, bass=[(1, 4, 36, 90, None)]), 64) > 0
    assert producer._harmonic_cost(p, dict(score, bass=[(1, 1.5, 36, 90, 38)]), 64) == 0


@pytest.mark.parametrize("length", ("loop", "loop8", "auto_song"))
def test_shortlist_skips_muted_layers_without_retiming_the_singers(length):
    p = E.make_plan("slow R&B with a wordless duet, no vocal chops or harmonies",
                    length=length, seed=2364, flow="auto", swing=.33, humanize=.83)
    q = refrain.toggle(refrain.toggle(p, "harmony", True), "cut", True)
    saved = deepcopy(p)
    assert refrain.muted_layers(p) == {"harmony", "cut"}
    assert E.arrange(p) == E.arrange(q)
    view, offset = producer._preview(p)
    full = E.arrange(p)[0]["counter"]
    before = producer._preview(q)[0]["counter"]
    line = view["counter"]
    assert full == view.source["counter"]
    assert line == refrain.audible(p, before) and line
    assert set(line.roles.values()) <= {"lead", "reply"}
    assert all(line.roles[t,m] == before.roles[t,m] for t,d,m,v in line)
    width = offset or (128 if length == "loop8" else 64)
    heard = producer._played_hook(p, view, width)["counter"]
    played, swing, _ = performance.perform(q, "counter", full)
    assert swing == 0
    expected = [(t-view.start, min(t+d-view.start, width), m, v)
                for t,d,m,v,role in played if view.start <= t < view.start+width
                and role in ("lead", "reply")]
    np.testing.assert_allclose(heard, expected, atol=1e-7)
    assert producer._features(p, preview=(view, offset)) == producer._features(p)
    assert p == saved


def test_muting_the_entire_vocal_scores_the_audible_instrumental():
    p = E.make_plan("late night rap with a wordless duet", seed=2404, flow="auto", length="auto_song")
    for name in refrain.available(p):
        p = refrain.toggle(p, name, False)
    view, width = producer._preview(p)
    assert not view["counter"] and view.source["counter"]
    assert not producer._played_hook(p, view, width)["counter"]
    assert producer._features(p) == producer._features(p, preview=(view, width))


@pytest.mark.parametrize("text,parts", [
    ("psychedelic trap, only drums and a deep 808", {"drums", "bass"}),
    ("country drums only", {"drums"}),
    ("after hours bass only", {"bass"}),
    ("country instrumental with chords only", {"chords"}),
    ("dark trap, drums + 808 only", {"drums", "bass"}),
    ("modern country, drums and chords only", {"drums", "chords"}),
    ("country beat without chords or lead melody", {"drums", "bass", "counter"}),
])
def test_reduced_band_keeps_only_the_requested_players(text, parts):
    p = E.make_plan(text, seed=2368, flow="auto", length="auto_song")
    assert all(mask and mask <= parts for _, _, _, mask in E.sections(p))
    score, bars = E.arrange(p)
    assert {k for k in E.PARTS if score[k]} == parts
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p))) == (score, bars)
    assert E.sections(E.reroll(p, "drums")) == E.sections(p)
    assert {k for k, notes in E.arrange(dict(p, custom_sections=[["Hook", 8, 1., E.PARTS]]))[0].items()
            if notes} == set(E.PARTS)
    if "808" in text:
        assert p["sounds"]["bass"] == "synth:808"
    assert variation.signature(p)["kick"] == [t for t, k, _ in producer._preview(p)[0]["drums"]
                                              if k == "kick" and t < 32]
    if "counter" not in parts:
        # A silent lead should never decide between drum grooves.
        v = producer._features(p)
        assert v[0] > -1
        assert producer._features(dict(p, melody=[(0, 1, 72, 90)], counter=[])) == v


@pytest.mark.parametrize("text", [
    "no chord extensions", "only drums and piano", "only drums in the intro",
    "bass only during the hook", "only bass slides", "no chords in the bridge",
    "no drums or bass in the intro", "without chords and melody during the verse",
    "only a guitar solo", "only a bass guitar solo", "acoustic only", "only triplet hats",
])
def test_local_or_narrower_requests_do_not_mute_the_whole_band(text):
    assert not E.parse_idea("country song, "+text).get("omit_parts")


def test_all_players_omitted_has_an_actionable_message():
    with pytest.raises(ValueError, match="at least one player"):
        E.make_plan("country, no chords, bass or drums, no melody or counter melody")


@pytest.mark.parametrize("text", [
    "R&B, drums only with a 2-bar intro",
    "atmospheric rap, only drums and 808, 4-bar intro",
    "country shuffle, bass only", "R&B, chords only", "hard trap beat switch, no drums or bass",
    "atmospheric rap, no chords or drums", "psychedelic trap, no drums, chords, bass or counter melody",
    "after hours, no drums, no chords, no bass or counter melody",
    "hard trap, no drums, chords, bass or melody",
])
def test_automatic_reductions_have_an_entry_and_hand_arranged_rests_are_respected(text):
    p = E.make_plan(text, seed=0, flow="auto", length="auto_song")
    assert p["design"]["reduced_band"] == 1
    if "intro" in text:
        assert E.sections(p)[0][:2] == ("Intro", 2 if "2-bar" in text else 4)
    score, bars = E.arrange(p)
    times = sorted(t for line in score.values() for t,*_ in line)
    assert times[0] <= 12 and times[-1] >= 16*bars-18
    assert max(b-a for a,b in zip(times,times[1:])) <= 34
    q = dict(p, custom_sections=[["Intro", 4, .4, []], ["Hook", 8, 1., E.PARTS]])
    events, size = E.arrange(q)
    assert size == 12 and min(t for part in events.values() for t,*_ in part) >= 64
    assert all(events.values())


def test_drums_only_uses_the_real_hook_and_lets_the_verse_stay_independent():
    p = E.make_plan("atmospheric rap, drums only", seed=4234, length="auto_song", flow="auto")
    saved = deepcopy(p)
    start = compare.passages(p)["Hook"][0]
    events, _ = E.arrange(p)
    pattern = E.pattern_for_editing(p)
    assert E.can_edit_hooks(p)
    assert pattern["drum_events"] == E.arrangement.excerpt(events, [(start,p["loop_bars"]*16)])["drums"]
    grid = pattern["drum_grid_bars"]
    untouched = E.apply_drum_grid_bars(p, grid)
    assert E.arrange(untouched)[0] == events
    grid[0]["kick"][1]["on"] = not grid[0]["kick"][1]["on"]
    changed = E.apply_drum_grid_bars(p, grid)
    after = E.arrange(changed)[0]
    assert E.score_changes(events, after) == {"drums"}
    verse = compare.passages(p)["Verse"][0]
    assert E.arrangement.excerpt(events, [(verse,64)]) == E.arrangement.excerpt(after, [(verse,64)])
    sig = variation.signature(p)
    assert not sig["colors"] and not sig["chords"] and not sig["voicing"]
    assert p == saved


def test_unheard_drum_cues_keep_the_bassist_in_the_band():
    p = E.make_plan("country shuffle, bass only", seed=2368, length="auto_song")
    ev = E.arrange(p)[0]
    assert all(not ev[k] for k in E.PARTS if k != "bass")
    assert any(t%16 == 6 for t,*_ in ev["bass"])
    assert any(t%16 == 14 for t,*_ in ev["bass"])
    pat = E.pattern_for_editing(p)
    assert not pat["drum_events"]
    assert E.apply_drum_grid_bars(p,pat["drum_grid_bars"]) == p
    pat["drum_grid_bars"][0]["kick"][0]["on"] = True
    with pytest.raises(ValueError, match="Add Drums"):
        E.apply_drum_grid_bars(p,pat["drum_grid_bars"])


@pytest.mark.parametrize("text,active", [
    ("atmospheric rap, drums and 808 only", {"drums", "bass"}),
    ("R&B, only a sliding round 808", {"bass"}), ("country shuffle drums only", {"drums"}),
    ("psychedelic trap beat switch, chords only", {"chords"}),
])
def test_reduced_midi_and_wave_stems_print_exactly_the_named_players(tmp_path, monkeypatch, text, active):
    p = E.make_plan(text, seed=145, length="loop", flow="auto")
    before = deepcopy(p)
    sr = 12000
    score, _ = E.arrange(p)
    assert {k for k, v in score.items() if v} == active
    assert p["ambience"]["scene"] == "off"
    if "sliding" in text:
        assert any(n[-1] is not None for n in score["bass"])
    raw, mix = E.render(p, sr)
    assert np.isfinite(mix).all() and .08 < float(np.max(np.abs(mix))) < .9
    units = E.render_units(p, sr)
    assert set(E.aligned_stems(p, units, None, sr)) == active
    for part, bus in units.items():
        assert bool(bus.any()) == (part in active)
    tracks = set()
    original = E._track
    def capture(part, msgs, program, **kw):
        if any(msg[0] & 0xf0 == 0x90 for _, _, msg in msgs):
            tracks.add(part)
        return original(part, msgs, program, **kw)
    monkeypatch.setattr(E, "_track", capture)
    paths = [Path(path) for path in E.export_stems_pack(p, raw, mix, sr, str(tmp_path))]
    assert tracks == active
    wavs = [path for path in paths if path.suffix == ".wav"]
    assert len(wavs) == len(active)+1
    assert all(sf.info(w).subtype == "PCM_24" and sf.info(w).frames == len(mix) for w in wavs)
    assert E.arrange(E.load_plan_json(next(tmp_path.glob("*.sibbeat.json"))))[0] == score
    assert p == before
