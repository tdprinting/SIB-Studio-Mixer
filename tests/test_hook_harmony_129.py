"""An instrumental harmony is a second performed part in the returning hook."""
from collections import Counter
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    compare, drums, engine as E, hook_harmony, performance, producer, songcraft, voices,
)


def song(title, seed=4350, **opts):
    spec = next(row for row in E.BEAT_PRESETS if row["name"].endswith(title))
    args = {k: spec[k] for k in ("idea", "style", "mood", "bpm", "flow", "chord_rhythm") if k in spec}
    for key in ("humanize", "swing", "glide", "drive"):
        if key in spec:
            args["bass_drive" if key == "drive" else key] = spec[key]/100
    return E.make_plan(**dict(args, seed=seed, **opts))


def harmony(p):
    dry = songcraft.change(p, "hook_harmony", False)
    a, b = (E.arrange(q)[0] for q in (dry, p))
    assert E.score_changes(a, b) <= {"counter"}
    assert not Counter(a["counter"])-Counter(b["counter"])
    return b, list((Counter(b["counter"])-Counter(a["counter"])).elements())


def test_low_guitar_can_be_harmonized_in_the_glass_players_register():
    p = E.make_plan("R&B instrumental with a guitar solo", seed=21209, length="auto_song", flow="auto",
                    root=8, scale="phrygian")
    score, notes = harmony(p)
    assert p["sounds"]["counter"] == "live:glass"
    assert notes
    for t, d, m, _ in notes:
        assert 70 <= m <= 86 and t//16 not in score["melody"].solos
        assert any(a < t < a+w and m-n in (15, 16) for a,w,n,_ in score["melody"])


