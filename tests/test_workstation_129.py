"""Cross-platform score, monitor and project exchange contract."""
import json
from zipfile import ZipFile

import numpy as np
import pytest
import soundfile as sf

from mobile import studio
from sib_studio.core import analysis
from sib_studio.core.beatgen import brain, compare, engine as E, workstation as W


@pytest.fixture(autouse=True)
def isolated_worker(tmp_path, monkeypatch):
    monkeypatch.setattr(studio, "TMP", tmp_path)


def through_worker(**payload):
    return json.loads(studio.run(json.dumps(payload)))


def plan(**kwargs):
    opts = dict(idea="dark trap beat with a beat switch, deep 808 and piano",
                seed=445, length="auto_song", environment="off", beat_vocals=False)
    return studio.compose(dict(options={**opts, **kwargs}))[0]


def test_portable_catalog_matches_desktop_and_each_preset_has_working_defaults():
    c = json.loads(json.dumps(W.catalog()))
    assert c["ideas"] == W.IDEAS and len(c["ideas"]) >= 28
    assert len(c["presets"]) == len(E.BEAT_PRESETS) >= 73
    assert set(c["forms"]) == set(E.SONG_FORMS)
    assert set(c["sounds"]) == set(c["melodic"]) | set(c["bassSounds"])
    assert set(c["kits"]) == set(dict(E.S.catalog("drums"))) - {"kit:ref"}
    assert c["melodic"] == dict(E.S.catalog("melodic"))
    assert c["bassSounds"] == dict(E.S.catalog("bass"))
    assert [i for ids in c["instrumentGroups"].values() for i in ids] == list(c["melodic"])
    assert set(c["directions"]) == set(E.production.DIRECTIONS)
    for i,spec in enumerate(c["presets"]):
        opts = {**c["defaults"], **spec, "seed": i}
        for k in ("humanize", "energy", "drive", "glide", "swing"):
            v = opts.pop(k)
            if v >= 0 and not (k == "energy" and v == 100):
                opts["bass_drive" if k == "drive" else k] = v/100
        if not opts["bpm"]:
            opts.pop("bpm")
        p, = studio.compose(dict(options=opts))
        assert p["seed"] == i and not E.voices.active(p)
        assert p["sounds"]["drums"] in c["kits"]
        assert not studio.data_for(p)["substitutions"]
        fields = [f for group in W.settings(p).values() for f in group]
        if p.get("effect"):
            assert dict(next(f for f in fields if f["key"] == "effect")["choices"]) == E.motion.NAMES
        values = {f["key"]: f["value"] for f in fields}
        assert len(values) == len(fields)
        assert W.apply_settings(p, {}) is p
        assert W.apply_settings(p, values)["sounds"] == p["sounds"]


@pytest.mark.parametrize("text", [
    "hazy melodic rap instrumental with deep 808, fast hi-hats and tape chops",
    "late night R&B with a wordless duet and electric bass",
    "modern country radio instrumental with fiddle and steel-string guitar",
])
def test_same_three_performances_even_with_device_history(text, tmp_path):
    options = dict(idea=text, seed=3737, length="auto_song", flow="auto",
                   beat_vocals="duet" in text, environment="off")
    desktop = W.compose(True, **options)
    history = brain.BeatBrain(str(tmp_path/"prior.json"))
    history.remember_song(desktop[0])
    history.rate(desktop[0], False)
    mobile = studio.compose(dict(options=options, takes=True), history)
    assert [p["take"] for p in mobile] == ["Hook", "Space", "Bounce"]
    for p,q in zip(desktop, mobile, strict=True):
        info, = through_worker(action="inspect", plan=E.serializable_plan(q))["takes"]
        assert p["session_seed"] == q["session_seed"] == 3737
        assert p["sounds"] == q["sounds"] and p["effect"] == q["effect"]
        assert E.arrange(p) == E.arrange(E.deserialize_plan(info["plan"]))
        assert set(info["passages"]) == set(compare.passages(p))
        assert info["chords"] == list(E.song_chords(p))
        assert info["written"] == []


