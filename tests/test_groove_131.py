"""Check the rhythm section on the score heard by the editor, the sampler and MIDI."""
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    arrangement, backbeat, compare, drumcraft, drums, engine as E, hi_hats, instrument, producer, production_mix,
    studio_depth, sub_bass, vocal_backing,
)


def song(name="Cold iron", **options):
    preset = next(dict(p) for p in E.BEAT_PRESETS if p["name"].endswith(name))
    preset.pop("name")
    for control in ("swing", "humanize", "glide"):
        if control in preset:
            preset[control] /= 100.
    preset.update(length="auto_song", seed=3200 if name == "Cold iron" else 3203,
                  beat_vocals=False, environment="off")
    preset.update(options)
    return E.make_plan(**preset)


def earlier(plan):
    return dict(plan, design={k: v for k, v in plan["design"].items() if k != "groove_phrasing"})


def test_backbeat_audit_keeps_unwritten_accents_and_duplicate_strikes():
    from tools.audit_beat_generation import _accents
    p = song()
    bar = next(b for i in range(4, 8)
               if drumcraft.ghost_phase(p, b := arrangement.Bar("Verse", 0, i, 16, False, True, .8, 16)) is not None)
    main = (8.02, "snare", 91)
    pickup = (7, "snare", 45)
    assert _accents(p, bar, [pickup, main], "written") == [8.02]
    assert _accents(p, bar, [pickup], "written") == []
    for hit in ((6, "snare", 45), (7, "snare", 94), main, (7, "snare", 8)):
        assert len(_accents(p, bar, [pickup, main, hit], "written")) == 2
    assert len(_accents(earlier(p), bar, [pickup, main], "written")) == 2
    hook = arrangement.Bar("Hook", 0, 3, 8, False, False, 1., 16)
    clap = (8.02, "clap", 64)
    assert _accents(p, hook, [main, clap], "hooks") == [8.02]
    assert len(_accents(p, hook, [main, clap, clap], "hooks")) == 2
    assert len(_accents(p, hook, [main, clap], "written")) == 2
    assert len(_accents(p, hook, [main, (8.04, "clap", 64)], "hooks")) == 2


def test_soft_cross_stick_still_owns_beat_three_and_the_ghost_stays_optional():
    from tools.audit_beat_generation import check_pulse
    p = E.make_plan("dark melodic trap", seed=607524686, style="melodic_trap", flow="late",
                    bpm=130, length="auto_song", humanize=.7, beat_vocals=False,
                    sounds={"chords": "live:stage73", "drums": "kit:nightwire"})
    assert p["rhythm"]["backbeat_anchor"] == 1
    prior = deepcopy(p)
    prior["rhythm"].pop("backbeat_anchor")
    bar = arrangement.Bar("Verse", 0, 1, 16, False, True, .81, 16)
    hit = (8.059, "rim", 54)
    ghost = (9, "rim", 53)
    ticks = [(t, "hat", 69) for t in range(0, 16, 4)]
    punches = [(0, "kick", 104), *ticks, hit, ghost]
    assert hit not in production_mix.hands(prior, bar, punches)
    hands = production_mix.hands(p, bar, punches)
    assert hit in hands and ghost not in hands and not any(t == 8 for t, *_ in hands)
    events, _ = E.arrange(p)
    assert "half-time bars" in check_pulse(p, events)
    quiet = next(n for n in events["drums"] if n[1] == "rim" and n[2] < 62 and abs(n[0] % 16 - 8) < .16)
    for shift in ([], [(quiet[0]+1, *quiet[1:])], [quiet, quiet]):
        changed = [n for n in events["drums"] if n != quiet] + shift
        with pytest.raises(ValueError, match="backbeats"):
            check_pulse(p, dict(events, drums=changed))


