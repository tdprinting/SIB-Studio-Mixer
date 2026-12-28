"""Beat Maker auditions use intact song scores and never replace a take on cancel."""
from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core import analysis
from sib_studio.core.beatgen import (
    arrangement, compare, engine as E, guitar, performance, producer, singing, sounds,
)


def drafts(idea="full late-night rap beat", length=None):
    return [dict(E.make_plan(idea, length=length, root=7, bpm=136, seed=701+i), take=name)
            for i,name in enumerate(("Hook","Space","Bounce"))]


def test_passage_choice_preserves_a_complete_hook_and_its_other_half():
    takes = drafts()
    assert compare.shared(takes)[:3] == ["Hook", "Hook ending", "Verse"]
    for p in takes:
        start, section = compare.passages(p)["Hook"]
        assert start == arrangement.hook_start(E.sections(p), 8, True)
        assert section[1] == 4
        assert compare.passages(p)["Hook ending"][0] == start+64
    assert compare.shared(drafts(length="loop8")) == ["Loop B", "Loop A"]
    assert compare.shared(drafts(length="loop")) == ["Loop"]
    assert not compare.shared([takes[0], drafts(length="loop")[0]])
    with pytest.raises(ValueError, match="same tempo"):
        compare.render([takes[0], dict(takes[1], bpm=91)], "Hook", 48000)
    with pytest.raises(ValueError, match="Unmute"):
        compare.render(takes,"Hook",48000,mutes=E.PARTS)
    with pytest.raises(ValueError, match="complete bars"):
        E.render_raw(takes[0], 12000, region=(14,section))
    with pytest.raises(InterruptedError):
        producer.shortlist(seed=153, cancel=lambda:True)
    with pytest.raises(InterruptedError):
        compare.render(takes,"Hook",44100,cancel=lambda:True)


def test_excerpt_keeps_fingering_solo_and_harmony_casting_when_joining_regions():
    chord = guitar.Notes()
    chord.extend([(2., 1., 62, 90), (48.25, 5., 67, 81)])
    chord.fingers = {(2., 62): 4, (48.25, 67): 5}
    chord.solos = {0, 2, 3}
    voice = singing.Score()
    voice.extend([(2., 3., 64, 80), (49., 1., 71, 91)])
    voice.roles = {(2.,64):"lead", (49.,71):"high"}
    joined = arrangement.excerpt({"counter":voice, "chords": chord}, [(48,16),(0,16)])
    assert joined["chords"].fingers == {(.25,67):5, (18.,62):4}
    assert joined["chords"].solos == {0,1}
    assert joined["counter"].roles == {(1.,71):"high", (18.,64):"lead"}
    assert chord.solos == {0,2,3}


def test_four_bar_chord_chart_follows_substitutions_and_second_half():
    p = E.make_plan("back porch country instrumental", seed=4324, bpm=96, root=2, scale="major")
    assert compare.chart(p, "Verse") == ("D", "D", "G", "D")
    q = E.make_plan("country instrumental", progression=[0,4,5,3,3,4,0,0],
                    seed=730, root=0, scale="major")
    assert compare.chart(q, "Verse") == ("C", "G", "Am", "F")
    assert compare.chart(q, "Hook ending") == ("F", "G", "C", "C")
    assert compare.chart(dict(q, length="loop8"), "Loop B") == compare.chart(q, "Hook ending")
    assert not compare.chart(dict(q, edited_parts=["chords"]), "Hook")


def test_audition_uses_performed_attacks_instead_of_rewriting_a_short_song(monkeypatch):
    p = E.make_plan("full country instrumental with fiddle and steel-string guitar", seed=3631)
    start, section = compare.passages(p)["Hook ending"]
    score,_ = E.arrange(p)
    played,_,_ = performance.perform(p,"melody",score["melody"])
    first = sum(n[0] < start for n in score["melody"])
    rendered = []
    def capture(sid, notes, sps, length, sr, *args, **kw):
        rendered.extend(notes)
        return np.zeros((int(sr*length),2),"f")
    monkeypatch.setattr(sounds,"render_notes",capture)
    _,ev = E.render_raw(p,24000,parts=["melody"],region=(start,section))
    assert len(rendered) == len(ev["melody"]) > 0
    assert any(isinstance(row[-1],guitar.Touch) for row in rendered)
    # An anticipated bow starts before this window. The sampler crops the
    # attack at frame zero; clamping its onset would restart it late.
    assert rendered == [(t-start, *event) for t,*event in played[first:first+len(rendered)]]
    assert E.arrange(p)[0] == score


