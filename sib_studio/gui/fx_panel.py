"""FX Rack: edit the effect chain of the selected track (or the master bus)."""
from __future__ import annotations

import copy
import math
import re
import time
from PySide6.QtCore import Qt, Signal, QTimer, QEvent
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton,
                               QMenu, QComboBox, QLabel, QScrollArea, QInputDialog, QMessageBox, QToolButton,
                               QAbstractItemView, QSplitter, QCheckBox, QDialog, QLineEdit, QSlider)

from ..core.effects import (REGISTRY, CATEGORIES, METERED_INSERTS, detector_source, new_instance,
                            eq_bands_from_params, sanitize_instance)
from ..core.eq import output_db as eq_output_db
from ..core import presets
from .widgets import ParamEditor as BaseParamEditor, EQCurve, ReductionMeter
from . import levels as LV
from .insert_automation import InsertAutomationDialog
from ..core.levels import effect_visible


_ICONS = {}


class ParamEditor(BaseParamEditor):
    """Keep settings accessible and preserve the precision declared by each insert."""
    gesture_started = Signal()
    gesture_finished = Signal()

    def _row(self, form, prm, control, quick=False):
        if self.d.id == "eq" and self.level == LV.PRO:
            group = {"hpf_on": "Rumble and lows", "mud_freq": "Midrange",
                     "presence_freq": "Presence and highs"}.get(prm.key)
            if group:
                self._section(form, group)
        if hasattr(control, "spin"):
            from ..core.realtime import is_live
            control.slider.setAccessibleName(prm.label)
            control.spin.setAccessibleName(prm.label)
            control.slider.sliderPressed.connect(self.gesture_started)
            # ParamControl sends its final value first, even if the last
            # preview timer hasn't fired yet.
            control.slider.sliderReleased.connect(self.gesture_finished)
            # Audition changes during a drag without rebuilding a convolution
            # impulse on every mouse move. Release still sends the final value.
            if (is_live(self.d.id) and self.d.id != "vst3"
                    and (self.d.id not in ("delay", "reverb") or prm.key in ("mix", "duck"))):
                preview = QTimer(control)
                preview.setSingleShot(True)
                preview.setInterval(45)
                preview.timeout.connect(lambda: control.changed.emit(prm.key, control._value()))
                control.slider.sliderMoved.connect(lambda _: None if preview.isActive() else preview.start())
                control.slider.sliderReleased.connect(preview.stop)
            if prm.kind == "float":
                # 0.25 dB steps and the filter's 0.707 Q need finer precision
                # than the generic editor infers from the step magnitude.
                places = max(len(f"{x:.8f}".rstrip("0").partition(".")[2])
                             for x in (prm.step or .01, prm.default, prm.min, prm.max))
                if places > control.spin.decimals():
                    previous = control.spin.blockSignals(True)
                    control.spin.setDecimals(places)
                    control.spin.setRange(prm.min, prm.max)
                    control.spin.setValue(self.params.get(prm.key, prm.default))
                    control.spin.blockSignals(previous)
        else:
            control.w.setAccessibleName(prm.label)
        super()._row(form, prm, control, quick)


def _words(text):
    return re.sub(r"[\W_]+", " ", text.casefold()).strip()


class EffectBrowser(QDialog):
    """Browse by purpose, including effects above the current experience level."""
    def __init__(self, level, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add effect")
        self.resize(500, 480)
        self.level = level
        layout = QVBoxLayout(self)
        filters = QHBoxLayout()
        self.query = QLineEdit()
        self.query.setAccessibleName("Find an effect")
        self.query.setPlaceholderText("Search effects, e.g. hiss, echo, warmth")
        self.query.setClearButtonEnabled(True)
        self.query.installEventFilter(self)
        filters.addWidget(self.query, 1)
        self.category = QComboBox()
        self.category.setAccessibleName("Effect category")
        self.category.addItem("All categories", "")
        for name in CATEGORIES:
            if name != "Plugins":
                self.category.addItem(name, name)
        filters.addWidget(self.category)
        layout.addLayout(filters)
        self.results = QListWidget()
        self.results.setAccessibleName("Matching effects")
        self.results.setAlternatingRowColors(True)
        layout.addWidget(self.results, 1)
        self.detail = QLabel()
        self.detail.setObjectName("muted")
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.PlainText)
        self.detail.setMinimumHeight(self.fontMetrics().lineSpacing() * 4)
        layout.addWidget(self.detail)
        actions = QHBoxLayout()
        if level >= LV.INTERMEDIATE:
            plugins = QPushButton("Plugins (VST3)…")
            plugins.clicked.connect(lambda: self.done(2))
            actions.addWidget(plugins)
        actions.addStretch()
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        self.add = QPushButton("Add effect")
        self.add.setObjectName("primary")
        self.add.setDefault(True)
        self.add.clicked.connect(self.accept)
        actions.addWidget(self.add)
        layout.addLayout(actions)
        self.query.textChanged.connect(self._filter)
        self.category.currentIndexChanged.connect(self._filter)
        self.results.currentItemChanged.connect(self._describe)
        self.results.itemActivated.connect(lambda _item: self.accept())
        self._filter()
        self.query.setFocus()

    def eventFilter(self, watched, event):
        if watched is self.query and event.type() == QEvent.KeyPress:
            if event.key() in (Qt.Key_Down, Qt.Key_Up):
                row = self.results.currentRow() + (1 if event.key() == Qt.Key_Down else -1)
                if 0 <= row < self.results.count():
                    self.results.setCurrentRow(row)
                return True
        return super().eventFilter(watched, event)

    def _filter(self):
        query = _words(self.query.text())
        category = self.category.currentData()
        ranked = []
        for d in REGISTRY.values():
            # Imported effects are placeholders. Plugin inserts need a file.
            if d.id in ("audition_fx", "vst3") or (category and d.category != category):
                continue
            name = _words(f"{d.name} {d.id}")
            if d.id == "harmonizer":
                name += " harmony"
            text = _words(" ".join([name, d.category, d.description] +
                                   [p.label for p in d.params if p.kind != "hidden"]))
            if not all(word in text for word in query.split()):
                continue
            rank = (not name.startswith(query), query not in name,
                    not effect_visible(d, self.level), d.name.casefold())
            ranked.append((rank, d))
        self.results.clear()
        for _, d in sorted(ranked, key=lambda entry: entry[0]):
            level = "" if effect_visible(d, self.level) else "  ·  " + LV.LEVELS[d.level]
            item = QListWidgetItem(f"{d.name}   ·   {d.category}{level}")
            item.setData(Qt.UserRole, d.id)
            self.results.addItem(item)
        self.add.setEnabled(bool(ranked))
        if ranked:
            self.results.setCurrentRow(0)
        else:
            self.detail.setText("No effects found. Try fewer words or choose All categories.")

    def _describe(self, item):
        if item:
            d = REGISTRY[item.data(Qt.UserRole)]
            if d.id == "match_eq":
                self.detail.setText("Match EQ needs reference audio. Use the tone matching command in Mix "
                                    "to create the curve for your track or master.")
            else:
                self.detail.setText(d.description)