def test_automatic_trap_hats_trade_one_accent_without_disturbing_the_pulse():
    from sib_studio.core.beatgen import hi_hats
    p = producer._take(song(flow="late", seed=354016210), "Bounce")
    hats = [(0, "hat", 66), (2, "hat", 57), (4, "hat", 84), (10, "hat", 54), (12, "hat", 82)]
    kit = [*hats, (0, "kick", 104), (3, "kick", 90), (8.02, "clap", 95), (11, "kick", 80)]
    def phrase(plan, ticks=hats):
        return [hi_hats._lean(plan, arrangement.Bar("Hook", 0, i, 8, False, False, 1, 16), ticks, kit)
                for i in range(8)]
    answers = phrase(p)
    assert answers[0] == answers[3] == answers[4] == answers[7] == hats
    changed = [row for row in answers if row != hats]
    assert len(changed) == 2
    assert {t for row in changed for t, k, _ in row if k == "openhat"} in ({2}, {10})
    for row in changed:
        assert [t for t, *_ in row] == [t for t, *_ in hats]
        assert sum(a != b for a,b in zip(row, hats)) == 2
        assert row[0] == hats[0]
    for q in (earlier(p), dict(p, edited_parts=["drums"]), E.set_rhythm(p, "fills", "off"),
              dict(p, design=dict(p["design"], omit_hits=["openhat"]))):
        assert phrase(q) == [hats]*8
    for extra in ([(6, "openhat", 68)], [(2.66, "hat", 34), (10.66, "hat", 34)]):
        assert phrase(p, hats+extra) == [hats+extra]*8


def passages(plan, section):
    start = 0
    for role, bars, _, _ in E.sections(plan):
        if role == section:
            yield start, start+16*bars
        start += 16*bars


def kicks(score):
    return [t for t, k, _ in score["drums"] if k == "kick"]


@pytest.mark.parametrize("seed,swing", [(461061003, 0.), (354016210, .45)])
def test_instrumental_bounce_keeps_the_call_and_answers_its_last_eighth(seed, swing):
    p = producer._take(song(flow="late", seed=seed, swing=swing), "Bounce")
    before, after = (E.arrange(q)[0] for q in (earlier(p), p))
    assert E.score_changes(before, after) == {"bass", "drums"}
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == after
    assert E.arrange(dict(p, design=dict(p["design"], groove_phrasing=0)))[0] == before
    was, now = set(kicks(before)), set(kicks(after))
    assert len(was) == len(now) and len(was-now) >= 5
    assert all(t % 16 == 14 for t in was-now)
    assert all(10 <= t % 16 <= 12 and t-t%16+14 in was-now for t in now-was)
    starts = {t for t, *_ in after["bass"]}
    assert now-was <= starts and not (was-now) & starts
    for role in ("Verse", "Hook"):
        for start, end in passages(p, role):
            assert not any(start <= t < start+32 or end-16 <= t < end for t in was ^ now)
    start, _ = list(passages(p, "Hook"))[-1]
    assert len({tuple(t-s for t in kicks(after) if s <= t < s+16)
                for s in (start, start+32, start+96)}) == 3

    # Even with swing, the kick in the verse double sounds inside the
    # held 808. Follow Kick restores every bass attack at the same feet.
    solo = {t for t, *_ in before["bass"] if t in now and t not in starts}
    assert solo and all(t % 16 in (11, 14) for t in solo)
    def at(t):
        return drums.apply_swing(t, drums.swing_for(p))

    for t in solo:
        assert any(at(s) < at(t) and at(s)+d-at(t) >= .065*p["bpm"]/15
                   for s, d, *_ in after["bass"])
    assert all(at(t)+d <= at(u)+.0001 for (t, d, *_), (u, *_) in pairwise(after["bass"]))
    locked = E.arrange(E.set_rhythm(p, "bass", "lock"))[0]
    assert locked["drums"] == after["drums"]
    assert solo <= {t for t, *_ in locked["bass"]}


