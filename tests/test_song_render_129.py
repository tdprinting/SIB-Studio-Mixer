"""The long-song workstation can release dry tracks without changing a mix."""
from types import SimpleNamespace
import weakref

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E


@pytest.mark.parametrize("idea", [
    "atmospheric trap beat with tape chops and deep 808",
    "country ballad with steel-string guitar, fiddle and a sung hook",
    "R&B instrumental without drums",
])
def test_one_score_and_one_raw_part_at_a_time_preserves_the_buses(idea, monkeypatch):
    p = E.make_plan(idea, seed=125, length="loop8", bpm=113)
    sr = 12000
    raw, score = E.render_raw(p, sr)
    original = E.process_stems(p, raw, score, sr, 15/p["bpm"], False)
    del raw
    old_play, old_arrange = E._play_score, E.arrange
    refs, calls, updates, scores = [], [], [], []

    def play(plan, rate, report, samples, parts, arranged):
        assert not any(r() is not None for r in refs)
        assert len(parts) == 1 and arranged is scores[0]
        calls.append(parts[0])
        raw, notes = old_play(plan, rate, report, samples, parts, arranged)
        source = raw[parts[0]]
        refs.extend(weakref.ref(a) for a in (source.values() if isinstance(source, dict) else [source]))
        return raw, notes

    def arrange(plan):
        scores.append(old_arrange(plan))
        return scores[-1]

    monkeypatch.setattr(E, "_play_score", play)
    monkeypatch.setattr(E, "arrange", arrange)
    new = E.render_units(p, sr, lambda text, fraction: updates.append(fraction))
    assert calls == E.PARTS and len(scores) == 1
    assert sorted(set(updates)) == updates and .01 < updates[0] < updates[-1] < .92
    assert list(new) == list(original)
    for part in new:
        np.testing.assert_array_equal(original[part], new[part])
    calls.clear()
    # A stale bus at the previous tempo must not be summed into a shorter song.
    cached = dict(new, melody=new["melody"][:-1])
    del cached["bass"]
    resumed = E.render_units(p, sr, reuse=cached, arranged=scores[0])
    assert calls == (["drums"] if "drums" not in new else []) + ["bass", "melody"]
    assert list(resumed) == list(original)
    for part in new:
        np.testing.assert_array_equal(resumed[part], new[part])
        assert (resumed[part] is new[part]) == (part not in calls)


def test_custom_song_to_loop_and_processed_only_export(tmp_path):
    from sib_studio.gui.beatmaker_panel import BeatMakerPanel
    sr = 12000
    worker = SimpleNamespace(sr=sr, ref=None)
    worker._finish_bundle = BeatMakerPanel._finish_bundle.__get__(worker)
    worker._build_session_bundle = BeatMakerPanel._build_session_bundle.__get__(worker)
    session = BeatMakerPanel._render_session.__get__(worker)
    task = SimpleNamespace(report=lambda *a: None)
    loop = E.make_plan("psychedelic trap with a sung hook", length="loop", bpm=142, seed=101)
    p = dict(loop, custom_sections=[["Verse", 2, .65, ["chords", "bass", "drums"]],
                                    ["Hook", 4, 1., E.PARTS]])
    dry, units, fx, mix = session(p, task, {"bass"})
    assert not dry and set(units) == set(E.PARTS)
    files = E.export_stems_pack(p, dry, mix, sr, str(tmp_path), mutes={"bass"}, processed=(units, fx))
    assert E.chord_chart(p) in (tmp_path/"Stem notes.txt").read_text(encoding="utf-8")
    exported = E.load_plan_json(next(tmp_path.glob("*.sibbeat.json")))
    assert E.mix_mutes(exported) == {"bass"} and not E.mix_mutes(p)
    np.testing.assert_allclose(mix, E.render(exported, sr)[1], atol=2.e-5)
    assert any(str(f).endswith(".mid") for f in files)
    assert not any("bass" in str(f).split(" - ")[-1].lower() for f in files if str(f).endswith(".wav"))
    edited = E.shift_part_octave(p, "melody", 1)
    rendered = session(edited, task, set(), previous=dry, parts=["melody"], reuse={"bass":units["bass"]})
    assert rendered[1]["bass"] is units["bass"]
    assert not np.array_equal(rendered[1]["melody"], units["melody"])
    raw, short, _, result = session(loop, task, set(), previous=dry, parts=["melody"])
    assert set(raw) == set(short) == set(E.PARTS)
    np.testing.assert_allclose(result, E.render(loop, sr)[1], atol=2.e-5)
    assert len(result) < len(mix)


