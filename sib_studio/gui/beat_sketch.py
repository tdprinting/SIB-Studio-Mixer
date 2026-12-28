"""Capture short, independent melody and percussion takes for Beat Maker."""
from __future__ import annotations

from collections import deque
from contextlib import suppress
from time import perf_counter

import numpy as np
import soundfile as sf
from PySide6.QtCore import Qt, QTimer, QRectF, Slot
from PySide6.QtGui import QColor, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QPushButton, QSpinBox, QVBoxLayout, QWidget,
)

from . import theme
from .audio_engine import sd
from .workers import run_task
from ..core.beatgen import humming, instrument, sketching as sk, tapping


_LIMIT = 36
_VOICES = ("kick", "snare", "hat")


def _detect(task, lane, beatbox, path=None, audio=None, sr=None, warning="", instrumental=False):
    """Decode and detect off the UI thread, including long phone recordings."""
    if instrumental:
        data, rate, limited = instrument.read(path, task)
        warning = f"First {instrument.MAX_SECONDS} s only." if limited else ""
        return 0, instrument.analyze(data, rate, task), warning
    if path:
        with sf.SoundFile(path) as source:
            sr = source.samplerate
            if not 4000 <= sr <= 384000:
                raise ValueError("Choose audio sampled between 4 and 384 kHz.")
            frames = min(source.frames, sr * _LIMIT)
            if frames < source.frames:
                warning = "First 36 s only."
            audio = np.empty(frames, np.float32)
            offset = 0
            for block in source.blocks(blocksize=8192, frames=frames, dtype="float32", always_2d=True):
                if task.cancelled:
                    raise InterruptedError
                audio[offset:offset + len(block)] = block.mean(axis=1)
                offset += len(block)
            audio = audio[:offset]
    if task.cancelled:
        raise InterruptedError
    events = humming.detect(audio, sr) if lane == 0 else tapping.detect(audio, sr, beatbox=beatbox)
    return lane, events, warning


class _Recording:
    """PortAudio callback writes a single selected channel into a bounded buffer."""

    def __init__(self, sr, channel):
        self.sr, self.channel = sr, channel
        self.samples = np.empty(sr * _LIMIT, np.float32)
        self.position = 0
        self.overflow = False

    def write(self, data, frames, timing, status):
        if status and status.input_overflow:
            self.overflow = True
        n = min(frames, len(self.samples) - self.position)
        self.samples[self.position:self.position+n] = data[:n, self.channel]
        self.position += n
        if self.position == len(self.samples):
            raise sd.CallbackStop


class _Output:
    """One dialog-owned stream for a guide or for overlapping live pad strikes."""

    def __init__(self, sr, sketch):
        self.pending = deque(maxlen=16)
        self.playing = []
        self.position = 0
        self.samples = None
        if sketch:
            self.samples, _ = sk.guide(sketch, sr)
        else:
            self.sounds = {
                v: sk.guide(sk.Sketch(120, hits=((0, v, 108),)), sr)[0][:round(.28 * sr)]
                for v in _VOICES
            }

    def read(self, data, frames, timing, status):
        data.fill(0)
        if self.samples is not None:
            block = self.samples[self.position:self.position+frames]
            data[:len(block)] = block[:, None]
            self.position += len(block)
            if self.position == len(self.samples):
                raise sd.CallbackStop
            return
        while self.pending:
            self.playing.append(self.sounds[self.pending.popleft()])
        for sound in self.playing:
            data[:len(sound)] += sound[:frames, None]
        self.playing = [s[frames:] for s in self.playing if len(s) > frames]
        np.clip(data, -.95, .95, out=data)


