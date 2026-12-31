"""Real single hits on phone and desktop, and the acoustic band's handoffs."""
from copy import deepcopy
from io import BytesIO
import json
from zipfile import ZipFile

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import (
    arrangement, compare, country_phrasing, drums, engine as E, ensemble, session, sounds,
)


@pytest.mark.parametrize("name, kit, part", [
    ("Drop Point", "wideclap", "melody"),
    ("Last Signal", "crossstick", "chords"),
    ("Dirt road", "brushroom", None),
])
def test_both_catalogs_recall_the_named_kit_and_keyboard(name, kit, part):
    from sib_studio.core.beatgen import workstation

    row = next(p for p in workstation.catalog()["presets"] if p["name"].endswith(name))
    assert row in E.BEAT_PRESETS
    p = E.make_plan(row["idea"], style=row["style"], bpm=row["bpm"], length="auto_song",
                    beat_vocals=False, environment="off", seed=34493)
    assert p["sounds"]["drums"] == "kit:"+kit
    assert not E.voices.active(p)
    if part:
        assert p["design"]["keyboard_ranges"] == {part: -1}
        assert p["design"]["backbeat"] == "written"
    assert E.arrange(p) == E.arrange(E.deserialize_plan(E.serializable_plan(p)))


def test_choose_kit_separately_from_the_hands():
    from sib_studio.core.beatgen import backbeat

    for name, kit in (("Wide Clap", "wideclap"), ("Dry Room", "dryroom"),
                      ("Soft Room", "softroom"), ("Roadhouse", "roadhouse")):
        assert ensemble.kit_request("use the "+name+" drums") == kit
        assert ensemble.kit_request("no "+name+" kit") is None
        assert "kit:"+kit in E.parse_idea("without the "+name+" drum kit")["excluded_sounds"]
        assert backbeat.request(name+" kit, snare backbeat") == "snare"
    assert backbeat.request("use a wide clap") == "clap"
    assert E.parse_idea("no wide clap")["omit_hits"] == ["clap"]
    assert E.make_plan("Wide Clap drums", style="trap", sounds={"drums": "kit:trap"},
                       seed=962)["sounds"]["drums"] == "kit:trap"


def test_a_long_player_exclusion_list_still_leaves_a_piano_alternative():
    from sib_studio.core.beatgen import prompt

    keys = {"melody": "live:solo", "chords": "live:grand", "counter": "live:trumpet"}
    denied = {"live:"+k for k in ("grand", "stage73", "strings", "organ", "harp", "clavi")}
    prompt.recast(keys, denied, (), recorded=True)
    assert keys["chords"] not in denied and sounds.available(keys["chords"])


def test_room_bank_has_independent_performances_and_redistribution_records():
    used = set()
    with ZipFile(session.ROOM_BANK) as bank:
        src = json.loads(bank.read("sources.json"))
        index = json.loads(bank.read("index.json"))
        assert index.keys() == session.ROOM_KIT_GROUPS.keys()
        for name in src["notices"]:
            assert b"CC0 1.0 Universal" in bank.read(name)
        assert {s["license"] for s in src["sources"].values()} == {"CC0-1.0"}
        for group, rows in index.items():
            assert [level for root, level, name in rows] == [0, 0, 0, 1, 1, 1]
            hits = set()
            for _, _, name in rows:
                raw = bank.read(name)
                y, sr = sf.read(BytesIO(raw), dtype="float32")
                assert sr == 44100 and y.ndim == 1 and len(y) > .2*sr
                assert .1 < np.max(abs(y)) < .95
                assert abs(y[0]) < .0001 and abs(y[-1]) < .0001
                if group.startswith("livesticks"):
                    # Each mic must hear the same strike, including the
                    # room tail. Never combine separate performances.
                    keys = src["outputs"][name]
                    assert len(keys) >= 2
                    takes = {src["samples"][key][1].split("/")[-1].split("_", 1)[1] for key in keys}
                    assert len(takes) == 1
                used.update(src["outputs"][name])
                hits.add(raw)
            assert len(hits) == 6, group
        assert used == src["samples"].keys()
        assert set(src["outputs"]) == {f for f in bank.namelist() if f.endswith(".flac")}


