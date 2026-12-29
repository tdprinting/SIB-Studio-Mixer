"""The bassist can lead into a chord change on an existing kick."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import engine as E, producer, sub_bass, theory


def take(text="rap beat with a melodic 808", **kw):
    return E.make_plan(text, **dict(dict(seed=9254, length="loop8"), **kw))


@pytest.mark.parametrize("text", [
    "hip-hop with a moving deep 808", "trap with melodic 808s", "moody rap with 808 pickups",
    "after hours, just drums and a melodic 808", "Travis Scott type instrumental with moving bass",
    "country rap beat, moving sub bass", "R&B song with a deep melodic sliding 808",
])
def test_melodic_request_follows_automatic_bass_and_survives_a_take_change(text):
    p = take(text, seed=9255)
    assert sub_bass.melodic(p)
    for q in (p, E._reroll(p,"bass",None,3584), E._reroll(p,"drums",None,3584),
              E.deserialize_plan(E.serializable_plan(p))):
        assert sub_bass.melodic(q) and q["sounds"]["bass"] == "synth:808"
    assert all(sub_bass.melodic(q) for q in producer.shortlist(idea=text, seed=189, length="loop8"))


@pytest.mark.parametrize("words", [
    "no melodic 808 pickups", "without bass runs", "no bass pickups", "no 808 movement",
    "keep a simple 808", "avoid any 808 pickups",
])
def test_no_pickups_keeps_the_player_and_the_requested_bass_tone(words):
    p = take("atmospheric rap, deep sliding 808, "+words)
    assert sub_bass.supported(p) and not sub_bass.melodic(p)
    assert sub_bass.low(p) and sub_bass.voice(p) == "round"
    assert any(g is not None for *_,g in E.arrange(p)[0]["bass"])


def test_rap_with_an_808_does_not_override_a_named_genre_or_player():
    assert take()["style"] == "melodic_trap"
    assert take("boom bap rap beat with a melodic 808")["style"] == "boombap"
    assert take("country rap beat with a melodic 808")["style"] == "country"
    assert take("rap beat without 808s")["style"] == "boombap"
    for options in (dict(sounds={"bass":"live:bass"}), dict(sounds={"drums":"kit:ref"}),
                    dict(reference={"bpm":140}), dict(palette="acoustic"), dict(density="original")):
        p = take(**options)
        assert "sub_pickups" not in p["design"]


@pytest.mark.parametrize("lower", [False, True])
def test_weak_kicks_change_pitch_without_moving_the_feet_or_a_slide(lower, tmp_path, monkeypatch):
    p = sub_bass.change(take(), lower=lower)
    orig = deepcopy(p)
    unphrased = sub_bass.change(p, pickups=False)
    assert "sub_pickups" not in unphrased["design"]
    assert E.performance_changes(p,unphrased) == {"bass"}
    old, new = (E.arrange(q)[0] for q in (unphrased,p))
    assert E.score_changes(old,new) == {"bass"}
    assert len(old["bass"]) == len(new["bass"])
    scale = set(theory.scale_notes(p["root"], p["scale"]))
    kicks = {t for t,name,_ in new["drums"] if name == "kick"}
    moved = []
    for i, (a,b) in enumerate(zip(old["bass"],new["bass"])):
        if a == b:
            continue
        t,d,m,v,g = b
        assert a[:2] == b[:2] and a[3:] == b[3:] and g is None
        assert t in kicks and t%16 >= 5 and m%12 in scale and (m+1)%12 not in scale
        assert new["bass"][i-1][4] is None and new["bass"][i-1][0]//16 == t//16
        moved.append(t)
    assert moved == [29,73]
    assert E.pattern_for_editing(p)["bass"] == new["bass"]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == new
    assert E.arrange(E._reroll(p, "melody", None, 896))[0]["bass"] == new["bass"]
    captured = {}
    track = E._track
    def watch(name, messages, program, **kw):
        captured[name] = messages
        return track(name, messages, program, **kw)
    monkeypatch.setattr(E, "_track", watch)
    E.write_midi(p, tmp_path/"pickups.mid")
    assert [(t,b[1]) for t,_,b in captured["bass"] if b[0] == 0x90] == [
        (int(E.D.apply_swing(t, E.D.swing_for(p))*120),m) for t,d,m,v,g in new["bass"]]
    assert p == orig


def test_slide_and_silence_take_priority_and_loop_pickup_hears_the_first_downbeat():
    p = take(length="loop", bpm=144, root=0, scale="major")
    bars = [(E.arrangement.Bar("Loop",0,i,4,False,False,1.,16),{0,4,7},set(E.PARTS)) for i in range(4)]
    # Two C2s on the last bar. The last kick approaches F1 from G1.
    line = [(0,7.,29,108,None), (48,9.,36,103,None), (61,2.1,36,84,None)]
    for prev, last in [(None,29), (36,None)]:
        held = [line[0], (*line[1][:-1],prev), (*line[2][:-1],last)]
        a = list(held)
        sub_bass.phrase(p,a,bars)
        assert a == held
    for q in (dict(p,length="auto_song"),dict(p,custom_sections=E.serialize_sections(p)),
              dict(p,reference={"bpm":137}),dict(p,instrument_clip={"enabled":True})):
        a = list(line)
        sub_bass.phrase(q,a,bars)
        assert a == line
    sub_bass.phrase(p,line,bars)
    assert [m for t,d,m,v,g in line] == [29,36,31]


def test_manual_timing_and_exact_note_edits_remain_authoritative():
    p = take()
    written = E.pattern_for_editing(p)
    grid = E.apply_drum_grid_bars(p,written["drum_grid_bars"])
    assert E.arrange(grid)[0]["bass"] == written["bass"]
    manual = E.apply_note_edits(p, {"bass": [(0,4.,32,110,None),(14,1.95,32,80,None)]})
    assert E.arrange(manual)[0]["bass"] == manual["bass"]
    for q in (manual,grid,*(E.set_rhythm(p,"bass",mode) for mode in ("lock","space","bounce"))):
        assert not sub_bass.melodic(q) and not sub_bass.can_phrase(q)
        with pytest.raises(ValueError, match="Auto bass"):
            sub_bass.change(q,pickups=True)
        assert E.arrange(q) == E.arrange(dict(q,design=dict(q["design"],sub_pickups=0)))
    assert sub_bass.melodic(E.set_rhythm(E.set_rhythm(p,"bass","bounce"),"bass","auto"))


def test_pickups_dont_send_the_player_over_the_next_root_in_low_register():
    # When E2 becomes E1, C#2 would turn a three-semitone lead-in into
    # a nine-semitone leap. Keep the notes playable in either register.
    p = take("moody R&B with a round moving 808", root=4, scale="major", seed=92126, length="auto_song",
             swing=.45, flow="auto")
    assert E.song_chords(p)[42:44] == ("Aadd9", "Emaj9")
    lines = []
    for lower in (False, True):
        q = sub_bass.change(p, lower=lower)
        line = E.arrange(q)[0]["bass"]
        lines.append(line)
        assert [(t,m) for t,d,m,v,g in line if 672 <= t <= 688] == [
            (672,33), (686,33), (688,28 if lower else 40)]
    assert [m % 12 for _,_,m,*_ in lines[0]] == [m % 12 for _,_,m,*_ in lines[1]]


def test_keep_a_complete_octave_reply_and_use_a_repeated_root_for_the_walk():
    p = take(root=4, scale="major", bpm=120, length="loop")
    bars = [(E.arrangement.Bar("Loop",0,i,4,False,False,1.,16),{9,1,4},set(E.PARTS)) for i in range(4)]
    a = [(0,4.,33,103,None), (7,3.3,45,92,None), (14,1.55,33,87,None),
         (32,8.,33,103,None), (45,2.,33,91,None), (48,7.,35,107,None)]
    b = list(a)
    sub_bass.phrase(p,b,bars)
    assert b[:4] == a[:4]
    assert b[4] == (45,2.,37,91,None)
    assert b[5] == a[5]


def test_a_quick_octave_reply_comes_down_before_a_lower_root(tmp_path):
    p = take("Full dark hard trap instrumental with grand piano, cello, glass, 808 bass "
             "and fast descending hi-hat rolls", style="trap", mood="dark", seed=92110, bpm=150,
             root=2, scale="minor", swing=.06, length="auto_song", flow="push", glide=.58,
             humanize=.27, bass_drive=.56, chord_rhythm="sustain", environment="off")
    old = deepcopy(p)
    assert old["design"].pop("sub_connections") == 1
    a, b = (E.arrange(q)[0] for q in (old, p))
    assert E.score_changes(a, b) == {"bass"}
    assert len(a["bass"]) == len(b["bass"])
    assert [(note, answer) for note, answer in zip(a["bass"], b["bass"]) if note != answer] == [
        ((122, 3.0823, 50, 91, None), (122, 3.0823, 38, 91, None))]
    assert [m for t, _, m, *_ in b["bass"] if 112 <= t <= 128] == [38, 38, 31]
    for plan, score in ((old, a), (p, b)):
        path = tmp_path/"connections.sibbeat.json"
        E.save_plan_json(plan, path)
        assert E.arrange(E.load_plan_json(path))[0] == score
    shifted = E.shift_part_octave(p, "bass", 1)
    assert [m for t, _, m, *_ in E.arrange(shifted)[0]["bass"] if 112 <= t <= 128] == [50, 50, 43]


def test_connect_only_an_unbent_octave_doubling_into_a_nearby_downbeat():
    p = take("hard trap beat with 808s", length="loop", swing=0., bpm=120)
    assert p["design"]["sub_connections"] == 1
    notes = [(0, 4., 31, 90, None), (48, 8., 36, 101, None), (60, 2., 48, 91, None)]
    def connected(q, line=notes):
        out = list(line)
        sub_bass.connect(q, out, [None]*4)
        return out
    assert connected(p) == [*notes[:2], (60, 2., 36, 91, None)]
    for change in (dict(length="auto_song"), dict(custom_sections=E.serialize_sections(p)),
                   dict(edited_parts=["drums"]), dict(edited_parts=["bass"]), dict(density="original"),
                   dict(reference={"bpm":120}), dict(rhythm=dict(p["rhythm"], bass="bounce"))):
        assert connected(dict(p, **change)) == notes
    for i, note in ((0, (0, 4., 36, 91, None)), (0, (0, 4., 38, 91, None)),
                    (0, (1, 3., 29, 90, None)), (1, (48, 8., 36, 101, 48)),
                    (2, (60, 2., 48, 91, 31)), (2, (60, 1., 48, 91, None)),
                    (2, (60, 2., 43, 91, None))):
        line = list(notes)
        line[i] = note
        assert connected(p, line) == line


def test_new_melody_holds_the_rhythm_until_the_band_gets_a_new_cue(tmp_path):
    p = take()
    original = E.arrange(p)[0]
    new = E._reroll(p, "melody", None, 896)
    again = E._reroll(new, "melody", None, 2295)
    drawn = E.apply_note_edits(new, {"melody": [(2, 1., 64, 98), (19, 3., 69, 107)]})
    path = tmp_path/"guide.sibbeat.json"
    E.save_plan_json(drawn, path)
    assert not E.can_follow_melody(p)
    for q in (new, again, drawn, E.load_plan_json(path)):
        assert E.can_follow_melody(q)
        assert q["rhythm"]["kick_guide"] == [[t,d,v] for t,d,m,v in p["melody"]]
        ev = E.arrange(q)[0]
        assert ev["melody"] != original["melody"]
        assert ev["drums"] == original["drums"] and ev["bass"] == original["bass"]
        updated = E.follow_melody(q)
        assert not E.can_follow_melody(updated) and E.can_follow_melody(q)
        assert updated["melody"] == q["melody"] and updated["rhythm"] == p["rhythm"]
    changed = E.arrange(E.follow_melody(new))[0]
    assert changed["drums"] != original["drums"] and changed["bass"] != original["bass"]
    assert not E.can_follow_melody(E._reroll(again, "drums", None, 585))
    assert not E.can_follow_melody(E.apply_note_edits(p, {"melody": [
        (t, d, m+1, v) for t,d,m,v in p["melody"]]}))
    with pytest.raises(ValueError, match="Edit the melody"):
        E.follow_melody(p)


def test_beat_cells_keep_their_ownership_when_the_drummer_changes_guide():
    p = take(length="auto_song")
    seq = E.pattern_for_editing(p)["drum_grid_bars"]
    cell = seq[0]["kick"][4]
    cell["on"] = not cell["on"]
    edited = E.apply_drum_grid_bars(p, seq)
    assert edited["rhythm"]["hook_edits"]
    q = E._reroll(edited, "melody", None, 896)
    for target in (q, E.follow_melody(q)):
        assert target["rhythm"]["hook_edits"] == edited["rhythm"]["hook_edits"]
        assert E.pattern_for_editing(target)["drum_grid_bars"][0]["kick"][4]["on"] == cell["on"]
    for q in (dict(p, edited_parts=["drums"]), dict(p, edited_parts=["bass"]), dict(p, reference={"bpm":120}),
              dict(p, density="original"), dict(p, design=dict(p["design"], piano_roll=0))):
        written = E.apply_note_edits(q, {"melody": [(7, 2., 62, 90)]})
        assert "kick_guide" not in written["rhythm"]
