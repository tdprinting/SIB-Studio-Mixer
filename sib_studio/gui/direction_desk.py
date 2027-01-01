"""One reversible direction at a time for the current Beat Maker take."""
from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, Qt, QTimer
from PySide6.QtWidgets import (QComboBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
                               QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from ..core.beatgen import compare, director_engineer, director_moves, word_room
from . import lyric_review
from .workers import run_task
from .phrase_map import PhraseMap


def _readout(name=""):
    label = QLabel()
    label.setObjectName(name)
    label.setWordWrap(True)
    label.setTextFormat(Qt.PlainText)
    label.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
    label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    return label


def _job(task, generation, kind, plan, request, source, rate):
    """Never call a widget from an audio or review worker."""
    try:
        if kind == "ideas":
            result = director_moves.inspect(plan)
        elif kind == "mix":
            result = director_engineer.review(plan, request, samples=source, cancel=lambda: task.cancelled)
        elif kind == "lyrics":
            result = word_room.review(plan, *request)
        elif kind == "listen":
            result = director_engineer.listen(plan, request, sr=rate, samples=source, cancel=lambda: task.cancelled)
        elif kind == "check":
            _, result = director_moves.propose(plan, request)
        else:
            result = director_moves.audition(plan, request, sr=rate, samples=source,
                                             cancel=lambda: task.cancelled)
    except (ValueError, TypeError, KeyError, IndexError) as error:
        return generation, "problem", str(error)
    return generation, kind, result


class DirectionDesk(QWidget):
    _lyrics = None  # (one-use confirmation, previous editor text)

    def __init__(self, host):
        super().__init__()
        self.host = host
        self._turn = 0
        self._verified = None
        self._task = None
        self._ideas_task = None
        self._identity = None
        self._playing = False
        self._caption = ""
        self.end = QTimer(self)
        self.end.setSingleShot(True)
        self.end.timeout.connect(self._ended)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 3)
        self.observations = _readout("muted")
        layout.addWidget(self.observations)
        self.ideas = QComboBox()
        self.ideas.setAccessibleName("Suggestions for this take")
        self.ideas.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.ideas.activated.connect(self.choose)
        layout.addWidget(self.ideas)
        row = QHBoxLayout()
        self.chart = PhraseMap(self)
        self.chart.chosen.connect(self._choose_phrase)
        layout.addWidget(self.chart)
        self.passage = QComboBox()
        self.passage.setAccessibleName("Phrase to check for instrument overlap")
        self.passage.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.passage.activated.connect(self._passage)
        row.addWidget(self.passage, 1)
        self.monitor = QPushButton("Listen")
        self.monitor.setToolTip("Listen to the phrase selected on the chart.")
        self.monitor.clicked.connect(self._listen)
        row.addWidget(self.monitor)
        self.mix_check = QPushButton("Check mix")
        self.mix_check.setToolTip("Measure the phrase with the current faders and suggest a level change if two parts compete.")
        self.mix_check.clicked.connect(self.check_mix)
        row.addWidget(self.mix_check)
        layout.addLayout(row)
        self.edit = QLineEdit()
        self.edit.setAccessibleName("Edit this beat")
        self.edit.setPlaceholderText("Try “bring my melody forward”")
        self.edit.setMaxLength(180)
        self.edit.setClearButtonEnabled(True)
        self.edit.setToolTip("Try “less busy drums in verse 1 and lift the last hook”. "
                             "Combine up to three edits and undo them together. Only applied edits are saved.")
        self.edit.textChanged.connect(self._invalidate)
        self.edit.returnPressed.connect(self.check)
        layout.addWidget(self.edit)
        row = QHBoxLayout()
        self.inspect = QPushButton("Check edit")
        self.inspect.clicked.connect(self.check)
        row.addWidget(self.inspect)
        self.lyric_check = QToolButton()
        self.lyric_check.setText("Check lyrics")
        self.lyric_check.setToolTip("Check timed line starts in this phrase and compare a quieter lead or reply.")
        self.lyric_check.clicked.connect(self.check_lyrics)
        row.addWidget(self.lyric_check)
        self.undo = QToolButton()
        self.undo.setText("Undo direction")
        self.undo.setToolTip("Review an undo of your last direction. Keep other edits and mixer settings.")
        self.undo.clicked.connect(lambda: self._request("Undo last direction"))
        row.addWidget(self.undo)
        layout.addLayout(row)
        self.result = _readout()
        self.result.hide()
        layout.addWidget(self.result)
        row = QHBoxLayout()
        self.preview = QPushButton("Hear A/B")
        self.preview.setToolTip("Play the original phrase, then the same passage with the edit.")
        self.preview.clicked.connect(self.hear)
        row.addWidget(self.preview)
        self.apply = QPushButton("Apply")
        self.apply.clicked.connect(self.commit)
        row.addWidget(self.apply)
        self.dismiss = QToolButton()
        self.dismiss.setText("Dismiss")
        self.dismiss.setToolTip("Keep the request for editing without changing the beat.")
        self.dismiss.clicked.connect(self._invalidate)
        row.addWidget(self.dismiss)
        layout.addLayout(row)
        self.history = _readout("muted")
        self.history.hide()
        layout.addWidget(self.history)
        self._invalidate()

    def _state(self):
        return (id(self.host.plan), self.host._gains(), self.host._mixer())

    def _ended(self):
        self._playing = False
        self.preview.setText("Hear A/B")
        self.monitor.setText("Listen")

    def silence(self):
        if self._playing:
            self.end.stop()
            self._ended()
            self.host.stop()

    def _cancel(self):
        self._turn += 1
        if self._task:
            self._task.cancelled = True
            self._task = None
        self.silence()

    def _invalidate(self):
        self._cancel()
        if self._lyrics and self._verified and self.edit.text() == self._verified[1]:
            # Never leave a stale generated command ready to resubmit as a manual edit.
            with QSignalBlocker(self.edit):
                self.edit.setText(self._lyrics[1])
        self._lyrics = None
        self._verified = None
        self.result.clear()
        self.result.hide()
        self.preview.hide()
        self.apply.hide()
        self.dismiss.hide()
        self.inspect.setEnabled(bool(self.edit.text().strip()))

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()

    def hideEvent(self, event):
        self._cancel()
        self._cancel_ideas()
        self._identity = None
        super().hideEvent(event)

    def _cancel_ideas(self):
        if self._ideas_task:
            self._ideas_task.cancelled = True
            self._ideas_task = None

    def refresh(self, *, keep_request=False):
        if not self.host.plan or self.isHidden():
            return
        state = self._state()
        if self._identity == state:
            return
        self._identity = state
        self._cancel_ideas()
        checked = self._verified is not None
        self._invalidate()
        if not keep_request:
            self.edit.clear()
        elif checked:
            self.result.setText("The mix changed. Check this edit again.")
            self.result.show()
        self.ideas.clear()
        self.ideas.addItem("Suggestions for this take")
        previous = self.passage.currentText()
        self.passage.clear()
        self.passage.addItems(compare.shared([self.host.plan]))
        from ..core.beatgen import engine
        self._spans = {name: start//16 for name, (start, _) in compare.passages(self.host.plan).items()}
        for name, (start, _) in compare.runs(engine.sections(self.host.plan)).items():
            self.passage.addItem(name)
            self._spans[name] = start//16
        self.chart.load(None)
        if previous and self.passage.findText(previous) >= 0:
            self.passage.setCurrentText(previous)
        self.passage.setVisible(self.passage.count() > 0)
        self.monitor.setVisible(self.passage.count() > 0)
        self.mix_check.setVisible(self.passage.count() > 0)
        self.history.clear()
        self.history.hide()
        self.undo.setVisible(bool(self.host.plan.get("directions")))
        self.observations.setText("Try “lower bass 2 dB” or “thin hats in bars 5–8”.")
        self._run("ideas")

    def _choose_phrase(self, title):
        self.passage.setCurrentText(title)
        self._passage()

    def _passage(self, *_):
        self._invalidate()
        self.chart.highlight(self._spans.get(self.passage.currentText(), -1))

    def _listen(self):
        if self._playing:
            self.silence()
        elif not self._task and self.host._can_audition() and self.passage.currentText():
            if self.host._playing:
                self.host.stop()
            self._run("listen")

    def choose(self, index):
        value = self.ideas.itemData(index)
        if value:
            self._request(value)

    def _request(self, text):
        self.edit.setText(text)
        self.check()

    def check(self):
        if not self.edit.text().strip() or self.host._busy_now:
            return
        if self._lyrics and self._verified:
            self.check_lyrics()
            return
        self._invalidate()
        self.result.setText("Checking the score…")
        self._run("check")

    def check_mix(self):
        if self.host._busy_now or self._task or not self.passage.currentText():
            return
        self._invalidate()
        self.result.setText("Checking this phrase with the current mix…")
        self._run("mix")

    def _lyric_notice(self, text):
        self._invalidate()
        self.result.setText(text)
        self.result.show()

    def _lyrics_current(self):
        if not self._lyrics:
            return True
        try:
            if (not self.host._busy_now and not self.isHidden()
                    and self._lyrics[0] == lyric_review.capture(self.host, self.passage.currentText())):
                return True
        except ValueError:
            pass
        self._lyric_notice("The beat, phrase or lyric timing changed. Check lyrics again.")
        return False

    def check_lyrics(self):
        passage = self.passage.currentText()
        if self.host._busy_now or self._task or not passage:
            return
        try:
            check = lyric_review.capture(self.host, passage)
        except ValueError as error:
            self._lyric_notice(str(error))
            return
        turn = self._turn
        question = QMessageBox(QMessageBox.Question, "Check lyric timing", "",
                               QMessageBox.Yes | QMessageBox.Cancel, self)
        question.setTextFormat(Qt.PlainText)
        question.setText(check.prompt)
        question.setDefaultButton(QMessageBox.Cancel)
        answer = question.exec()
        question.deleteLater()
        if answer != QMessageBox.Yes or self._turn != turn:
            return
        self._invalidate()
        self._lyrics = check, self.edit.text()
        if self._lyrics_current():
            self.result.setText("Checking line starts against this phrase…")
            self._run("lyrics")

    def _run(self, kind):
        self._cancel()
        state = self._state()
        plan = dict(self.host.plan, gains=state[1], mixer=state[2])
        if kind == "ideas":
            # The map and history belong to the take. Typing or checking a
            # direction should cancel only the previous direction task.
            self._ideas_task = run_task(_job, self._done, self._fail, None,
                                        None, kind, plan, "", None, self.host.sr)
            return
        source = self.host._take_ref
        samples = source[1] if source and self.host._matches_reference(plan, source) else None
        request = self.passage.currentText() if kind in ("mix", "listen") else self.edit.text().strip()
        if kind == "lyrics":
            request = self.passage.currentText(), self._lyrics[0].draft
        self._pending = state
        if kind != "listen":
            self.result.show()
        self._task = run_task(_job, self._done, self._fail, None,
                              self._turn, kind, plan, request, samples, self.host.sr)

    def _fail(self, message):
        if self._ideas_task and self.sender() is self._ideas_task.signals:
            self._ideas_task = None
            self.observations.setText("Suggestions unavailable. You can still check an edit.")
        elif self._task and self.sender() is self._task.signals:
            self._task = None
            if not self._verified:
                self._lyrics = None
            self.result.show()
            self.result.setText(message.strip().splitlines()[-1][:240])

    def _done(self, reply):
        generation, kind, data = reply
        if generation is None:
            if not self._ideas_task or self.sender() is not self._ideas_task.signals:
                return
            self._ideas_task = None
            if self.isHidden() or self._identity != self._state():
                return
            if kind == "problem":
                self.observations.setText(data)
                return
        else:
            if generation != self._turn or self.isHidden():
                return
            self._task = None
            if not self._lyrics_current():
                return
            if self._state() != self._pending:
                self.refresh()
                return
        if kind == "ideas":
            self.chart.load(data.get("map"))
            self.chart.highlight(self._spans.get(self.passage.currentText(), -1))
            self.observations.setText("  ".join(data["observations"]))
            for item in data["suggestions"]:
                self.ideas.addItem(item["label"], item["request"])
                self.ideas.setItemData(self.ideas.count()-1, item["reason"], Qt.ToolTipRole)
            past = data["history"]
            if past:
                self.ideas.addItem("Clear directions", "Clear directions")
                self.history.setText(f"Last of {len(past)}  ·  {past[-1]}")
                self.history.show()
                self.history.setToolTip("\n".join(past))
            self.ideas.setEnabled(self.ideas.count() > 1)
        elif kind in ("check", "mix", "lyrics"):
            if kind in ("mix", "lyrics"):
                if not data.get("request"):
                    self._lyrics = None
                    self.result.setText(data["detail"])
                    return
                if kind == "lyrics":
                    with QSignalBlocker(self.edit):
                        self.edit.setText(data["request"])
                    self.inspect.setEnabled(True)
                else:
                    self.edit.setText(data["request"])
            self._verified = self._pending, self.edit.text().strip()
            self._caption = f'{data["label"]}\n{data["detail"]} A/B plays before, then after.'
            self.result.setText(self._caption)
            self.result.show()
            self.preview.show()
            self.apply.show()
            self.dismiss.show()
        elif kind == "problem":
            if not self._verified:
                self._lyrics = None
            self.result.show()
            self.result.setText(data)
        elif self.host._can_audition() and not self.host._playing and self.isVisible():
            if kind != "listen":
                self.result.setText(self._caption)
            self.host._hear_direction(data)
            self._playing = True
            if kind == "listen":
                self.monitor.setText("Stop")
            else:
                self.preview.setText("Stop A/B")
            self.end.start(round(1000*len(data)/self.host.sr)+100)

    def _ready(self):
        if self.host._busy_now or not self._verified or not self._lyrics_current():
            return False
        if self._verified != (self._state(), self.edit.text().strip()):
            self._invalidate()
            self.result.setText("The take changed. Check this edit again.")
            self.result.show()
            return False
        return True

    def hear(self):
        if self._playing:
            self.silence()
        elif self._ready() and self.host._can_audition() and not self._task:
            if self.host._playing:
                self.host.stop()
            self.result.setText("Preparing this phrase before and after the edit…")
            self._run("audio")

    def commit(self):
        if not self._ready():
            return
        self._cancel()
        text = self._verified[1]
        mix = self.host._mixer()
        self.host._run_partial_update("Applying direction…", None,
            lambda p: director_moves.apply(dict(p, mixer=mix), text), [])
