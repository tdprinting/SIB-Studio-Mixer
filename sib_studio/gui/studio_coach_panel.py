"""Studio Coach panel: holistic song-wide writing, production, recording, vocal/ad-lib mixing & mastering coach."""
from __future__ import annotations

from html import escape

from PySide6.QtCore import Qt, QEasingCurve, QRectF, QVariantAnimation, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen
from PySide6.QtWidgets import (
    QComboBox, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPlainTextEdit, QProgressBar, QPushButton,
    QTabWidget, QToolButton, QVBoxLayout, QWidget,
)

from . import glass, theme
from .workers import run_task
from ..core import studio_coach as SC
from ..core.paths import keys as _keys

SEV = {
    0: ("#4cd38a", "Good"),
    1: ("#ffd866", "Tip"),
    2: ("#ffa94d", "Fix this"),
    3: ("#ff5c6c", "Priority"),
}


def _score_color(score: float) -> str:
    if score >= 85:
        return "#4cd38a"
    if score >= 68:
        return "#ffd866"
    if score >= 50:
        return "#ffa94d"
    return "#ff5c6c"


class ScoreRing(QWidget):
    """Animated circular studio-readiness gauge with theme-aware luminous arc."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(68, 68)
        self._val = 0.0
        self._anim = QVariantAnimation(self)
        self._anim.setEasingCurve(QEasingCurve.OutCubic)
        self._anim.valueChanged.connect(self._set_val)

    def _set_val(self, v):
        self._val = float(v)
        self.update()

    def set_score(self, target: float):
        self._anim.stop()
        target = float(max(0.0, min(100.0, target)))
        d = glass.dur(680)
        if d == 0:
            self._set_val(target)
            return
        self._anim.setDuration(d)
        self._anim.setStartValue(self._val)
        self._anim.setEndValue(target)
        self._anim.start()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        r = QRectF(7, 7, self.width() - 14, self.height() - 14)
        # Background track ring
        track_col = QColor(theme.LINE_HI)
        track_col.setAlpha(120)
        p.setPen(QPen(track_col, 5.5, Qt.SolidLine, Qt.RoundCap))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(r)
        # Active score sweep
        col = QColor(_score_color(self._val))
        span = int(round(-360.0 * 16.0 * (self._val / 100.0)))
        if span != 0:
            if theme.current_theme() == "glass":
                halo = QColor(col); halo.setAlpha(65)
                p.setPen(QPen(halo, 10.0, Qt.SolidLine, Qt.RoundCap))
                p.drawArc(r, 90 * 16, span)
            p.setPen(QPen(col, 5.5, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r, 90 * 16, span)
        # Center numeric readout
        p.setPen(col)
        p.setFont(QFont("Segoe UI", 16, QFont.Bold))
        p.drawText(self.rect(), Qt.AlignCenter, f"{int(round(self._val))}")
        p.end()


class CoachCard(QFrame):
    """One actionable coaching card with optional one-click fix and/or jump-to-tool button."""

    def __init__(self, item: SC.CoachItem, on_fix, on_action, parent=None):
        super().__init__(parent)
        self.item = item
        self.setObjectName("glassCard")
        col, tag = SEV.get(item.severity, SEV[1])
        lay = QVBoxLayout(self)
        lay.setContentsMargins(11, 8, 11, 8)
        lay.setSpacing(4)

        top = QHBoxLayout()
        top.setSpacing(6)
        dot = QLabel(f"<span style='color:{col}; font-size:12pt'>●</span>")
        title = QLabel(f"<b>{escape(item.title)}</b>")
        title.setWordWrap(True)
        meta_parts = [item.pillar, tag]
        if item.metric:
            meta_parts.append(item.metric)
        meta = QLabel(" · ".join(meta_parts))
        meta.setObjectName("muted")
        top.addWidget(dot)
        top.addWidget(title, 1)
        top.addWidget(meta)
        lay.addLayout(top)

        if item.detail:
            detail = QLabel(item.detail)
            detail.setTextFormat(Qt.PlainText)
            detail.setWordWrap(True)
            detail.setObjectName("muted")
            lay.addWidget(detail)

        if item.fix or item.action:
            row = QHBoxLayout()
            row.setSpacing(6)
            self.done_lbl = QLabel("")
            self.done_lbl.setTextFormat(Qt.PlainText)
            self.done_lbl.setObjectName("muted")
            row.addWidget(self.done_lbl, 1)
            if item.action:
                self.go_btn = QPushButton(item.action_label or "Open tool")
                self.go_btn.setCursor(Qt.PointingHandCursor)
                self.go_btn.clicked.connect(lambda: on_action(item.action))
                row.addWidget(self.go_btn)
            if item.fix:
                self.fix_btn = QPushButton(item.fix_label or "Fix it")
                self.fix_btn.setCursor(Qt.PointingHandCursor)
                if item.severity >= 2:
                    self.fix_btn.setObjectName("primary")
                self.fix_btn.clicked.connect(lambda: on_fix(self))
                row.addWidget(self.fix_btn)
            lay.addLayout(row)
        glass.polish_buttons(self)

    def mark_done(self, text: str):
        if hasattr(self, "fix_btn"):
            self.fix_btn.setEnabled(False)
            self.fix_btn.setText("Done ✓")
        if hasattr(self, "done_lbl"):
            self.done_lbl.setText(text + _keys("  ·  Ctrl+Z undoes"))


class StudioCoachPanel(QWidget):
    """Comprehensive song coach: 5-pillar audit, one-click studio recipes, and interactive Q&A."""

    action_requested = Signal(str)

    def __init__(self, state, window=None, parent=None):
        super().__init__(parent)
        self.state = state
        self.win = window
        self.report: SC.SongCoachReport | None = None
        self._prev_score: int | None = None
        self._active_pillar: str | None = None
        self._cards: list[CoachCard] = []

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(8)

        # ---------------- Top command card
        top = QFrame()
        top.setObjectName("glassCard")
        tl = QVBoxLayout(top)
        tl.setContentsMargins(12, 10, 12, 10)
        tl.setSpacing(7)

        intro = QLabel(
            "Your studio producer & mix engineer. Audits lyrics, flow, beat pocket, recordings, "
            "vocal balance and mastering. Review the suggestions, then choose which edits to apply."
        )
        intro.setWordWrap(True)
        intro.setObjectName("muted")
        tl.addWidget(intro)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        self.audit_btn = QPushButton("Audit full song")
        self.audit_btn.setObjectName("primary")
        self.audit_btn.setCursor(Qt.PointingHandCursor)
        self.audit_btn.clicked.connect(self.run_audit)
        self.fix_all_btn = QPushButton("Fix all")
        self.fix_all_btn.setEnabled(False)
        self.fix_all_btn.setCursor(Qt.PointingHandCursor)
        self.fix_all_btn.setToolTip("Apply the visible fixes once, excluding actions that open a tool. Ctrl+Z undoes the batch.")
        self.fix_all_btn.clicked.connect(self._fix_all)
        btn_row.addWidget(self.audit_btn, 1)
        btn_row.addWidget(self.fix_all_btn)
        tl.addLayout(btn_row)

        quick_row = QGridLayout()
        quick_row.setSpacing(5)
        for index, (label, kind, tip) in enumerate((
            ("Studio Polish", "studio_polish", "One-click polish: blend layers L/R, wire ducked sends, add phrase throws & master"),
            ("Vocal stack", "setup_vocal_stack", "Add studio Lead, Hook, Double L/R and Ad-libs L/R lanes with chains & sends"),
            ("Blend layers", "blend_layers", "Carve, pan L/R, level and add delay/reverb space to doubles & ad-libs around the lead"),
            ("Studio sends", "shared_sends", "Set BPM-synced shared Reverb & Delay bus sends across all vocal tracks"),
        )):
            qb = QPushButton(label)
            qb.setToolTip(tip)
            qb.setCursor(Qt.PointingHandCursor)
            qb.clicked.connect(lambda _=False, k=kind, l=label: self._run_quick_recipe(k, l))
            quick_row.addWidget(qb, index // 2, index % 2)
        tl.addLayout(quick_row)

        self.prog = QProgressBar()
        self.prog.setRange(0, 100)
        self.prog.setTextVisible(False)
        self.prog.setFixedHeight(5)
        self.prog.hide()
        tl.addWidget(self.prog)

        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        tl.addWidget(self.status)
        lay.addWidget(top)

        # ---------------- Sub-tabs: Song Audit | Ask the Coach
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs, 1)

        # Tab 1: Song Audit
        audit_tab = QWidget()
        al = QVBoxLayout(audit_tab)
        al.setContentsMargins(4, 6, 4, 4)
        al.setSpacing(7)

        self.score_card = QFrame()
        self.score_card.setObjectName("glassCard")
        scl = QVBoxLayout(self.score_card)
        scl.setContentsMargins(12, 10, 12, 10)
        scl.setSpacing(6)

        srow = QHBoxLayout()
        srow.setSpacing(10)
        self.score_ring = ScoreRing()
        self.overall_lbl = QLabel("")
        self.overall_lbl.hide()   # kept for test/caller compatibility; visual gauge is score_ring
        self.stage_lbl = QLabel("")
        self.stage_lbl.setWordWrap(True)
        srow.addWidget(self.score_ring)
        srow.addWidget(self.stage_lbl, 1)
        scl.addLayout(srow)

        # Pillar score filter buttons (2 rows of 3)
        pgrid = QGridLayout()
        pgrid.setSpacing(4)
        self.pillar_btns: dict[str | None, QPushButton] = {}
        choices: list[tuple[str | None, str]] = [(None, "All")] + [(p, p) for p in SC.PILLARS]
        for idx, (key, lbl) in enumerate(choices):
            b = QPushButton(lbl)
            b.setCheckable(True)
            b.setChecked(key is None)
            b.setCursor(Qt.PointingHandCursor)
            b.clicked.connect(lambda _=False, k=key: self._select_pillar(k))
            pgrid.addWidget(b, idx // 3, idx % 3)
            self.pillar_btns[key] = b
        scl.addLayout(pgrid)
        self.score_card.hide()
        al.addWidget(self.score_card)

        self.issues_box = QVBoxLayout()
        self.issues_box.setSpacing(6)
        al.addLayout(self.issues_box)

        self.good_toggle = QToolButton()
        self.good_toggle.setCheckable(True)
        self.good_toggle.toggled.connect(self._toggle_good)
        self.good_toggle.hide()
        al.addWidget(self.good_toggle, 0, Qt.AlignLeft)

        self.good_box = QVBoxLayout()
        self.good_box.setSpacing(6)
        al.addLayout(self.good_box)
        al.addStretch(1)
        self.tabs.addTab(audit_tab, "Song Audit")

        # Tab 2: Ask the Coach
        ask_tab = QWidget()
        kl = QVBoxLayout(ask_tab)
        kl.setContentsMargins(4, 6, 4, 4)
        kl.setSpacing(7)

        qrow = QHBoxLayout()
        self.q_input = QLineEdit()
        self.q_input.setPlaceholderText("Improve my lead · lower my doubles 2 dB · write a bar about home")
        self.q_input.returnPressed.connect(self._ask_now)
        ask_btn = QPushButton("Ask")
        ask_btn.setObjectName("primary")
        ask_btn.clicked.connect(self._ask_now)
        qrow.addWidget(self.q_input, 1)
        qrow.addWidget(ask_btn)
        kl.addLayout(qrow)

        tgrid = QGridLayout()
        tgrid.setSpacing(4)
        for idx, (label, query) in enumerate(SC.QUICK_TOPICS):
            # A two-line topic should not set the minimum width of every
            # page in the tools dock. Keep the full wording for accessibility.
            split = min((i for i, ch in enumerate(label) if ch == " "),
                        key=lambda i: abs(len(label) - 2*i), default=-1)
            tb = QPushButton((label[:split] + "\n" + label[split+1:] if split > 0 else label)
                             .replace("&", "&&"))
            tb.setAccessibleName(label)
            tb.setToolTip(label)
            tb.setCursor(Qt.PointingHandCursor)
            tb.clicked.connect(lambda _=False, q=query: self._ask_topic(q))
            tgrid.addWidget(tb, idx // 2, idx % 2)
        kl.addLayout(tgrid)

        self.answer_card = QFrame()
        self.answer_card.setObjectName("glassCard")
        acl = QVBoxLayout(self.answer_card)
        acl.setContentsMargins(12, 10, 12, 10)
        acl.setSpacing(6)
        self.ans_title = QLabel("<b>Pick a topic or ask a question</b>")
        self.ans_title.setWordWrap(True)
        self.ans_body = QLabel(
            "Studio Coach reads your project's key, BPM, beat pocket and tracks to give tailored advice."
        )
        self.ans_body.setTextFormat(Qt.PlainText)
        self.ans_body.setTextInteractionFlags(Qt.TextSelectableByMouse | Qt.TextSelectableByKeyboard)
        self.ans_body.setWordWrap(True)
        self.ans_body.setObjectName("muted")
        self.ans_steps = QLabel("")
        self.ans_steps.setWordWrap(True)
        self.ans_steps.setTextFormat(Qt.RichText)
        acl.addWidget(self.ans_title)
        acl.addWidget(self.ans_body)
        acl.addWidget(self.ans_steps)

        arow = QHBoxLayout()
        arow.addStretch(1)
        self.ans_go_btn = QPushButton("")
        self.ans_go_btn.hide()
        self.ans_fix_btn = QPushButton("")
        self.ans_fix_btn.setObjectName("primary")
        self.ans_fix_btn.hide()
        arow.addWidget(self.ans_go_btn)
        arow.addWidget(self.ans_fix_btn)
        acl.addLayout(arow)
        kl.addWidget(self.answer_card)
        kl.addStretch(1)
        self.tabs.addTab(ask_tab, "Ask the Coach")

        self._ans_fix = None
        self._ans_action = ""
        self.ans_go_btn.clicked.connect(lambda: self._trigger_action(self._ans_action))
        self.ans_fix_btn.clicked.connect(self._apply_answer_fix)

        # Tab 3: Song Builder (Writing & Producing Blueprint + Ad-lib Cue Sheet)
        build_tab = QWidget()
        bl = QVBoxLayout(build_tab)
        bl.setContentsMargins(4, 6, 4, 4)
        bl.setSpacing(7)

        bcard = QFrame()
        bcard.setObjectName("glassCard")
        bf = QFormLayout(bcard)
        bf.setContentsMargins(10, 9, 10, 9)
        bf.setSpacing(6)
        self.sb_vibe = QComboBox()
        self.sb_vibe.addItems(list(SC.SONG_VIBES.keys()))
        bf.addRow("Vibe", self.sb_vibe)
        self.sb_struct = QComboBox()
        for form in SC.SONG_STRUCTURES:
            self.sb_struct.addItem(form.partition(" (")[0], form)
        structure = QLabel()
        structure.setWordWrap(True)
        structure.setObjectName("muted")

        def show_form():
            structure.setText(self.sb_struct.currentData().partition(" (")[2].rstrip(")"))

        self.sb_struct.currentIndexChanged.connect(show_form)
        show_form()
        bf.addRow("Structure", self.sb_struct)
        bf.addRow(structure)
        self.sb_concept = QLineEdit()
        self.sb_concept.setPlaceholderText("One-line song idea (e.g. came up from nothing, late nights in the booth)")
        bf.addRow("Concept", self.sb_concept)
        brow = QHBoxLayout()
        gen_btn = QPushButton("Generate blueprint")
        gen_btn.setObjectName("primary")
        gen_btn.setCursor(Qt.PointingHandCursor)
        gen_btn.clicked.connect(self._generate_blueprint)
        cue_btn = QPushButton("Ad-lib cues from lyrics")
        cue_btn.setCursor(Qt.PointingHandCursor)
        cue_btn.setToolTip("Scan your written lyrics and suggest exact ad-lib echoes & double punchlines")
        cue_btn.clicked.connect(self._refresh_adlib_cues)
        brow.addWidget(gen_btn, 1)
        brow.addWidget(cue_btn)
        bf.addRow(brow)
        bl.addWidget(bcard)

        self.sb_tip = QLabel("Pick a vibe and concept to build a song skeleton, markers and vocal chain — "
                             "or scan your lyrics for ad-lib & double cues.")
        self.sb_tip.setWordWrap(True)
        self.sb_tip.setObjectName("muted")
        bl.addWidget(self.sb_tip)

        self.sb_preview = QPlainTextEdit()
        self.sb_preview.setReadOnly(True)
        self.sb_preview.setMinimumHeight(120)
        self.sb_preview.setPlaceholderText("Generated song blueprint appears here…")
        bl.addWidget(self.sb_preview, 1)

        sact = QHBoxLayout()
        self.sb_apply_btn = QPushButton("Lyrics + markers")
        self.sb_apply_btn.setToolTip("Send the blueprint to Lyrics and timeline markers")
        self.sb_apply_btn.setEnabled(False)
        self.sb_apply_btn.clicked.connect(self._apply_blueprint)
        self.sb_chain_btn = QPushButton("Replace lead FX")
        self.sb_chain_btn.setToolTip("Replace the lead chain with the selected style. Creates a lead if needed. Ctrl+Z undoes.")
        self.sb_chain_btn.clicked.connect(self._apply_vibe_chain)
        sact.addWidget(self.sb_apply_btn, 1)
        sact.addWidget(self.sb_chain_btn)
        bl.addLayout(sact)

        cues_lbl = QLabel("<b>Ad-lib & Double Recording Cues</b>")
        bl.addWidget(cues_lbl)
        self.sb_cues = QListWidget()
        self.sb_cues.setMinimumHeight(110)
        self.sb_cues.setWordWrap(True)
        bl.addWidget(self.sb_cues, 1)

        self._blueprint = None
        self.tabs.addTab(build_tab, "Song Builder")

        self._audit_token = None
        self._applied = []
        state.project_replaced.connect(self._reset_view)
        self._answer_report_current = False
        self.q_input.textChanged.connect(self._clear_answer)
        for signal in (state.undo_changed, state.track_params, state.track_modified, state.tracks_changed, state.fx_live):
            signal.connect(self._cancel_pending)

    # ------------------------------------------------------------------ audit
    def _clear_answer(self):
        self._ans_fix = None
        self._ans_action = ""
        self.ans_fix_btn.hide()
        self.ans_go_btn.hide()
        self.ans_title.setText("<b>Ask for a fresh suggestion</b>")
        self.ans_body.clear()
        self.ans_steps.clear()

    def _cancel_pending(self):
        self._answer_report_current = False
        if self._ans_fix or self._ans_action or (self.q_input.text() and self.ans_body.text()):
            self._clear_answer()
        if self._audit_token is not None:
            self._audit_token = None
            self.audit_btn.setEnabled(True)
            self.prog.hide()
            self.status.setText("The project changed. Audit again for current suggestions.")

    def _reset_view(self):
        self._cancel_pending()
        self._ans_fix = self._blueprint = None
        self._ans_action = ""
        self.ans_fix_btn.hide()
        self.ans_go_btn.hide()
        self.ans_title.setText("<b>Pick a topic or ask a question</b>")
        self.ans_body.clear()
        self.ans_steps.clear()
        self.q_input.clear()
        self.sb_apply_btn.setEnabled(False)
        self.sb_preview.clear()
        self.sb_cues.clear()
        self.sb_concept.clear()
        self.sb_tip.clear()
        self.good_toggle.hide()
        self.report = None
        self._prev_score = None
        self._clear_cards()
        self.score_card.hide()
        self.fix_all_btn.setEnabled(False)
        self.status.setText("Press 'Audit full song' for a 5-pillar coaching check.")

    def _clear_cards(self):
        for c in self._cards:
            c.setParent(None)
            c.deleteLater()
        self._cards = []

    def run_audit(self, _checked=False, *, answer=""):
        p = self.state.project
        if p is None:
            return
        self.tabs.setCurrentIndex(0)
        self.audit_btn.setEnabled(False)
        self.prog.show()
        self.prog.setValue(0)

        self._audit_token = token = object()

        def job(task):
            return SC.audit_song(p, progress=lambda txt, frac: task.report(txt, frac))

        def prog(txt, frac):
            if token is not self._audit_token:
                return
            self.status.setText(txt)
            self.prog.setValue(int(frac * 100))

        def done(rep: SC.SongCoachReport):
            if token is not self._audit_token:
                return
            self._audit_token = None
            self.audit_btn.setEnabled(True)
            self.prog.hide()
            self.status.setText("")
            self.show_report(rep)
            if answer and answer == self.q_input.text() and self.tabs.currentIndex() == 0:
                self.tabs.setCurrentIndex(1)
                self._ask_now()

        def err(tb):
            if token is not self._audit_token:
                return
            self._audit_token = None
            self.audit_btn.setEnabled(True)
            self.prog.hide()
            self.status.setText("Coach audit hit an error: " + tb.strip().splitlines()[-1][:160])

        run_task(job, done, err, prog)

    def show_report(self, rep: SC.SongCoachReport):
        prev = self._prev_score
        self.report = rep
        self._answer_report_current = True
        self._clear_answer()
        self._prev_score = rep.overall_score

        def score_txt(v):
            col = _score_color(v)
            return f"<span style='color:{col}'>{int(round(v))}</span>"

        glass.count_up(self.overall_lbl, rep.overall_score, score_txt, 650)
        self.score_ring.set_score(rep.overall_score)
        delta_txt = ""
        if prev is not None and rep.overall_score != prev:
            diff = rep.overall_score - prev
            dcol = "#4cd38a" if diff > 0 else "#ffa94d"
            delta_txt = f"  <span style='color:{dcol}; font-weight:700'>({diff:+d})</span>"
        self.stage_lbl.setText(
            f"<b>{rep.stage_label}</b>{delta_txt}<br>"
            f"<span style='color:{theme.MUTED}'>Top priority: {escape(rep.next_priority)}</span>"
        )
        for key, btn in self.pillar_btns.items():
            if key is None:
                btn.setText(f"All ({rep.overall_score})")
            else:
                pr = rep.pillars.get(key)
                btn.setText(f"{key} · {pr.score}" if pr else key)

        self._applied.clear()
        self.score_card.show()
        self._render_cards()

    def _select_pillar(self, pillar: str | None):
        self._active_pillar = pillar
        for k, b in self.pillar_btns.items():
            b.setChecked(k == pillar)
        self._render_cards()

    def _render_cards(self):
        self._clear_cards()
        if self.report is None:
            return
        if self._active_pillar is None:
            items = self.report.all_items()
        else:
            pr = self.report.pillars.get(self._active_pillar)
            items = list(pr.items) if pr else []

        order = {p: i for i, p in enumerate(SC.PILLARS)}
        issues = [it for it in items if it.severity >= 1]
        issues.sort(key=lambda it: (-it.severity, order.get(it.pillar, 9)))
        good = [it for it in items if it.severity == 0]

        for it in issues:
            card = CoachCard(it, self._apply_card_fix, self._trigger_action)
            self.issues_box.addWidget(card)
            self._cards.append(card)
        for it in good:
            card = CoachCard(it, self._apply_card_fix, self._trigger_action)
            card.setVisible(self.good_toggle.isChecked())
            self.good_box.addWidget(card)
            self._cards.append(card)

        self._refresh_fixes()
        self.good_toggle.setVisible(bool(good))
        self._toggle_good(self.good_toggle.isChecked())

    def _toggle_good(self, on: bool):
        n = sum(1 for c in self._cards if c.item.severity == 0)
        self.good_toggle.setText(f"{'▾' if on else '▸'}  What's already working ({n})")
        for c in self._cards:
            if c.item.severity == 0:
                c.setVisible(on)

    # ------------------------------------------------------------------ fixes & actions
    def _commit_fix(self, fix: dict, undo_label: str, batch: bool = False) -> str:
        p = self.state.project
        if p is None:
            return ""
        # Handle special GUI-driven fixes inside vocal_fix
        if fix.get("type") == "vocal_fix" and fix.get("inner", {}).get("type") in ("analyse", "automatch"):
            inner_type = fix["inner"]["type"]
            self._trigger_action(inner_type)
            return "Started — re-run Audit full song when finished"
        if fix.get("type") == "coach_faders" and not SC.current_faders(p, fix):
            self._clear_answer()
            self.ans_body.setText("Targets changed. Ask again with the current mix.")
            return ""
        if not batch:
            self.state.push_undo(undo_label)
        msg, ids, special = SC.apply_coach_fix(p, fix)
        if not msg:
            return ""
        if fix.get("type") == "coach_faders":
            for tid in ids:
                self.state.track_params.emit(tid)
            return msg
        if special == "__master__":
            p.dirty = True
            self.state.track_modified.emit("__master__")
        elif special == "__send__":
            if ids:
                self.state.modified(ids)
            self.state.track_modified.emit("__send__")
        elif ids:
            self.state.modified(ids)
        else:
            p.dirty = True
            self.state.view_changed.emit()
        self.state.tracks_changed.emit()
        return msg

    def _apply_card_fix(self, card: CoachCard, batch: bool = False):
        if not card.item.fix:
            return
        msg = self._commit_fix(card.item.fix, card.item.fix_label or card.item.title, batch=batch)
        if msg:
            self._applied.append((card.item.fix, msg))
            self._refresh_fixes()
            if not batch:
                self.state.status.emit(f"Studio Coach: {msg}")

    def _refresh_fixes(self):
        cards, seen = [], []
        for c in self._cards:
            fix = c.item.fix
            if not fix or c.item.severity < 1:
                continue
            done = next((msg for applied, msg in self._applied if applied == fix), None)
            if done:
                c.mark_done(done)
            elif fix not in seen and fix.get("inner", {}).get("type") not in ("analyse", "automatch"):
                seen.append(fix)
                cards.append(c)
        self.fix_all_btn.setText(f"Fix all ({len(cards)})" if cards else "Fix all")
        self.fix_all_btn.setEnabled(bool(cards))
        return cards

    def _fix_all(self):
        cards = self._refresh_fixes()
        if not cards:
            return
        self.state.push_undo("Studio Coach: fix all")
        applied = 0
        for c in cards:
            msg = self._commit_fix(c.item.fix, c.item.fix_label or c.item.title, batch=True)
            if msg:
                self._applied.append((c.item.fix, msg))
                applied += 1
        self._refresh_fixes()
        self.state.status.emit(
            f"Studio Coach applied {applied} fix{'es' if applied != 1 else ''}. Audit again to see the new score."
        )

    def _run_quick_recipe(self, kind: str, label: str):
        msg = self._commit_fix(dict(type=kind), f"Studio Coach: {label}")
        if msg:
            self.status.setText(msg)
            self.state.status.emit(f"Studio Coach: {msg}")

    def _trigger_action(self, action: str):
        if not action:
            return
        if action == "audit":
            if self._audit_token is None:
                self.run_audit(answer=self.q_input.text())
            return
        self.action_requested.emit(action)

    # ------------------------------------------------------------------ Ask the Coach
    def _ask_topic(self, query: str):
        self.q_input.setText(query)
        self._ask_now()

    def _ask_now(self):
        p = self.state.project
        if p is None:
            return
        report = self.report if self._answer_report_current else None
        ans = SC.ask_coach(p, self.q_input.text(), report)
        self.ans_title.setText(f"<b>{escape(ans['title'])}</b>")
        self.ans_body.setText(ans["answer"])
        steps_html = "<ol style='margin:4px 0 0 16px; padding:0;'>" + "".join(
            f"<li style='margin-bottom:4px'>{escape(s)}</li>" for s in ans.get("steps", [])
        ) + "</ol>"
        self.ans_steps.setText(steps_html)
        self._ans_fix = ans.get("fix")
        self._ans_action = ans.get("action", "")
        if self._ans_fix:
            self.ans_fix_btn.setText(ans.get("fix_label") or "Apply fix")
            self.ans_fix_btn.setEnabled(True)
            self.ans_fix_btn.show()
        else:
            self.ans_fix_btn.hide()
        if self._ans_action:
            self.ans_go_btn.setText(ans.get("action_label") or "Open tool")
            self.ans_go_btn.show()
        else:
            self.ans_go_btn.hide()

    def _apply_answer_fix(self):
        if not self._ans_fix:
            return
        fix = self._ans_fix
        msg = self._commit_fix(fix, self.ans_fix_btn.text())
        if msg:
            self._applied.append((fix, msg))
            self._refresh_fixes()
            self._clear_answer()
            self.ans_title.setText("<b>Applied · Ctrl+Z to undo</b>")
            self.ans_body.setText(msg)
            self.status.setText(msg)
            self.state.status.emit(f"Studio Coach: {msg}")

    # ------------------------------------------------------------------ Song Builder
    def _generate_blueprint(self):
        p = self.state.project
        concept = self.sb_concept.text().strip()
        if not concept and p is not None:
            concept = ((p.lyrics or {}).get("concept") or "").strip()
            if concept:
                self.sb_concept.setText(concept)
        bp = SC.build_song_blueprint(concept, self.sb_vibe.currentText(), self.sb_struct.currentData())
        self._blueprint = bp
        themes = ", ".join(bp["themes"]) if bp["themes"] else "General"
        self.sb_tip.setText(
            f"<b>{bp['vibe']}</b> · ~{bp['recommended_bpm']:.0f} BPM · Lead chain: <i>{bp['vocal_style']}</i> · "
            f"Themes: {themes}<br>{bp['pocket_tip']}<br>"
            f"Ad-lib bank: {', '.join(bp['adlib_calls'])}"
        )
        self.sb_preview.setPlainText(bp["lyrics_text"])
        self.sb_apply_btn.setEnabled(True)

    def _apply_blueprint(self):
        p = self.state.project
        bp = self._blueprint
        if p is None or bp is None:
            return
        self.state.push_undo("Apply song blueprint")
        p.lyrics = dict(p.lyrics or {})
        concept = self.sb_concept.text().strip()
        if concept:
            p.lyrics["concept"] = concept
        # Tap-sync and section bars are indexed by the original row, including
        # leading blank lines. Only add missing spacing after the draft.
        existing = p.lyrics.get("text") or ""
        if existing:
            existing += "\n" * max(0, 2 - (len(existing) - len(existing.rstrip("\n"))))
        p.lyrics["text"] = existing + bp["lyrics_text"]
        if not any(t.clips for t in p.beat_tracks()) and not p.analysis:
            p.bpm = bp["recommended_bpm"]
        bar_s = p.samples_per_beat() * p.time_sig
        offset = int(round(p.beat_offset_s * p.sr))
        from ..core.project import Marker
        seen = {m.name.lower() for m in p.markers}
        added_m = 0
        for bar_idx, sec_name in bp["section_bars"]:
            if sec_name.lower() not in seen:
                p.markers.append(Marker(int(max(0, offset + bar_idx * bar_s)), sec_name, "section"))
                seen.add(sec_name.lower())
                added_m += 1
        p.markers.sort(key=lambda m: m.pos)
        p.dirty = True
        if self.win is not None and hasattr(self.win, "lyrics"):
            self.win.lyrics.load()
        self.state.view_changed.emit()
        self._refresh_adlib_cues()
        self.state.status.emit(f"Blueprint loaded into Lyrics (+{added_m} section marker{'s' if added_m != 1 else ''})")

    def _apply_vibe_chain(self):
        p = self.state.project
        if p is None:
            return
        from ..core import presets
        vibe = SC.SONG_VIBES.get(self.sb_vibe.currentText(), SC.SONG_VIBES["Modern Trap"])
        lead = next((t for t in p.vocal_tracks() if t.role == "Lead"), None)
        chain = presets.style_chain(vibe["style"])
        self.state.push_undo(f"Load {vibe['style']} chain")
        if lead is None:
            lead = p.add_track("Lead Vocal", "vocal", "Lead")
        lead.fx = chain
        p.invalidate(lead)
        self.state.modified([lead.id])
        self.state.tracks_changed.emit()
        self.state.status.emit(f"Loaded '{vibe['style']}' vocal chain on {lead.name}")

    def _refresh_adlib_cues(self):
        p = self.state.project
        if p is None:
            return
        cues = SC.suggest_adlib_cues(p, self.sb_vibe.currentText())
        self.sb_cues.clear()
        for c in cues:
            it = QListWidgetItem(f"[{c['section']}]  {c['role']}:  {c['echo']}\n   ↳ {c['line']}\n   Tip: {c['tip']}")
            self.sb_cues.addItem(it)
        self.status.setText(f"Generated {len(cues)} ad-lib & double recording cue(s) from your lyrics.")
