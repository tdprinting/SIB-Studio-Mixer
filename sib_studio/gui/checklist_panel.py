"""Song checklist box: shows the next step to a finished song, with a button that goes there."""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal, QTimer, QSize, QEvent, QPoint
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QProgressBar,
                               QTreeWidget, QTreeWidgetItem, QToolButton, QScrollArea, QSizePolicy, QWidget)

from . import glass, theme
from ..core import checklist as C


class SongChecklist(QFrame):
    """Compact card. action_requested(action_id) asks the main window to open the right tool."""
    action_requested = Signal(str)

    def __init__(self, state, parent=None):
        super().__init__(parent)
        self.state = state
        self.setObjectName("glassCard")
        self._next = None
        self._next_text = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 8, 10, 8)
        lay.setSpacing(5)
        # one slim line: the next step, how far along the song is, and a button that does it.
        # The why/how text opens with the (i) button; every step opens with "All steps".
        head = QHBoxLayout()
        head.setSpacing(6)
        self.next_title = QLabel("")
        self.next_title.setStyleSheet("font-weight: 600; font-size: 10.5pt;")
        self.next_title.setMinimumWidth(34)
        self.next_title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)   # long titles elide, not stretch
        self.count = QLabel("")
        self.count.setObjectName("muted")
        self.do_btn = QPushButton("")
        self.do_btn.setObjectName("primary")
        self.do_btn.setCursor(Qt.PointingHandCursor)
        self.do_btn.clicked.connect(self._do)
        self.do_btn.hide()
        self.info = QToolButton()
        self.info.setText("ⓘ")
        self.info.setCheckable(True)
        self.info.setToolTip("Why this step matters and how to do it")
        self.info.toggled.connect(self._toggle_details)
        self.toggle = QToolButton()
        self.toggle.setText("All steps ▾")
        self.toggle.setCheckable(True)
        self.toggle.setToolTip("Show every step. Tick the ones the app can't see (rehearsing, listening checks).")
        self.toggle.toggled.connect(self._toggle_list)
        head.addWidget(self.next_title, 1)
        head.addWidget(self.count)
        head.addWidget(self.do_btn)
        head.addWidget(self.info)
        head.addWidget(self.toggle)
        lay.addLayout(head)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(6)
        # song progress as a tape-counter style amber strip in a dark slot
        self.bar.setStyleSheet(f"QProgressBar {{ background: {theme.SCREEN}; border: 1px solid {theme.LINE};"
                               f" border-radius: 2px; }}"
                               f"QProgressBar::chunk {{ border-radius: 1px; background: {theme.AMBER}; }}")
        lay.addWidget(self.bar)
        self.details = QWidget()
        dl = QVBoxLayout(self.details)
        dl.setContentsMargins(0, 2, 0, 0)
        dl.setSpacing(4)
        self.next_why = QLabel("")
        self.next_why.setWordWrap(True)
        self.next_why.setObjectName("muted")
        self.next_how = QLabel("")
        self.next_how.setWordWrap(True)
        dl.addWidget(self.next_why)
        dl.addWidget(self.next_how)
        row = QHBoxLayout()
        row.addStretch(1)
        self.done_btn = QPushButton("Mark done")
        self.done_btn.setToolTip("Tick this step yourself")
        self.done_btn.clicked.connect(self._mark_done)
        row.addWidget(self.done_btn)
        dl.addLayout(row)
        self.details.setVisible(False)
        lay.addWidget(self.details)
        # "All steps" opens as a floating list under the card, so it never squeezes the panels
        self.popup = QFrame(self, Qt.Popup)
        self.popup.setObjectName("glassCard")
        self.popup.setStyleSheet(f"QFrame#glassCard {{ background: {theme.POPUP if hasattr(theme, 'POPUP') else '#1b1f2e'};"
                                 " border: 1px solid rgba(255,255,255,40); border-radius: 10px; }")
        pl = QVBoxLayout(self.popup)
        pl.setContentsMargins(8, 8, 8, 8)
        hint = QLabel("Tick steps the app can't see. Double-click a step to go there.")
        hint.setObjectName("muted")
        pl.addWidget(hint)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setRootIsDecorated(True)
        self.tree.itemChanged.connect(self._item_changed)
        self.tree.itemDoubleClicked.connect(self._item_go)
        pl.addWidget(self.tree, 1)
        self.popup.installEventFilter(self)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(400)
        self._timer.timeout.connect(self.refresh)
        state.project_replaced.connect(self.refresh)
        for sig in ("tracks_changed", "track_modified", "track_params", "undo_changed"):
            s = getattr(state, sig, None)
            if s is not None:
                s.connect(lambda *_: self._timer.start())
        self.refresh()

    def poke(self):
        """Ask for a refresh soon (e.g. after lyrics or an export changed)."""
        self._timer.start()

    # ------------------------------------------------------------------ view
    def refresh(self):
        p = self.state.project
        if p is None:
            return
        st = C.status(p)
        self.count.setText(f"{st['done']}/{st['total']}")
        self.bar.setMaximum(st["total"])
        if st["done"] > getattr(self, "_last_done", st["done"]):
            glass.flash(self.count, theme.TEAL, 20)          # a step just got ticked off
        self._last_done = st["done"]
        glass.animate_value(self.bar, st["done"], 500)
        nxt = st["next"]
        self._next = nxt
        if nxt is None:
            self._next_text = "Song finished!"
            self.next_title.setToolTip("Every step is done. Export again any time you change something.")
            self.next_why.setText("Export again any time you change something.")
            self.next_how.setText("")
            self.do_btn.setVisible(False)
            self.done_btn.setVisible(False)
        else:
            s = nxt["step"]
            self._next_text = f"Next: {s.title}"
            self.next_title.setToolTip(f"{s.title}\n\n{s.why}")
            self.next_why.setText(s.why)
            self.next_how.setText(f"<span style='color:{theme.MUTED}'>How:</span> {s.how}")
            self.do_btn.setText(s.action_label or "Show me")
            self.do_btn.setToolTip(s.action_label or s.title)
            self.do_btn.setVisible(bool(s.action))
            self.done_btn.setVisible(True)
            self.done_btn.setText("Skip" if s.optional else "Mark done")
        if self.popup.isVisible():
            self._fill_tree(st)
        self.next_title.setAccessibleName(self._next_text)
        QTimer.singleShot(0, self._fit_title)

    def _fit_title(self):
        label = self.next_title
        label.setText(label.fontMetrics().elidedText(self._next_text, Qt.ElideRight, label.width()))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        QTimer.singleShot(0, self._fit_title)

    def _toggle_details(self, on):
        self.details.setVisible(on)          # the ChecklistBox follows the new height (LayoutRequest)
        self.updateGeometry()

    def _fill_tree(self, st=None):
        p = self.state.project
        st = st or C.status(p)
        self.tree.blockSignals(True)
        self.tree.clear()
        phases = {}
        for r in st["rows"]:
            s = r["step"]
            ph = phases.get(s.phase)
            if ph is None:
                ph = QTreeWidgetItem([s.phase.upper()])
                ph.setForeground(0, QColor(theme.MUTED))
                ph.setFlags(Qt.ItemIsEnabled)
                self.tree.addTopLevelItem(ph)
                phases[s.phase] = ph
            label = s.title + (" (optional)" if s.optional else "")
            if r["detail"]:
                label += f"  ·  {r['detail']}"
            if r["how"] in ("auto", "by you"):
                label += f"  ·  {r['how']}"
            it = QTreeWidgetItem([label])
            it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
            it.setCheckState(0, Qt.Checked if r["done"] else Qt.Unchecked)
            it.setData(0, Qt.UserRole, s.id)
            it.setToolTip(0, f"{s.why}\n\nHow: {s.how}\n\nDouble-click to go there.")
            if st["next"] is r:
                it.setForeground(0, QColor(theme.BLUE))
            ph.addChild(it)
        self.tree.expandAll()
        self.tree.blockSignals(False)

    def _toggle_list(self, on):
        if not on:
            self.popup.hide()
            return
        self._fill_tree()
        scr = self.screen().availableGeometry()
        w = max(self.width(), 380)
        top = self.mapToGlobal(QPoint(0, self.height() + 4))
        h = min(560, scr.bottom() - top.y() - 8)
        if h < 260:                                   # no room below: open above the card instead
            h = min(560, self.mapToGlobal(QPoint(0, 0)).y() - scr.top() - 8)
            top = self.mapToGlobal(QPoint(0, -h - 4))
        self.popup.setGeometry(top.x() + self.width() - w, top.y(), w, max(200, h))
        self.popup.show()
        self.toggle.setText("All steps ▴")

    def eventFilter(self, obj, ev):
        if obj is self.popup and ev.type() == QEvent.Hide:
            self.toggle.blockSignals(True)
            self.toggle.setChecked(False)
            self.toggle.blockSignals(False)
            self.toggle.setText("All steps ▾")
        return super().eventFilter(obj, ev)

    # ------------------------------------------------------------------ actions
    def _do(self):
        if self._next and self._next["step"].action:
            self.action_requested.emit(self._next["step"].action)

    def _mark_done(self):
        if self._next:
            C.set_tick(self.state.project, self._next["step"].id, True)
            self.refresh()

    def _item_changed(self, it, col):
        sid = it.data(0, Qt.UserRole)
        if not sid:
            return
        auto_done = C.detect(self.state.project).get(sid, (False, ""))[0]
        want = it.checkState(0) == Qt.Checked
        # ticking matches what the app detected -> go back to automatic; otherwise remember the override
        C.set_tick(self.state.project, sid, None if want == auto_done else want)
        self.refresh()

    def _item_go(self, it, col):
        sid = it.data(0, Qt.UserRole)
        step = next((s for s in C.STEPS if s.id == sid), None)
        if step and step.action:
            self.action_requested.emit(step.action)


class ChecklistBox(QScrollArea):
    """Holds the checklist card. Takes its natural height when there's room and scrolls when
    the screen is short, so the card never forces the window taller than a laptop screen."""

    def __init__(self, card, parent=None):
        super().__init__(parent)
        self.card = card
        self.setWidget(card)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.setStyleSheet("QScrollArea { background: transparent; } QScrollArea > QWidget > QWidget { background: transparent; }")
        card.installEventFilter(self)

    def eventFilter(self, obj, ev):
        if obj is self.card and ev.type() == QEvent.LayoutRequest:
            self.updateGeometry()
        return super().eventFilter(obj, ev)

    def sizeHint(self):
        h = self.card.heightForWidth(max(200, self.viewport().width())) if self.card.hasHeightForWidth() else -1
        return QSize(self.card.sizeHint().width(), (h if h > 0 else self.card.sizeHint().height()) + 2)

    def minimumSizeHint(self):
        return QSize(200, 44)