def test_controls_park_hidden_settings_and_validate_all_changes_before_editing():
    p = plan()
    def keys(q):
        return {field["key"] for group in W.settings(q).values() for field in group}
    p = W.apply_settings(p, {"hats": "fast", "pitch": "down", "tone": "round", "presence": True})
    assert {"pitch","timing","presence"} <= keys(p)
    parked = W.apply_settings(p, {"hats":"off", "tone":"classic"})
    assert not {"pitch","timing","presence"} & keys(parked)
    for updates in ({"pitch":"up"}, {"tone":"classic","presence":False}, {"timing":"behind"},
                    {"fake":True}, {"hats":1}, {"hook_drop_beats":True}, {"echo":0}):
        with pytest.raises(ValueError):
            W.apply_settings(parked, updates)
    restored = W.apply_settings(parked, {"hats":"triplets","tone":"round"})
    assert E.hi_hats.tuning(restored) == "down" and E.sub_bass.harmonics(restored)
    q = W.apply_settings(restored, {"verses":1})
    assert "span" not in keys(q) and "keys" not in keys(q)
    q = W.apply_settings(q, {"verses":2, "span":4})
    assert E.beat_switch.span(q) == 4
    if E.songcraft.available(q, "hook_harmony"):
        q = W.apply_settings(q, {"open_hook":True})
        assert "hook_harmony" not in keys(q)
        with pytest.raises(ValueError):
            W.apply_settings(q, {"hook_harmony":True})


def test_handwritten_parts_keep_their_notes_when_the_band_changes(tmp_path):
    p = plan()
    grid = studio.data_for(p)["grid"]
    step = grid[0]["kick"][3]
    step["on"] = not step["on"]
    p = studio.edit(p, dict(grid=grid, hooksOnly=True))
    assert W.has_written_part(p, "drums")
    notes = {"melody":[(0.,2.,68,97),(8.,3.,69,99)], "chords":[(0.,12.,60,77),(16.,12.,62,77)]}
    p = studio.edit(p, dict(notes=notes))
    for part in ("drums","chords","melody"):
        assert W.has_written_part(p,part)
        with pytest.raises(ValueError, match="Confirm"):
            studio.edit(p, {"reroll":part})
    with pytest.raises(ValueError, match="Confirm"):
        studio.edit(p, {"chord":[0,4,"auto"]})
    q = studio.edit(p, dict(chord=[0,4,"auto"],replaceWritten=True))
    assert q["melody"] == notes["melody"] and q["chords"][-1] == notes["chords"][-1]
    q = studio.edit(q, dict(gains={"fx":.46,"melody":.74}, muted=["counter"], solos=["bass","melody"]))
    data = E.serializable_plan(q)
    copy = through_worker(action="inspect", plan=data)["takes"][0]
    restored = E.deserialize_plan(copy["plan"])
    assert set(copy["written"]) == {"drums","chords","melody"}
    assert E.mix_mutes(restored) == {"chords","drums","counter","fx"}
    assert restored["gains"]["fx"] == .46 and restored["gains"]["melody"] == .74
    assert E.arrange(restored) == E.arrange(q)
    through_worker(action="midi", plan=data)
    E.write_midi(q, tmp_path/"desktop.mid")
    assert (tmp_path/"desktop.mid").read_bytes() == (tmp_path/"song.mid").read_bytes()


def test_monitor_files_are_the_matched_desktop_clips(tmp_path):
    takes = W.compose(True, seed=209, idea="atmospheric rap with a beat switch",
                      length="auto_song", bpm=150, beat_vocals=False, environment="off")
    choice = compare.shared(takes)[0]
    result = through_worker(action="compare", part=choice, plans=[E.serializable_plan(p) for p in takes])
    rate = result["sr"]
    clips = compare.render(takes, choice, rate)
    assert set(result["matched"]) == set(compare.MONITORS)
    for monitor in result["matched"]:
        for j,clip in enumerate(compare.monitor(clips,rate,monitor)):
            audio,sr = sf.read(tmp_path/f"{monitor}-{j}.wav", always_2d=True, dtype="float32")
            assert sr == rate and len(audio) == round(64*15*sr/150)
            assert audio.shape[1] == (2 if monitor == "stereo" else 1)
            np.testing.assert_allclose(audio,clip[:,:audio.shape[1]],rtol=0,atol=1/32768)


def test_single_hook_preview_stays_compact(tmp_path):
    p = plan(bpm=145)
    result = through_worker(action="render",plan=E.serializable_plan(p),part="Hook")
    wav = sf.info(tmp_path/"output.wav")
    assert result["part"] == "Hook" and wav.samplerate == 24000
    assert wav.subtype == "PCM_16" and wav.frames == round(4*240*wav.samplerate/145)


def test_unavailable_user_sounds_are_only_substituted_during_playback(tmp_path):
    p = plan(length="loop", bpm=152)
    p["sounds"].update(melody="sf:4:52", counter="synth:external", drums="kit:ref")
    data = E.serializable_plan(p)
    info, = through_worker(action="inspect", plan=data)["takes"]
    assert info["substitutions"] == dict(melody="synth:piano", counter="synth:piano", drums="kit:sib")
    assert info["plan"]["sounds"] == p["sounds"]
    through_worker(action="midi", plan=data)
    E.write_midi(p, tmp_path/"original.mid")
    assert (tmp_path/"song.mid").read_bytes() == (tmp_path/"original.mid").read_bytes()