def test_bounce_keeps_the_attack_when_the_swung_kick_falls_after_the_release():
    p = producer._take(song(flow="float", seed=3212, swing=.45, bpm=173), "Bounce")
    # A long pickup beginning on five would be shortened by the final
    # pedal release pass, leaving the kick on eleven without a bass note.
    first, _ = next(passages(p, "Verse"))
    score = E.arrange(p)[0]
    assert {first+16*i+t for i in (6, 14) for t in (5, 11, 14)} <= {t for t, *_ in score["bass"]}


def test_bounce_follows_grid_rest_and_explicit_controls():
    p = producer._take(song(flow="late"), "Bounce")
    for q in (E.set_rhythm(p, "fills", "off"), E.set_rhythm(p, "fills", "more"),
              production_mix.change(p, False), dict(p, custom_sections=E.serialize_sections(p)),
              E.apply_note_edits(p, {"bass": [(3, 1.5, 36, 95, None)]}),
              dict(p, take="Space"), dict(p, length="loop8")):
        assert E.arrange(q) == E.arrange(earlier(q))
    bar = arrangement.Bar("Verse", 0, 4, 16, False, False, .8, 16)
    kit = [(0, "kick", 105), (7, "kick", 95), (14, "kick", 78)]
    assert drumcraft.shape(p, bar, kit, 16, "Hook") != kit
    for extra in ("songbook", "vocal_hook", "vocal_fit", "reference", "sketch",
                  "instrument_clip", "kit_source"):
        assert drumcraft.shape(dict(p, **{extra: {"version": 1}}), bar, kit, 16, "Hook") is kit
    hats_off = E.arrange(hi_hats.change(p, "off"))[0]
    assert kicks(hats_off) == kicks(E.arrange(p)[0])
    assert not any(k in ("hat", "openhat") for _, k, _ in hats_off["drums"])
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    for cell in grid[2]["kick"]:
        cell["on"] = False
    for hooks_only in (True, False):
        manual = E.apply_drum_grid_bars(p, grid, hooks_only=hooks_only)
        played = E.arrange(manual)[0]
        for start, _ in passages(p, "Hook"):
            assert not any(start+32 <= t < start+48 for t in kicks(played))
            assert not any(start+32 <= t < start+48 for t, *_ in played["bass"])
        if not hooks_only:
            assert played == E.arrange(earlier(manual))[0]


@pytest.mark.parametrize("name", ["Cold iron", "Palm shadows"])
def test_hook_response_verse_ghosts_and_saved_takes(name):
    p = song(name)
    assert p["design"]["groove_phrasing"] == 1
    saved = deepcopy(p)
    old = earlier(p)
    before, after = (E.arrange(q)[0] for q in (old, p))
    assert p == saved
    for q, expected in ((p, after), (old, before)):
        restored = E.deserialize_plan(E.serializable_plan(q))
        assert restored["design"].get("groove_phrasing") == q["design"].get("groove_phrasing")
        assert E.arrange(restored)[0] == expected
    assert E.arrange(dict(p, design=dict(p["design"], groove_phrasing=0)))[0] == before
    start, end = list(passages(p, "Hook"))[-1]
    # The caller, opening pickup, previous hooks and all verse feet stay put.
    assert [t for t in kicks(after) if t < start+64] == [t for t in kicks(before) if t < start+64]
    assert kicks(before) != kicks(after)
    assert [t for t in kicks(after) if t >= end] == [t for t in kicks(before) if t >= end]
    if name == "Palm shadows":
        def calls(score):
            return {tuple(t-s for t in kicks(score) if s <= t < s+16) for s in range(start, end, 32)}
        assert calls(before) == {(0, 7)}
        assert len(calls(after)) >= 3

    def back(score, strong):
        return [h for h in score["drums"] if h[1] in ("snare", "clap", "rim") and (h[2] >= 65) == strong]
    assert back(after, True) == back(before, True)
    ghosts = set(back(after, False)) - set(back(before, False))
    assert ghosts and all(any(a+64 <= t < b-16 for a, b in passages(p, "Verse")) for t, *_ in ghosts)
    assert all(t not in kicks(after) for t, *_ in ghosts)
    if name == "Cold iron":
        # A softer kick in the repeated double plays under a single root.
        a, b = next(passages(p, "Verse"))
        isolated = {t for t, *_ in before["bass"] if a <= t < b} - {t for t, *_ in after["bass"]}
        assert isolated and isolated <= set(kicks(after))
        assert all(any(s < t < s+d for s, d, *_ in after["bass"]) for t in isolated)


