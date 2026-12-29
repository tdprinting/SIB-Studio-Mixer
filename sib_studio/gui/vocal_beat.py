"""Build an original beat around a vocal without switching away from the open song."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, QRectF, QPointF
from PySide6.QtGui import QColor, QPainter, QPen, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QDialog, QWidget, QFrame, QScrollArea, QVBoxLayout, QHBoxLayout, QGridLayout,
    QComboBox, QSpinBox, QDoubleSpinBox, QLabel, QPushButton, QFileDialog, QMessageBox, QProgressBar,
    QSizePolicy,
)

from . import theme, glass
from .beat_playback import BeatPlayback
from .workers import run_task
from ..core import vocal_fit, vocal_session as VS, vocal_source
from ..core.beatgen import engine as E, theory as T
from ..core.project import default_projects_dir


def _time(seconds):
    return f"{int(seconds // 60)}:{int(seconds % 60):02d}"


def _label(text="", name="paramLbl"):
    label = QLabel(text)
    label.setTextFormat(Qt.PlainText)
    label.setObjectName(name)
    return label


def _combo(label, items=()):
    widget = QComboBox()
    widget.setAccessibleName(label)
    widget.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    widget.setMinimumContentsLength(6)
    widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
    for text, value in items:
        widget.addItem(text, value)
    return widget


def _button(text, action, *, primary=False):
    button = QPushButton(text)
    button.setAutoDefault(False)
    if primary:
        button.setObjectName("primary")
    button.clicked.connect(action)
    return button


class VocalMap(QWidget):
    """Draw the performance envelope against the actual score and playback cursor."""
    seek = Signal(float)

    def __init__(self):
        super().__init__()
        self.setAccessibleName("Vocal energy and song sections. Click to seek.")
        self.setMinimumHeight(90)
        self.setMaximumHeight(146)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.PointingHandCursor)
        self.summary = self.backing = self.timing = None
        self._peaks = []
        self._markers = ()
        self.cursor = self.seconds = 0.

    def show_take(self, guide, backing=None, monitor=None, *, original=False):
        self.summary = guide.analysis if guide else None
        if backing is not self.backing:
            self._markers = E.section_markers(backing.song.plan) if backing else ()
        self.backing = backing
        self.timing = monitor.timing if monitor and not original else None
        self._peaks = []
        self.seconds = (len(monitor.audio)/backing.rate if backing else
                        self.summary.duration if self.summary else 0.)
        self.update()

    def mousePressEvent(self, event):
        if self.seconds and event.button() == Qt.LeftButton:
            fraction = (event.position().x()-10)/max(1, self.width()-20)
            self.seek.emit(max(0., min(.999, fraction))*self.seconds)

    def _envelope(self, width, scale):
        # Reuse the screen envelope while the playback cursor advances.
        if len(self._peaks) == width:
            return self._peaks
        peaks = [0.]*width
        pieces = self.timing.pieces if self.timing else ()
        piece = 0
        for i,v in enumerate(self.summary.envelope):
            t = i*self.summary.hop
            if pieces:
                while piece+1 < len(pieces) and pieces[piece+1].src <= t*self.backing.rate:
                    piece += 1
                t += (pieces[piece].start-pieces[piece].src)/self.backing.rate
            elif self.backing:
                t += self.backing.song.clock.pad
            px = int(t*scale/3)
            if 0 <= px < len(peaks):
                peaks[px] = max(peaks[px], v)
        self._peaks = peaks
        return peaks

    def paintEvent(self, event):
        w, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(theme.LINE), 1))
        p.setBrush(QColor(theme.SCREEN))
        p.drawRoundedRect(QRectF(.5,.5,w-1,h-1), 9,9)
        if not self.seconds:
            p.setPen(QColor(theme.MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "Choose a vocal track, a single clip or an audio file")
            return
        scale = (w-20)/self.seconds
        center = h*.57
        if self._markers:
            markers = self._markers
            for i,(t,label) in enumerate(markers):
                x = 10+t*scale
                end = 10+scale*markers[i+1][0] if i+1 < len(markers) else w-10
                color = QColor(theme.TEAL if label.startswith("Hook") else theme.BLUE)
                color.setAlpha(31 if i % 2 == 0 else 18)
                p.fillRect(QRectF(x,5,end-x,h-10), color)
                p.setPen(QPen(QColor(theme.LINE), 1))
                p.drawLine(QPointF(x,7),QPointF(x,h-7))
                if end-x > p.fontMetrics().horizontalAdvance(label)+10:
                    p.setPen(QColor(theme.TEXT))
                    p.drawText(QPointF(x+6,19),label)
        p.setPen(QPen(QColor(theme.LINE), 1))
        p.drawLine(QPointF(10,center),QPointF(w-10,center))
        peaks = self._envelope(max(1,(w-20)//3), scale)
        # The playhead crosses the envelope once. Reuse the pen on each
        # side rather than allocating a new one for every line at 25 Hz.
        current = None
        for i,v in enumerate(peaks):
            if v <= 0.:
                continue
            height = max(1., v*(h-39)*.5)
            color = theme.AMBER if i*3 < self.cursor*scale else theme.TEAL
            if color != current:
                p.setPen(QPen(QColor(color), 2., Qt.SolidLine, Qt.RoundCap))
                current = color
            p.drawLine(QPointF(10+3*i,center-height),QPointF(10+3*i,center+height))
        x = 10+self.cursor*scale
        p.setPen(QPen(QColor(theme.TEXT), 1.5))
        p.drawLine(QPointF(x,5),QPointF(x,h-5))


class VocalBeatDialog(QDialog):
    def __init__(self, panel):
        super().__init__(panel)
        self.setWindowTitle("Beat Maker · Build around a vocal")
        self.panel = panel
        self.project = panel.state.project
        self.engine = getattr(panel.win, "engine", None)
        self.source = self.guide = self.backing = self.preview = self.edit_plan = None
        self.open_path = None
        self._songs = []
        self._busy = self._closing = self._writing = False
        self._stream = self._player = self._after = self._task = None
        self._timer = QTimer(self)
        self._timer.setInterval(40)
        self._timer.timeout.connect(self._tick)
        self._position = 0.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)
        header = QHBoxLayout()
        title = _label("Build around a vocal", "quickLbl")
        title.setStyleSheet("font-size: 14pt; font-weight: 700;")
        header.addWidget(title)
        header.addStretch()
        self.current = _button("Current song", lambda: self.set_source(self.project))
        self.browse = _button("Open project or audio…", self._browse, primary=True)
        header.addWidget(self.current)
        header.addWidget(self.browse)
        layout.addLayout(header)
        self.scroll = scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        body = QVBoxLayout(inner)
        body.setContentsMargins(1, 0, 3, 0)
        body.setSpacing(8)
        scroll.setWidget(inner)
        layout.addWidget(scroll, 1)
        self.source_name = _label()
        self.source_name.setWordWrap(True)
        body.addWidget(self.source_name)
        chooser = QHBoxLayout()
        self.takes = _combo("Vocal track or clip")
        self.takes.currentIndexChanged.connect(self._reset)
        chooser.addWidget(self.takes, 1)
        self.analyze = _button("Analyze take", self._analyze)
        chooser.addWidget(self.analyze)
        body.addLayout(chooser)

        self.map = VocalMap()
        self.map.seek.connect(self._seek)
        body.addWidget(self.map, 1)
        self.info = _label()
        self.info.setWordWrap(True)
        body.addWidget(self.info)

        self.writer = QFrame()
        self.writer.setObjectName("glassCard")
        grid = QGridLayout(self.writer)
        grid.setSpacing(7)
        grid.setContentsMargins(11, 9, 11, 10)
        self.style = _combo("Beat style", [("Match delivery", None)] +
                            [(v["name"], key) for key,v in E.D.STYLES.items()])
        self.mood = _combo("Mood", [("Match energy", None)] +
                           [(v.title(),v) for v in T.MOODS])
        self.key = _combo("Song key", [("Auto key", None)])
        for scale in ("minor", "major", "dorian", "phrygian", "harmonic minor"):
            for root in range(12):
                self.key.addItem(T.key_name(root, scale), (root, scale))
        self.intro = _combo("Additional intro", [("No extra bars", 0)] +
                            [(f"+{n} bar" if n == 1 else f"+{n} bars", n) for n in (1,2,4,8)])
        self.intro.setToolTip("Keep all recorded lead-in and add this many bars before it.")
        self.length = _combo("Song length", [("Fit take", False), ("Full song", True)])
        self.length.setToolTip("Fit the whole recording or extend a short performance with instrumental verses and hooks.")
        for col,(name,widget) in enumerate((("Style",self.style),("Mood",self.mood),
                                           ("Key",self.key),("Lead-in",self.intro),("Length",self.length))):
            grid.addWidget(_label(name),0,col)
            grid.addWidget(widget,1,col)
            grid.setColumnStretch(col,1)
        self.clock = _combo("Beat grid")
        self.clock.currentIndexChanged.connect(self._clock_changed)
        self.bpm = QDoubleSpinBox()
        self.bpm.setAccessibleName("Tempo in BPM")
        self.bpm.setRange(40.,220.)
        self.bpm.setDecimals(2)
        self.bpm.setSuffix(" BPM")
        self.bpm.setKeyboardTracking(False)
        self.bpm.valueChanged.connect(self._custom_clock)
        tempo = QHBoxLayout()
        tempo.addWidget(self.clock, 3)
        tempo.addWidget(self.bpm, 2)
        self.half = _button("½", lambda: self.bpm.setValue(self.bpm.value()/2))
        self.double = _button("2×", lambda: self.bpm.setValue(self.bpm.value()*2))
        for btn,label in ((self.half,"Half tempo"),(self.double,"Double tempo")):
            btn.setToolTip(label)
            btn.setAccessibleName(label)
            btn.setMaximumWidth(44)
            tempo.addWidget(btn)
        grid.addLayout(tempo,2,0,1,3)
        self.make = _button("Generate beat", self._generate, primary=True)
        grid.addWidget(self.make,2,3,1,2)
        body.addWidget(self.writer)

        transport = QHBoxLayout()
        self.play = _button("Play", self._toggle)
        self.play.setIcon(glass.glyph_icon("play"))
        transport.addWidget(self.play)
        self.rewind = _button("Start", lambda: self._seek(0.))
        self.rewind.setToolTip("Jump to the beginning")
        transport.addWidget(self.rewind)
        self.time = _label("0:00 / 0:00","quickLbl")
        transport.addWidget(self.time)
        self.versions = _combo("Generated beats", [("No beats yet",None)])
        self.versions.activated.connect(self._recall)
        transport.addWidget(self.versions, 4)
        self.listen = _combo("Listen to", [("Vocal + beat", "mix"), ("Original + beat", "original"),
                                           ("Beat only","beat"), ("Vocal only","voice")])
        self.listen.setToolTip("Compare timings or solo a track. Saving always includes both tracks with your chosen timing.")
        transport.addWidget(self.listen, 3)
        self.compare_timing = _button("A/B", self._compare_timing)
        self.compare_timing.setShortcut(QKeySequence("Alt+A"))
        self.compare_timing.setAccessibleName("Compare original and adjusted vocal timing")
        self.compare_timing.setToolTip("Switch between original and adjusted timing at this position (Alt+A).")
        transport.addWidget(self.compare_timing)
        body.addLayout(transport)
        self.controls = QFrame()
        self.controls.setObjectName("glassCard")
        adjust = QGridLayout(self.controls)
        adjust.setContentsMargins(11,8,11,9)
        self.feel = _combo("Vocal timing", [("Original", "original"),("Gentle","gentle"),("Tight","tight")])
        self.feel.setToolTip("Preserve the performance or move phrases only at quiet gaps. No pitch or speed changes.")
        self.nudge = QSpinBox()
        self.nudge.setRange(-250,250)
        self.nudge.setSingleStep(5)
        self.nudge.setSuffix(" ms")
        self.level = QDoubleSpinBox()
        self.level.setRange(-12,12)
        self.level.setSingleStep(.5)
        self.level.setDecimals(1)
        self.level.setSuffix(" dB")
        for i,(text,widget) in enumerate((("Phrase timing",self.feel),("Earlier / later",self.nudge),
                                          ("Vocal level",self.level))):
            widget.setAccessibleName(text)
            adjust.addWidget(_label(text),0,i)
            adjust.addWidget(widget,1,i)
            adjust.setColumnStretch(i,1)
        self.moves = _label("Timing changes affect the copy only.")
        self.moves.setWordWrap(True)
        adjust.addWidget(self.moves,2,0,1,3)
        body.addWidget(self.controls)
        for spin in (self.nudge, self.level):
            spin.setKeyboardTracking(False)
            spin.valueChanged.connect(self._balance)
        self.feel.currentIndexChanged.connect(self._balance)
        self.listen.currentIndexChanged.connect(self._balance)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(5)
        self.progress.setRange(0,100)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.status = _label()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        foot = QHBoxLayout()
        self.close_btn = _button("Close", self.reject)
        self.edit = _button("Edit beat",self._edit)
        self.edit.setToolTip("Open just the instrumental in Beat Maker for stem, chord and note editing.")
        self.add = _button("Add both to song", self._add)
        self.save = _button("Save new song…", self._save, primary=True)
        self.save.setToolTip("Create a separate project, vocal copy and editable beat plan in a new folder.")
        foot.addWidget(self.close_btn)
        foot.addStretch()
        for b in (self.edit,self.add,self.save):
            foot.addWidget(b)
        layout.addLayout(foot)
        self.space = QShortcut(QKeySequence(Qt.Key_Space), self)
        self.space.activated.connect(self._toggle)
        area = (self.screen() or QApplication.primaryScreen()).availableGeometry()
        self.resize(min(900, area.width()-35), min(744, area.height()-60))
        self.set_source(self.project)

    def _browse(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose a project or isolated vocal", default_projects_dir(),
            "SIB songs and vocals (*.sibproj *.wav *.flac *.mp3 *.m4a *.aac *.ogg *.aif *.aiff *.wma);;"
            "SIB project (*.sibproj);;Audio (*.wav *.flac *.mp3 *.m4a *.aac *.ogg *.aif *.aiff *.wma)")
        if path:
            self.set_source(path)

    def set_source(self, source):
        if self._busy:
            return
        try:
            takes = vocal_source.list_takes(source)
        except Exception as exc:
            self.status.setText(str(exc))
            return
        self.source = source
        title = self.project.name if source is self.project else Path(source).name
        self.source_name.setText(f"{title}   ·   Dry vocal only. Your recording stays untouched.")
        self.takes.blockSignals(True)
        self.takes.clear()
        for take in takes:
            self.takes.addItem(take.label, take.id)
            self.takes.setItemData(self.takes.count()-1, take.label, Qt.ToolTipRole)
        if source is self.project and takes:
            selected = getattr(self.panel.state, "selected_clips", set())
            current = getattr(self.panel.state, "current_track", None)
            clip = next((t for t in takes if len(selected) == 1 and t.clip_id in selected), None)
            track = next((t for t in takes if t.kind == "track" and t.track_id == current), None)
            self.takes.setCurrentIndex(takes.index(clip or track or takes[0]))
        if not takes:
            self.takes.addItem("No vocal recordings in this song", None)
        self.takes.blockSignals(False)
        self._reset()
        if len(takes) == 1 and takes[0].kind == "file":
            self._analyze()

    def _reset(self):
        self.stop()
        self.scroll.verticalScrollBar().setValue(0)
        self._position = 0.
        self.guide = self.backing = self.preview = self._dry = None
        self._songs.clear()
        self.versions.clear()
        self.versions.addItem("No beats yet",None)
        self.map.show_take(None)
        self._time()
        self.takes.setToolTip(self.takes.currentText())
        self.info.setText("Use an isolated vocal. The generator writes the backing from scratch in 4/4.")
        self.make.setText("Generate beat")
        self.moves.setText("Timing changes affect the copy only.")
        self.feel.setCurrentIndex(0)
        self.nudge.setValue(0)
        self.level.setValue(0.)
        self.listen.setCurrentIndex(0)
        self.status.setText("Analyze the selected performance to find phrases, tempo and pitch."
                            if self.takes.currentData() else "Open another SIB project or choose an isolated vocal file.")
        self._enable()

    def _enable(self):
        ready = not self._busy
        song = ready and self.backing is not None
        for widget in (self.current,self.browse,self.takes):
            widget.setEnabled(ready)
        self.analyze.setEnabled(ready and bool(self.takes.currentData()) and self.guide is None)
        self.analyze.setText("Analyzed" if self.guide else "Analyze take")
        self.writer.setEnabled(ready and self.guide is not None)
        for widget in (self.play,self.rewind):
            widget.setEnabled(ready and self.guide is not None)
        self.versions.setEnabled(song and len(self._songs) > 1)
        self.controls.setVisible(self.backing is not None)
        self.compare_timing.setVisible(self.backing is not None)
        self.compare_timing.setEnabled(song and self.listen.currentData() in ("mix", "original")
                                       and (self.feel.currentData() != "original" or self.nudge.value() != 0))
        for widget in (self.controls,self.edit,self.add,self.listen,self.save):
            widget.setEnabled(song)
        self.close_btn.setText("Cancel" if self._busy else "Close")
        self.close_btn.setEnabled(not self._writing)
        self.progress.setVisible(self._busy)

    def _work(self, label, fn, after, *, writing=False, keep_playing=False):
        if self._busy:
            return
        if not keep_playing:
            self.stop()
        self._busy = True
        self._after = after
        self._writing = writing
        self._enable()
        self._progress(label, 0.)
        def job(task):
            def report(text, f):
                if task.cancelled:
                    raise ValueError("Generation cancelled.")
                task.report(text, f)
            return fn(report)
        self._task = run_task(job, self._done, self._error, self._progress)

    def _progress(self, text, fraction):
        self.status.setText(text)
        self.progress.setValue(int(100*fraction))

    def _finish(self):
        self._busy = self._writing = False
        self._task = self._after = None
        self._enable()
        if self._closing:
            self.reject()
            return False
        return True

    def _done(self, value):
        after = self._after
        if self._finish():
            after(value)
            self._enable()

    def _error(self, text):
        if self._finish():
            self.status.setText(text.strip().splitlines()[-1].split(": ",1)[-1])

    def _analyze(self):
        source, take_id, sr = self.source, self.takes.currentData(), self.project.sr
        if not take_id:
            return
        def analyze(report):
            guide = VS.prepare(source, take_id, sr=sr, progress=report)
            return guide, guide.take.audio*guide.gain
        self._work("Reading the take…", analyze, self._analyzed)

    def _analyzed(self, result):
        self._reset()
        self.guide, self._dry = result
        take, a = self.guide.take, self.guide.analysis
        self.map.show_take(self.guide)
        self._time()
        self.clock.blockSignals(True)
        self.clock.clear()
        grid = bool(take.bpm and 40 <= take.bpm <= 220 and take.time_sig == 4)
        if grid:
            self.clock.addItem("Project grid", "project")
        self.clock.addItem("Vocal pulse", "vocal")
        self.clock.addItem("Manual tempo", "manual")
        self.clock.setCurrentIndex(0)
        self.clock.blockSignals(False)
        self._clock_changed()
        self.key.setCurrentIndex(0)
        source_key = (take.key_scale or "").lower()
        detected = T.key_name(a.root,a.scale) if a.root is not None and a.scale else "No clear key"
        confidence = " · check tempo" if not grid and a.tempo_confidence < .36 else ""
        self.info.setText(f"{len(a.phrases)} phrases   ·   {len(a.onsets)} accents   ·   {detected}   ·   "
                          f"Vocal pulse {a.bpm:g} BPM{confidence}")
        if grid:
            key = (T.key_name(take.key_root, source_key)
                   if take.key_root is not None and source_key in T.SCALES else "unknown key")
            self.status.setText(f"Using the source grid at {take.bpm:g} BPM. Project key is {key}. "
                                "Change the grid or key if the recording was made freely.")
        elif take.time_sig != 4:
            self.status.setText("The source uses another meter. The new beat uses 4/4. Check the pulse before generating.")
        else:
            self.status.setText("Play the take, check the tempo and generate a new instrumental.")

    def _tempo_limits(self):
        self.half.setEnabled(self.bpm.value() >= 80.)
        self.double.setEnabled(self.bpm.value() <= 110.)

    def _clock_changed(self):
        if self.guide is None:
            return
        mode = self.clock.currentData()
        self.bpm.blockSignals(True)
        if mode in ("project", "vocal"):
            self.bpm.setValue(self.guide.take.bpm if mode == "project" else self.guide.analysis.bpm)
        self.bpm.blockSignals(False)
        self._tempo_limits()

    def _custom_clock(self):
        self.clock.setCurrentIndex(self.clock.findData("manual"))
        self._tempo_limits()

    def _options(self):
        mode = self.clock.currentData()
        return vocal_fit.Options(self.style.currentData(), self.mood.currentData(),
                                 self.bpm.value() if mode == "manual" else None,
                                 self.key.currentData(), mode == "project", self.intro.currentData(),
                                 self.length.currentData())

    def _settings(self):
        return dict(mode=self.feel.currentData(), nudge_ms=self.nudge.value(), level_db=self.level.value(),
                    listen=self.listen.currentData())

    def _generate(self):
        if not self.guide:
            return
        guide, options = self.guide, self._options()
        # Commit a new selection only when rendering succeeds. Cancellation
        # must leave the previous monitoring mode and audible version in sync.
        recent = [s.plan["sounds"] for s in self._songs[-4:][::-1]]
        if self.backing is not None and self.backing.song is not self._songs[-1]:
            recent.insert(0, self.backing.song.plan["sounds"])
        controls = dict(self._settings(), listen=self.listen.itemData(0))
        def generate(report):
            backing = VS.generate(guide, options, progress=report, recent=recent)
            return backing, VS.monitor(guide, backing, **controls)
        self._work("Writing a new song…", generate, self._generated)

    def _generated(self, pair):
        backing, preview = pair
        self.listen.blockSignals(True)
        self.listen.setCurrentIndex(0)
        self.listen.blockSignals(False)
        if not self._songs:
            self.versions.clear()
        self._songs.append(backing.song)  # Keep the score, never one audio buffer per version.
        label = f"{len(self._songs)} · {backing.song.plan['title']}"
        self.versions.addItem(label)
        self.versions.setCurrentIndex(len(self._songs)-1)
        self._show_song(backing, preview)

    def _recall(self, index):
        if not 0 <= index < len(self._songs) or self._songs[index] is self.backing.song:
            return
        guide, song, controls = self.guide, self._songs[index], self._settings()
        self.versions.setCurrentIndex(next(i for i,s in enumerate(self._songs) if s is self.backing.song))
        def render(report):
            backing = VS.render(guide, song, progress=report)
            return backing, VS.monitor(guide, backing, **controls)
        def recalled(result):
            self.versions.setCurrentIndex(index)
            self._show_song(*result)
        self._work("Recalling a beat…", render, recalled)

    def _show_song(self, backing, preview):
        self.backing = backing
        self._position = 0.
        self._dry = None
        self.make.setText("New beat")
        self._show_mix(preview)
        # Once the new row has a geometry, bring phrase timing into view
        # even on a short laptop screen. Keep the source chooser above it.
        QTimer.singleShot(0, self._show_timing)

    def _show_timing(self):
        if self.backing:
            self.scroll.ensureWidgetVisible(self.controls, 0, 5)

    def _compare_timing(self):
        mode = "mix" if self.listen.currentData() == "original" else "original"
        self.listen.setCurrentIndex(self.listen.findData(mode))

    def _balance(self):
        if not self.backing or self._busy:
            return
        guide, backing, controls = self.guide, self.backing, self._settings()
        self._work("Updating vocal balance…", lambda _: VS.monitor(guide, backing, **controls),
                   self._show_mix, keep_playing=True)

    def _show_mix(self, preview):
        self.preview = preview
        self.map.show_take(self.guide,self.backing,preview,original=self.listen.currentData()=="original")
        if self._player:
            self._player.replace(preview.audio)
        self._time()
        plan = self.backing.song.plan
        key = T.key_name(plan["root"],plan["scale"])
        name = E.D.STYLES[plan["style"]]["name"]
        count = sum(n for _,n,*_ in E.sections(plan))
        self.info.setText(f"{plan['title']}   ·   {name}   ·   {plan['bpm']:g} BPM   ·   {key} "
                          f"({self.backing.song.key_source})   ·   {count} bars")
        moves = [abs(x) for x in preview.timing.shifts_ms if abs(x) >= .5]
        shift = round(preview.timing.nudge_ms)
        detail = (f"{len(moves)} phrase moves up to {max(moves):.0f} ms" if moves else "Original phrase spacing")
        self.moves.setText(f"{detail}   ·   {shift:+d} ms overall   ·   Pitch and speed preserved")
        messages = {"original": "Hearing the unadjusted take. Saving uses your selected phrase timing and nudge.",
                    "beat": "Hearing only the new instrumental. Save new song keeps both tracks separate.",
                    "voice": "Hearing the vocal copy alone. Switch to Vocal + beat to check the fit."}
        self.status.setText(messages.get(self.listen.currentData(),
                            "New beat writes another version. Save new song keeps both tracks and an editable beat plan."))

    def _time(self):
        self.time.setText(f"{_time(self._position)} / {_time(self.map.seconds)}")
        self.map.cursor = self._position
        self.map.update()

    def _seek(self, t):
        audio = self.preview.audio if self.preview else self._dry
        if audio is not None:
            self._position = t
            if self._player:
                self._player.replace(audio, seek=round(t*self.guide.take.sr))
            self._time()

    def _toggle(self):
        if self._player:
            self.stop()
            return
        if not self.guide or self._busy:
            return
        sr = self.guide.take.sr
        audio = self.preview.audio if self.preview else self._dry
        try:
            import sounddevice as sd
            first = round(self._position*sr)
            player = BeatPlayback(audio, sr, first if first < len(audio) else 0)
            def output(outdata, frames, timing, status):
                lag = timing.outputBufferDacTime-timing.currentTime if timing else 0.
                if not player.write(outdata, max(0.,min(.5,lag))):
                    raise sd.CallbackStop
            self._player = player
            if self.engine and hasattr(self.engine, "preview_output"):
                self._stream = self.engine.preview_output(sr, output)
            else:
                self._stream = sd.OutputStream(samplerate=sr,channels=2,blocksize=512,
                                               dtype="float32",latency="low",callback=output)
            self._stream.start()
            self.play.setText("Pause")
            self.play.setIcon(glass.glyph_icon("pause"))
            self._timer.start()
        except Exception as exc:
            self.stop()
            self.status.setText(f"Cannot start preview. Check your output device. {exc}")

    def _tick(self):
        if self._player is None:
            return
        if self._player.ended:
            self.stop()
            self._seek(0.)
            return
        self._position = self._player.audible_frame()/self.guide.take.sr
        self._time()

    def stop(self):
        self._timer.stop()
        stream, player = self._stream, self._player
        self._stream = self._player = None
        if stream:
            try:
                if player and not player.ended:
                    self._position = player.audible_frame()/self.guide.take.sr
                    player.release()
                    player.stopped.wait(.035)
                stream.stop()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        self.play.setText("Play")
        self.play.setIcon(glass.glyph_icon("play"))

    def _edit(self):
        self.edit_plan = E.serializable_plan(self.backing.song.plan)
        self.stop()
        self.accept()

    def _save(self):
        self.stop()
        parent = QFileDialog.getExistingDirectory(self, "Create a new song folder inside…", default_projects_dir())
        if parent:
            guide, backing, preview = self.guide,self.backing,self.preview
            self._work("Saving separate vocal, beat and editable plan…",
                       lambda _: VS.save_new(guide,backing,preview,parent),self._saved,writing=True)

    def _saved(self, path):
        self.status.setText(f"Saved {path}")
        if self.panel.win and hasattr(self.panel.win, "open_project"):
            answer = QMessageBox.question(self, "New song saved",
                                          f"Saved the project and editable beat plan in\n{Path(path).parent}\n\n"
                                          "Open the new song now?", QMessageBox.Yes | QMessageBox.No)
            if answer == QMessageBox.Yes:
                self.open_path = path
                self.accept()

    def _add(self):
        self.stop()
        guide, backing, preview = self.guide,self.backing,self.preview
        project = self.project
        if project is not self.panel.state.project:
            self.status.setText("The open song changed. Save a new project instead.")
            return
        origin = guide.take.track_id if self.source is project else None
        if (not origin and project.saved_path and isinstance(self.source,(str,Path))
                and Path(self.source).resolve() == Path(project.saved_path).resolve()):
            origin = guide.take.track_id
        text = ("Add a new beat and an editable vocal copy to this song?\n\n"
                "This updates the tempo, 4/4 grid, key and section markers. Existing beats"
                + (" and the source vocal track" if origin else "") +
                " will be muted. Other tracks stay in place. You can undo this in one step.")
        if QMessageBox.question(self, "Add to current song", text, QMessageBox.Yes | QMessageBox.Cancel,
                                QMessageBox.Cancel) != QMessageBox.Yes:
            return
        def commit(staged):
            state = self.panel.state
            state.push_undo("Build around a vocal")
            VS.install(project, staged, mute_source=origin)
            state.tracks_changed.emit()
            state.modified()
            self.panel.preview_btn.setChecked(False)
            win = self.panel.win
            if win and hasattr(win, "auto"):
                win.auto.sync()
            if win and hasattr(win, "_update_key_lbl"):
                win._update_key_lbl()
                win.timeline.rebuild()
            self.panel._status("Added a new beat and a separate vocal copy. Undo with Ctrl+Z.")
            self.accept()
        self._work("Preparing two editable tracks…",lambda _: VS.stage(guide,backing,preview,project.folder),
                   commit,writing=True)

    def reject(self):
        if self._busy:
            if not self._writing:
                self._closing = True
                if self._task:
                    self._task.cancelled = True
                self.status.setText("Stopping after the current step…")
            return
        self.stop()
        super().reject()

    def closeEvent(self, event):
        if self._busy:
            self.reject()
            event.ignore()
            return
        self.stop()
        super().closeEvent(event)