@pytest.mark.parametrize("title,key,scale", [
    ("Harbor lights",6,"minor"), ("Crossfade",7,"minor"), ("Red eye",8,"minor"),
    ("Glass elevator",5,"minor"), ("Night glass",1,"minor"), ("Blacktop",2,"minor"),
    ("Open fields",2,"major"), ("Two lanes",11,"major"), ("Daybreak",0,"major"),
    ("Closing time",9,"major"), ("Gravel drive",9,"minor"),
])
def test_counter_plays_a_short_consonant_phrase_only_on_the_last_return(title, key, scale):
    p = song(title, root=key, scale=scale)
    assert songcraft.active(p, "hook_harmony")
    old = deepcopy(p)
    final = compare.passages(p)["Final hook"][0]
    end = compare.passages(p)["Final hook ending"][0]
    assert end == final+64
    score, added = harmony(p)
    assert p == old and 1 <= len(added) <= 4
    assert all(final <= t < end+64 and 48 <= v <= 75 for t,d,m,v in added)
    assert len({t//16 for t,*_ in added}) <= 2
    solos = set(getattr(score["melody"], "solos", ())) | set(getattr(score["counter"], "solos", ()))
    sw = drums.swing_for(p)
    for t,d,m,v in added:
        assert t//16 not in solos
        assert any(a < t and drums.apply_swing(a,sw)+length > drums.apply_swing(t,sw)
                   and abs(k-m) in (3,4,8,9,15,16) for a,length,k,_ in score["melody"])
        assert m % 12 in {k % 12 for u,_,k,_ in p["chords"] if u//16 == (t-final)//16 % p["loop_bars"]}
    notes, swing, _ = performance.perform(p, "counter", score["counter"])
    assert all(drums.apply_swing(a[0],swing)+a[1] <= drums.apply_swing(b[0],swing)+.001
               for a,b in pairwise(notes))
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == score
    assert E.pattern_for_editing(p)["counter"] == E.pattern_for_editing(
        songcraft.change(p, "hook_harmony", False))["counter"]


@pytest.mark.parametrize("text,enabled", [
    ("harmonize the last hook", True), ("harmonise the final chorus", True),
    ("instrumental harmonies", True), ("harmonized chorus", True),
    ("no added harmony", False), ("without a harmonised chorus", False),
    ("don't harmonize the last hook", False), ("no final hook harmonies", False),
    ("no harmony on the chorus", False), ("avoid extra harmonies", False),
    ("no drums or instrumental harmonies", False), ("without synths, bass or hook harmonies", False),
    ("do not add final chorus harmony", False), ("don’t harmonise the last hook", False),
    ("skip a harmonized hook", False), ("remove harmonies from the hook", False),
    ("sung harmony", None), ("a banjo and harmonica", None),
    ("no backing vocal harmonies", None), ("no harmonies in the verses", None),
    ("no vocal harmony on the last hook", None),
])
def test_harmony_requests_do_not_recast_the_singer(text, enabled):
    assert hook_harmony.request(text) is enabled
    if enabled is not None:
        p = E.make_plan("atmospheric rap instrumental, "+text, seed=911, length="auto_song", flow="auto")
        assert not voices.used(p)
        assert songcraft.active(p, "hook_harmony") == enabled
        assert songcraft.active(producer._take(p, "Space"), "hook_harmony") == enabled


@pytest.mark.parametrize("text,singer,muted", [
    ("country song with a singer, no vocal harmonies", "refrain", ["harmony"]),
    ("slow R&B with a wordless duet, no vocal chops or harmonies", "duet", ["cut", "harmony"]),
    ("moody rap with a sung hook, without drums or backing harmonies", "refrain", ["harmony"]),
    ("psychedelic trap with vocal chops but no harmonies", "chop", []),
    ("R&B with vocals and harmonies, no instrumental harmonies", "harmony", []),
])
def test_excluding_a_layer_preserves_the_requested_voice_and_is_reversible(text, singer, muted):
    from sib_studio.core.beatgen import refrain
    p = E.make_plan(text, seed=2364, length="auto_song", flow="auto")
    assert p["vocal_hook"]["mode"] == singer
    assert p["vocal_hook"].get("muted", []) == muted
    assert not songcraft.available(p, "hook_harmony")
    q = E.deserialize_plan(E.serializable_plan(p))
    line = E.arrange(q)[0]["counter"]
    heard = refrain.audible(q, line)
    assert heard and all(refrain.layer(line.roles[t,m]) not in muted for t,d,m,v in heard)
    for layer in muted:
        q = refrain.toggle(q, layer, True)
    assert refrain.audible(q, line) == line


@pytest.mark.parametrize("title,key,mode", [
    ("Harbor lights",6,"minor"), ("Open fields",2,"major"), ("High tide",1,"minor"),
    ("Night glass",1,"minor"), ("Gravel drive",9,"minor"),
])
def test_rhythm_takes_keep_the_instrumental_return_and_never_overwrite_a_reply(title, key, mode):
    p = songcraft.change(song(title, root=key, scale=mode), "hook_harmony", True)
    score, notes = harmony(p)
    assert notes
    for part in ("bass", "drums"):
        q = E._reroll(p, part, None, 10291)
        fresh, sung = harmony(q)
        assert fresh["melody"] == score["melody"]
        assert songcraft.active(q, "hook_harmony") and sung
        if part == "bass":
            assert sung == notes and fresh["counter"] == score["counter"]
        else:
            # Replies can follow a new kick, so verify both neighbors of
            # every added note against the newly played response.
            for left, right in pairwise(fresh["counter"]):
                if left in sung or right in sung:
                    gap = right[0]-left[0]-left[1]
                    assert gap > 0
                    if gap < 4:
                        assert abs(right[2]-left[2]) <= 7
                    if gap < 1.25:
                        assert right[2] != left[2]
        assert E.arrange(E.deserialize_plan(E.serializable_plan(q)))[0] == fresh


def test_open_hook_pauses_the_player_and_restoring_the_guide_restores_the_same_take():
    p = song("Two lanes", root=11, scale="major")
    score, added = harmony(p)
    assert added
    q = songcraft.change(p, "open_hook", True)
    assert q["design"]["hook_harmony"] == 1 and not songcraft.active(q, "hook_harmony")
    assert E.arrange(q) == E.arrange(songcraft.change(q, "hook_harmony", False))
    assert E.arrange(songcraft.change(q, "open_hook", False))[0] == score
    assert not songcraft.active(producer._take(p, "Space"), "hook_harmony")
    for name in ("Side streets", "Tin roof"):
        assert "hook_harmony" not in song(name)["design"]


@pytest.mark.parametrize("cello", [False, True])
def test_a_suspended_vamp_gets_one_open_interval_without_defining_a_third(cello):
    if cello:
        # The automatic return can now resolve to F#m and support a third.
        # Request the suspended vamp explicitly to exercise the open fifth.
        p = song("High tide", seed=21144, root=1, scale="minor",
                 progression=[0]*4, chord_qualities=["sus2"]*4)
    else:
        p = E.make_plan("hard trap beat switch", seed=21173, root=8, scale="major",
                        length="auto_song", flow="auto")
    p = songcraft.change(p, "hook_harmony", True)
    score, added = harmony(p)
    assert len(added) == 1
    t,d,m,v = added[0]
    assert t >= compare.passages(p)["Final hook"][0]
    assert "sus" in E.song_chords(p)[int(t//16)]
    assert m % 12 in {k % 12 for a,w,k,_ in score["chords"] if a//16 == t//16}
    assert any(a < t < a+w and abs(k-m) in (5, 7, 17, 19) for a,w,k,_ in score["melody"])
    if cello:
        assert 48 <= m <= 68


def test_a_resolving_switch_prefers_a_third_over_the_suspended_fallback():
    p = song("High tide", seed=21144, root=1, scale="minor")
    score, added = harmony(songcraft.change(p, "hook_harmony", True))
    # Both four-bar phrases resolve to F#m on this chart. Each has its
    # own answer, with neither doubling the open-fifth fallback.
    assert len(added) == 2 and added[1][0] - added[0][0] >= 32
    for (t, d, m, v), interval in zip(added, (9, 3), strict=True):
        assert E.song_chords(p)[int(t//16)] == "F#m"
        # A major sixth below F# is the inversion of the minor third.
        # The second phrase answers A directly a minor third below.
        assert 48 <= m <= 68 and any(a < t < a+w and k-m == interval for a,w,k,_ in score["melody"])


def test_legacy_manual_masked_and_sung_parts_own_their_notes():
    p = song("Night glass")
    dry = songcraft.change(p, "hook_harmony", False)
    assert "hook_harmony" not in dry["design"]
    assert E.arrange(dry) == E.arrange(E.deserialize_plan(E.serializable_plan(dry)))
    form = [["Hook", 8, 1., E.PARTS], ["Verse", 4, .7, E.PARTS],
            ["Hook", 8, 1., ["drums","bass","chords","melody"]]]
    for q in (dict(p, reference={"bpm": 87}), dict(p, sketch={"follow": True}),
              dict(p, instrument_clip={"enabled":True}), dict(p, custom_sections=form), dict(p, length="loop8"),
              dict(p, custom_sections=form[:2]), dict(p, density="original"), voices.change(p, "refrain"),
              *(E.apply_note_edits(p, {part:p[part]}) for part in ("chords","melody","counter"))):
        assert not songcraft.active(q, "hook_harmony")
    q = dict(p, custom_sections=form)
    assert not any(t >= 12*16 for t,*_ in E.arrange(q)[0]["counter"])
    assert not songcraft.available(song("Paper moon"), "hook_harmony")
    assert not songcraft.available(E.make_plan("country instrumental without counter melody",
                                               seed=101, length="auto_song"), "hook_harmony")


def test_final_audition_and_midi_share_the_accent_velocity_and_performance_clock(tmp_path, monkeypatch):
    p = song("Red eye", root=8, scale="minor")
    score, added = harmony(p)
    before = songcraft.change(p, "hook_harmony", False)
    assert added and "Final hook ending" in compare.shared([p, before])
    notes, swing, _ = performance.perform(p, "counter", score["counter"])
    original = E._track
    captured = {}
    def record(name, msgs, program, **kwargs):
        captured[name] = msgs
        return original(name, msgs, program, **kwargs)
    monkeypatch.setattr(E, "_track", record)
    E.write_midi(p, tmp_path/"Final.mid")
    assert [(at,msg[1],msg[2]) for at,_,msg in captured["counter"] if msg[0] == 0x93] == [
        (int(120*drums.apply_swing(t,swing)),m,v) for t,d,m,v,*_ in notes]
    for name in ("Final hook", "Final hook ending"):
        region = compare.passages(p)[name]
        assert compare.chart(p, name) == E.song_chords(p)[region[0]//16:region[0]//16+4]
        raw, events = E.render_raw(p, 12000, parts=["counter"], region=region)
        start = region[0]
        expected = [(t-start,d,m,v) for t,d,m,v in added if start <= t < start+64]
        assert expected and all(n in events["counter"] for n in expected)
        bare, _ = E.render_raw(before, 12000, parts=["counter"], region=region)
        assert np.max(abs(raw["counter"]-bare["counter"])) > .001
