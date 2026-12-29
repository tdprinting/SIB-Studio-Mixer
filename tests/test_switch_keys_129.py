"""A second keyboard sound follows the actual double-time bars and shares the Chords fader."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import beat_switch as switch, compare, drums, engine as E, performance, producer


@pytest.mark.parametrize("cue, patch, bars", [
    ("four-bar beat switch to strings", "live:strings", 4),
    ("beat switch to Halo Pad for 8 bars", "synth:halo", 8),
    ("beat-switch for the entire second verse to Prism Pluck", "synth:prism", "verse"),
    ("beat switch over eight bars to the felt piano", "live:felt", 8),
    ("switch the chords to Stage 73 on the beat switch", "live:stage73", None),
])
def test_player_and_count_stay_attached_to_the_switch(cue, patch, bars):
    idea = "Psychedelic trap, 2-bar intro, " + cue + ", Tape Keys chords, Silk Lead, cello replies"
    parsed = E.parse_idea(idea)
    assert parsed["roles"] == ["tapekeys", "silk", "cello"]
    assert parsed["switch_keys"] == patch and parsed["bpm"] is None
    assert E.suggested_length(idea) == "auto_song"
    assert E.suggested_length(idea+", 4 bar loop") == "loop"
    p = E.make_plan(idea, seed=4349)
    assert p["idea"] == idea and E.sections(p)[0][:2] == ("Intro", 2)
    assert p["sounds"]["chords"] == "synth:tapekeys"
    assert p["sounds"]["counter"] == "live:cello"
    assert switch.span(p) == bars
    sid, start, end = switch.key_window(p)
    assert sid == patch and start == compare.passages(p)["Beat switch"][0]
    verse = [n for name,n,*_ in E.sections(p) if name == "Verse"][1]
    assert end-start == 16 * (verse if bars == "verse" else bars or (4 if p.get("rap") else verse))
    recalled = E.deserialize_plan(E.serializable_plan(p))
    for q in (recalled, E._reroll(p, "melody", None, 2490), E._reroll(p, "chords", None, 4413)):
        assert switch.key_window(q) == switch.key_window(p)
    acoustic = producer.change_instruments(p, "acoustic")
    if sid.startswith("synth:"):
        assert not switch.key_window(acoustic)
    assert switch.key_window(producer.change_instruments(acoustic, "restore")) == switch.key_window(p)


def test_automatic_switch_respects_named_players_charts_and_exclusions():
    def make(text, **kw):
        return E.make_plan("psychedelic trap beat switch" + text, seed=4321, **kw)
    assert switch.key_window(make(""))
    for p in (make(" with a piano"), make(" with Tape Keys chords"), make(", same instruments"),
              make(", chords: Am | G | F | Em"), make(", no drums"), make(", no chords"),
              make(" to strings, no strings"), make("", sounds={"chords": "live:stage73"}),
              make("", density="original"), make("", palette="acoustic"),
              make("", length="short"), make(" to Halo Pad", length="loop8")):
        assert "switch_keys" not in p["design"]
        assert not switch.key_window(p)
    assert not switch.supported(E.make_plan("Travis Scott, no beat switch to Halo Pad", seed=4321))
    assert switch.split_keys("trap, beat switch to Felt piano as the lead")[1] is None
    for seed in range(4320, 4332):
        p = E.make_plan("trap beat switch to strings with Prism Pluck lead", seed=seed)
        assert switch.key_window(p)[0] == "live:strings" != p["sounds"]["chords"]
        assert p["sounds"]["melody"] == "synth:prism"
        q = E.make_plan("trap beat switch, no synths", seed=seed)
        assert switch.key_window(q)[0].startswith("live:")


def test_manual_chords_and_custom_sections_retain_ownership():
    p = E.make_plan("trap beat switch to Prism Pluck", seed=4331)
    assert switch.key_window(p)
    for q in (dict(p, custom_sections=E.serialize_sections(p)), dict(p, edited_parts=["drums"]),
              dict(p, sounds=dict(p["sounds"], chords="live:steelgtr")), dict(p, reference={"bpm": 152}),
              dict(p, instrument_clip={"enabled": True}), dict(p, design=dict(p["design"], switch_phrasing=0)),
              E.apply_note_edits(p, {"chords": [(0., 6., 60, 91), (0., 6., 64, 88)]})):
        assert not switch.key_choices(q) and not switch.key_window(q)
        with pytest.raises(ValueError, match="chord sound"):
            switch.change_keys(q, "live:strings")
        assert len(performance.players(q, "chords", p["chords"])) == 1


@pytest.mark.parametrize("humanize", [0., .89])
def test_two_chord_players_share_the_original_clock_and_change_only_their_bus(humanize, tmp_path):
    p = E.make_plan("trap, eight-bar beat switch, chords: Am | F | C | G",
                    sounds={"chords": "live:strings"}, seed=4322, swing=.45, humanize=humanize)
    original = deepcopy(p)
    q = switch.change_keys(p, "synth:velvet")
    score, bars = E.arrange(q)
    assert not E.score_changes(score, E.arrange(p)[0])
    assert E.song_chords(q) == E.song_chords(p)
    assert E.performance_changes(p, q) == {"chords"}
    reuse = E.reusable_units(p, q, score, score, [], dict.fromkeys(E.PARTS, object()))
    assert set(reuse) == set(E.PARTS)-{"chords"}
    first, guest = performance.players(q, "chords", score["chords"])
    _, lo, hi = switch.key_window(q)
    assert guest[1] == [n for n in score["chords"] if lo <= n[0] < hi]
    heard, swing, _ = performance.perform(p, "chords", score["chords"])
    assert sorted(first[2]+guest[2]) == sorted(heard)
    assert swing == first[3] == guest[3]
    assert first[0] is q and guest[0]["sounds"]["chords"] == "synth:velvet"
    path = tmp_path/"chord change.sibbeat.json"
    E.save_plan_json(q, path)
    r = E.load_plan_json(path)
    assert switch.key_window(r) == switch.key_window(q)
    assert performance.players(r, "chords", score["chords"])[1][2] == guest[2]
    assert p == original == switch.change_keys(q, None)


def test_midi_separates_both_chord_players_and_both_lead_players(monkeypatch, tmp_path):
    p = E.make_plan("Psychedelic trap, beat switch to strings for 8 bars with a wordless duet, "
                    "Prism Pluck, Tape Keys, cello", seed=4320, swing=.25)
    tracks = {}
    orig = E._track
    def capture(name, messages, program, **kwargs):
        tracks[name] = (messages, program)
        return orig(name, messages, program, **kwargs)
    monkeypatch.setattr(E, "_track", capture)
    E.write_midi(p, tmp_path/"players.mid")
    assert tracks["melody response"][1][0] == 0xc4
    assert tracks["switch chords"][1] == bytes((0xc5, E.S.session.PATCHES["strings"][1]))
    score = E.arrange(p)[0]["chords"]
    for channel, name, player in zip((1, 5), ("chords", "switch chords"), performance.players(p, "chords", score)):
        actions = [(t, b[1], b[2]) for t, _, b in tracks[name][0] if b[0] == 0x90 | channel]
        assert actions == [(int(drums.apply_swing(t, player[3])*120), m, v) for t, d, m, v in player[2]]
        assert len(actions) == sum(b[0] == 0x80 | channel for _, _, b in tracks[name][0]) > 0


@pytest.mark.parametrize("sid, guest", [("live:grand", "synth:halo"), ("synth:tapekeys", "live:felt")])
def test_second_verse_auditions_keep_the_full_songs_recordings_and_gain(sid, guest):
    sr = 12000
    p = E.make_plan("hard trap, 8-bar beat switch", seed=4352, sounds={"chords": sid},
                    humanize=.8, swing=.4, bpm=151)
    q = switch.change_keys(p, guest)
    def print_keys(plan, section=None):
        return E.render_raw(plan, sr, parts=["chords"], region=section)[0]["chords"]
    old, new = print_keys(p), print_keys(q)
    step = 15*sr/p["bpm"]
    start, end = [round(x*step) for x in switch.key_window(q)[1:]]
    assert np.max(np.abs(new[start:end]-old[start:end])) > .05
    np.testing.assert_array_equal(old[:start-sr//10], new[:start-sr//10])
    np.testing.assert_array_equal(old[end+sr:], new[end+sr:])
    for name in ("Beat switch", "Verse 2 · bars 5–8", "Final hook"):
        region = compare.passages(q)[name]
        at = round(region[0]*step)
        clip = print_keys(q, region)
        lo, hi = sr, round(64*step)-sr
        np.testing.assert_allclose(clip[lo:hi], new[at+lo:at+hi], atol=2.e-6)


@pytest.mark.parametrize("guest", ["synth:halo", "live:felt", "live:strings"])
def test_the_outgoing_keyboard_releases_into_the_next_four_bar_audition(guest):
    sr = 12000
    p = E.make_plan("hard trap, 4-bar beat switch", seed=4352, bpm=143,
                    sounds={"chords":"synth:tapekeys"}, swing=.37, humanize=.72)
    q = switch.change_keys(p, guest)
    _, start, end = switch.key_window(q)
    step = 15./q["bpm"]
    region = compare.passages(q)["Verse 2 · bars 5–8"]
    assert region[0] == end == start + 64
    # Hold the guest patch right up to the change. An intentional drum
    # break in the generated arrangement should not obscure the handover.
    score, bars = E.arrange(q)
    score["chords"] = [(end-6, 6., 60, 91), (end+3, 9., 64, 86)]

    def play(clip=None):
        return E._play_score(q,sr,None,None,["chords"],(score,bars),clip)[0]["chords"]

    whole, clip = play(), play(region)
    assert len(clip) == int((64*step+2.5)*sr)
    at = round(end*step*sr)
    assert np.max(np.abs(whole[at:at+round(2*step*sr)])) > .001
    np.testing.assert_allclose(clip[:sr],whole[at:at+sr],atol=2.e-6)


@pytest.mark.parametrize("bars", [4, 8, "verse"])
def test_switch_level_uses_both_sides_of_the_played_vamp_and_caches_only_meter_results(monkeypatch, bars):
    p = E.make_plan("psychedelic trap beat switch to Prism Pluck", seed=4312,
                    sounds={"chords": "synth:halo"}, swing=.34, humanize=.76)
    p = switch.change(p, bars)
    main, guest, _ = performance.chord_players(p, E.arrange(p)[0]["chords"])
    patch, start, end = switch.key_window(p)
    keep = (0, 1, 4, 5) if end-start > 64 else (0, 1, 2, 3)
    expected = []
    for row, (t,d,m,v) in zip(guest[1], guest[2]):
        i = int((row[0]-start)//16)
        if i in keep:
            at = drums.apply_swing(t, guest[3])-start-16*(i-keep.index(i))
            expected.append((.075+at*15/p["bpm"], d*15/p["bpm"], m,v))
    assert len(expected) > 4
    calls = []
    render = E.S.render_notes
    def capture(sound, notes, step, duration, sr, **kwargs):
        assert step == 1. and sr == 12000 and duration <= 4*240/p["bpm"]+.4
        np.testing.assert_allclose(notes, expected, atol=1.e-7)
        calls.append(sound)
        return render(sound, notes, step, duration, sr, **kwargs)
    monkeypatch.setattr(E.S, "render_notes", capture)
    E.production_mix._player_level.cache_clear()
    values = E.production_mix.trade_levels((main, guest), 12000, "chords")
    assert values == E.production_mix.trade_levels((main, guest), 12000, "chords")
    assert min(values) > 0 and calls == ["synth:halo", patch]


def test_switch_matches_chord_energy_without_the_quieter_melody_reply():
    sr = 12000
    p = E.make_plan("hard trap, eight-bar beat switch", seed=4312, swing=.45, humanize=.42, bpm=154)
    p = dict(p, sounds=dict(p["sounds"], chords="synth:halo"))
    q = switch.change_keys(p, "synth:prism")
    p = switch.change_keys(q, None)
    step = 15*sr/p["bpm"]
    _, a,b = switch.key_window(q)
    def level(plan):
        raw, ev = E.render_raw(plan, sr, parts=["chords"])
        mix = E.process_stems(plan, raw, ev, sr, 15/p["bpm"], False)["chords"]
        return E.production_mix._reference(mix[round(a*step):round(b*step)], sr)
    assert abs(10*np.log10(level(q)/level(p))) < 1.25