def test_swing_drops_and_follow_kick_share_the_exported_clock(tmp_path, monkeypatch):
    p = song(swing=.45, humanize=1., bpm=220, transitions={"hook_drop_beats": 1.5})
    score = E.arrange(p)[0]
    sw = drums.swing_for(p)
    hits = drums.swing_hits(score["drums"], sw)
    feet = [t for t, k, _ in hits if k == "kick"]
    assert min(b-a for a, b in pairwise(feet)) >= 1.99
    assert all(t in kicks(score) for t, *_ in score["bass"])
    low = [(drums.apply_swing(t, sw), d) for t, d, *_ in score["bass"]]
    assert all(0 < d <= u-t for (t, d), (u, _) in pairwise(low))
    first, last = next(passages(p, "Verse"))
    held = {t for t, *_ in E.arrange(earlier(p))[0]["bass"] if first <= t < last}
    held.difference_update(t for t, *_ in score["bass"])
    assert held
    for t in held:
        foot = drums.apply_swing(t, sw)
        assert any(s < foot and (s+d-foot)*15/p["bpm"] >= .065 for s, d in low)
    gaps = list(studio_depth.hook_rests(p, E.sections(p)))
    assert gaps
    for start, end, _ in gaps:
        assert not any(start <= t < end for t, *_ in hits)
        assert not any(t < end and t+d > start for t, d in low)
    locked = E.arrange(E.set_rhythm(p, "bass", "lock"))[0]
    assert score["drums"] == locked["drums"]
    for role in ("Verse", "Hook"):
        for start, end in passages(p, role):
            assert [t for t, *_ in locked["bass"] if start <= t < end] == [
                t for t in kicks(score) if start <= t < end]
    track, events = E._track, {}

    def capture(name, messages, *args, **kwargs):
        events[name] = list(messages)
        return track(name, messages, *args, **kwargs)

    monkeypatch.setattr(E, "_track", capture)
    E.write_midi(p, tmp_path/"groove.mid")
    assert sorted(t for t, _, msg in events["bass"] if msg[0] == 0x90) == [
        int(t*120) for t, d in low]
    assert sorted((t, *msg[1:]) for t, _, msg in events["drums"] if msg[0] == 0x99) == sorted(
        (int(t*120), E.S.GM_DRUM_NOTE.get(k, 38), v) for t, k, v in hits)


def test_sub_rings_through_the_gap_at_phone_rate():
    p = song()
    start = next(passages(p, "Verse"))[0]+10*16
    region = (start, ("Verse", 1, .8, set(E.PARTS)))
    before, after = (E.render_raw(q, 24000, parts=["bass"], region=region)[0]["bass"]
                     for q in (earlier(p), p))
    step = 24000*15/p["bpm"]
    gap = slice(round(2.2*step), round(3*step))
    assert np.array_equal(after[:, 0], after[:, 1])
    assert np.std(before[gap]) < .001 and np.std(after[gap]) > .02


def test_user_owns_manual_bass_hooks_and_backbeat():
    p = song()
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    for cell in grid[0]["kick"]:
        cell["on"] = False
    q = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    original, edited = (E.arrange(x)[0] for x in (p, q))
    for start, _ in passages(p, "Hook"):
        assert not any(start <= t < start+16 for t in kicks(edited))
        assert not any(start <= t < start+16 for t, *_ in edited["bass"])
    for start, end in passages(p, "Verse"):
        for part in ("drums", "bass"):
            assert [h for h in original[part] if start <= h[0] < end] == [
                h for h in edited[part] if start <= h[0] < end]
    manual = E.apply_note_edits(p, {"bass": [(3, 1.5, 36, 95, None)]})
    assert E.arrange(manual) == E.arrange(earlier(manual))
    assert all(k not in ("snare", "clap", "rim", "snap")
               for _, k, _ in E.arrange(backbeat.change(p, "off"))[0]["drums"])


