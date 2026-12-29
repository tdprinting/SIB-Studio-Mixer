"""From a written chart to the players, the chord strip and the exported notes."""
from copy import deepcopy

import pytest

from sib_studio.core.beatgen import chord_palette as palette
from sib_studio.core.beatgen import engine as E, fretboard, performance, producer, theory as T


def pcs(notes, bar):
    return {n % 12 for t, d, n, v, *_ in notes if t//16 == bar}


@pytest.mark.parametrize("quality,notes,label", [
    ("add9", [60, 64, 67, 74], "Cadd9"),
    ("6th", [60, 64, 67, 69], "C6"),
    ("6/9", [60, 64, 69, 74], "C6/9"),
    ("sus4", [60, 65, 67], "Csus4"),
])
def test_chord_card_names_the_voicing_heard(quality, notes, label):
    assert T.voice_chord(0, "major", 0, quality=quality) == notes
    assert T.chord_symbol(0, "major", 0, quality) == "I · "+label
    assert T.QUALITY_LABELS.keys() == set(T.CHORD_QUALITIES)
    assert T.chord_symbol(0, "minor", 0, "6th") == "i · Cm(addb6)"
    assert T.chord_symbol(0, "major", 3, "sus4") == "IV · Fsus(#4)"
    assert T.chord_symbol(0, "major", 2, "add9") == "iii · Em(addb9)"


@pytest.mark.parametrize("mode", T.SCALES)
def test_every_written_symbol_can_be_read_back_in_its_key(mode):
    for key in range(12):
        for d in range(7):
            for q in T.CHORD_QUALITIES[1:]:
                name = T.chord_symbol(key, mode, d, q).partition(" · ")[2]
                rest, pair = palette.split(f"beat; chords: | {name} | {name} |; 82 bpm")
                assert pair == (name, name) and "82 bpm" in rest
                root, scale, prog, quals = palette.resolve(pair, key, mode)
                assert root == key and scale == mode and prog == [d, d]
                # In harmonic minor the raised second can sound like a minor third.
                assert {n%12 for n in T.voice_chord(root, scale, d, quality=q)} == {
                    n%12 for n in T.voice_chord(key, mode, d, quality=quals[0])}


@pytest.mark.parametrize("text,key,scale,names", [
    ("R&B, chords: Am7 Fmaj7 Cadd9 Gsus4 with Tape Keys and clean guitar",
     9, "minor", ("Am7", "Fmaj7", "Cadd9", "Gsus4")),
    ("atmospheric trap, chords: Em7 | C6/9 | Am7 | Bm, 134 BPM",
     4, "minor", ("Em7", "C6/9", "Am7", "Bm")),
    ("country pop, in G, chords: Gadd9 - Dsus4 - Em7 - C6, steel-string guitar",
     7, "major", ("Gadd9", "Dsus4", "Em7", "C6")),
    ("slow R&B in F, chords: B♭maj7 | Gm9 | C7 | F6/9",
     5, "major", ("Bbmaj7", "Gm9", "C7", "F6/9")),
    ("country in D major. Progression = D → Bmin → G → A, a soft voice",
     2, "major", ("D", "Bm", "G", "A")),
    ("trap in C♯ harmonic minor, chords: C♯m | G#7",
     1, "harmonic minor", ("C#m", "G#7")*2),
    ("moody rap, chord: Gm9; float", 7, "minor", ("Gm9",)*4),
])
def test_written_chart_drives_the_source_and_player_pitch_classes(text, key, scale, names):
    p = E.make_plan(text, seed=27, length="loop", humanize=0)
    assert p["idea"] == text and p["fixed_harmony"]
    assert p["root"] == key and p["scale"] == scale and E.song_chords(p) == names
    assert "palette_harmony" not in p["design"]
    track = E.arrange(p)[0]["chords"]
    for i in range(4):
        assert pcs(track, i) and pcs(track, i) <= pcs(p["chords"], i)
    if "134 BPM" in text:
        assert p["bpm"] == 134
    if "soft voice" in text:
        assert "a soft voice" in palette.split(text)[0]


def test_auto_producer_honors_all_eight_bars_and_keeps_the_takes_distinct():
    names = ("Am7","Fmaj7","Cadd9","Gsus4","Am7","F6","Dm7","G7")
    idea = "R&B loop, chords: "+" | ".join(names)+"; 81.5 bpm"
    takes = producer.shortlist(idea=idea, seed=9061)
    assert len({p["seed"] for p in takes}) == 3
    for p in takes:
        assert p["length"] == "loop8" and p["bpm"] == 81.5
        assert p["fixed_harmony"] and E.song_chords(p) == names
        assert E.song_chords(E._reroll(p, "drums", None, 816)) == names
        assert E.song_chords(E._reroll(p, "melody", None, 816)) == names
        assert E.song_chords(E._reroll(p, "bass", None, 816)) == names
        new = E._reroll(p, "chords", None, 816)
        assert not new["fixed_harmony"] and E.song_chords(new) != names
    with pytest.raises(ValueError, match="eight-bar"):
        E.make_plan(idea, length="loop")


def test_midi_and_saved_chart_follow_the_written_guitar_and_its_fingerings(tmp_path, monkeypatch):
    text = "country pop, chords: Gadd9 - Dsus4 - Em7 - C6, steel-string guitar"
    p = E.make_plan(text, seed=27, length="loop8")
    before = deepcopy(p)
    q = E.update_chord_bar(p, 6, degree=0, quality="6/9")
    assert before == p and q["bass"][:4] == p["bass"][:4]
    assert E.song_chords(q) == ("Gadd9","Dsus4","Em7","C6","Gadd9","Dsus4","G6/9","C6")
    E.save_plan_json(q, tmp_path/"guitar.sibbeat")
    saved = E.load_plan_json(tmp_path/"guitar.sibbeat")
    assert E.chord_chart(saved) == E.chord_chart(q) and E.arrange(saved) == E.arrange(q)
    chords = E.arrange(saved)[0]["chords"]
    for bar in range(8):
        strings = {chords.fingers[t, m]: m for t,d,m,v in chords if t//16 == bar}
        frets = [m-fretboard.TUNING[string] for string,m in strings.items()]
        assert frets and 0 <= min(frets) <= max(frets) <= 15
        pressed = [x for x in frets if x]
        assert not pressed or max(pressed)-min(pressed) <= 3
        assert pcs(chords, bar) <= pcs(q["chords"], bar)
    events, sw, _ = performance.perform(saved, "chords", chords)
    recorded = {}
    original = E._track
    def track(name, msgs, *args, **kwargs):
        recorded[name] = msgs
        return original(name, msgs, *args, **kwargs)
    monkeypatch.setattr(E, "_track", track)
    E.write_midi(saved, tmp_path/"guitar.mid")
    assert sorted((t,b[1]) for t,_,b in recorded["chords"] if b[0] == 0x91) == sorted(
        (int(120*E.D.apply_swing(t, sw)),m) for t,d,m,*_ in events)


@pytest.mark.parametrize("idea", [
    "chords: Am F G", "chords: A | C | D | H", "chords: F | C/E | Dm | G",
    "chords: Am7 | Bmaj7 | Cmaj7 | F#m7", "in C major, chords: D7 G7 C F",
])
def test_invalid_chart_never_becomes_a_different_random_progression(idea):
    with pytest.raises(ValueError, match="chord"):
        E.make_plan(idea, seed=92)


def test_chart_labels_do_not_replace_the_explicit_controls_or_read_unrelated_prose():
    wording = "country, chords: ambient and soft"
    assert palette.split(wording) == (wording, ())
    opts = dict(seed=11, progression=[0,3,5,4], chord_qualities=["triad"], root=0, scale="major")
    for prompt in ("country; chords: G D Em C", "country; chords: A | D | F#m | H", "country with ninth chords"):
        p = E.make_plan(prompt, **opts)
        assert p["progression"] == opts["progression"] and p["chord_qualities"] == ["triad"]
        assert "chord_request" not in p["design"] and p["fixed_harmony"]
    text = "late night R&B with dreamy chords and a duet"
    for kwargs in (dict(density="original"), dict(reference={"bpm":82.}), dict(sounds={"drums":"kit:ref"})):
        p = E.make_plan(text, seed=1, **kwargs)
        assert "palette_harmony" not in p["design"]


@pytest.mark.parametrize("text,q", [
    ("six-nine chords", "6/9"), ("added ninths", "add9"), ("sus 4", "sus4"),
    ("suspended seconds", "sus2"), ("sixth chords", "6th"), ("7th chords", "7th"),
    ("ninth chords", "9th"), ("power chords", "power"), ("no extensions", "triad"),
])
def test_general_requests_avoid_unintended_alterations(text, q):
    p = E.make_plan("R&B with "+text, seed=49, scale="major", root=0,
                    progression=[0,1,2,3,4,5,6,0], length="loop8")
    assert p["chord_qualities"][0] == q and p["design"]["chord_request"] == q
    names = E.song_chords(p)
    assert not any(("b9" in name or "b6" in name or "#4" in name) for name in names)


def test_negative_requests_and_simple_harmony_apply_to_the_sections_too():
    for seed in range(16):
        p = E.make_plan("after hours, simple chords", seed=seed, length="auto_song")
        assert set(p["chord_qualities"]) == {"triad"}
        assert all(not any(c.isdigit() for c in name) for name in E.song_chords(p))
        p = E.make_plan("after hours, soulful chords but no ninths", seed=seed, length="auto_song")
        assert all("9" not in name for name in E.song_chords(p))
        assert E.song_chords(dict(p, idea="play ninth chords")) == E.song_chords(p)


def test_automatic_connections_put_the_third_after_the_suspended_fourth():
    heard = set()
    for seed in range(48):
        p = E.make_plan("psychedelic trap", seed=seed, scale="minor", length="loop8")
        for i, q in enumerate(p["chord_qualities"]):
            if q == "sus4":
                heard.add(i)
                degree = p["progression"][i]
                assert degree == p["progression"][i+1]
                third = T.degree_pitch(p["root"], p["scale"], degree+2) % 12
                assert third not in pcs(p["chords"], i) and third in pcs(p["chords"], i+1)
    assert len(heard) >= 2


@pytest.mark.parametrize("idea,seed,player,bar,move", [
    ("psychedelic trap instrumental", 5406, "live:strings", 1, (63,61)),
    ("country pop ballad with lush chords", 5473, "live:steelgtr", 0, (60,59)),
])
def test_the_bow_or_pick_carries_the_suspension_into_the_third(idea, seed, player, bar, move):
    # Exercise the specified bow or pick independently of automatic casting.
    p = E.make_plan(idea, seed=seed, length="loop8", flow="auto", humanize=.65, sounds={"chords":player})
    assert p["sounds"]["chords"] == player
    assert p["chord_qualities"][bar] == "sus4"
    keys = E.arrange(p)[0]["chords"]
    played, swing, _ = performance.perform(p, "chords", keys)
    for i, pitch in enumerate(move, bar):
        assert any(m == pitch and t//16 == i for t,d,m,v in keys)
        assert any(m == pitch and (t+.45)//16 == i and d > .5 for t,d,m,*_ in played)
    old = dict(p, design=dict(p["design"], harmony_performance=0))
    assert move[0]%12 not in pcs(E.arrange(old)[0]["chords"], bar)
    assert E.arrange(old) == E.arrange(E.deserialize_plan(E.serializable_plan(old)))
    assert E.score_changes(E.arrange(p)[0], E.arrange(old)[0]) <= {"chords"}


def test_add9_is_in_the_played_guitar_grip_even_without_the_melody_player():
    p = E.make_plan("country pop ballad with lush chords", seed=5406, length="loop8", flow="auto",
                    progression="country_classic")
    assert E.song_chords(p)[0] == "Dadd9"
    p = dict(p, custom_sections=[["Hook", 8, 1., ["chords", "bass"]]])
    score = E.arrange(p)[0]
    assert not score["melody"] and not score["counter"]
    assert 4 in pcs(score["chords"],0)
    assert all(score["chords"].fingers[t, m] >= 2 for t,d,m,v in score["chords"] if t < 16 and m%12==4)
    handwritten = E.apply_note_edits(p, {"chords": [(0, 8, 50, 72), (0, 8, 57, 80)]})
    assert E.arrange(handwritten)[0]["chords"] == handwritten["chords"]


def test_octave_doubling_releases_only_the_register_that_would_clash():
    p = E.make_plan("psychedelic trap", seed=5463, flow="auto", length="loop8", humanize=1.)
    score = [(0, 16, 58, 77), (0, 16, 66, 78), (16, 15, 54, 80), (16, 15, 65, 81), (16, 15, 70, 75)]
    take = [(0, 18., 58, 77), (0, 18., 66, 78), (15.9, 15, 54, 80), (16., 15, 65, 81), (16.1, 15, 70, 75)]
    bounded = performance._releases(p, "chords", score, take, 0.)
    assert bounded[0] == take[0] and bounded[2:] == take[2:]
    assert 15.7 < bounded[1][1] < 15.9
    old = dict(p, design=dict(p["design"], harmony_performance=0))
    assert performance._releases(old, "chords", score, take, 0.) == take


@pytest.mark.parametrize("style,player", [
    ("psychedelic trap", "live:strings"), ("country music", "live:grand"),
    ("country ballad", "live:steelgtr"), ("late night R&B", "live:stage73"),
])
def test_requested_extensions_survive_a_short_voicing_and_a_muted_bass(style, player):
    idea = style+" in D major, chords: Dadd9|Asus4|A|Bm7|G6/9|Em9|A7|D6"
    p = E.make_plan(idea, seed=4762, flow="auto", length="loop8", humanize=.5,
                    swing=0, sounds={"chords":player}, chord_rhythm="auto")
    score = E.arrange(p)[0]
    for i, guide in enumerate(({4}, {2}, {1}, {9}, {4,9}, {2,6}, {7}, {11})):
        assert guide <= pcs(score["chords"], i) <= pcs(p["chords"], i)
    if player == "live:strings":
        # Em9: let the high F# speak between the foreground player's Gs.
        t,d,_,_ = next(n for n in score["chords"] if n[0]//16==5 and n[2]==66)
        assert 88.5 < t < t+2.6 < t+d < 92
    muted = dict(p, custom_sections=[["Loop A", 4, 1., ["chords"]], ["Loop B", 4, 1., ["chords"]]])
    silent = E.arrange(muted)[0]
    assert not silent["bass"] and {2,6} <= pcs(silent["chords"], 5)