def test_recording_and_stem_pack_keep_original_desktop_choices(tmp_path):
    p = plan(length="loop", bpm=152)
    p["sounds"]["melody"] = "sf:0:52"
    data = E.serializable_plan(p)
    info = through_worker(action="inspect", plan=data)["takes"][0]
    assert info["plan"]["sounds"] == p["sounds"]
    assert info["substitutions"] == {}
    assert through_worker(action="chart",plan=data)["chart"].strip() == E.chord_chart(p).strip()
    result = through_worker(action="recording",plan=data,sr=44100)
    recording = tmp_path/"output.wav"
    y,sr = sf.read(recording,dtype="float32")
    assert result["sr"] == sr == 44100
    assert sf.info(recording).subtype == "PCM_24"
    assert len(y) == round(p["loop_bars"]*240*sr/p["bpm"])
    assert -35 < analysis.true_peak_db(y,sr) <= -6.
    result = through_worker(action="master",plan=data,sr=32000)
    master,sr = sf.read(recording,dtype="float32")
    assert sr == result["sr"] == 32000 and sf.info(recording).subtype == "PCM_24"
    assert len(master) == round(p["loop_bars"]*240*sr/p["bpm"])
    assert -15 < analysis.true_peak_db(master,sr) <= -1.399
    result = through_worker(action="stems",plan=data,sr=24000)
    with ZipFile(tmp_path/"stems.zip") as archive:
        names = archive.namelist()
        saved, = [json.loads(archive.read(n)) for n in names if n.endswith(".sibbeat.json")]
        assert saved["sounds"] == p["sounds"]
        E.write_midi(p,tmp_path/"original.mid")
        assert archive.read(next(n for n in names if n.endswith(".mid"))) == (tmp_path/"original.mid").read_bytes()
        assert "sf:0:52" in archive.read("Stem notes.txt").decode()
        for n in names:
            if n.endswith(".wav"):
                with archive.open(n) as stream:
                    w = sf.info(stream)
                    assert w.samplerate == result["sr"] == 24000 and w.subtype == "PCM_24"
                    assert w.frames == round(p["loop_bars"]*240*w.samplerate/p["bpm"])


def test_explicit_wav_rates_never_silently_drop_and_longer_playback_keeps_more_detail(monkeypatch):
    p = plan(bpm=120)
    p["custom_sections"] = [["Verse",100,.8,E.PARTS]]
    # 200 seconds used to force the phone player down to 16 kHz.
    rates = studio.data_for(p)["exportRates"]
    assert rates["mix"][0] == 32000 and rates["stems"][0] == 24000
    for kind in ("master","recording","stems"):
        with pytest.raises(ValueError,match="Hz or lower"):
            through_worker(action=kind,plan=E.serializable_plan(p),sr=44100)
    monkeypatch.setattr(E,"render_mix",lambda *a,**k: np.ones((4,2),"f")*.2)
    assert studio.render(p,"full",24000) == 24000
    p["custom_sections"] *= 2
    assert studio.render(p,"full",24000) == 16000
    for sr in (0,-1,5000000,True,"24000"):
        with pytest.raises(ValueError,match="sample rate"):
            studio.render(p,"full",sr)


def test_streamed_archive_needs_no_staging_zip(monkeypatch,tmp_path):
    import io
    from mobile import studio
    pieces = []
    monkeypatch.setattr(studio,"archiveChunk",lambda chunk: pieces.append(bytes(chunk)),raising=False)
    monkeypatch.setattr(studio,"_archive_output",lambda:io.BufferedWriter(studio._Transfer(),buffer_size=32768))
    p = plan(idea="R&B with a duet",length="loop",bpm=150,beat_vocals=True)
    through_worker(action="stems",plan=E.serializable_plan(p),sr=16000)
    assert len(pieces)>10 and not (tmp_path/"stems.zip").exists()
    with ZipFile(io.BytesIO(b"".join(pieces))) as archive:
        assert archive.testzip() is None
        assert any(name.startswith("Vocal layers/") for name in archive.namelist())
        assert "VocalSet" in archive.read("Stem notes.txt").decode()
        assert all(sf.info(io.BytesIO(archive.read(f))).subtype == "PCM_24"
                   for f in archive.namelist() if f.endswith(".wav"))
