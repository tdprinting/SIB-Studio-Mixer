"""Beat Maker, Beat Brain, and the 1.2 helpers (delivery, versions, declip)."""
import os
import sys
import tempfile

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sib_studio.core import analysis, delivery, dsp, versions
from sib_studio.core.beatgen import engine as E, drums as D, reference as R, theory as T
from sib_studio.core.beatgen.brain import BeatBrain
from sib_studio.core.project import Project

SR = 22050
SYNTH = dict(drums="kit:sib", bass="synth:808", chords="synth:pad", melody="synth:pluck")


def test_parse_idea():
    p = E.parse_idea("dark UK drill in F# minor at 142 bpm with strings and bells")
    assert p["style"] == "drill" and p["mood"] == "dark" and p["bpm"] == 142
    assert p["root"] == 6 and p["scale"] == "minor"
    assert "strings" in p["roles"] and "bells" in p["roles"]
    assert E.parse_idea("chill lofi with rhodes")["style"] == "lofi"


def test_plan_is_in_key_and_style():
    plan = E.make_plan("sad trap piano", seed=5, sounds=SYNTH)
    assert plan["style"] == "trap" and plan["mood"] == "sad"
    sc = set(T.scale_notes(plan["root"], plan["scale"]))
    assert all(m % 12 in sc for _, _, m, _ in plan["melody"])
    assert any(v == "snare" and st % 16 == 8 for st, v, _ in plan["drum_events"])     # trap backbeat on 3
    assert len(plan["progression"]) == 4


def test_render_is_finished_and_vocal_ready():
    plan = E.make_plan("hard trap", seed=9, sounds=SYNTH)
    stems, mix = E.render(plan, SR)
    assert set(stems) == set(E.PARTS)
    assert np.isfinite(mix).all()
    lufs = analysis.integrated_lufs(mix, SR)
    assert -13.5 < lufs < -8.0
    assert np.abs(mix).max() <= 10 ** (-1.0 / 20) + 1e-3
    # bass is mono (folded below 120 Hz)
    low = dsp.lowpass(mix, SR, 80, order=4)
    assert np.abs(low[:, 0] - low[:, 1]).mean() < 0.05 * np.abs(low).mean() + 1e-6


def test_reroll_and_midi(tmp_path=None):
    plan = E.make_plan("boom bap", seed=3, sounds=SYNTH)
    new = E.reroll(plan, "melody")
    assert new["drum_events"] == plan["drum_events"] and new["chords"] == plan["chords"]
    d = tempfile.mkdtemp()
    path = E.write_midi(plan, os.path.join(d, "b.mid"))
    data = open(path, "rb").read()
    assert data[:4] == b"MThd" and data.count(b"MTrk") == 1 + len(E.PARTS)


def test_expanded_styles_synths_and_controls(tmp_path, monkeypatch):
    from sib_studio.core import beats as lib
    from sib_studio.core.beatgen import sounds as S

    assert len(D.STYLES) >= 15
    assert E.parse_idea("carti rage supersaw at 150 bpm")["style"] == "rage"
    assert E.parse_idea("polo g melodic trap piano")["style"] == "melodic_trap"
    assert E.parse_idea("fast detroit beat at 190 bpm")["style"] == "detroit"
    assert E.parse_idea("dreamy pluggnb cloud")["style"] == "pluggnb"
    assert E.parse_idea("reggaeton dembow guitar")["style"] == "latin_trap"

    # Every style plans cleanly with an in-scale counter-melody
    for sid in D.STYLES:
        pl = E.make_plan(style=sid, seed=11, sounds=SYNTH)
        sc = set(T.scale_notes(pl["root"], pl["scale"]))
        assert pl["counter"] and all(m % 12 in sc for _, _, m, _ in pl["counter"])

    # New built-in synths produce finite, non-silent audio
    for name in ("piano", "epiano", "bell", "arp", "rage", "choir"):
        y = S.synth_note(name, 60, 0.3, 100, SR)
        assert len(y) > 0 and np.isfinite(y).all() and float(np.abs(y).max()) > 0.05

    # Named progression, chord rhythm, producer sliders, drum grid editing, and song forms
    pl = E.make_plan(style="melodic_trap", length="bridge_switch", progression="pain_melodic",
                     chord_rhythm="broken", swing=0.12, energy=1.15, humanize=0.3,
                     glide=0.6, bass_drive=0.8, part_gains={"drums": 1.1, "counter": 0.9},
                     seed=21, sounds=SYNTH)
    assert pl["progression"] == [0, 5, 2, 6]
    assert pl["chord_rhythm"] == "broken"
    markers = E.section_markers(pl)
    assert len(markers) == len(E.SONG_FORMS["bridge_switch"][1])
    assert markers[0][1] == "Intro" and any("Bridge" in m[1] for m in markers)

    # Interactive 16-step drum grid override re-locks 808 kicks
    grid = D.events_to_grid(pl["drum_events"], bar=0)
    grid["kick"] = [i in (0, 6, 10) for i in range(16)]
    edited = E.apply_drum_grid(pl, grid)
    assert edited["kick_by_bar"][0] == [0, 6, 10]

    # Save generated beat straight into Beat Library
    monkeypatch.setattr(lib, "library_dir", lambda: str(tmp_path))
    pl_loop = E.make_plan(style="rage", length="loop", seed=4, sounds=SYNTH)
    _stems, mix = E.render(pl_loop, SR)
    meta = E.save_plan_to_library(pl_loop, mix, SR, analyse=False)
    assert meta["producer"] == "SIB Beat Maker" and meta["bpm"] == round(pl_loop["bpm"], 1)
    assert os.path.exists(lib.audio_path(meta))