def _slot_icon(live):
    """A crisp glowing studio LED status indicator for each FX insert (theme-reactive)."""
    from PySide6.QtGui import QPixmap, QPainter, QColor, QIcon
    from . import theme
    key = (live, theme.current_theme())
    if key not in _ICONS:
        pm = QPixmap(12, 12)
        pm.fill(Qt.transparent)
        if live is not None:
            p = QPainter(pm)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(Qt.NoPen)
            col = QColor(theme.TEAL if live else theme.DIM)
            if live and theme.current_theme() != "simplistic":
                halo = QColor(col); halo.setAlpha(85)
                p.setBrush(halo)
                p.drawEllipse(1, 1, 10, 10)
            p.setBrush(col)
            p.drawEllipse(3, 3, 6, 6)
            p.end()
        _ICONS[key] = QIcon(pm)
    return _ICONS[key]


class FXRack(QWidget):
    apply_destructive = Signal(dict)   # effect instance to apply to the selection
    audition_requested = Signal(str, int)
    pro_eq_requested = Signal(str, int)
    repair_requested = Signal(str, object)

    def __init__(self, state, parent=None, *, playback_mode=lambda: "Live"):
        super().__init__(parent)
        self.state = state
        self.playback_mode = playback_mode
        self.target = "track"   # or "master"
        self.editor = None
        self.eq_curve = None
        self.reduction = None
        self._meter_uid = None
        self._last_meter_sample = 0.0
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 6, 6, 6)
        head = QHBoxLayout()
        self.title = QLabel("No track selected")
        self.title.setObjectName("big")
        head.addWidget(self.title, 1)
        self.track_pick = QComboBox()
        self.track_pick.setObjectName("trackPick")
        self.track_pick.setAccessibleName("Track to edit")
        self.track_pick.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.track_pick.setMinimumContentsLength(6)
        self.track_pick.setToolTip("<div style='max-width:320px'><b>Which track's effects</b><br>Every track has "
                                   "its own effects rack, so the Lead, Doubles and Ad-libs can each sound "
                                   "different. Pick a track here, or click its name in the timeline.</div>")
        self.track_pick.activated.connect(self._pick_track)
        head.addWidget(self.track_pick, 1)
        from .vocal_button import VocalButton
        self.vocal_button = VocalButton(state,self)
        head.addWidget(self.vocal_button)
        self.master_btn = QToolButton()
        self.master_btn.setText("Master")
        self.master_btn.setCheckable(True)
        self.master_btn.setToolTip("Edit the master (mix bus) chain instead of the selected track")
        self.master_btn.toggled.connect(self._toggle_master)
        head.addWidget(self.master_btn)
        lay.addLayout(head)
        prow = QHBoxLayout()
        self.preset = QComboBox()
        self.preset.setAccessibleName("Effect chain preset")
        self.preset.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.preset.setMinimumContentsLength(8)
        self.preset.setToolTip("Load replaces the current chain. Undo restores it.")
        prow.addWidget(self.preset, 1)
        b_load = QPushButton("Load")
        b_load.clicked.connect(self._load_preset)
        manage = QToolButton()
        manage.setText("Chain")
        manage.setToolTip("Save, copy or paste a chain of effects")
        manage.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(manage)
        menu.addAction("Save as preset…",self._save_preset)
        menu.addSeparator()
        menu.addAction("Copy chain",self._copy_chain)
        self.b_paste = menu.addAction("Paste chain",self._paste_chain)
        manage.setMenu(menu)
        self._copied_chain = None
        self.b_paste.setEnabled(False)
        prow.addWidget(b_load)
        prow.addWidget(manage)
        lay.addLayout(prow)
        self.detector_row = QWidget()
        detector_layout = QHBoxLayout(self.detector_row)
        detector_layout.setContentsMargins(0, 0, 0, 0)
        detector_layout.addWidget(QLabel("Detector source"))
        self.detector = QComboBox()
        self.detector.setAccessibleName("Detector source")
        self.detector.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.detector.setMinimumContentsLength(12)
        self.detector.setToolTip("Choose what triggers this insert. A muted or unavailable source leaves the signal unchanged.")
        self.detector.activated.connect(self._change_detector)
        detector_layout.addWidget(self.detector, 1)
        lay.addWidget(self.detector_row)
        self.detector_row.hide()
        split = QSplitter(Qt.Vertical)
        top = QWidget()
        tl = QVBoxLayout(top)
        tl.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.setAccessibleName("Effect order and bypass")
        self.list.setToolTip("Uncheck an effect to bypass it. Drag effects to change their order.")
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.model().rowsMoved.connect(self._reordered)
        self.list.currentRowChanged.connect(self._select)
        self.list.itemChanged.connect(self._item_toggled)
        tl.addWidget(self.list, 1)
        brow = QHBoxLayout()
        self.add_btn = QPushButton("+ Add effect")
        self.add_btn.setToolTip("Find an effect by name, sound, or setting.")
        self.add_btn.setObjectName("primary")
        self.add_btn.clicked.connect(self._add_menu)
        rm = QPushButton("Remove")
        rm.clicked.connect(self._remove)
        up = QToolButton(); up.setText("▲"); up.clicked.connect(lambda: self._move(-1))
        dn = QToolButton(); dn.setText("▼"); dn.clicked.connect(lambda: self._move(1))
        dup = QPushButton("Duplicate")
        dup.clicked.connect(self._duplicate)
        self.remove_btn, self.dup_btn = rm, dup
        self.up_btn, self.down_btn = up, dn
        for button, label in ((up, "Move effect up"), (dn, "Move effect down")):
            button.setFixedWidth(26)
            button.setObjectName("tiny")
            button.setAccessibleName(label)
            button.setToolTip(label)
        for w in (self.add_btn, rm, dup, up, dn):
            brow.addWidget(w)
        tl.addLayout(brow)
        split.addWidget(top)
        self.param_area = QScrollArea()
        self.param_area.setWidgetResizable(True)
        split.addWidget(self.param_area)
        self.list.setMinimumHeight(85)
        split.setStretchFactor(1, 1)
        split.setSizes([130, 290])
        lay.addWidget(split, 1)
        arow = QHBoxLayout()
        self.desc = QLabel("")
        self.desc.setWordWrap(True)
        self.desc.setObjectName("muted")
        lay.addWidget(self.desc)
        self.apply_btn = QPushButton("Apply this effect to selection (destructive)")
        self.apply_btn.setToolTip("Like Audition's Waveform editor: permanently processes the selected range "
                                  "of the selected track with this effect's current settings. Undo-able.")
        self.apply_btn.clicked.connect(self._apply_destructive)
        arow.addWidget(self.apply_btn)
        lay.addLayout(arow)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(350)
        self._debounce.timeout.connect(self._finish_keyboard_edit)
        self._pending = None
        state.selected_track_changed.connect(lambda *_: self._track_selected())
        state.project_replaced.connect(self.refresh)
        state.tracks_changed.connect(self.refresh)
        state.track_modified.connect(self.update_routes)
        state.vocal_layer_changed.connect(lambda _: self.refresh())
        LV.notifier.changed.connect(self.refresh)
        self._fill_presets()
        self.refresh()
        try:                                    # first run: find installed plugins in the background
            from ..core import plugins as PL
            if PL.available() and "plugins" not in PL.load_cfg():
                QTimer.singleShot(2500, self.scan_plugins)
        except Exception:
            pass

    # ------------------------------------------------------------ data
    def chain(self):
        p = self.state.project
        if not p:
            return None
        if self.target == "master":
            return p.master_fx
        if self.target.startswith("send:"):
            return p.sends[self.target[5:]]["fx"]
        t = p.track(self.state.current_track) if self.state.current_track else None
        return t.fx if t else None

    def _track(self):
        p = self.state.project
        return p.track(self.state.current_track) if p and self.state.current_track else None

    def _fill_presets(self):
        self.preset.clear()
        if self.target == "master":
            self.preset.addItem("Mastering")
        else:
            self.preset.addItems(list(presets.STYLES.keys()))
        users = presets.list_user_presets()
        if users:
            self.preset.insertSeparator(self.preset.count())
            for n in users:
                self.preset.addItem(f"★ {n}")

    def refresh(self):
        self._flush_edits()
        selected = self.list.currentItem()
        previous = selected.data(Qt.UserRole) if selected else None
        row = self.list.currentRow()
        self.list.blockSignals(True)
        self.list.clear()
        ch = self.chain()
        t = self._track()
        if self.target == "master":
            self.title.setText("Master bus")
        elif self.target.startswith("send:"):
            self.title.setText(f"{self.target[5:].title()} bus (shared send)")
        else:
            self.title.setText(f"{t.name} · Frozen" if t and t.frozen else (t.name if t else "No track selected"))
        self._fill_track_pick(t)
        self.vocal_button.set_track(t if self.target=="track" else None)
        self.apply_btn.setVisible(LV.level() >= LV.PRO and self.target == "track")
        if ch is not None:
            for inst in ch:
                it = QListWidgetItem()
                it.setFlags(it.flags() | Qt.ItemIsUserCheckable | Qt.ItemIsDragEnabled)
                it.setCheckState(Qt.Checked if inst.get("enabled", True) else Qt.Unchecked)
                it.setData(Qt.UserRole, inst["uid"])
                self.list.addItem(it)
        self.list.blockSignals(False)
        self.update_routes()
        self.setEnabled(ch is not None)
        if self.list.count():
            index = next((i for i, inst in enumerate(ch) if inst["uid"] == previous), None)
            self.list.setCurrentRow(index if index is not None else max(0, min(row, len(ch)-1)))
        else:
            self._select(-1)

    def update_routes(self, *_):
        from ..core.realtime import split_chain
        chain = self.chain()
        track = self._track() if self.target == "track" else None
        if not chain or self.list.count() != len(chain):
            return
        if not track:
            self._label_slots(chain, None, None)
            return
        mode = self.playback_mode()
        if track.fx_bypass or mode == "Dry":
            reason = "Bypassed", "Playback is using the dry take."
        elif track.frozen:
            reason = "Frozen", "Plays the saved effect render. Unfreeze to hear insert changes."
        elif mode != "Live":
            reason = "Prepared", "The current playback mode renders track effects ahead of playback."
        elif not self.state.project.prefers_live(track):
            reason = "Prepared", "Sidechain processing or a delay/reverb throw needs the prepared track."
        else:
            reason = None
        self._label_slots(chain, reason, split_chain(chain))

    def _label_slots(self, chain, track_status, live_start):
        previous = self.list.blockSignals(True)
        for index, inst in enumerate(chain):
            effect = REGISTRY.get(inst["id"])
            name = effect.name if effect else inst["id"]
            if inst["id"] == "vst3":
                name = inst["params"].get("plugin_name") or "VST3"
            if inst["id"] == "audition_fx":
                name = inst["params"].get("name") or name
                status, reason = "Unmapped", "SIB preserves these Audition settings and passes the audio through."
            elif effect is None:
                status, reason = "Unavailable", "This insert is unavailable in this version of SIB."
            elif not inst.get("enabled", True):
                status, reason = "Off", "This insert is disabled."
            elif track_status:
                status, reason = track_status
            elif live_start is None:
                status, reason = "", ""
            elif index >= live_start:
                status, reason = "Live", "Processes audio as the song plays."
            else:
                status, reason = "Prepared", "The chain through the last render-only insert is processed ahead of playback."
            item = self.list.item(index)
            item.setIcon(_slot_icon(status == "Live" if status else None))
            suffix = f"  ·  {status}" if status else ""
            if inst.get("automation"):
                suffix += "  ·  Automation"
            item.setText(f"{index + 1:>2}   {name}{suffix}")
            item.setToolTip("\n".join(part for part in (effect.description if effect else "", reason) if part))
        self.list.blockSignals(previous)

    def _fill_track_pick(self, cur):
        """Track list for the picker: 'Effects for: <track>'. Hidden while editing the master or a send."""
        p = self.state.project
        on_track = self.target == "track" and p is not None and bool(p.tracks)
        self.track_pick.setVisible(on_track)
        self.title.setVisible(not on_track)
        if not on_track:
            return
        self.track_pick.blockSignals(True)
        self.track_pick.clear()
        for tr in p.tracks:
            role = tr.role if tr.kind == "vocal" else "Beat"
            count = len(tr.fx)
            word = "effect" if count == 1 else "effects"
            self.track_pick.addItem(f"{tr.name}  ·  {count} {word}", tr.id)
            self.track_pick.setItemData(self.track_pick.count()-1,f"{tr.name} · {role}",Qt.ToolTipRole)
        i = self.track_pick.findData(cur.id) if cur else -1
        self.track_pick.setCurrentIndex(max(0, i))
        self.track_pick.blockSignals(False)

    def _pick_track(self, i):
        tid = self.track_pick.itemData(i)
        if tid and tid != self.state.current_track:
            self.state.set_current_track(tid)

    def _inst_by_uid(self, u):
        for inst in self.chain() or []:
            if inst["uid"] == u:
                return inst
        return None

    # ------------------------------------------------------------ editing
    def _changed(self, immediate=False):
        t = self._track() if self.target == "track" else None
        if t is not None:
            self.state.fx_live.emit(t.id)
        if immediate:
            self._emit_modified()
        else:
            self._debounce.start()

    def _finish_keyboard_edit(self):
        # A short pause while listening with the fader held is still part
        # of the same gesture. Release, navigation or save will commit it.
        if self.editor and any(s.isSliderDown() for s in self.editor.findChildren(QSlider)):
            return
        self._flush_edits()

    def prepare_save(self, *, automatic=False):
        """Commit keyboard edits before saving. Do not split a held fader."""
        if automatic and self._pending is not None and self.editor and any(
                s.isSliderDown() for s in self.editor.findChildren(QSlider)):
            return False
        self._flush_edits()
        return True

    def _flush_edits(self):
        if self._pending is not None:
            self._emit_modified()

    def _emit_modified(self):
        self._debounce.stop()
        p = self.state.project
        project, target, track_id = self._pending or (p, self.target, self.state.current_track)
        self._pending = None
        if not p or p is not project:
            return
        if target == "master":
            p.dirty = True
            self.state.track_modified.emit("__master__")
        elif target.startswith("send:"):
            p.dirty = True
            self.state.track_modified.emit("__send__")
        else:
            t = p.track(track_id)
            if t:
                self.state.modified([t.id])

    def _select(self, row):
        self._flush_edits()
        self.remove_btn.setEnabled(row >= 0)
        self.dup_btn.setEnabled(row >= 0)
        self.up_btn.setEnabled(row > 0)
        self.down_btn.setEnabled(0 <= row < self.list.count()-1)
        if row < 0:
            self._show_params(None)
            return
        u = self.list.item(row).data(Qt.UserRole)
        self._show_params(self._inst_by_uid(u))

    def _show_params(self, inst):
        self.editor = None
        self.enabled_box = None
        self.reset_btn = None
        self.eq_curve = None
        self.reduction = None
        self._meter_uid = None
        self._last_meter_sample = 0.0
        effect = REGISTRY.get(inst["id"]) if inst else None
        self.detector_row.setVisible(bool(effect and effect.needs_sidechain))
        if effect and effect.needs_sidechain:
            self._fill_detector(inst)
        if effect is None:
            message = ("This effect is unavailable in this version of SIB." if inst else
                       "Use + Add effect to find a sound. Uncheck an effect to hear the difference.")
            note = QLabel(message)
            note.setContentsMargins(6, 0, 6, 0)
            note.setWordWrap(True)
            self.param_area.setWidget(note)
            self.apply_btn.setEnabled(False)
            self.desc.setText("")
            return
        d = effect
        box = QWidget()
        bl = QVBoxLayout(box)
        bl.setContentsMargins(0, 4, 0, 0)
        bl.setSpacing(6)
        hd = QHBoxLayout()
        hd.setContentsMargins(6, 0, 4, 0)
        nm = QLabel(d.name)
        nm.setObjectName("fxName")
        nm.setWordWrap(True)
        hd.addWidget(nm, 1)
        if inst["id"] != "audition_fx":
            self.enabled_box = QCheckBox("On")
            self.enabled_box.setAccessibleName(f"Enable {d.name}")
            self.enabled_box.setToolTip("Turn this effect off to bypass it without losing its settings.")
            self.enabled_box.setChecked(inst.get("enabled", True))
            self.enabled_box.toggled.connect(self._toggle_selected)
            hd.addWidget(self.enabled_box)
            self.reset_btn = QPushButton("Reset")
            self.reset_btn.setToolTip("Restore this effect’s controls to their defaults. Undo restores your edits.")
            self.reset_btn.setEnabled(self._defaults(inst) != inst["params"])
            self.reset_btn.clicked.connect(lambda: self._reset(inst))
            hd.addWidget(self.reset_btn)
        bl.addLayout(hd)
        if inst["id"] != "audition_fx":
            actions = QHBoxLayout()
            actions.setContentsMargins(6, 0, 4, 0)
            audition = QPushButton("Audition…")
            audition.setToolTip("Compare this insert with bypass at matched loudness.")
            audition.clicked.connect(lambda: self.audition_requested.emit(self.target, self.list.currentRow()))
            actions.addWidget(audition)
            automation = QPushButton("Edit automation…" if inst.get("automation") else "Automation…")
            automation.setToolTip("Draw wet/dry and bypass changes for this insert over the song.")
            automation.clicked.connect(lambda: self._edit_automation(inst, d.name))
            actions.addWidget(automation)
            if inst["id"] == "eq":
                pro_eq = QPushButton("Pro EQ…")
                pro_eq.setToolTip("Edit free bands and hear them in an excerpt from this insert.")
                pro_eq.clicked.connect(lambda: self.pro_eq_requested.emit(self.target, self.list.currentRow()))
                actions.addWidget(pro_eq)
            if self.target == "track" and inst["id"] in ("declick", "declip"):
                review = QPushButton("Review repairs…")
                review.setToolTip("Scan the clip source and audition individual candidates before applying repairs.")
                review.clicked.connect(lambda: self.repair_requested.emit(inst["id"], dict(inst["params"])))
                actions.addWidget(review)
            actions.addStretch()
            bl.addLayout(actions)
        if inst["id"] in METERED_INSERTS:
            self._meter_uid = inst["uid"]
            self.reduction = ReductionMeter()
            self.reduction.setToolTip("Peak detector reduction before makeup and parallel mix. "
                                      "Live inserts meter during playback. Audition also measures prepared inserts.")
            bl.addWidget(self.reduction)
        if d.description:
            description = d.description
            if d.id == "match_eq" and not inst["params"].get("curve"):
                description = ("No reference curve yet. Use the tone matching command in Mix to select "
                               "reference audio. Until then, this effect passes audio through unchanged.")
            ds = QLabel(description)
            ds.setWordWrap(True)
            ds.setObjectName("muted")
            ds.setContentsMargins(6, 0, 4, 2)
            bl.addWidget(ds)
        if inst["id"] == "eq":
            self.eq_curve = EQCurve()
            p = inst["params"]
            bands = eq_bands_from_params(p)
            self.eq_curve.set_bands(bands, self.state.project.sr, eq_output_db(p))
            bl.addWidget(self.eq_curve)
            if p.get("bands") is not None:
                active = sum(b.get("enabled", True) for b in bands)
                detail = QLabel(f"Custom curve · {active} of {len(bands)} bands enabled · {eq_output_db(p):+.1f} dB output trim")
                detail.setWordWrap(True)
                detail.setContentsMargins(6, 0, 4, 0)
                detail.setObjectName("muted")
                bl.addWidget(detail)
                bl.addStretch(1)
                self.param_area.setWidget(box)
                self.desc.setText("")
                self.apply_btn.setVisible(LV.level() >= LV.PRO and self.target == "track")
                self.apply_btn.setEnabled(self.target == "track" and inst.get("enabled", True))
                return
        if inst["id"] == "vst3":
            bl.addWidget(self._plugin_box(inst))
        ed = self.editor = ParamEditor(d, inst["params"], level=LV.level())
        ed.changed.connect(lambda k, v, inst=inst: self._param(inst, k, v))
        ed.gesture_started.connect(self._flush_edits)
        ed.gesture_finished.connect(self._flush_edits)
        bl.addWidget(ed)
        bl.addStretch(1)
        self.param_area.setWidget(box)
        self.desc.setText("")
        self.apply_btn.setVisible(LV.level() >= LV.PRO and self.target == "track")
        self.apply_btn.setEnabled(self.target == "track" and inst.get("enabled", True)
                                  and not d.needs_sidechain and inst["id"] != "audition_fx")

    def _edit_automation(self, inst, effect_name):
        dialog = InsertAutomationDialog(self.state, effect_name, self.title.text(), inst, self)
        if not dialog.exec() or dialog.automation == inst.get("automation", {}):
            return
        self.state.push_undo(f"Edit {effect_name} automation")
        if dialog.automation:
            inst["automation"] = dialog.automation
        else:
            inst.pop("automation", None)
        self._changed(immediate=True)
        self.update_routes()
        self._show_params(inst)

    def commit_pro_eq(self, index, bands, trim):
        chain = self.chain()
        if chain is None or not 0 <= index < len(chain) or chain[index]["id"] != "eq":
            return
        inst = chain[index]
        self.state.push_undo("Edit Pro EQ")
        inst["params"].update(bands=bands, output_db=trim)
        self._changed(immediate=True)
        self._show_params(inst)

    def _fill_detector(self, inst):
        picker = self.detector
        picker.clear()
        picker.addItem("All vocals", "vocals")
        picker.addItem("Lead vocals", "lead")
        target = self._track() if self.target == "track" else None
        for track in self.state.project.mix_tracks():
            if track is not target:
                picker.addItem(track.name, f"track:{track.id}")
        saved = detector_source(inst)
        if picker.findData(saved) < 0:
            picker.addItem("Unavailable source", saved)
        picker.setCurrentIndex(picker.findData(saved))

    def _change_detector(self, index):
        item = self.list.currentItem()
        inst = self._inst_by_uid(item.data(Qt.UserRole)) if item is not None else None
        if inst is not None:
            self._param(inst, "detector_source", self.detector.itemData(index))

    def poll_meter(self, engine):
        runner = engine.runner
        meter = self.reduction
        target = None
        shown = meter is not None and self.isVisible()
        if shown and engine.playing and engine.master_buffer is None and runner.running:
            track = self._track() if self.target == "track" else None
            route_id = track.id if track and not track.fx_bypass else None
            if self.target.startswith("send:"):
                route_id = f"__send_{self.target[5:]}__"
            inst = self._inst_by_uid(self._meter_uid)
            if route_id and inst and inst.get("enabled", True):
                route = next((t for t in engine.tracks if t["id"] == route_id), None)
                rack = (route["rack"] or route["bus_rack"]) if route and route["on"] else None
                if rack and rack.has_meter(self._meter_uid):
                    target = route_id, self._meter_uid
        runner.watch_meter(target)
        if not shown:
            return
        value = runner.read_meter() if target is not None else None
        now = time.monotonic()
        if value is not None:
            self._last_meter_sample = now
            meter.set_reduction(value, animate=True)
        elif target is None or now - self._last_meter_sample > 0.15:
            meter.set_reduction(None)

    def _param(self, inst, k, v):
        if inst["params"].get(k) == v:
            return
        if self._pending is None:
            self.state.push_undo(f"Change {REGISTRY[inst['id']].name}")
            self._pending = (self.state.project, self.target, self.state.current_track)
        inst["params"][k] = v
        if self.reset_btn:
            self.reset_btn.setEnabled(self._defaults(inst) != inst["params"])
        if self.eq_curve is not None and inst["id"] == "eq":
            self.eq_curve.set_bands(eq_bands_from_params(inst["params"]), self.state.project.sr,
                                    eq_output_db(inst["params"]))
        self._changed()

    @staticmethod
    def _defaults(inst):
        # A routing choice, reference analysis or third-party state is not
        # an editable knob. Pro EQ's curve, however, is the editable setting.
        d = REGISTRY[inst["id"]]
        values = d.defaults()
        if d.id != "eq":
            for p in d.params:
                if p.kind == "hidden" and p.key in inst["params"]:
                    values[p.key] = inst["params"][p.key]
        return values

    def _reset(self, inst):
        values = self._defaults(inst)
        if values == inst["params"]:
            return
        self.state.push_undo("Reset effect")
        inst["params"] = values
        self._show_params(inst)
        self._changed(immediate=True)

    def _toggle_selected(self, on):
        item = self.list.currentItem()
        if item is not None:
            item.setCheckState(Qt.Checked if on else Qt.Unchecked)

    def _item_toggled(self, it):
        inst = self._inst_by_uid(it.data(Qt.UserRole))
        if inst is None:
            return
        on = it.checkState() == Qt.Checked
        if inst.get("enabled", True) != on:
            self.state.push_undo("Toggle effect")
            inst["enabled"] = on
            if it == self.list.currentItem() and self.enabled_box is not None:
                self.enabled_box.setChecked(on)
                self.apply_btn.setEnabled(on and self.target == "track" and
                                          not REGISTRY[inst["id"]].needs_sidechain)
            self._changed(immediate=True)

    def _reordered(self, *a):
        ch = self.chain()
        if ch is None:
            return
        order = [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]
        self.state.push_undo("Reorder effects")
        ch.sort(key=lambda inst: order.index(inst["uid"]) if inst["uid"] in order else 999)
        self._changed(immediate=True)

    def _add_menu(self):
        browser = EffectBrowser(LV.level(), self)
        result = browser.exec()
        item = browser.results.currentItem()
        eid = item.data(Qt.UserRole) if item else None
        browser.deleteLater()
        if result == 2:
            menu = QMenu(self)
            self._plugins_menu(menu)
            menu.exec(self.add_btn.mapToGlobal(self.add_btn.rect().bottomLeft()))
            menu.deleteLater()
        elif result == QDialog.Accepted and eid:
            self._add(eid)

    def _add(self, eid, **params):
        ch = self.chain()
        if ch is None:
            return
        self.state.push_undo("Add effect")
        row = self.list.currentRow()
        inst = new_instance(eid, **params)
        ch.insert(row + 1 if row >= 0 else len(ch), inst)
        self.refresh()
        self.list.setCurrentRow(ch.index(inst))
        self._changed(immediate=True)

    def _remove(self):
        ch = self.chain()
        row = self.list.currentRow()
        if ch is None or row < 0:
            return
        self.state.push_undo("Remove effect")
        u = self.list.item(row).data(Qt.UserRole)
        ch[:] = [e for e in ch if e["uid"] != u]
        self.refresh()
        self._changed(immediate=True)

    def _duplicate(self):
        from ..core.project import uid
        ch = self.chain()
        row = self.list.currentRow()
        if ch is None or row < 0:
            return
        inst = copy.deepcopy(self._inst_by_uid(self.list.item(row).data(Qt.UserRole)))
        inst["uid"] = uid()
        self.state.push_undo("Duplicate effect")
        ch.insert(row + 1, inst)
        self.refresh()
        self.list.setCurrentRow(row + 1)
        self._changed(immediate=True)

    def _move(self, d):
        ch = self.chain()
        row = self.list.currentRow()
        if ch is None or row < 0 or not (0 <= row + d < len(ch)):
            return
        self.state.push_undo("Move effect")
        u = self.list.item(row).data(Qt.UserRole)
        i = next(i for i, e in enumerate(ch) if e["uid"] == u)
        ch[i], ch[i + d] = ch[i + d], ch[i]
        self.refresh()
        self.list.setCurrentRow(row + d)
        self._changed(immediate=True)

    def _load_preset(self):
        ch = self.chain()
        if ch is None:
            return
        name = self.preset.currentText()
        if name.startswith("★ "):
            from ..core.project import uid
            saved = presets.list_user_presets().get(name[2:])
            try:
                if not isinstance(saved, list) or not saved:
                    raise ValueError()
                new = []
                for slot in saved:
                    if not isinstance(slot, dict) or not isinstance(slot.get("id"), str) or not slot["id"]:
                        raise ValueError()
                    entry = sanitize_instance(dict(copy.deepcopy(slot), uid=uid()))
                    effect = REGISTRY.get(entry["id"])
                    if effect:
                        for param in effect.params:
                            value = entry["params"][param.key]
                            if param.kind in ("float", "int") and not math.isfinite(value):
                                raise ValueError()
                            if param.kind == "choice" and value not in param.choices:
                                raise ValueError()
                    new.append(entry)
            except (TypeError, ValueError, KeyError, AttributeError):
                self.state.status.emit(f"Unable to load {name}. The current effects are unchanged.")
                self._fill_presets()
                return
        elif self.target == "master":
            new = presets.chain_master()
        else:
            new = presets.style_chain(name)
        self.state.push_undo(f"Load preset {name}")
        ch[:] = new
        self.refresh()
        self._changed(immediate=True)

    def _save_preset(self):
        ch = self.chain()
        if not ch:
            return
        name, ok = QInputDialog.getText(self, "Save preset", "Preset name:")
        if ok and name.strip():
            name = name.strip()
            if name in presets.list_user_presets() and QMessageBox.question(
                    self, "Replace preset?", f"Replace the saved preset '{name}'?",
                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
            try:
                presets.save_user_preset(name, ch)
            except (OSError, TypeError, ValueError) as exc:
                QMessageBox.warning(self, "Save preset", f"Could not save the preset. {exc}")
                return
            self._fill_presets()
            self.preset.setCurrentText(f"★ {name}")
            self.state.status.emit(f"Saved preset '{name}'")

    def _copy_chain(self):
        ch = self.chain()
        if not ch:
            self.state.status.emit("No effects in this chain to copy")
            return
        self._copied_chain = copy.deepcopy(ch)
        self.b_paste.setEnabled(True)
        self.state.status.emit(f"Copied {len(ch)} effect{'s' if len(ch) != 1 else ''} — switch tracks and click Paste")

    def _paste_chain(self):
        ch = self.chain()
        if ch is None or not self._copied_chain:
            return
        from ..core.project import uid
        self.state.push_undo("Paste FX chain")
        pasted = copy.deepcopy(self._copied_chain)
        for inst in pasted:
            inst["uid"] = uid()
        ch[:] = pasted
        self.refresh()
        self._changed(immediate=True)
        self.state.status.emit(f"Pasted {len(pasted)} effect{'s' if len(pasted) != 1 else ''} onto {self.title.text() if self.target != 'track' else (self._track().name if self._track() else 'track')}")

    def _toggle_master(self, on):
        self.target = "master" if on else "track"
        self._fill_presets()
        self.refresh()

    def _track_selected(self):
        if self.target.startswith("send:"):
            self.target = "track"
        self.refresh()

    def edit_send(self, name):
        if self.target == "master":
            self.target = "track"
            self._fill_presets()
        self.master_btn.blockSignals(True)
        self.master_btn.setChecked(False)
        self.master_btn.blockSignals(False)
        self.target = f"send:{name}"
        self.refresh()

    def _apply_destructive(self):
        row = self.list.currentRow()
        if row < 0:
            return
        inst = self._inst_by_uid(self.list.item(row).data(Qt.UserRole))
        if inst and self.apply_btn.isEnabled():
            self.apply_destructive.emit(copy.deepcopy(inst))

    # ------------------------------------------------------------ VST3 plugins
    def _plugins_menu(self, pm):
        from ..core import plugins as PL
        if not PL.available():
            a = pm.addAction("Plugin support isn't installed")
            a.setEnabled(False)
            return
        known = PL.known()
        by = {}
        for pinfo in known:
            by.setdefault(pinfo["category"], []).append(pinfo)
        for cat in sorted(by):
            sub = pm.addMenu(str(cat).replace("&", "&&"))
            for pinfo in sorted(by[cat], key=lambda x: x["name"].lower()):
                a = sub.addAction(pinfo["name"].replace("&", "&&"))
                a.setToolTip(pinfo["path"])
                a.triggered.connect(lambda _=False, pi=pinfo: self._add("vst3", path=pi["path"], plugin_name=pi["name"]))
        if not known:
            a = pm.addAction("No plugins found yet")
            a.setEnabled(False)
        pm.addSeparator()
        pm.addAction("Scan for plugins", self.scan_plugins)
        pm.addAction("Add plugin folder…", self._add_plugin_folder)

    def scan_plugins(self):
        from ..core import plugins as PL
        from .workers import run_task
        self.desc.setText("Scanning plugin folders…")
        run_task(lambda task: PL.scan(lambda t, f: task.report(t, f)),
                 lambda res: (self.desc.setText(f"Found {len(res)} plugin(s). Add one from + Add effect > Plugins."),
                              self.state.status.emit(f"{len(res)} VST3 plugin(s) ready")),
                 lambda tb: self.desc.setText("Plugin scan failed: " + tb.strip().splitlines()[-1][:150]),
                 lambda t, f: self.desc.setText(t))

    def _add_plugin_folder(self):
        from PySide6.QtWidgets import QFileDialog
        from ..core import plugins as PL
        d = QFileDialog.getExistingDirectory(self, "Folder with VST3 plugins")
        if d:
            cfg = PL.load_cfg()
            cfg.setdefault("dirs", [])
            if d not in cfg["dirs"]:
                cfg["dirs"].append(d)
            PL.save_cfg(cfg)
            self.scan_plugins()

    def _plugin_box(self, inst):
        import os
        from ..core import plugins as PL
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 6)
        p = inst["params"]
        ok = PL.available() and os.path.exists(p.get("path", ""))
        info = QLabel(f"<b>{p.get('plugin_name') or 'Plugin'}</b><br><span style='color:gray'>{p.get('path', '')}</span>"
                      if ok else "<b>Plugin missing</b>: the file isn't on this computer, so this slot passes audio "
                                 "through untouched. Install the plugin and re-scan.")
        info.setWordWrap(True)
        lay.addWidget(info)
        row = QHBoxLayout()
        open_b = QPushButton("Open plugin window")
        open_b.setObjectName("primary")
        open_b.setEnabled(ok)
        open_b.setToolTip("Shows the plugin's own controls. Close the window to keep your changes (Ctrl+Z undoes them).")
        open_b.clicked.connect(lambda: self._open_plugin(inst))
        row.addWidget(open_b)
        row.addStretch(1)
        lay.addLayout(row)
        return box

    def _open_plugin(self, inst):
        from ..core import plugins as PL
        p = inst["params"]
        try:
            pl = PL.load(p["path"], p.get("plugin_name", ""), p.get("state", ""))
        except Exception as e:
            QMessageBox.warning(self, "Plugin", f"Couldn't open the plugin: {e}")
            return
        before = p.get("state", "")
        self.state.status.emit(f"{p.get('plugin_name')}: close its window to keep the settings")
        try:
            pl.show_editor()            # blocks until the plugin window is closed
        except Exception as e:
            QMessageBox.warning(self, "Plugin", f"This plugin has no window of its own: {e}")
            return
        after = PL.get_state(pl)
        if after and after != before:
            self.state.push_undo(f"Edit {p.get('plugin_name')}")
            p["state"] = after
            self._changed(immediate=True)
            self.state.status.emit(f"{p.get('plugin_name')} settings saved with the song")
