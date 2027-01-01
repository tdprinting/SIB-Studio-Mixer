"""SIB Studio Mixer main window."""
from __future__ import annotations

import copy
import os
import threading
import time
from contextlib import nullcontext
import numpy as np
from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtGui import QAction, QKeySequence, QIcon, QActionGroup, QPainter
from PySide6.QtWidgets import (QMainWindow, QDockWidget, QToolBar, QLabel, QWidget, QHBoxLayout, QVBoxLayout,
                               QFileDialog, QMessageBox, QInputDialog, QMenu, QComboBox, QApplication,
                               QLineEdit, QAbstractSpinBox, QPlainTextEdit, QTextEdit, QProgressDialog, QToolButton,
                               QSizePolicy, QFrame, QPushButton)

from .. import APP_NAME
from ..core import dsp, analysis, capture, delivery, presets
from ..core import pitch as pitch_mod
from ..core.audio_io import save_audio, AUDIO_EXTENSIONS, portable_basename
from ..core.project import (SEND_NAMES, Project, PROJECT_EXT, default_projects_dir, delete_range, copy_range, paste,
                            split_clip, trim_to_range, process_range, bounce_track, uid)
from ..core.effects import process_chain, new_instance
from ..core import audition
from ..core import paths as P
from . import theme, glass
from .navigation import Navigator, WelcomeCard, CommandPalette
from .workspace import ArrangementHeader, SessionHeader
from .state import StudioState
from .timeline import TimelineArea
from .fx_panel import FXRack
from .panels import AutoMatchPanel, BreathPanel, MixerPanel, MarkersPanel
from .pitch_editor import PitchEditor
from .checklist_panel import SongChecklist, ChecklistBox
from .dialogs import (AudioSettingsDialog, ExportDialog, AuditionDialog, NewProjectDialog,
                      AboutDialog, audio_device_index, settings, temporary_dialog)
from .audio_engine import AudioEngine, list_devices
from .widgets import LevelMeter, fmt_time
from .workers import run_task
from .features import FeatureMixin

AUDIO_FILTER = "Audio (" + " ".join(f"*{e}" for e in AUDIO_EXTENSIONS) + ")"

QUICK_START = """<h3>Quick start</h3>
<ol>
<li><b>File &gt; Import Beat</b> (Ctrl+B). SIB listens to it and finds the key, tempo and tuning.</li>
<li>Arm a vocal track (●), put on headphones and press <b>R</b> to record over the beat
(count-in and metronome in the transport bar). Press <b>Space</b> to stop. Each pass is a new take;
right-click a take &gt; <i>Use this take</i> to comp.</li>
<li>Or import vocals you already recorded: <b>File &gt; Import Vocal</b> (Ctrl+I) or drag files onto the tracks.</li>
<li>Press <b>Ctrl+M</b> (Auto-Match). SIB tunes the vocals to the beat's key, sets EQ, compression, de-essing,
noise and breath control, syncs delay and reverb to the BPM, levels the vocals against the beat and fits the
vocal EQ into the beat's open spots. The beat itself is never changed.</li>
<li>Fine-tune anything in the <b>FX Rack</b>: every setting is there. Use the <b>FX</b> button on a track to A/B.</li>
<li><b>Breaths</b> tab: detect, review and turn down breaths without changing timing.</li>
<li><b>File &gt; Export Mixdown</b> (Ctrl+E) for a loud, clean master, or <b>Export to Adobe Audition</b>.</li>
</ol>"""

SHORTCUTS = """<h3>Keyboard shortcuts</h3><table>
<tr><td>Space</td><td>Play / stop</td></tr><tr><td>R</td><td>Record</td></tr>
<tr><td>Home / End</td><td>Go to start / end</td></tr><tr><td>L</td><td>Loop on/off (Shift-drag ruler to set)</td></tr>
<tr><td>S</td><td>Split at playhead</td></tr><tr><td>M</td><td>Add marker</td></tr>
<tr><td>Del / Shift+Del</td><td>Delete / ripple delete</td></tr><tr><td>Ctrl+X C V</td><td>Cut, copy, paste</td></tr>
<tr><td>Ctrl+D</td><td>Duplicate clip</td></tr><tr><td>Alt+← / →</td><td>Nudge clip 10 ms</td></tr>
<tr><td>Ctrl+Z / Ctrl+Y</td><td>Undo / redo</td></tr><tr><td>= / -</td><td>Zoom in / out</td></tr>
<tr><td>F</td><td>Zoom to fit</td></tr><tr><td>Ctrl+wheel</td><td>Zoom at mouse</td></tr>
<tr><td>Shift+wheel</td><td>Scroll sideways</td></tr><tr><td>Alt while dragging</td><td>Move without snapping</td></tr>
<tr><td>Ctrl+M</td><td>Auto-Match vocals to beat</td></tr>
<tr><td>Ctrl+Shift+C</td><td>Studio Coach (full-song audit)</td></tr>
<tr><td>Ctrl+L</td><td>Teleprompter</td></tr><tr><td>T</td><td>Tap-sync the next lyric line</td></tr>
<tr><td>Ctrl+Shift+I</td><td>Import Adobe Audition session</td></tr><tr><td>Ctrl+T</td><td>New vocal track</td></tr>
</table>"""

TIPS = """<h3>Rap vocal tips</h3><ul>
<li>Record peaks around -18 to -12 dBFS, 4-6 inches from the mic, with a pop filter.</li>
<li>Record 3-4 takes of each section and comp the best lines (takes stack on the same track).</li>
<li>Doubles: record the exact same lines again, set the track role to <i>Double</i>, pan them left/right ~25%.
No time? Track &gt; <i>Make instant double</i>.</li>
<li>Ad-libs: role <i>Ad-lib</i> - quieter, panned wide, more delay and reverb.</li>
<li>Most beats are minor keys; if the tuning sounds off, check the beat's real tuning (A4) in Auto-Match - many beats are not at 440 Hz.</li>
<li>Retune 0-10 ms = hard robotic tune, 15-25 ms = melodic rap, 30-80 ms = natural.</li>
<li>Turn breaths down 8-15 dB instead of deleting them - fully silent gaps sound robotic.</li>
<li>Don't EQ in solo: judge the vocal with the beat playing.</li>
<li>Master around -14 LUFS for streaming or -9 to -11 LUFS for a loud rap master, ceiling -1 dBTP.</li></ul>"""


