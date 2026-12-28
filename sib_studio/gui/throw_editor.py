"""Edit the timing and sound of throws on a vocal lane."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
                               QHBoxLayout, QLabel, QListWidget, QPushButton, QSpinBox, QStackedWidget,
                               QVBoxLayout, QWidget)

from ..core import vocal_throws
from .widgets import fmt_time


class ThrowEditor(QDialog):
    def __init__(self, parent, track, sr, span=None):
        super().__init__(parent)
        self.original = [dict(throw) for throw in track.throws]
        self.entries = [dict(throw) for throw in self.original]
        self.sr, self.span = sr, span
        self._loading = False
        self.setWindowTitle("Vocal throws")
        self.resize(570, 470)
        layout = QVBoxLayout(self)
        title = QLabel("Vocal throws")
        title.setObjectName("big")
        layout.addWidget(title)
        lane = QLabel(track.name)
        lane.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(lane)

        self.list = QListWidget()
        self.list.setAccessibleName("Throws on the current vocal lane")
        self.list.setMinimumHeight(115)
        layout.addWidget(self.list, 1)
        tools = QHBoxLayout()
        self.add_button = QPushButton("Add at selection")
        self.add_button.clicked.connect(self._add)
        self.add_button.setEnabled(span is not None)
        self.add_button.setToolTip("Select a range or a single vocal clip in the timeline to add a throw.")
        self.remove_button = QPushButton("Remove throw")
        self.remove_button.clicked.connect(self._remove)
        self.move_button = QPushButton("Use selection")
        self.move_button.setToolTip("Use the selected timeline range as the source for this throw.")
        self.move_button.clicked.connect(self._move)
        tools.addWidget(self.add_button, 1)
        tools.addWidget(self.move_button, 1)
        tools.addWidget(self.remove_button, 1)
        layout.addLayout(tools)

        self.controls = QWidget()
        form = QFormLayout(self.controls)
        self.kind = QComboBox()
        for kind, label in vocal_throws.NAMES.items():
            self.kind.addItem(label, kind)
        form.addRow("Type", self.kind)
        self.amount = QDoubleSpinBox()
        self.amount.setRange(-48, 12)
        self.amount.setDecimals(1)
        self.amount.setSuffix(" dB")
        self.amount.setToolTip("Level of the throw. The source vocal level stays the same.")
        form.addRow("Throw level", self.amount)
        self.pages = QStackedWidget()
        form.addRow(self.pages)

        self.delay_page = QWidget()
        delay = QFormLayout(self.delay_page)
        delay.setContentsMargins(0, 0, 0, 0)
        self.division = QComboBox()
        for division, name in vocal_throws.DIVISIONS.items():
            self.division.addItem(f"{name} ({division})", division)
        delay.addRow("Echo timing", self.division)
        self.repeats = QSpinBox()
        self.repeats.setRange(1, 10)
        self.repeats.setToolTip("Maximum number of echoes. Quiet repeats fade away sooner.")
        delay.addRow("Max echoes", self.repeats)
        self.feedback = QDoubleSpinBox()
        self.feedback.setRange(0, 95)
        self.feedback.setDecimals(1)
        self.feedback.setSuffix("%")
        self.feedback.setToolTip("How much signal carries from one echo to the next.")
        delay.addRow("Feedback", self.feedback)
        self.ping_pong = QCheckBox("Alternate left and right")
        delay.addRow(self.ping_pong)
        self.pages.addWidget(self.delay_page)

        self.space_page = QWidget()
        space = QFormLayout(self.space_page)
        space.setContentsMargins(0, 0, 0, 0)
        self.decay = QDoubleSpinBox()
        self.decay.setRange(0.15, 6.0)
        self.decay.setDecimals(2)
        self.decay.setSingleStep(0.1)
        self.decay.setSuffix(" s")
        space.addRow("Decay", self.decay)
        self.pages.addWidget(self.space_page)
        labels = [form.labelForField(self.kind), form.labelForField(self.amount),
                  delay.labelForField(self.division), delay.labelForField(self.repeats),
                  delay.labelForField(self.feedback), space.labelForField(self.decay)]
        label_width = max(label.sizeHint().width() for label in labels)
        for label in labels:
            label.setMinimumWidth(label_width)
        layout.addWidget(self.controls)

        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setObjectName("muted")
        layout.addWidget(self.hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply | QDialogButtonBox.StandardButton.Cancel)
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Apply)
        self.apply_button.setObjectName("primary")
        self.apply_button.clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self.list.currentRowChanged.connect(self._load)
        self.kind.currentIndexChanged.connect(self._set_kind)
        self.amount.valueChanged.connect(lambda value: self._update("amount_db", value))
        self.division.currentIndexChanged.connect(lambda _: self._update("division", self.division.currentData()))
        self.repeats.valueChanged.connect(lambda value: self._update("repeats", value))
        self.feedback.valueChanged.connect(lambda value: self._update("feedback", value / 100))
        self.ping_pong.toggled.connect(lambda on: self._update("ping_pong", on))
        self.decay.valueChanged.connect(lambda value: self._update("decay_s", value))
        starting_row = next((i for i, item in enumerate(self.entries)
                             if span and item["start"] < span[1] and item["end"] > span[0]), 0)
        self._refresh(starting_row)

    def _label(self, entry):
        kind = entry.get("kind", "delay")
        name = vocal_throws.NAMES.get(kind, "Throw")
        return f"{name}   ·   {fmt_time(entry['start'], self.sr)} – {fmt_time(entry['end'], self.sr)}"

    def _refresh(self, row):
        self.list.clear()
        for entry in self.entries:
            self.list.addItem(self._label(entry))
        self.list.setCurrentRow(min(row, len(self.entries) - 1))
        self._load(self.list.currentRow())

    def _load(self, row):
        active = 0 <= row < len(self.entries)
        self.controls.setVisible(active)
        self.remove_button.setEnabled(active)
        self.move_button.setEnabled(active and self.span is not None and
                                    self.span != (self.entries[row]["start"], self.entries[row]["end"]))
        self.apply_button.setEnabled(self.entries != self.original)
        if not active:
            text = "Add a throw to the current selection." if self.span else "Select part of the vocal in the timeline to add a throw."
            self.hint.setText(text)
            return
        entry = vocal_throws.settings(self.entries[row])
        kind = entry["kind"]
        self._loading = True
        self.kind.setCurrentIndex(self.kind.findData(kind))
        self.amount.setValue(entry["amount_db"])
        self.division.setCurrentIndex(self.division.findData(entry["division"]))
        self.repeats.setValue(entry["repeats"])
        self.feedback.setValue(entry["feedback"] * 100)
        self.ping_pong.setChecked(entry["ping_pong"])
        self.decay.setValue(entry["decay_s"])
        self._loading = False
        self.pages.setCurrentWidget(self.delay_page if kind == "delay" else self.space_page)
        self.hint.setText({"delay": "Echoes follow the song tempo.", "reverb": "Reverb extends after the selection.",
                           "reverse": "The swell builds into the start of the selection."}.get(kind, "Choose a throw type."))

    def _update(self, key, value):
        row = self.list.currentRow()
        if self._loading or row < 0:
            return
        self.entries[row][key] = value
        self.apply_button.setEnabled(self.entries != self.original)

    def _set_kind(self, _index):
        if self._loading or self.list.currentRow() < 0:
            return
        self._update("kind", self.kind.currentData())
        row = self.list.currentRow()
        self.list.item(row).setText(self._label(self.entries[row]))
        self._load(row)

    def _add(self):
        if self.span is not None:
            self.entries.append(vocal_throws.new_throw(*self.span))
            self._refresh(len(self.entries) - 1)

    def _remove(self):
        row = self.list.currentRow()
        if row >= 0:
            self.entries.pop(row)
            self._refresh(row)

    def _move(self):
        row = self.list.currentRow()
        if row >= 0 and self.span is not None:
            self.entries[row]["start"], self.entries[row]["end"] = self.span
            self.list.item(row).setText(self._label(self.entries[row]))
            self._load(row)
