"""Preview an individual insert through the studio's output-only playback stream."""
from __future__ import annotations

from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from ..core.effects import METERED_INSERTS, REGISTRY
from ..core.fx_audition import REMOVAL_INSERTS, render_preview
from .widgets import ReductionMeter, fmt_time
from .workers import run_task


class InsertAuditionDialog(QDialog):
    def __init__(self, studio, project, target, track, chain, index, span):
        super().__init__(studio)
        self.studio = studio
        self._args = project, target, track, chain, index, span
        self._job = None
        self._result = None
        self._side = None
        effect = REGISTRY[chain[index]["id"]]
        self.setWindowTitle(f"Insert audition · {effect.name}")
        self.setMinimumWidth(410)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        title = QLabel(effect.name)
        title.setObjectName("big")
        layout.addWidget(title)
        start, stop = (fmt_time(pos, project.sr) for pos in span)
        description = "Compare the input and output of this insert, including the effects before it."
        if chain[index].get("automation"):
            description += " The processed version follows this insert’s automation."
        if effect.id == "dereverb":
            description += " Removed plays the room reduction before output trim."
        intro = QLabel(f"{start} to {stop} · A/B matched loudness\n{description}")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        layout.addWidget(intro)

        row = QHBoxLayout()
        self.buttons = []
        modes = ["Bypassed", "Processed"]
        if effect.id in REMOVAL_INSERTS:
            modes.append("Removed")
        elif effect.needs_sidechain:
            modes.append("Detector")
        for side, name in enumerate(modes):
            button = QPushButton(name)
            button.setCheckable(True)
            button.clicked.connect(lambda _checked, side=side: self.listen(side))
            row.addWidget(button)
            self.buttons.append(button)
        if len(modes) > 2:
            self.buttons[-1].setToolTip("Hear what triggers this effect." if effect.needs_sidechain
                                       else "Hear the signal that this effect removes.")
        self.stop = QPushButton("Stop")
        self.stop.clicked.connect(studio.stop_take_audition)
        self.stop.setEnabled(False)
        row.addWidget(self.stop)
        layout.addLayout(row)
        self.meter = None
        if effect.id in METERED_INSERTS:
            self.meter = ReductionMeter("Peak reduction")
            self.meter.setToolTip("Maximum detector reduction within this preview before makeup or parallel mix.")
            layout.addWidget(self.meter)
        self.status = QLabel("Choose a version to listen.")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        close = QDialogButtonBox(QDialogButtonBox.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)
        QShortcut(QKeySequence("Space"), self, activated=studio.stop_take_audition)

    @property
    def preparing(self):
        return self._job is not None

    def listen(self, side):
        self._side = side
        self._update_controls()
        if self.studio.engine.take_audition is not None:
            self.studio.engine.take_audition.side = side
            self._say_playing()
        elif self._result is not None:
            self._start_output()
        elif self._job is None:
            self.status.setText("Preparing the excerpt…")

            def prepare(task):
                return render_preview(*self._args, cancel=lambda: task.cancelled)

            def ready(result):
                if self._job is task:
                    self._job = None
                    self._result = result
                    if self.meter is not None:
                        self.meter.set_reduction(result.peak_reduction)
                    self._start_output()

            def failed(trace):
                if self._job is task:
                    self.playback_ended()
                    self.status.setText(trace.strip().splitlines()[-1])

            task = self._job = run_task(prepare, ready, failed)

    def _start_output(self):
        try:
            self.studio.start_take_audition(self._result.buffers, self._side)
        except Exception as exc:
            self.playback_ended()
            self.status.setText(f"Couldn't start audio · {exc}")
        else:
            self._say_playing()

    def _say_playing(self):
        messages = {"Bypassed": "Listening with the insert bypassed", "Processed": "Listening with the insert on",
                    "Removed": "Listening to the removed signal", "Detector": "Listening to the detector source"}
        self.status.setText(f"{messages[self.buttons[self._side].text()]} · Space to stop")

    def _update_controls(self):
        for side, button in enumerate(self.buttons):
            button.setChecked(self._side == side)
        self.stop.setEnabled(self._side is not None)

    def playback_ended(self):
        if self._job is not None:
            self._job.cancelled = True
            self._job = None
        if self._side is not None:
            self.status.setText("Preview stopped.")
        self._side = None
        self._update_controls()
