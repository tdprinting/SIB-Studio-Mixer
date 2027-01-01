"""Versioned double bass, its recorded takes and phone playback."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

import numpy as np
import pytest
import soundfile as sf

from mobile import studio
from sib_studio.core.beatgen import engine, production_mix, recorded_tone, session, workstation


def test_pitch_dynamics_takes_and_credit_are_in_the_shipped_bank():
    sources = Path(__file__).resolve().parents[1]/"tools"/"country-upright-sources.json"
    manifest = json.loads(sources.read_text(encoding="utf-8"))
    with ZipFile(session.UPRIGHT_BANK) as z:
        assert sha256(z.read("CC0.txt")).hexdigest() == manifest["license_sha256"]
        assert b"CC0 1.0 Universal" in z.read("Country-Upright-credits.txt")
        notes = json.loads(z.read("sources.json"))
        assert notes["license"] == "CC0-1.0"
        rows = json.loads(z.read("index.json"))["upright_pluck"]
        assert len(rows) == len(notes["outputs"]) == len(manifest["notes"]) == 105
        unique = set()
        for (root, level, file), (key, strength, take, cents, src, digest) in zip(rows, manifest["notes"]):
            assert [root, level, file] == [key, strength, f"plucks/{key}-{strength}-{take}.flac"]
            assert notes["outputs"][file] == dict(path="Samples/pizz/"+src, sha256=digest, cents=cents)
            data = z.read(file)
            assert session._sample_bytes(file) == data
            unique.add(sha256(data).digest())
            y, sr = sf.read(BytesIO(data))
            assert sr == 44100 and y.ndim == 1 and len(y) > sr
            assert np.isfinite(y).all() and .05 < max(abs(y.min()), y.max()) < .82
            assert abs(y[0]) < .0001 and abs(y[-1]) < .0001
        assert len(unique) == len(rows)


def test_soft_medium_and_strong_plucks_rotate_independently_across_nearby_keys():
    index = session._zones()
    assert session._upright_ready(index)
    recorded = index["upright_pluck"]
    assert set(recorded) == set(range(21, 61, 3))
    counts = {}
    for note in range(21, 61):
        root = min(recorded, key=lambda k: abs(k-note))
        assert abs(note-root) <= 1
        for level, (lo, hi) in enumerate(((1, 69), (70, 90), (91, 127))):
            takes = recorded[root][level]
            assert 2 <= len(takes) <= 3
            for i in range(len(takes)):
                assert session._upright_take(note, hi if i else lo, counts, index) == (root, takes[i])


def test_picking_up_a_passage_uses_the_same_takes_and_releases():
    events = [(i*.5, 36, 84, .25, None) for i in range(6)]
    def play(notes, frames, first=0):
        return session.play("upright", notes, 16000, frames, True, True,
                            first=first, align=recorded_tone.COUNTRY_UPRIGHT)
    full = play(events, 48000)
    assert not np.array_equal(full[:8000], full[8000:16000])
    tail = play([(max(0., t-1.), *rest) for t, *rest in events], 32000, first=2)
    np.testing.assert_array_equal(full[16000:], tail)


@pytest.fixture(scope="module")
def porch():
    return workstation.compose(False, style="country", country_feel="porch", seed=465298576,
                               bpm=88, root=2, scale="major", mood="happy")[0]


def legacy(plan):
    cfg = plan["design"].copy()
    del cfg["country_plucks"]
    return dict(plan, design=cfg)


def test_old_and_new_scores_match_while_the_plucks_survive_edits_and_phone_transfer(porch, tmp_path):
    old = legacy(porch)
    assert porch["sounds"]["bass"] == "live:upright"
    assert porch["sounds"]["melody"] == "live:banjo"
    assert engine.performance_changes(old, porch) == {"bass", "melody"}
    assert recorded_tone.alignment(old, "bass") == 0
    assert recorded_tone.alignment(porch, "bass", "live:pickbass") == 0
    assert recorded_tone.alignment(dict(porch, style="jazz"), "bass") == 0
    assert engine.arrange(old) == engine.arrange(porch)
    notes = [(0, 2, 36, 77)]
    def bass(plan):
        return engine.audition_notes(plan, "bass", notes, 16000)
    modern = bass(porch)
    assert not np.array_equal(bass(old), modern)
    for p, name in ((old, "old"), (porch, "new")):
        file = tmp_path/(name+".sibbeat.json")
        engine.save_plan_json(p, file)
        recalled = studio.portable(engine.load_plan_json(file))
        np.testing.assert_array_equal(bass(recalled), bass(p))
        engine.write_midi(recalled, tmp_path/(name+".mid"))
    assert (tmp_path/"old.mid").read_bytes() == (tmp_path/"new.mid").read_bytes()


def test_unavailable_or_incomplete_bank_falls_back_for_the_whole_performance(monkeypatch):
    idx = session._players()
    def play(mode):
        return session.play("upright", [(0., 33, 78, .25, None)], 16000, 8000, expressive=True, align=mode)
    prior = play(False)
    for incomplete in ({}, idx["upright_pluck"] | {60: {0: ["only-soft"]}}):
        monkeypatch.setattr(session, "_players", lambda: dict(idx, upright_pluck=incomplete))
        np.testing.assert_array_equal(play(recorded_tone.COUNTRY_UPRIGHT), prior)


def test_country_rap_and_legacy_boom_bap_keep_their_bass_players():
    cross = workstation.compose(False, style="country", country_feel="trap", seed=1323)[0]
    assert "country_plucks" not in cross["design"]
    assert recorded_tone.alignment(cross, "bass") == 0
    beat = workstation.compose(False, style="boombap", seed=1323)[0]
    assert beat["sounds"]["bass"] == "live:upright"
    assert "country_plucks" not in beat["design"]
    assert recorded_tone.alignment(beat, "bass") == recorded_tone.COUNTRY_UPRIGHT
    legacy = dict(beat, design={k: v for k, v in beat["design"].items() if k != "period"})
    assert recorded_tone.alignment(legacy, "bass") == 0
    assert recorded_tone.alignment(beat, "bass", "live:bass") == 0


def test_keep_the_banjo_roll_above_the_guitar_only_on_automatic_leads(porch):
    old = legacy(porch)
    def gain(plan, part):
        sr = 12000
        tone = .145*np.sin(2*np.pi*330*np.arange(sr*3)/sr)
        audio = np.column_stack((tone, tone)).astype(np.float32)
        production_mix.ride(audio, sr, plan, part, [("Hook", 1, 0, {part})], 15./plan["bpm"])
        return np.max(np.abs(audio))
    def change(new, before, part):
        return 20*np.log10(gain(new, part)/gain(before, part))
    assert change(porch, old, "melody") == pytest.approx(1.75, abs=.02)
    assert change(porch, old, "bass") == pytest.approx(-1.10, abs=.02)
    for part in ("melody", "bass"):
        assert change(dict(porch, edited_parts=[part]), dict(old, edited_parts=[part]), part) == 0
    for part in ("chords", "drums", "counter"):
        assert change(porch, old, part) == 0


def unchanged_releases(plan):
    design = {k: v for k, v in plan["design"].items() if k != "country_release"}
    return dict(plan, design=design)


def test_porch_downstroke_keeps_only_the_last_string_and_yields_to_the_singer(porch):
    from sib_studio.core.beatgen import arrangement, country_player
    bar = arrangement.Bar("Verse", 0, 0, 8, False, False, .9, 16, root_pc=2)
    hand = ((57, 62, 66), 4, 8.35, -7, False)
    play = country_player.treble_release
    assert 10 < play(porch, bar, hand, ()) < 12
    assert play(porch, bar, hand, [(9.8, 12, 65)]) < 9.8
    assert play(porch, bar, hand, [(8.2, 10, 66)]) is None
    assert play(porch, bar, (hand[0], 4, 5.8, -7, False), ()) is None
    for p in (unchanged_releases(porch), dict(porch, edited_parts=["chords"]),
              dict(porch, guitar=dict(porch["guitar"], mode="written")), dict(porch, humanize=0),
              dict(porch, playing=dict(porch["playing"], country="train"))):
        assert play(p, bar, hand, ()) is None


def test_guitar_release_does_not_add_attacks_or_change_the_groove(porch):
    from sib_studio.core.beatgen import performance
    old = unchanged_releases(porch)
    before = engine.arrange(old)[0]
    after = engine.arrange(porch)[0]
    assert engine.score_changes(before, after) == {"chords"}
    assert engine.performance_changes(old, porch) == {"chords"}
    notes = after["chords"]
    assert len(before["chords"]) == len(notes)
    for a, b in zip(before["chords"], notes):
        assert a[0] == b[0] and a[2:] == b[2:]
        assert a[1] <= b[1] and b[1]-a[1] < 3.2
    local = studio.portable(engine.deserialize_plan(engine.serializable_plan(porch)))
    played = performance.perform(porch, "chords", notes)[0]
    assert played == performance.perform(local, "chords", engine.arrange(local)[0]["chords"])[0]
    assert {touch.soft for _, _, _, v, touch in played if v < 76} == {True, False}


def test_detached_ballad_bow_keeps_its_gate_and_fast_pickups_still_bounce():
    from sib_studio.core.beatgen import country_player
    # Specify the instrument under test. A ranking change can make a
    # pedal steel, rather than a fiddle, the winning ballad performance.
    p = workstation.compose(True, style="country", country_feel="brushes", seed=1323,
                            sounds={"melody": "live:solo"})[0]
    assert p["sounds"]["melody"] == "live:solo"
    def first(plan, gap):
        unit = plan["bpm"]/15
        line = [(0., .28*unit, 71, 76), (gap*unit, .9*unit, 74, 80)]
        return country_player.inflect(plan, "melody", line, .45)[0]
    was, now = first(unchanged_releases(p), .8), first(p, .8)
    assert was[-1].mode == "spiccato"
    assert now[-1].mode == "bow" and now[3] < was[3] and now[1] > was[1]
    assert first(p, .38)[-1].mode == "spiccato"
    assert "melody" in engine.performance_changes(unchanged_releases(p), p)
