"""Visual Studio Finisher mastering panel for Desktop Beat Maker.

Features:
  * Collapsible summary strip showing active profile, LUFS, and True Peak
  * Live Before / After A/B toggle (instant real-time playback swap)
  * 2x3 interactive mastering profile cards (Auto, Nashville Warm, Radio Gloss,
    Modern Punch, Analog Tape, Vocal-Ready) + Bypass toggle
  * 4 live mastering telemetry pills (Loudness LUFS, True Peak dBTP, Punch Crest, Stereo Width/Corr)
  * Custom QPainter 5-band spectral balance analyzer (Sub, Low-Mid, Mid, Presence, Air)
    with studio reference target ticks
  * Chorus Bloom & Lead/Kick Unmasking switches + Export Mastered WAV & Master External WAV
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QRectF, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QFont
from PySide6.QtWidgets import (
    QBoxLayout, QCheckBox, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from ..core.beatgen import auto_mix, finisher
from . import theme


_CARD_SPECS: tuple[tuple[str, str, str], ...] = (
    ("auto", "Auto (Match)", "Best for genre"),
    ("nashville_warm", "Nashville Warm", "-11.6 LUFS · Warm"),
    ("radio_gloss", "Radio Gloss", "-10.8 LUFS · Wide"),
    ("modern_punch", "Modern Punch", "-10.4 LUFS · 808"),
    ("analog_tape", "Analog Tape", "-11.4 LUFS · Glue"),
    ("vocal_ready", "Vocal-Ready", "-13.2 · Open Mid"),
)


class SpectrumMeterWidget(QWidget):
    """Custom 5-band mastering spectral balance visualizer with target curve ticks."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bands: list[dict] = [
            {"name": n, "hz": "", "db": -60.0, "relDb": 0.0, "norm": 0.12, "targetNorm": 0.55}
            for n in ("Sub", "Low-Mid", "Mid", "Presence", "Air")
        ]
        self._raw_mode = False
        self._active = True
        self.setMinimumHeight(88)
        self.setMaximumHeight(96)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def set_bands(self, bands: list[dict], *, active: bool = True, raw_mode: bool = False):
        if bands:
            self._bands = list(bands)
        self._active = bool(active)
        self._raw_mode = bool(raw_mode)
        self.update()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        w, h = float(self.width()), float(self.height())
        if w < 20 or h < 20:
            return

        # Subtle console screen backdrop
        bg = QColor(theme.SCREEN)
        border = QColor(theme.LINE)
        p.setPen(QPen(border, 1.0))
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(0.5, 0.5, w - 1.0, h - 1.0), 8.0, 8.0)

        # Horizontal reference gridlines
        pad_x = 10.0
        top_y = 14.0
        bot_y = h - 22.0
        bar_h_max = max(12.0, bot_y - top_y)
        grid_pen = QPen(QColor(theme.GRID), 1.0, Qt.DotLine)
        p.setPen(grid_pen)
        for frac in (0.25, 0.5, 0.75):
            gy = bot_y - bar_h_max * frac
            p.drawLine(pad_x, gy, w - pad_x, gy)

        n = max(1, len(self._bands))
        slot_w = (w - 2.0 * pad_x) / n
        bar_w = max(12.0, min(42.0, slot_w * 0.56))

        c_hi = QColor(theme.AMBER if self._raw_mode else (theme.LIME if self._active else theme.MUTED))
        c_lo = QColor(theme.RED if self._raw_mode else (theme.BLUE if self._active else theme.LINE_HI))
        target_col = QColor(theme.AMBER if not self._raw_mode else theme.TEXT)
        text_col = QColor(theme.MUTED)
        val_col = QColor(theme.TEXT)

        lbl_font = QFont(self.font())
        lbl_font.setPointSizeF(7.5)
        val_font = QFont(self.font())
        val_font.setPointSizeF(7.2)

        for i, row in enumerate(self._bands):
            cx = pad_x + slot_w * (i + 0.5)
            bx = cx - bar_w * 0.5
            norm = max(0.06, min(0.98, float(row.get("norm", 0.12))))
            bh = bar_h_max * norm
            by = bot_y - bh

            # Background track groove
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(255, 255, 255, 14))
            p.drawRoundedRect(QRectF(bx, top_y, bar_w, bar_h_max), 4.0, 4.0)

            # Luminous vertical bar gradient
            grad = QLinearGradient(bx, by, bx, bot_y)
            grad.setColorAt(0.0, c_hi)
            grad.setColorAt(1.0, c_lo)
            p.setBrush(grad)
            p.drawRoundedRect(QRectF(bx, by, bar_w, bh), 4.0, 4.0)

            # Studio reference target tick mark
            if self._active and not self._raw_mode:
                t_norm = max(0.06, min(0.96, float(row.get("targetNorm", 0.5))))
                ty = bot_y - bar_h_max * t_norm
                p.setPen(QPen(target_col, 1.8))
                p.drawLine(bx - 3.0, ty, bx + bar_w + 3.0, ty)

            # Relative dB value above bar
            rel = float(row.get("relDb", 0.0))
            p.setFont(val_font)
            p.setPen(val_col)
            p.drawText(QRectF(cx - slot_w * 0.5, 1.0, slot_w, 13.0),
                       Qt.AlignCenter, f"{rel:+.0f} dB" if i != 2 else "0 dB")

            # Band label along bottom
            p.setFont(lbl_font)
            p.setPen(text_col)
            p.drawText(QRectF(cx - slot_w * 0.5, bot_y + 2.0, slot_w, 18.0),
                       Qt.AlignCenter, str(row.get("name", "")))