def test_automatic_phrasing_leaves_placed_notes_breaks_and_slides_alone():
    p = song()
    bar = arrangement.Bar("Verse", 0, 6, 12, False, False, .8, 16)
    for q in (earlier(p), production_mix.change(p, False), E.set_rhythm(p, "fills", "off"),
              dict(p, vocal_fit={"performance": 1}), dict(p, reference={"bpm": 140}),
              dict(p, custom_sections=E.serialize_sections(p)), dict(p, edited_parts=["drums"]),
              dict(p, design=dict(p["design"], omit_hits=["kick"])),
              dict(p, design=dict(p["design"], omit_parts=["bass"]))):
        assert not drumcraft.phrasing(q, bar)
    chart = [(arrangement.Bar("Verse", 0, i, 12, False, False, .8, 16),
              {0, 3, 7}, {"bass", "drums"}) for i in range(12)]
    notes = [(160, 1.6, 33, 105, None), (163, 1.3, 33, 90, None), (166, 2., 33, 91, None)]
    held = list(notes)
    sub_bass._verse_doubles(p, held, chart)
    assert held == [(160, 4.3, 33, 105, None), notes[-1]]
    for q in (E.set_rhythm(p, "bass", "lock"), dict(p, idea="dark trap with a short 808"),
              dict(p, design=dict(p["design"], slide_request=1))):
        unchanged = list(notes)
        sub_bass._verse_doubles(q, unchanged, chart)
        assert unchanged == notes
    for middle in ((163, 1.3, 33, 90, 40), (163, 1.3, 33, 112, None), (163, 1.3, 45, 88, None)):
        line = [notes[0], middle, notes[-1]]
        sub_bass._verse_doubles(p, line, chart)
        assert line == [notes[0], middle, notes[-1]]


@pytest.mark.parametrize("idea", ["country shuffle", "dark trap"])
def test_manual_roll_and_bass_release_stop_at_the_played_hook_rest(idea):
    p = E.make_plan(idea, seed=9113, bpm=111, swing=.45, beat_vocals=False,
                    length="auto_song", transitions={"hook_drop_beats": 1.5},
                    custom_sections=[["Verse", 4, .83, E.PARTS], ["Hook", 8, 1., E.PARTS]])
    grid = drums.events_to_grid_bars([], p["loop_bars"])
    for bar in grid:
        bar["kick"][0]["on"] = bar["kick"][9]["on"] = True
        bar["hat"][9].update(on=True, div=4)
    q = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    assert q["rhythm"]["grid_timing"] == 2
    sw = drums.swing_for(q)
    score = E.arrange(q)[0]
    assert score == E.arrange(E.deserialize_plan(E.serializable_plan(q)))[0]
    hits = drums.swing_hits(score["drums"], sw)
    assert not any(58 <= t < 64 for t, *_ in hits)
    assert next(d for t, d, *_ in score["bass"] if t == 57) == pytest.approx(.55)
    assert sum(57 <= t < 58 and k == "hat" for t, k, _ in hits) == (2 if idea == "country shuffle" else 4)
    assert sum(73 <= t < 75 and k == "hat" for t, k, _ in hits) == 4
    # The saved grid still owns all four strokes. Only playback at the
    # section stop is shortened. Earlier project versions stay unchanged.
    assert q["drum_grid_bars"][3]["hat"][9]["div"] == 4
    old = dict(q, rhythm={k: v for k, v in q["rhythm"].items() if k != "grid_timing"})
    assert next(d for t, d, *_ in E.arrange(old)[0]["bass"] if t == 57) == 1.
    edited = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    before, after = (E.arrange(x)[0] for x in (p, edited))
    for part in ("drums", "bass"):
        assert [h for h in before[part] if h[0] < 64] == [h for h in after[part] if h[0] < 64]