@pytest.mark.parametrize("key,label,idea", [
    ("brushroom", "brush room", "slow country ballad"),
    ("crossstick", "cross stick", "piano trap swing"),
    ("livesticks", "live sticks", "country shuffle"),
])
def test_room_kit_requests_exclusions_edits_and_playback_survive_recall(key, label, idea):
    sound = "kit:" + key
    assert ensemble.kit_request(idea+" with "+label+" drums") == key
    assert ensemble.kit_request("skip the "+label+" kit") is None
    assert sound in E.parse_idea("no "+label+" kit")["excluded_sounds"]
    assert sounds.available(sound) and sound in dict(sounds.catalog("drums"))
    p = E.make_plan(idea+" with "+label+" kit", seed=212, length="loop8")
    assert p["sounds"]["drums"] == sound
    velocities = dict(zip(("kick","snare","hat","openhat"), session.KITS[key].layers))
    if key == "livesticks":
        velocities["rim"] = 80
    for voice, threshold in velocities.items():
        rr = {}
        files = [session.kit_file(key, voice, vel, rr) for vel in [threshold-1]*4+[threshold]*4]
        assert files[0] == files[3] and files[4] == files[7] and len(set(files)) == 6
    grid = E.pattern_for_editing(p)["drum_grid_bars"]
    grid[5]["snare"][2] = dict(on=True, div=3, vel=74)
    q = E.apply_drum_grid_bars(p, grid)
    saved = E.deserialize_plan(E.serializable_plan(q))
    assert saved["sounds"]["drums"] == sound
    region = compare.passages(q)["Loop B"]
    sr = 12000
    cut = round(region[0]*sr*15./p["bpm"])
    full = E.render_raw(q, sr, parts=["drums"])[0]["drums"]
    excerpt = E.render_raw(saved, sr, parts=["drums"], region=region)[0]["drums"]
    for voice, x in excerpt.items():
        assert np.isfinite(x).all()
        np.testing.assert_array_equal(x[sr*2:cut], full[voice][cut+sr*2:2*cut])


@pytest.mark.parametrize("kit, alternate, style", [
    ("brushroom", "country", "country"), ("crossstick", "boombap", "boombap"),
    ("dustcut", "boombap", "drill"), ("nightwire", "trap", "melodic_trap"),
    ("flashpop", "pop", "pop"), ("livesticks", "roadhouse", "country"),
])
def test_missing_microphone_swaps_only_playback_and_recovers_after_install(kit, alternate, style, monkeypatch):
    from sib_studio.core.beatgen import workstation

    sid = "kit:" + kit
    p = E.make_plan(style=style, seed=49, sounds={"drums": sid})
    saved = deepcopy(p)
    assert p["sounds"]["drums"] == sid and sounds.available(sid)
    zones = dict(session._zones())
    zones.pop(session.KITS[kit].hat)
    with monkeypatch.context() as mp:
        mp.setattr(session, "_zones", lambda: zones)
        assert not sounds.available(sid)
        assert kit not in session.kit_choices(style, "brushes" if style == "country" else "late")
        heard = workstation.playback_plan(p, desktop=True)
        assert heard["sounds"]["drums"] == "kit:" + alternate
        assert heard["_fallbacks"]["drums"] == (sid, "kit:" + alternate)
        restored = workstation.exchange_plan(heard)
        assert restored["sounds"] == saved["sounds"] and "_fallbacks" not in restored
        events = [(0, "kick", 95), (2, "hat", 76), (4, "snare", 92)]
        actual, expected = [sounds.render_drums(k, events, .12, 1., 12000) for k in (kit, alternate)]
        assert actual.keys() == expected.keys()
        for voice in expected:
            np.testing.assert_array_equal(actual[voice], expected[voice])
    assert p == saved
    assert workstation.playback_plan(restored, desktop=True)["sounds"]["drums"] == sid