class _Roll(QWidget):
    """A shared bar ruler for both takes. Dim events are repeated bars."""

    def __init__(self):
        super().__init__()
        self.setMinimumHeight(160)
        self.sketch = None
        self.cursor = None
        self.peaks = deque(maxlen=120)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w, h = self.width(), self.height()
        p.setBrush(QColor(theme.SCREEN))
        p.setPen(QPen(QColor(theme.LINE), 1))
        p.drawRoundedRect(QRectF(1, 1, w-2, h-2), 10, 10)
        if self.peaks:
            p.setPen(Qt.NoPen)
            for i, level in enumerate(reversed(self.peaks)):
                height = max(2, min(1., level ** .5) * (h-28))
                p.setBrush(QColor(theme.RED if level >= .99 else theme.TEAL))
                p.drawRoundedRect(QRectF(w-14-i*(w-20)/120, (h-height)/2, (w-20)/160, height), 2, 2)
            p.end()
            return

        score = self.sketch
        bars = score.bars if score else 1
        left, right = 72, w-14
        dx = (right-left) / (bars*16)
        middle = h-72
        colors = (theme.RED, theme.BLUE, theme.AMBER)
        for i, label in enumerate(("Melody", "Kick", "Snare", "Hat")):
            p.setPen(QColor(theme.LIME if not i else colors[i-1]))
            p.drawText(12, middle//2+14 if not i else middle+i*20-3, label)
        for step in range(0, bars*16+1, 4):
            x = round(left+step*dx)
            p.setPen(QColor(theme.GRID_BEAT if step % 16 else theme.GRID_BAR))
            p.drawLine(x, 22, x, h-10)
            if step % 16 == 0 and step < bars*16:
                p.setPen(QColor(theme.MUTED))
                p.drawText(x+3, 17, str(1+step//16))
        p.setPen(QColor(theme.GRID_BAR))
        p.drawLine(left, middle, right, middle)
        p.setPen(QColor(theme.MUTED))
        if not score or not score.melody:
            p.drawText(QRectF(left, 20, right-left, middle-20), Qt.AlignCenter, "Hum a tune or import an instrument clip")
        if not score or not score.hits:
            p.drawText(QRectF(left, middle, right-left, 64), Qt.AlignCenter, "Beatbox, tap a surface or play the pads")
        p.setPen(Qt.NoPen)
        if score and score.melody:
            upper = dict(score.doubles)
            pitches = [m for _, _, m, _ in score.melody]+list(upper.values())
            mid = (max(pitches)+min(pitches))/2
            dy = (middle-38) / max(6, max(pitches)-min(pitches))
            p.setBrush(QColor(theme.LIME))
            for bar in range(0, bars, score.phrase_bars):
                for step, length, pitch, vel in score.melody:
                    p.setOpacity((.45 if bar else 1.) * (.45+vel/240))
                    x = left+(bar*16+step)*dx
                    y = (middle+20)/2-(pitch-mid)*dy
                    p.drawRoundedRect(QRectF(x, y-4, max(3, length*dx), 8), 3, 3)
                    if step in upper:
                        y = (middle+20)/2-(upper[step]-mid)*dy
                        p.setOpacity(p.opacity()*.68)
                        p.drawRoundedRect(QRectF(x, y-4, max(3, length*dx), 8), 3, 3)
        if score and score.hits:
            for bar in range(0, bars, score.rhythm_bars):
                for step, voice, vel in score.hits:
                    i = _VOICES.index(voice)
                    p.setBrush(QColor(colors[i]))
                    p.setOpacity(.45 if bar else 1.)
                    height = 4+vel/10
                    p.drawRoundedRect(QRectF(left+(bar*16+step)*dx, middle+19+20*i-height,
                                             max(3, min(18, dx*.8)), height), 2, 2)
        if self.cursor is not None:
            p.setOpacity(1)
            p.setPen(QPen(QColor(theme.TEXT), 2))
            x = round(left+self.cursor*(right-left))
            p.drawLine(x, 22, x, h-10)
        p.end()


def _button(text, action):
    b = QPushButton(text)
    b.setAutoDefault(False)
    b.clicked.connect(action)
    return b


class BeatSketchDialog(QDialog):
    """Return an editable sketch with audio only on explicit selection."""

    def __init__(self, parent=None, bpm=None, engine=None):
        super().__init__(parent)
        self.engine = engine
        self.sketch = None
        self.takes = [[], []]
        self.warnings = ["", ""]
        self._stream = self._recording = self._output = self._task = None
        self._mode = None
        self._restore_meter = False
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self.setWindowTitle("Beat Maker  ·  Hum / Tap / Clip")
        self.resize(760, 590)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)
        header = QHBoxLayout()
        layout.addLayout(header)
        title = QLabel("Hum / Tap / Clip")
        title.setStyleSheet(f"font-size: 18pt; font-weight: 700; color: {theme.LIME}")
        header.addWidget(title, 1)
        header.addWidget(QLabel("Tempo"))
        self.bpm = QSpinBox()
        self.bpm.setRange(40, 220)
        self.bpm.setSuffix(" BPM")
        self.bpm.setValue(round(bpm or 120))
        self.bpm.setKeyboardTracking(False)
        header.addWidget(self.bpm)
        self.auto = QCheckBox("Auto")
        self.auto.setChecked(not bpm)
        self.auto.setToolTip("Estimate tempo from the drums or, with fewer than three hits, the melody.")
        header.addWidget(self.auto)
        intro = QLabel("Start with a guitar riff, a hummed melody or a drum pattern. Combine a melody with drums to guide both parts.")
        intro.setObjectName("muted")
        intro.setWordWrap(True)
        layout.addWidget(intro)
        clips = QHBoxLayout()
        self.import_clip = _button("Instrument clip…", self._import_clip)
        self.import_clip.setToolTip("Find notes and timing in the first two minutes of an instrument recording. A solo part works best.")
        self.clip_start = QComboBox()
        self.clip_start.setAccessibleName("Start of instrument phrase")
        self.clip_start.setToolTip("Start on a different attack. Change the phrase length under Melody.")
        self.player = QComboBox()
        self.player.setAccessibleName("Rebuild with instrument")
        self.player.setToolTip("Choose the player for the new hook. Auto suggests a sound from the attack and ringing notes.")
        for title, value in (("Auto instrument", "auto"), ("Match genre", "band"),
                             ("Steel-string", "live:steelgtr"), ("Nylon guitar", "live:nylon"),
                             ("Clean electric", "live:clean"), ("Twang guitar", "live:twang"),
                             ("Grand piano", "live:grand"), ("Electric piano", "live:stage73"),
                             ("Fiddle", "live:solo"), ("Notes only", "")):
            self.player.addItem(title,value)
        self.player.currentIndexChanged.connect(self._refresh)
        self.mode_box = QFrame()
        self.mode_box.setObjectName("segment")
        choice = QHBoxLayout(self.mode_box)
        choice.setContentsMargins(3,3,3,3)
        self.mode_group = QButtonGroup(self)
        self.rebuild = QPushButton("Rebuild my melody")
        self.keep = QPushButton("Use my recording")
        for button in (self.rebuild,self.keep):
            button.setCheckable(True)
            button.setAutoDefault(False)
            self.mode_group.addButton(button)
            choice.addWidget(button)
        self.rebuild.setChecked(True)
        self.polish = QCheckBox("Clean up recording")
        self.polish.setChecked(True)
        self.polish.setToolTip("Reduce rumble and hiss between notes, soften harsh highs and even out loud and quiet attacks.")
        self.polish.toggled.connect(self._refresh)
        self.keep.setToolTip("Opt in to embedding the selected recording. Leave off to write a new performance.")
        self.clip_start.currentIndexChanged.connect(self._refresh)
        self.keep.toggled.connect(self._refresh)
        clips.addWidget(self.import_clip)
        clips.addWidget(self.clip_start, 1)
        layout.addLayout(clips)
        modes = QHBoxLayout()
        modes.addWidget(self.mode_box)
        modes.addWidget(self.player,1)
        modes.addWidget(self.polish,1)
        layout.addLayout(modes)
        self.roll = _Roll()
        layout.addWidget(self.roll, 1)
        card = QFrame()
        card.setObjectName("glassCard")
        layout.addWidget(card)
        grid = QGridLayout(card)
        grid.setContentsMargins(12, 10, 12, 10)
        grid.setSpacing(8)
        grid.setColumnStretch(0, 1)
        self.record, self.imports, self.clear, self.bars, self.summary = [], [], [], [], []
        for i, label in enumerate(("Melody", "Drums")):
            self.summary.append(QLabel())
            grid.addWidget(self.summary[i], i, 0)
            self.record.append(_button("●  Record", lambda _, lane=i: self._record(lane)))
            self.imports.append(_button("Import…", lambda _, lane=i: self._import(lane)))
            self.clear.append(_button("Clear", lambda _, lane=i: self._clear(lane)))
            self.bars.append(QComboBox())
            self.bars[i].addItem("Auto bars", 0)
            for n in ((1, 2, 4, 8) if i == 0 else (1, 2, 4)):
                self.bars[i].addItem("1 bar" if n == 1 else f"{n} bars", n)
            for col, widget in enumerate((self.record[i], self.imports[i], self.clear[i], self.bars[i]), 2):
                widget.setAccessibleName(f"{label} {widget.text() if col < 5 else 'length'}")
                grid.addWidget(widget, i, col)
        grid.addWidget(QLabel("Hum / sing"), 0, 1)
        self.kind = QComboBox()
        self.kind.addItem("Beatbox", True)
        self.kind.addItem("Taps → kick", False)
        self.kind.setToolTip("Choose before recording or importing. Beatbox separates kicks, snares and hats.")
        grid.addWidget(self.kind, 1, 1)
        self.pads = _button("Start pad take", self._start_pads)
        grid.addWidget(self.pads, 2, 0, 1, 2)
        self.pad_buttons = []
        row = QHBoxLayout()
        grid.addLayout(row, 2, 2, 1, 4)
        for key, voice in zip("ASD", _VOICES):
            pad = QPushButton(f"{key}   {voice.title()}")
            pad.setAutoDefault(False)
            pad.pressed.connect(lambda v=voice: self._hit(v))
            shortcut = QShortcut(key, pad)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(pad.click)
            self.pad_buttons.append(pad)
            row.addWidget(pad)

        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setMinimumHeight(self.fontMetrics().height()*2+4)
        layout.addWidget(self.status)
        actions = QHBoxLayout()
        layout.addLayout(actions)
        self.preview = _button("▶  Preview", self._preview)
        self.stop = _button("■  Stop", self._stop)
        self.generate = _button("Generate beat", self.accept)
        self.generate.setObjectName("primary")
        actions.addWidget(self.preview)
        actions.addWidget(self.stop)
        actions.addStretch(1)
        actions.addWidget(_button("Cancel", self.reject))
        actions.addWidget(self.generate)
        self.bpm.valueChanged.connect(self._manual)
        self.auto.toggled.connect(self._refresh)
        for combo in self.bars:
            combo.currentIndexChanged.connect(self._refresh)
        self._refresh()

    def _manual(self):
        if self.auto.isChecked():
            self.auto.setChecked(False)
        else:
            self._refresh()

    def _clear(self, lane):
        self.takes[lane] = []
        self.warnings[lane] = ""
        self._refresh()

    def _refresh(self):
        sung, played = self.takes
        clip = isinstance(sung, instrument.Take)
        self.clip_start.setVisible(clip)
        self.mode_box.setVisible(clip)
        self.player.setVisible(clip and not self.keep.isChecked())
        self.polish.setVisible(clip and self.keep.isChecked())
        self.sketch = None
        auto = self.auto.isChecked()
        if clip:
            target = (sk.tempo(played) if len(played)>=3 else None) if auto else self.bpm.value()
            self.sketch = instrument.build(sung, index=self.clip_start.currentData(),
                bars=self.bars[0].currentData(), keep=self.keep.isChecked(), bpm=target,
                played=played, rhythm_bars=self.bars[1].currentData(),
                player=self.player.currentData(), clean=self.polish.isChecked())
            if self.player.currentIndex()==0:
                label = {"live:steelgtr":"Steel-string","live:nylon":"Nylon guitar",
                         "live:piano":"Piano","band":"Match genre"}.get(self.sketch.player)
                self.player.setItemText(0,"Auto · "+label if label else "Auto instrument")
        if auto:
            self.bpm.blockSignals(True)
            self.bpm.setValue(self.sketch.bpm if clip else sk.tempo(played if len(played) >= 3 else sung))
            self.bpm.blockSignals(False)
        messages = []
        if not clip and (sung or played):
            self.sketch = sk.snap(self.bpm.value(), sung, played, *(c.currentData() for c in self.bars))
        for i, label in enumerate(("Melody", "Drums")):
            info = ""
            if self.takes[i]:
                count = self.sketch.rhythm_bars if i else self.sketch.phrase_bars
                info = f"  ·  {count} {'bar' if count == 1 else 'bars'}"
                if self.warnings[i]:
                    messages.append(f"{label} — {self.warnings[i]}")
                take = self.takes[i]
                if isinstance(take, instrument.Take):
                    self.summary[i].setText(f"<b>{label}</b>{info}")
                    continue
                step = self.sketch.bpm/15
                last = round((take[-1][0]-take[0][0])*step)
                if last >= 16*count:
                    messages.append(f"{label} — events after bar {count} are omitted.")
                elif not i and last + round(take[-1][1]*step) > 16*count:
                    messages.append("Melody — last note ends at the loop boundary.")
            self.summary[i].setText(f"<b>{label}</b>{info}")
        self.roll.sketch = self.sketch
        self.roll.update()
        self._controls()
        if messages:
            self._message("  ".join(messages), True)
        elif clip:
            s = self.sketch
            sound = ("This passage will be embedded in the beat." if s.recording else
                     "Preview the notes. Generate a new performance with no clip audio." if s.player else
                     "Play the detected notes as written, without the recording.")
            self._message(f"{len(s.melody)} attacks from {s.start:.2f} s  ·  About {s.source_bpm:.0f} BPM. {sound}")
        elif self.sketch:
            self._message("Preview the snapped parts. After generation, edit the notes in Piano Roll and the hits in the step sequencer.")
        else:
            self._message("Instrument clips can be up to two minutes. Hum, beatbox and pad takes can be up to 36 seconds.")

    def _message(self, text, warn=False):
        self.status.setStyleSheet(f"color: {theme.AMBER if warn else theme.MUTED}")
        self.status.setText(text)

    def _controls(self):
        idle = self._mode is None
        for widget in (*self.record, *self.imports, *self.bars, self.kind, self.auto, self.bpm,
                       self.pads, self.import_clip, self.mode_box, self.polish, self.clip_start):
            widget.setEnabled(idle)
        for clear, take in zip(self.clear, self.takes):
            clear.setEnabled(idle and bool(take))
        self.player.setEnabled(idle and not self.keep.isChecked())
        for button in self.pad_buttons:
            button.setEnabled(self._mode == "pads")
        self.preview.setEnabled(idle and bool(self.sketch))
        self.generate.setEnabled(idle and bool(self.sketch))
        self.stop.setEnabled(not idle and self._mode != "analysis")

    def _import_clip(self):
        path, _ = QFileDialog.getOpenFileName(self, "Choose an instrument recording", "",
            "Audio (*.wav *.flac *.aif *.aiff *.ogg *.mp3 *.m4a *.aac *.wma);;All files (*)")
        if path:
            self._analyze(0, path=path, instrumental=True)

    def _import(self, lane):
        path, _ = QFileDialog.getOpenFileName(self, "Import a short take", "",
            "Audio (*.wav *.flac *.aif *.aiff *.ogg *.mp3);;All files (*)")
        if path:
            self._analyze(lane, path=path)

    def _analyze(self, lane, **kwargs):
        self._mode = "analysis"
        self._controls()
        self._message("Listening for drum hits…" if lane else "Listening for notes…")
        self._task = run_task(_detect, self._detected, self._failed, lane=lane,
                              beatbox=self.kind.currentData(), **kwargs)

    @Slot(object)
    def _detected(self, result):
        if self._mode != "analysis":
            return
        self._task = self._mode = None
        lane, events, warning = result
        if events:
            if lane == 0:
                self.clip_start.blockSignals(True)
                self.clip_start.clear()
                self.keep.blockSignals(True)
                self.rebuild.setChecked(True)
                self.keep.blockSignals(False)
                self.polish.blockSignals(True)
                self.polish.setChecked(True)
                self.polish.blockSignals(False)
                self.player.blockSignals(True)
                self.player.setCurrentIndex(0)
                self.player.blockSignals(False)
                if isinstance(events, instrument.Take):
                    self.clip_start.addItem("Auto phrase", None)
                    for i in instrument.starts(events, 8)[1]:
                        self.clip_start.addItem(f"From {events.events[i][0]:.2f} s", i)
                self.clip_start.blockSignals(False)
            self.takes[lane] = events
            self.warnings[lane] = warning
            self._refresh()
        else:
            self._controls()
            tip = "Try distinct taps with space between them." if lane else "Try humming a clear, steady tune."
            self._message(f"{warning} No clear {'hits' if lane else 'notes'} detected. {tip}".strip(), True)

    @Slot(str)
    def _failed(self, error):
        if self._mode == "analysis":
            self._task = self._mode = None
            self._controls()
            self._message("Could not read this take. " + error.strip().splitlines()[-1], True)

    def _busy(self):
        return (getattr(self.engine, "playing", False) or getattr(self.engine, "recording", False)
                or getattr(self.engine, "take_audition", None) is not None)

    def _device(self, kind):
        if self._busy():
            raise RuntimeError("Stop Studio playback or recording first.")
        if sd is None:
            raise RuntimeError("Audio devices are unavailable. You can still import a file.")
        device = getattr(self.engine, "in_device" if kind == "input" else "out_device", None)
        info = sd.query_devices(device, kind)
        return device, int(info["default_samplerate"]), int(info[f"max_{kind}_channels"])

    def _record(self, lane):
        try:
            device, sr, channels = self._device("input")
            channel = getattr(self.engine, "input_channel", 0)
            if not 0 <= channel < channels:
                raise RuntimeError("Select an available mic channel in Studio audio settings.")
            if getattr(self.engine, "_streams", None):
                self._restore_meter = True
                self.engine.stop_input_meter()
            self._recording = _Recording(sr, channel)
            self._stream = sd.InputStream(device=device, samplerate=sr, channels=channel+1,
                                          dtype="float32", callback=self._recording.write)
            self._stream.start()
        except Exception as exc:
            self._release()
            self._message(f"Cannot record. {exc}", True)
            return
        self._lane = lane
        self._begin("mic")

    def _open_output(self, sketch):
        device, sr, channels = self._device("output")
        self._output = _Output(sr, sketch)
        self._stream = sd.OutputStream(device=device, samplerate=sr, channels=min(2, channels),
                                       dtype="float32", latency="low", callback=self._output.read)
        self._stream.start()

    def _start_pads(self):
        self._hits = []
        try:
            self._open_output(None)
        except Exception:
            self._release()
        self._begin("pads")

    def _hit(self, voice):
        elapsed = perf_counter() - self._start
        if self._mode == "pads" and elapsed < _LIMIT:
            self._hits.append((elapsed, voice, 108))
            if self._output:
                self._output.pending.append(voice)
            self.roll.peaks.append(.85)

    def _preview(self):
        try:
            self._open_output(self.sketch)
        except Exception as exc:
            self._release()
            self._message(f"Cannot preview. {exc}", True)
            return
        self._message("Previewing the notes and hits before arrangement.")
        self._begin("preview")

    def _begin(self, mode):
        self._mode = mode
        self._start = perf_counter()
        self._controls()
        self._timer.start(33)
        self._tick()

    def _tick(self):
        elapsed = perf_counter() - self._start
        if self._mode == "preview":
            if not self._stream.active:
                self._stop()
                return
            self.roll.cursor = self._output.position / len(self._output.samples)
        elif self._mode == "mic":
            rec = self._recording
            n = rec.position
            if elapsed >= _LIMIT or n == len(rec.samples) or not self._stream.active:
                self._stop()
                return
            peak = float(np.max(np.abs(rec.samples[max(0, n-rec.sr//20):n]), initial=0.))
            self.roll.peaks.append(peak)
            label = "drums" if self._lane else "melody"
            self._message(f"●  Recording {label}    {elapsed:.1f} / 36 s     ·     Press Stop to detect your part.")
        elif self._mode == "pads":
            if elapsed >= _LIMIT:
                self._stop()
                return
            self.roll.peaks.append(0.)
            sound = "" if self._output else "  ·  Silent pads"
            self._message(f"Play A / S / D or click the pads, then press Stop.    {len(self._hits)} hits   ·   {elapsed:.1f} / 36 s{sound}")
        self.roll.update()

    def _release(self):
        self._timer.stop()
        if self._stream is not None:
            with suppress(Exception):
                self._stream.abort()
            with suppress(Exception):
                self._stream.close()
        self._stream = self._recording = self._output = None
        if self._restore_meter and not self._busy() and not getattr(self.engine, "_streams", None):
            self.engine.start_input_meter()
        self._restore_meter = False
        self.roll.cursor = None
        self.roll.peaks.clear()
        self.roll.update()

    def _stop(self):
        mode, rec = self._mode, self._recording
        self._mode = None
        self._release()
        limit = perf_counter()-self._start >= _LIMIT
        if mode == "mic":
            warning = "First 36 s only." if limit or rec.position == len(rec.samples) else ""
            if rec.overflow:
                warning += " Mic dropped audio. Check timing."
            self._analyze(self._lane, audio=rec.samples[:rec.position], sr=rec.sr, warning=warning)
        else:
            if mode == "pads" and self._hits:
                self.takes[1] = self._hits
                self.warnings[1] = "First 36 s only." if limit else ""
            self._refresh()

    def done(self, result):
        if self._task is not None:
            self._task.cancelled = True
        self._mode = self._task = None
        self._release()
        if result != QDialog.DialogCode.Accepted:
            self.sketch = None
        super().done(result)
