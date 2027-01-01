"""Learn arrangement decisions and built-in players only, across both adapters."""
from copy import deepcopy
import json
from types import SimpleNamespace

import pytest

from mobile import studio
from sib_studio.core.beatgen import (brain, engine, study_band, study_book as book,
                                     take_study, voices, workstation)


@pytest.fixture(scope="module")
def performance():
    bars = [[0, 0, 1, 2, 0]]*4 + [[6, 6, 5, 6, 0]]*12
    ref = dict(style="boombap", bpm=91., root=4, scale="minor", music=dict(pace="pedal"),
               staging=dict(version=1, kind="pluck", cues=[[0, 4, "expose"]]),
               shape=dict(version=1, bars=bars, sections=[[0, 4, 0, 0], [4, 4, 1, 1], [8, 8, 2, 2]]))
    return workstation.compose(False, director="pulse", seed=412, style="boombap", reference=ref,
                               root=4, scale="minor", length="auto_song", palette="session",
                               idea="Full rap beat, rising hook, picked clean guitar lead, grand piano chords, "
                                    "strings answering and punchy drums")[0]


def test_study_take_on_phone_and_recast_with_desktop(performance, tmp_path):
    plan = dict(performance, title="Private title")
    target = take_study.read(plan)
    value = json.loads(json.dumps(engine.serializable_plan(plan)))
    result = studio.handle(dict(action="study", op="take", value=value))
    assert result["memory"]["guides"] == [target] and result["added"] == 1
    assert studio.handle(dict(action="study", op="take", value=value, memory=result["memory"]))["added"] == 0
    assert target["ensemble"]["touch"] == "finger" and target["ensemble"]["call"] == ["rise", 5]
    assert "picked guitar" in result["studyCards"][0]
    store = brain.BeatBrain(str(tmp_path/"lessons.json"))
    book.change(store, "take", plan, persist=True)
    text = book.export_text(store)
    assert "Private title" not in text and "punchy" not in text
    assert book.import_text(text) == [target]
    for enabled in (False, True):
        options = dict(seed=673, director="auto", palette="session", idea="")
        mobile, = studio.compose(dict(options=options, study=1, studyExpected=target, studyPlayers=enabled), store)
        book.pin(options, store, 1, players=enabled, expected=target)
        assert ("ensemble" in options["reference"]) == enabled
        desktop, = workstation.compose(False, **options)
        assert mobile["sounds"] == desktop["sounds"] and mobile["director"] == desktop["director"]
        assert desktop["bpm"] == 91. and engine.arrange(desktop)[1] == 16
        assert not desktop.get("vocal_hook") and desktop["ambience"]["scene"] == "off"
        if enabled:
            assert desktop["sounds"] == plan["sounds"]
            assert desktop["director"]["string_touch"] == "finger"
            assert desktop["director"]["theme"][1:] == target["ensemble"]["call"]
            assert desktop["melody"] != plan["melody"]
        else:
            assert desktop["sounds"] != plan["sounds"]
    assert book.guides(store) == [target]


def test_control_and_text_take_precedence(performance):
    g = take_study.read(performance)
    for text, explicit in [("acoustic guitar lead", {}), ("", {"melody": "live:guitar"})]:
        result, = workstation.compose(False, seed=673, director="auto", reference=g,
                                      idea=text, sounds=explicit)
        assert result["sounds"] == dict(performance["sounds"], melody="live:guitar")
    other, = workstation.compose(False, seed=673, director="auto", reference=g,
                                 idea="No guitar, three-note falling piano lead, Night Wire drums, 808")
    assert other["sounds"]["melody"] in ("live:piano", "live:grand", "live:felt", "live:c5grand")
    assert other["sounds"]["drums"] == "kit:nightwire"
    assert other["sounds"]["bass"] == "synth:808"
    assert "string_touch" not in other["director"] and other["director"]["theme"][2] == 3
    for text in ("different instruments", "switch the band"):
        opts = dict(idea=text, style="boombap")
        assert study_band.follow(opts, g, engine.parse_idea(text)) is None
        assert "sounds" not in opts


def test_muted_voice_custom_audio_and_written_melody_are_not_taught(performance):
    muted = take_study.read(dict(performance, mixer={"muted": ["melody"]}))
    assert "touch" not in muted["ensemble"] and "melody" not in muted["ensemble"]["players"]
    written = take_study.read(dict(performance, edited_parts=["melody"]))
    assert "touch" not in written["ensemble"] and "call" not in written["ensemble"]
    data = dict(performance, embedded_kit={"path": "secret"}, instrument_clip={"enabled": True},
                sounds=dict(performance["sounds"], counter="live:voxair", chords="file:secret"))
    result = study_band.learn(data, [{k: [1] for k in engine.PARTS}])
    assert set(result["players"]) == {"bass"}
    assert "call" not in result and "secret" not in str(result)


@pytest.mark.parametrize("bad", [*sorted(voices.VOCAL_SOUNDS), "live:private", "custom:vst",
                                 "kit:ref", "gm:mine", ["synth:piano"], None, {}])
def test_study_cannot_enable_vocals_or_unknown_players(bad):
    assert not study_band.clean(dict(version=1, players=dict.fromkeys(engine.PARTS, bad)))
    assert study_band.clean(dict(version=1, players=dict(chords="synth:piano", bass=bad),
                                 call=["rise", 4], touch="private", file="private")) == {
        "version": 1, "players": {"chords": "synth:piano"}}


def test_import_adds_instrument_guidance_without_an_extra_slot(performance):
    full = take_study.read(performance)
    old = deepcopy(full)
    old.pop("ensemble")
    store = SimpleNamespace(data=dict(guides=[old], ratings=11))
    payload = book.export_text(SimpleNamespace(data=dict(guides=[full])))
    assert book.change(store, "import", payload) == 1
    assert book.change(store, "import", payload) == 0
    assert store.data == dict(guides=[full], ratings=11)
    with pytest.raises(ValueError):
        book.pin(dict(director="auto"), store, 1, expected=old)
