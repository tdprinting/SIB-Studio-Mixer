"""Local directions follow a section when the arrangement or the players change."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import compare, engine as E, mixing, producer, songcraft, variation, voices


def performances(plan, role):
    score, _ = E.arrange(plan)
    offset = 0
    for name, bars, _, parts in E.sections(plan):
        if role == name:
            played = {k: [(t-offset, *rest) for t, *rest in line if offset <= t < offset+bars*16]
                      for k, line in score.items()}
            actual = {k for k in played if played[k]}
            assert (actual - {"melody"} if "melody_soft" in parts else actual) <= parts
            yield actual, parts, played
        offset += 16*bars


@pytest.mark.parametrize("cue", [
    "no lead in the verses", "no melody during verses", "without a verse melody",
    "skip the verse lead", "no melodic verses", "leave out the lead melody during the verse",
])
def test_removing_a_verse_line_keeps_the_instrumental_hook(cue):
    bare = E.make_plan("R&B instrumental", seed=6511)
    p = E.make_plan("R&B instrumental, "+cue, seed=6511)
    assert p["idea"].endswith(cue) and p["length"] == "auto_song"
    assert p["sounds"] == bare["sounds"] and not p["design"].get("omit_parts")
    assert not songcraft.active(p, "open_hook") and not songcraft.available(p, "verse_theme")
    assert all("melody" not in played for played, _, _ in performances(p, "Verse"))
    assert [hits["melody"] for _,_,hits in performances(p, "Hook")] == [
        hits["melody"] for _,_,hits in performances(bare, "Hook")]
    assert songcraft.active(p, "hook_harmony")


@pytest.mark.parametrize("cue,visit", [
    ("no lead during the first verse", 0), ("no melody for verse 1", 0),
    ("no first-verse melody", 0), ("no lead line in verse two", 1),
    ("no melody on the final verse", 1), ("no lead during the last verse", 1),
])
def test_a_selected_verse_mute_moves_with_the_section(cue, visit):
    p = E.make_plan("after hours instrumental, "+cue, seed=6511)
    assert songcraft.active(p, "verse_theme")
    for order in ("tease", "rise", "late", "middle"):
        q = producer.restructure(p, order)
        verses = list(performances(q, "Verse"))
        assert "melody" not in verses[visit][0]
        assert len(verses[1-visit][2]["melody"]) > 4
        assert all("melody" in band for band, _, _ in performances(q, "Hook"))
    single_muted = visit == 0 or "last" in cue or "final" in cue
    assert songcraft.available(dict(p, length="short"), "verse_theme") == (not single_muted)


@pytest.mark.parametrize("idea", [
    "atmospheric rap beat", "hard trap beat switch", "R&B instrumental", "country ballad", "country shuffle",
    "after hours with a wordless duet", "soul rap", "country trap with a moving 808",
])
def test_only_and_exclusions_retain_the_band_elsewhere_and_recall(idea, monkeypatch):
    text = idea+", drums only in the intro, no drums or bass in the first verse, only chords in the bridge"
    p = E.make_plan(text, seed=1043, flow="auto")
    snapshot = deepcopy(p)
    assert p["length"] == "auto_song" and not p["design"].get("omit_parts")
    assert next(performances(p, "Intro"))[0] == {"drums"}
    assert next(performances(p, "Bridge"))[0] == {"chords"}
    first, second = performances(p, "Verse")
    assert "chords" in first[0] and not {"drums", "bass"}.intersection(first[0])
    assert {"drums", "bass", "chords"} <= second[0]
    assert all({"drums", "bass", "chords"} <= played for played,_,_ in performances(p, "Hook"))
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p))) == E.arrange(p)
    monkeypatch.setattr("random.randrange", lambda *args: 4481)
    for part in ("drums", "melody"):
        q = E.reroll(p, part)
        assert E.sections(q) == E.sections(p)
    form = [["Verse", 8, .8, E.PARTS], ["Hook", 8, 1., E.PARTS]]
    assert {"drums", "bass"} <= next(performances(dict(p, custom_sections=form), "Verse"))[0]
    assert p == snapshot


def test_a_named_player_can_lay_out_without_changing_the_cast():
    p = E.make_plan("country instrumental, no drums, piano chords, or lead guitar during the first verse",
                    seed=7152, sounds={"chords": "live:grand", "melody": "live:twang"})
    first, second = performances(p, "Verse")
    assert first[0] == {"bass"}
    assert {"chords", "melody", "bass", "drums"} <= second[0]
    q = dict(p, sounds=dict(p["sounds"], chords="live:strings"))
    assert next(performances(q, "Verse"))[0] == {"chords", "bass"}
    assert "chords" in next(performances(p, "Hook"))[0]


def test_numbered_and_final_choruses_stay_independent_of_the_singer():
    p = E.make_plan("country song with a duet, no vocals in the first verse, no 808 on chorus 2, "
                    "no bass during the second hook, no drums for the last chorus", seed=710)
    assert voices.used(p)
    assert "counter" not in next(performances(p, "Verse"))[0]
    hooks = list(performances(p, "Hook"))
    assert len(hooks) == 3 and all("counter" in cast for cast, _, _ in hooks)
    assert ["bass" in cast for cast, _, _ in hooks] == [True, False, True]
    assert ["drums" in cast for cast, _, _ in hooks] == [True, True, False]
    recast = producer.change_instruments(p, "session")
    assert [row for row in E.sections(recast) if row[0] in ("Hook", "Verse")] == [
        row for row in E.sections(p) if row[0] in ("Hook", "Verse")]
    dry = E.make_plan("after hours instrumental, no vocals in verse two", seed=710)
    assert not voices.used(dry)


def test_drumless_and_bassless_are_local_and_the_808_can_be_named():
    p = E.make_plan("psychedelic trap with a deep 808, drumless intro and bassless second verse, "
                    "no 808 in the first hook", seed=314)
    assert p["sounds"]["bass"] == "synth:808" and not p["design"].get("omit_parts")
    assert "drums" not in next(performances(p, "Intro"))[0]
    assert ["bass" in group for group, _, _ in performances(p, "Verse")] == [True, False]
    assert ["bass" in group for group, _, _ in performances(p, "Hook")] == [False, True, True]
    q = dict(p, sounds=dict(p["sounds"], bass="live:bass"))
    assert "bass" in next(performances(q, "Hook"))[0]
    assert not E.parse_idea("melodic trap with a drumless intro").get("omit_parts")
    assert E.parse_idea("drumless atmospheric rap")["omit_parts"] == ["drums"]


def test_auditions_and_editor_use_the_audible_hook():
    idea = "atmospheric rap, only drums and a deep 808 in the hooks"
    for p in producer.shortlist(idea=idea, seed=7452):
        assert p["sounds"]["bass"] == "synth:808"
        assert all(group == {"drums", "bass"} for group, _, _ in performances(p, "Hook"))
        start, _ = compare.passages(p)["Hook"]
        score, _ = E.arrange(p)
        preview, width = producer._preview(p)
        editor = E.pattern_for_editing(p)
        assert not any(editor[k] for k in ("melody", "counter", "chords"))
        assert editor["drum_events"] == [(round(t-start,5),k,v) for t,k,v in score["drums"]
                                         if start <= t < start+16*p["loop_bars"]]
        assert width and not any(t < width for k in ("melody", "counter", "chords") for t,*_ in preview[k])
        signature = variation.signature(p)
        assert signature["chords"] == [] and signature["kick"]
        assert producer._features(p)[0] > -1.


def test_global_mutes_are_not_reinstated_by_local_requests():
    p = E.make_plan("atmospheric rap, no bass, only drums and bass in the intro, no melody during the verses",
                    seed=614)
    assert p["design"]["omit_parts"] == ["bass"]
    assert next(performances(p, "Intro"))[0] == {"drums"}
    assert not E.arrange(p)[0]["bass"]
    with pytest.raises(ValueError, match="at least one player"):
        E.sections(E.make_plan("country song, no drums, only drums in the intro", seed=57))


@pytest.mark.parametrize("idea", ["R&B instrumental", "after hours instrumental"])
def test_the_bassist_marks_the_downbeat_when_left_alone(idea):
    p = E.make_plan(idea+", only bass during the second verse", seed=1042)
    first, second = performances(p, "Verse")
    assert "drums" in first[0] and second[0] == {"bass"}
    assert second[2]["bass"][0][0] == 0
    assert not any(group[0] == {"bass"} for group in performances(p, "Hook"))


def test_local_rest_covers_effect_tails_and_the_actual_rendered_buses():
    p = E.make_plan("atmospheric rap, only chords in the verse, no drums on the final hook",
                    length="short", bpm=146, seed=7150, environment="off")
    sr = 12000
    step = 15./p["bpm"]
    frame = lambda bar: round(bar*16*step*sr)
    units = E.render_units(p, sr)
    fx = mixing.transition_track(p, E.sections(p), step, max(map(len,units.values())), sr)
    for part, audio in units.items():
        assert np.isfinite(audio).all()
        verse = audio[frame(12):frame(24)]
        if part == "chords":
            assert np.max(np.abs(verse)) > .01
        else:
            assert not np.any(verse)
    assert np.max(np.abs(units["drums"][frame(4):frame(12)])) > .01
    assert not np.any(units["drums"][frame(24):frame(32)])
    if fx is not None:
        assert not np.any(fx[frame(12):frame(32)])
    # The hand-edited form has the same notes, but natural releases once
    # again cross into the empty bars. Old printed stems cannot be reused.
    q = dict(p, custom_sections=E.serialize_sections(p))
    before = E.arrange(p)[0]
    assert not E.reusable_units(p, q, before, before, [], units)


@pytest.mark.parametrize("idea,cue,cast", [
    ("atmospheric rap", "only piano", {"chords": "live:grand"}),
    ("country instrumental", "just acoustic guitar", {"chords": "live:guitar"}),
    ("R&B instrumental", "felt piano only", {"chords": "live:felt"}),
    ("country song", "just fiddle and guitar", {"melody": "live:solo", "chords": "live:guitar"}),
    ("country duet", "only vocals and banjo", {"melody": "live:banjo", "counter": "live:voxair"}),
])
def test_named_players_open_the_song_without_replacing_a_full_hook(idea, cue, cast):
    p = E.make_plan(f"{idea}, {cue} in the intro", seed=1043)
    assert p["length"] == "auto_song"
    actual, _, score = next(performances(p, "Intro"))
    assert {k: p["sounds"][k] for k in actual} == cast
    assert min(t for part in actual for t,*_ in score[part]) < 16
    assert all({"drums", "bass", "chords"} <= heard for heard,_,_ in performances(p, "Hook"))


@pytest.mark.parametrize("idea", ["after hours instrumental", "psychedelic trap beat switch", "country shuffle"])
def test_drum_sections_follow_their_visits_without_rewriting_bass(idea):
    base = E.make_plan(idea, seed=4337, flow="auto", length="auto_song")
    p = E.make_plan(idea+", no kicks and no hi-hats in the first verse and on the last chorus, "
                       "no backbeat in verse two", seed=4337, flow="auto", length="auto_song")
    assert not p["design"].get("omit_parts")
    assert E.sections(p) == E.sections(base)
    assert p["transitions"] == base["transitions"]
    assert p["sounds"] == base["sounds"]
    assert E.arrange(p)[0]["bass"] == E.arrange(base)[0]["bass"]
    for q in (p, E.deserialize_plan(E.serializable_plan(p))):
        one, two = performances(q, "Verse")
        hands = {"snare", "rim", "snap", "clap"}
        muted = {"kick", "hat", "openhat", "pedal"}
        kit = lambda row: {k for t,k,v in row[2]["drums"]}
        assert not kit(one) & muted and kit(one) & hands
        assert "kick" in kit(two) and not kit(two) & hands
        first, *_, last = performances(q, "Hook")
        assert "kick" in kit(first) and not kit(last) & muted
        assert all(s["bass"] for _, _, s in performances(q, "Hook"))
    custom = dict(p, custom_sections=E.serialize_sections(p))
    assert E.arrange(custom)[0]["drums"] == E.arrange(dict(base, custom_sections=custom["custom_sections"]))[0]["drums"]


def test_kit_restrictions_and_full_mutes_do_not_collide():
    p = E.make_plan("trap song, no kick drum, no bass or snare in the first verse, "
                    "no drums in the intro or the final chorus", seed=3124, flow="auto")
    assert p["design"]["omit_hits"] == ["kick"] and not p["design"].get("omit_parts")
    first, second = performances(p, "Verse")
    assert "bass" not in first[0] and all(k != "snare" for _,k,_ in first[2]["drums"])
    assert "bass" in second[0]
    assert not any(k == "kick" for _, k, _ in E.arrange(p)[0]["drums"])
    assert "drums" not in next(performances(p, "Intro"))[0]
    assert "drums" not in list(performances(p, "Hook"))[-1][0]
    assert not variation.signature(p)["kick"]
    assert producer._features(p)[0] > -6.


def test_a_drumless_hook_grid_cannot_silence_the_rest_of_the_song():
    p = E.make_plan("atmospheric rap with only keys in the hooks", seed=7198)
    bars = E.pattern_for_editing(p)["drum_grid_bars"]
    assert not E.can_edit_hooks(p)
    assert E.apply_drum_grid_bars(p, bars) is p
    bars[0]["kick"][0] = True
    with pytest.raises(ValueError, match="Arrangement"):
        E.apply_drum_grid_bars(p, bars)


@pytest.mark.parametrize("cue,off,keep", [
    ("no bass or snare", {"snare"}, {"clap", "kick"}),
    ("no kick or snare", {"kick", "snare"}, {"clap"}),
    ("no kick, clap or side-stick", {"rim", "clap", "kick"}, {"snare"}),
    ("no hand claps or kick or snare", {"kick", "snare", "clap"}, {"hat"}),
    ("no kick or cymbals", {"kick", "hat", "openhat", "crash", "pedal", "ride"}, {"snare"}),
])
def test_an_excluded_hand_stroke_cannot_become_a_positive_choice(cue, off, keep):
    p = E.make_plan("hard trap song, "+cue, seed=1510, flow="auto")
    played = {k for _,k,_ in E.arrange(p)[0]["drums"]}
    assert not played & off and keep <= played
    assert p["idea"].endswith(cue)


@pytest.mark.parametrize("cue,bars,cast", [
    ("two bar piano-only intro", 2, {"chords":"live:grand"}),
    ("eight-bar acoustic guitar intro", 8, {"chords":"live:guitar"}),
    ("4 bar intro with only felt piano", 4, {"chords":"live:felt"}),
    ("one-bar intro with just piano and guitar", 1, {"chords":"live:grand", "melody":"live:guitar"}),
    ("intro with only lead guitar", None, {"melody":"live:guitar"}),
])
def test_counted_openings_remain_songs_even_without_a_named_flow(cue, bars, cast):
    p = E.make_plan("hard trap, "+cue, seed=1510)
    assert p["length"] == "auto_song" and producer.can_set_intro(p)
    if bars:
        assert E.sections(p)[0][:2] == ("Intro", bars)
    played,_,_ = next(performances(p, "Intro"))
    assert {k:p["sounds"][k] for k in played} == cast
    assert E.sections(producer.set_intro(p, 0))[0][0] != "Intro"


@pytest.mark.parametrize("idea,cue,hits", [
    ("R&B instrumental", "intro with only a kick and hand claps", {"kick", "clap"}),
    ("country shuffle", "kick and snare only in the intro", {"kick", "snare"}),
    ("after hours", "hi hats only in the intro", {"hat"}),
    ("country trap", "a kick-only intro", {"kick"}),
    ("psychedelic trap", "just a shaker for the intro", {"shaker"}),
    ("atmospheric rap", "only a side stick on the intro", {"rim"}),
])
def test_one_or_two_drums_can_carry_an_opening(idea, cue, hits):
    p = E.make_plan(idea+", "+cue, seed=1042, flow="auto")
    assert p["design"]["section_parts"][0]["only_hits"]
    actual,_,row = next(performances(p, "Intro"))
    assert actual == {"drums"} and {k for t,k,v in row["drums"]} == hits
    assert {int(t//16) for t,*_ in row["drums"]} == set(range(E.sections(p)[0][1]))
    assert all(len({k for t,k,v in s["drums"]}) > 2 for _,_,s in performances(p,"Hook"))
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p))) == E.arrange(p)


@pytest.mark.parametrize("idea", ["trap loop, no kick", "country shuffle, no kicks", "R&B instrumental, no kick in the hooks"])
def test_hat_grid_edits_on_a_kickless_groove_preserve_the_bassist(idea):
    p = E.make_plan(idea, seed=1042, flow="auto")
    original = E.pattern_for_editing(p)
    assert original["bass"] and not any(k == "kick" for _,k,_ in original["drum_events"])
    grid = deepcopy(original["drum_grid_bars"])
    grid[0]["hat"][7].update(on=True, vel=82)
    q = E.apply_drum_grid_bars(p, grid, hooks_only=False)
    bass = lambda plan: [(t, n) for t,d,n,*_ in E.pattern_for_editing(plan)["bass"]]
    assert bass(p) == bass(q)
    assert E.arrange(q)[0]["bass"]
    if "hooks" in idea:
        grid[0]["kick"][3]["on"] = True
        with pytest.raises(ValueError, match="Arrangement"):
            E.apply_drum_grid_bars(p, grid)
    else:
        grid[0]["kick"][3]["on"] = True
        changed = E.apply_drum_grid_bars(q, grid, hooks_only=False)
        assert [t for t,n in bass(changed) if t < 16] == [3]
        assert [(t,n) for t,n in bass(changed) if t >= 16] == [(t,n) for t,n in bass(q) if t >= 16]
    assert bass(E.deserialize_plan(E.serializable_plan(q))) == bass(q)
    cleared = [{k:[dict(cell,on=False) for cell in cells] for k,cells in b.items()} for b in grid]
    assert not E.arrange(E.apply_drum_grid_bars(q, cleared, hooks_only=False))[0]["bass"]


@pytest.mark.parametrize("idea", ["psychedelic trap, low 808, no kick", "country shuffle, no kick",
                                   "R&B instrumental, no kick in the hooks"])
def test_silent_kick_cues_follow_the_grid_through_octave_and_chord_edits(idea, monkeypatch):
    p = E.T.set_octaves(E.make_plan(idea, seed=1042, flow="auto"), {"bass": 1})
    before = deepcopy(p)
    original = E.pattern_for_editing(p)
    grid = deepcopy(original["drum_grid_bars"])
    grid[0]["hat"][7].update(on=True, vel=82)
    single = {k:[c["on"] for c in v] for k,v in grid[0].items()}
    expected = [(t,m,g) for t,_,m,_,g in original["bass"]]
    assert expected
    for q in (E.apply_drum_grid(p, single), E.apply_drum_grid_bars(p, grid, hooks_only=False)):
        assert [(t,m,g) for t,_,m,_,g in E.pattern_for_editing(q)["bass"]] == expected
        assert not any(k == "kick" for _,k,_ in q["drum_events"])
    grid[1]["hat"][3].update(on=True, vel=69, div=3)
    q = E.apply_drum_grid_bars(q, grid, hooks_only=False)
    assert [(t,m,g) for t,_,m,_,g in E.pattern_for_editing(q)["bass"]] == expected
    monkeypatch.setattr("random.randrange", lambda *args: 3519)
    for r in (E.reroll(q, "bass"), E.reroll(q, "chords"), E.update_chord_bar(q, 0, 3),
              E.deserialize_plan(E.serializable_plan(q))):
        assert [t for t,*_ in r["bass"]] == r["rhythm"]["silent_kicks"] == [t for t,_,_ in expected]
        assert not any(k == "kick" for _,k,_ in E.arrange(r)[0]["drums"])
    assert "silent_kicks" not in E.reroll(q, "drums")["rhythm"]
    assert p == before


def test_only_a_cleared_hook_bar_rests_the_bass_on_a_kickless_take():
    p = E.make_plan("psychedelic trap song, no kick", seed=1510, flow="auto")
    grid = deepcopy(E.pattern_for_editing(p)["drum_grid_bars"])
    for cells in grid[0].values():
        for cell in cells:
            cell["on"] = False
    q = E.apply_drum_grid_bars(p, grid, hooks_only=True)
    for (_,_,before), (_,_,after) in zip(performances(p,"Hook"), performances(q,"Hook")):
        assert not [n for n in after["drums"] if n[0] < 16]
        assert after["bass"] == [n for n in before["bass"] if n[0] >= 16]
    for (_,_,before), (_,_,after) in zip(performances(p,"Verse"), performances(q,"Verse")):
        assert after == before


@pytest.mark.parametrize("cue,actual", [
    ("no snare, only kick and snare in the intro", {"kick"}),
    ("no backbeat, intro with just kick and hand claps", {"kick"}),
    ("no hi hats, only hats and snare in the intro", {"snare"}),
    ("no kick or snare, only kick and claps in the intro", {"clap"}),
    ("only closed hi hats and open hi hats in the intro", {"hat", "openhat"}),
])
def test_exposed_kit_respects_exclusions_and_named_articulations(cue, actual):
    p = E.make_plan("atmospheric rap, "+cue, seed=1042, flow="auto")
    _, _, intro = next(performances(p, "Intro"))
    assert {k for _,k,_ in intro["drums"]} == actual
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p))) == E.arrange(p)


@pytest.mark.parametrize("cue,row,name", [("shaker","hat","shaker"), ("snaps","clap","snap")])
def test_an_isolated_player_keeps_their_grid_sound_and_signature(cue, row, name):
    p = E.make_plan(f"atmospheric rap, only {cue} in the hooks", seed=1042, flow="auto")
    rests, players = E.grid_kit(p)
    assert set(E.D.VOICES) - rests == {row} and players[row] == name
    a = E.pattern_for_editing(p)
    signature = variation.signature(p)
    assert not any(signature[k] for k in ("kick", "chords", "colors"))
    assert signature["onsets"] == [round(t) for t,k,v in a["drum_events"] if t < 64]
    original = a["drum_grid_bars"]
    assert E.apply_drum_grid_bars(p, original) == p
    grid = deepcopy(original)
    for bar in grid:
        for c in bar[row]:
            c["on"] = False
    quiet = E.apply_drum_grid_bars(p, grid)
    assert not E.pattern_for_editing(quiet)["drum_events"]
    grid[0][row][3].update(on=True, div=3, vel=81)
    q = E.apply_drum_grid_bars(quiet, grid)
    for _, _, score in performances(q,"Hook"):
        hits = [e for e in score["drums"] if e[0] < 16]
        assert len(hits) == 3 and {k for _,k,_ in hits} == {name}
    assert variation.signature(q)["onsets"] != signature["onsets"]
    assert E.arrange(E.apply_drum_grid_bars(q, original)) == E.arrange(p)
    assert E.arrange(E.deserialize_plan(E.serializable_plan(q))) == E.arrange(q)


@pytest.mark.parametrize("cue,row,voice", [("shaker", "hat", "shaker"), ("snaps", "clap", "snap")])
def test_shared_pad_uses_the_hook_recording_in_both_editors(cue, row, voice):
    p = E.make_plan(f"atmospheric rap, only {cue} in the hooks", seed=1042, flow="auto")
    view = E.pattern_for_editing(p)
    grid = E.D.events_to_grid_bars([], bars=p["loop_bars"])
    grid[0][row][3].update(on=True, vel=86, div=3)
    one = E.apply_drum_grid(p, {k:[c["on"] for c in cells] for k,cells in grid[0].items()})
    assert {k for _,k,_ in one["drum_events"]} == {voice}
    assert all({k for _,k,_ in score["drums"]} == {voice} for _,_,score in performances(one,"Hook"))
    q = E.apply_drum_grid_bars(p, grid)
    sr = 12000
    start, _ = prefix = view.get("_drum_prefix", (0, []))
    pad = E.audition_step(p, grid, 0, row, 3, sr, performed=view["drum_events"], prefix=prefix)
    mix = E.render_raw(q, sr, parts=["drums"])[0]["drums"][voice]
    first = int(E.D.apply_swing(start+3, E.D.swing_for(p))*(15./p["bpm"])*sr)
    assert abs(pad).max() > .01
    np.testing.assert_array_equal(pad[:-200], mix[first:first+len(pad)-200]*.65)


@pytest.mark.parametrize("cue,row,voice", [("shaker", "hat", "shaker"), ("snaps", "clap", "snap")])
def test_shared_rows_change_player_on_the_requested_visit(cue, row, voice):
    p = E.make_plan(f"atmospheric rap, only {cue} in the last hook", seed=1042, flow="auto")
    assert E.grid_kit(p) == (set(), {})
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[0][row][8].update(on=True, div=3, vel=81)
    for hooks_only in (True, False):
        q = E.apply_drum_grid_bars(p, grid, hooks_only=hooks_only)
        *regular, last = [score["drums"] for _,_,score in performances(q, "Hook")]
        assert {k for t,k,v in last} == {voice}
        assert [v for t,k,v in last if 8 <= t < 9] == [55, 68, 81]
        assert any([v for t,k,v in kit if k == row and 8 <= t < 9] == [55, 68, 81] for kit in regular)
        assert E.arrange(q) == E.arrange(E.deserialize_plan(E.serializable_plan(q)))
    custom = dict(q, custom_sections=[["Hook", 8, 1., E.PARTS]])
    assert E.grid_kit(custom) == (set(), {})
    assert [k for t,k,v in E.arrange(custom)[0]["drums"] if 8 <= t < 9 and k == row] == [row]*3


@pytest.mark.parametrize("voice,row", [("snap", "clap"), ("shaker", "hat")])
def test_changing_subdivision_keeps_the_original_player_on_a_mixed_row(voice, row):
    events = [(2, row, 83), (6, voice, 84)]
    grid = E.D.events_to_grid_bars(events)
    grid[0][row][6]["div"] = 2
    changed, _ = E.D.apply_grid_bars_to_events(grid, performed=events)
    assert [k for t,k,v in changed] == [row, voice, voice]


@pytest.mark.parametrize("visit,which", [("first", 0), ("last", -1)])
@pytest.mark.parametrize("mode", ["written", "stack", "clap"])
def test_snare_edit_skips_its_linked_layer_where_only_snaps_play(visit, which, mode):
    p = E.make_plan(f"atmospheric rap, only snaps in the {visit} hook", seed=1042, flow="auto")
    p = E.backbeat.change(p, mode)
    original = E.pattern_for_editing(p)["drum_grid_bars"]
    grid = deepcopy(original)
    grid[0]["snare"][8].update(on=True, div=2, vel=89)
    q = E.apply_drum_grid_bars(p, grid)

    def kits(plan):
        return [row["drums"] for _,_,row in performances(plan, "Hook")]

    before, after = kits(p), kits(q)
    assert before[which] == after[which] and before[which]
    assert [v for t,k,v in after[1] if k == "snare" and 8 <= t < 9] == [61, 89]
    assert after == kits(E.deserialize_plan(E.serializable_plan(q)))
    changed = E.backbeat.change(q, "rim")
    assert not any(k == "rim" and 8 <= t < 9 for t,k,v in kits(changed)[1])
    assert kits(changed)[which] == kits(E.backbeat.change(p, "rim"))[which]
    assert kits(E.apply_drum_grid_bars(q, original)) == before
    # An explicit edit of the shared row itself still owns the visit.
    grid[0]["clap"][8].update(on=True, div=3, vel=82)
    r = E.apply_drum_grid_bars(q, grid)
    assert [v for t,k,v in kits(r)[which] if 8 <= t < 9] == [56, 69, 82]
    grid[0]["clap"][8]["on"] = False
    if original[0]["clap"][8]["on"]:
        assert not [t for t,k,v in kits(E.apply_drum_grid_bars(r, grid))[which] if 8 <= t < 9]


@pytest.mark.parametrize("style", ["hard trap", "after hours", "country shuffle"])
def test_no_intro_and_compound_rests_keep_the_other_players(style):
    p = E.make_plan(style+", no intro, no bass or hand claps", seed=1042)
    assert p["length"] == "auto_song" and E.sections(p)[0][0] != "Intro"
    score, _ = E.arrange(p)
    assert not score["bass"] and score["drums"]
    assert "clap" not in {k for t,k,v in score["drums"]}
