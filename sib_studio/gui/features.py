"""v1.1 studio features wired into the main window: lyrics + teleprompter, ad-libs, take coach,
analyzer, spectral repair, punch-in, reference track, match EQ, send buses, vocal editing tools,
creative edits, beat tools and Adobe Audition session import."""
from __future__ import annotations

import os
import threading
import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QMessageBox, QInputDialog, QFileDialog, QDialog, QVBoxLayout, QPlainTextEdit,
                               QDialogButtonBox, QToolButton, QLineEdit, QApplication)

from ..core import dsp, analysis, lyrics as L, vocal_edit, vocal_throws, adlibs, coach, beats
from ..core import audition_import
from ..core.project import process_range, SEND_NAMES, Clip
from ..core.effects import new_instance
from ..core.audio_io import AUDIO_EXTENSIONS, load_audio
from .lyrics_panel import LyricsPanel
from .dialogs import temporary_dialog
from .rehearsal_panel import RehearsalPanel
from .teleprompter import Teleprompter
from .tool_panels import CoachPanel, AdlibPanel, AnalyzerPanel, SpectralPanel
from .widgets import fmt_time
from .library_panels import BeatPanel, ProjectManager
from .workers import run_task

AUDIO_FILTER = "Audio (" + " ".join(f"*{e}" for e in AUDIO_EXTENSIONS) + ")"