def test_real_loop_buffers_are_in_time_matched_and_recallable():
    takes = drafts("hazy trap beat with prism pluck, drift pad and cello", length="loop")
    saved = deepcopy(takes)
    progress = []
    sr = 44100
    clips = compare.render(takes,"Loop",sr,progress=lambda _,v:progress.append(v))
    assert len(clips) == 3 and takes == saved
    assert progress == sorted(progress) and progress[0] == 0 and progress[-1] > .97
    for clip in clips:
        assert clip.shape == (round(64*15/136*sr),2) and clip.dtype == np.float32
        assert np.isfinite(clip).all() and np.max(abs(clip)) <= .9
        assert max(abs(clip[0]-clip[-1])) < .015
    levels = [analysis.integrated_lufs(x,sr) for x in clips]
    assert max(levels) <= -17.95 and np.ptp(levels) < .08
    assert not np.array_equal(clips[0],clips[1])
    # Level matching changes only playback gain.
    direct = sounds._resample(E.render(takes[0],24000)[1],24000,sr)[:len(clips[0])]
    n = min(len(direct),len(clips[0]))
    gain = np.max(abs(clips[0]))/np.max(abs(direct))
    np.testing.assert_allclose(clips[0][:n], direct[:n]*gain, atol=2e-5, rtol=0.)