class StudioFinisherPanel(QFrame):
    """Visual mastering console for Beat Maker: A/B compare, profile cards, live meters & export."""

    profile_selected = Signal(str)
    bloom_toggled = Signal(bool)
    unmask_toggled = Signal(bool)
    ab_toggled = Signal(bool)        # True => Raw (Before), False => Finished (After)
    export_master_clicked = Signal()
    master_external_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("finisherCard")
        self._cur_profile = "auto"
        self._is_active = True
        self._ab_raw = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(8, 6, 8, 6)
        outer.setSpacing(6)

        # ---- Top Toggle Header (always visible, shows live status even when collapsed)
        head = QHBoxLayout()
        head.setSpacing(6)
        self.toggle_btn = QToolButton()
        self.toggle_btn.setText("Studio Finisher · Auto")
        self.toggle_btn.setCheckable(True)
        self.toggle_btn.setChecked(False)
        self.toggle_btn.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._headline = self._compact = "Studio Finisher"
        self.toggle_btn.setToolTip("Open the visual Mix & Master Finisher console (Before/After A/B, profiles & live meters).")
        head.addWidget(self.toggle_btn, 1)

        self.ab_btn = QPushButton("Hear before")
        self.ab_btn.setCheckable(True)
        self.ab_btn.setObjectName("tiny")
        self.ab_btn.setToolTip("Compare the finished beat with the basic mix at a similar listening level.")
        self.ab_btn.toggled.connect(self._on_ab_clicked)
        head.addWidget(self.ab_btn)
        outer.addLayout(head)

        # ---- Expandable Console Body
        self.body = QWidget()
        self.body.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.body.hide()
        self.toggle_btn.toggled.connect(self.body.setVisible)
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(0, 2, 0, 0)
        bl.setSpacing(7)

        # Status / Description line + Bypass pill
        top_row = QHBoxLayout()
        top_row.setSpacing(6)
        self.badge_lbl = QLabel("MASTERED · Auto")
        self.badge_lbl.setWordWrap(True)
        self.badge_lbl.setStyleSheet("font-weight: 700; font-size: 8.5pt;")
        top_row.addWidget(self.badge_lbl, 1)
        self.bypass_btn = QPushButton("Bypass")
        self.bypass_btn.setCheckable(True)
        self.bypass_btn.setObjectName("tiny")
        self.bypass_btn.setToolTip("Bypass the Studio Finisher and use the basic legacy master.")
        self.bypass_btn.clicked.connect(self._on_bypass_clicked)
        top_row.addWidget(self.bypass_btn)
        bl.addLayout(top_row)

        self.desc_lbl = QLabel("Automatically chooses the ideal studio finishing chain for this genre.")
        self.desc_lbl.setWordWrap(True)
        self.desc_lbl.setObjectName("muted")
        self.desc_lbl.setStyleSheet("font-size: 8pt;")
        bl.addWidget(self.desc_lbl)

        # 2x3 Interactive Profile Cards
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(5)
        grid.setVerticalSpacing(5)
        self.profile_cards: dict[str, QPushButton] = {}
        for key, title, sub in _CARD_SPECS:
            b = QPushButton(f"{title}\n{sub}")
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            b.setMinimumHeight(40)
            b.setToolTip(finisher.CHOICES[key][1])
            b.clicked.connect(lambda _=False, k=key: self._on_card_clicked(k))
            self.profile_cards[key] = b
        bl.addLayout(grid)

        # Live 4-Metric Mastering Telemetry Row
        m_row = QGridLayout()
        self._meters = []
        m_row.setSpacing(5)
        self._metric_vals: dict[str, tuple[QLabel, QLabel]] = {}
        for key, title in (("lufs", "Loudness"), ("tp", "True Peak"), ("crest", "Punch"), ("width", "Stereo")):
            box = QFrame()
            box.setStyleSheet(
                f"QFrame {{ background: {theme.SCREEN}; border: 1px solid {theme.LINE}; border-radius: 7px; }}"
            )
            ml = QVBoxLayout(box)
            ml.setContentsMargins(6, 4, 6, 4)
            ml.setSpacing(1)
            k_lbl = QLabel(title)
            k_lbl.setObjectName("muted")
            k_lbl.setStyleSheet("border: none; font-size: 7.5pt;")
            v_lbl = QLabel("—")
            v_lbl.setStyleSheet("border: none; font-weight: 700; font-size: 9pt;")
            s_lbl = QLabel("")
            s_lbl.setObjectName("muted")
            s_lbl.setStyleSheet("border: none; font-size: 7pt;")
            ml.addWidget(k_lbl)
            ml.addWidget(v_lbl)
            ml.addWidget(s_lbl)
            self._metric_vals[key] = (v_lbl, s_lbl)
            self._meters.append(box)
        bl.addLayout(m_row)

        # Live 5-Band Spectral Balance Visualizer
        spec_hdr = QHBoxLayout()
        spec_lbl = QLabel("Tone balance · target markers")
        spec_lbl.setWordWrap(True)
        spec_lbl.setObjectName("muted")
        spec_lbl.setStyleSheet("font-size: 7.5pt;")
        spec_hdr.addWidget(spec_lbl)
        bl.addLayout(spec_hdr)

        self.spectrum = SpectrumMeterWidget(self)
        bl.addWidget(self.spectrum)

        # Stage toggles
        sw_row = QHBoxLayout()
        sw_row.setSpacing(10)
        self.bloom_chk = QCheckBox("Chorus bloom")
        self.bloom_chk.setToolTip("Lift chorus level & widen upper stereo sides on Hook sections.")
        self.bloom_chk.toggled.connect(self._on_bloom_toggled)
        self.unmask_chk = QCheckBox("Lead & kick unmasking")
        self.unmask_chk.setToolTip("Carve kick pocket in bass and Mid lead pocket in chords & counter.")
        self.unmask_chk.toggled.connect(self._on_unmask_toggled)
        sw_row.addWidget(self.bloom_chk)
        sw_row.addWidget(self.unmask_chk)
        sw_row.addStretch(1)
        bl.addLayout(sw_row)

        # Action footer: Export Mastered WAV + Master External WAV
        act_row = QHBoxLayout()
        act_row.setSpacing(6)
        self.export_btn = QPushButton("Export Mastered WAV…")
        self.export_btn.setObjectName("primary")
        self.export_btn.setToolTip("Save the Studio Finisher 24-bit stereo mastered instrumental WAV.")
        self.export_btn.clicked.connect(self.export_master_clicked.emit)
        self.external_btn = QPushButton("Master WAV File…")
        self.external_btn.setToolTip("Run the Studio Finisher standalone on any existing .wav file on disk.")
        self.external_btn.clicked.connect(self.master_external_clicked.emit)
        act_row.addWidget(self.export_btn, 1)
        act_row.addWidget(self.external_btn)
        bl.addLayout(act_row)

        outer.addWidget(self.body)
        self._cards_grid, self._meters_grid = grid, m_row
        self._actions, self._switches = act_row, sw_row
        self._narrow = None
        self._reflow()
        self._apply_card_styles()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._reflow()

    def _reflow(self):
        available = self.width()-self.ab_btn.sizeHint().width()-43
        metrics = self.toggle_btn.fontMetrics()
        short = self._compact.removeprefix("Finisher · ")
        title = next((text for text in (self._headline, self._compact, short)
                      if metrics.horizontalAdvance(text) <= available), "Finisher")
        self.toggle_btn.setText(title)
        self.toggle_btn.setAccessibleName(self._headline)
        self.toggle_btn.setToolTip(self._headline + "\nCompare the mix, adjust the finish or review levels.")
        narrow = self.width() < 424
        if narrow == self._narrow:
            return
        self._narrow = narrow
        for grid, boxes, wide in ((self._cards_grid, self.profile_cards.values(), 3),
                                   (self._meters_grid, self._meters, 4)):
            cols = 2 if narrow else wide
            for j, box in enumerate(boxes):
                grid.removeWidget(box)
                grid.addWidget(box, j//cols, j%cols)
        for layout in (self._actions, self._switches):
            layout.setDirection(QBoxLayout.TopToBottom if narrow else QBoxLayout.LeftToRight)

    def _apply_card_styles(self):
        self.setStyleSheet(
            f"QFrame#finisherCard {{ background: {theme.PANEL}; border: 1px solid {theme.LINE}; border-radius: 10px; }}"
        )
        sel_bg = getattr(theme, "SEL", theme.PANEL2)
        for key, btn in self.profile_cards.items():
            selected = self._is_active and key == self._cur_profile
            if selected:
                btn.setStyleSheet(
                    f"QPushButton {{ font-size: 7.8pt; font-weight: 700; padding: 3px 4px; "
                    f"border: 1.5px solid {theme.LIME}; border-radius: 7px; "
                    f"background: {sel_bg}; color: {theme.TEXT}; }}"
                )
            else:
                btn.setStyleSheet(
                    f"QPushButton {{ font-size: 7.8pt; font-weight: 500; padding: 3px 4px; "
                    f"border: 1px solid {theme.LINE}; border-radius: 7px; }}"
                )

    def _on_card_clicked(self, key: str):
        if self._ab_raw:
            self.set_ab_raw(False, emit=False)
        self.profile_selected.emit(key)

    def _on_bypass_clicked(self, checked: bool):
        if self._ab_raw:
            self.set_ab_raw(False, emit=False)
        self.profile_selected.emit("off" if checked else "auto")

    def _on_bloom_toggled(self, checked: bool):
        if self.bloom_chk.signalsBlocked():
            return
        self.bloom_toggled.emit(bool(checked))

    def _on_unmask_toggled(self, checked: bool):
        if self.unmask_chk.signalsBlocked():
            return
        self.unmask_toggled.emit(bool(checked))

    def _on_ab_clicked(self, checked: bool):
        self._ab_raw = bool(checked)
        self._refresh_ab_button()
        self.ab_toggled.emit(self._ab_raw)

    def set_ab_raw(self, raw: bool, *, emit: bool = False):
        self._ab_raw = bool(raw)
        self.ab_btn.blockSignals(True)
        self.ab_btn.setChecked(self._ab_raw)
        self.ab_btn.blockSignals(False)
        self._refresh_ab_button()
        if emit:
            self.ab_toggled.emit(self._ab_raw)

    def _refresh_ab_button(self):
        if not self._is_active:
            self.ab_btn.setText("Bypassed")
            self.ab_btn.setEnabled(False)
            self.ab_btn.setStyleSheet("")
            return
        self.ab_btn.setEnabled(True)
        if self._ab_raw:
            self.ab_btn.setText("Hear finished")
            self.ab_btn.setStyleSheet(
                f"QPushButton {{ border: 1px solid {theme.AMBER}; color: {theme.AMBER}; font-weight: 700; }}"
            )
        else:
            self.ab_btn.setText("Hear before")
            self.ab_btn.setStyleSheet(
                f"QPushButton {{ border: 1px solid {theme.LIME}; color: {theme.LIME}; font-weight: 700; }}"
            )

    def update_state(self, data: dict, *, ab_raw: bool = False):
        """Refresh all cards, telemetry pills, toggles, and the 5-band spectrum from `finisher.metrics_dict`."""
        self._is_active = bool(data.get("active", False))
        self._cur_profile = str(data.get("profile", "off"))
        self._ab_raw = bool(ab_raw) and self._is_active

        resolved_lbl = data.get("resolvedLabel", "Studio")
        if not self._is_active:
            title_short = "Bypassed"
            badge = "BYPASSED · Legacy bus master"
        elif self._ab_raw:
            title_short = "Before"
            badge = "BEFORE · Basic mix"
        elif self._cur_profile == "auto":
            title_short = f"Auto ({resolved_lbl})"
            badge = f"MASTERED · Auto → {resolved_lbl}"
        else:
            title_short = resolved_lbl
            badge = f"MASTERED · {resolved_lbl}"

        lufs = float(data.get("lufs", -60.0))
        tp = float(data.get("truePeakDb", -60.0))
        crest = float(data.get("crestDb", 0.0))
        width = int(data.get("stereoWidth", 0))
        corr = float(data.get("correlation", 1.0))

        level = f"{lufs:.1f} LUFS" if lufs > -55 else "—"
        self._headline = f"Studio Finisher · {title_short}  ·  {level}"
        self._compact = f"Finisher · {resolved_lbl if self._is_active and not self._ab_raw else title_short}"
        self._reflow()
        self.badge_lbl.setText(badge)
        measured = data.get("autoMix", False)
        self.unmask_chk.setText("Auto mix" if measured else "Lead & kick unmasking")
        self.unmask_chk.setToolTip(auto_mix.DESCRIPTION if measured else "Make space for the kick and lead.")
        description = str(data.get("description", ""))
        if self._ab_raw:
            description = "Listening to the basic mix. Mastered WAV export still uses the finished mix."
        elif not self._is_active:
            description = "Select a profile to enable the Studio Finisher."
        elif measured and data.get("unmask"):
            changes = " · ".join(data.get("stemMoves", ()))
            if changes:
                description += "\nPeak gain changes · " + changes
        self.desc_lbl.setText(description)

        for key, btn in self.profile_cards.items():
            btn.blockSignals(True)
            btn.setChecked(self._is_active and key == self._cur_profile)
            btn.blockSignals(False)

        self.bypass_btn.blockSignals(True)
        self.bypass_btn.setChecked(not self._is_active)
        self.bypass_btn.blockSignals(False)

        self.bloom_chk.blockSignals(True)
        self.bloom_chk.setChecked(bool(data.get("chorusBloom", True)))
        self.bloom_chk.setEnabled(self._is_active)
        self.bloom_chk.blockSignals(False)

        self.unmask_chk.blockSignals(True)
        self.unmask_chk.setChecked(bool(data.get("unmask", True)))
        self.unmask_chk.setEnabled(self._is_active)
        self.unmask_chk.blockSignals(False)

        self._metric_vals["lufs"][0].setText(f"{lufs:.1f} LUFS")
        self._metric_vals["lufs"][1].setText(f"Target {data.get('targetLufs', -11.5):.1f}")
        self._metric_vals["tp"][0].setText(f"{tp:.1f} dBTP")
        self._metric_vals["tp"][1].setText("Clean ceiling" if tp <= -1.0 else "Hot peak")
        self._metric_vals["crest"][0].setText(f"{crest:.1f} dB")
        self._metric_vals["crest"][1].setText("Punchy" if crest >= 10.0 else "Dense")
        self._metric_vals["width"][0].setText(f"{width}%")
        self._metric_vals["width"][1].setText(f"Corr {corr:+.2f}")

        self.spectrum.set_bands(data.get("bands") or [], active=self._is_active, raw_mode=self._ab_raw)
        self.set_ab_raw(self._ab_raw, emit=False)
        self._apply_card_styles()