class FeatureMixin:
    # ------------------------------------------------------------------ setup
    def _init_features(self):
        self.tele = None
        self.lyrics = LyricsPanel(self.state)
        self.lyrics.open_teleprompter.connect(self.show_teleprompter)
        self.lyrics.lyrics_changed.connect(self._lyrics_changed)
        self.lyrics.rehearse_selection.connect(self._rehearse_lyrics)
        self.rehearsal = RehearsalPanel(self.state, self, self.lyrics)
        self.adlib_panel = AdlibPanel(self.state)
        self.adlib_panel.create_from_selection.connect(self.adlib_from_selection)
        self.adlib_panel.insert_requested.connect(self.insert_adlib)
        self.beat_panel = BeatPanel(self.state)
        self.beat_panel.use_beat.connect(lambda m, rep: self.use_library_beat(m, rep))
        self.beat_panel.find_free_beats.connect(lambda: getattr(self, "open_beat_sources", lambda *_: None)(0))
        self.beat_panel.open_beat_maker.connect(lambda: self._show_tab(self.beatmaker))
        self.beat_panel.edit_beat_plan.connect(lambda pl: (self._show_tab(self.beatmaker), self.beatmaker.load_plan_dict(pl)))
        self.coach = CoachPanel(self.state, self)
        self.analyzer = AnalyzerPanel(self.state, self.engine)
        self.spectral = SpectralPanel(self.state)
        self.spectral.apply_box.connect(self._apply_spectral)
        self.state.loop_bars_requested.connect(self.loop_bars)
        self.state.edit_send_requested.connect(self._edit_send)

    def _add_feature_tabs(self):
        self.tabs.insertTab(2, self.lyrics, "Lyrics")
        self.tabs.insertTab(0, self.beat_panel, "Beats")
        from .beatmaker_panel import BeatMakerPanel
        self.beatmaker = BeatMakerPanel(self.state, self)
        self.tabs.insertTab(1, self.beatmaker, "Beat Maker")
        self.tabs.insertTab(4, self.adlib_panel, "Ad-libs")
        self.tabs.currentChanged.connect(
            lambda i: self.beat_panel.refresh() if self.tabs.widget(i) is self.beat_panel else None)
        self.tabs.addTab(self.coach, "Take Coach")
        self.tabs.addTab(self.rehearsal, "Rehearsal")
        self.tabs.addTab(self.spectral, "Spectral")
        from .studio_coach_panel import StudioCoachPanel
        self.studio_coach = StudioCoachPanel(self.state, self)
        self.studio_coach.action_requested.connect(self._checklist_action)
        self.tabs.addTab(self.studio_coach, "Studio Coach")
        from .vocal_check_panel import VocalCheckPanel
        self.vocal_check = VocalCheckPanel(self.state, self)
        self.tabs.addTab(self.vocal_check, "Vocal Check")
        self.tabs.addTab(self.analyzer, "Analyzer")
        self.tabs.setUsesScrollButtons(True)   # no-op on the Navigator rail; kept for QTabWidget compatibility

    def _feature_actions(self):
        A = self._act
        self.a_tele = A("Teleprompter", self.show_teleprompter, "Ctrl+L", tip="Big scrolling lyrics for the booth")
        self.a_stamp = A("Tap-sync lyric line", self.stamp_lyric, "T")
        self.a_stamp.setAutoRepeat(False)
        self.a_punch = A("Punch mode", lambda v: None, None, True,
                         "Require a timeline range when recording, with one bar of lead-in")
        from .reference_monitor import ReferenceController
        self.reference = ReferenceController(self)
        self.a_imp_ref = A("Import reference track…", self.import_reference)
        self.a_imp_ses = A("Import Adobe Audition session (.sesx)…", self.import_audition, "Ctrl+Shift+I")
        self.a_beats = A("Beat Library", lambda: self._show_tab(self.beat_panel), "Ctrl+Shift+B",
                         tip="All your beats in one place: preview, filter by key/BPM, drag into the song")
        self.a_projects = A("Project Manager…", self.show_project_manager, "Ctrl+Shift+O",
                            tip="Browse, preview and inspect your songs before opening one")
        self.a_save_ver = A("Save version…", self.save_version, "Ctrl+Alt+S",
                            tip="Snapshot the whole song under a name (e.g. 'before mix') to come back to later")
        self.a_versions = A("Versions…", self.show_versions, None,
                            tip="See, compare and restore saved versions of this song")
        self.a_studio_coach = A("Studio Coach (audit full song)", self.open_studio_coach, "Ctrl+Shift+C",
                                tip="Audit writing, beat pocket, vocals, ad-libs, mix and mastering with one-click fixes")
        self.a_vocal_stack = A("Build studio vocal stack (Lead + Doubles L/R + Ad-libs L/R)", self.setup_vocal_stack_workflow,
                               tip="Set up Lead, Hook, Double L/R and Ad-libs L/R tracks with vocal chains and shared sends")
        self.a_blend_layers = A("Blend doubles && ad-libs around lead", self.blend_layers_workflow,
                                tip="High-pass, pan L/R, level-match and add delay/reverb sends to backing layers around the lead")
        self.a_song_markers = A("Auto-add song section markers", self.auto_section_markers,
                                tip="Place Intro / Verse / Hook / Outro markers on the timeline from lyrics or standard bars")

    def _feature_menus(self, mb):
        # File / Process additions go into the existing menus
        def after(menu, ref, *acts):
            """Insert acts right after ref (or at the end when ref isn't in the menu)."""
            items = menu.actions()
            i = items.index(ref) + 1 if ref in items else len(items)
            nxt = items[i] if i < len(items) else None
            for a in acts:
                menu.insertAction(nxt, a) if nxt is not None else menu.addAction(a)

        for m in mb.actions():
            if m.text() == "&File":
                fm = m.menu()
                # New / Open / Recent / Project Manager | Save / Save As / Save version / Versions |
                # Import beat / vocal / Audition session / Beat Library | Export ... | Audio settings | Exit
                after(fm, self.recent_menu.menuAction(), self.a_projects)
                after(fm, self.a_saveas, self.a_save_ver, self.a_versions)
                after(fm, self.a_imp_voc, self.a_imp_ses, self.a_beats)
            if m.text() == "&Process":
                pm = m.menu()
                pm.addSeparator()
                pm.addAction(self._act("Stutter edit (1/16)", lambda: self._creative("stutter16")))
                pm.addAction(self._act("Stutter edit (1/8)", lambda: self._creative("stutter8")))
                pm.addAction(self._act("Tape stop", lambda: self._creative("tapestop")))
                pm.addAction(self._act("Tape start", lambda: self._creative("tapestart")))
                pm.addAction(self._act("Filter sweep down (muffle in)", lambda: self._creative("sweepdown")))
                pm.addAction(self._act("Filter sweep up (open up)", lambda: self._creative("sweepup")))
                pm.addAction(self._act("Spectral repair… (Spectral tab)", lambda: self._show_tab(self.spectral)))
        # Lyrics menu
        lm = mb.addMenu("&Lyrics")
        lm.addAction(self._act("Open lyrics pad", lambda: self._show_tab(self.lyrics)))
        lm.addAction(self._act("Import lyrics from iPhone or SIB project…", self.lyrics.import_sheet))
        lm.addAction(self._act("Export lyrics for iPhone…", self.lyrics.export_sheet))
        lm.addAction(self.a_tele)
        lm.addAction(self._act("Rehearse selected lyrics", self._rehearse_lyrics))
        lm.addAction(self.a_stamp)
        lm.addAction(self._act("Start lyrics at playhead bar", self.lyrics._start_here))
        lm.addSeparator()
        for n in (4, 8, 16):
            lm.addAction(self._act(f"Loop {n} bars for writing", lambda _=False, n=n: self.loop_bars(n)))
        # Vocal menu
        vm = mb.addMenu("&Vocal")
        vm.addAction(self._act("Build a beat around a vocal…",
                               lambda: (self._show_tab(self.beatmaker), self.beatmaker.open_vocal_beat())))
        vm.addSeparator()
        vm.addAction(self._act("Strip silence (split into phrases)", self.strip_silence))
        vm.addAction(self._act("Align vocal stack…", self.align_to_lead))
        vm.addAction(self._act("Quantize vocal phrases…", lambda: self.quantize()))
        vm.addSeparator()
        vm.addAction(self._act("Rate takes (Take Coach)", lambda: (self._show_tab(self.coach), self.coach.run())))
        vm.addAction(self._act("Compare takes (Take Coach)", lambda: self.open_take_comparison()))
        vm.addAction(self._act("Auto-Comp best phrases across takes", lambda: self.auto_comp_track()))
        vm.addSeparator()
        vm.addAction(self._act("Vocal throws…", self.edit_throws))
        vm.addAction(self._act("Auto-add delay throws on phrase endings", self.auto_phrase_throws))
        vm.addAction(self._act("Delay throw on selection", lambda: self.add_throw("delay")))
        vm.addAction(self._act("Reverb throw on selection", lambda: self.add_throw("reverb")))
        vm.addAction(self._act("Reverse-reverb swell into selection", lambda: self.add_throw("reverse")))
        vm.addAction(self._act("Remove throws in selection", self.clear_throws))
        vm.addSeparator()
        vm.addAction(self._act("Save selection as ad-lib…", self.adlib_from_selection))
        vm.addAction(self._act("Ad-lib library", lambda: self._show_tab(self.adlib_panel)))
        # Mix menu
        xm = mb.addMenu("&Mix")
        xm.addAction(self.a_studio_coach)
        xm.addAction(self.a_analyze)
        xm.addAction(self.a_automatch)
        xm.addSeparator()
        xm.addAction(self.a_vocal_stack)
        xm.addAction(self.a_blend_layers)
        xm.addAction(self.a_song_markers)
        xm.addSeparator()
        xm.addAction(self._act("Mixer", lambda: self.bottom.show()))
        xm.addAction(self._act("Edit Reverb bus effect", lambda: self._edit_send("reverb")))
        xm.addAction(self._act("Edit Delay bus effect", lambda: self._edit_send("delay")))
        xm.addAction(self._act("Send all vocals to Reverb bus (-12 dB)", lambda: self._quick_sends("reverb", -12.0)))
        xm.addAction(self._act("Send ad-libs to Delay bus (-8 dB)", lambda: self._quick_sends("delay", -8.0, "Ad-lib")))
        xm.addSeparator()
        xm.addAction(self.a_imp_ref)
        xm.addMenu(self.reference.menu)
        xm.addAction(self._act("Match selected track's tone to reference…", lambda: self.match_eq(False)))
        xm.addAction(self._act("Match master to reference track", lambda: self.match_eq(True)))
        xm.addSeparator()
        xm.addAction(self._act("Transpose beat…", self.transpose_beat))
        xm.addAction(self._act("Change beat tempo…", self.change_tempo))
        xm.addAction(self._act("Beat drop on selection (cut the beat)", self.beat_drop))
        xm.addAction(self._act("Beat tape stop on selection (DJ brake)", self.beat_tape_stop))
        xm.addAction(self._act("Beat stutter at playhead (4× half-beat)", self.beat_stutter))
        xm.addAction(self._act("Underwater filter sweep on selection (down)", lambda: self.beat_underwater("down")))
        xm.addAction(self._act("Underwater filter sweep on selection (up)", lambda: self.beat_underwater("up")))
        xm.addAction(self._act("Extend / loop selected beat section…", self.beat_extend_loop))
        xm.addAction(self._act("Auto beat drops before Hook markers", self.beat_auto_hook_drops))
        xm.addAction(self._act("Remove vocals from beat (center cancel)", self.add_vocal_remover))
        xm.addSeparator()
        xm.addAction(self._act("Analyzer (spectrum, loudness, masking)", lambda: self._show_tab(self.analyzer)))

    def _feature_transport(self, tb, btn):
        punch = btn("Punch", self.a_punch, "Punch mode: select a timeline range before recording (one-bar lead-in)",
                    key="punch")
        ref = btn("REF", self.reference.action, self.reference.action.toolTip(), key="ref")
        self.reference.bind_button(ref)
        return [punch, ref]
        # the Prompter button now sits next to Auto-Match / Export (MainWindow._build_transport)

    # ------------------------------------------------------------------ lyrics / teleprompter
    def show_teleprompter(self):
        if self.tele is None:
            self.tele = Teleprompter(self.state, self)
            self.tele.key_handler = self._tele_key
        self._lyrics_changed()
        self.tele.show()
        self.tele.raise_()
        self.tele.activateWindow()

    def _tele_key(self, e):
        k = e.key()
        if k in (Qt.Key_Space, Qt.Key_R, Qt.Key_T) and e.isAutoRepeat():
            return True
        if k == Qt.Key_Space:
            self.toggle_play()
            return True
        if k == Qt.Key_R:
            self.toggle_record()
            return True
        if k == Qt.Key_T:
            self.stamp_lyric()
            return True
        return False

    def _lyric_times(self):
        p = self.state.project
        if not p:
            return []
        sh = self.lyrics.sheet()
        key = (p.bpm, p.beat_offset_s, p.sr, p.time_sig)
        if getattr(self, "_lt_sheet", None) is not sh or self._lt_key != key:
            self._lt_sheet = sh
            self._lt_key = key
            self._lt = L.line_times(sh, p)
        return self._lt

    def _lyrics_changed(self):
        if self.tele is not None:
            self.tele.set_lyrics(self._lyric_times(), self.state.project.lyrics.get("font_size"))

    def _rehearse_lyrics(self):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop the transport before rehearsing lyrics.")
            return
        span = self.lyrics.practice_span()
        if span is None:
            self.state.status.emit("Select lyric lines that have cues inside the arrangement.")
            return
        self._show_tab(self.rehearsal)
        self.rehearsal.select_lyric_span(span)
        self.start_rehearsal(span, self.rehearsal.lead.currentIndex(), self.rehearsal.prompter.isChecked())

    def stamp_lyric(self):
        w = QApplication.focusWidget()
        if isinstance(w, (QLineEdit, QPlainTextEdit)) and w is not None:
            if isinstance(w, QLineEdit):
                w.insert("t")
            else:
                w.insertPlainText("t")
            return
        if not self.lyrics.sync_mode:
            self.lyrics.sync_btn.setChecked(True)
        if self.engine.playing and self.engine.pos >= 0 and not self.engine.counting_in:
            cue = self.engine.preview_count_in_until
            if cue is None or self.engine.pos >= cue:
                self.lyrics.stamp(self.engine.pos)
        elif not self.engine.playing:
            self.state.status.emit("Tap-sync: press play, then T at the start of each line")

    def _feature_tick(self):
        e = self.engine
        p = self.state.project
        if not p:
            return
        self.coach.comparison.follow(e.take_audition)
        pos = e.pos if e.playing else self.state.playhead
        if self.rehearsal.active and self.rehearsal.isVisible():
            self.rehearsal.update_position(pos)
        tele_visible = self.tele is not None and self.tele.isVisible()
        lyrics_visible = self.lyrics.isVisible()
        cues = self._lyric_times() if tele_visible or lyrics_visible else []
        if tele_visible:
            if self.tele.times is not cues:
                self.tele.set_lyrics(cues)
            cd = None
            if e.playing and e.counting_in and pos < e.rec_start:
                cd = (e.rec_start - pos) / p.sr
            cue_end = e.preview_count_in_until
            if e.playing and cue_end is not None and pos < cue_end:
                cd = (cue_end - pos) / p.sr
            self.tele.set_position(pos, e.recording, cd, e.active_loop if e.playing else None)
        if lyrics_visible:
            active, _ = L.cue_position(cues, pos)
            self.lyrics.set_active_line(cues[active][2].index if active >= 0 else -1)

    def loop_bars(self, n):
        p = self.state.project
        bar = p.samples_per_beat() * p.time_sig
        s = p.snap(self.state.playhead, 1)
        s = int(round((s - p.beat_offset_s * p.sr) / bar) * bar + p.beat_offset_s * p.sr)
        start = max(0, s)
        self.state.set_loop((start, start + int(n * bar)))
        self.state.status.emit(f"Looping {n} bars - press Space to play while you write")

    # ------------------------------------------------------------------ punch-in
    def _punch_args(self):
        if not self.state.has_range:
            return None
        p = self.state.project
        a, b = self.state.range()
        return a, b, round(p.samples_per_beat() * p.time_sig)

    # ------------------------------------------------------------------ engine track list and sends
    def _balance_playback(self, focus=None, *, record=False):
        """Choose foreground inserts on the UI thread before preparing other lanes."""
        from ..core.realtime import live_budget, split_chain
        p = self.state.project
        if not self._live_mode() or not getattr(self,"balance_fx",True):
            self._prepared_fx = frozenset()
            return
        tracks = [t for t in p.mix_tracks() if t.clips and not t.fx_bypass and p.prefers_live(t)]
        # Compute the same input selection as the engine without resolving
        # devices. A printed monitor still runs when headphone monitoring is off.
        shared = [p.sends[name]["fx"] for name in self._live_send_names()]
        people = (q for q in getattr(self.engine, "people", ()) if q.get("enabled", True))
        selected = getattr(self.engine, "record_people", None)
        toggle = getattr(self, "a_monitor", None)
        monitor = toggle.isChecked() if toggle is not None else getattr(self.engine, "monitor", False)
        for i, person in enumerate(people):
            printing = record and person.get("print_fx") and (
                i == 0 if selected is None else person["id"] in selected)
            if printing or person.get("monitor") or (i == 0 and monitor):
                shared.append(person.get("rack") or [])
        self._prepared_fx = live_budget(((t.id, t.fx[split_chain(t.fx):]) for t in tracks),
                                        focus or self.state.current_track,
                                        {t.id for t in tracks if t.armed}, p.sr, shared=shared)

    def _live_send_names(self):
        if not self._live_mode():
            return set()
        p = self.state.project
        supported = {"reverb", "delay", "gain", "eq", "filter"}
        racks = getattr(self, "_live_racks", {})
        return {name for name in SEND_NAMES
                if all(e["id"] in supported for e in p.sends[name]["fx"] if e.get("enabled", True))
                and (f"__send_{name}__" in racks
                     or any(t.clips and t.send_active(name) for t in p.mix_tracks()))}

    def _stale_sends(self):
        p = self.state.project
        live = self._live_send_names()
        return [] if self.ab_dry else [n for n in SEND_NAMES if n not in live
                                       and p.send_contributors(n) and not p.is_send_fresh(n)]

    def _stale_work(self):
        p = self.state.project
        tracks = [] if self.ab_dry else [t for t in p.mix_tracks() if t.clips and not p.is_render_fresh(t)]
        return tracks, self._stale_sends()

    def _engine_tracks(self, render=True):
        """render=False never renders: changed tracks play their previous render (or the raw take) until
        the live update replaces them."""
        p = self.state.project
        audible = p.audible_tracks()
        out = []
        live = self._live_mode()
        racks = self.__dict__.setdefault("_live_racks", {})
        for t in p.mix_tracks():
            if live and p.prefers_live(t) and t.id not in getattr(self,"_prepared_fx",()):
                ent = self._live_track_entry(t, render)
                if ent is not None:
                    ent["audible"] = t in audible
                    out.append(ent)
                    continue
            racks.pop(t.id, None)
            if self.ab_dry:
                off, data = p.render_track_dry(t)
            else:
                hit = p._render_cache.get(t.id)
                if render or not hit or p.is_render_fresh(t):
                    off, data = p.track_audio(t) if hit else p.render_track_dry(t)
                else:
                    off, data = p.previous_render(t) or p.render_track_dry(t)
            out.append(dict(id=t.id, off=off, data=data, volume_db=t.volume_db, pan=t.pan, audible=t in audible,
                            sends=t.sends, send_automation=t.send_automation))
        if not self.ab_dry:
            live_sends = FeatureMixin._live_send_names(self)
            for st in p.send_strips():
                name = st["send"]
                contributing = bool(p.send_contributors(name))
                hit = p._send_cache.get(name) if contributing else None
                rack = None
                if name in live_sends:
                    from ..core.realtime import LiveRack
                    ent = racks.get(st["id"])
                    if ent is None:
                        rack = LiveRack(p.sr, p.sends[name]["fx"], p.ctx())
                        racks[st["id"]] = (0, rack)
                    else:
                        rack = ent[1]
                        rack.update(p.sends[name]["fx"], p.ctx())
                    if hit and not p.is_send_fresh(name):
                        hit = None
                else:
                    racks.pop(st["id"], None)
                data = hit[1] if hit else np.zeros((0, 2), np.float32)
                out.append(dict(id=st["id"], off=0, data=data, volume_db=st["volume_db"], pan=0.0,
                                audible=(rack is not None or contributing) and not st["mute"],
                                bus_rack=rack))
        return out

    # ------------------------------------------------------------------ real-time effects
    def _live_mode(self):
        """Tracks play through live effect racks (instant knob changes) unless switched off, comparing
        with the dry takes (A/B), or previewing the rendered master."""
        return (getattr(self, "live_fx_on", True) and not self.ab_dry and self.engine.available
                and not (hasattr(self, "a_master_prev") and self.a_master_prev.isChecked()))

    def _live_track_entry(self, t, render):
        """Engine track dict for live playback of t, or None (not live-capable, or its audio isn't ready)."""
        from ..core.realtime import LiveRack, split_chain, excerpt
        p = self.state.project
        if not t.clips:
            return None
        j0 = 0 if t.fx_bypass else split_chain(t.fx)
        li = p.live_input(t, compute=render or j0 == 0)
        if li is None:
            return None
        off, base, j = li
        chain = [] if t.fx_bypass else t.fx[j:]
        racks = self._live_racks
        ent = racks.get(t.id)
        if ent is not None and ent[0] == j:
            rack = ent[1]
            rack.update(chain, p.ctx())
        else:
            rack = LiveRack(p.sr, chain, p.ctx(), mode="track")
            racks[t.id] = (j, rack)
            if rack.needs_analysis:
                automation = {e["uid"]: e["automation"] for e in chain if e.get("automation")}
                # A montage has no single song offset. Use a contiguous excerpt for automated racks.
                ex = base[:20 * p.sr] if automation else excerpt(base, p.sr)
                threading.Thread(target=rack.prime, args=(ex, p.ctx()),
                                 kwargs={"start": off, "automation": automation}, daemon=True).start()
        hit = p._render_cache.get(t.id)
        fallback = (rack.revision, hit[1], hit[2]) if rack and hit is not None and p.is_render_fresh(t) else None
        return dict(id=t.id, off=off, data=base, volume_db=t.volume_db, pan=t.pan, audible=True, rack=rack,
                    auto=t.automation or None, sends=t.sends, send_automation=t.send_automation, fallback=fallback)

    def _live_fx_now(self, tid):
        """An effect setting changed: hand it to the playing rack right away (heard ~0.1 s later). Changes to
        effects that can't run live (rendered first) go through the normal update instead."""
        p = self.state.project
        if not p or not self._live_mode():
            return
        if tid in getattr(self,"_prepared_fx",()) and self.engine.playing and not self.engine.recording:
            self._fx_focus = tid
            if not self._rerender_timer.isActive():
                self._rerender_timer.start()
        ent = getattr(self, "_live_racks", {}).get(tid)
        t = p.track(tid)
        if ent is None or t is None:
            return
        li = p.live_input(t, compute=False)
        if li is not None and li[2] == ent[0]:
            ent[1].update([] if t.fx_bypass else t.fx[li[2]:], p.ctx())

    def _setup_people_recording(self):
        from .people_panel import setup_recording
        return setup_recording(self)

    def _save_people_takes(self, person_takes, punch=False):
        from .people_panel import save_takes
        save_takes(self, person_takes, punch)

    def _send_params_to_engine(self):
        p = self.state.project
        aud = p.audible_tracks()
        for t in p.mix_tracks():
            self.engine.update_track_params(t.id, t.volume_db, t.pan, t in aud, t.sends, t.send_automation)
        live_sends = self._live_send_names()
        for st in p.send_strips():
            on = not st["mute"] and (
                st["send"] in live_sends or bool(p.send_contributors(st["send"])))
            self.engine.update_track_params(st["id"], st["volume_db"], 0.0, on)
        if {f"__send_{name}__" for name in live_sends} != self.engine.live_send_ids():
            if not self._rerender_timer.isActive():
                self._rerender_timer.start()

    # ------------------------------------------------------------------ reference
    def import_reference(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import reference track", "", AUDIO_FILTER)
        if not path:
            return
        p = self.state.project
        name = os.path.splitext(os.path.basename(path))[0]
        self.state.status.emit("Loading reference audio…")

        def job(task):
            audio, _ = load_audio(path, p.sr)
            if not len(audio):
                raise ValueError("The reference file has no audio.")
            return audio

        def done(audio):
            if self.state.project is not p:
                return
            try:
                file_id = p.pool.add_array(audio, name)
            except Exception as exc:
                self._error(f"Couldn’t save the reference audio. {exc}")
                return
            self.state.push_undo("Import reference track")
            t = p.add_track(f"Reference · {name}", "reference", style="Raw (no effects)")
            t.fx = []
            t.mute = True
            t.clips.append(Clip(file_id, 0, len(audio), name=name))
            self.state.tracks_changed.emit()
            self.state.modified([t.id])
            if not self.reference.action.isChecked():
                self.reference.choose(t.id)
            self.state.status.emit(f"Loaded {name} · Press REF to compare sources.")

        run_task(job, done, lambda error: self._error(error) if self.state.project is p else None)

    def match_eq(self, master):
        p = self.state.project
        ref = self.reference.selected_track()
        src_track = None if master else self._cur()
        if not master and (src_track is None or not src_track.clips or src_track.kind == "reference"):
            self.state.status.emit("Select the track you want to match first")
            return
        ref_path = None
        if ref is None:
            ref_path, _ = QFileDialog.getOpenFileName(self, "Reference audio (a vocal acapella or a finished song)", "",
                                                      AUDIO_FILTER)
            if not ref_path:
                return
        self.state.status.emit("Matching tone…")

        def job(task):
            if ref is not None:
                _, target = p.render_track_dry(ref)
            else:
                target, _ = load_audio(ref_path, p.sr)
            if master:
                src = p.mixdown(master=False)
            else:
                _, src = p.track_audio(src_track)
            return dsp.match_eq_curve(src, target, p.sr)

        def done(curve):
            if self.state.project is not p or (src_track is not None and p.track(src_track.id) is not src_track):
                return
            chain = p.master_fx if master else src_track.fx
            self.state.push_undo("Match EQ")
            inst = next((e for e in chain if e["id"] == "match_eq"), None)
            if inst is None:
                inst = new_instance("match_eq")
                if master:
                    chain.insert(0, inst)
                else:
                    idx = next((i for i, e in enumerate(chain) if e["id"] in ("delay", "reverb")), len(chain))
                    chain.insert(idx, inst)
            inst["params"]["curve"] = curve
            inst["params"]["reference"] = ref.name if ref is not None else os.path.basename(ref_path)
            inst["enabled"] = True
            self.state.modified([] if master else [src_track.id])
            if master:
                self.state.track_modified.emit("__master__")
            self.fx.refresh()
            big = sorted(zip(dsp.THIRD_OCTAVE, curve), key=lambda c: -abs(c[1]))[:3]
            self.state.status.emit("Match EQ added (70%). Biggest moves: " +
                                   ", ".join(f"{f:g} Hz {g:+.1f} dB" for f, g in big))

        run_task(job, done, self._error)

    # ------------------------------------------------------------------ send buses
    def _edit_send(self, name):
        self._show_tab(self.fx)
        self.fx.edit_send(name)

    # ------------------------------------------------------------------ versions
    def save_version(self, name=None, auto=False):
        from ..core import versions as VER
        p = self.state.project
        if not isinstance(name, str):      # menu actions pass their checked flag (False) here
            name, ok = QInputDialog.getText(self, "Save version", "Name this version:",
                                            text=f"Version {len(VER.list_versions(p)) + 1}")
            if not ok or not name.strip():
                return None
        try:
            path = VER.save_version(p, name.strip(), auto=auto)
        except (OSError, ValueError, TypeError) as exc:
            if auto:
                raise
            QMessageBox.warning(self, "Save version", f"Could not save the version. {exc}")
            return None
        if not auto:
            self.state.status.emit(f"Saved version '{name.strip()}'. File > Versions… to go back to it.")
        return path

    def show_versions(self):
        from .versions_dialog import VersionsDialog
        with temporary_dialog(VersionsDialog(self)) as dialog:
            dialog.exec()

    def restore_version(self, path):
        from ..core import versions as VER
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop recording or preparation before restoring a version.")
            return
        if self.engine.playing or self.engine.take_audition is not None:
            self.stop()
        p = self.state.project

        def before_restore():
            VER.save_version(p, "Before restore", auto=True)
            self.state.undo.push("Restore version", full_project=True)
            self.state.undo_changed.emit()

        try:
            name = VER.restore(p, path, before_restore=before_restore)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, OverflowError) as exc:
            QMessageBox.warning(self, "Restore version", f"Could not restore the version. {exc}")
            return False
        self.state.selected_clips.clear()
        if not p.track(self.state.current_track or ""):
            self.state.current_track = p.tracks[0].id if p.tracks else None
        self._after_undo(None)
        self.state.project_replaced.emit()
        self.state.status.emit(f"Restored version '{name}'. Ctrl+Z goes back to how it was.")
        return True

    # ------------------------------------------------------------------ song checklist
    def _arm_role(self, *roles):
        p = self.state.project
        t = next((t for t in p.vocal_tracks() if t.role in roles), None)
        if t is None:
            t = p.add_track(f"{roles[0]} Vocal", "vocal", roles[0])
        for x in p.tracks:
            x.armed = x is t
        self.state.set_current_track(t.id)
        self.state.tracks_changed.emit()
        self.state.status.emit(f"'{t.name}' is armed. Press R (or the red button) to record.")

    def _checklist_action(self, action):
        """'Do it' button on the Song checklist / Studio Coach: open the right tool for the step."""
        go = {
            "import_beat": self.import_beat,
            "analyse": lambda: (self._show_tab(self.auto), self.auto.analyze()),
            "lyrics": lambda: self._show_tab(self.lyrics),
            "beatmaker": lambda: self._show_tab(self.beatmaker),
            "rehearsal": lambda: self._show_tab(self.rehearsal),
            "teleprompter": self.show_teleprompter,
            "audio_settings": self.audio_settings,
            "record": lambda: self._arm_role("Lead"),
            "take_coach": lambda: self._show_tab(self.coach),
            "record_double": lambda: self._arm_role("Double", "Harmony"),
            "adlibs": lambda: (self._arm_role("Ad-lib"), self._show_tab(self.adlib_panel)),
            "breaths": lambda: self._show_tab(self.breaths),
            "align": self.align_to_lead,
            "pitch": lambda: self._show_tab(self.pitch),
            "automatch": self._automatch,
            "fx": lambda: self._show_tab(self.fx),
            "studio_coach": self.open_studio_coach,
            "vocal_check": lambda: (self._show_tab(self.vocal_check), self.vocal_check.run()),
            "mixer": lambda: self.bottom.setVisible(True),
            "sends": lambda: (self._quick_sends("reverb", -12.0), self._quick_sends("delay", -8.0, "Ad-lib")),
            "reference": self.import_reference,
            "export": self.export_mix,
        }.get(action)
        if go:
            go()
        self.checklist.poke()

    def open_studio_coach(self):
        self._show_tab(self.studio_coach)
        self.studio_coach.run_audit()

    def setup_vocal_stack_workflow(self):
        from ..core import studio_coach as SC
        p = self.state.project
        if p is None:
            return
        self.state.push_undo("Build studio vocal stack")
        msg = SC.setup_vocal_stack(p)
        self.state.tracks_changed.emit()
        self.state.track_modified.emit("__send__")
        self.state.status.emit(msg)

    def blend_layers_workflow(self):
        from ..core import studio_coach as SC
        p = self.state.project
        if p is None:
            return
        self.state.push_undo("Blend doubles & ad-libs around lead")
        msg = SC.blend_layers_around_lead(p)
        self.state.modified([t.id for t in p.vocal_tracks()])
        self.state.tracks_changed.emit()
        self.state.track_modified.emit("__send__")
        self.state.status.emit(msg)

    def auto_section_markers(self):
        from ..core import studio_coach as SC
        p = self.state.project
        if p is None:
            return
        self.state.push_undo("Add song section markers")
        msg = SC.create_song_markers(p)
        self.state.view_changed.emit()
        self.state.status.emit(msg)

    def _quick_sends(self, name, db, role=None):
        p = self.state.project
        candidates = [t for t in p.vocal_tracks() if role is None or t.role == role]
        tracks = [t for t in candidates if not t.send_automation.get(name)]
        if not tracks:
            message = "These sends are controlled by automation." if candidates else "No matching vocal tracks."
            self.state.status.emit(message)
            return
        self.state.push_undo("Sends")
        for t in tracks:
            t.sends[name] = db
        self.mixer.rebuild()
        self.state.track_modified.emit("__send__")
        detail = f" · {len(candidates) - len(tracks)} use automation" if len(tracks) < len(candidates) else ""
        self.state.status.emit(f"{len(tracks)} track(s) sent to the {name} bus at {db:+.0f} dB{detail}")

    # ------------------------------------------------------------------ vocal editing
    def strip_silence(self):
        t = self._cur()
        if not t or not t.clips:
            return
        db, ok = QInputDialog.getDouble(self, "Strip silence", "Silence is anything quieter than (dBFS):", -42, -80, -10, 1)
        if not ok:
            return
        self.state.push_undo("Strip silence")
        n = vocal_edit.strip_silence(self.state.project, t, db)
        self.state.modified([t.id])
        self.state.status.emit(f"{t.name}: split into {n} phrases (silence removed)")

    def align_to_lead(self):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop the current recording or preparation before aligning vocals.")
            return
        p = self.state.project
        t = self._cur()
        if not t or t.kind != "vocal" or not any(not c.muted and c.length > 0 for c in t.clips):
            self.state.status.emit("Select the vocal track you want to align.")
            return
        guides = [v for v in p.vocal_tracks() if v is not t and any(not c.muted and c.length > 0 for c in v.clips)]
        if not guides:
            self.state.status.emit("Add a second vocal track to use as the timing guide.")
            return
        from .vocal_alignment import VocalAlignmentDialog

        if self.engine.playing or self._was_playing or self.engine.take_audition or self._audition_preparing():
            self.stop()
        guides.sort(key=lambda v: v.role != "Lead")
        selected = {c.id for c in t.clips if c.id in self.state.selected_clips}
        dialog = VocalAlignmentDialog(self, p, t, guides, self.state.range_for_track(t.id), selected)
        self._fx_preview = dialog
        try:
            accepted = dialog.exec()
            plan = dialog.plan
            current = accepted and dialog.still_current()
        finally:
            self._fx_preview = None
            dialog.deleteLater()
        if not accepted or plan is None or not plan.moves:
            return
        if not current:
            self.state.status.emit("The vocal clips changed during review. Open Align vocal stack again.")
            return
        self.state.push_undo("Align vocal stack")
        p.track(t.id).clips = plan.clips
        self.state.modified([t.id])
        self.state.status.emit(f"Applied {len(plan.moves)} timing {'move' if len(plan.moves) == 1 else 'moves'} on {t.name}.")

    def quantize(self, *, track=None, clip=None):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop the current recording or preparation before quantizing vocals.")
            return
        project = self.state.project
        track = track or self._cur()
        if not track or track.kind != "vocal" or not any(not c.muted and c.length > 0 for c in track.clips):
            self.state.status.emit("Select a vocal track with audio to quantize.")
            return
        from .vocal_alignment import PhraseTimingDialog

        if self.engine.playing or self._was_playing or self.engine.take_audition or self._audition_preparing():
            self.stop()
        selected = {clip.id} if clip is not None else {c.id for c in track.clips if c.id in self.state.selected_clips}
        dialog = PhraseTimingDialog(self, project, track, self.state.range_for_track(track.id), selected)
        self._fx_preview = dialog
        try:
            accepted = dialog.exec()
            plan = dialog.plan
            current = accepted and dialog.still_current()
        finally:
            self._fx_preview = None
            dialog.deleteLater()
        if not accepted or plan is None or not plan.moves:
            return
        if not current:
            self.state.status.emit("The vocal clips or tempo grid changed during review. Open Quantize vocal phrases again.")
            return
        self.state.push_undo("Quantize vocal phrases")
        project.track(track.id).clips = plan.clips
        self.state.modified([track.id])
        count = len(plan.moves)
        self.state.status.emit(f"Moved {count} vocal {'phrase' if count == 1 else 'phrases'} on {track.name}.")

    def _use_take(self, tid, cid):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop the current transport task before changing takes.")
            return
        p = self.state.project
        t = p.track(tid)
        c = next((c for c in t.clips if c.id == cid and not c.is_comp), None) if t and t.kind == "vocal" else None
        if c is None:
            return
        if c.muted or t.clips[-1] is not c:
            self.state.push_undo("Use take")
            c.muted = False
            t.clips.remove(c)
            t.clips.append(c)
            self.state.modified([t.id])
        self.state.status.emit(f"{c.name} is now the top take on {t.name}.")

    def open_take_comparison(self, track=None, clip=None, position=None):
        if track is not None:
            self.state.set_current_track(track.id)
        self._show_tab(self.coach)
        panel = self.coach.comparison
        self.coach.tabs.setCurrentWidget(panel)
        panel.refresh(preferred=clip.id if clip else None, position=position)

    def start_take_audition(self, buffers, side):
        if self.engine.recording or self._busy:
            raise RuntimeError("Stop the current transport task before comparing takes.")
        if self.engine.playing or self._was_playing:
            self.stop()
        try:
            self.engine.start_take_audition(buffers, side)
        except Exception:
            self._update_input_meter()
            raise
        self._set_playing(True)

    def stop_take_audition(self):
        self.coach.comparison.playback_ended()
        if self._fx_preview is not None:
            self._fx_preview.playback_ended()
        if self.engine.take_audition is not None:
            self.engine.close()
            self._set_playing(False)
            QTimer.singleShot(200, self._update_input_meter)

    def use_take_for_phrase(self, tid, cid, span):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop the current transport task before changing the comp.")
            return
        p = self.state.project
        track = p.track(tid)
        clip = next((c for c in track.clips if c.id == cid and not c.is_comp), None) if track else None
        if clip is None or track.kind != "vocal":
            self.state.status.emit("Choose a vocal take that covers this phrase.")
            return
        try:
            piece = coach.make_phrase_comp(p, clip, span)
        except (ValueError, OSError, KeyError, RuntimeError) as exc:
            self.state.status.emit(f"Couldn't add the phrase · {exc}")
            return
        a, b = span
        top = next((c for c in reversed(track.clips) if not c.muted and c.start < b and a < c.end), None)
        self.state.push_undo("Comp phrase")
        if top and top.is_comp and (top.start, top.end) == span:
            track.clips.remove(top)
        track.clips.append(piece)
        self.stop_take_audition()
        self.state.selected_clips = {piece.id}
        self.state.modified([track.id])
        self.state.selection_changed.emit()
        self.state.status.emit(f"Comp updated · {clip.name} · {fmt_time(a, p.sr)} to {fmt_time(b, p.sr)}")

    def auto_comp_track(self, track=None):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop recording or preparation before auto-comping takes.")
            return
        p = self.state.project
        track = track or self._cur()
        if track is None or track.kind != "vocal":
            self.state.status.emit("Select a vocal track with 2 or more overlapping takes first.")
            return
        sources = [c for c in track.clips if not c.is_comp and not c.muted and c.length > 0]
        if len(sources) < 2:
            self.state.status.emit("Need at least 2 overlapping takes on this track to auto-comp.")
            return
        res = coach.auto_comp_takes(p, track,
                                    before_apply=lambda: self.state.push_undo("Auto-Comp best phrases"))
        if not res["clips"]:
            self.state.status.emit(res["summary"])
            return
        self.state.modified([track.id])
        self.state.tracks_changed.emit()
        self.state.status.emit(f"{track.name}: {res['summary']} (Ctrl+Z undoes)")

    def auto_phrase_throws(self):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop recording or preparation before adding vocal throws.")
            return
        p = self.state.project
        track = self._cur()
        if track is None or track.kind != "vocal" or not track.clips:
            self.state.status.emit("Select a vocal track with recorded audio first.")
            return
        added = vocal_throws.auto_detect_throws(
            p, track, kind="delay", before_apply=lambda: self.state.push_undo("Auto-add phrase delay throws"))
        if not added:
            self.state.status.emit("No new phrase endings with breathing gaps found for delay throws.")
            return
        self.state.modified([track.id])
        self.state.status.emit(
            f"Added {len(added)} delay throw{'s' if len(added) != 1 else ''} on {track.name} phrase endings."
        )

    def _throw_targets(self):
        return [(t, max(0, a), b) for t, a, b in self._targets() if t.kind == "vocal" and b - max(0, a) >= 2
                and any(not c.muted and min(b, c.end) - max(a, c.start) >= 2 for c in t.clips)]

    def edit_throws(self):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop recording or preparation before editing vocal throws.")
            return
        track = self._cur()
        if track is None or track.kind != "vocal":
            self.state.status.emit("Select the vocal track with the throws you want to edit.")
            return
        from .throw_editor import ThrowEditor

        p = self.state.project
        ranges = {(a, b) for t, a, b in self._throw_targets() if t is track}
        dialog = ThrowEditor(self, track, p.sr, next(iter(ranges)) if len(ranges) == 1 else None)
        try:
            accepted = dialog.exec()
        finally:
            dialog.deleteLater()
        if not accepted or dialog.entries == dialog.original:
            return
        if self.state.project is not p or p.track(track.id) is not track or track.throws != dialog.original:
            self.state.status.emit("The current track changed. Reopen Vocal throws to review it.")
            return
        self.state.push_undo("Edit vocal throws")
        track.throws = dialog.entries
        self.state.modified([track.id])
        self.state.status.emit(f"Updated vocal throws on {track.name}.")

    def add_throw(self, kind):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop recording or preparation before adding a vocal throw.")
            return
        targets = self._throw_targets()
        if not targets:
            self.state.status.emit("Select words or a clip on a vocal lane to add a throw.")
            return
        pending = [(t, a, b) for t, a, b in targets if not any(
            (e["start"], e["end"], e.get("kind", "delay")) == (a, b, kind) for e in t.throws)]
        if not pending:
            self.state.status.emit("This throw is already there. Open Vocal throws to adjust it.")
            return
        self.state.push_undo("Add throw")
        for t, a, b in pending:
            t.throws.append(vocal_throws.new_throw(a, b, kind))
        self.state.modified(list(dict.fromkeys(t.id for t, _, _ in pending)))
        self.state.status.emit(f"Added {vocal_throws.NAMES[kind].lower()}. Open Vocal throws to adjust it.")

    def clear_throws(self):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop recording or preparation before removing vocal throws.")
            return
        matches = {}
        for track, a, b in self._targets():
            if track.kind == "vocal":
                matches.setdefault(track.id, set()).update(i for i, th in enumerate(track.throws)
                                                            if th["start"] < b and th["end"] > a)
        changed = {tid: indices for tid, indices in matches.items() if indices}
        if not changed:
            self.state.status.emit("No vocal throws overlap the selection.")
            return
        self.state.push_undo("Remove throws")
        for tid, indices in changed.items():
            t = self.state.project.track(tid)
            t.throws = [th for i, th in enumerate(t.throws) if i not in indices]
        self.state.modified(list(changed))

    def _creative(self, kind):
        p = self.state.project
        bpm = p.bpm
        fns = {
            "stutter16": lambda a, sr: dsp.stutter(a, sr, bpm, "1/16"),
            "stutter8": lambda a, sr: dsp.stutter(a, sr, bpm, "1/8"),
            "tapestop": lambda a, sr: dsp.tape_stop(a, sr),
            "tapestart": lambda a, sr: dsp.tape_start(a, sr),
            "sweepdown": lambda a, sr: dsp.filter_sweep(a, sr, "lowpass", 18000, 350),
            "sweepup": lambda a, sr: dsp.filter_sweep(a, sr, "lowpass", 350, 18000),
        }
        names = dict(stutter16="Stutter 1/16", stutter8="Stutter 1/8", tapestop="Tape stop", tapestart="Tape start",
                     sweepdown="Filter sweep down", sweepup="Filter sweep up")
        self._process_bg(names[kind], fns[kind])

    def _apply_spectral(self, d):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop recording or preparation before repairing audio.")
            return
        if not self.spectral.current(d):
            self.state.status.emit("The source changed. Press Show spectrum again.")
            return
        p = self.state.project
        t = p.track(d["track"])
        sr = p.sr
        start = max(d["start"], d["start"] + round(d["t0"] * sr))
        end = min(d["end"], d["start"] + round(d["t1"] * sr))
        f0, f1 = max(0., d["f0"]), min(sr / 2, d["f1"])
        gain = float(d["gain_db"])
        if not t or end <= start or f1 <= f0 or not gain:
            return

        # Follow the dry renderer's take order. Fully opaque samples hide lower
        # takes, whereas the middle of a crossfade contains both recordings.
        visible = [(start, end)]
        spans = {}
        targets = []
        for clip in reversed(t.clips):
            if clip.muted or not visible or clip.end <= start or end <= clip.start:
                continue
            inner_left, opaque_left = clip.fade_bounds("fade_in")
            inner_right, opaque_right = clip.fade_bounds("fade_out")
            left, right = clip.start + inner_left, clip.end - inner_right
            parts = [(max(a, left), min(b, right)) for a, b in visible if max(a, left) < min(b, right)]
            if not parts:
                continue
            spans[clip.id] = parts
            targets.append((t, clip))
            left, right = clip.start + opaque_left, clip.end - opaque_right
            if left < right:
                visible = [(lo, hi) for a, b in visible
                           for lo, hi in ((a, min(b, left)), (max(a, right), b)) if lo < hi]
        if not targets:
            self.state.status.emit("The box contains no audible clips.")
            return

        def repair(source, rate, clip):
            output = None
            for a, b in spans[clip.id]:
                first = clip.src_in + a - clip.start
                last = min(len(source), clip.src_in + b - clip.start)
                if first >= last or not np.any(source[first:last]):
                    continue
                # Give the FFT context on both sides. Only publish selected samples.
                lo = max(clip.src_in, first - 2048)
                hi = min(clip.src_in + clip.length, last + 2048)
                audio = dsp.spectral_attenuate(source[lo:hi], rate, first - lo, last - lo, f0, f1, gain)
                changed = audio[first - lo:last - lo]
                if not np.array_equal(changed, source[first:last]):
                    if output is None:
                        output = source.copy()
                    output[first:last] = changed
            return output

        self._process_bg("Spectral repair", repair, clip_edits=targets,
                         still_current=lambda: self.spectral.current(d), on_applied=self.spectral.show_spec)

    # ------------------------------------------------------------------ ad-libs
    def adlib_from_selection(self):
        p = self.state.project
        tg = self._targets()
        if not tg:
            self.state.status.emit("Select the ad-lib first: drag over it on a vocal track (or click its clip)")
            self._show_tab(self.adlib_panel)
            return
        t, a, b = tg[0]
        _, audio = p.render_track_dry(t, a, b)
        self._show_tab(self.adlib_panel)
        self.adlib_panel.save_audio_as_adlib(audio, p.sr)

    def insert_adlib(self, meta, opts):
        p = self.state.project
        cur = self._cur()
        if opts.get("new_track") or cur is None or cur.kind != "vocal":
            cur = next((t for t in p.vocal_tracks() if t.role == "Ad-lib"), None) if not opts.get("new_track") else None
            if cur is None:
                cur = p.add_track("Ad-libs", "vocal", "Ad-lib")
        self.state.push_undo("Insert ad-lib")
        pos, until = self.state.playhead, None
        if (opts.get("every_bars") or opts.get("in_gaps")) and self.state.has_range:
            pos, until = self.state.range()
        alt_pan = bool(opts.get("alternate_pan", False))
        if opts.get("in_gaps"):
            clips = adlibs.insert_in_gaps(
                p, cur, meta,
                start=pos if self.state.has_range else None,
                end=until if self.state.has_range else None,
                snap=opts.get("snap", True),
                alternate_pan=alt_pan,
            )
            if not clips:
                self.state.status.emit("No gaps found between lead vocal phrases — record or select a lead vocal first.")
                return
        else:
            clips = adlibs.insert_into_track(
                p, cur, meta, pos, opts.get("snap", True), opts.get("every_bars", 0), until,
                alternate_pan=alt_pan,
            )
        self.state.tracks_changed.emit()
        self.state.modified([cur.id])
        self.state.set_current_track(cur.id)
        self.adlib_panel.refresh()
        self.state.status.emit(f"Inserted '{meta['name']}' x{len(clips)} on {cur.name}")

    # ------------------------------------------------------------------ beat library / project manager
    def use_library_beat(self, meta, replace=True, track=None):
        """Bring a Beat Library beat into the song (the project keeps its own copy of the audio)."""
        p = self.state.project
        target = None
        if replace:
            if track is not None and track.kind == "beat":
                target = track
            else:
                target = next((t for t in p.beat_tracks() if t.clips), None)
        path = beats.audio_path(meta)
        self._import_beat_file(path, replace_track=target, name=meta["name"])
        beats.mark_used(meta["id"])
        self.beat_panel.refresh()

    def show_project_manager(self):
        with temporary_dialog(ProjectManager(self.state, self)) as d:
            d.open_requested.connect(self.open_project)
            d.exec()

    # ------------------------------------------------------------------ beat tools
    def _beat(self):
        p = self.state.project
        return next((t for t in p.beat_tracks() if t.clips), None)

    def transpose_beat(self):
        b = self._beat()
        if not b:
            return
        st, ok = QInputDialog.getInt(self, "Transpose beat", "Semitones (+ up / - down) to fit your voice:", -1, -6, 6)
        if not ok or st == 0:
            return
        p = self.state.project
        self.state.push_undo("Transpose beat")
        self.state.status.emit("Transposing beat…")

        def job(task):
            vocal_edit.transpose_beat(p, b, st)
            return True

        run_task(job, lambda _: (self.state.modified(), self.auto.sync(), self._update_key_lbl(),
                                 self.state.status.emit(f"Beat moved {st:+d} semitones - key is now "
                                                        f"{analysis.key_name(p.key_root, p.key_scale)}")), self._error)

    def change_tempo(self):
        b = self._beat()
        if not b:
            return
        p = self.state.project
        bpm, ok = QInputDialog.getDouble(self, "Change beat tempo", "New BPM (key stays the same):", p.bpm, 40, 240, 1)
        if not ok or abs(bpm - p.bpm) < 0.01:
            return
        self.state.push_undo("Change tempo")

        def job(task):
            vocal_edit.change_beat_tempo(p, b, bpm)
            return True

        run_task(job, lambda _: (self.state.modified(), self.auto.sync(), self._update_key_lbl(),
                                 self.state.status.emit(f"Beat is now {bpm:.1f} BPM")), self._error)

    def beat_drop(self):
        if not self.state.has_range:
            self.state.status.emit("Select the range where the beat should cut out")
            return
        p = self.state.project
        self.state.push_undo("Beat drop")
        a, b = self.state.range()
        vocal_edit.beat_drop(p, p.beat_tracks(), a, b)
        self.state.modified([t.id for t in p.beat_tracks()])

    def beat_tape_stop(self):
        from ..core import beat_arrange
        if not self.state.has_range:
            self.state.status.emit("Select a 1–2 beat range on the timeline for the DJ tape stop")
            return
        p = self.state.project
        self.state.push_undo("Beat tape stop")
        a, b = self.state.range()
        n = beat_arrange.tape_stop(p, p.beat_tracks(), a, b)
        self.state.modified([t.id for t in p.beat_tracks()])
        self.state.status.emit("Applied DJ tape-stop slowdown to beat selection" if n else "No beat audio in selection")

    def beat_stutter(self):
        from ..core import beat_arrange
        p = self.state.project
        if not p or not p.beat_tracks():
            return
        pos = self.state.range()[0] if self.state.has_range else self.state.playhead
        self.state.push_undo("Beat stutter")
        n = beat_arrange.beat_stutter(p, p.beat_tracks(), pos, beat_frac=0.5, repeats=4, ramp=True)
        self.state.modified([t.id for t in p.beat_tracks()])
        self.state.status.emit("Applied 4× rhythmic stutter on beat" if n else "No beat audio at playhead")

    def beat_underwater(self, direction="down"):
        from ..core import beat_arrange
        if not self.state.has_range:
            self.state.status.emit("Select a range on the timeline for the underwater filter sweep")
            return
        p = self.state.project
        self.state.push_undo(f"Underwater sweep ({direction})")
        a, b = self.state.range()
        n = beat_arrange.underwater_sweep(p, p.beat_tracks(), a, b, direction=direction)
        self.state.modified([t.id for t in p.beat_tracks()])
        self.state.status.emit(f"Applied underwater filter sweep ({direction}) to beat" if n else "No beat audio in selection")

    def beat_extend_loop(self):
        from ..core import beat_arrange
        if not self.state.has_range:
            self.state.status.emit("Select the beat section (e.g. 4 or 8 bars) you want to repeat/extend")
            return
        copies, ok = QInputDialog.getInt(self, "Extend beat section", "Extra repeats to insert:", 1, 1, 8)
        if not ok:
            return
        p = self.state.project
        self.state.push_undo("Extend beat section")
        a, b = self.state.range()
        n = beat_arrange.extend_beat_section(p, p.beat_tracks(), a, b, extra_copies=copies)
        self.state.modified([t.id for t in p.beat_tracks()])
        self.state.status.emit(f"Extended beat section by {copies} repeat(s)" if n else "No beat audio in selection")

    def beat_auto_hook_drops(self):
        from ..core import beat_arrange
        p = self.state.project
        if not p or not p.beat_tracks():
            return
        if not p.markers:
            self.state.status.emit("Add Hook markers first (Tools > Auto-add song section markers)")
            return
        self.state.push_undo("Auto hook beat drops")
        done = beat_arrange.auto_hook_drops(p, p.beat_tracks(), drop_beats=1.0)
        self.state.modified([t.id for t in p.beat_tracks()])
        self.state.status.emit(
            f"Cut {len(done)} vocal-only beat drop(s) right before Hook markers" if done
            else "No Hook / Chorus markers found with room for a drop"
        )

    def add_vocal_remover(self):
        b = self._beat()
        if not b:
            return
        self.state.push_undo("Vocal remover")
        b.fx.insert(0, new_instance("vocal_remover"))
        self.state.modified([b.id])
        self.fx.refresh()
        self.state.status.emit("Vocal Remover added to the beat (works on vocals panned to the centre)")

    # ------------------------------------------------------------------ Audition import
    def import_audition(self, path=None):
        """File > Import Adobe Audition session: same as opening the .sesx with File > Open."""
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Open Adobe Audition session", "",
                                                  "Audition multitrack session (*.sesx)")
        if path:
            self.open_project(path)

    def _open_sesx(self, path):
        """Open an Audition session like a SIB project (called by open_project after the save check).
        The first time, SIB imports it into its own copy; after that it opens that copy, keeping SIB edits.
        Ask which version to use after a session change or an incomplete media import."""
        state = audition_import.session_state(path)
        reimport = False
        if state in ("changed", "incomplete"):
            mb = QMessageBox(self)
            incomplete = state == "incomplete"
            if incomplete:
                mb.setWindowTitle("Some recordings were missing")
                mb.setText(f"SIB could not import all the audio in '{os.path.basename(path)}'.")
                mb.setInformativeText("If you've restored the recordings, retry the import. A successful retry "
                                      "opens the Audition mix and keeps your SIB edits in an '(old …)' folder. "
                                      "If it fails, your SIB copy stays in place.")
            else:
                mb.setWindowTitle("Audition session changed")
                mb.setText(f"'{os.path.basename(path)}' has changed since SIB made its copy.")
                mb.setInformativeText("Bring in the new Audition version? SIB keeps its previous copy "
                                      "in a folder marked '(old …)'.")
            new_b = mb.addButton("Retry import" if incomplete else "Use the Audition version", QMessageBox.AcceptRole)
            keep_b = mb.addButton("Open SIB copy", QMessageBox.RejectRole)
            mb.setDefaultButton(keep_b if incomplete else new_b)
            with temporary_dialog(mb):
                mb.exec()
                reimport = mb.clickedButton() is new_b
        self.stop()
        source = self.state.project
        generation = getattr(self, "_capture_generation", 0)
        self.state.status.emit("Opening Audition session…" if state != "current" or reimport else "Opening…")

        def job(task):
            return audition_import.open_session(path, reimport=reimport, progress=lambda m: task.report(m))

        def done(res):
            proj, report = res
            if (self.state.project is not source or self.engine.recording or self._busy
                    or getattr(self, "_pending_recording", None)
                    or generation != getattr(self, "_capture_generation", 0)):
                self.state.status.emit("The session changed during import. Open the Audition session again when ready.")
                return
            self.state.set_project(proj)
            self._add_recent(path)            # Recent shows the .sesx; it reopens SIB's copy
            if report is None:
                self.state.status.emit(f"Opened '{proj.name}' (SIB's copy of the Audition session)")
                return
            if not audition_import.report_needs_attention(report):
                self.state.status.emit(f"Opened Audition session '{proj.name}': {len(proj.tracks)} tracks. "
                                       "SIB saved its own copy, so your edits here are kept.")
                return
            dlg = QDialog(self)
            dlg.setWindowTitle("Audition import report")
            dlg.resize(720, 520)
            lay = QVBoxLayout(dlg)
            te = QPlainTextEdit("\n".join(report))
            te.setReadOnly(True)
            lay.addWidget(te)
            bb = QDialogButtonBox(QDialogButtonBox.Ok)
            bb.accepted.connect(dlg.accept)
            lay.addWidget(bb)
            with temporary_dialog(dlg):
                dlg.exec()

        run_task(job, done, self._error, lambda m, f: self.state.status.emit(m))