class MainWindow(FeatureMixin, QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1500, 900)
        self.backdrop = glass.Backdrop()
        self._drift_time = time.monotonic()
        self._want_mica = settings().value("ui/mica", True) in (True, "true", "1", 1)
        self._mica_prepared = glass.prepare_translucency(self, self._want_mica)
        self.state = StudioState()
        self.engine = AudioEngine()
        self._load_audio_settings()
        self.rec_track = None
        self._pending_recording = None
        self._saving_recording = False
        self._capture_generation = 0
        self.play_start = 0
        self._rehearsal = None
        self._fx_preview = None
        self.ab_dry = False
        self.noise_profile = None
        self._was_playing = False
        self._busy = False
        self._prep_task = None
        self._live_cancel = None        # threading.Event of the live effect update in progress
        self._live_gen = 0
        self._last_sesx = None

        self.timeline = TimelineArea(self.state)
        self.timeline.lanes.context_menu_cb = self._clip_menu
        self.timeline.drop_cb = self._dropped
        # the timeline sits on a glass card; the area under the tracks shows the backdrop
        central = QWidget()
        cl = QVBoxLayout(central)
        cl.setContentsMargins(11, 5, 0, 7)
        cl.setSpacing(7)
        self.timeline_card = QFrame()
        self.timeline_card.setObjectName("glassCard")
        tcl = QVBoxLayout(self.timeline_card)
        tcl.setContentsMargins(1, 1, 1, 5)
        tcl.setSpacing(0)
        tcl.addWidget(self.timeline)
        from .stages import StageBar
        self.stagebar = StageBar()
        cl.addWidget(self.stagebar)
        cl.addWidget(self.timeline_card)
        self.setCentralWidget(central)

        self.fx = FXRack(self.state, playback_mode=self._track_fx_mode)
        self.fx.audition_requested.connect(self._audition_insert)
        self.fx.pro_eq_requested.connect(self._edit_pro_eq)
        self.fx.repair_requested.connect(self._review_repairs)
        self.fx.apply_destructive.connect(self._apply_effect_destructive)
        self.auto = AutoMatchPanel(self.state)
        self.breaths = BreathPanel(self.state)
        self.pitch = PitchEditor(self.state)
        self.markers = MarkersPanel(self.state)
        # Inspector tools are grouped by workflow.
        self.tabs = Navigator()
        self.tabs.addTab(self.auto, "Auto-Match")
        self.tabs.addTab(self.fx, "FX Rack")
        self.tabs.addTab(self.breaths, "Breaths")
        self.tabs.addTab(self.pitch, "Pitch / Key")
        self.tabs.addTab(self.markers, "Markers")
        self._init_features()
        self._add_feature_tabs()
        self.right = QDockWidget("Inspector", self)
        self.right.setObjectName("inspector")
        self.right.setTitleBarWidget(QWidget())       # the rail is the header; View menu toggles it
        self.right.setFeatures(QDockWidget.DockWidgetClosable)
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(0, 5, 11, 7)
        hl.setSpacing(7)
        self.checklist = SongChecklist(self.state)
        self.checklist.action_requested.connect(self._checklist_action)
        self.lyrics.lyrics_changed.connect(self.checklist.poke)
        self.state.status.connect(lambda *_: self.checklist.poke())
        hl.addWidget(self.tabs, 1)
        self.checklist_box = ChecklistBox(self.checklist)
        hl.addWidget(self.checklist_box)
        self.right.setWidget(holder)
        self._inspector_min = 378
        self.right.setMinimumWidth(self._inspector_min)
        self.tabs.collapsedChanged.connect(self._inspector_collapsed)
        self.addDockWidget(Qt.RightDockWidgetArea, self.right)
        self.mixer = MixerPanel(self.state)
        self.bottom = QDockWidget("Mixer", self)
        self.bottom.setObjectName("mixer")
        self.bottom.setWidget(self.mixer)
        self.addDockWidget(Qt.BottomDockWidgetArea, self.bottom)
        self.bottom.setVisible(False)

        self._build_actions()
        self._build_menus()
        glass.polish_menus(self.menuBar())
        self.arrangement_header = ArrangementHeader(self)
        tcl.insertWidget(0, self.arrangement_header)
        from .beat_stage import BeatCover, BeatStage
        self.beatmaker.stage = BeatStage(self.beatmaker)
        tcl.addWidget(self.beatmaker.stage, 1)
        self.beat_cover = BeatCover(self.beatmaker, self.timeline)
        self.tabs.currentChanged.connect(self.beat_cover.refresh)
        self.state.tracks_changed.connect(self.beat_cover.refresh)
        self._build_session_header()
        self._build_transport()
        try:  # File > People & headphones, Mix > Real-time effects, the Talk button
            from .people_panel import install_people
            install_people(self)
        except Exception as e:  # pragma: no cover
            print("People setup unavailable:", e)
        self.status_lbl = QLabel("Ready")
        self.sel_lbl = QLabel("")
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        sb.setContentsMargins(8, 0, 8, 2)
        sb.addWidget(self.status_lbl, 1)
        sb.addPermanentWidget(self.sel_lbl)
        self.audio_chip = QLabel("")
        self.audio_chip.setObjectName("chip")
        self.audio_chip.setToolTip("Sample rate and buffer size (File > Studio settings)")
        sb.addPermanentWidget(self.audio_chip)
        from . import levels as LV
        self.level_box = QComboBox()
        self.level_box.setObjectName("levelBox")
        for i, name in enumerate(LV.LEVELS):
            self.level_box.addItem(f"Mode: {name}", i)
            self.level_box.setItemData(i, LV.LEVEL_TIPS[i], Qt.ToolTipRole)
        self.level_box.setToolTip("<div style='max-width:320px'><b>Experience level</b><br>Beginner shows only "
                                  "the controls you need, with similar settings combined into simple knobs. "
                                  "Intermediate adds the main settings and editing tools. Pro shows everything. "
                                  "Your songs and effects don't change when you switch.</div>")
        self.level_box.setCurrentIndex(LV.level())
        self.level_box.activated.connect(lambda i: LV.set_level(i))
        sb.addPermanentWidget(self.level_box)
        LV.notifier.changed.connect(lambda *_: self._apply_level(announce=True))
        cmd = QPushButton(("⌘K" if P.IS_MAC else "Ctrl+K") + "  Commands")
        cmd.setObjectName("chip")
        cmd.setCursor(Qt.PointingHandCursor)
        cmd.setToolTip("Search every command and panel")
        cmd.clicked.connect(self.command_palette)
        sb.addPermanentWidget(cmd)
        self.toast = glass.Toast(self)
        self.welcome = WelcomeCard(self, self.timeline)
        self.timeline.installEventFilter(self)
        self._update_audio_chip()

        self.state.status.connect(self._on_status)
        self.state.track_params.connect(self._on_params)
        self.state.track_modified.connect(self._on_modified)
        self.state.fx_live.connect(self._live_fx_now)
        self.state.fx_live.connect(self.reference.audio_changed)
        self.state.undo_changed.connect(self._update_undo)
        self.state.selection_changed.connect(self._update_sel)
        self.state.seek_requested.connect(self._request_seek)
        self.state.playhead_moved.connect(self._playhead_moved)
        self.state.loop_changed.connect(self._loop_changed)
        self.state.project_replaced.connect(self._project_loaded)
        self.state.tracks_changed.connect(self._update_title)
        self.state.tracks_changed.connect(self.reference.audio_changed)
        self.stagebar.stage_changed.connect(self._apply_stage)
        self.checklist.action_requested.connect(lambda *_: QTimer.singleShot(400, self._suggest_stage))
        self.state.status.connect(lambda *_: self._suggest_timer.start())
        self._suggest_timer = QTimer(self)
        self._suggest_timer.setSingleShot(True)
        self._suggest_timer.setInterval(1500)
        self._suggest_timer.timeout.connect(self._suggest_stage)
        st = settings().value("ui/stage", "write")
        if st == "all":
            self.stagebar.all_btn.setChecked(True)
        else:
            self.stagebar.set_stage(st if st in ("write", "record", "edit", "mix") else "write", animate=False)
        self._apply_level()

        self._rerender_timer = QTimer(self)
        self._rerender_timer.setSingleShot(True)
        self._rerender_timer.setInterval(150)
        self._rerender_timer.timeout.connect(self._rerender_live)
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(33)
        self._tick_timer.timeout.connect(self._tick)
        self._tick_timer.start()
        self._autosave = QTimer(self)
        self._autosave.setInterval(180000)
        self._autosave.timeout.connect(self._do_autosave)
        self._autosave.start()

        st = settings()
        geo = st.value("ui/geometry")
        restored = False
        if geo is not None:
            try:
                restored = bool(self.restoreGeometry(geo))
            except Exception:
                pass
        if not restored:          # first run: fit the default size on small / scaled screens
            scr = QApplication.primaryScreen()
            if scr is not None:
                av = scr.availableGeometry()
                self.resize(min(1500, av.width() - 40), min(900, av.height() - 50))
        want = st.value("ui/inspector_width", 458, int)
        QTimer.singleShot(0, self, lambda: self.resizeDocks([self.right], [min(600, max(want, self._inspector_min))],
                                                       Qt.Horizontal))
        self.state.tracks_changed.connect(self._update_welcome)
        self._new_default()
        self.backdrop_mode = glass.apply_window_effects(self, self._mica_prepared and theme.current_theme() == "glass")
        self.backdrop.translucent = self.backdrop_mode == "mica"
        glass.polish_buttons(self)

    # ================================================================== glass chrome
    def paintEvent(self, e):
        p = QPainter(self)
        self.backdrop.paint(self, p)
        p.end()

    def _on_status(self, msg):
        msg = P.keys(msg)                 # "Ctrl+Z" reads "⌘Z" on a Mac
        self.status_lbl.setText(msg)
        m = msg.strip()
        if not m or m == "Ready" or m.endswith(("…", "...")) or m.startswith(("Rendering", "Loading", "Tap-sync")):
            return
        self.toast.show_message(m)

    def _update_audio_chip(self):
        sr = self.state.project.sr if self.state.project else self.default_sr
        self.audio_chip.setText(f"{sr / 1000:g} kHz  ·  {self.engine.blocksize} buf")
        self._update_audio_diagnostics()

    def _update_audio_diagnostics(self):
        e = self.engine
        count = len(getattr(self,"_prepared_fx",()))
        fallback_ms = 1000 * e.runner.fallback_frames / e.sr
        gaps = sum(b - a for intervals in e.capture_gaps.values() for a, b in intervals)
        self.audio_chip.setToolTip(
            "Project sample rate and device buffer size (File > Studio settings)\n\n"
            f"Tracks prepared to reduce live load: {count}\n"
            f"Playback look-ahead target: {1000 * e.runner.lead / e.sr:.0f} ms\n"
            f"Live effects fallback: {fallback_ms:.1f} ms\n"
            f"Input overruns: {e.input_overflows} · Output underruns: {e.output_underflows}\n"
            f"Stream errors: {e.callback_errors} · Live effect errors: {e.runner.effect_errors}\n"
            f"Monitor errors: {e.monitor_errors} · Capture gaps: {1000 * gaps / e.sr:.1f} ms"
        )

    def _update_welcome(self):
        p = self.state.project
        show = (bool(p) and not p.saved_path and not any(t.clips for t in p.tracks) and not self.welcome.dismissed
                and self.beat_cover.isHidden()
                and settings().value("ui/start_card", True, bool))
        self.timeline.hint_suppressed = show
        self.timeline.empty_hint.setVisible(bool(p) and not any(t.clips for t in p.tracks) and not show)
        if show and self.welcome.isHidden():
            files = settings().value("recent", []) or []
            self.welcome.refresh_recent([files] if isinstance(files, str) else list(files))
            self.welcome.place()
            self.welcome.raise_()
            glass.fade_in(self.welcome, 240, slide=16)
        elif not show and not self.welcome.isHidden():
            glass.fade_out(self.welcome, 160)

    def _set_playing(self, playing, recording=False):
        """Animated transport state: play button, LCD frame colour, and brand waveform pulse."""
        self.play_btn.setIcon(glass.glyph_icon("stop" if playing else "play", "white" if playing else theme.TEXT, 16))
        self.play_btn.setProperty("playing", bool(playing))
        self.lcd.setProperty("mode", "rec" if recording else ("play" if playing else ""))
        if hasattr(self, "session_header") and hasattr(self.session_header, "mark"):
            self.session_header.mark.set_playing(bool(playing or recording))
        if hasattr(self, "beat_cover"):
            self.beat_cover.refresh()
        for w in (self.play_btn, self.lcd):
            w.style().unpolish(w)
            w.style().polish(w)

    def _inspector_collapsed(self, on):
        self.checklist_box.setVisible(not on)
        if on:
            self._inspector_width = self.right.width()
            self.right.setMinimumWidth(Navigator.RAIL_W + 11)
            self.right.setMaximumWidth(Navigator.RAIL_W + 11)
        else:
            self.right.setMaximumWidth(16777215)
            self.right.setMinimumWidth(self._inspector_min)
            self.resizeDocks([self.right], [max(self._inspector_min, getattr(self, "_inspector_width", 0))],
                             Qt.Horizontal)
        if hasattr(self, "a_collapse"):
            self.a_collapse.setChecked(on)

    def command_palette(self):
        if self._typing():
            w = QApplication.focusWidget()
            if isinstance(w, (QPlainTextEdit, QTextEdit)):
                return   # leave Ctrl+K to the text editor
        CommandPalette(self).popup()

    def _toggle_reduce_motion(self, on):
        glass.set_reduced_motion(on)
        self._suggest_stage()
        self.rec_btn._sync(self.engine.recording)
        if hasattr(self, "session_header") and hasattr(self.session_header, "mark"):
            self.session_header.mark._sync_anim()
        self.welcome.cover.sync_animation()
        self.beat_cover.refresh()
        self.state.status.emit("Animations reduced" if on else "Animations on")

    def set_theme(self, name: str):
        """Switch studio theme live and refresh every icon and backdrop."""
        app = QApplication.instance()
        if app is None:
            return
        key = theme.apply(app, name, persist=True)
        glass.clear_icon_cache()
        self.backdrop.invalidate()
        self.backdrop_mode = glass.apply_window_effects(self, self._mica_prepared and key == "glass")
        self.backdrop.translucent = self.backdrop_mode == "mica" and key == "glass"
        for k, act in getattr(self, "theme_actions", {}).items():
            act.setChecked(k == key)
        if hasattr(self, "session_header"):
            self.session_header.refresh_theme()
        if hasattr(self, "tabs") and hasattr(self.tabs, "refresh_theme"):
            self.tabs.refresh_theme()
        # Re-tint transport & toolbar icons
        for act, ic_name in getattr(self, "_icon_actions", []):
            act.setIcon(glass.glyph_icon(ic_name, theme.TEXT, 16))
        if hasattr(self, "rec_btn"):
            self.rec_btn.setIcon(glass.glyph_icon("rec", theme.RED, 14))
        if hasattr(self, "_am_btn"):
            self._am_btn.setIcon(glass.glyph_icon("spark", theme.primary_text(), 16))
        self._set_playing(self.engine.playing, self.engine.recording)
        if hasattr(self, "timeline"):
            from .timeline import TrackHeader
            for hdr in self.timeline.findChildren(TrackHeader):
                hdr._apply_style()
            self.timeline.lanes.invalidate()
            self.timeline.ruler.update()
            self.timeline.update()
        if hasattr(self, "mixer"):
            self.mixer.rebuild()
        if hasattr(self, "fx"):
            self.fx.refresh()
        if hasattr(self, "analyzer") and hasattr(self.analyzer, "spec"):
            self.analyzer.spec.update()
        if hasattr(self, "welcome") and hasattr(self.welcome, "refresh_theme"):
            self.welcome.refresh_theme()
        glass.polish_buttons(self)
        self.update()
        spec = theme.theme_spec(key)
        self.state.status.emit(f"Theme: {spec['name']} — {spec['subtitle']}")

    def _toggle_mica(self, on):
        settings().setValue("ui/mica", bool(on))
        self.state.status.emit("Backdrop change applies the next time SIB starts")

    # ================================================================== setup
    def _load_audio_settings(self):
        s = settings()
        def g(k, d, typ):
            v = s.value(k, d)
            try:
                return typ(v)
            except Exception:
                return d
        ins, outs = list_devices()
        self.engine.configure(blocksize=g("audio/bs", 512, int),
                              in_device=audio_device_index(s, "in", ins),
                              out_device=audio_device_index(s, "out", outs),
                              input_channel=max(0, g("audio/ch", 0, int)),
                              latency_comp_ms=g("audio/lat", 0.0, float))
        self.default_sr = g("audio/sr", 44100, int)
        if self.default_sr not in (44100, 48000, 88200, 96000):
            self.default_sr = 44100
        if self.engine.blocksize not in (64, 128, 256, 512, 1024, 2048):
            self.engine.blocksize = 512

    def _act(self, text, slot, shortcut=None, checkable=False, tip=None):
        a = QAction(text, self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.setCheckable(checkable)
        if tip:
            a.setToolTip(tip)
            a.setStatusTip(tip)
        a.triggered.connect(slot)
        self.addAction(a)
        return a

    def _build_actions(self):
        A = self._act
        self.a_new = A("&New project…", self.new_project, "Ctrl+N")
        self.a_open = A("&Open project…", self.open_project, "Ctrl+O")
        self.a_save = A("&Save", self.save, "Ctrl+S")
        self.a_saveas = A("Save &As…", self.save_as, "Ctrl+Shift+S")
        self.a_imp_beat = A("Import &Beat…", self.import_beat, "Ctrl+B")
        self.a_imp_voc = A("Import &Vocal…", self.import_vocal, "Ctrl+I")
        self.a_export = A("&Export Mixdown…", self.export_mix, "Ctrl+E")
        self.a_audition = A("Export to Adobe &Audition…", self.export_audition, "Ctrl+Shift+A")
        self.a_quit = A("E&xit", self.close, "Ctrl+Q")
        self.a_undo = A("Undo", self.undo, "Ctrl+Z")
        self.a_redo = A("Redo", self.redo, "Ctrl+Y")
        self.a_redo2 = A("Redo", self.redo, "Ctrl+Shift+Z")
        self.a_cut = A("Cut", self.cut, "Ctrl+X")
        self.a_copy = A("Copy", self.copy, "Ctrl+C")
        self.a_paste = A("Paste at playhead", self.paste, "Ctrl+V")
        self.a_del = A("Delete", self.delete, "Delete")
        self.a_ripple = A("Ripple delete (close the gap)", lambda: self.delete(ripple=True), "Shift+Delete")
        self.a_split = A("Split at playhead", self.split, "S")
        self.a_trim = A("Trim to selection", self.trim)
        self.a_dup = A("Duplicate clip", self.duplicate_clip, "Ctrl+D")
        self.a_selall = A("Select all", self.select_all, "Ctrl+A")
        self.a_desel = A("Deselect", self.deselect, "Escape")
        self.a_nudge_l = A("Nudge left", lambda: self.nudge(-10), "Alt+Left")
        self.a_nudge_r = A("Nudge right", lambda: self.nudge(10), "Alt+Right")
        self.a_snap = A("Snap to beat grid", self._snap_toggled, None, True)
        self.a_snap.setChecked(True)
        self.a_play = A("Play / Stop", self.toggle_play, "Space")
        self.a_rec = A("Record", self.toggle_record, "R")
        self.a_record_selection = A("Record selection (punch in)", lambda: self.record_selection(), "Ctrl+Shift+R",
                                    tip="Record the selected range on a vocal lane with one bar of lead-in")
        for action in (self.a_play, self.a_rec, self.a_record_selection):
            action.setAutoRepeat(False)
        self.a_home = A("Go to start", lambda: self._seek(0), "Home")
        self.a_end = A("Go to end", lambda: self._seek(self.state.project.length if self.state.project else 0), "End")
        self.a_loop = A("Loop", self._loop_toggled, "L", True)
        self.a_metro = A("Metronome", lambda v: setattr(self.engine, "metronome", v), None, True)
        self.a_metro_play = A("Metronome during playback too", lambda v: setattr(self.engine, "metronome_rec_only", not v), None, True)
        self.a_monitor = A("Input monitoring (hear yourself)", self._monitor_toggled, None, True)
        self.a_ab = A("A/B: hear dry (no effects)", self._ab_toggled, None, True,
                      "Compare the raw vocals with the processed sound")
        self.a_master_prev = A("Preview master chain", self._master_prev_toggled, None, True,
                               "Hear the master/loudness chain while playing (renders the full mix first)")
        self.a_follow = A("Follow playhead", lambda v: setattr(self.timeline.view, "follow", v), None, True)
        self.a_follow.setChecked(True)
        self.a_marker = A("Add marker", lambda: self.markers.add(), "M")
        self.a_zoom_in = A("Zoom in", lambda: self.timeline.zoom(0.7), "=")
        self.a_zoom_out = A("Zoom out", lambda: self.timeline.zoom(1.4), "-")
        self.a_zoom_fit = A("Zoom to fit", self.timeline.zoom_fit, "F")
        self.a_add_voc = A("Add vocal track", lambda: self.add_track("vocal", "Lead"), "Ctrl+T")
        self.a_add_beat = A("Add beat track", lambda: self.add_track("beat"))
        self.a_del_track = A("Delete track", self.delete_track)
        self.a_dup_track = A("Duplicate track", self.duplicate_track)
        self.a_freeze_track = A("Freeze or unfreeze track inserts", self.freeze_track,
                                tip="Use a prepared render for playback. Clips, inserts, and mixer controls stay editable.")
        self.a_bounce = A("Bounce track (print effects)", self.bounce)
        self.a_double = A("Make instant double", self.instant_double)
        self.a_stereo_stack = A("Make L/R stereo double stack", self.instant_stereo_stack,
                                tip="Create paired Left & Right doubles with micro-timing and detune for wide hooks")
        self.a_up = A("Move track up", lambda: self.move_track(-1))
        self.a_down = A("Move track down", lambda: self.move_track(1))
        self.a_automatch = A("Auto-Match vocals to beat", self._automatch, "Ctrl+M")
        self.a_analyze = A("Listen to beat (analyze key/BPM)", lambda: (self._show_tab(self.auto), self.auto.analyze()))
        self.a_settings = A("Studio settings…", self.audio_settings, "Ctrl+,")
        self._feature_actions()

    def _build_menus(self):
        mb = self.menuBar()
        f = mb.addMenu("&File")
        for a in (self.a_new, self.a_open):
            f.addAction(a)
        self.recent_menu = f.addMenu("Open recent")
        self._fill_recent()
        f.addSeparator()
        for a in (self.a_save, self.a_saveas):
            f.addAction(a)
        f.addSeparator()
        f.addAction(self.a_imp_beat)
        f.addAction(self.a_imp_voc)
        f.addSeparator()
        f.addAction(self.a_export)
        f.addAction(self.a_audition)
        f.addAction(self._act("Open last session in Audition", self.open_in_audition))
        f.addSeparator()
        f.addAction(self.a_settings)
        f.addSeparator()
        f.addAction(self.a_quit)
        e = mb.addMenu("&Edit")
        for a in (self.a_undo, self.a_redo, None, self.a_cut, self.a_copy, self.a_paste, self.a_del, self.a_ripple,
                  None, self.a_split, self.a_trim, self.a_dup, self.a_nudge_l, self.a_nudge_r, None,
                  self.a_selall, self.a_desel, None, self.a_snap, self.a_marker):
            e.addSeparator() if a is None else e.addAction(a)
        pr = mb.addMenu("&Process")
        hint = pr.addAction("Works on the selection, or the selected clip(s)")
        hint.setEnabled(False)
        pr.addAction(self._act("Amplify…", self.p_amplify))
        pr.addAction(self._act("Normalize (peak -1 dB)", lambda: self._process("Normalize", lambda a: dsp.normalize_peak(a, -1.0))))
        pr.addAction(self._act("Normalize to loudness…", self.p_lufs))
        pr.addAction(self._act("Fade in", lambda: self._process("Fade in", lambda a: dsp.apply_fade(a, len(a), 0, "log"), xf=0)))
        pr.addAction(self._act("Fade out", lambda: self._process("Fade out", lambda a: dsp.apply_fade(a, 0, len(a), "log"), xf=0)))
        pr.addAction(self._act("Silence", lambda: self._process("Silence", lambda a: np.zeros_like(a))))
        pr.addAction(self._act("Reverse", lambda: self._process("Reverse", lambda a: a[::-1].copy())))
        pr.addAction(self._act("Invert polarity", lambda: self._process("Invert", lambda a: -a)))
        pr.addSeparator()
        pr.addAction(self._act("Capture noise print (from selection)", self.p_capture_noise))
        pr.addAction(self._act("Noise reduction…", self.p_noise))
        pr.addAction(self._act("Review clicks and clipping…", lambda: self._review_repairs()))
        pr.addAction(self._act("Remove mouth clicks", lambda: self._process_bg("De-click", lambda a, sr: dsp.declick(a, sr))))
        pr.addAction(self._act("Remove pops (plosives)", lambda: self._process_bg("De-plosive", lambda a, sr: dsp.deplosive(a, sr))))
        pr.addAction(self._act("Remove hum (60 Hz)", lambda: self._process_bg("De-hum", lambda a, sr: dsp.hum_remover(a, sr, 60))))
        pr.addAction(self._act("Breath control… (Breaths tab)", lambda: self._show_tab(self.breaths)))
        pr.addSeparator()
        pr.addAction(self._act("Pitch shift…", self.p_pitch))
        pr.addAction(self._act("Time stretch clip…", self.p_stretch))
        pr.addAction(self._act("Hard auto-tune selection", lambda: self._apply_effect_destructive(
            new_instance("sib_tune", retune_ms=0.0, humanize=0.0, flex_cents=0.0))))
        tr = mb.addMenu("&Track")
        add = tr.addMenu("Add vocal track")
        for role in presets.ROLES[:-1]:
            add.addAction(self._act(role, lambda _=False, r=role: self.add_track("vocal", r)))
        for a in (self.a_add_beat, None, self.a_dup_track, self.a_double, self.a_stereo_stack, self.a_bounce, self.a_freeze_track,
                  None, self.a_up, self.a_down,
                  None, self.a_del_track):
            tr.addSeparator() if a is None else tr.addAction(a)
        tp = mb.addMenu("T&ransport")
        for a in (self.a_play, self.a_rec, self.a_record_selection, self.a_punch, self.a_home, self.a_end,
                  None, self.a_loop, self.a_metro,
                  self.a_metro_play, self.a_monitor, None, self.a_ab, self.a_master_prev):
            tp.addSeparator() if a is None else tp.addAction(a)
        v = mb.addMenu("&View")
        for a in (self.a_zoom_in, self.a_zoom_out, self.a_zoom_fit, self.a_follow):
            v.addAction(a)
        v.addSeparator()
        go = v.addMenu("Go to panel")
        keys = "1234567890"
        for i, pg in enumerate(self.tabs.ordered_pages()):
            go.addAction(self._act(pg["label"], lambda _=False, w=pg["w"]: self._show_tab(w),
                                   f"Ctrl+{keys[i]}" if i < len(keys) else None))
        v.addAction(self._act("Command palette…", self.command_palette, "Ctrl+K",
                              tip="Search every command and panel"))
        from . import levels as LV
        lvm = v.addMenu("Experience level")
        lvm.setToolTipsVisible(True)
        grp = QActionGroup(self)
        self.level_actions = []
        for i, name in enumerate(LV.LEVELS):
            a = self._act(name, lambda _=False, i=i: LV.set_level(i), None, True, LV.LEVEL_TIPS[i])
            grp.addAction(a)
            lvm.addAction(a)
            self.level_actions.append(a)
        v.addSeparator()
        ta = self.right.toggleViewAction()
        ta.setText("Show Inspector")
        v.addAction(ta)
        self.a_collapse = self._act("Collapse tools", lambda on: self.tabs.set_collapsed(on), "Ctrl+\\", True)
        v.addAction(self.a_collapse)
        mx = self.bottom.toggleViewAction()
        mx.setText("Show Mixer")
        v.addAction(mx)
        sb = self._act("Show breath markers", lambda on: (setattr(self.state, "show_breaths", on), self.timeline.lanes.invalidate()), None, True)
        sb.setChecked(True)
        v.addAction(sb)
        v.addSeparator()
        thm = v.addMenu("Theme")
        thm.setToolTipsVisible(True)
        tgrp = QActionGroup(self)
        self.theme_actions = {}
        cur_t = theme.current_theme()
        for key in theme.THEME_ORDER:
            spec = theme.THEMES[key]
            ta_item = self._act(f"{spec['name']}  ({spec['subtitle'].split(',')[0]})",
                                lambda _=False, k=key: self.set_theme(k), None, True, spec["subtitle"])
            ta_item.setChecked(key == cur_t)
            tgrp.addAction(ta_item)
            thm.addAction(ta_item)
            self.theme_actions[key] = ta_item
        self.a_reduce_motion = rm = self._act("Reduce animations", self._toggle_reduce_motion, None, True,
                       "Pause smoke and vinyl, and turn off the intro animation, fades and REC pulse")
        rm.setChecked(glass.reduced_motion())
        v.addAction(rm)
        mica = self._act("Windows 11 Mica backdrop", self._toggle_mica, None, True,
                         "Let the desktop tint show through the window (Windows 11 22H2 or newer; applies on restart)")
        mica.setChecked(self._want_mica)
        mica.setEnabled(glass.windows_build() >= 22621)
        if P.IS_WIN:
            v.addAction(mica)
        self._feature_menus(mb)
        try:  # File > Beat Sources... (free beats, Jee Juh store and SoundCloud)
            from .beat_sources_panel import install_beat_sources
            install_beat_sources(self)
        except Exception as e:  # pragma: no cover - web engine missing
            print("Beat Sources unavailable:", e)
        h = mb.addMenu("&Help")
        h.addAction(self._act("Quick start", lambda: self._html("Quick start", QUICK_START), "F1"))
        h.addAction(self._act("Rap vocal tips", lambda: self._html("Tips", TIPS)))
        h.addAction(self._act("Keyboard shortcuts", lambda: self._html("Shortcuts", SHORTCUTS)))
        h.addSeparator()
        h.addAction(self._act("Replay Shadows in the Booth", self._replay_intro))
        h.addAction(self._act(f"About {APP_NAME} / Credits", self._about))
        if P.IS_MAC:
            self._mac_menu_roles(mb)

    def _replay_intro(self):
        if self.engine.recording:
            self.state.status.emit("Stop recording before replaying the intro.")
            return
        if getattr(self, "_intro", None) is not None:
            self._intro.raise_()
            return
        from .splash import IntroSplash
        self._intro = IntroSplash(self, replay=True)
        self._intro.destroyed.connect(lambda *_: setattr(self, "_intro", None))
        self._intro.show()
        self._intro.activateWindow()
        self._intro.setFocus()

    def _mac_menu_roles(self, mb):
        """On a Mac, Qt moves any item whose text looks like 'settings', 'setup', 'about' or 'quit' into the
        application menu. Pin that to exactly three items, Preferences, About and Quit, and keep the rest put."""
        def walk(menu):
            for a in menu.actions():
                if a.menu():
                    walk(a.menu())
                else:
                    a.setMenuRole(QAction.NoRole)
        walk(mb)
        self.a_quit.setMenuRole(QAction.QuitRole)
        self.a_settings.setMenuRole(QAction.PreferencesRole)
        for a in mb.actions()[-1].menu().actions():
            if a.text().startswith("About"):
                a.setMenuRole(QAction.AboutRole)

    def _build_session_header(self):
        toolbar = QToolBar("Session")
        toolbar.setObjectName("sessionBar")
        toolbar.setMovable(False)
        self.session_header = SessionHeader(self)
        toolbar.addWidget(self.session_header)
        self.addToolBar(Qt.TopToolBarArea, toolbar)
        self.addToolBarBreak(Qt.TopToolBarArea)

    def _build_transport(self):
        """Transport, recording helpers, listening controls, and meters."""
        tb = QToolBar("Transport")
        tb.setObjectName("transport")
        tb.setMovable(False)
        tb.setIconSize(QSize(16, 16))
        self.addToolBar(Qt.TopToolBarArea, tb)
        cur = [tb.addWidget]  # where btn() puts the next button
        self._tb_items = {}   # stage key -> widgets / toolbar actions shown for it (see STAGE_TOOLBAR)
        self._tb_segments = []  # (segment holder, its child widgets): hidden when all children are

        def keep(key, item):
            self._tb_items.setdefault(key, []).append(item)
            return item

        def segment():
            f = QFrame()
            f.setObjectName("segment")
            lay = QHBoxLayout(f)
            lay.setContentsMargins(3, 3, 3, 3)
            lay.setSpacing(2)
            cur[0] = lay.addWidget
            return f, lay

        self._icon_actions = []

        def btn(text, act, tip, name=None, w=None, icon=None, key=None):
            act.setIconText(text)
            act.setToolTip(tip)
            b = QToolButton()
            b.setDefaultAction(act)
            if icon:
                act.setIcon(glass.glyph_icon(icon, theme.TEXT, 16))
                self._icon_actions.append((act, icon))
                b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon if text else Qt.ToolButtonIconOnly)
            else:
                b.setToolButtonStyle(Qt.ToolButtonTextOnly)
            if name:
                b.setObjectName(name)
            if w:
                b.setFixedWidth(w)
            b.setCursor(Qt.PointingHandCursor)
            b._tb_action = cur[0](b)
            if key:
                keep(key, b._tb_action if b._tb_action is not None else b)
            return b

        seg, _ = segment()
        btn("", self.a_home, "Go to start (Home)", w=34, icon="home")
        self.play_btn = btn("", self.a_play, "Play / stop (Space)", name="play", w=42, icon="play")
        self.rec_btn = glass.PulseButton()
        self.rec_btn.setText(" REC")
        self.rec_btn.setIcon(glass.glyph_icon("rec", "#ff5a50", 14))
        self.rec_btn.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.rec_btn.setObjectName("rec")
        self.rec_btn.setCheckable(True)
        self.rec_btn.setCursor(Qt.PointingHandCursor)
        self.rec_btn.setToolTip("Record onto the armed vocal track (R)")
        self.rec_btn.clicked.connect(lambda: (self.rec_btn.setChecked(self.engine.recording), self.toggle_record()))
        self.rec_btn.toggled.connect(lambda on: self._set_playing(self.engine.playing or on, on))
        cur[0](self.rec_btn)
        tb.addWidget(seg)
        glass.glow(seg, theme.BLUE, 16)

        seg, lay = segment()
        kids = [btn("Loop", self.a_loop, "Loop playback / loop-record takes (L). Shift-drag the ruler to set the loop.",
                    icon="loop", key="loop"),
                btn("Click", self.a_metro, "Metronome", icon="click", key="click")]
        ci = QLabel("Count-in")
        ci.setObjectName("muted")
        ci.setContentsMargins(6, 0, 0, 0)
        lay.addWidget(ci)
        self.countin = QComboBox()
        self.countin.addItems(["Off", "1 bar", "2 bars"])
        self.countin.setCurrentIndex(max(0, min(2, settings().value("audio/count_in_bars", 1, int))))
        self.countin.currentIndexChanged.connect(lambda value: settings().setValue("audio/count_in_bars", value))
        self.countin.setToolTip("Bars of metronome before recording starts")
        lay.addWidget(self.countin)
        keep("countin", ci); keep("countin", self.countin)
        kids += [ci, self.countin, btn("Monitor", self.a_monitor, "Hear your mic in the headphones (dry)",
                                       icon="monitor", key="monitor")]
        self._tb_segments.append((tb.addWidget(seg), kids))

        self.lcd = QFrame()
        self.lcd.setObjectName("lcd")
        ll = QHBoxLayout(self.lcd)
        ll.setContentsMargins(12, 2, 8, 2)
        ll.setSpacing(10)
        self.time_lbl = QLabel("0:00.000")
        self.time_lbl.setObjectName("lcdTime")
        ll.addWidget(self.time_lbl)
        self.bar_lbl = QLabel("bar 1.1")
        self.bar_lbl.setObjectName("lcdBar")
        self.bar_lbl.setMinimumWidth(self.bar_lbl.fontMetrics().horizontalAdvance("bar 000.0") + 8)
        ll.addWidget(self.bar_lbl)
        tb.addWidget(self.lcd)

        # Second toolbar: shares the row when the window is wide enough, otherwise
        # wraps below (see _fit_toolbars) instead of hiding buttons behind a » arrow.
        self._transport_tb = tb
        tb = QToolBar("Mix")
        tb.setObjectName("mixbar")
        tb.setMovable(False)
        tb.setIconSize(QSize(16, 16))
        self.addToolBar(Qt.TopToolBarArea, tb)
        self._mix_tb = tb
        self._tb_wrapped = False
        seg, _ = segment()
        kids = [btn("Snap", self.a_snap, "Snap to the beat grid", key="snap"),
                btn("A/B Dry", self.a_ab, "Hear the raw vocals without effects", key="ab"),
                btn("Master", self.a_master_prev, "Preview the master chain", key="master")]
        kids += self._feature_transport(tb, btn)
        self._act_snapseg = tb.addWidget(seg)
        self._tb_segments.append((self._act_snapseg, kids))
        cur[0] = tb.addWidget
        pr = btn("Prompter", self.a_tele, "Teleprompter: big scrolling lyrics for the booth (Ctrl+L)", icon="prompter",
                 key="prompter")
        glass.glow(pr, theme.BLUE, 14)
        am = QToolButton()
        self._am_btn = am
        am.setText(" Auto-Match")
        am.setIcon(glass.glyph_icon("spark", theme.primary_text(), 16))
        am.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        am.setObjectName("primary")
        am.setCursor(Qt.PointingHandCursor)
        am.setToolTip("Listen to the beat and match the vocals to it (Ctrl+M)")
        am.clicked.connect(self._automatch)
        self._act_am = keep("automatch", tb.addWidget(am))
        glass.glow(am, theme.BLUE, 22)
        coach_btn = btn("Coach", self.a_studio_coach,
                        "Studio Coach: audit writing, beat pocket, vocals, ad-libs, mix & master (Ctrl+Shift+C)",
                        icon="coach", key="coach")
        self._act_pr = getattr(pr, "_tb_action", None)
        spacer = QWidget()
        spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        tb.addWidget(spacer)
        seg, lay = segment()
        lay.setContentsMargins(10, 4, 10, 4)
        lay.setSpacing(6)
        il = QLabel("IN")
        il.setObjectName("meterLbl")
        lay.addWidget(il)
        self.in_meter = LevelMeter(1, vertical=False)
        self.in_meter.setFixedWidth(70)
        lay.addWidget(self.in_meter)
        keep("inmeter", il); keep("inmeter", self.in_meter)      # the mic meter only matters while recording
        ol = QLabel("OUT")
        ol.setObjectName("meterLbl")
        ol.setContentsMargins(8, 0, 0, 0)
        lay.addWidget(ol)
        self.out_meter = LevelMeter(2, vertical=False)
        self.out_meter.setFixedWidth(96)
        lay.addWidget(self.out_meter)
        seg.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Preferred)   # hug the meters, don't stretch
        tb.addWidget(seg)

    # ================================================================== project lifecycle
    def _new_default(self):
        p = Project("Untitled", self.default_sr)
        p.add_track("Beat", "beat")
        p.add_track("Lead Vocal", "vocal", "Lead")
        p.add_track("Double", "vocal", "Double")
        p.add_track("Ad-libs", "vocal", "Ad-lib")
        p.dirty = False
        self.state.set_project(p)

    def _project_loaded(self):
        self._prepared_fx = frozenset()
        self._fx_focus = None
        self._cancel_preparation()
        self.stop_take_audition()
        self.reference.reset()
        self.noise_profile = None
        self._end_rehearsal(restore_position=False)
        if self._live_cancel is not None:     # a live update for the previous song is no longer wanted
            self._live_cancel.set()
            self._live_cancel = None
        self._live_gen += 1
        self._live_racks = {}
        p = self.state.project
        self.engine.configure(sr=p.sr)
        self._loop_changed()
        self.timeline.waves.clear()
        self.timeline.rebuild()
        self.beat_cover.refresh()
        QTimer.singleShot(50, self.timeline.zoom_fit)
        self._update_title()
        self._update_key_lbl()
        if hasattr(self, "audio_chip"):
            self._update_audio_chip()
            self._update_welcome()
        if hasattr(self, "stagebar"):
            QTimer.singleShot(0, self, lambda: self._suggest_stage(jump=True))

    # ------------------------------------------------------------------ guided stages
    # what each stage shows in the toolbar (play, record, the clock and the meters are always there);
    # "All tools" shows everything
    STAGE_TOOLBAR = {
        "write": {"loop", "click", "prompter", "coach"},
        "record": {"loop", "click", "countin", "monitor", "punch", "prompter", "inmeter", "coach"},
        "edit": {"loop", "snap", "automatch", "coach"},
        "mix": {"loop", "ab", "master", "ref", "automatch", "coach"},
    }

    def _apply_stage(self, stage):
        """Show only the panels and toolbar buttons for this stage (None = all tools)."""
        self.tabs.set_stage(stage)
        self._apply_toolbar(stage)
        settings().setValue("ui/stage", stage or "all")
        if hasattr(self, "_fit_toolbars"):
            QTimer.singleShot(0, self._fit_toolbars)

    def _apply_toolbar(self, stage):
        """Toolbar buttons for this stage that your experience level includes."""
        from . import levels as LV
        lv = LV.level()
        keep = self.STAGE_TOOLBAR.get(stage) if stage else None
        for key, items in getattr(self, "_tb_items", {}).items():
            for it in items:
                cond = getattr(it, "_sib_cond", None)       # e.g. Talk: only when singers are set up
                it.setVisible((keep is None or key in keep) and (cond is None or cond())
                              and LV.toolbar_visible(key, lv))
        for holder, kids in getattr(self, "_tb_segments", []):
            holder.setVisible(any(not k.isHidden() for k in kids))

    def _apply_level(self, announce=False):
        """Show the menus, panels, toolbar buttons and effect settings for the current experience level."""
        from . import levels as LV
        lv = LV.level()
        LV.apply_to_menus(self.menuBar(), lv)
        for i, a in enumerate(getattr(self, "level_actions", [])):
            a.setChecked(i == lv)
        if hasattr(self, "level_box") and self.level_box.currentIndex() != lv:
            self.level_box.setCurrentIndex(lv)
        self.tabs.set_stage(self.tabs.stage, go_home=False)
        self._apply_toolbar(self.tabs.stage)
        if hasattr(self, "_fit_toolbars"):
            QTimer.singleShot(0, self._fit_toolbars)
        if announce and hasattr(self, "toast"):
            self.toast.show_message(f"{LV.LEVELS[lv]} mode: {LV.LEVEL_TIPS[lv]}", ms=4000)

    def _suggest_stage(self, jump=False):
        """Pulse the stage the Song checklist says comes next; on project load, go there."""
        from ..core import checklist as CK
        from .stages import PHASE_STAGE
        p = self.state.project
        if not p or not hasattr(self, "stagebar"):
            return
        try:
            nxt = CK.status(p)["next"]
        except Exception:
            return
        if nxt is None:
            self.stagebar.set_suggested(None, "song finished!")
            return
        key = PHASE_STAGE.get(nxt["step"].phase, "mix")
        self.stagebar.set_suggested(key, nxt["step"].title)
        if (jump and settings().value("ui/follow_guide", True, bool)
                and self.stagebar.current() is not None and self.stagebar.stage != key):
            self.stagebar.set_stage(key)

    def _update_title(self):
        p = self.state.project
        self.setWindowTitle(f"{p.name}{' *' if p.dirty else ''} — {APP_NAME}" if p else APP_NAME)
        if p:
            self.arrangement_header.set_track_count(len(p.tracks))
            self._update_key_lbl()

    def _update_key_lbl(self):
        p = self.state.project
        if p:
            bpm = f"{p.bpm:.0f}" if abs(p.bpm - round(p.bpm)) < 0.05 else f"{p.bpm:.1f}"
            tune = "" if abs(p.a4 - 440.0) < 0.05 else f"  ·  A{p.a4:.1f}"      # only when it isn't standard
            key = analysis.key_name(p.key_root, p.key_scale)
            detail = f"{bpm} BPM  ·  {key}  ·  {p.time_sig}/4{tune}"
            self.session_header.set_identity(p.name, p.dirty, detail, bool(p.saved_path))

    def _maybe_save(self):
        p = self.state.project
        if not p or not p.dirty:
            return True
        r = QMessageBox.question(self, APP_NAME, f"Save changes to '{p.name}'?",
                                 QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
        if r == QMessageBox.Cancel:
            return False
        if r == QMessageBox.Save:
            return self.save()
        return True

    def _finish_before_leaving(self):
        if self.engine.recording or self._busy:
            self.stop()
            if getattr(self, "_pending_recording", None):
                return False  # Cancel in the recording dialog already answered this request.
        elif getattr(self, "_pending_recording", None) and not self._save_pending_recording():
            return False
        return self._maybe_save()

    def _about(self):
        with temporary_dialog(AboutDialog(self)) as d:
            d.exec()

    def new_project(self):
        if not self._finish_before_leaving():
            return
        self.stop()
        with temporary_dialog(NewProjectDialog(default_projects_dir(), self.default_sr, self)) as d:
            if not d.exec():
                return
            name = d.project_name()
            folder = os.path.join(d.dir.text().strip(), name)
            tid, sr = d.template.currentData(), d.sr.currentData()
            count, markers = d.tracks.value(), d.markers.isChecked()
        try:
            if tid and tid != "custom":
                from ..core import templates as TMPL
                p = TMPL.build_project_from_template(name, sr, folder, tid, include_markers=markers)
            else:
                p = Project(name, sr, folder=folder)
                p.add_track("Beat", "beat")
                roles = ["Lead", "Double", "Ad-lib", "Hook", "Double", "Ad-lib"]
                for i in range(count):
                    r = roles[i % len(roles)]
                    t = p.add_track(f"{r} {i + 1}" if i else "Lead Vocal", "vocal", r)
                    if r == "Double" and i >= 4:
                        t.pan = -t.pan
                if markers:
                    from ..core import studio_coach as SC
                    SC.create_song_markers(p)
            destination = os.path.join(folder, name + PROJECT_EXT)
            if os.path.lexists(destination):
                raise FileExistsError("That project already exists.")
            p.save(destination)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, APP_NAME, f"Could not create the project.\n{exc}")
            return
        self.state.set_project(p)
        self._add_recent(p.saved_path)

    def open_project(self, path=None):
        if not self._finish_before_leaving():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(
                self, "Open project", default_projects_dir(),
                f"Songs (*{PROJECT_EXT} *.sesx);;SIB project (*{PROJECT_EXT});;Adobe Audition session (*.sesx)")
        if not path:
            return
        if path.lower().endswith(".sesx"):     # Audition sessions open like any project
            self._open_sesx(path)
            return
        self.stop()
        try:
            p = Project.open(path)
        except Exception as e:
            QMessageBox.critical(self, APP_NAME, f"Could not open project:\n{e}")
            return
        self.state.set_project(p)
        self._add_recent(path)

    def save(self):
        if getattr(self, "_pending_recording", None) and not self._save_pending_recording():
            return False
        if getattr(self, "fx", None):
            self.fx.prepare_save()
        p = self.state.project
        if not p.saved_path:
            return self.save_as()
        try:
            p.save()
        except Exception as e:
            QMessageBox.critical(self, APP_NAME, f"Save failed:\n{e}")
            return False
        self.state.status.emit(f"Saved {p.saved_path}")
        self._update_title()
        self._add_recent(p.saved_path)
        return True

    def save_as(self):
        if getattr(self, "_pending_recording", None) and not self._save_pending_recording():
            return False
        if getattr(self, "fx", None):
            self.fx.prepare_save()
        p = self.state.project
        title = portable_basename(p.name if p.name != "Untitled" else "My Song", "My Song", 90)
        base = os.path.join(default_projects_dir(), title)
        path, _ = QFileDialog.getSaveFileName(self, "Save project as", os.path.join(base, os.path.basename(base) + PROJECT_EXT),
                                              f"SIB project (*{PROJECT_EXT})")
        if not path:
            return False
        if not path.lower().endswith(PROJECT_EXT):
            path += PROJECT_EXT
            # The file dialog only confirmed its original filename.
            if os.path.exists(path) and QMessageBox.question(
                    self, APP_NAME, f"Replace the existing project at '{path}'?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return False
        try:
            p.save(path)
        except Exception as e:
            QMessageBox.critical(self, APP_NAME, f"Save failed:\n{e}")
            return False
        self._update_title()
        self._add_recent(path)
        self.state.status.emit(f"Saved {path}")
        return True

    def _do_autosave(self):
        p = self.state.project
        if p and p.dirty and not self.engine.recording and not getattr(self, "_pending_recording", None):
            if getattr(self, "fx", None) and not self.fx.prepare_save(automatic=True):
                return
            try:
                if p.saved_path:
                    p.save()
                    self.state.status.emit("Auto-saved")
                else:
                    p.save_recovery()
                    self.state.status.emit("Recovery copy saved. Find Recovered Song in Project Manager.")
                self._update_title()
            except OSError as ex:
                self.state.status.emit(f"Auto-save failed. {ex}")

    def _fill_recent(self):
        self.recent_menu.clear()
        files = settings().value("recent", []) or []
        if isinstance(files, str):
            files = [files]
        for f in files[:10]:
            self.recent_menu.addAction(f.replace("&", "&&"), lambda _=False, f=f: self.open_project(f))
        if not files:
            a = self.recent_menu.addAction("(none)")
            a.setEnabled(False)

    def _add_recent(self, path):
        s = settings()
        files = s.value("recent", []) or []
        if isinstance(files, str):
            files = [files]
        files = [path] + [f for f in files if f != path]
        s.setValue("recent", files[:10])
        self._fill_recent()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._fit_toolbars()
        if hasattr(self, "toast") and self.toast.isVisible():
            self.toast._place()

    def eventFilter(self, obj, ev):
        if obj is self.timeline and ev.type() == ev.Type.Resize:
            if not self.welcome.isHidden():
                self.welcome.place()
            self.beat_cover.refresh()
        return super().eventFilter(obj, ev)

    def _fit_toolbars(self):
        """Put the Mix toolbar on its own row when both don't fit side by side."""
        if not hasattr(self, "_mix_tb"):
            return
        need = self._transport_tb.sizeHint().width() + self._mix_tb.sizeHint().width() + 16
        wrap = need > self.width()
        if wrap != self._tb_wrapped:
            self._tb_wrapped = wrap
            if wrap:
                self.insertToolBarBreak(self._mix_tb)
            else:
                self.removeToolBarBreak(self._mix_tb)

    def showEvent(self, e):
        super().showEvent(e)
        if getattr(self, "_session_closed", False):
            self._session_closed = False
            self._tick_timer.start()
            self._autosave.start()
            self._update_input_meter()

    def closeEvent(self, e):
        if not self._finish_before_leaving():
            e.ignore()
            return
        self._session_closed = True
        self.stop()
        self.reference.reset()
        for timer in (self._tick_timer, self._autosave, self._rerender_timer, self._suggest_timer):
            timer.stop()
        settings().setValue("ui/geometry", self.saveGeometry())
        if not self.tabs.is_collapsed() and self.right.isVisible():
            settings().setValue("ui/inspector_width", self.right.width())
        if self.state.project is not None:
            self.state.project.remove_folder_if_unused()
        e.accept()

    # ================================================================== import
    def import_beat(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import beat", "", AUDIO_FILTER)
        if path:
            self._import_beat_file(path)

    def _import_beat_file(self, path, replace_track=None, name=None):
        """Load a beat. replace_track: swap out that beat track's audio instead of adding a track."""
        p = self.state.project
        name = name or os.path.splitext(os.path.basename(path))[0]
        original = copy.deepcopy(replace_track.clips) if replace_track is not None else None
        self.state.status.emit("Loading beat…")

        def job(task):
            return p.pool.import_file(path)

        def done(fid):
            from ..core.project import Clip
            if self.state.project is not p:
                return
            if replace_track is not None and (p.track(replace_track.id) is not replace_track
                                              or replace_track.clips != original):
                self.state.status.emit("The beat changed during import. Your edits are intact. Try replacing it again.")
                return
            data = p.pool.get(fid)
            self.state.push_undo("Replace beat" if replace_track is not None else "Import beat")
            if replace_track is not None:
                bt = replace_track
                bt.clips = []
                bt.name = "Beat"
            else:
                beats = p.beat_tracks()
                bt = next((t for t in beats if not t.clips), None)
                if bt is None:
                    index = p.tracks.index(beats[0]) + 1 if beats else 0
                    bt = p.add_track("Beat", "beat", index=index)
            bt.clips.append(Clip(fid, 0, len(data), 0, name=name))
            if bt.name in ("Beat", "Beat 2"):
                bt.name = name[:40]
            self.state.tracks_changed.emit()
            self.state.modified([bt.id])
            self.timeline.zoom_fit()
            self.state.status.emit("Beat loaded - listening for key and tempo…")
            self._show_tab(self.auto)
            self.auto.analyze()

        run_task(job, done, lambda error: self._error(error) if self.state.project is p else None)

    def import_vocal(self):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import vocal takes", "", AUDIO_FILTER)
        if paths:
            self._import_vocals(paths, None, 0)

    def _import_vocals(self, paths, track, start):
        p = self.state.project
        self.state.status.emit("Importing vocals…")

        def job(task):
            return p.pool.import_files(paths)

        def done(fids):
            from ..core.project import Clip
            if self.state.project is not p or not fids:
                return
            if track is not None and p.track(track.id) is not track:
                self.state.status.emit("The destination changed during import. Select a vocal lane and try again.")
                return
            self.state.push_undo("Import vocal")
            targets = []
            for i, (fid, path) in enumerate(zip(fids, paths)):
                t = track if (track is not None and track.kind == "vocal" and i == 0) else None
                if t is None:
                    t = next((x for x in p.vocal_tracks() if not x.clips), None)
                if t is None:
                    t = p.add_track(os.path.splitext(os.path.basename(path))[0][:30], "vocal", "Lead")
                targets.append(t)
                data = p.pool.get(fid)
                t.clips.append(Clip(fid, int(start), len(data), 0, name=os.path.splitext(os.path.basename(path))[0]))
            self.state.tracks_changed.emit()
            self.state.modified([t.id for t in targets])
            self.state.set_current_track(targets[0].id)
            self.state.status.emit(f"Imported {len(fids)} vocal file(s). Press Ctrl+M to Auto-Match them to the beat.")

        run_task(job, done, lambda error: self._error(error) if self.state.project is p else None)

    def _dropped(self, files, track, pos):
        files = [f for f in files if os.path.splitext(f)[1].lower() in AUDIO_EXTENSIONS + (PROJECT_EXT, ".sesx")]
        if not files:
            return
        if files[0].lower().endswith((".sesx", PROJECT_EXT)):
            self.open_project(files[0])
            return
        if files[0].endswith(PROJECT_EXT):
            self.open_project(files[0])
            return
        from ..core import beats
        if beats.is_library_file(files[0]):       # dragged from the Beat Library tab
            meta = beats.meta_for_file(files[0])
            if meta:
                self.use_library_beat(meta, replace=track is not None and track.kind == "beat", track=track)
                return
        if track is not None and track.kind == "beat":
            self._import_beat_file(files[0])
            return
        if pos < self.state.project.sr:
            pos = 0
        elif self.state.snap:
            pos = self.state.project.snap(pos, 1)
        self._import_vocals(files, track, pos)

    # ================================================================== transport
    def _typing(self, text=None):
        w = QApplication.focusWidget()
        if isinstance(w, (QLineEdit, QAbstractSpinBox, QPlainTextEdit, QTextEdit)):
            if text and isinstance(w, QLineEdit):
                w.insert(text)
            return True
        return False

    def _seek(self, pos):
        self.state.set_playhead(pos)
        self.timeline.follow(pos)

    def _request_seek(self, pos):
        if self.engine.playing and not self.engine.recording:
            monitor = self.engine.reference_monitor
            if monitor is not None and not monitor.audio.offset <= pos < monitor.audio.end:
                self.reference.clear("The playhead is outside the reference · Hearing your mix.")
            self.engine.seek(pos)

    def _playhead_moved(self, pos):
        if not self.engine.playing:
            self.play_start = pos

    def toggle_play(self):
        if self._typing(" "):
            return
        # Punch-out can finish in the audio callback before the next UI tick
        # saves the take. Starting playback here would clear the capture.
        if self.engine.recording:
            self.stop()
            return
        if self.beatmaker.stage.isVisible() and not self.engine.playing:
            if not self.beatmaker._busy_now:
                self.beatmaker.toggle_play()
            return
        if self.engine.playing or self._busy or self.engine.take_audition or self._audition_preparing():
            self.stop()
        else:
            self._start(False)

    def toggle_record(self):
        if self._typing("r"):
            return
        if self.engine.recording or self._busy:
            self.stop()
        else:
            if self.engine.playing:
                self.stop()
            self._start(True)

    def record_selection(self, track=None):
        if self._busy or self.engine.recording:
            self.state.status.emit("Stop the current recording or preparation before punching in.")
            return
        punch = self._punch_args()
        if punch is None:
            self.state.status.emit("Drag a range on a vocal lane to punch in. Turn off Snap for a word or syllable.")
            return
        if track is None:
            vocal_lanes = [t for t in self.state.target_tracks() if t.kind == "vocal"]
            track = vocal_lanes[0] if len(vocal_lanes) == 1 else None
        if track is None:
            self.state.status.emit("Select a single vocal lane, or right-click the vocal lane you want to record on.")
            return
        if self.engine.playing:
            self.stop()
        self.state.set_current_track(track.id)
        self._start(True, punch=punch, vocal_lane=track)

    def start_rehearsal(self, span, bars, prompter=False):
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop the transport before starting rehearsal.")
            return
        if not self.engine.available:
            self._start(False)
            return
        project = self.state.project
        start, end = span
        if not 0 <= start < end <= project.length:
            self.state.status.emit("Choose a practice section inside the arrangement.")
            return
        previous = self.engine.pos if self.engine.playing else self.state.playhead
        if self._rehearsal is not None:
            previous = self._rehearsal[0]
        self.stop()
        lead_in = round(bars * project.samples_per_beat() * project.time_sig)
        show_prompter = prompter and (self.tele is None or not self.tele.isVisible())
        self._rehearsal = (max(0, previous), start - lead_in, show_prompter)
        self.state.preview_loop = span
        self.rehearsal.set_active(span)
        self._seek(max(0, start - lead_in))
        if show_prompter:
            self.show_teleprompter()
        self._start(False)

    def _end_rehearsal(self, restore_position=True):
        if self._rehearsal is None:
            return
        previous_position, _, close_prompter = self._rehearsal
        self._rehearsal = None
        self.state.preview_loop = None
        self.rehearsal.set_active(None)
        self._sync_loop()
        if close_prompter and self.tele is not None:
            self.tele.hide()
        if restore_position:
            self._seek(previous_position)
            self.state.status.emit("Rehearsal ended")

    def _start(self, record, *, punch=None, vocal_lane=None):
        if record and getattr(self, "_pending_recording", None):
            self._save_pending_recording()
            return  # R retries the previous take. A second press starts a new one.
        if self.beatmaker._playing:
            self.beatmaker.stop()
        self.beatmaker.preview_btn.setChecked(False)
        p = self.state.project
        if self.engine.take_audition or self._audition_preparing():
            self.stop_take_audition()
        if not self.engine.available:
            QMessageBox.warning(self, APP_NAME, "Audio playback needs the 'sounddevice' package:\n\npip install sounddevice")
            return
        if self._busy:
            return
        if record and punch is None and self.a_punch.isChecked():
            punch = self._punch_args()
            if punch is None:
                self.state.status.emit("Select a timeline range to punch in, or turn off Punch mode for a full take.")
                return
        if record or self._rehearsal is not None:
            self.reference.clear()
        self.engine.record_people = None
        self._rec_tracks = {}
        if vocal_lane is not None:
            self.rec_track = vocal_lane
        elif record and self._setup_people_recording():
            self.rec_track = next(iter(self._rec_tracks.values()))
        elif record:
            t = next((t for t in p.vocal_tracks() if t.armed), None)
            if t is None:
                cur = p.track(self.state.current_track) if self.state.current_track else None
                t = cur if cur is not None and cur.kind == "vocal" else None
                if t is None:
                    t = next((v for v in p.vocal_tracks()), None) or p.add_track("Lead Vocal", "vocal", "Lead")
                t.armed = True
                self.state.tracks_changed.emit()
            self.rec_track = t
        self._prepare(lambda mix=None: self._go(record, mix, punch), record)

    def _prepare(self, then, record=False):
        p = self.state.project
        self._balance_playback(record=record)
        want_master = self.a_master_prev.isChecked() and not self.ab_dry
        stale, stale_sends = self._stale_work()
        if not stale and not stale_sends and not want_master:
            self._load_engine()
            then()
            return
        if not want_master and self._live_mode():
            self._prepare_live(then, record, stale_sends)
            return
        if not want_master and not record:      # recording renders first: background work could glitch a take
            self._prepare_fast(then, stale)
            return
        self._busy = True
        self.state.status.emit("Rendering effects…")

        def job(task):
            cancel = lambda: task.cancelled
            task.report("Rendering " + ", ".join(t.name for t in stale) + "…", 0.0)
            p.render_tracks(stale, lambda n, f, s: task.report(f"Rendering {n}: {s}", f), cancel)
            for n in stale_sends:
                task.report(f"Rendering {n} bus…", 1.0)
                p.render_send(n, cancel=cancel)
            mix = None
            if want_master:
                task.report("Rendering master…", 1.0)
                mix = p.mixdown(master=True, cancel=cancel)
            return mix

        def done(mix):
            self._load_engine(mix)
            then(mix)

        self._run_preparation(p, job, done)

    def _prepare_live(self, then, record, stale_sends):
        """Real-time effects: tracks whose live effects can start straight away play at once. Tracks that
        begin with effects that must be rendered (full SIB Tune, noise reduction...) need that part first:
        for playback it is filled in while playing; for recording it is done before the take starts."""
        from ..core.realtime import split_chain
        p = self.state.project
        held = self._prepared_fx
        need = [t for t in p.mix_tracks() if t.clips and p.prefers_live(t) and t.id not in held
                and not t.fx_bypass and split_chain(t.fx) > 0 and not p.live_ready(t)]
        rendered = [t for t in p.mix_tracks() if t.clips and (t.id in held or not p.prefers_live(t))
                    and not p.is_render_fresh(t)]
        if not record and not rendered:
            if not need:
                self._load_engine(render=False)
                then()
                if stale_sends and self.engine.playing:
                    self._rerender_live()
                return
            self._prepare_fast(then, need + rendered)
            return
        self._busy = True
        self.state.status.emit("Getting the effects ready…")

        def job(task):
            cancel = lambda: task.cancelled
            for t in need:
                task.report(f"Preparing {t.name}…", 0.0)
                p.live_input(t, cancel=cancel)
            if rendered:
                p.render_tracks(rendered, lambda n, f, s_: task.report(f"Preparing {n} · {s_}", f), cancel,
                                workers=2 if held else 4)
            for n in stale_sends:
                task.report(f"Rendering {n} bus…", 1.0)
                p.render_send(n, cancel=cancel)
            return None

        def done(_):
            self._load_engine(render=False)
            then()

        self._run_preparation(p, job, done)

    def _prepare_fast(self, then, stale):
        """Start playing in about a second instead of after full renders of every changed track: play the
        previous render (or the raw take), with the first seconds after the playhead freshly processed;
        the live update (see _rerender_live) fills in the rest while it plays."""
        p = self.state.project
        self._load_engine(render=False)
        start = self.state.playhead
        sr = p.sr
        a, b = max(0, start - sr // 4), start + 2 * sr
        self._busy = True
        self.state.status.emit("Getting ready…")

        def job(task):
            from concurrent.futures import ThreadPoolExecutor
            todo = [t for t in stale if t.clips and p.can_preview(t)]
            task.report("Preparing " + ", ".join(t.name for t in todo) + "…", 0)
            # tracks in parallel: most of the DSP is numpy/scipy, which lets other threads run meanwhile
            with ThreadPoolExecutor(max_workers=max(1, min(4, len(todo)))) as ex:
                return list(ex.map(lambda t: (t, p.render_track_window(
                    t, a, b, preroll_s=1.5, cancel=lambda: task.cancelled)), todo))

        def done(results):
            work = {}
            for t, res in results:
                if res is not None:
                    self._splice_live(t.id, res[0], res[1], work, int(0.012 * sr))
            then()
            if self.engine.playing:
                self._rerender_live()        # keeps processing ahead of the playhead, then the exact render

        self._run_preparation(p, job, done)

    def _run_preparation(self, project, job, ready):
        def current():
            return self._prep_task is task and self.state.project is project

        def done(result):
            if current():
                self._prep_task = None
                self._busy = False
                self.state.status.emit("Ready")
                ready(result)

        def err(tb):
            if current():
                self._prep_task = None
                self._busy = False
                self.rec_track = None
                self._end_rehearsal()
                self._error(tb)

        def progress(message, fraction):
            if current():
                self.state.status.emit(message)

        task = self._prep_task = run_task(job, done, err, progress)

    def _cancel_preparation(self):
        if self._prep_task is not None:
            self._prep_task.cancelled = True
            self._prep_task = None
            self._busy = False
            self.rec_track = None

    def _load_engine(self, master_mix=None, render=True):
        p = self.state.project
        self.engine.set_tracks(self._engine_tracks(render))
        self.engine.master_buffer = master_mix
        self.engine.master_gain = 1.0 if master_mix is not None else float(dsp.db_to_lin(p.master_volume_db))

    def _go(self, record, mix=None, punch=None):
        p = self.state.project
        e = self.engine
        e.bpm = p.bpm
        e.beat_offset = int(p.beat_offset_s * p.sr)
        e.beats_per_bar = p.time_sig
        if e.people:
            e.set_people(e.people, p.ctx())
        self._sync_loop()
        e.metronome = self.a_metro.isChecked()
        e.monitor = self.a_monitor.isChecked()
        self.play_start = self.state.playhead
        try:
            if record and punch:
                a, b, pre = punch
                self.play_start = a
                e.record(a, 0, punch_out=b, preroll=pre)
                self.rec_btn.setChecked(True)
                self.state.status.emit(f"Punching in on {self.rec_track.name} · {fmt_time(a, p.sr)} – {fmt_time(b, p.sr)}")
            elif record:
                e.record(self.state.playhead, self.countin.currentIndex())
                self.rec_btn.setChecked(True)
                self.state.status.emit(f"Recording on {self.rec_track.name}…  (Space or R to stop)")
            else:
                e.stop_at = p.mix_end(master=mix is not None)
                if self._rehearsal is not None:
                    _, start, _ = self._rehearsal
                    cue = self.state.preview_loop[0]
                    e.play(start, click_until=cue if start < cue else None)
                    self.state.status.emit("Rehearsing · Press Space to return to the song")
                else:
                    pos = self.reference.play_position(self.state.playhead)
                    if pos != self.state.playhead:
                        self._seek(pos)
                        self.play_start = pos
                    e.play(pos)
            self._set_playing(True, record)
            self._was_playing = True
        except Exception as ex:
            self.rec_track = None
            self.rec_btn.setChecked(False)
            self._end_rehearsal()
            QMessageBox.critical(self, APP_NAME, f"Could not start audio:\n{ex}\n\nCheck File > Studio settings.")

    def _save_pending_recording(self):
        pending = self._pending_recording
        if pending is None:
            return True
        if self._saving_recording:
            return False
        self._saving_recording = True
        try:
            action = QMessageBox.Retry
            while True:
                try:
                    if action == QMessageBox.Save:
                        destination = QFileDialog.getExistingDirectory(self, "Save recovered vocals in a new folder here")
                        if not destination:
                            return False
                        rescued = pending.rescue(destination)
                        break
                    rescued = None
                    pending.publish(self.state.project,
                                    lambda: self.state.push_undo("Punch in" if pending.punch else "Record"))
                    break
                except Exception as exc:
                    self.state.status.emit("Recording held in memory. Press Ctrl+S or R to retry saving.")
                    action = QMessageBox.critical(
                        self, "Recording not saved",
                        f"Could not save the recorded audio. {exc}\n\n"
                        "Retry after freeing space or reconnecting the drive.\n"
                        "Choose Save to put just these takes in a separate project with WAV files in another folder.\n"
                        "Cancel keeps the takes in memory only. Press Ctrl+S or R to try again before quitting.",
                        QMessageBox.Retry | QMessageBox.Save | QMessageBox.Cancel, QMessageBox.Retry)
                    if action not in (QMessageBox.Retry, QMessageBox.Save):
                        return False
            # A UI refresh or auto-match failure must never attach the takes twice.
            self._pending_recording = None
        finally:
            self._saving_recording = False

        if rescued:
            self._add_recent(rescued)
            self.state.status.emit(f"Saved recovered vocals to {rescued}")
            QMessageBox.information(self, "Recording recovered",
                                    f"Saved the takes in a separate project. Your current song is unchanged.\n\n{rescued}")
            return True
        changed = [tid for tid, _, _ in pending.lanes]
        self.state.modified(changed)
        self.timeline.rebuild()
        messages, audible = [], []
        for tid, name, takes in pending.lanes:
            peak = max(float(np.max(np.abs(data))) for _, data in takes)
            warn = " Clipping detected. Turn down the mic gain." if peak >= 0.99 else (
                f" No sound from the mic. {P.mic_muted_hint()}." if peak < 0.001 else
                " Input was quiet. Try turning up the mic gain." if peak < 0.1 else "")
            count = len(takes)
            if peak >= .001:
                audible.append(tid)
            messages.append(f"{count} {'take' if count == 1 else 'takes'} on {name}.{warn}")
        if pending.gaps:
            messages.append("Input samples were missed. The take keeps its timing with silence in those gaps.")
        self.state.status.emit("Recorded " + " · ".join(messages))
        if audible and self.auto.auto_take.isChecked() and not pending.gaps:
            self.auto.match(recorded=audible)
        return True

    def stop(self):
        auditioning = self.engine.take_audition is not None
        if auditioning or self._audition_preparing():
            self.stop_take_audition()
        if auditioning:
            return
        if self._busy:
            self._cancel_preparation()
            self.state.status.emit("Ready")
        if self._live_cancel is not None:
            self._live_cancel.set()
            self._live_cancel = None
            self._live_gen += 1
        e = self.engine
        if not e.playing and not e.recording and not e._streams:
            self._end_rehearsal()
            return
        recording = e.recording
        punch = recording and e.rec_end is not None
        takes = e.stop()
        if recording:
            self._capture_generation = getattr(self, "_capture_generation", 0) + 1
            if getattr(self, "_rec_tracks", None):
                lanes = [(track, e.person_takes.get(pid, [])) for pid, track in self._rec_tracks.items()]
            else:
                lanes = [(self.rec_track, takes)] if self.rec_track is not None else []
            captured = capture.PendingRecording(self.state.project, lanes, punch, bool(e.capture_gaps))
            if captured.lanes:
                self._pending_recording = captured
        self._set_playing(False)
        self.rec_btn.setChecked(False)
        self._was_playing = False
        if self._rehearsal is not None:
            self._end_rehearsal()
            QTimer.singleShot(200, self._update_input_meter)
            return
        self._rec_tracks = {}
        self.rec_track = None
        self.state.record_preview = None
        self.state.set_playhead(self.play_start)
        QTimer.singleShot(200, self._update_input_meter)
        self.timeline.lanes.invalidate()
        if recording:
            if captured.lanes:
                self._save_pending_recording()
            else:
                self.state.status.emit("No audio was captured inside the punch range." if punch else
                                       "The recording was too short to save a take.")

    def _tick(self):
        e = self.engine
        # Reuse the transport clock for decoration. Never advance smoke during
        # capture, in a background window, or while rendering a beat.
        now = time.monotonic()
        delta = now - self._drift_time
        if delta >= .095:
            self._drift_time = now
            self.session_header.mark.set_playing(e.playing or e.recording or self.beatmaker._playing)
            if (not e.recording and not self._busy and not self.beatmaker._busy_now
                    and self.isActiveWindow() and not self.isMinimized() and self.isVisible()):
                self.backdrop.drift(self, delta)
        if e.playing:
            pos = e.pos
            self.state.playhead = max(0, pos)
            self.state.playhead_moved.emit(self.state.playhead)
            self.timeline.follow(max(0, pos))
            if e.recording and self.rec_track is not None:
                start = e.take_start
                end = pos if e.rec_end is None else min(pos, e.rec_end)
                self.state.record_preview = (self.rec_track.id, start, max(0, end - start))
            self.out_meter.set_levels(e.peak_out)
            self.mixer.set_master_level(e.peak_out)
            if self.bottom.isVisible():
                self.mixer.set_track_levels(e.track_levels(pos))
        elif e.take_audition is not None:
            if e.stream is not None and not e.stream.active:
                self.stop_take_audition()
                self.state.status.emit("Preview stopped · Check your audio output.")
            else:
                self.out_meter.set_levels(e.peak_out)
        elif self._was_playing:
            # engine stopped by itself (end of song)
            error = e.error if e.callback_errors else None
            self.stop()
            if error:
                self.state.status.emit(error)
        else:
            self.out_meter.set_levels([0, 0])
            if self.bottom.isVisible():
                self.mixer.set_master_level([0, 0])
                self.mixer.set_track_levels({})
        self.in_meter.set_levels([e.peak_in])
        now = time.monotonic()
        if now >= getattr(self, "_next_audio_diagnostics", 0.0):
            self._next_audio_diagnostics = now + 1.0
            self._update_audio_diagnostics()
        p = self.state.project
        self._feature_tick()
        self.fx.poll_meter(e)
        if p:
            self.time_lbl.setText(fmt_time(self.state.playhead, p.sr))
            bar, beat = p.bar_beat(self.state.playhead)
            self.bar_lbl.setText(f"bar {bar}.{int(beat)}")

    def _loop_toggled(self, on):
        p = self.state.project
        if on and p and not p.loop:
            if self.state.has_range:
                loop = self.state.range()
            else:
                bar = int(p.samples_per_beat() * p.time_sig)
                s = p.snap(self.state.playhead, 1)
                loop = (s, s + 4 * bar)
            self.state.set_loop(loop)
        self._sync_loop()

    def _loop_changed(self):
        self.a_loop.setChecked(self.state.project.loop is not None)
        self._sync_loop()

    def _sync_loop(self):
        p = self.state.project
        loop = p.loop if p else None
        if loop is None:
            self.a_loop.setChecked(False)
        preview = self.state.preview_loop
        self.engine.set_loop(preview or loop, preview is not None or self.a_loop.isChecked())
        self.timeline.ruler.update()
        self.timeline.lanes.invalidate()

    def _monitor_toggled(self, on):
        if self.engine.playing:
            self.state.status.emit("Monitoring change applies next time you press play")
        self.engine.monitor = on

    def _ab_toggled(self, on):
        if self.engine.recording or self._busy:
            self.a_ab.setChecked(self.ab_dry)
            self.state.status.emit("Stop recording or preparation before switching between dry and processed audio.")
            return
        if self.reference.action.isChecked():
            self.reference.clear()
        self.ab_dry = on
        self.fx.update_routes()
        self.state.status.emit("A/B: hearing DRY vocals" if on else "A/B: hearing PROCESSED vocals")
        if self.engine.playing:
            if on:
                self._load_engine()
                if not self.engine.recording:
                    self.engine.stop_at = self.state.project.mix_end()
            elif self.a_master_prev.isChecked() and not self.engine.recording:
                self._master_prev_toggled(True)
            else:
                self._rerender_live()

    def _master_prev_toggled(self, on):
        if self.engine.recording or self._busy:
            self.a_master_prev.setChecked(not on)
            self.state.status.emit("Stop recording or preparation before changing master preview.")
            return
        if self.reference.action.isChecked():
            self.reference.clear()
        self.fx.update_routes()
        if self.engine.playing:
            pos = self.engine.pos
            self.stop()
            self.state.set_playhead(pos)
            self._start(False)

    def _track_fx_mode(self):
        if self._live_mode() and self.state.current_track in getattr(self,"_prepared_fx",()):
            return "Prepared"
        return "Dry" if self.ab_dry else ("Live" if self._live_mode() else "Prepared")

    def _audition_preparing(self):
        return self.coach.comparison.preparing or (self._fx_preview is not None and self._fx_preview.preparing)

    def _insert_source_args(self, target, index):
        from ..core.fx_audition import choose_span
        project = self.state.project
        track = self._cur() if target == "track" else None
        chain = self.fx.chain()
        if not project or not chain or not 0 <= index < len(chain):
            return None
        selected = self.state.has_range and (track is None or not self.state.sel_tracks
                                             or track.id in self.state.sel_tracks)
        span = choose_span(project, track, self.state.range() if selected else None, self.state.playhead)
        return project, target, track, copy.deepcopy(chain), index, span

    def _audition_insert(self, target, index):
        from .fx_audition import InsertAuditionDialog
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop the current transport task before auditioning an insert.")
            return
        args = self._insert_source_args(target, index)
        if args is None:
            return
        if args[-1] is None:
            self.state.status.emit("Choose a range with audio to audition the insert.")
            return
        if self.engine.playing or self._was_playing or self.engine.take_audition or self._audition_preparing():
            self.stop()
        dialog = InsertAuditionDialog(self, *args)
        self._fx_preview = dialog
        try:
            dialog.exec()
        finally:
            self.stop_take_audition()
            self._fx_preview = None
            dialog.deleteLater()

    def _edit_pro_eq(self, target, index):
        from ..core import eq
        from .pro_eq import ProEQDialog
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop the current transport task before editing Pro EQ.")
            return
        args = self._insert_source_args(target, index)
        if args is None or args[3][index]["id"] != "eq":
            return
        if self.engine.take_audition or self._audition_preparing():
            self.stop_take_audition()
        params = args[3][index]["params"]
        original = eq.normalize_bands(eq.bands_from_params(params)), eq.output_db(params)
        dialog = ProEQDialog(self, *args, owner=self.fx.title.text())
        self._fx_preview = dialog
        try:
            accepted = dialog.exec()
        finally:
            self.stop_take_audition()
            self._fx_preview = None
            dialog.deleteLater()
        if accepted and original != (dialog.bands, dialog.trim):
            self.fx.commit_pro_eq(index, dialog.bands, dialog.trim)

    def _review_repairs(self, effect_id=None, params=None):
        from ..core.repair import RepairSource
        from .repair_review import RepairReviewDialog
        if self.engine.recording or self._busy:
            self.state.status.emit("Stop the current transport task before reviewing repairs.")
            return
        project = self.state.project
        track = self._cur()
        if project is None or track is None:
            return
        picked = self._sel_clips()
        span = self.state.range() if self.state.has_range else None
        if span:
            pairs = [(t, c) for t in self.state.target_tracks() for c in reversed(t.clips)]
        else:
            pairs = picked or [(track, c) for c in reversed(track.clips)]
        if effect_id:
            pairs = [(owner, c) for owner, c in pairs if owner is track]
            if not pairs:
                pairs = [(track, c) for c in reversed(track.clips)]
        playhead = self.state.playhead
        pairs.sort(key=lambda row: (row[0] is not track, row[1].muted,
                                    not (row[1].start <= playhead < row[1].end)))
        sources = []
        for owner, clip in pairs:
            start, end = clip.start, clip.end
            if span:
                start, end = max(start, span[0]), min(end, span[1])
            if start < end:
                sources.append(RepairSource.from_clip(owner, clip, start, end))
        if not sources:
            self.state.status.emit("Select a clip or a range that contains audio to review repairs.")
            return
        if self.engine.playing or self._was_playing or self.engine.take_audition or self._audition_preparing():
            self.stop()
        dialog = RepairReviewDialog(self, project, sources, effect_id, params)
        self._fx_preview = dialog
        try:
            accepted = dialog.exec()
        finally:
            self.stop_take_audition()
            self._fx_preview = None
            dialog.deleteLater()
        draft = dialog.file_update
        if draft is None:
            return
        try:
            if not accepted or getattr(self, "_session_closed", False):
                return
            if not draft.publish(self.state.project, self.state.push_undo):
                self.state.status.emit("The source changed or the repaired file is unavailable. No changes made.")
                return
        finally:
            draft.discard()
        self.state.modified([draft.capture.track_id])
        count = draft.count
        self.state.status.emit(f"Repaired {count} {'candidate' if count == 1 else 'candidates'} in {draft.clip.name}")

    def _snap_toggled(self, on):
        self.state.snap = on

    def _update_input_meter(self):
        # Stop, rehearsal and device changes can schedule a delayed restart.
        if getattr(self, "_session_closed", False):
            return
        p = self.state.project
        if self.engine.playing or self.engine.take_audition is not None or not self.engine.available or not p:
            return
        monitoring = any(q.get("monitor") and q.get("enabled") for q in self.engine.people)
        if any(t.armed for t in p.vocal_tracks()) or monitoring:
            if not self.engine._streams:
                self.engine.start_input_meter()
        else:
            self.engine.stop_input_meter()

    def _on_params(self, tid):
        p = self.state.project
        if not p:
            return
        self.reference.audio_changed(tid)
        self._update_input_meter()
        self.timeline.sync_headers()
        self.mixer.sync()
        if self.engine.playing:
            self._send_params_to_engine()
            if self._stale_sends() or any(t.clips and not p.can_preview(t) and not p.is_render_fresh(t)
                                          for t in p.mix_tracks()):
                self._rerender_timer.start()
            if self.engine.master_buffer is None:
                self.engine.master_gain = float(dsp.db_to_lin(p.master_volume_db))
        p.dirty = True
        self._update_title()

    def _on_modified(self, tid):
        self.reference.audio_changed(tid)
        self._update_title()
        self._update_key_lbl()
        if self.engine.playing and not self.engine.recording and self.engine.master_buffer is None:
            self.engine.stop_at = self.state.project.mix_end()
        if self.engine.playing and not self.ab_dry and not self._rerender_timer.isActive():
            self._rerender_timer.start()     # throttle, not debounce: keeps updating while a knob is dragged

    def _rerender_live(self):
        """An effect or edit changed during playback: make it audible fast.

        1. The stretch right after the playhead is processed first (a few seconds at a time, from the newest
           saved checkpoint of the chain) and spliced into what's playing, so a knob turn is heard in about
           a second even with a long, stacked chain.
        2. The exact full render follows and replaces it (it is what export uses).
        A newer change cancels the update in progress and starts again from the playhead."""
        p = self.state.project
        if not self.engine.playing or self.ab_dry or self.engine.recording:   # never compete with a take
            return
        if self.engine.master_buffer is not None:
            self.state.status.emit("Master preview is on - stop and play again to hear changes")
            return
        if self._live_mode():
            return self._rerender_live_rt()
        stale, stale_sends = self._stale_work()
        if not stale and not stale_sends:
            self.engine.set_tracks(self._engine_tracks())
            return
        if self._busy:                       # another (non-live) job owns the renders right now
            self._rerender_timer.start()
            return
        if self._live_cancel is not None:
            self._live_cancel.set()
        cancel = self._live_cancel = threading.Event()
        self._live_gen += 1
        gen = self._live_gen
        pos = max(0, int(self.engine.pos))
        loop = self.engine.active_loop

        def job(task):
            try:
                self._live_preview(p, stale, pos, loop, cancel)
                task.report("Updating " + ", ".join(t.name for t in stale) + "…", 0)
                p.render_tracks(stale, cancel=cancel.is_set)
                for n in stale_sends:
                    task.report(f"Updating {n} bus…", 0)
                    p.render_send(n, cancel=cancel.is_set)
                return gen
            except InterruptedError:
                return None

        def done(g):
            if g is None or g != self._live_gen:
                return                       # replaced by a newer change
            self._live_cancel = None
            if self.engine.playing and not self.ab_dry and self.engine.master_buffer is None:
                self.engine.set_tracks(self._engine_tracks())
            self.state.status.emit("Updated")

        def err(tb):
            if gen == self._live_gen:
                self._live_cancel = None
            self._error(tb)

        run_task(job, done, err, lambda m, f: self.state.status.emit(m))

    def _rerender_live_rt(self):
        """Real-time effects are on: live effects already changed instantly (_live_fx_now). What is left is
        audio that must be rendered: the part of a chain before its live effects (heard first a few seconds
        at a time from the playhead, then exactly), sidechain tracks, and send buses."""
        from ..core.realtime import split_chain
        p = self.state.project
        racks = getattr(self, "_live_racks", {})
        if not self.engine.recording:
            self._balance_playback(getattr(self,"_fx_focus",None))
            self._fx_focus = None
        held = self._prepared_fx
        need = [t for t in p.mix_tracks() if t.clips and t.id not in held and p.prefers_live(t)
                and not p.live_ready(t)]
        rendered = [t for t in p.mix_tracks() if t.clips and (t.id in held or not p.prefers_live(t))
                    and not p.is_render_fresh(t)]
        stale_sends = self._stale_sends()
        if not need and not rendered and not stale_sends:
            self.engine.set_tracks(self._engine_tracks(render=False))
            return
        if self._busy:
            self._rerender_timer.start()
            return
        if self._live_cancel is not None:
            self._live_cancel.set()
        cancel = self._live_cancel = threading.Event()
        self._live_gen += 1
        gen = self._live_gen
        pos = max(0, int(self.engine.pos))
        loop = self.engine.active_loop
        # preview only where the engine already plays that track's pre-live audio through its rack
        upto = {}
        for t in need:
            j = 0 if t.fx_bypass else split_chain(t.fx)
            ent = racks.get(t.id)
            if ent is not None and ent[0] == j and self.engine.track_rack(t.id) is ent[1]:
                upto[t.id] = j
        quick = [t for t in need if t.id in upto]
        fresh = {t.id for t in need if t.id not in upto}

        def job(task):
            try:
                if quick:
                    self._live_preview(p, quick, pos, loop, cancel, upto)
                for t in need:
                    task.report(f"Updating {t.name}…", 0)
                    p.live_input(t, cancel=cancel.is_set)
                if rendered:
                    p.render_tracks(rendered, cancel=cancel.is_set,workers=1 if held else 2)
                if stale_sends:
                    contrib = {t.id: t for n in stale_sends for t in p.send_contributors(n)}
                    p.render_tracks([t for t in contrib.values() if not p.is_render_fresh(t)], cancel=cancel.is_set)
                    for n in stale_sends:
                        task.report(f"Updating {n} bus…", 0)
                        p.render_send(n, cancel=cancel.is_set)
                return gen
            except InterruptedError:
                return None

        def done(g):
            if g is None or g != self._live_gen:
                return
            self._live_cancel = None
            if self.engine.playing and self._live_mode():
                for tid in fresh:                  # these switch from a render to a live rack now
                    racks.pop(tid, None)
                self.engine.set_tracks(self._engine_tracks(render=False))
            self.state.status.emit("Updated")

        def err(tb):
            if gen == self._live_gen:
                self._live_cancel = None
            self._error(tb)

        run_task(job, done, err, lambda m, f: self.state.status.emit(m))

    def _live_preview(self, p, stale, pos, loop, cancel, upto=None):
        """Process the audio just after the playhead and splice it into playback (runs on a worker thread).
        Keeps going a few seconds at a time until it is far enough ahead that the exact render will finish
        before playback catches up."""
        sr = p.sr
        tracks = [t for t in stale if t.clips and p.can_preview(t)]
        if not tracks:
            return
        fade = int(0.012 * sr)
        lead = int(0.35 * sr)                # by the time the first piece is ready, playback has moved on
        # Only the bounds are needed here. Each window reads its own audio and pre-roll.
        song_end = max(t.end + p.track_tail(t) for t in tracks)
        total = sum(t.end - min((c.start for c in t.clips), default=0) for t in tracks) / sr
        if loop and loop[1] - loop[0] > sr:
            l0, l1 = int(loop[0]), int(loop[1])
            start = min(max(pos, l0), l1)
            spans = [(start + lead, l1), (l0, min(l1, start + lead))]   # rest of the loop, then its start
            check_ahead = False                                         # loops are short: cover all of it
        else:
            spans = [(pos + lead, song_end)]
            check_ahead = True
        work = {}                            # track id -> [offset, array the engine is playing]
        rate = None                          # seconds of compute per second of audio
        for a, b in spans:
            cur, size = a, int(2.0 * sr)     # small first piece = fastest first sound
            while cur < b:
                if cancel.is_set():
                    raise InterruptedError
                end = min(b, cur + size)
                t0 = time.perf_counter()
                for t in tracks:
                    res = p.render_track_window(t, cur, end, cancel=cancel.is_set,
                                                upto=None if upto is None else upto.get(t.id))
                    if res is not None and not cancel.is_set():
                        self._splice_live(t.id, res[0], res[1], work, fade)
                r = (time.perf_counter() - t0) / max(1e-3, (end - cur) / sr)
                rate = r if rate is None else 0.5 * rate + 0.5 * r
                if end >= b:
                    break
                cur = end - 2 * fade                     # overlap so pieces cross-fade into each other
                size = int(6.0 * sr)
                if check_ahead:
                    # the exact render runs the same chain over whole tracks (without the pre-roll overhead):
                    # stop once we're further ahead of the playhead than that will take, plus a margin
                    ahead = (cur - max(0, int(self.engine.pos))) / sr
                    if ahead > rate * total * 0.75 * 1.25 + 3.0:
                        return

    def _splice_live(self, tid, abs0, y, work, fade):
        """Write y (absolute start abs0) into the track's playing audio with short cross-fades."""
        w = work.get(tid)
        fresh = w is None
        if fresh:
            cur = self.engine.track_data(tid)
            if cur is None:
                return
            a = np.asarray(cur[1], np.float32)
            a = a.copy() if a.ndim == 2 and len(a) else np.zeros((0, 2), np.float32)
            w = work[tid] = [int(cur[0]), a]
        off, arr = w
        i0 = abs0 - off
        if i0 < 0:                                       # piece starts before the old audio: make room
            arr = np.vstack([np.zeros((-i0, 2), np.float32), arr])
            off += i0
            i0 = 0
            fresh = True
        i1 = i0 + len(y)
        if i1 > len(arr):
            arr = np.vstack([arr, np.zeros((i1 - len(arr), 2), np.float32)])
            fresh = True
        n = len(y)
        f = min(fade, n // 4)
        new = y.copy()
        if f > 0:
            r = np.linspace(0.0, 1.0, f, dtype=np.float32)[:, None]
            new[:f] = arr[i0:i0 + f] * (1 - r) + new[:f] * r            # fade in from what's there
            new[n - f:] = new[n - f:] * (1 - r) + arr[i1 - f:i1] * r    # and back out to the old audio
        arr[i0:i1] = new                                 # ahead of the playhead, so safe to write in place
        w[0], w[1] = off, arr
        if fresh:
            self.engine.replace_track_data(tid, off, arr)

    # ================================================================== editing
    def _update_undo(self):
        u = self.state.undo
        self.a_undo.setEnabled(bool(u and u.can_undo()))
        self.a_redo.setEnabled(bool(u and u.can_redo()))
        self.a_redo2.setEnabled(self.a_redo.isEnabled())
        self.a_undo.setText(f"Undo {u.undo[-1][0]}" if u and u.undo else "Undo")
        self.a_redo.setText(f"Redo {u.redo[-1][0]}" if u and u.redo else "Redo")
        self._update_title()

    def _after_undo(self, label):
        if label and self.state.undo.restored_version:
            if self.engine.playing or self.engine.take_audition is not None:
                self.stop()
            self.state.project_replaced.emit()
        if label:
            self.state.status.emit(f"{label} undone/redone")
        # Restoring a snapshot recreates tracks and clips. Never leave the next
        # edit pointing at a removed duplicate or a track that no longer exists.
        tracks = self.state.project.tracks
        if self.state.current_track not in {t.id for t in tracks}:
            self.state.set_current_track(tracks[0].id if tracks else None)
        self.state.selected_clips.intersection_update(c.id for t in tracks for c in t.clips)
        if self.state.sel_tracks:
            self.state.sel_tracks.intersection_update(t.id for t in tracks)
            if not self.state.sel_tracks:
                self.state.sel_end = self.state.sel_start
        self.state.selection_changed.emit()
        self.timeline.rebuild()
        if self.engine.loop != self.state.project.loop:
            self._loop_changed()
        self.fx.refresh()
        self.breaths.refresh()
        self.auto.sync()
        self.mixer.rebuild()
        self.state.modified()
        if getattr(self.engine, "playing", False) and self.engine.master_buffer is None:
            if self.ab_dry:
                self._load_engine()
            else:
                self.engine.master_gain = float(dsp.db_to_lin(self.state.project.master_volume_db))
                self._send_params_to_engine()
                if not tracks:
                    self.engine.set_tracks([])
        self._update_undo()

    def undo(self):
        if self._typing():
            w = QApplication.focusWidget()
            if hasattr(w, "undo"):
                w.undo()
            return
        if getattr(self.engine, "recording", False) or getattr(self, "_busy", False):
            self.state.status.emit("Stop recording or preparation before undoing a project edit.")
            return
        if self.state.undo and self.state.undo.can_undo():
            self._after_undo(self.state.undo.do_undo())

    def redo(self):
        if self._typing():
            w = QApplication.focusWidget()
            if hasattr(w, "redo"):
                w.redo()
            return
        if getattr(self.engine, "recording", False) or getattr(self, "_busy", False):
            self.state.status.emit("Stop recording or preparation before redoing a project edit.")
            return
        if self.state.undo and self.state.undo.can_redo():
            self._after_undo(self.state.undo.do_redo())

    def _sel_clips(self):
        p = self.state.project
        out = []
        for t in p.tracks:
            for c in t.clips:
                if c.id in self.state.selected_clips:
                    out.append((t, c))
        return out

    def copy(self):
        if self._typing():
            w = QApplication.focusWidget()
            if hasattr(w, "copy"):
                w.copy()
            return
        p = self.state.project
        groups = {}
        if self.state.has_range:
            a, b = self.state.range()
            groups = {t.id: copy_range(p, t, a, b) for t in self.state.target_tracks()}
        elif self.state.selected_clips:
            cl = self._sel_clips()
            base = min((c.start for _, c in cl), default=0)
            for t, c in cl:
                nc = copy.deepcopy(c)
                nc.start = c.start - base
                groups.setdefault(t.id, []).append(nc)
        count = sum(map(len, groups.values()))
        if not count:
            self.state.status.emit("Select clips or a range containing audio first")
            return False
        self.state.clipboard = groups
        self.state.status.emit(f"Copied {count} clip piece(s) from {len(groups)} track(s)")
        return True

    def cut(self):
        if self._typing():
            w = QApplication.focusWidget()
            if hasattr(w, "cut"):
                w.cut()
            return
        if self.copy():
            self.delete()

    def paste(self):
        if self._typing():
            w = QApplication.focusWidget()
            if hasattr(w, "paste"):
                w.paste()
            return
        p = self.state.project
        groups = self.state.clipboard
        if not groups:
            self.state.status.emit("Copy some audio in this project first")
            return
        # A single lane follows the destination. Multi-track edits retain their
        # original routing and relative timing, including gaps before a take.
        targets = [(p.track(self.state.current_track if len(groups) == 1 else tid), clips)
                   for tid, clips in groups.items() if clips]
        if any(t is None for t, _ in targets):
            self.state.status.emit("Select a track to paste" if len(groups) == 1 else
                                   "A copied track is missing. Restore it or copy again.")
            return
        self.state.push_undo("Paste")
        added = set()
        for t, clips in targets:
            added.update(c.id for c in paste(p, t, clips, self.state.playhead))
        self.state.sel_end = self.state.sel_start
        self.state.sel_tracks.clear()
        self.state.selected_clips = added
        self.state.selection_changed.emit()
        self.state.modified([t.id for t, _ in targets])
        self.state.status.emit(f"Pasted onto {len(targets)} track(s)")

    def delete(self, ripple=False):
        if self._typing():
            w = QApplication.focusWidget()
            if isinstance(w, QLineEdit):
                w.del_()
            return
        p = self.state.project
        if self.state.has_range:
            tracks = self.state.target_tracks()
            a, b = self.state.range()
            if not any(c.end > a and (ripple or c.start < b) for t in tracks for c in t.clips):
                return
            self.state.push_undo("Ripple delete" if ripple else "Delete")
            delete_range(p, tracks, a, b, ripple)
            self.state.sel_end = self.state.sel_start
            self.state.modified([t.id for t in tracks])
        elif ripple:
            self.state.status.emit("Drag a time range to close the gap")
            return
        elif (clips := self._sel_clips()):
            self.state.push_undo("Delete clip")
            ids = set()
            for t, c in clips:
                t.clips.remove(c)
                ids.add(t.id)
            self.state.modified(list(ids))
        self.state.selected_clips.clear()
        self.state.selection_changed.emit()

    def split(self):
        if self._typing("s"):
            return
        p = self.state.project
        pos = self.state.playhead
        targets = self._sel_clips() if self.state.selected_clips else [
            (t, c) for t in self.state.target_tracks() for c in t.clips]
        targets = [(t, c) for t, c in targets if c.start < pos < c.end]
        if not targets:
            self.state.status.emit("Move the playhead inside the clip to split it")
            return
        self.state.push_undo("Split")
        for t, c in targets:
            split_clip(p, t, c, pos)
        self.state.modified(list({t.id for t, _ in targets}))

    def trim(self):
        if not self.state.has_range:
            return
        p = self.state.project
        tracks = self.state.target_tracks()
        a, b = self.state.range()
        if not any(c.start < a or c.end > b for t in tracks for c in t.clips):
            return
        self.state.push_undo("Trim")
        trim_to_range(p, tracks, a, b)
        self.state.modified([t.id for t in tracks])
        self.deselect()

    def duplicate_clip(self):
        cl = self._sel_clips()
        if not cl:
            return
        self.state.push_undo("Duplicate clip")
        new_ids = set()
        span = max(c.end for _, c in cl) - min(c.start for _, c in cl)
        for t, c in cl:
            nc = copy.deepcopy(c)
            nc.id = uid()
            nc.start += span
            t.clips.append(nc)
            new_ids.add(nc.id)
        self.state.selected_clips = new_ids
        self.state.sel_end = self.state.sel_start
        self.state.selection_changed.emit()
        self.state.modified(list({t.id for t, _ in cl}))

    def nudge(self, ms):
        cl = self._sel_clips()
        if not cl:
            return
        p = self.state.project
        delta = max(-min(c.start for _, c in cl), int(ms / 1000 * p.sr))
        if not delta:
            return
        self.state.push_undo("Nudge")
        for t, c in cl:
            c.start += delta
        self.state.modified(list({t.id for t, _ in cl}))

    def select_all(self):
        if self._typing():
            w = QApplication.focusWidget()
            if hasattr(w, "selectAll"):
                w.selectAll()
            return
        p = self.state.project
        self.state.sel_start, self.state.sel_end = 0, p.length
        self.state.selected_clips.clear()
        self.state.sel_tracks = {t.id for t in p.tracks}
        self.state.selection_changed.emit()

    def deselect(self):
        self.state.sel_end = self.state.sel_start
        self.state.selected_clips.clear()
        self.state.sel_tracks.clear()
        self.state.selection_changed.emit()

    def _update_sel(self):
        p = self.state.project
        if p and self.state.has_range:
            a, b = self.state.range()
            self.sel_lbl.setText(f"Selection {fmt_time(a, p.sr)} – {fmt_time(b, p.sr)}  ({(b - a) / p.sr:.2f}s)")
        elif self.state.selected_clips:
            self.sel_lbl.setText(f"{len(self.state.selected_clips)} clip(s) selected")
        else:
            self.sel_lbl.setText("")
        self.timeline.lanes.invalidate()

    # ================================================================== process (destructive)
    def _targets(self):
        """-> list of (track, start, end) to process."""
        p = self.state.project
        if self.state.has_range:
            a, b = self.state.range()
            return [(t, a, b) for t in self.state.target_tracks()]
        if self.state.selected_clips:
            return [(t, c.start, c.end) for t, c in self._sel_clips()]
        return []

    def _process_targets(self):
        if self.state.has_range:
            return [(t, a, b, None) for t, a, b in self._targets()
                    if any(c.start < b and c.end > a for c in t.clips)]
        # Distinct clips can occupy the same time on a lane. Only process each
        # selected clip once, even when another take spans the same samples.
        return [(t, c.start, c.end, {c.id}) for t, c in self._sel_clips()]

    def _process(self, label, fn, xf=5.0):
        tg = self._process_targets()
        if not tg:
            self.state.status.emit("Select a range (drag on a track) or a clip first")
            return
        p = self.state.project
        self.state.push_undo(label)
        for t, a, b, ids in tg:
            process_range(p, t, a, b, fn, label.replace(" ", "_").lower(), xf, clip_ids=ids)
        self.state.modified(list({t.id for t, *_ in tg}))
        self.state.status.emit(f"{label} applied")

    def _process_bg(self, label, fn2, *, with_position=False, stretch_clips=None, clip_edits=None,
                    still_current=None, on_applied=None):
        """Render private replacements on the worker. Publish one validated edit on the UI thread."""
        from ..core.project import AudioPool
        selected = clip_edits if clip_edits is not None else stretch_clips
        tg = (self._process_targets() if selected is None else
              [(t, c.start, c.end, {c.id}) for t, c in selected])
        if not tg:
            self.state.status.emit("Select a range (drag on a track) or a clip first")
            return
        p = self.state.project
        pending = [(t, c, copy.copy(c), a, b) for t, a, b, ids in tg for c in t.clips
                   if c.start < b and a < c.end and (ids is None or c.id in ids)]
        if not pending:
            return
        # Share immutable source samples, never clip objects or live pool/cache indexes.
        staged = copy.copy(p)
        staged._render_cache, staged._final_cache = {}, {}
        staged.pool = AudioPool(staged)
        originals = {before.file_id for _, _, before, _, _ in pending}
        staged.pool.files = {fid: p.pool.files[fid] for fid in originals if fid in p.pool.files}
        staged.pool.cache = {fid: p.pool.cache[fid] for fid in originals if fid in p.pool.cache}
        self.state.status.emit(f"{label}…")

        def discard():
            # Only this worker's exclusively-created, unpublished WAVs.
            for fid in staged.pool.files.keys() - originals:
                try:
                    os.remove(staged.pool.path(fid))
                except OSError:
                    pass

        def job(task):
            result = []
            try:
                for track, _, before, a, b in pending:
                    if getattr(task, "cancelled", False):
                        raise InterruptedError()
                    edited = copy.copy(before)
                    if clip_edits is not None:
                        # A clip-aware edit reads the immutable source and can
                        # return None for a silent or otherwise unchanged take.
                        output = fn2(staged.pool.get(before.file_id), staged.sr, before)
                        if output is not None:
                            edited.file_id = staged.pool.add_array(output, f"{before.name}_{label}")
                    elif stretch_clips is None:
                        lane = copy.copy(track)
                        lane.clips = [edited]
                        process_range(staged, lane, a, b, lambda seg, *pos: fn2(seg.copy(), staged.sr, *pos),
                                      label.replace(" ", "_").lower(), pass_pos=with_position)
                    else:
                        data = staged.pool.get(before.file_id)[before.src_in:before.src_in + before.length]
                        output = fn2(data.copy(), staged.sr)
                        edited.file_id = staged.pool.add_array(output, f"{before.name}_stretch")
                        edited.src_in, edited.length = 0, len(output)
                        edited.fade_in = min(edited.fade_in, edited.length // 2)
                        edited.fade_out = min(edited.fade_out, edited.length // 2)
                        edited.fade_in_curve = edited.fade_out_curve = None
                    result.append(edited)
            except Exception:
                discard()
                raise
            return result

        def finished(result):
            if (self.state.project is not p or p.folder != staged.folder or p.sr != staged.sr
                    or (still_current is not None and not still_current())
                    or any(p.track(t.id) is not t or c != before or not any(k is c for k in t.clips)
                           for t, c, before, _, _ in pending)):
                discard()
                self.state.status.emit(f"{label} skipped because the song or selected audio changed.")
                return
            if all(before.file_id == edited.file_id for (_, _, before, _, _), edited in zip(pending, result)):
                self.state.status.emit(f"{label} made no audio changes.")
                return
            self.state.push_undo(label)
            for (_, clip, _, _, _), edited in zip(pending, result):
                fid = edited.file_id
                if fid == clip.file_id:
                    continue
                p.pool.files[fid] = staged.pool.files[fid]
                p.pool.cache[fid] = staged.pool.cache[fid]
                clip.file_id, clip.src_in, clip.length = fid, edited.src_in, edited.length
                clip.fade_in, clip.fade_out = edited.fade_in, edited.fade_out
                clip.fade_in_curve, clip.fade_out_curve = edited.fade_in_curve, edited.fade_out_curve
            self.state.modified(list({t.id for t, *_ in tg}))
            self.state.status.emit(f"{label} applied")
            if on_applied is not None:
                on_applied()

        run_task(job, finished, self._error)

    def _apply_effect_destructive(self, inst):
        from ..core.effects import REGISTRY
        p = self.state.project
        name = REGISTRY[inst["id"]].name
        ctx = p.ctx()
        self._process_bg(name, lambda seg, sr, start: process_chain(seg, sr, [inst], ctx, start=start),
                         with_position=True)

    def p_amplify(self):
        db, ok = QInputDialog.getDouble(self, "Amplify", "Gain (dB):", 3.0, -48, 24, 1)
        if ok:
            g = float(dsp.db_to_lin(db))
            self._process(f"Amplify {db:+.1f} dB", lambda a: a * g)

    def p_lufs(self):
        v, ok = QInputDialog.getDouble(self, "Normalize to loudness", "Target (LUFS):", -16.0, -36, -5, 1)
        if ok:
            self._process_bg("Match loudness", lambda a, sr: a * dsp.db_to_lin(v - analysis.integrated_lufs(a, sr))
                             if analysis.integrated_lufs(a, sr) > -69 else a)

    def p_capture_noise(self):
        tg = self._targets()
        if not tg:
            self.state.status.emit("Select a bit of background noise (no voice) first")
            return
        t, a, b = tg[0]
        p = self.state.project
        off, dry = p.render_track_dry(t, a, b)
        self.noise_profile = dsp.capture_noise_profile(dry, p.sr)
        self.state.status.emit("Noise print captured - now select the vocal and run Noise reduction")

    def p_noise(self):
        amt, ok = QInputDialog.getDouble(self, "Noise reduction", "Reduction (dB):", 12.0, 1, 40, 1)
        if not ok:
            return
        prof = self.noise_profile
        self._process_bg("Noise reduction", lambda a, sr: dsp.noise_reduction(a, sr, amt, 1.5, prof))

    def p_pitch(self):
        st, ok = QInputDialog.getDouble(self, "Pitch shift", "Semitones:", 0.0, -12, 12, 2)
        if ok and st:
            self._process_bg(f"Pitch {st:+.2f} st", lambda a, sr: pitch_mod.pitch_shift_vocal(a, sr, st))

    def p_stretch(self):
        cl = self._sel_clips()
        if not cl:
            self.state.status.emit("Select a clip to time-stretch")
            return
        pct, ok = QInputDialog.getDouble(self, "Time stretch", "New length (% of original):", 100.0, 25, 400, 1)
        if not ok or pct == 100:
            return
        self._process_bg("Time stretch", lambda a, sr: dsp.time_stretch(a, sr, 100.0 / pct), stretch_clips=cl)

    # ================================================================== tracks
    def add_track(self, kind, role="Lead"):
        p = self.state.project
        self.state.push_undo("Add track")
        n = sum(1 for t in p.tracks if t.kind == kind) + 1
        name = "Beat" if kind == "beat" else (f"{role} {n}" if role != "Lead" else f"Lead Vocal {n}")
        t = p.add_track(name, kind, role)
        self.state.tracks_changed.emit()
        self.state.set_current_track(t.id)

    def _cur(self):
        p = self.state.project
        return p.track(self.state.current_track) if p and self.state.current_track else None

    def freeze_track(self):
        track = self._cur()
        if not track or track.kind == "reference":
            return
        self.state.push_undo("Unfreeze track" if track.frozen else "Freeze track")
        track.frozen = not track.frozen
        self.state.modified([track.id])
        self.state.tracks_changed.emit()
        state = "Frozen for playback" if track.frozen else "Track inserts unfrozen"
        self.state.status.emit(f"{state} · {track.name}")

    def delete_track(self):
        t = self._cur()
        if not t:
            return
        if (self.engine.recording or self._busy) and (
                t is self.rec_track or any(t is v for v in getattr(self, "_rec_tracks", {}).values())):
            self.state.status.emit("Stop recording before deleting a recording lane.")
            return
        if t.clips and QMessageBox.question(self, APP_NAME, f"Delete track '{t.name}'?") != QMessageBox.Yes:
            return
        self.state.push_undo("Delete track")
        p = self.state.project
        i = p.tracks.index(t)
        p.tracks.remove(t)
        self.state.current_track = p.tracks[min(i, len(p.tracks) - 1)].id if p.tracks else None
        self.state.tracks_changed.emit()
        self.state.modified()

    def duplicate_track(self, role=None):
        t = self._cur()
        if not t:
            return None
        p = self.state.project
        self.state.push_undo("Duplicate track")
        from ..core.project import Track
        nt = Track.from_dict(copy.deepcopy(t.to_dict()))
        nt.id = uid()
        nt.recording_person, nt.input_printed = "", False
        for c in nt.clips:
            c.id = uid()
        for e in nt.fx:
            e["uid"] = uid()[:10]
        nt.name = f"{t.name} copy"
        nt.armed = False
        p.tracks.insert(p.tracks.index(t) + 1, nt)
        self.state.tracks_changed.emit()
        self.state.set_current_track(nt.id)
        self.state.modified([nt.id])
        return nt

    def instant_double(self):
        t = self._cur()
        if not t or t.kind != "vocal" or not t.clips:
            self.state.status.emit("Select a vocal track with a take first")
            return
        nt = self.duplicate_track()
        if nt is None:
            return
        nt.name = f"{t.name} (double)"
        nt.role = "Double"
        nt.volume_db = t.volume_db - 8.0
        nt.pan = -0.3 if t.pan >= 0 else 0.3
        nt.fx = presets.style_chain("Doubles / Stacks")
        nt.fx.insert(len(nt.fx) - 1, new_instance("pitch_shift", cents=-7.0, semitones=0.0))
        sr = self.state.project.sr
        for c in nt.clips:
            c.start += int(0.012 * sr)
        self.state.tracks_changed.emit()
        self.state.modified([nt.id])
        self.state.status.emit("Instant double made. A real second take always sounds better if you have time!")

    def instant_stereo_stack(self):
        t = self._cur()
        if not t or t.kind != "vocal" or not t.clips:
            self.state.status.emit("Select a vocal track with a take first")
            return
        p = self.state.project
        self.state.push_undo("Make L/R stereo double stack")
        sr = p.sr
        idx = p.tracks.index(t) + 1
        created = []
        for offset_i, (side, pan, ms_shift, cents) in enumerate((("L", -0.35, 10.0, -6.0), ("R", 0.35, 16.0, 6.0))):
            nt = copy.deepcopy(t)
            nt.id = uid()
            nt.recording_person, nt.input_printed = "", False
            nt.name = f"{t.name} (Double {side})"
            nt.role = "Double"
            nt.armed = False
            nt.volume_db = float(np.clip(t.volume_db - 8.5, -24.0, 6.0))
            nt.pan = pan
            nt.fx = presets.style_chain("Doubles / Stacks")
            nt.fx.insert(max(0, len(nt.fx) - 1), new_instance("pitch_shift", cents=cents, semitones=0.0))
            nt.sends = dict(nt.sends or {"reverb": -60.0, "delay": -60.0})
            nt.sends["reverb"] = -12.0
            for c in nt.clips:
                c.id = uid()
                c.start += int(ms_shift / 1000.0 * sr)
            p.tracks.insert(idx + offset_i, nt)
            created.append(nt)
        self.state.tracks_changed.emit()
        self.state.modified([nt.id for nt in created])
        self.state.track_modified.emit("__send__")
        self.state.status.emit(f"Created L/R stereo double stack for {t.name} (-35% L / +35% R)")

    def bounce(self):
        t = self._cur()
        if not t:
            return
        p = self.state.project
        self.state.push_undo("Bounce")
        self.state.status.emit(f"Bouncing {t.name}…")

        def job(task):
            return p.render_track(t)

        def done(_):
            nt = bounce_track(p, t)
            t.mute = True
            self.state.tracks_changed.emit()
            self.state.modified([nt.id, t.id])
            self.state.status.emit(f"Bounced to '{nt.name}' (original muted)")

        run_task(job, done, self._error)

    def move_track(self, d):
        t = self._cur()
        p = self.state.project
        if not t:
            return
        i = p.tracks.index(t)
        j = i + d
        if 0 <= j < len(p.tracks):
            self.state.push_undo("Move track")
            p.tracks[i], p.tracks[j] = p.tracks[j], p.tracks[i]
            self.state.tracks_changed.emit()

    # ================================================================== clip context menu
    def _clip_menu(self, gpos, track, clip, s):
        m = QMenu(self)
        p = self.state.project
        a, b = self.state.range()
        if track is not None and track.kind == "vocal" and a <= s < b:
            m.addAction("Record selection on this lane", lambda: self.record_selection(track))
            m.addSeparator()
        if clip is not None:
            m.addAction("Split here", lambda: (self.state.push_undo("Split"), split_clip(p, track, clip, s),
                                               self.state.modified([track.id])))
            m.addAction("Use this take (bring to front)", lambda: self._z(track, clip, True))
            if track.kind == "vocal":
                m.addAction("Compare takes here", lambda: self.open_take_comparison(track, clip, s))
                if not clip.muted and clip.length > 0:
                    m.addAction("Quantize vocal phrases…", lambda: self.quantize(track=track, clip=clip))
            m.addAction("Send to back", lambda: self._z(track, clip, False))
            m.addAction("Unmute clip" if clip.muted else "Mute clip", lambda: self._clip_set(track, clip, muted=not clip.muted))
            m.addAction("Clip gain…", lambda: self._clip_gain(track, clip))
            m.addAction("Rename…", lambda: self._clip_rename(track, clip))
            m.addAction("Duplicate", lambda: (self.state.selected_clips.clear(), self.state.selected_clips.add(clip.id),
                                              self.duplicate_clip()))
            m.addAction("Quick fades (10 ms)", lambda: self._clip_set(track, clip, fade_in=int(0.01 * p.sr),
                                                                       fade_out=int(0.01 * p.sr)))
            m.addSeparator()
            m.addAction("Find breaths in this track", lambda: (self._show_tab(self.breaths), self.breaths.detect()))
            if track.kind == "vocal" and not clip.muted and clip.length > 0:
                m.addAction("Add delay throw on this clip", lambda: (
                    self.state.selected_clips.clear(), self.state.selected_clips.add(clip.id),
                    self.state.set_current_track(track.id), self.add_throw("delay")))
            m.addAction("Analyze pitch / key of this clip", lambda: (self.state.selected_clips.clear(),
                                                                     self.state.selected_clips.add(clip.id),
                                                                     self._show_tab(self.pitch), self.pitch.analyze()))
            m.addSeparator()
            m.addAction("Delete clip", lambda: (self.state.push_undo("Delete clip"), track.clips.remove(clip),
                                                self.state.modified([track.id])))
        else:
            m.addAction("Paste here", lambda: (self.state.set_playhead(s), self.paste()))
            m.addAction("Import audio here…", lambda: self._import_here(track, s))
            m.addAction("Add marker here", lambda: (self.state.set_playhead(s), self.markers.add()))
        if track is not None:
            m.addSeparator()
            m.addAction("Edit effects (FX Rack)", lambda: self._show_tab(self.fx))
            m.addAction("Bounce track (print FX)", self.bounce)
            if track.kind == "vocal":
                m.addAction("Make instant double", self.instant_double)
                m.addAction("Make L/R stereo double stack", self.instant_stereo_stack)
                m.addAction("Run Vocal Check on this track", lambda: (
                    self.state.set_current_track(track.id), self._show_tab(self.vocal_check), self.vocal_check.run()))
                m.addAction("Vocal throws…", self.edit_throws)
        try:
            m.exec(gpos)
        finally:
            # Action callbacks may hold tracks and their old audio pools.
            m.deleteLater()

    def _import_here(self, track, s):
        paths, _ = QFileDialog.getOpenFileNames(self, "Import audio", "", AUDIO_FILTER)
        if paths:
            if track is not None and track.kind == "beat":
                self._import_beat_file(paths[0])
            else:
                self._import_vocals(paths, track, s)

    def _z(self, track, clip, front):
        self.state.push_undo("Change take")
        track.clips.remove(clip)
        if front:
            track.clips.append(clip)
        else:
            track.clips.insert(0, clip)
        self.state.modified([track.id])

    def _clip_set(self, track, clip, **kw):
        self.state.push_undo("Edit clip")
        for k, v in kw.items():
            setattr(clip, k, v)
            if k in ("fade_in", "fade_out"):
                setattr(clip, k + "_curve", None)
        self.state.modified([track.id])

    def _clip_gain(self, track, clip):
        v, ok = QInputDialog.getDouble(self, "Clip gain", "Gain (dB):", clip.gain_db, -48, 24, 1)
        if ok:
            self._clip_set(track, clip, gain_db=v)

    def _clip_rename(self, track, clip):
        v, ok = QInputDialog.getText(self, "Rename clip", "Name:", text=clip.name)
        if ok:
            self._clip_set(track, clip, name=v)

    # ================================================================== export
    def export_mix(self):
        p = self.state.project
        if not p.length:
            QMessageBox.information(self, APP_NAME, "Nothing to export yet.")
            return
        with temporary_dialog(ExportDialog(p, self.state.has_range, self)) as d:
            if not d.exec():
                return
            path = d.path.text()
            rng = d.range.currentText()
            write_mix = d.mixdown.isChecked()
            write_show = d.show_mix.isChecked()
            master = (write_mix or write_show) and d.master.isChecked()
            start, end = 0, p.mix_end(master=master)
            if rng == "Selection":
                start, end = self.state.range()
            elif rng == "Loop region" and p.loop:
                start, end = p.loop
            master_fx = copy.deepcopy(p.master_fx) if master else []
            m = next((e for e in master_fx if e["id"] == "mastering" and e.get("enabled", True)), None)
            if m:
                m["params"]["target_lufs"] = d.lufs.value()
            bd = d.bit_depth()
            ceiling = d.peak.currentData()
            stems, dry_stems = d.stems.isChecked(), d.dry_stems.isChecked()
            stem_depth = d.stem_depth.currentData()
        show_path = delivery.show_mix_path(path)
        prog = QProgressDialog("Rendering…", "Cancel", 0, 100, self)
        prog.setWindowModality(Qt.WindowModal)
        prog.setMinimumDuration(0)
        prog.setValue(1)

        def job(task):
            cancel = lambda: task.cancelled
            staging = (delivery.stage_stems(path, p, start, end, processed=stems, dry=dry_stems,
                                            bit_depth=stem_depth, cancel=cancel, report=task.report)
                       if stems or dry_stems else nullcontext())
            with staging as pack:
                report = None
                show_report = None
                if write_mix:
                    mix = p.mixdown(start, end, master, lambda n, f, s: task.report(f"{n}: {s}", 0.25 + 0.45 * f),
                                    cancel, master_fx=master_fx)
                    report = delivery.write_mix(path, mix, p.sr, bd, ceiling, cancel, task.report)
                if write_show:
                    task.report("Rendering Show Mix (no lead)…", 0.75)
                    smix = p.mixdown(start, end, master, cancel=cancel, master_fx=master_fx, exclude_roles={"Lead"})
                    show_report = delivery.write_mix(show_path, smix, p.sr, bd, ceiling, cancel, task.report)
                if not write_mix and not write_show and cancel():
                    raise InterruptedError()
                try:
                    folder = pack.publish() if pack else None
                except OSError as exc:
                    if report is not None:
                        raise OSError(f"Mixdown saved to {path}. Could not publish the stem pack: {exc}") from exc
                    raise
                return report, show_report, folder, pack.count if pack else 0

        def done(res):
            prog.close()
            prog.deleteLater()
            report, show_report, folder, count = res
            text = []
            if report is not None:
                if self.state.project is p:
                    try:
                        self.save_version(f"Exported {os.path.basename(path)}", auto=True)
                    except Exception:
                        pass
                text.extend([path, "", "Measured file", f"{report['sample_rate']:,} Hz · {report['seconds']:.2f} s",
                             f"{report['lufs']:.1f} LUFS · {report['true_peak']:.1f} dBTP"])
                if report["gain_db"]:
                    text.append(f"Peak protection lowered the mix by {abs(report['gain_db']):.2f} dB.")
                text.extend(["", delivery.format_report(report)])
            if show_report is not None:
                text.extend(["", f"Show Mix (no lead): {show_path}",
                             f"{show_report['lufs']:.1f} LUFS · {show_report['true_peak']:.1f} dBTP"])
            if folder:
                text.extend([f"{count} {'stem' if count == 1 else 'stems'} exported", folder])
            QMessageBox.information(self, APP_NAME, "\n".join(text))
            P.open_path(folder or os.path.dirname(os.path.abspath(path)))

        def progress(msg, f):
            if task.cancelled:
                return
            prog.setLabelText(msg)
            prog.setValue(int(5 + 90 * f))

        def err(tb):
            prog.close()
            prog.deleteLater()
            self._error(tb)

        task = run_task(job, done, err, progress, on_interrupted=prog.deleteLater)
        prog.canceled.connect(lambda: setattr(task, "cancelled", True))

    def export_audition(self):
        p = self.state.project
        if not p.length:
            QMessageBox.information(self, APP_NAME, "Nothing to export yet.")
            return
        with temporary_dialog(AuditionDialog(p, self)) as d:
            if not d.exec():
                return
            out, mode, br, open_after = d.dir.text(), d.mode(), d.breaths.isChecked(), d.open_after.isChecked()
        self.state.status.emit("Writing Audition session…")

        def job(task):
            return audition.export_session(p, out, mode, br, lambda m: task.report(m))

        def done(path):
            self._last_sesx = path
            self.state.status.emit(f"Audition session written: {path}")
            if open_after and not audition.open_in_audition(path):
                QMessageBox.information(self, APP_NAME, f"Session saved to:\n{path}")

        run_task(job, done, self._error, lambda m, f: self.state.status.emit(m))

    def open_in_audition(self):
        path = getattr(self, "_last_sesx", None)
        if not path:
            self.export_audition()
            return
        audition.open_in_audition(path)

    # ================================================================== misc
    def _automatch(self):
        self._show_tab(self.auto)
        p = self.state.project
        if not any(t.clips for t in p.vocal_tracks()):
            self.state.status.emit("Record or import some vocals first")
            return
        self.auto.match()

    def _show_tab(self, w):
        self.right.show()
        self.tabs.set_collapsed(False)
        self.tabs.setCurrentWidget(w)

    def audio_settings(self):
        with temporary_dialog(AudioSettingsDialog(self.engine, self, default_sr=self.default_sr)) as d:
            if d.exec():
                self.stop()
                d.apply()
                self.default_sr = d.sr.currentData()
                self.countin.setCurrentIndex(d.count_in.currentIndex())
                self.a_reduce_motion.setChecked(d.reduce_motion.isChecked())
                picked_theme = d.theme_box.currentData()
                if picked_theme and picked_theme != theme.current_theme():
                    self.set_theme(picked_theme)
                self._suggest_stage()
                self._update_welcome()
                self._update_audio_chip()
                self._update_input_meter()
                self.state.status.emit("Studio settings saved")

    def _html(self, title, html):
        mb = QMessageBox(self)
        mb.setWindowTitle(title)
        mb.setTextFormat(Qt.RichText)
        mb.setText(P.keys(html))
        with temporary_dialog(mb):
            mb.exec()

    def _error(self, tb):
        self.state.status.emit("Error - see details")
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(APP_NAME)
        last = tb.strip().splitlines()[-1] if tb else "Unknown error"
        box.setText(last)
        box.setDetailedText(tb)
        with temporary_dialog(box):
            box.exec()