def test_automatic_kit_has_to_be_installed_and_user_locks_take_priority(monkeypatch):
    for style, feel, id_ in (("rnb", "swing", "crossstick"), ("country", "brushes", "brushroom"),
                             ("trap", "late", "crossstick"), ("boombap", "swing", "crossstick")):
        assert id_ in session.kit_choices(style, feel)
        assert id_ not in ensemble.allowed_kits(session.kit_choices(style,feel), ["kit:"+id_])
    plan = E.make_plan("country ballad with brush room drums", seed=78, sounds={"drums":"kit:lofi"})
    assert plan["sounds"]["drums"] == "kit:lofi"
    prior = {g:v for g,v in session._zones().items() if g not in session.ROOM_KIT_GROUPS}
    monkeypatch.setattr(session, "_zones", lambda: prior)
    assert not sounds.available("kit:brushroom") and not sounds.available("kit:crossstick")
    assert session.kit_choices("country", "brushes") == ("country",)
    assert "crossstick" not in session.kit_choices("rnb", "late")


@pytest.mark.parametrize("instrument", ["solo", "harmonica"])
def test_country_verse_keeps_the_vocal_space_and_hook_develops_over_returns(instrument):
    p = E.make_plan("country ballad", seed=804, bpm=87, length="auto_song", root=9,
                    scale="minor", humanize=.35, sounds={"melody":"live:"+instrument})
    assert p["design"]["country_lines"] == 1
    notes = [(0,5.5,69,88),(6,1.85,74,70),(8,7.8,72,80)]
    chord = {0,4,9}
    original = deepcopy(p)
    def play(q, i, visit=0, role="Hook", ref=notes):
        bar = arrangement.Bar(role, visit, i, 8, visit==2, False, .8, 16)
        return country_phrasing.answer(q, bar, chord, notes, ref)
    assert play(p, 0) == play(p, 2) == notes
    assert play(p, 4, ref=[]) == notes and play(p, 4) != notes
    assert [n[2] for n in play(p, 4, 2)] == [69, 71, 72]
    assert [n[0] for n in play(p, 4, 2)] == [0, 6, 8]
    for q in (dict(p, design=dict(p["design"],country_lines=0)), dict(p, custom_sections=[[]]),
              dict(p, fixed_harmony=True),dict(p, edited_parts=["chords"]),dict(p,vocal_fit={"version":2})):
        assert play(q,4,2) == notes
    verse = [play(p, i, role="Verse") for i in (0,2)]
    assert sorted(map(len,verse)) == [2,3]
    for line in verse:
        assert line[0][0] == notes[0][0] and line[-1] == notes[-1]
        assert all(drums.apply_swing(t,drums.swing_for(p))+d <= 16 for t,d,*_ in line)
    assert p == original


def test_wire_strokes_keep_the_same_beats_and_shape_a_two_bar_backbeat():
    p = E.make_plan("country ballad with a Brush room kit", style="country",
                    bpm=87, seed=223196931, length="auto_song", beat_vocals=False,
                    sounds={"drums": "kit:brushroom"}, humanize=.4)
    assert p["playing"]["country"] == "brushes"
    old = dict(p, design={k:v for k,v in p["design"].items() if k != "country_touch"})
    (now, bars), (before, length) = E.arrange(p), E.arrange(old)
    assert bars == length
    assert now["bass"] == before["bass"]
    assert [n[:2] for n in now["drums"]] == [n[:2] for n in before["drums"]]
    changed = [(a,b) for a,b in zip(now["drums"], before["drums"]) if a!=b]
    assert len(changed)>12
    assert all(a[1]=="snare" and 0 < abs(a[2]-b[2]) <= 8 for a,b in changed)
    assert any(a[2] > b[2] for a,b in changed) and any(a[2] < b[2] for a,b in changed)
    direct = dict(p, humanize=0.)
    assert E.arrange(direct)[0]["drums"] == E.arrange(dict(old, humanize=0.))[0]["drums"]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p))) == (now,bars)


def test_brushed_snare_keeps_soft_hits_below_forte_and_both_have_a_tail():
    soft, strong = [], []
    with ZipFile(session.ROOM_BANK) as bank:
        index = json.loads(bank.read("index.json"))
        for _, layer, name in index["brushroomSnare"]:
            x, sr = sf.read(BytesIO(bank.read(name)))
            body = np.mean(x[:round(.080*sr)]**2)**.5
            tail = np.mean(x[round(.10*sr):round(.21*sr)]**2)**.5
            assert .05 < tail/body < .26
            (strong if layer else soft).append(body)
    assert .70 < max(soft)/min(strong) < .86
