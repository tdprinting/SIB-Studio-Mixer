"""Signal, routing and recall checks for the session instruments and genre kits."""
from io import BytesIO
from zipfile import ZipFile
import json

import numpy as np
import pytest
import soundfile as sf

from sib_studio.core.beatgen import drums, engine, mixing, producer, session, sounds

SR = 22050


def test_bank_contents_and_credits():
    with ZipFile(session.BANK) as bank:
        credits = json.loads(bank.read("sources.json"))
        assert "CC0 1.0" in bank.read("CC0.txt").decode()
        index = json.loads(bank.read("index.json"))
        for group, rows in index.items():
            provenance = credits["recordings"][group]
            assert len(rows) == len(provenance["takes"])
            assert provenance["source"] in credits["revisions"]
            for key, layer, clip in rows:
                x, rate = sf.read(BytesIO(bank.read(clip)), dtype="float32")
                assert rate == 44100 and .01 < abs(x).max() < .95, clip
                assert layer in (0, 1) and 0 <= key <= 127
    for path in (session.studio_players.BANK, session.studio_players.COLORS,
                 session.studio_players.ACCENTS, session.KIT_BANK, session.ROOM_BANK):
        with ZipFile(path) as bank:
            extra = json.loads(bank.read("index.json"))
            assert not set(index).intersection(extra)
            assert {file for rows in extra.values() for _, _, file in rows} == {
                f for f in bank.namelist() if f.endswith(".flac")}
            index.update(extra)
    assert all(v in index for v in session.INSTRUMENTS)


@pytest.mark.parametrize("style", list(drums.STYLES))
def test_each_style_has_real_hits_and_no_synth_required(style, monkeypatch):
    def fail(*args, **kwargs):
        pytest.fail("Fell through to synthesis")
    monkeypatch.setattr(drums, "synth_hit", fail)
    monkeypatch.setattr(sounds, "synth_note_stereo", fail)
    p = producer.shortlist(style=style, seed=47, palette="acoustic")[0]
    assert p["sounds"]["drums"] == "kit:" + style
    for part in ("chords", "melody", "counter", "bass"):
        assert p["sounds"][part].startswith("live:")
    assert all(n[-1] is None for n in p["bass"] + p["bass_verse"])
    events = [(i, voice, 98) for i, voice in enumerate([*drums.VOICES, *drums.EXTRA_VOICES])]
    kit = sounds.render_drums(style, events, .1, 1.5, SR)
    assert all(.01 < abs(x).max() <= 1 for x in kit.values())
    for part in ("bass", "melody", "chords", "counter"):
        rendered = sounds.render_notes(p["sounds"][part], p[part][:3], .1, 4, SR)
        assert np.isfinite(rendered).all() and abs(rendered).max() > .001


def test_kit_differences_and_real_round_robins():
    signatures = set()
    for style in drums.STYLES:
        a = sounds.audition_sound("kit:" + style, SR)
        signatures.add(a.tobytes())
    assert len(signatures) == len(drums.STYLES)
    hits = [(i, "hat", 95) for i in range(3)]
    a = sounds.render_drums("lofi", hits, .5, 1.5, SR)["hat"][:, 0]
    b = sounds.render_drums("lofi", hits, .5, 1.5, SR)["hat"][:, 0]
    np.testing.assert_array_equal(a, b)
    assert not np.allclose(a[:2000], a[SR//2:SR//2+2000])
    layers = [session.hit("boombap", "snare", v, SR, {}, {}) for v in (40, 110)]
    assert not np.allclose(layers[0][:2000], layers[1][:2000])


def test_pitch_release_and_rate():
    for rate in (22050, 44100, 48000):
        tone = sounds.render_notes("live:grand", [(0, 8, 69, 94)], .1, 1., rate)
        freq = np.fft.rfftfreq(rate, 1/rate)
        peak = freq[abs(np.fft.rfft(tone[:rate, 0])).argmax()]
        assert abs(peak - 440) < 4
        assert np.max(abs(tone[int(1.4 * rate):])) == 0
        assert tone.dtype == np.float32


def test_legacy_revoice_reference_pins_and_recall():
    fixed = dict(bass="synth:808", drums="kit:sib", chords="synth:pad",
                 counter="synth:whine", melody="synth:pluck")
    p = engine.make_plan("drill with guitar", seed=44, sounds=fixed)
    assert p["sounds"] == fixed
    q = producer.change_instruments(p, "acoustic")
    assert q["sounds"]["melody"] == "live:guitar" and q["sounds"]["drums"] == "kit:drill"
    assert engine.arrange(q) == engine.arrange(p)
    assert p["sounds"] == fixed
    assert producer.change_instruments(q, "restore") == p
    assert "_original_sounds" not in engine.serializable_plan(q)
    r = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(q))))
    assert r["sounds"] == q["sounds"] == engine.reroll(q, "drums")["sounds"]
    assert not any(n[-1] for n in engine.apply_drum_grid_bars(r, r["drum_grid_bars"])["bass"])
    a, b = [engine.render(obj, SR)[1] for obj in (q, r)]
    np.testing.assert_allclose(a, b, atol=1e-6)
    for plan in producer.shortlist(style="rnb", seed=21, sounds={"drums": "kit:boombap"}):
        assert plan["sounds"]["drums"] == "kit:boombap"
    assert engine.make_plan("trap", reference={"bpm": 144, "kit": True})["sounds"]["drums"] == "kit:ref"


def test_muted_articulations_and_explicit_instrument_choices():
    p = engine.make_plan("R&B with electric guitar and piano, finger bass")
    assert p["sounds"]["melody"] == "live:clean"
    assert p["sounds"]["chords"] == "live:grand"
    assert p["sounds"]["bass"] == "live:bass"
    assert engine.make_plan("R&B with 808s")["sounds"]["bass"] == "synth:808"
    events = drums.session_dynamics([(0., "hat", 83), (0., "openhat", 84), (2., "hat", 64)], "pop", .4)
    assert events == [(0., "openhat", 84), (2., "hat", 64)]
    assert session.PALETTES.keys() == drums.STYLES.keys()
    assert session.KITS.keys() == drums.STYLES.keys() | {
        "dryroom", "wideclap", "softroom", "roadhouse", "flashpop", "dustcut", "nightwire",
        "brushroom", "crossstick", "livesticks"}
    assert {sid[5:] for sid, _ in sounds.catalog() if sid.startswith("live:")} == (
        (set(session.INSTRUMENTS) - set(session.BASSES)) | {"pedalsteel", "felt"})


def test_cymbal_transitions_and_kit_fallback(monkeypatch):
    p = engine.make_plan("lofi", length="loop8", bpm=120, seed=13, palette="acoustic")
    sps = 15. / p["bpm"]
    seconds = 16
    with monkeypatch.context() as mp:
        mp.setattr(mixing, "_cached_riser", lambda *args: pytest.fail("Synthetic riser"))
        a = mixing.transition_track(p, engine.sections(p), sps, SR * seconds, SR)
        assert not a[:SR*7].any() and a[SR*7:SR*8].any() and not a[SR*8:].any()
    monkeypatch.setattr(session, "installed", lambda: False)
    assert sounds.portable_sound("kit:boombap", "drums") == "kit:sib"
    assert sounds.portable_sound("live:upright", "bass") == "synth:finger"
    assert sounds.render_notes("live:grand", [(0, 1, 60, 96)], .1, .5, SR).any()