@pytest.mark.parametrize("sr", [12000, 44100, 96000])
def test_monitor_preserves_lost_bass_and_phase_cancellation_without_altering_stereo(sr):
    t = np.arange(sr)/sr
    def tone(f, side=1):
        a = np.sin(2*np.pi*f*t+.18)*.38
        return np.column_stack((a, side*a)).astype("f")
    originals = (tone(60), tone(840), tone(300, -1))
    saved = tuple(x.copy() for x in originals)
    assert compare.monitor(originals, sr, "stereo") is originals
    mono = compare.monitor(originals, sr, "mono")
    for x, y in zip(mono, originals):
        np.testing.assert_array_equal(x[:, 0], y.mean(axis=1))
        np.testing.assert_array_equal(x[:, 0], x[:, 1])
    speaker = compare.monitor(originals, sr, "speaker")
    assert np.max(abs(speaker[0])) < .015
    assert np.max(abs(speaker[1])) == pytest.approx(.38, abs=.006)
    assert np.count_nonzero(speaker[2]) == 0
    for x, y, z in zip(originals, speaker, saved):
        assert y.dtype == np.float32 and y.shape == x.shape
        np.testing.assert_array_equal(y[:, 0], y[:, 1])
        # An integer number of cycles in each tenth of the loop. Check
        # the filter at frame zero as well as after the first few beats.
        np.testing.assert_allclose(y[:sr//10], y[-sr//10:], atol=2.e-6)
        np.testing.assert_array_equal(x, z)


def test_speaker_check_keeps_relative_levels_when_a_filtered_peak_needs_headroom():
    click = np.ones((48000, 2), dtype="f")*.86
    click[:24000] *= -1
    a, b = compare.monitor((click, click*.25), 48000, "speaker")
    assert .8899 <= np.max(np.abs(a)) <= .891
    np.testing.assert_allclose(a*.25, b)
    with pytest.raises(ValueError, match="monitor"):
        compare.monitor((click,), 48000, "unknown")


def test_solo_preview_follows_the_current_bar_and_keeps_the_gain_between_bars():
    sr = 12000
    bars = np.zeros((4, 2*sr, 2), "f")
    bars[1, sr:] = [.45, -.25]
    bars[2] = [.15, -.10]
    bus = bars.reshape(-1, 2)
    original = bus.copy()
    first = compare.solo_bar(bus, 120, sr, 0.)
    assert len(first) == sr+round(.045*sr)
    assert not first[0].any() and not first[-1].any()
    for cursor in (2., 3.999, 6.1):
        np.testing.assert_array_equal(compare.solo_bar(bus,120,sr,cursor), first)
    second = compare.solo_bar(bus,120,sr,4.)
    assert len(second) == 2*sr and second[sr,0] == pytest.approx(first[sr,0]/3)
    np.testing.assert_array_equal(bus, original)
    assert compare.solo_bar(None,120,sr) is None
    assert compare.solo_bar(np.zeros_like(bus),120,sr) is None


class _Studio:
    _busy = False

    def __init__(self):
        self.engine = SimpleNamespace(sr=48000, take_audition=None, playing=False, recording=False)
        self.starts = self.stops = 0

    def _audition_preparing(self):
        return False

    def start_take_audition(self, buffers, side):
        from sib_studio.gui.audio_engine import TakeAudition
        self.starts += 1
        self.engine.take_audition = TakeAudition(buffers, self.engine.sr, side)

    def stop_take_audition(self):
        self.stops += 1
        self.engine.take_audition = None


@pytest.fixture
def panel(monkeypatch,tmp_path):
    monkeypatch.setenv("QT_QPA_PLATFORM","offscreen")
    monkeypatch.setenv("APPDATA",str(tmp_path))
    monkeypatch.setenv("LOCALAPPDATA",str(tmp_path))
    monkeypatch.setenv("SIB_SETTINGS_INI",str(tmp_path/"studio.ini"))
    from PySide6.QtWidgets import QApplication
    from sib_studio.gui.beatmaker_panel import BeatMakerPanel
    from sib_studio.gui.state import StudioState
    app = QApplication.instance() or QApplication([])
    widget = BeatMakerPanel(StudioState())
    widget.win = _Studio()
    try:
        yield widget
    finally:
        widget.close()
        widget.deleteLater()
        app.processEvents()


def test_intro_menu_keeps_the_songs_order_and_leaves_handmade_sections_alone(panel, monkeypatch):
    changes = []
    monkeypatch.setattr(panel, "_run_partial_update", lambda label, part, fn, parts: changes.append(fn(panel.plan)))
    p = panel.plan = E.make_plan("after hours instrumental", seed=2363)
    panel._sync_structure(p)
    assert panel.expand_btn.menu() == panel.structure_menu
    assert panel.intro_actions[None].isChecked()
    panel.intro_actions[0].trigger()
    q = panel.plan = changes[-1]
    panel._sync_structure(q)
    assert panel.intro_actions[0].isChecked()
    assert E.sections(q) == E.sections(p)[1:]
    panel.intro_actions[None].trigger()
    assert changes[-1] == p
    panel.plan = E.make_plan("psychedelic trap beat switch", seed=2363)
    panel._sync_structure(panel.plan)
    assert panel.expand_btn.menu() == panel.intro_menu
    panel.intro_actions[2].trigger()
    assert E.sections(changes[-1])[0][:2] == ("Intro", 2)
    panel.plan = dict(p, custom_sections=E.serialize_sections(p))
    panel._sync_structure(panel.plan)
    assert panel.expand_btn.isHidden()
    panel.set_intro(0)
    assert len(changes) == 3


def test_sequencer_hears_the_selected_kit_and_mixer_previews_the_saved_performance(panel,monkeypatch):
    from sib_studio.gui import beatmaker_panel as ui
    audio = []
    monkeypatch.setattr(ui, "sd", object())
    monkeypatch.setattr(ui, "_play_oneshot", lambda y,sr: audio.append(y))
    p = panel.plan = E.make_plan("trap",seed=4380,length="loop",sounds={"drums":"kit:wideclap"})
    panel.sr = 12000
    panel.sequencer.load_events([])
    cell = panel.sequencer.buttons["clap"][5]
    cell.click()
    assert len(audio)==1 and not np.array_equal(audio[-1][:,0],audio[-1][:,1])
    panel.win.engine.recording=True
    cell._set_div(3)
    assert len(audio)==1
    panel.win.engine.recording=False
    panel._playing=True
    cell._set_vel(111)
    assert len(audio)==1
    panel._playing=False
    cell._set_div(2)
    assert len(audio)==2 and len(audio[-1]) > len(audio[0])
    panel._set_combo("drums",p["sounds"]["drums"])
    bus = np.tile([.23, -.12],(30000,1)).astype("f")
    panel._unit_proc_stems={"drums":bus}
    panel.audition_part_sound("drums")
    assert len(audio)==3
    np.testing.assert_array_equal(audio[-1],compare.solo_bar(bus,p["bpm"],panel.sr))
    panel.win.engine.take_audition = object()
    panel.audition_part_sound("drums")
    assert len(audio)==3


def test_replacing_a_reference_keeps_current_drums_bass_and_preview_together(panel, monkeypatch):
    from sib_studio.gui import beatmaker_panel as ui
    messages, clips = [], []
    monkeypatch.setattr(ui, "sd", object())
    monkeypatch.setattr(ui, "_play_oneshot", lambda clip, rate: clips.append(clip))
    monkeypatch.setattr(panel, "_status", messages.append)
    def run(fn, done, *rest):
        done(fn(SimpleNamespace(report=lambda *a: None)))
    monkeypatch.setattr(ui, "run_task", run)
    sr = panel.sr = 12000
    features = {"kit":["kick","808"], "bpm":139.25, "duration":43.6, "root":3, "scale":"minor"}
    samples = {"kick":np.linspace(.35, 0, 390, dtype="f"),
               "808": np.sin(2*np.pi*55*np.arange(sr)/sr).astype("f"), "808_midi":33}
    original = panel.ref = (features, samples, "My kit")
    p = E.make_plan("dark trap", seed=91, reference=features, length="loop",
                    sounds={"bass":"synth:808"})
    saved = deepcopy(p)
    panel.load_plan_dict(p)
    assert panel._take_ref is original and "My kit" in panel.desc.text()
    expected = panel.stems["bass"].copy()
    panel.clear_reference()
    panel.ref = dict(features, duration=55.1), {"kick":-samples["kick"]}, "Next kit"
    panel.sequencer.buttons["kick"][5]._set_vel(106)
    np.testing.assert_allclose(clips[-1][:390,0], samples["kick"]*(106/127.)**1.15*.65, atol=1.e-6)
    for kit in ("kit:trap", "kit:ref"):
        panel._set_combo("drums", kit)
        panel._sound_changed("drums")
        assert panel.plan["sounds"]["drums"] == kit
        assert "My kit" in panel.desc.text() and "Next kit" not in panel.desc.text()
        assert np.array_equal(expected, panel.stems["bass"]) == (kit == "kit:ref")
        fresh = E.render(panel.plan, sr, samples=samples)[1]
        np.testing.assert_allclose(panel.mix, fresh, atol=2.e-5)
    panel.load_plan_dict(p)
    assert "original reference" in messages[-1] and not panel._take_ref
    assert panel.plan["sounds"]["drums"] == "kit:sib" and p == saved
    panel.ref = original
    panel.load_plan_dict(p)
    np.testing.assert_array_equal(panel.stems["bass"], expected)


def test_ref_kit_identity_survives_reroll_and_distinguishes_hits_at_the_same_tempo(panel, monkeypatch):
    from sib_studio.core.beatgen import reference
    sr = 44100
    a = {"kick": np.linspace(.5, 0, 400, dtype="f"), "808": np.zeros(450, dtype="f"), "808_midi": 35}
    b = dict(a, kick=-a["kick"])
    features = {"bpm": 120., "offset": .05, "kit_id": reference.kit_id(a, sr)}
    ref = (features, a, "Original")
    other = (dict(features, kit_id=reference.kit_id(b, sr)), b, "Same groove")
    assert reference.kit_id(dict(reversed(list(a.items()))), sr) == features["kit_id"]
    assert reference.kit_id(dict(a, **{"808_midi": 34}), sr) != features["kit_id"]
    assert reference.kit_id(a, 48000) != features["kit_id"]
    panel.plan = E.make_plan("sparse trap", seed=17, length="loop")
    panel._set_combo("drums", "kit:ref")
    panel._sound_changed("drums")
    assert panel.part_rows["drums"][0].currentData() == panel.plan["sounds"]["drums"]
    panel.ref = ref
    monkeypatch.setattr(panel, "_run_partial_update",
                        lambda label, part, change, parts: setattr(panel, "plan", change(panel.plan)))
    panel._set_combo("drums", "kit:ref")
    panel._sound_changed("drums")
    assert panel.plan["kit_source"] == {"kit_id": features["kit_id"]}
    p = E.reroll(panel.plan, "bass")
    p["kit_source"]["samples"] = a
    restored = E.deserialize_plan(E.serializable_plan(p))
    assert "samples" not in restored["kit_source"] and "samples" in p["kit_source"]
    assert panel._matches_reference(restored, ref) and not panel._matches_reference(restored, other)


def test_switching_cached_and_uncached_takes_keeps_reference_samples(panel, monkeypatch):
    from sib_studio.gui import beatmaker_panel as ui
    calls = []
    sr = panel.sr = 12000
    hits = {"kick": np.linspace(.4, 0., 220, dtype="f")}
    original = panel.ref = ({"kit": ["kick"], "duration": 42., "bpm": 130.}, hits, "Original")
    plans = [dict(E.make_plan("trap", seed=101+i, length="loop", reference=original[0]), take=str(i))
             for i in range(3)]
    monkeypatch.setattr(ui, "sd", None)
    monkeypatch.setattr(panel.brain,"remember_song",lambda *a: None)
    monkeypatch.setattr(ui, "run_task", lambda fn, done, *rest: done(fn(SimpleNamespace(report=lambda *a: None))))
    play = E.render_raw
    def track(p, rate, report, samples, *args):
        calls.append(p["seed"])
        assert samples is hits and rate == sr
        return play(p, rate, report, samples, *args)
    monkeypatch.setattr(E, "render_raw", track)
    panel._generate(selection=(plans, 0))
    cached = panel.mix
    assert panel._take_ref is original
    panel.clear_reference()
    panel.select_take(1)
    panel.ref = (dict(original[0], duration=37.), {"kick": -hits["kick"]}, "Next beat")
    panel.select_take(2)
    panel.select_take(0)
    assert calls == [101,102,103]
    assert panel.mix is cached and panel._take_ref is original
    assert "Original" in panel.desc.text() and "Next beat" not in panel.desc.text()


def test_switch_in_time_cache_sections_stop_and_cancel(panel,monkeypatch):
    from sib_studio.gui import beat_comparison as ui
    jobs=[]
    def launch(fn,done,*callbacks):
        task=SimpleNamespace(cancelled=False)
        jobs.append((task,done))
        return task
    monkeypatch.setattr(ui,"run_task",launch)
    studio=panel.win
    p=drafts()
    buffers = tuple(np.full((24000,2), .1*(i+1), "f") for i in range(3))
    dialog=ui.BeatComparison(panel,{},set(),None)
    dialog.prepare()
    assert len(jobs)==1 and not dialog.use.isEnabled()
    jobs[0][1]((p,"Hook",buffers))
    assert [w.chords for w in dialog.waves] == [compare.chart(t, "Hook") for t in p]
    for label,take in zip(dialog.labels,p):
        assert sounds.label(take["sounds"]["drums"]) in label.text()
        assert sounds.label(take["sounds"]["bass"]) in label.toolTip()
    playing = studio.engine.take_audition
    playing.write(np.empty((3600,2),"f"))
    dialog.buttons[2].click()
    assert studio.starts == 1 and playing.position==3600 and playing.side==2
    assert dialog.selected == 2 and dialog.use.text()=="Use Bounce"
    dialog.tick()
    assert all(w.position==.15 for w in dialog.waves)
    dialog.passage.setCurrentText("Verse")
    dialog.prepare()
    assert len(jobs)==2 and studio.stops==1 and not dialog.passage.isEnabled()
    assert all(not w.chords for w in dialog.waves)
    jobs[1][1]((p,"Verse",buffers))
    assert [w.chords for w in dialog.waves] == [compare.chart(t, "Verse") for t in p]
    dialog.passage.setCurrentText("Hook")
    dialog.prepare()
    assert len(jobs)==2 and studio.starts==3 and studio.engine.take_audition.side==2
    dialog.toggle()
    assert studio.stops==3 and studio.engine.take_audition is None
    dialog.toggle()
    assert studio.starts==4
    dialog.passage.setCurrentText("Bridge")
    dialog.prepare()
    dialog.reject()
    assert jobs[-1][0].cancelled and not dialog._cache and not panel.takes
    jobs[-1][1]((p,"Bridge",buffers))
    assert studio.starts==4 and studio.engine.take_audition is None
    dialog.deleteLater()


def test_monitor_switches_in_place_and_only_retains_the_current_filtered_version(panel, monkeypatch):
    from sib_studio.gui import beat_comparison as ui
    monkeypatch.setattr(ui, "run_task", lambda *args: SimpleNamespace(cancelled=False))
    dialog = ui.BeatComparison(panel, {}, set(), None)
    plans = drafts()
    clips = tuple(np.tile(np.array([.125, .375], "f"), (3600, 1)) for _ in plans)
    dialog.CACHE_BYTES = sum(clip.nbytes for clip in clips)
    dialog.prepare()
    dialog._ready((plans, "Hook", clips))
    dialog.listen(2)
    studio = panel.win
    playing = studio.engine.take_audition
    out = np.empty((960, 2), "f")
    playing.write(out)
    dialog._next_monitor()
    assert dialog.monitor.currentData() == "mono"
    assert playing.side == 2 and playing.position == 960 and studio.starts == 1
    playing.write(out)
    assert np.all(out[-50:] == .25) and np.all(out[0] != .25)
    dialog._next_monitor()
    playing.write(out)
    assert np.max(np.abs(out[-50:])) < 1.e-6
    dialog._next_monitor()
    assert playing.buffers[0] is clips[0]
    dialog.stop()
    dialog._next_monitor()
    assert studio.engine.take_audition is None
    dialog.passage.setCurrentText("Verse")
    dialog.prepare()
    dialog._ready((plans, "Verse", clips))
    assert list(dialog._cache) == ["Verse"]
    assert dialog._cache["Verse"] is clips and dialog.monitor.currentData() == "mono"
    assert np.all(studio.engine.take_audition.buffers[0] == .25)
    dialog.reject()
    assert dialog._playback is None and not dialog._cache
    dialog.deleteLater()


def test_acceptance_renders_the_selected_plan_only_and_never_ranks_it_again(panel,monkeypatch):
    from sib_studio.gui import beatmaker_panel as ui
    options = drafts()
    work = []
    monkeypatch.setattr(ui,"run_task",lambda job,*a:work.append(job))
    monkeypatch.setattr(panel,"_render_session",lambda p,task,mutes:p["seed"])
    monkeypatch.setattr(producer,"shortlist",lambda **kw:pytest.fail("Discarded the selection"))
    panel._generate(selection=(options,1))
    assert panel._busy_now and not panel.compare_btn.isEnabled()
    _,plan,seed,choices,index = work.pop()(SimpleNamespace(report=lambda *a:None))
    assert index==1 and choices is options and plan is options[1] and seed==plan["seed"]
    panel._busy(False)
    panel.auto_pick.setChecked(False)
    assert panel.compare_btn.isHidden()
    panel.auto_pick.setChecked(True)
    assert not panel.compare_btn.isHidden() and panel.compare_btn.isEnabled()


def test_mixer_recall_is_local_to_the_take_even_after_a_cached_switch(panel, monkeypatch):
    from sib_studio.gui import beatmaker_panel as ui
    monkeypatch.setattr(ui,"sd",None)
    monkeypatch.setattr(panel,"play",lambda *a,**kw: None)
    monkeypatch.setattr(panel.brain,"remember_song",lambda *a: None)
    jobs = []
    def sync(fn, done, *rest):
        jobs.append(fn)
        done(fn(SimpleNamespace(report=lambda *a: None)))
    monkeypatch.setattr(ui,"run_task",sync)
    panel.sr=12000
    plans=[dict(E.make_plan("dark trap", bpm=142, length="loop", seed=23+i),take=str(i)) for i in range(3)]
    panel._generate(selection=(plans,0))
    panel.part_rows["counter"][2].click()
    panel.part_sliders["chords"].setValue(71)
    panel.rhythm_pair.click()
    assert panel.plan["gains"]["chords"] == .71 and panel.part_levels["chords"].text()=="71%"
    assert panel.plan["mixer"] == {"muted":["counter"],"solo":["drums","bass"]}
    saved = E.serializable_plan(panel.plan)
    pair = panel.mix
    panel.select_take(1)
    assert not E.mix_mutes(panel.plan) and not panel._muted_parts()
    assert not panel.rhythm_pair.isChecked() and panel.part_sliders["chords"].value()==100
    count = len(jobs)
    panel.select_take(0)
    assert len(jobs)==count and panel.mix is pair and panel.rhythm_pair.isChecked()
    assert panel._muted_parts() == E.mix_mutes(panel.plan) == {"chords","counter","melody","fx"}
    panel.rhythm_pair.click()
    assert panel._muted_parts()=={"counter"}
    assert not panel.part_rows["counter"][2].isChecked() and not np.array_equal(panel.mix,pair)
    count=len(jobs)
    panel.load_plan_dict(saved)
    assert len(jobs)==count+1 and panel.rhythm_pair.isChecked()
    np.testing.assert_array_equal(panel.mix,pair)
    panel.load_plan_dict(plans[2])
    assert not panel._muted_parts() and not panel.rhythm_pair.isChecked()


def test_backbeat_switch_keeps_played_groove_and_other_mix_buses(panel, monkeypatch):
    from sib_studio.gui import beatmaker_panel as ui
    monkeypatch.setattr(ui, "sd", None)
    monkeypatch.setattr(ui, "run_task", lambda job, done, *rest: done(job(SimpleNamespace(report=lambda *a: None))))
    monkeypatch.setattr(panel, "play", lambda *a, **kw: None)
    panel.sr = 12000
    p = E.make_plan("atmospheric rap with layered snare", seed=227, length="loop")
    panel.load_plan_dict(p)
    assert panel.backbeat_actions["stack"].isChecked()
    assert panel.backbeat_menu.menuAction().isVisible()
    units, original = panel._unit_proc_stems, panel.mix
    panel.backbeat_actions["rim"].trigger()
    assert panel.backbeat_actions["rim"].isChecked() and not panel.backbeat_actions["stack"].isChecked()
    assert not np.array_equal(panel.mix, original)
    assert all(units[k] is panel._unit_proc_stems[k] for k in units if k != "drums")
    np.testing.assert_allclose(panel.mix, E.render(panel.plan, panel.sr)[1], atol=2.e-5)
    panel.backbeat_actions["stack"].trigger()
    np.testing.assert_array_equal(original, panel.mix)
    panel._sync_band(dict(p, edited_parts=["drums"]))
    assert not panel.backbeat_menu.menuAction().isVisible()


def test_guitar_break_menu_uses_the_actual_section_and_restores_the_take(panel, monkeypatch):
    from sib_studio.gui import beatmaker_panel as ui
    monkeypatch.setattr(ui, "sd", None)
    monkeypatch.setattr(ui, "run_task", lambda job, done, *rest: done(job(SimpleNamespace(report=lambda *a: None))))
    calls = []
    monkeypatch.setattr(panel, "play", lambda *a, **kw: calls.append(kw))
    panel.sr = 12000
    p = E.make_plan("a country song with banjo and a pedal steel solo", seed=2378,
                    custom_sections=[["Hook", 2, 1., E.PARTS], ["Bridge", 4, .73, E.PARTS]])
    panel.load_plan_dict(p)
    assert panel.new_solo.isVisible() and not panel.restore_solo.isEnabled()
    calls.clear()
    panel.play_solo.trigger()
    assert calls == [{"start_s": 480./p["bpm"]}]
    first = panel.mix.copy()
    drums = panel._unit_proc_stems["drums"]
    panel.new_solo.trigger()
    assert not np.array_equal(first, panel.mix) and panel.restore_solo.isEnabled()
    assert drums is panel._unit_proc_stems["drums"]
    np.testing.assert_allclose(panel.mix, E.render(panel.plan, panel.sr)[1], atol=2.e-5)
    panel.restore_solo.trigger()
    np.testing.assert_array_equal(panel.mix, first)
    panel.guitar_options["solo"].trigger()
    assert not panel.new_solo.isVisible() and not panel.play_solo.isVisible()


def test_transition_bus_can_be_auditioned_rebalanced_and_reopened_without_touching_instruments(panel, monkeypatch):
    from sib_studio.gui import beatmaker_panel as ui
    heard = []
    monkeypatch.setattr(ui,"sd",None)
    monkeypatch.setattr(panel,"play",lambda *a,**kw: None)
    monkeypatch.setattr(ui,"_play_oneshot",lambda y,sr:heard.append(y))
    monkeypatch.setattr(ui,"run_task",lambda fn,done,*rest:done(fn(SimpleNamespace(report=lambda *a:None))))
    panel.sr=12000
    p=E.make_plan("dark trap instrumental",seed=22,length="auto_song",
                  custom_sections=[["Verse",4,.72,E.PARTS],["Hook",4,1.,E.PARTS]])
    panel.load_plan_dict(p)
    buses, fx = panel._unit_proc_stems, panel._fx_stem
    assert not panel.fx_row.isHidden()
    panel.fx_play.click()
    np.testing.assert_array_equal(heard[0],compare.solo_bar(fx,p["bpm"],panel.sr))
    original = panel.mix
    panel.part_sliders["fx"].setValue(33)
    soft = panel.mix
    panel.fx_on.click()
    assert not np.array_equal(original, soft) and not np.array_equal(soft,panel.mix)
    assert panel._muted_parts() == {"fx"} and panel.plan["gains"]["fx"]==.33
    assert buses is panel._unit_proc_stems and panel._fx_stem is fx
    saved=E.serializable_plan(panel.plan)
    panel.load_plan_dict(p)
    assert panel.fx_on.isChecked() and panel.part_sliders["fx"].value()==100
    panel.load_plan_dict(saved)
    assert not panel.fx_on.isChecked() and panel.part_sliders["fx"].value()==33
    panel.fx_on.click()
    np.testing.assert_array_equal(soft,panel.mix)


def test_recording_actions_print_the_selected_hook_mix_and_insert_once_at_project_rate(panel, monkeypatch, tmp_path):
    import soundfile as sf
    from sib_studio.core.project import Project
    from sib_studio.gui import beatmaker_panel as ui

    monkeypatch.setattr(ui, "sd", None)
    monkeypatch.setattr(panel, "play", lambda *a, **kw: None)
    monkeypatch.setattr(ui, "run_task", lambda fn, done, *args: done(fn(SimpleNamespace(report=lambda *a: None))))
    wav = tmp_path/"Vocal backing.wav"
    monkeypatch.setattr(ui.QFileDialog, "getSaveFileName", lambda *args: (str(wav), "WAV"))
    project = Project(sr=16000, folder=str(tmp_path/"overdub"))
    panel.state.set_project(project)
    panel.sr = 12000
    p = E.make_plan("late night rap beat for my own voice", bpm=139.7, seed=8193,
                    custom_sections=[["Verse", 2, .72, E.PARTS], ["Hook", 4, 1., E.PARTS]])
    panel.load_plan_dict(p)
    short = panel.mix.copy()
    option = panel.songcraft_actions["open_hook"]
    assert option.isVisible() and option.isChecked()
    option.trigger()
    assert not option.isChecked() and not np.array_equal(short, panel.mix)
    option.trigger()
    np.testing.assert_array_equal(panel.mix, short)
    panel.part_sliders["chords"].setValue(61)
    panel.part_rows["melody"][2].click()
    panel.part_sliders["fx"].setValue(57)
    saved = panel.mix.copy()
    buses = panel._unit_proc_stems, panel._fx_stem
    assert E.mix_mutes(panel.plan) == {"melody"}
    assert panel.plan["gains"]["chords"] == .61 and panel.plan["gains"]["fx"] == .57
    monkeypatch.setattr(E, "render_units", lambda *a, **kw: pytest.fail("Use the cached performance"))
    panel.save_recording.trigger()
    assert not project.tracks and not panel._busy_now
    samples, rate = sf.read(wav, dtype="float32")
    assert rate == panel.sr and sf.info(wav).subtype == "PCM_24"
    assert analysis.true_peak_db(samples, rate) <= -6
    np.testing.assert_allclose(samples, E.recording_mix(panel.plan, *buses, rate), atol=1.3e-7)
    assert not np.array_equal(saved, samples)
    panel.add_recording.trigger()
    assert not panel._busy_now and len(project.tracks) == 1
    assert len(project.markers) == 2 and project.markers[1].pos == round(8*60/p["bpm"]*project.sr)
    assert project.bpm == p["bpm"] and project.key_root == p["root"]
    clip, = project.beat_tracks()[0].clips
    take = project.pool.get(clip.file_id)
    np.testing.assert_array_equal(take, E.recording_mix(panel.plan, *buses, rate, output_sr=project.sr))
    assert analysis.true_peak_db(take, project.sr) <= -6
    np.testing.assert_array_equal(saved, panel.mix)
    panel.state.undo.do_undo()
    assert not project.markers and not project.tracks


def test_recording_mix_cannot_follow_a_project_switch_during_render(panel, monkeypatch, tmp_path):
    from sib_studio.core.project import Project
    from sib_studio.gui import beatmaker_panel as ui

    panel.state.set_project(Project(folder=str(tmp_path/"old")))
    panel.plan = E.make_plan("R&B backing beat", seed=17, length="loop")
    panel._unit_proc_stems = {"chords": np.zeros((12000,2), "f")}
    done = []
    monkeypatch.setattr(ui, "run_task", lambda fn, callback, *args: done.append(callback))
    monkeypatch.setattr(panel, "_commit", lambda *args, **kw: pytest.fail("Project changed"))
    panel.add_recording.trigger()
    assert panel._busy_now and len(done) == 1
    panel.state.set_project(Project(folder=str(tmp_path/"new")))
    done[0](panel._unit_proc_stems["chords"])
    assert not panel._busy_now and not panel.state.project.tracks