def test_vocal_entries_keep_swung_gates_and_follow_kick_without_changing_older_maps():
    p = song(swing=.45)
    bar = arrangement.Bar("Verse", 0, 1, 8, False, False, .8, 16, root_pc=0, absolute=0)
    kit = [(0, "kick", 119), (8, "snare", 111), (10, "kick", 95), (14, "kick", 87)]
    low = [(0, 5, 36, 108, None), (10, 3.9, 36, 88, None), (14, 1.7, 37, 82, None)]

    def fit(entry, *, version=2, lock=False, line=low):
        guide = dict(version=1, bars=[[1 << entry]*3 + [90, 0, 0]])
        if version == 2:
            guide["rhythm_version"] = 2
        q = E.set_rhythm(p, "bass", "lock") if lock else p
        return vocal_backing.rhythm(dict(q, vocal_fit=guide), bar, kit, line)

    previous = fit(11, version=1)[1]
    assert previous[1][1] == pytest.approx(2.9)
    hits, notes = fit(11)
    assert [t for t, k, _ in hits if k == "kick"] == [t for t, *_ in notes] == [0, 11, 14]
    assert drums.apply_swing(11, drums.swing_for(p))+notes[1][1] == pytest.approx(13.9)
    assert [t for t, *_ in fit(3)[1]] == [0, 10, 14]
    assert [t for t, *_ in fit(3, version=1, lock=True)[1]] == [0, 10, 14]
    hits, notes = fit(3, lock=True)
    assert [t for t, k, _ in hits if k == "kick"] == [t for t, *_ in notes] == [0, 3, 10, 14]
    assert notes[0][1] < 3 and notes[1][2] == 36
    # A slide owns the landing. Leave both players on the original figure.
    hits, notes = fit(3, lock=True, line=[(0, 5, 36, 108, 33), *low[1:]])
    assert notes[0][-1] == 33 and [t for t, k, _ in hits if k == "kick"] == [0, 10, 14]


@pytest.mark.parametrize("style,bpm", [("trap", 137.25), ("country", 117)])
def test_recorded_hook_ending_uses_the_original_slices_and_absolute_clock(style, bpm):
    # A different overtone on each bar exposes a wrong source slice even
    # when two notes share the same pitch. Step 14 rings across the splice.
    rate = instrument.RATE
    timeline = np.arange(9*rate)/rate
    signal = (.21*np.sin(2*np.pi*220*timeline) +
              .11*np.sin(2*np.pi*220*timeline*(2+timeline//2))).astype("f")
    events = tuple((bar*2+s*.125, .31, 57, 90) for bar in range(4) for s in (0, 3, 9, 14))
    evidence = np.zeros((len(events), 128))
    evidence[:, 57] = 1.
    take = instrument.Take(signal, events, evidence, 120., 0.)
    sketch = instrument.build(take, bars=4, index=0, source_bpm=120, keep=True)
    p = E.make_plan(style=style, sketch=sketch, seed=222, humanize=0., swing=.45,
                    beat_vocals=False, length="auto_song",
                    custom_sections=[["Intro", 3, .6, ["chords"]], ["Hook", 9, 1., E.PARTS]])
    p = dict(p, bpm=bpm)
    sr = 12000
    full = E.render_raw(p, sr, parts=["melody"])[0]["melody"]
    for label in ("Hook", "Hook ending"):
        region = compare.passages(p)[label]
        clip = E.render_raw(p, sr, parts=["melody"], region=region)[0]["melody"]
        first = round(region[0]*15/bpm*sr)
        count = round(region[1][1]*16*15/bpm*sr)
        assert np.std(clip[:count]) > .01
        np.testing.assert_array_equal(clip[:count], full[first:first+count])
