"""A soloist, the two singers and the fretted parts share a performed clock."""
import pytest

from sib_studio.core.beatgen import drums, engine as E, performance, phrases, producer


def take(seed, scale, *, chords=None):
    i = seed-4310
    return E.make_plan("slow R&B song with a wordless duet", seed=seed, scale=scale, root=i % 12,
                       sounds={"chords": "live:"+chords} if chords else None,
                       length="auto_song", flow="auto", swing=(.45, 0., .13)[i % 3],
                       humanize=(0., .26, .54, .94)[i//3 % 4])


def instrumental(idea, seed):
    i = seed - 92110
    return E.make_plan(idea, seed=seed, root=i % 12, scale="phrygian", flow="auto",
                       length=("auto_song", "loop8", "loop", "auto_song")[i % 4],
                       swing=(.24, .45, .08, 0.)[(i//3) % 4])


@pytest.mark.parametrize("idea,seed,bar,notes", [
    ("Drake type rap beat", 92132, 0, [70, 71, 70]),
    ("Drake type rap beat", 92169, 9, [72, 71]),
    ("Travis Scott type beat", 92122, 13, [73, 72]),
])
def test_phrygian_neighbor_stays_in_the_hook_and_its_verse_echo(idea, seed, bar, notes):
    p = instrumental(idea, seed)
    score = E.arrange(p)[0]
    lead = [(t%16,d,m,v) for t,d,m,v in score["melody"] if t//16 == bar]
    assert [n[2] for n in lead] == notes
    assert lead[-2][1] * 15/p["bpm"] == pytest.approx(.148, abs=.0001)
    assert lead[-1][1] > 3.5 and lead[-1][2] % 12 == p["root"]
    assert any(t//16 == bar and m % 12 == p["root"] for t,d,m,*_ in score["bass"])
    if not bar:
        assert lead == [n for n in p["melody"] if n[0] < 16]
        assert lead == [n for n in E.pattern_for_editing(p)["melody"] if n[0] < 16]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == score


def test_a_long_phrygian_landing_resolves_before_the_editor_opens_and_manual_pitches_stay():
    p = instrumental("moody R&B with a round 808", 92114)
    line = [(2, 6.5, 67, 93), (10, 4.8, 64, 70)]
    assert p["melody"][:2] == E.pattern_for_editing(p)["melody"][:2] == line
    assert [(t%16,d,m,v) for t,d,m,v in E.arrange(p)[0]["melody"] if t//16 == 10] == line
    written = [(2, 7., 65, 106)]
    q = E.apply_note_edits(dict(p, length="loop8"), {"melody": written})
    assert E.arrange(q)[0]["melody"] == E.pattern_for_editing(q)["melody"] == written
    assert E.songcraft.phrygian_turn(written, 4, {5,9,0}, 74) == written


def test_the_bassist_approaches_a_repeated_phrygian_tonic_from_below():
    p = instrumental("moody R&B with a round 808", 92137)
    a = E.arrange(dict(p, design=dict(p["design"], modal_turns=0)))[0]
    b = E.arrange(p)[0]
    def phrase(score):
        return [(t%16, d, m, g) for t,d,m,v,g in score["bass"] if t//16 == 33]
    assert phrase(a)[-1] == (10, 3.7, 40, None)
    assert phrase(b)[-1] == (10, 3.7, 37, None)
    assert phrase(a)[:-1] == phrase(b)[:-1]
    assert p["root"] == 3 and E.song_chords(p)[33:35] == ("D#m7", "D#m7")


def played(plan, score, bar, part):
    notes, sw, _ = performance.perform(plan, part, score[part])
    for t, d, m, v, *extras in notes:
        at = drums.apply_swing(t, sw)-bar*16
        if -.32 <= at < 15.68:
            yield at, at+d, m, extras[0] if extras else None


def touches(plan, score, bar, other):
    return max([0.] + [min(b,y)-max(a,x) for a,b,m,_ in played(plan, score, bar, "melody")
                       for x,y,n,_ in played(plan, score, bar, other) if abs(m-n) in (1,13)])


@pytest.mark.parametrize("seed,bar,scale", [(4334,31,"phrygian"), (4399,41,"harmonic minor")])
def test_harmony_can_release_before_a_solo_or_enter_after_its_passing_fret(seed, bar, scale):
    p = take(seed, scale)
    early = dict(p, design=dict(p["design"], harmony_performance=0))
    a, b = (E.arrange(q)[0] for q in (early,p))
    assert bar in b["melody"].solos
    assert a["melody"] == b["melody"]
    assert touches(early, a, bar, "counter") > 1.8
    assert not touches(p, b, bar, "counter")
    def voices(score, role):
        line = score["counter"]
        return [(t % 16, d, m) for t,d,m,_ in line if t//16 == bar and line.roles[t,m] == role]
    assert voices(a, "lead") == voices(b, "lead")
    [(t,d,m)] = voices(b, "low")
    assert d > 1. and m == 61
    if seed == 4334:
        assert t+d < 8 and t == voices(a, "low")[0][0]
    else:
        assert t > 6 and t+d == pytest.approx(sum(voices(a, "low")[0][:2]))
    assert not E.score_changes(E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0], b)


@pytest.mark.parametrize("seed,bar,scale,part,chords", [
    (4332,27,"phrygian","chords",None), (4391,35,"dorian","chords","jazzgtr"),
    (4319,22,"harmonic minor","chords",None), (4326,19,"harmonic minor","counter",None),
    (4385,11,"phrygian","counter",None),
])
def test_ring_time_includes_a_plucked_guitar_and_keys_before_a_vocal_cut(seed, bar, scale, part, chords):
    p = take(seed, scale, chords=chords)
    earlier = dict(p, design=dict(p["design"], ring_clearance=0))
    a, b = (E.arrange(q)[0] for q in (earlier,p))
    assert touches(p, a, bar, part) > 1.2
    assert touches(p, b, bar, part) < .8
    assert a["counter"] == b["counter"] and a["counter"].roles == b["counter"].roles
    assert [n[::2] for n in a["chords"]] == [n[::2] for n in b["chords"]]
    assert E.arrange(dict(p, player_feel="driving"))[0] == b


@pytest.mark.parametrize("seed,root,pickup", [(4318,39,35), (4379,40,36)])
def test_modal_bridge_walks_under_the_low_chord_tone_into_the_next_root(seed, root, pickup):
    p = take(seed,"harmonic minor")
    a = E.arrange(p)[0]
    bass = [(t % 16, m) for t,d,m,*_ in a["bass"] if t//16 == 43]
    assert bass == [(0,root),(11,pickup)]
    assert [m for t,d,m,*_ in a["bass"] if t == 44*16] == [pickup+2]
    assert any(m == pickup+11 for t,d,m,_ in a["chords"] if t//16 == 43)
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == a


@pytest.mark.parametrize("text,seed,bar,role,pitches,was", [
    ("R&B song with a wordless duet and electric bass",2366,45,"reply",[59,64,62],60),
    ("R&B song with a wordless duet and electric bass",2382,45,"reply",[62,58,60],63),
    ("country ballad with vocals",2419,8,"lead",[66,69,66],67),
    ("western swing country song with a singer",2442,5,"lead",[64,67],65),
])
def test_slow_singer_clears_the_bass_and_preserves_the_rest_of_the_run(text, seed, bar, role, pitches, was):
    p = E.make_plan(text, seed=seed, flow="auto", length="auto_song",
                    progression="country_classic" if "country" in text else "auto")
    def phrase(plan):
        notes = E.arrange(plan)[0]["counter"]
        return [(t,d,m) for t,d,m,v in notes if t//16 == bar and notes.roles[t,m] == role]
    old = dict(p, design={k:v for k,v in p["design"].items() if k != "vocal_pickups"})
    old["counter"] = E.voices.write(old)
    before, after = phrase(old), phrase(p)
    assert before[0][2] == was and [m for t,d,m in after] == pitches
    assert after[1:] == before[1:] and after[0][:2] == before[0][:2]
    assert phrase(E.deserialize_plan(E.serializable_plan(p))) == after
    assert phrase(E._reroll(p, "bass", None, 4718)) == after
    assert E.songcraft.modal_pickups(dict(p, edited_parts=["counter"]), old["counter"]) == old["counter"]


def test_rnb_return_keeps_the_outer_piano_notes_over_a_fingered_fifth():
    p = E.make_plan("R&B instrumental", seed=2364, flow="auto", length="auto_song")
    def turn(q):
        return [m for t,d,m,v in E.arrange(q)[0]["melody"] if t//16 == 10]
    assert turn(dict(p, design=dict(p["design"], harmony_performance=0))) == [68,66,68]
    assert turn(p) == [68,65,68]
    assert turn(E._reroll(p, "bass", None, 2948)) == turn(p)
    assert any(t == 10*16+9 and m == 41 for t,d,m,*_ in E.arrange(p)[0]["bass"])


@pytest.mark.parametrize("seed,mode,bar,role,pitches", [
    (4380,"dorian",20,"lead",[67,70,68,67]),
    (4327,"harmonic minor",49,"reply",[60,64,65,64]),
    (4365,"harmonic minor",41,"lead",[66,67,66]),
    (4390,"harmonic minor",45,"reply",[64,63]),
])
def test_dotted_pickups_at_ballad_tempo_remain_short_on_the_sung_clock(seed, mode, bar, role, pitches):
    p = take(seed,mode)
    score = E.arrange(p)[0]
    voice = [(a,b,m) for a,b,m,r in played(p,score,bar,"counter") if r == role]
    assert [k for a,b,k in voice] == pitches
    for t,end,m in voice:
        for a,b,k,_ in played(p,score,bar,"bass"):
            if (m-k) % 12 == 1:
                assert (min(end,b)-max(a,t))*15/p["bpm"] < .21
    if seed == 4365:
        assert bar in score["melody"].solos
        assert [k for a,b,k,r in played(p,score,bar,"melody")] == [66,69,66]
    elif seed == 4390:
        assert sum(next(n[:2] for n in score["counter"] if n[0]//16 == bar and n[2] == 63)) == 16*bar+10.5
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == score


@pytest.mark.parametrize("mode,seed,bar,ninth,part", [
    ("dorian",4340,8,56,"counter"), ("harmonic minor",4365,22,57,"melody"),
])
def test_ninth_bow_speaks_then_lifts_below_the_third(mode, seed, bar, ninth, part):
    p = take(seed,mode)
    if part == "melody":
        # With the answer moved into the duet's rest, the bow sustains up
        # to the sung third. Restore the downbeat figure for the short bow.
        current = E.arrange(p)[0]
        a,b,_,_ = next(n for n in played(p,current,bar,"chords") if n[2] == ninth)
        entry = next(t for t,_,m,_ in played(p,current,bar,"counter") if m == ninth+13)
        assert 3 < b-a and b < entry
        assert all(t > entry for t,*_ in played(p,current,bar,"melody"))
        p = E.songcraft.change(p, "vocal_lift", False)
        assert E.arrange(p)[0]["counter"] == current["counter"]
    score = E.arrange(p)[0]
    note = next(n for n in played(p,score,bar,"chords") if n[2] == ninth)
    a,b,m,_ = note
    assert .13 <= (b-a)*15/p["bpm"] < .22
    assert any(k == m+13 and t < b < stop for t,stop,k,r in played(p,score,bar,part))
    assert E.arrange(dict(p, player_feel="laid back"))[0] == score


def test_harmonic_minor_vocal_turn_holds_its_resolution_and_still_returns_to_the_root():
    p = E.make_plan("hard trap with a sung hook", seed=4350, scale="harmonic minor", root=4,
                    length="auto_song", flow="auto", swing=0., humanize=.26)
    old = dict(p, design=dict(p["design"], modal_turns=0))
    def call(line):
        return [(t % 16,d,m) for t,d,m,v in line if t//16 == 3]
    assert call(E.voices.write(old)) == [(0,3,71),(3,3,72),(6,5,71)]
    assert call(p["counter"]) == [(0,3,71),(3,1.5,72),(4.5,6.5,71)]
    seq = E.arrange(p)[0]["counter"]
    for bar in (47,55):
        sung = [(t%16,d,m) for t,d,m,v in seq if t//16 == bar and seq.roles[t,m] == "lead"]
        assert sung[:2] == call(p["counter"])[:2] and sung[-1][2] == 71
        assert sum(sung[-1][:2]) == pytest.approx(11.)


def test_harmonized_turn_on_a_different_bridge_chord_finishes_over_the_same_low_voice():
    p = E.make_plan("hard trap with a sung hook", seed=4418, scale="harmonic minor", root=0,
                    length="auto_song", flow="auto", swing=.45, humanize=0.)
    score = E.arrange(p)[0]
    assert E.song_chords(p)[44] == "G"
    voice = list(played(p, score, 44, "counter"))
    lead = [(a,b,m) for a,b,m,r in voice if r == "lead"]
    assert [m for a,b,m in lead] == [67,68,67]
    assert .10 < (lead[1][1]-lead[1][0])*15/p["bpm"] <= .20
    assert lead[1][1] == pytest.approx(lead[2][0])
    assert any(a < lead[2][0] < b and m == 59 and role == "low" for a,b,m,role in voice)


@pytest.mark.parametrize("pause,hold", [(None,4), (.5,6), (0.,7)])
def test_a_diminished_bridge_holds_the_third_and_keeps_the_short_pickup_into_it(pause, hold):
    p = E.make_plan("hard trap with a sung hook", seed=4439, scale="harmonic minor", root=9,
                    length="auto_song", flow="auto", swing=.45, humanize=.94)
    if pause is not None:
        p["transitions"]["final_hook_drop_beats"] = pause
    score = E.arrange(p)[0]
    assert E.song_chords(p)[71] == "G#dim"
    voices = score["counter"]
    run = [(t%16,d,m) for t,d,m,v in voices if t//16 == 71 and voices.roles[t,m] == "lead"]
    assert run == [(2,3,71), (5,1.5,69), (6.5,1.5,71), (8,hold,68)]
    assert any(m == 62 and r == "low" and a < 3 < b for a,b,m,r in played(p, score, 71, "counter"))
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == score


def test_a_detached_phrygian_pickup_leaves_the_duet_run_on_the_original_beat():
    p = take(4450, "phrygian")
    old = E.voices.write(dict(p, design=dict(p["design"], modal_turns=0)))
    assert old[0] == (2,1.34,69,75)
    assert p["counter"][0] == (2,.75,69,75)
    assert p["counter"][1:4] == old[1:4]
    assert p["vocal_hook"]["duet_cue"] == p["counter"][2][0] == 6
    score = E.arrange(p)[0]
    for bar in (4,20,44):
        first, second, *_ = [n for n in played(p, score, bar, "counter") if n[-1] == "lead"]
        a,b,m,_ = first
        assert m == 69 and second[2] == 68
        assert .13 < (b-a)*15/p["bpm"] <= .2 and b+.8 < second[0]


def test_swing_delays_an_inner_string_even_with_humanize_off():
    p = take(4442, "harmonic minor", chords="jazzgtr")
    assert p["humanize"] == 0 and p["swing"] == .45
    score = E.arrange(p)[0]
    for bar in (35,39):
        assert E.song_chords(p)[bar] == "Abmaj7(#9)"
        grip = list(played(p, score, bar, "chords"))
        assert any(9.45 < a < b < 12 and m == 59 for a,b,m,_ in grip)
        assert any(9.45 <= a < 12 < b and m == 67 for a,b,m,_ in grip)
        assert not touches(p, score, bar, "chords")


def test_fingered_bass_leaves_room_for_a_held_flat_sixth_and_the_run_back_to_five():
    p = take(4421, "phrygian")
    assert p["design"]["bass_cues"] == [[0,3,4.5,10,True], [4,3,4.5,10,True]]
    score = E.arrange(p)[0]
    old = E.arrange(dict(p, design=dict(p["design"], bass_cues=[])))[0]
    assert E.score_changes(old, score) == {"bass"}
    for bar in (4, 8):
        line = [(a,b,m) for a,b,m,r in played(p, score, bar, "counter") if r == "lead"]
        assert [m for a,b,m in line] == [70,71,73,71,70]
        a,b,_ = line[1]
        assert any(n == 34 and min(b,y)-max(a,x) > 2 for x,y,n,_ in played(p, old, bar, "bass"))
        assert all((71-n) % 12 != 1 or y <= a or b <= x for x,y,n,_ in played(p, score, bar, "bass"))
    q = E._reroll(p, "counter", None, 27133)
    assert E.arrange(q)[0]["bass"] == score["bass"]


def test_guitarist_damps_the_inner_string_but_holds_the_lower_string_through_the_reply():
    p = take(4423, "phrygian", chords="guitar")
    score = E.arrange(p)[0]
    (start,end), *_ = [(a,b) for a,b,m,r in played(p, score, 49, "counter") if r == "reply"]
    grip = list(played(p, score, 49, "chords"))
    assert any(a < start < end < b and m == 44 for a,b,m,_ in grip)
    assert all(b < start or a > end for a,b,m,_ in grip if m == 48)
    assert sum(m == 48 for a,b,m,_ in grip) == 2


def test_bow_lifts_for_the_last_pickup_even_when_the_next_bar_would_cut_off_its_sustain():
    p = take(4417, "harmonic minor", chords="strings")
    score = E.arrange(p)[0]
    assert E.song_chords(p)[3] == "Gmaj7(#9)"
    [(start,_,note,_)] = played(p, score, 3, "melody")
    assert note == 71
    [(a,b)] = [(a,b) for a,b,m,_ in played(p, score, 3, "chords") if m == 58]
    assert a < .2 and 11 < b < start
    assert not touches(p, score, 3, "chords")


@pytest.mark.parametrize("idea,seed,take_name,style,mood,bpm,root,scale,bar,part,keys,landing", [
    ("R&B instrumental",957713127,"Bounce","rnb","romantic",76,1,"major",49,"melody",[72,73,72],6.75),
    ("atmospheric trap beat with fast hats and a sliding 808",46890916,"Hook","melodic_trap","emotional",
     124,8,"minor",23,"melody",[66,64,63],4),
    ("country instrumental",611909027,"Hook","country","happy",121,9,"major",28,"counter",[69,71,73,74,73],9),
])
def test_slow_keys_and_picked_neighbors_resolve_to_the_same_destination(
        idea, seed, take_name, style, mood, bpm, root, scale, bar, part, keys, landing):
    draft = E.make_plan(idea, seed=seed, flow="auto", length="auto_song", style=style, mood=mood,
                        bpm=bpm, root=root, scale=scale)
    p = producer._take(draft, take_name)
    score = E.arrange(p)[0]
    line = [(t%16,d,m) for t,d,m,v in score[part] if t//16 == bar]
    assert [m for t,d,m in line] == keys
    assert line[-1][0] == landing
    assert line[-1][1] > 3.
    heard = list(played(p, score, bar, part))
    assert .06 <= (heard[-2][1]-heard[-2][0])*15/bpm <= .205
    assert heard[-2][1] < heard[-1][0]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == score


def test_neighbor_keeps_the_swing_clock_and_cannot_move_a_distant_or_written_chord_tone():
    line = [(0,3.,65,85), (4,3.8,66,74), (8,4.,65,84)]
    swing = drums.swing_for({"rhythm":{"groove_version":2}, "swing":.41})
    turn = phrases.resolve_neighbor(line, {5,9,0}, swing, 80)
    assert turn[0] == line[0] and turn[1][0] == 4 and turn[2][0] < 5
    assert drums.apply_swing(turn[2][0], swing)+turn[2][1] == pytest.approx(12., abs=.0001)
    for chord in ({5,6,9}, {0,4,7}):
        assert phrases.resolve_neighbor(line, chord, swing, 80) == line
    rest = [line[0], (4,1.,66,74), line[2]]
    assert phrases.resolve_neighbor(rest, {5,9,0}, swing, 80) == rest