def test_reference_reads_groove():
    # 92 BPM boom bap: kick on 1 and the "and" of 3, snare on 2 and 4, eighth hats
    bpm, bars = 92.0, 8
    sps = 60 / bpm / 4
    n = int(bars * 16 * sps * SR) + SR
    x = np.zeros(n, np.float32)
    k, s, h = D.synth_hit("kick", SR), D.synth_hit("snare", SR), D.synth_hit("hat", SR)
    for b in range(bars):
        for st, hit in [(0, k), (10, k), (4, s), (12, s)] + [(i, h) for i in range(0, 16, 2)]:
            i = int((b * 16 + st) * sps * SR)
            x[i:i + len(hit)] += hit[: n - i] * (0.9 if hit is not h else 0.3)
    feats, samples = R.analyse(np.stack([x, x], 1), SR)
    assert abs(feats["bpm"] - bpm) < 3 or abs(feats["bpm"] - 2 * bpm) < 5
    assert "kick" in samples and "snare" in samples
    g = feats["grids"]
    assert max(g["snare"]) > 0.5


def test_brain_learns_and_steers():
    d = tempfile.mkdtemp()
    b = BeatBrain(os.path.join(d, "brain.json"))
    assert b.confidence("trap") == 0
    plan = E.make_plan("trap", seed=1, sounds=SYNTH)
    for _ in range(4):
        b.rate(plan, True)
    assert b.confidence("trap") > 0.4
    b2 = BeatBrain(os.path.join(d, "brain.json"))          # persisted
    assert b2.data["ratings"] == 4
    assert b2.favourite_sound("melody") == "synth:pluck"
    key = "-".join(str(v) for v in plan["progression"])
    assert b2.progressions(plan["mood"]).get(key, 0) > 0
    b2.forget()
    assert BeatBrain(os.path.join(d, "brain.json")).data["ratings"] == 0


def test_delivery_check():
    t = np.arange(SR * 4) / SR
    loud = np.stack([np.sin(2 * np.pi * 220 * t)] * 2, 1).astype(np.float32) * 0.99
    rep = delivery.check(loud, SR)
    assert any(lvl == "warn" for lvl, _ in rep["lines"])                # true peak too hot
    assert "Spotify" in delivery.format_report(rep)


def test_versions_roundtrip():
    d = tempfile.mkdtemp()
    p = Project("V", folder=d)
    p.add_track("Lead", "vocal", "Lead")
    versions.save_version(p, "one")
    p.add_track("Extra", "vocal", "Ad-lib")
    vs = versions.list_versions(p)
    assert vs and vs[0]["name"] == "one"
    versions.restore(p, vs[0]["path"])
    assert len(p.tracks) == 1


def test_declip_repairs():
    t = np.arange(SR) / SR
    clean = (np.sin(2 * np.pi * 150 * t) * 1.4).astype(np.float32)
    clipped = np.clip(clean, -1, 1)
    fixed = dsp.declip(clipped[:, None], SR, output_db=0.0)[:, 0]
    err_before = np.abs(clipped - clean).mean()
    err_after = np.abs(fixed - clean).mean()
    assert err_after < err_before * 0.5


def test_sf3_unpacks_to_a_plain_sf2(tmp_path):
    """A tiny hand-made .sf3 (one Ogg sample) becomes a valid .sf2 with absolute sample positions."""
    import io, struct
    import numpy as np
    import soundfile as sf
    from sib_studio.core.beatgen import sf_cache

    tone = (np.sin(np.arange(4000) * 0.05) * 12000).astype(np.int16)
    buf = io.BytesIO(); sf.write(buf, tone, 44100, format="OGG", subtype="VORBIS"); ogg = buf.getvalue()

    def chunk(cid, data):
        return cid + struct.pack("<I", len(data)) + data + (b"\0" if len(data) & 1 else b"")
    shdr = (b"tone".ljust(20, b"\0") + struct.pack("<IIIIIBbHH", 0, len(ogg), 100, 3000, 44100, 60, 0, 0, 0x11)
            + b"EOS".ljust(20, b"\0") + bytes(26))
    info = chunk(b"ifil", struct.pack("<HH", 3, 1)) + chunk(b"INAM", b"test\0\0")
    pdta = chunk(b"phdr", bytes(38 * 2)) + chunk(b"shdr", shdr)
    body = (b"sfbk" + chunk(b"LIST", b"INFO" + info) + chunk(b"LIST", b"sdta" + chunk(b"smpl", ogg))
            + chunk(b"LIST", b"pdta" + pdta))
    src = tmp_path / "t.sf3"; src.write_bytes(b"RIFF" + struct.pack("<I", len(body)) + body)

    dst = sf_cache.convert(str(src), str(tmp_path / "t.sf2"))
    d = open(dst, "rb").read()
    assert d[:4] == b"RIFF" and struct.unpack("<I", d[4:8])[0] == len(d) - 8
    assert d[d.index(b"ifil") + 8:d.index(b"ifil") + 12] == struct.pack("<HH", 2, 1)
    i = d.index(b"smpl"); n_bytes = struct.unpack("<I", d[i + 4:i + 8])[0]
    pcm = np.frombuffer(d[i + 8:i + 8 + n_bytes], np.int16)
    j = d.index(b"shdr") + 8
    start, end, ls, le = struct.unpack("<IIII", d[j + 20:j + 36])
    typ = struct.unpack("<H", d[j + 44:j + 46])[0]
    assert (start, ls, le) == (0, 100, 3000) and typ == 0x01      # loops now absolute, "compressed" flag gone
    assert n_bytes == 2 * (end + sf_cache.PAD) and not pcm[end:].any()
    assert abs(end - len(tone)) < 64                                # same length after the Vorbis round trip
    assert np.corrcoef(pcm[:3000].astype(float), tone[:3000].astype(float))[0, 1] > 0.99
