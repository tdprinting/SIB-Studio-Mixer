"""Named instrument jobs survive composition, negative briefs and project recall."""
from copy import deepcopy
import json

import pytest

from sib_studio.core.beatgen import (director, director_band, engine as E, producer, prompt,
                                     session, workstation as W)


@pytest.mark.parametrize("name,patch", [
    ("clav", "clavi"), ("clavinet", "clavi"), ("TX81Z Clavisynth", "clavi"),
    ("pizzicato string", "pizz"), ("plucked strings", "pizz"), ("studio grand", "grand"),
    ("acoustic archtop", "guitar"), ("clean electric", "clean"), ("picked nylon", "nylon"),
    ("tenor sax", "sax"), ("vibraphone", "vibes"),
])
def test_aliases_use_the_same_patch_for_requests_and_omissions(name, patch):
    parsed = E.parse_idea("hook on "+name)
    assert session.ROLE[parsed["players"]["melody"]] == patch
    omitted = E.parse_idea("without "+name)
    assert "live:"+patch in omitted["excluded_sounds"]
    assert not omitted["roles"]


def test_new_names_respect_job_exclusions_and_the_picker():
    p = E.parse_idea("no clavinet hook or plucked string replies. Use piano chords.")
    assert set(p["excluded_players"]["melody"]) == {"live:clavi"}
    assert set(p["excluded_players"]["counter"]) == {"live:pizz"}
    assert p["players"] == {"chords": "piano"}
    assert E.parse_idea("clean electric bass and clean electric keys")["roles"] == ["rhodes"]
    assert session.assign_parts(["clavi", "felt"], {"melody": "clavi"}, {"melody": "live:clean"}) == [
        "", "felt"]


def test_named_lead_beats_a_generic_hook_hint():
    p = E.parse_idea("a guitar hook, piano lead, nylon guitar fills, Stage 73 chords")
    assert p["players"] == dict(melody="piano", counter="nylon", chords="stage73")
    assert "synth" not in p["roles"]


def _compose(text, style="trap", **kwargs):
    if not session.installed():
        pytest.skip("Needs the session players")
    p, = W.compose(False, idea=text, style=style, director="auto", length="auto_song", seed=5613,
                   environment="off", **kwargs)
    assert not E.voices.active(p) and not E.voices.vocal_parts(p)
    return p


@pytest.mark.parametrize("brief,style,players", [
    ("Full rap beat with a repeated note clavinet hook and felt piano under a long 808",
     "trap", ("clavi", "felt", None)),
    ("Four note falling hook. Vibraphone lead over Stage 73 chords and plucked string answers.",
     "trap", ("vibes", "stage73", "pizz")),
    ("Warm keys for the chords, clean electric on the hook, tenor sax counter line",
     "rnb", ("clean", "grand", "sax")),
    ("Strings answering, picked clean guitar lead, grand piano chords",
     "boombap", ("clean", "grand", "strings")),
    ("Lead on alto sax over electric piano and picked nylon guitar counter line",
     "rnb", ("sax", "fmkeys", "nylon")),
    ("Piano chords with a piano lead and jazz guitar responses",
     "rnb", ("grand", "grand", "jazzgtr")),
    ("Felt piano underneath, muted electric guitar riff and sax fills",
     "rnb", ("clean", "felt", "sax")),
])
def test_players_reach_the_song(brief, style, players):
    p = _compose(brief, style)
    events = E.arrange(p)[0]
    for lane, name in zip(("melody", "chords", "counter"), players):
        if name:
            assert p["sounds"][lane] == "live:"+name
            assert events[lane]
    restored = E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p))))
    assert restored["sounds"] == p["sounds"]
    assert E.arrange(restored)[0] == events


@pytest.mark.parametrize("brief,count", [
    ("Trap with a three note repeated hook, vibraphone lead, handpan replies", 3),
    ("Rap beat with a two note repeated hook, clipped notes and orchestral stabs", 2),
    ("Four-note repeated-note clavinet riff over felt piano", 4),
])
def test_repeated_hooks_are_heard_as_repeated_attacks(brief, count):
    assert director.brief(brief)["shape"] == "pulse"
    p = _compose(brief)
    if "stabs" in brief:
        assert p["sounds"]["chords"] == "live:strings"
    melody = producer._preview(p, ranking=True)[0]["melody"]
    first = [m for t, _, m, _ in melody if t < 32]
    assert len(first) == count and first[0] == first[1]


def test_new_clavi_chords_use_valid_catalog_ids_and_legacy_bands_stay_unchanged(monkeypatch):
    p = _compose("piano hook over clavinet chords")
    catalog = W.catalog()["melodic"]
    assert "Clavisynth" in catalog["live:clavi"] and "clavinet" in catalog["live:clavi"]
    assert set(director_band.KEYS).issubset(catalog)
    assert all("live:"+session.ROLE[r] in catalog for r in prompt.CAST_NAMES.values())
    assert p["director"]["band"]["kind"] == "cut"
    legacy = deepcopy(p)
    del legacy["director"]["band"]["clavi"]
    before = E.arrange(legacy)[0]
    monkeypatch.setattr(director_band, "KEYS", tuple(x for x in director_band.KEYS if x != "live:clavi"))
    assert E.arrange(legacy)[0] == before


def test_leaving_room_for_vocals_does_not_erase_the_named_reply():
    # At seed 5613 the open hook parked the reply, then a random stabs
    # arrangement cleared its only remaining entrance in the bridge.
    text = "A clavinet hook over piano chords, plucked string answers, room for vocals"
    p = _compose(text)
    assert E.songcraft.active(p, "open_hook")
    assert p["sounds"]["counter"] == "live:pizz"
    assert p["director"]["staging"]["kind"] in ("handoff", "echo")
    notes = E.arrange(p)[0]
    assert all(notes[k] for k in ("melody", "chords", "counter"))
    # A specific staging request still wins over the automatic choice.
    requested = _compose(text+", chords follow the drums")
    assert requested["director"]["staging"]["kind"] == "stabs"
