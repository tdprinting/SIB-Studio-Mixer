"""Choose the characteristics to encourage from each Auto Producer take."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtWidgets import (QButtonGroup, QDialog, QHBoxLayout, QLabel, QPushButton,
                               QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from .workers import run_task
from ..core.beatgen import director_lessons


class TakeLesson(QDialog):
    def __init__(self, parent, plans, memory):
        super().__init__(parent)
        self.plans, self.memory = list(plans), memory
        self.expected = None
        self.changed = self._closed = False
        self._job = None
        self.picks = {}
        self.groups = {}
        self.setWindowTitle("Learn from takes")
        self.setMinimumWidth(360)
        self.resize(525, min(660, self.screen().availableGeometry().height()-80))
        self.setSizeGripEnabled(True)
        main = QVBoxLayout(self)
        main.setContentsMargins(18, 15, 18, 16)
        main.setSpacing(10)
        self.heading = QLabel("Learn from takes")
        self.heading.setTextFormat(Qt.PlainText)
        self.heading.setObjectName("big")
        main.addWidget(self.heading)
        instructions = self._label("Choose a favourite for each part or skip it. Click again to clear. "
                                   "The Director uses these differences for future beats in this genre on this PC. "
                                   "Fixed seeds and your current takes stay the same.")
        main.addWidget(instructions)
        self.area = QScrollArea()
        self.area.setFrameShape(QScrollArea.NoFrame)
        self.area.setWidgetResizable(True)
        main.addWidget(self.area, 1)
        self.state = self._label("Comparing the played notes…")
        self.state.setAccessibleName("Learning status")
        main.addWidget(self.state)
        self.undo = QPushButton("Undo last comparison")
        self.undo.setAutoDefault(False)
        self.undo.hide()
        self.undo.clicked.connect(lambda: self._submit(True))
        main.addWidget(self.undo)
        actions = QHBoxLayout()
        self.dismiss = QPushButton("Cancel")
        self.dismiss.setAutoDefault(False)
        self.dismiss.clicked.connect(self.reject)
        self.save = QPushButton("Learn my picks")
        self.save.setObjectName("primary")
        self.save.setAutoDefault(False)
        self.save.setEnabled(False)
        self.save.clicked.connect(lambda: self._submit(False))
        actions.addWidget(self.dismiss)
        actions.addWidget(self.save, 1)
        main.addLayout(actions)
        QTimer.singleShot(0, self, self._load)

    @staticmethod
    def _label(text):
        label = QLabel(text)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        return label

    def _load(self):
        if self._closed:
            return
        plans, memory = self.plans, self.memory
        self._job = run_task(lambda task: director_lessons.review(plans, memory), self._ready, self._failed)

    def _toggle(self, key, index, choices, description):
        if key in self.picks and self.picks[key] == index:
            del self.picks[key]
        else:
            self.picks[key] = index
        choice = self.picks.get(key)
        group = self.groups[key]
        for j, button in enumerate(group.buttons()):
            button.setChecked(j == choice)
        description.setText(choices[choice] if choice is not None else "Skip this part")
        self.save.setEnabled(bool(self.picks))
        self.state.setText("Only selected parts will be learned." if self.picks else "Choose any differences you like.")

    @Slot(object)
    def _ready(self, form):
        self._job = None
        if self._closed:
            return
        taught = self.expected is not None
        self.expected = form
        self.heading.setText("Learn from takes · "+form["genre"])
        self.picks.clear()
        self.groups.clear()
        inner = QWidget()
        box = QVBoxLayout(inner)
        box.setContentsMargins(0, 6, 6, 0)
        box.setSpacing(6)
        for item in form["rows"]:
            key, choices = item["key"], item["choices"]
            title = self._label(item["title"])
            title.setObjectName("cardTitle")
            box.addWidget(title)
            group = QButtonGroup(inner)
            group.setExclusive(False)
            self.groups[key] = group
            description = self._label("Skip this part")
            description.setObjectName("muted")
            row = QHBoxLayout()
            row.setSpacing(5)
            for j, name in enumerate(form["takes"]):
                button = QPushButton(name.replace(" · ", "\n"))
                button.setToolTip(choices[j])
                button.setAccessibleName(item["title"]+" · "+name)
                button.setAccessibleDescription(choices[j])
                button.setAutoDefault(False)
                button.setCheckable(True)
                button.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
                group.addButton(button, j)
                row.addWidget(button, 1)
            group.idClicked.connect(lambda index, k=key, v=choices, d=description: self._toggle(k, index, v, d))
            box.addLayout(row)
            box.addWidget(description)
            box.addSpacing(5)
        box.addStretch()
        self.area.setWidget(inner)
        self.area.setEnabled(True)
        self.undo.setVisible(form["undo"])
        self.undo.setEnabled(True)
        self.save.setEnabled(False)
        self.dismiss.setEnabled(True)
        if taught:
            self.changed = True
            self.dismiss.setText("Done")
            self.state.setText("Preferences saved on this PC." if form["undo"] else "Last comparison undone.")
        else:
            self.state.setText("Only differences are shown." if form["rows"] else
                               "No clear differences to learn. Try three new takes.")

    def _submit(self, undo):
        if not self.expected or self._job or self._closed:
            return
        plans, memory, picks, form = self.plans, self.memory, dict(self.picks), self.expected
        for widget in (self.area, self.undo, self.save, self.dismiss):
            widget.setEnabled(False)
        self.state.setText("Updating local preferences…")
        self._job = run_task(lambda task: director_lessons.teach(
            plans, memory, picks, form, undo=undo, persist=True), self._ready, self._failed)

    @Slot(str)
    def _failed(self, message):
        self._job = None
        if not self._closed:
            self.state.setText(str(message).strip().splitlines()[-1][:280])
            self.save.setEnabled(bool(self.picks))
            for widget in (self.area, self.undo, self.dismiss):
                widget.setEnabled(True)

    def done(self, code):
        if self._job and self.expected:
            return
        self._closed = True
        super().done(code)
