"""Listen for a repeated question, a borrowed rhythm, and room for a vocal."""
from copy import deepcopy
from itertools import pairwise

import pytest

from sib_studio.core.beatgen import (
    arrangement, drums, engine as E, phrase_development as dev, producer,
)


def trap():
    p = E.make_plan("dark cinematic trap", style="trap", length="auto_song", flow="late",
                    seed=1028, beat_vocals=False, swing=.12, humanize=.2,
                    sounds={"chords":"live:stage73"})
    return producer._take(p, "Bounce")


def prior(p):
    return dict(p, design={k:v for k,v in p["design"].items() if k != "hook_returns"})


def fixture(final=False):
    chord = {1,3,8}
    notes = [(0,1.55,63,90), (7,1.55,68,87), (10,1.55,66,76), (12,1.55,68,82)]
    call = [(0,1.55,66,94), (7,1.55,66,87), (10,1.55,64,76), (12,1.55,63,82)]
    bar = arrangement.Bar("Hook", 2 if final else 0, 4, 8, final, False, 1., 16)
    return notes,call,bar,chord


def test_repeated_call_uses_an_earlier_reply_while_last_return_waits_to_land():
    notes, call, bar, chord = fixture()
    opening = dev._reprise(notes, call, bar, chord, [], (3,), 0.)
    last = dev._reprise(notes, call, fixture(True)[2], chord, [], (4,3), 0.)
    assert [n[0] for n in opening] == [0,7,9,12]
    assert opening[2][3] < notes[2][3] and opening[-1] == notes[-1]
    assert [n[0] for n in last] == [0,7,10,14] and last[-1][2] == notes[-1][2]
    for line in (opening,last):
        assert line[:2] == notes[:2] and line[-1][0]+line[-1][1] < bar.cut
        assert [n[2] for n in line] == [n[2] for n in notes]
    assert dev._reprise(notes, call[1:], bar, chord, [], (3,), 0.) == notes
    assert dev._reprise(notes, call, bar, {1,3}, [], (3,), 0.) == notes
    # A sustained key a semitone below the pickup prevents the move.
    assert dev._reprise(notes, call, bar, chord, [(9,1,65,80)], (3,), 0.) == notes


def test_only_an_existing_repeated_verse_note_can_get_a_short_pickup():
    p = trap()
    _, call, *_ = fixture()
    single = [(9,4,66,73)]
    one = [(0,3.5,59,54),(0,3.5,66,60)]
    chart = [(arrangement.Bar(role, 0, i, size, False, False, 1., 16), {3,6,8,11},
              {"melody_soft" if role=="Verse" else "melody","chords","drums","bass"})
             for role, size in (("Hook",8), ("Verse",16)) for i in range(size)]
    raw = {0:call, 9:single, 18:single, 20:single}
    def play(plan, replies=None, solos=(), notes=None):
        lane = deepcopy(raw if notes is None else notes)
        dev._returns(plan, chart, lane, replies or {}, {18:one}, set(solos), .42)
        return lane
    heard = play(p)
    assert set(heard) == set(raw)
    assert heard[0]==call and heard[9]==single and heard[20]==single
    assert heard[18][1:] == single
    t,d,m,v = heard[18][0]
    assert t==7 and m==68 and v < 73
    assert drums.apply_swing(t,.42)+d < drums.apply_swing(9,.42)
    assert play(p,{18:[(7,1.5,75,78)]})[18]==single
    assert play(p,solos=(18,))[18]==single
    assert play(p,notes={0:call,18:single})[18]==single
    assert play(dict(p,idea="Leave room for rap")) == raw
    assert play(prior(p)) == raw
    assert play(dict(p, design=dict(p["design"], section_parts=[{"role":"Verse"}]))) == raw


def test_hook_answer_in_preview_is_the_same_one_written_to_the_song_and_midi(tmp_path):
    p = trap()
    assert p["design"]["hook_returns"] == 1
    frozen = deepcopy(p)
    score, _ = E.arrange(p)
    earlier = E.arrange(prior(p))[0]
    assert score["drums"] == earlier["drums"] and score["bass"] == earlier["bass"]
    lead = dev._lane(score["melody"])
    before = dev._lane(earlier["melody"])
    cursor = 0
    varied = 0
    for name, count, *_ in E.sections(p):
        if name == "Hook":
            assert lead[cursor] == before[cursor]
            if count >= 8 and lead.get(cursor+4) != before.get(cursor+4):
                varied += 1
                assert lead[cursor+4][:2] == before[cursor+4][:2]
                assert lead[cursor+4][-1][2] == before[cursor+4][-1][2]
        cursor += count
    assert varied
    sw = drums.swing_for(p)
    for a,b in pairwise(score["melody"]):
        assert drums.apply_swing(a[0],sw)+a[1] <= drums.apply_swing(b[0],sw)+.001
    assert p == frozen and producer._preview(p,ranking=True) == producer._preview(p)
    E.save_plan_json(p,tmp_path/"Beat.sibbeat.json")
    again = E.load_plan_json(tmp_path/"Beat.sibbeat.json")
    assert E.arrange(again)[0] == score
    E.write_midi(p,tmp_path/"before.mid")
    E.write_midi(again,tmp_path/"after.mid")
    assert (tmp_path/"before.mid").read_bytes()==(tmp_path/"after.mid").read_bytes()


@pytest.mark.parametrize("kind", ["Space","original","edited","vocal","section","harmony"])
def test_explicit_arrangements_and_rhythm_ownership(kind):
    p = trap()
    if kind == "Space":
        p = dict(p,take="Space")
    elif kind == "original":
        p = dict(p,density="original")
    elif kind == "edited":
        p = E.apply_note_edits(p, {"melody":[(0,4,63,80),(7,3,65,85)]})
    elif kind == "vocal":
        p = E.make_plan("trap with sung answers", seed=334, flow="late", length="auto_song", beat_vocals=True)
    elif kind == "section":
        p = dict(p,custom_sections=E.serialize_sections(p))
    else:
        p = dict(p,fixed_harmony=True)
    assert E.arrange(p) == E.arrange(prior(p))