def test_solo_mute_and_fx_fader_follow_the_saved_mix_and_stems(tmp_path):
    from sib_studio.core.beatgen import mixing
    sr = 12000
    p = E.make_plan("hazy trap instrumental with tape keys", length="auto_song",
                    seed=131, bpm=141, part_gains={"fx":.41,"chords":.78},
                    custom_sections=[["Verse", 4, .7, E.PARTS], ["Hook", 4, 1., E.PARTS]])
    p["mixer"] = {"muted":["counter"], "solo":[]}
    assert E.mix_mutes(p) == {"counter"} and not E.mix_mutes(p, ())
    sps = 15/p["bpm"]
    raw, ev = E.render_raw(p, sr)
    units = E.process_stems(p,raw,ev,sr,sps,False)
    fx = mixing.transition_track(p,E.sections(p),sps,len(units["bass"]),sr)
    assert np.max(abs(fx)) > .001
    original = fx.copy()
    unity = dict(p, gains=dict(p["gains"], fx=1.))
    mix = E.master_from_processed(p, units, fx, sr, sps)
    ref = E.master_from_processed(unity, units, fx*.41, sr, sps)
    np.testing.assert_array_equal(mix,ref)
    full, stems = E.mixdown(p,raw,ev,sr,sps,return_stems=True)
    np.testing.assert_allclose(full,mix,atol=2.e-6)
    cached = E.aligned_stems(p,units,fx,sr)
    assert "counter" not in stems and "fx" in stems
    for part in stems:
        np.testing.assert_allclose(stems[part],cached[part],atol=2.e-6)
    np.testing.assert_array_equal(original,fx)
    solo = dict(p, mixer={"muted":["bass","counter"],"solo":["drums","bass"]})
    muted = {"fx","chords","melody","counter"}
    assert E.mix_mutes(solo) == muted
    assert set(E.aligned_stems(solo,units,fx,sr)) == {"bass","drums"}
    np.testing.assert_allclose(E.mixdown(solo,raw,ev,sr,sps),
                               E.master_from_processed(p,units,fx,sr,sps,muted), atol=2.e-6)
    rerolled = E.reroll(solo, "chords")
    assert rerolled["mixer"] == solo["mixer"] and rerolled["gains"] == p["gains"]
    E.save_plan_json(solo, tmp_path/"recall.sibbeat.json")
    loaded = E.load_plan_json(tmp_path/"recall.sibbeat.json")
    assert loaded["mixer"] == solo["mixer"]
    assert not E.score_changes(E.arrange(loaded)[0],ev)
    assert E.mix_mutes(dict(loaded,mixer=dict(loaded["mixer"],solo=[]))) == {"bass","counter"}


@pytest.mark.parametrize("idea,solo,muted", [
    ("atmospheric rap with a beat switch", [], ["chords"]),
    ("dark trap beat with 808 and granular pad", ["bass","melody"], []),
    ("after hours with a duet", [], ["counter","drums"]),
    ("country instrumental with fiddle", [], []),
    ("late-night instrumental", [], [*E.PARTS,"fx"]),
])
def test_stereo_print_releases_the_last_bus_and_preserves_the_mix(idea,solo,muted,monkeypatch):
    from sib_studio.core.beatgen import mixing
    sr = 12000
    p = E.make_plan(idea, length="auto_song", seed=232, bpm=137.25,
                    part_gains={"drums":.88,"melody":.74,"fx":.33},
                    custom_sections=[["Intro",1,.5,["chords"]],["Hook",4,1.,E.PARTS]])
    p["mixer"] = dict(muted=muted,solo=solo)
    step = 15./p["bpm"]
    units = E.render_units(p,sr)
    fx = mixing.transition_track(p,E.sections(p),step,len(units["bass"]),sr)
    master = E.master_from_processed(p,units,fx,sr,step)
    recording = E.recording_mix(p,units,fx,sr)
    muted = E.mix_mutes(p)
    baseline = E.aligned_stems(p,units,fx,sr)
    consumed = E.aligned_stems(p,units,fx,sr,consume=True)
    assert not units and set(consumed) == set(baseline)
    for k in baseline:
        np.testing.assert_array_equal(baseline[k],consumed[k])
    rendered = []
    orig = E.process_stems
    def render(*args,**kwargs):
        assert all(ref() is None for k,ref in rendered)
        new = orig(*args,**kwargs)
        rendered.extend((k,weakref.ref(v)) for k,v in new.items())
        return new
    monkeypatch.setattr(E,"process_stems",render)
    for target, tracking in ((master,False),(recording,True)):
        rendered.clear()
        actual = E.render_mix(p,sr,recording=tracking)
        np.testing.assert_array_equal(actual,target)
        assert {k for k,ref in rendered} == set(E.PARTS)-muted
        assert all(ref() is None for k,ref in rendered)
