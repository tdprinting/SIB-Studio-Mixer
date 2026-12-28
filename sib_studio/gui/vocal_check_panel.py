"""Vocal Check page: listen to a vocal against the beat, get studio tips, fix them in one click."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QFrame,
                               QProgressBar, QToolButton)

from . import glass, theme
from .workers import run_task
from ..core import vocal_check as V
from ..core.paths import keys as _keys

SEV = {0: ("#4cd38a", "Good"), 1: ("#ffd866", "Tip"), 2: ("#ffa94d", "Fix this"), 3: ("#ff5c6c", "Problem")}


class TipCard(QFrame):
    def __init__(self, tip, on_fix, parent=None):
        super().__init__(parent)
        self.tip = tip
        self.setObjectName("glassCard")
        col, tag = SEV[tip.severity]
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 9, 12, 9)
        lay.setSpacing(3)
        top = QHBoxLayout()
        dot = QLabel(f"<span style='color:{col}; font-size:13pt'>●</span>")
        title = QLabel(f"<b>{tip.title}</b>")
        title.setWordWrap(True)
        area = QLabel(f"{tip.area} · {tag}" + (f" · {tip.metric}" if tip.metric else ""))
        area.setObjectName("muted")
        top.addWidget(dot)
        top.addWidget(title, 1)
        top.addWidget(area)
        lay.addLayout(top)
        if tip.severity:
            d = QLabel(tip.detail)
            d.setWordWrap(True)
            d.setObjectName("muted")
            lay.addWidget(d)
        if tip.fix:
            row = QHBoxLayout()
            self.done = QLabel("")
            self.done.setObjectName("muted")
            self.btn = QPushButton(tip.fix_label or "Fix it")
            self.btn.setObjectName("primary" if tip.severity >= 2 else "")
            self.btn.clicked.connect(lambda: on_fix(self))
            row.addWidget(self.done, 1)
            row.addWidget(self.btn)
            lay.addLayout(row)

    def mark_done(self, text):
        if hasattr(self, "btn"):
            self.btn.setEnabled(False)
            self.btn.setText("Done ✓")
            self.done.setText(text + _keys("  ·  Ctrl+Z undoes it"))


class VocalCheckPanel(QWidget):
    def __init__(self, state, window=None, parent=None):
        super().__init__(parent)
        self.state = state
        self.win = window
        self.report = None
        self.cards = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)
        top = QFrame()
        top.setObjectName("glassCard")
        tl = QVBoxLayout(top)
        tl.setContentsMargins(12, 10, 12, 10)
        intro = QLabel("Listens to a vocal next to the beat like an engineer would: recording quality, timing, "
                       "pitch, tone and the mix. Every tip has a one-click fix.")
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        tl.addWidget(intro)
        row = QHBoxLayout()
        self.track = QComboBox()
        self.track.setToolTip("Which vocal track to check")
        self.go = QPushButton("Listen && check")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self.run)
        row.addWidget(self.track, 1)
        row.addWidget(self.go)
        tl.addLayout(row)
        self.prog = QProgressBar()
        self.prog.setRange(0, 100)
        self.prog.setTextVisible(False)
        self.prog.setFixedHeight(5)
        self.prog.hide()
        tl.addWidget(self.prog)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        tl.addWidget(self.status)
        lay.addWidget(top)
        # score
        self.score_card = QFrame()
        self.score_card.setObjectName("glassCard")
        sl = QHBoxLayout(self.score_card)
        sl.setContentsMargins(14, 10, 14, 10)
        self.score = QLabel("")
        self.score.setStyleSheet("font-size: 26pt; font-weight: 800;")
        self.verdict = QLabel("")
        self.verdict.setWordWrap(True)
        self.fix_all = QPushButton("Fix all")
        self.fix_all.setToolTip("Apply every suggested fix (each one is still undoable with Ctrl+Z)")
        self.fix_all.clicked.connect(self._fix_all)
        sl.addWidget(self.score)
        sl.addWidget(self.verdict, 1)
        sl.addWidget(self.fix_all)
        self.score_card.hide()
        lay.addWidget(self.score_card)
        self.list = QVBoxLayout()
        self.list.setSpacing(6)
        lay.addLayout(self.list)
        self.good_toggle = QToolButton()
        self.good_toggle.setCheckable(True)
        self.good_toggle.toggled.connect(self._toggle_good)
        self.good_toggle.hide()
        lay.addWidget(self.good_toggle, 0, Qt.AlignLeft)
        self.good_box = QVBoxLayout()
        self.good_box.setSpacing(6)
        lay.addLayout(self.good_box)
        lay.addStretch(1)
        state.project_replaced.connect(self._fill_tracks)
        state.tracks_changed.connect(self._fill_tracks)
        state.selected_track_changed.connect(lambda *_: self._follow_selection())
        self._fill_tracks()

    # ------------------------------------------------------------------ tracks
    def _fill_tracks(self):
        p = self.state.project
        cur = self.track.currentData()
        self.track.blockSignals(True)
        self.track.clear()
        if p:
            for t in p.vocal_tracks():
                self.track.addItem(f"{t.name}  ({t.role}{', empty' if not t.clips else ''})", t.id)
        i = self.track.findData(cur)
        if i < 0:
            i = next((k for k in range(self.track.count())
                      if p and p.track(self.track.itemData(k)) and p.track(self.track.itemData(k)).clips), 0)
        self.track.setCurrentIndex(i)
        self.track.blockSignals(False)

    def _follow_selection(self):
        tid = self.state.current_track
        i = self.track.findData(tid)
        if i >= 0:
            self.track.setCurrentIndex(i)

    # ------------------------------------------------------------------ run
    def run(self):
        p = self.state.project
        t = p.track(self.track.currentData()) if p and self.track.currentData() else None
        if t is None:
            self.status.setText("Add a vocal track and record something first.")
            return
        self.go.setEnabled(False)
        self.prog.show()
        self.prog.setValue(0)

        def job(task):
            return V.check_vocal(p, t, progress=lambda txt, frac: task.report(txt, frac))

        def prog(txt, frac):
            self.status.setText(txt)
            self.prog.setValue(int(frac * 100))

        def done(rep):
            self.go.setEnabled(True)
            self.prog.hide()
            self.status.setText("")
            self.show_report(rep)

        def err(tb):
            self.go.setEnabled(True)
            self.prog.hide()
            self.status.setText("Couldn't finish the check: " + tb.strip().splitlines()[-1][:160])

        run_task(job, done, err, prog)

    def show_report(self, rep):
        self.report = rep
        for c in self.cards:
            c.setParent(None)
            c.deleteLater()
        self.cards = []
        def score_txt(v):                      # colour follows the number as it rolls up
            col = "#4cd38a" if v >= 85 else "#ffd866" if v >= 65 else "#ffa94d"
            return f"<span style='color:{col}'>{int(round(v))}</span>"
        glass.count_up(self.score, rep.score, score_txt, 750)
        bad = [t for t in rep.tips if t.severity >= 2]
        self.verdict.setText(f"<b>{rep.verdict}</b><br><span style='color:{theme.MUTED}'>{rep.track_name}: "
                             + (f"{len(bad)} thing{'s' if len(bad) != 1 else ''} worth fixing" if bad
                                else "nothing major left") + "</span>")
        n = len(rep.fixable())
        self.fix_all.setText(f"Fix all ({n})")
        self.fix_all.setEnabled(n > 0)
        self.score_card.show()
        good = [t for t in rep.tips if t.severity == 0]
        for tip in rep.tips:
            if tip.severity == 0:
                continue
            card = TipCard(tip, self._fix)
            card.hide()
            self.list.addWidget(card)
            self.cards.append(card)
        for tip in good:
            card = TipCard(tip, self._fix)
            card.setVisible(self.good_toggle.isChecked())
            self.good_box.addWidget(card)
            self.cards.append(card)
        self.good_toggle.setVisible(bool(good))
        self._toggle_good(self.good_toggle.isChecked())
        glass.stagger_in([c for c in self.cards if c.tip.severity != 0], step_ms=60, ms=220, slide=8)

    def _toggle_good(self, on):
        n = sum(1 for c in self.cards if c.tip.severity == 0)
        self.good_toggle.setText(f"{'▾' if on else '▸'}  What's already good ({n})")
        for c in self.cards:
            if c.tip.severity == 0:
                c.setVisible(on)

    # ------------------------------------------------------------------ fixes
    def _fix(self, card, batch=False):
        p = self.state.project
        t = p.track(self.report.track_id) if p and self.report else None
        if t is None:
            return
        fix = card.tip.fix
        if fix["type"] in ("analyse", "automatch"):
            w = self.win or self.window()
            if fix["type"] == "analyse" and hasattr(w, "auto"):
                w._show_tab(w.auto)
                w.auto.analyze()
            elif hasattr(w, "_automatch"):
                w._automatch()
            card.mark_done("Started – press Listen & check again when it finishes")
            return
        if not batch:
            self.state.push_undo(card.tip.fix_label or "Vocal Check fix")
        msg = V.apply_fix(p, t, fix)
        ids = [t.id] + ([fix["track"]] if fix.get("track") else [])
        if fix["type"] == "nudge" or fix["type"] == "clip_gain":
            p.invalidate(t)
        if fix["type"] in ("volume", "pan"):
            p.dirty = True
            self.state.track_params.emit(t.id)
        elif fix["type"] == "send":
            p.dirty = True
            self.state.track_params.emit(t.id)
            self.state.track_modified.emit("__send__")
        else:
            self.state.modified(ids)
        self.state.tracks_changed.emit()
        card.mark_done(msg)
        if not batch:
            self.state.status.emit(f"Vocal Check: {msg}")

    def _fix_all(self):
        cards = [c for c in self.cards if c.tip.fix and c.tip.severity >= 1 and getattr(c, "btn", None)
                 and c.btn.isEnabled() and c.tip.fix["type"] not in ("analyse", "automatch")]
        if not cards:
            return
        self.state.push_undo("Vocal Check: fix all")
        for c in cards:
            self._fix(c, batch=True)
        self.fix_all.setEnabled(False)
        self.state.status.emit(f"Vocal Check applied {len(cards)} fixes. Ctrl+Z undoes them all; check again to see the new score.")
