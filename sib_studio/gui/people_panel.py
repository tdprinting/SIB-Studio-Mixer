"""People & headphones: a producer and up to two singers, each with their own mic, headphones and live
effects; record everyone at once; talk to the booth; line up Bluetooth/USB delays with a clap test."""
from __future__ import annotations

import copy
import json
import uuid

import numpy as np
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox, QLabel, QComboBox,
                               QSpinBox, QDoubleSpinBox, QCheckBox, QLineEdit, QPushButton, QSlider, QListWidget,
                               QListWidgetItem, QMenu, QScrollArea, QWidget, QDialogButtonBox, QMessageBox,
                               QFrame, QSizePolicy)

from ..core.effects import REGISTRY, CATEGORIES, new_instance
from ..core import capture, realtime
from ..core import paths as _P
from .dialogs import settings
from .widgets import ParamEditor
from . import levels as _LV
from ..core.levels import effect_visible
from . import audio_engine as AE

MAX_SINGERS = 2


def _person(pid, name, enabled):
    return dict(id=pid, name=name, enabled=enabled, in_dev="", in_ch=0, out_dev="", monitor=False, monitor_db=0.0,
                headphone_db=0.0, latency_ms=0.0, armed=False, rack=[], print_fx=False, preset="Dry (no effects)")


def default_people():
    return [_person("producer", "Producer", True)] + [
        _person(f"singer{i}", f"Singer {i}", False) for i in range(1, MAX_SINGERS + 1)]


def load_people():
    try:
        raw = settings().value("audio/people", "")
        ppl = json.loads(raw) if raw else None
    except Exception:
        ppl = None
    base = default_people()
    if not isinstance(ppl, list):
        return base
    by = {p.get("id"): p for p in ppl if isinstance(p, dict)}
    out = []
    for d in base:
        q = dict(d)
        q.update({k: v for k, v in by.get(d["id"], {}).items() if k in d})
        out.append(q)
    out[0]["enabled"] = True
    return out


def save_people(people):
    clean = [{k: v for k, v in p.items() if not k.startswith("_") and k != "rack_obj"} for p in people]
    settings().setValue("audio/people", json.dumps(clean))


# ----------------------------------------------------------------------------- input-rack presets
def _rack_presets():
    def inst(eid, **kw):
        return new_instance(eid, **kw)
    return {
        "Dry (no effects)": lambda: [],
        "Clean + reverb": lambda: [inst("eq", hpf_freq=100.0), inst("compressor", threshold_db=-22.0, ratio=3.0),
                                   inst("deesser"), inst("reverb", mix=14.0)],
        "Auto-Tune (melodic)": lambda: [inst("sib_tune", retune_ms=20.0), inst("eq", hpf_freq=100.0),
                                        inst("compressor", threshold_db=-22.0, ratio=3.0), inst("deesser"),
                                        inst("reverb", mix=15.0)],
        "Hard Auto-Tune": lambda: [inst("sib_tune", retune_ms=0.0, flex_cents=0.0, humanize=0.0),
                                   inst("eq", hpf_freq=110.0), inst("compressor", threshold_db=-24.0, ratio=4.0),
                                   inst("delay", mix=10.0), inst("reverb", mix=15.0)],
        "Radio voice": lambda: [inst("telephone"), inst("compressor", threshold_db=-20.0, ratio=4.0)],
        "Big hook (doubled)": lambda: [inst("sib_tune", retune_ms=15.0), inst("doubler"), inst("compressor"),
                                       inst("reverb", mix=20.0)],
        # live versions of the researched track presets (core/presets.py), minus the effects that need a render
        "Full & rich": lambda: [inst("eq", hpf_freq=80.0, low_shelf_freq=200.0, low_shelf_gain=2.0, mud_freq=400.0,
                                     mud_gain=-2.0, presence_gain=2.0, air_gain=2.0),
                                inst("tube_comp", threshold_db=-30.0, ratio=6.0, attack_ms=10.0, drive_db=4.0,
                                     mix=35.0),
                                inst("saturation", mode="tape", drive_db=7.0, mix=30.0), inst("deesser"),
                                inst("doubler", voices=2, detune_cents=8.0, delay_ms=18.0, mix=30.0),
                                inst("reverb", decay_s=0.9, size=0.4, predelay_ms=20.0, mix=12.0)],
        "Pro rap lead": lambda: [inst("eq", hpf_freq=90.0, mud_gain=-3.0, nasal_gain=-1.5, presence_gain=2.5,
                                      air_gain=3.0),
                                 inst("compressor", threshold_db=-18.0, ratio=4.0, attack_ms=1.0, release_ms=40.0),
                                 inst("tube_comp", threshold_db=-20.0, ratio=2.5, attack_ms=30.0, drive_db=3.0),
                                 inst("deesser"), inst("saturation", mode="tape", drive_db=5.0, mix=15.0),
                                 inst("delay", sync=False, time_ms=100.0, feedback=8.0, mix=9.0, ping_pong=False),
                                 inst("reverb", decay_s=1.2, size=0.45, predelay_ms=40.0, mix=10.0)],
        "Smooth R&B": lambda: [inst("eq", hpf_freq=85.0, low_shelf_gain=1.0, presence_freq=3500.0,
                                    presence_gain=-1.0, air_gain=3.5),
                               inst("tube_comp", threshold_db=-24.0, ratio=3.0, attack_ms=30.0, release_ms=250.0),
                               inst("deesser", max_reduction_db=7.0),
                               inst("saturation", mode="tube", drive_db=4.0, mix=15.0),
                               inst("delay", division="1/4", feedback=28.0, mix=12.0),
                               # 1.4 s, not the track's 1.8 s: a long live reverb is the costliest block in a
                               # mic rack, and this is only what the singer hears (the take records clean)
                               inst("reverb", decay_s=1.4, size=0.7, predelay_ms=15.0, mix=18.0)],
        "Trap upfront": lambda: [inst("eq", hpf_freq=110.0, mud_gain=-3.5, presence_freq=3000.0, presence_gain=3.0),
                                 inst("compressor", threshold_db=-20.0, ratio=5.0, attack_ms=1.0, release_ms=35.0),
                                 inst("tube_comp", threshold_db=-16.0, ratio=2.0, attack_ms=25.0, drive_db=5.0),
                                 inst("deesser", max_reduction_db=7.0),
                                 inst("saturation", mode="tube", drive_db=8.0, mix=20.0),
                                 inst("delay", sync=False, time_ms=90.0, feedback=10.0, mix=10.0, ping_pong=False),
                                 inst("reverb", decay_s=1.2, size=0.45, predelay_ms=70.0, mix=12.0)],
    }


RACK_PRESETS = list(_rack_presets().keys())


def rack_preset(name):
    f = _rack_presets().get(name)
    return f() if f else []


# ----------------------------------------------------------------------------- recording hooks (MainWindow)
def setup_recording(win):
    """Record every armed person to their own track. -> True if that applies (False = classic recording)."""
    e = win.engine
    ppl = [p for p in e.people if p.get("enabled", True)]
    armed = [p for p in ppl if p.get("armed")]
    if len(ppl) < 2 or not armed:
        return False
    proj = win.state.project
    win._rec_tracks = {}
    used_names = set()
    for p in e.people:
        # Reserve names even while a singer is disarmed. Switching who records
        # should not route a second singer with the same name onto the first.
        name = f"{p.get('name') or p['id']} Vocal"
        if name.casefold() in used_names:
            name += f" ({p['id']})"
        used_names.add(name.casefold())
        if not p.get("enabled", True) or not p.get("armed"):
            continue
        # A display name is editable. Persist the booth input on its lane
        # and keep printed performances separate from takes that need FX.
        printed = bool(p.get("print_fx"))
        vocals = proj.vocal_tracks()
        t = next((v for v in vocals if v.recording_person == p["id"] and v.input_printed == printed), None)
        if t is None:
            legacy = [v for v in vocals if not v.recording_person and v.name == name
                      and not (printed and any(f.get("enabled", True) for f in v.fx))]
            if len(legacy) == 1:
                t = legacy[0]
        if t is None:
            taken = {v.name.casefold() for v in vocals}
            if name.casefold() in taken:
                base = name + (" (printed)" if printed else " (dry)")
                name = base
                n = 2
                while name.casefold() in taken:
                    name = f"{base} {n}"
                    n += 1
            t = proj.add_track(name, "vocal", "Lead")
            # Replace the generic lead preset only on a new lane. Printed
            # takes already contain the rack, and reused lanes keep their mix.
            rack = [] if p.get("print_fx") else p.get("rack") or []
            t.fx = [dict(copy.deepcopy(fx), uid=uuid.uuid4().hex[:10]) for fx in rack]
        t.recording_person = p["id"]
        t.input_printed = printed
        t.armed = True
        win._rec_tracks[p["id"]] = t
    destinations = {t.id for t in win._rec_tracks.values()}
    for t in proj.vocal_tracks():
        if t.recording_person and t.id not in destinations:
            t.armed = False
    e.record_people = [p["id"] for p in armed]
    win.state.tracks_changed.emit()
    return True


def save_takes(win, person_takes, punch=False):
    proj = win.state.project
    changed, lines = [], []
    for pid, takes in person_takes.items():
        t = win._rec_tracks.get(pid)
        takes = capture.usable_takes(takes, proj.sr, punch)
        if t is None or not takes:
            continue
        if not changed:
            win.state.push_undo("Punch in" if punch else "Record")
        capture.add_takes(proj, t, takes, punch)
        changed.append(t.id)
        peak = max(float(np.max(np.abs(data))) for _, data in takes)
        warn = " (clipped)" if peak >= 0.99 else (" (silent)" if peak < 0.001 else
                                               " (quiet)" if peak < 0.1 else "")
        lines.append(f"{t.name}: {len(takes)}{warn}")
    if changed:
        win.state.modified(changed)
        win.timeline.rebuild()
    win._rec_tracks = {}
    if lines:
        win.state.status.emit("Recorded " + " · ".join(lines))
    else:
        win.state.status.emit("No audio was captured inside the punch range." if punch else
                              "The recording was too short to save a take.")


# ----------------------------------------------------------------------------- rack editor
class RackEditor(QDialog):
    """Edit one person's live input rack: what they hear on their mic (and what their track starts with)."""

    def __init__(self, person, ctx, on_change, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Live effects - {person.get('name')}")
        self.resize(720, 520)
        self.chain = copy.deepcopy(person.get("rack") or [])
        self.on_change = on_change
        lay = QHBoxLayout(self)
        left = QVBoxLayout()
        lay.addLayout(left, 0)
        info = QLabel("These run live on the mic, so the singer hears them while recording.\n"
                      "Tick or untick to switch one off. Changes are heard at once.")
        info.setWordWrap(True)
        info.setObjectName("muted")
        left.addWidget(info)
        self.list = QListWidget()
        self.list.setMinimumWidth(230)
        self.list.currentRowChanged.connect(self._select)
        self.list.itemChanged.connect(self._toggled)
        left.addWidget(self.list, 1)
        row = QHBoxLayout()
        add = QPushButton("+ Add")
        m = QMenu(add)
        for cat in CATEGORIES:
            sub = None
            for d in REGISTRY.values():
                if d.category != cat or not realtime.is_live(d.id, "input") or d.id in ("audition_fx", "vst3",
                                                                                         "match_eq", "vocal_remover"):
                    continue
                if not effect_visible(d, _LV.level()):          # only the effects for your level
                    continue
                sub = sub or m.addMenu(cat.replace("&", "&&"))
                sub.addAction(d.name.replace("&", "&&"), lambda eid=d.id: self._add(eid))
        add.setMenu(m)
        rm = QPushButton("Remove")
        rm.clicked.connect(self._remove)
        up = QPushButton("▲")
        up.clicked.connect(lambda: self._move(-1))
        dn = QPushButton("▼")
        dn.clicked.connect(lambda: self._move(1))
        for b in (add, rm, up, dn):
            row.addWidget(b)
        left.addLayout(row)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        lay.addWidget(self.area, 1)
        bb = QDialogButtonBox(QDialogButtonBox.Close)
        bb.rejected.connect(self.reject)
        left.addWidget(bb)
        self._fill()

    def _fill(self, row=0):
        self.list.blockSignals(True)
        self.list.clear()
        for inst in self.chain:
            d = REGISTRY.get(inst["id"])
            name = d.name if d else inst["id"]
            if inst["id"] == "sib_tune":
                name += "  (live)"
            elif not realtime.is_live(inst["id"], mode="input"):
                name += " · Track only"
            it = QListWidgetItem(name)
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if inst.get("enabled", True) else Qt.Unchecked)
            self.list.addItem(it)
        self.list.blockSignals(False)
        if self.chain:
            self.list.setCurrentRow(max(0, min(row, len(self.chain) - 1)))
        else:
            self.area.setWidget(QLabel("  No live effects: the singer hears their mic dry."))

    def _emit(self):
        self.on_change(copy.deepcopy(self.chain))

    def _select(self, row):
        if row < 0 or row >= len(self.chain):
            return
        inst = self.chain[row]
        d = REGISTRY[inst["id"]]
        box = QWidget()
        bl = QVBoxLayout(box)
        if inst["id"] == "sib_tune":
            n = QLabel("Live tune is a fast version for the headphones. The recorded take stays dry and its track "
                       "gets the full-quality SIB Tune with these same settings.")
            n.setWordWrap(True)
            n.setObjectName("muted")
            bl.addWidget(n)
        from . import levels as LV
        ed = ParamEditor(d, inst["params"], level=LV.level())
        ed.changed.connect(lambda k, v, inst=inst: self._param(inst, k, v))
        bl.addWidget(ed)
        bl.addStretch(1)
        self.area.setWidget(box)

    def _param(self, inst, k, v):
        inst["params"][k] = v
        self._emit()

    def _toggled(self, it):
        r = self.list.row(it)
        if 0 <= r < len(self.chain):
            self.chain[r]["enabled"] = it.checkState() == Qt.Checked
            self._emit()

    def _add(self, eid):
        self.chain.append(new_instance(eid))
        self._fill(len(self.chain) - 1)
        self._emit()

    def _remove(self):
        r = self.list.currentRow()
        if 0 <= r < len(self.chain):
            self.chain.pop(r)
            self._fill(r)
            self._emit()

    def _move(self, d):
        r = self.list.currentRow()
        j = r + d
        if 0 <= r < len(self.chain) and 0 <= j < len(self.chain):
            self.chain[r], self.chain[j] = self.chain[j], self.chain[r]
            self._fill(j)
            self._emit()


# ----------------------------------------------------------------------------- the dialog
KIND_TEXT = {"bluetooth": "Bluetooth", "usb": "USB", "jack": "Built-in jack (3.5 mm)", "": ""}


class PersonBox(QGroupBox):
    def __init__(self, person, ins, outs, dlg):
        super().__init__()
        self.p = person
        self.dlg = dlg
        first = person["id"] == "producer"
        g = QGridLayout(self)
        g.setColumnStretch(1, 1)
        r = 0
        self.enabled = QCheckBox("Use")
        self.enabled.setChecked(bool(person.get("enabled")) or first)
        self.enabled.setEnabled(not first)
        self.name = QLineEdit(person.get("name", ""))
        top = QHBoxLayout()
        top.addWidget(self.enabled)
        top.addWidget(self.name, 1)
        g.addLayout(top, r, 0, 1, 2); r += 1

        g.addWidget(QLabel("Microphone"), r, 0)
        self.mic = QComboBox()
        self.mic.addItem("Studio settings input" if first else "System default mic", "")
        for i, lab, ch, _ in ins:
            self.mic.addItem(lab, lab)
        self._pick(self.mic, person.get("in_dev"))
        self.mic.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.mic.setMinimumContentsLength(18)   # long device names must not widen the window
        g.addWidget(self.mic, r, 1); r += 1
        g.addWidget(QLabel("Mic channel"), r, 0)
        self.ch = QSpinBox()
        self.ch.setRange(1, 32)
        self.ch.setValue(int(person.get("in_ch", 0)) + 1)
        self.ch.setToolTip("Input number on an audio interface (1 = left / first input)")
        g.addWidget(self.ch, r, 1); r += 1

        g.addWidget(QLabel("Headphones"), r, 0)
        self.hp = QComboBox()
        self.hp.addItem("Studio settings output" if first else "Same as producer", "")
        for i, lab, ch, _ in outs:
            self.hp.addItem(lab, lab)
        self._pick(self.hp, person.get("out_dev"))
        self.hp.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.hp.setMinimumContentsLength(18)   # long device names must not widen the window
        g.addWidget(self.hp, r, 1); r += 1
        self.kind = QLabel("")
        self.kind.setObjectName("muted")
        self.kind.setWordWrap(True)
        g.addWidget(self.kind, r, 0, 1, 2); r += 1

        self.monitor = QCheckBox("Hear my mic in my headphones")
        self.monitor.setChecked(bool(person.get("monitor")))
        g.addWidget(self.monitor, r, 0, 1, 2); r += 1
        g.addWidget(QLabel("My mic level"), r, 0)
        self.mon_db = self._slider(person.get("monitor_db", 0.0))
        g.addWidget(self.mon_db, r, 1); r += 1
        g.addWidget(QLabel("Headphone volume"), r, 0)
        self.hp_db = self._slider(person.get("headphone_db", 0.0))
        g.addWidget(self.hp_db, r, 1); r += 1

        g.addWidget(QLabel("Live effects"), r, 0)
        fx = QHBoxLayout()
        self.preset = QComboBox()
        self.preset.addItems(RACK_PRESETS + ["Custom"])
        cur = person.get("preset") or ("Custom" if person.get("rack") else RACK_PRESETS[0])
        self.preset.setCurrentText(cur if cur in RACK_PRESETS + ["Custom"] else "Custom")
        self.preset.currentTextChanged.connect(self._preset)
        edit = QPushButton("Edit…")
        edit.clicked.connect(self._edit_rack)
        fx.addWidget(self.preset, 1)
        fx.addWidget(edit)
        g.addLayout(fx, r, 1); r += 1
        self.print_fx = QCheckBox("Print effects into the take")
        self.print_fx.setChecked(bool(person.get("print_fx")))
        self._sync_print()
        g.addWidget(self.print_fx, r, 0, 1, 2); r += 1

        self.armed = QCheckBox("Record this person")
        self.armed.setChecked(bool(person.get("armed")))
        g.addWidget(self.armed, r, 0, 1, 2); r += 1

        g.addWidget(QLabel("Delay fix"), r, 0)
        lat = QHBoxLayout()
        self.lat = QDoubleSpinBox()
        self.lat.setRange(-500, 1000)
        self.lat.setSuffix(" ms")
        self.lat.setDecimals(0)
        self.lat.setValue(float(person.get("latency_ms", 0.0)))
        self.lat.setToolTip("Moves this person's recordings earlier by this much (Bluetooth needs 150-300 ms)")
        clap = QPushButton("Clap test…")
        clap.setToolTip("Clap along to 8 clicks; SIB measures how late your mic hears you and fills this in")
        clap.clicked.connect(lambda: dlg.clap_test(self))
        lat.addWidget(self.lat, 1)
        lat.addWidget(clap)
        g.addLayout(lat, r, 1); r += 1
        self.meter = QLabel("")
        self.meter.setObjectName("muted")
        self.meter.setWordWrap(True)
        g.addWidget(self.meter, r, 0, 1, 2)
        g.setRowStretch(r + 1, 1)            # spare height goes below the controls, not into a blank label

        for w in (self.mic, self.hp):
            w.currentIndexChanged.connect(self._kinds)
        self.enabled.toggled.connect(self._enable)
        self._kinds()
        self._enable(self.enabled.isChecked())

    def _slider(self, val):
        s = QSlider(Qt.Horizontal)
        s.setRange(-30, 6)
        s.setValue(int(round(float(val))))
        s.setToolTip("dB")
        return s

    @staticmethod
    def _pick(combo, label):
        if label:
            i = combo.findData(label)
            if i < 0:
                combo.addItem(f"{label} (not connected)", label)
                i = combo.count() - 1
            combo.setCurrentIndex(i)

    def _enable(self, on):
        for w in self.findChildren(QWidget):
            if w is not self.enabled:
                w.setEnabled(on)
        self._sync_print()

    def _kinds(self):
        bits = []
        mk = AE.device_kind(self.mic.currentText()) if self.mic.currentData() else ""
        hk = AE.device_kind(self.hp.currentText()) if self.hp.currentData() else ""
        if mk:
            bits.append(f"Mic: {KIND_TEXT[mk]}")
        if hk:
            bits.append(f"Headphones: {KIND_TEXT[hk]}")
        warn = ""
        if mk == "bluetooth":
            warn = ("  ⚠ A Bluetooth headset's mic switches it to low-quality call sound. "
                    "Record with another mic if you can.")
        elif hk == "bluetooth":
            warn = "  ⚠ Bluetooth adds 150-300 ms of delay. Run the Clap test so takes line up."
        self.kind.setText(" · ".join(bits) + warn)
        self.kind.setVisible(bool(bits or warn))

    def _preset(self, name):
        if name in RACK_PRESETS:
            self.p["rack"] = rack_preset(name)
            self.p["preset"] = name
            self._sync_print()
            self.dlg.rack_changed(self.p)

    def _sync_print(self):
        allowed = realtime.can_print_input(self.p.get("rack") or ())
        self.print_fx.setEnabled(self.enabled.isChecked() and allowed)
        if not allowed:
            self.print_fx.setChecked(False)
        self.print_fx.setToolTip("Off records a clean take. Fixed-latency built-in effects can be printed." if allowed
                                 else "This rack records dry. You can still tune or add plug-ins on the track.")

    def _edit_rack(self):
        def changed(chain):
            self.p["rack"] = chain
            self.p["preset"] = "Custom"
            self.preset.blockSignals(True)
            self.preset.setCurrentText("Custom")
            self.preset.blockSignals(False)
            self._sync_print()
            self.dlg.rack_changed(self.p)
        RackEditor(self.p, self.dlg.ctx(), changed, self).exec()

    def collect(self):
        p = self.p
        p.update(enabled=self.enabled.isChecked(), name=self.name.text().strip() or p["name"],
                 in_dev=self.mic.currentData() or "", in_ch=self.ch.value() - 1, out_dev=self.hp.currentData() or "",
                 monitor=self.monitor.isChecked(), monitor_db=float(self.mon_db.value()),
                 headphone_db=float(self.hp_db.value()), armed=self.armed.isChecked(),
                 print_fx=self.print_fx.isChecked(), latency_ms=float(self.lat.value()))
        return p


class PeopleDialog(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.win = win
        self.setWindowTitle("People & headphones")
        self.resize(1080, 640)
        self.people = copy.deepcopy([{k: v for k, v in p.items() if k != "rack_obj"} for p in win.engine.people]
                                    or load_people())
        ins, outs = AE.list_devices()
        lay = QVBoxLayout(self)
        intro = QLabel("Record a producer and up to two singers at once. Each person can have their own mic and "
                       "their own headphones - the laptop's 3.5 mm jack, USB headsets and Bluetooth all work at the "
                       "same time. Everyone hears the beat and every mic that has \"Hear my mic\" on.")
        intro.setWordWrap(True)
        lay.addWidget(intro)
        row = QHBoxLayout()
        self.boxes = []
        for p in self.people:
            b = PersonBox(p, ins, outs, self)
            b.setTitle({"producer": "Producer"}.get(p["id"], p["name"]))
            row.addWidget(b, 1)
            self.boxes.append(b)
        lay.addLayout(row, 1)
        tips = QLabel("Tips: wired headphones have almost no delay; Bluetooth is fine to listen with but run the "
                      "Clap test. Turn \"Hear my mic\" off for anyone listening through speakers (feedback). "
                      "Hold Talk on the toolbar to speak into the singers' headphones.")
        tips.setWordWrap(True)
        tips.setObjectName("muted")
        lay.addWidget(tips)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Apply | QDialogButtonBox.Cancel)
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        bb.button(QDialogButtonBox.Apply).clicked.connect(self.apply)
        lay.addWidget(bb)
        self._meter = QTimer(self)
        self._meter.setInterval(120)
        self._meter.timeout.connect(self._show_levels)
        self._meter.start()
        self._open_meters()

    def _open_meters(self):
        """Open everyone's mic while this window is up, so the level meters work before anything is armed."""
        e = self.win.engine
        e.meter_all = True
        if e.available and not e.playing:
            e.close()                        # reopen so every enabled person's mic is included
            e.start_input_meter()

    def ctx(self):
        p = self.win.state.project
        return p.ctx() if p else {}

    def rack_changed(self, person):
        self.win.engine.update_person_rack(person["id"], person.get("rack") or [], self.ctx())

    def _show_levels(self):
        pk = self.win.engine.peak_people
        for b in self.boxes:
            v = pk.get(b.p["id"])
            if v is None:
                b.meter.setText("")
                continue
            db = 20 * np.log10(max(v, 1e-6))
            bars = int(max(0, min(20, (db + 60) / 3)))
            # a muted mic sends pure digital silence; after 3 s of it, say so instead of showing an empty meter
            b._silent = 0 if v >= 0.001 else getattr(b, "_silent", 0) + 1
            hint = ("  ⚠ No sound: " + _P.mic_muted_hint() if b._silent * self._meter.interval() >= 3000 else "")
            b.meter.setText("Mic  " + "▮" * bars + "▯" * (20 - bars) + ("  CLIP" if v >= 0.99 else "") + hint)

    def apply(self):
        for b in self.boxes:
            b.collect()
        save_people(self.people)
        apply_people(self.win, self.people)
        self._open_meters()                  # apply closed the streams to reopen them with the new devices

    def _ok(self):
        self.apply()
        self.accept()

    def done(self, r):                       # OK, Cancel and the close button all end here
        self._meter.stop()
        super().done(r)
        e = self.win.engine
        e.meter_all = False
        if not e.playing:
            e.stop_input_meter()             # keep the mics open only if something is armed or monitoring
            self.win._update_input_meter()

    # --------------------------------------------------------------- clap test
    def clap_test(self, box):
        """Play 8 clicks into this person's headphones and record their mic while they clap along."""
        import sounddevice as sd
        box.collect()
        p = box.p
        e = self.win.engine
        if e.playing:
            QMessageBox.information(self, "Clap test", "Stop playback first.")
            return
        sr = e.sr
        beat = int(sr * 0.5)                      # 120 BPM
        lead = int(sr * 1.0)
        clicks = [lead + i * beat for i in range(8)]
        n = clicks[-1] + int(sr * 1.0)
        out = np.zeros((n, 2), np.float32)
        ck = AE.make_click(sr, True) * 1.6
        for c in clicks:
            out[c:c + len(ck)] += ck[:, None]
        if QMessageBox.question(self, "Clap test", f"{p['name']}: put your headphones on. When you press Yes you "
                                "will hear 8 clicks - clap (or say \"ta\") exactly on each one.") != QMessageBox.Yes:
            return
        e.stop_input_meter()
        try:
            in_dev = AE.resolve_device(p.get("in_dev"), True) if p.get("in_dev") else e.in_device
            out_dev = AE.resolve_device(p.get("out_dev"), False) if p.get("out_dev") else (
                e.out_device if p["id"] == "producer" else (AE.resolve_device(self.people[0].get("out_dev"), False)
                                                            if self.people[0].get("out_dev") else e.out_device))
            ch = int(p.get("in_ch", 0))
            info = sd.query_devices(in_dev if in_dev is not None else sd.default.device[0])
            nch = max(1, min(int(info["max_input_channels"]), ch + 1))
            try:
                rec = sd.playrec(out, sr, channels=nch, device=(in_dev, out_dev), dtype="float32", blocking=True)
            except Exception:
                rec = np.zeros((n, nch), np.float32)
                got = []
                ins = sd.InputStream(samplerate=sr, device=in_dev, channels=nch, dtype="float32",
                                     callback=lambda d, f, t, s: got.append(d.copy()))
                ins.start()
                sd.play(out, sr, device=out_dev, blocking=True)
                ins.stop()
                ins.close()
                if got:
                    g = np.concatenate(got)[:n]
                    rec[: len(g)] = g
            mono = rec[:, min(ch, rec.shape[1] - 1)]
            ms = e.measure_offset(mono, clicks, sr)
        except Exception as ex:
            QMessageBox.warning(self, "Clap test", f"Couldn't run the test:\n{ex}")
            return
        finally:
            QTimer.singleShot(200, self.win._update_input_meter)
        if ms is None:
            QMessageBox.information(self, "Clap test", "Couldn't hear clear claps. Try again a bit louder, "
                                    "closer to the mic.")
            return
        # The software delays SIB already knows about are corrected separately; the remainder is the fix.
        known = 0.0
        try:
            known = (float(sd.query_devices(in_dev if in_dev is not None else sd.default.device[0])
                           ["default_low_input_latency"]) +
                     float(sd.query_devices(out_dev if out_dev is not None else sd.default.device[1])
                           ["default_low_output_latency"])) * 1000.0
        except Exception:
            pass
        fix = max(-500.0, min(1000.0, ms - known))
        box.lat.setValue(round(fix))
        QMessageBox.information(self, "Clap test", f"Your claps arrived {ms:.0f} ms after the clicks.\n"
                                f"Delay fix set to {fix:.0f} ms. Press OK or Apply to keep it.")


# ----------------------------------------------------------------------------- wiring
def apply_people(win, people):
    p = win.state.project
    win.engine.set_people(people, p.ctx() if p else {})
    if not win.engine.playing:
        win.engine.close()                   # reopen the mics/headphones with the new setup
    _update_talk(win)
    win._update_input_meter()


def _update_talk(win):
    b = getattr(win, "talk_btn", None)
    if b is not None:
        mon = (getattr(win, "_tb_items", {}).get("monitor") or [None])[0]
        b.setVisible(b._sib_cond() and (mon is None or not mon.isHidden()))


def install_people(win):
    """Menu items, the Talk button, the real-time effects switch and saved people."""
    win.engine.set_people(load_people(), {})
    win.live_fx_on = settings().value("audio/live_fx", True) in (True, "true", "1", 1)
    win.engine.live_fx = win.live_fx_on

    a = QAction("People && headphones…", win)
    a.setShortcut(QKeySequence("Ctrl+Shift+H"))
    a.setStatusTip("Set up a producer and up to two singers with their own mics, headphones and live effects")
    a.triggered.connect(lambda: PeopleDialog(win).exec())
    win.a_people = a
    live = QAction("Real-time effects", win)
    live.setCheckable(True)
    live.setChecked(win.live_fx_on)
    live.setStatusTip("Effects run while you play, so every change is heard at once (export always uses the "
                      "full-quality render)")

    def toggle(on):
        win.live_fx_on = bool(on)
        win.engine.live_fx = bool(on)
        settings().setValue("audio/live_fx", bool(on))
        win._live_racks = {}
        win.fx.update_routes()
        if win.engine.playing:
            win.stop()
            win.state.status.emit("Real-time effects " + ("on" if on else "off") + " - press Play again")
    live.toggled.connect(toggle)
    win.a_live_fx = live
    win.balance_fx = settings().value("audio/balance_fx",True,bool)
    balance = QAction("Balance heavy mixes",win)
    balance.setCheckable(True)
    balance.setChecked(win.balance_fx)
    balance.setEnabled(win.live_fx_on)
    live.toggled.connect(balance.setEnabled)
    balance.setStatusTip("Keep the current vocal live and prepare other busy racks before playback. "
                         "Monitoring and export stay independent.")
    def change_balance(on):
        win.balance_fx = bool(on)
        settings().setValue("audio/balance_fx",bool(on))
        win.state.status.emit("Playback load setting saved for the next Play")
    balance.toggled.connect(change_balance)
    win.a_balance_fx = balance
    mb = win.menuBar()
    for m in (x.menu() for x in mb.actions() if x.menu()):
        title = m.title().replace("&", "")
        if title == "File" and getattr(win, "a_settings", None) in m.actions():
            m.insertAction(win.a_settings, a)
        if title == "Mix":
            first = m.actions()[0] if m.actions() else None
            m.insertAction(first, live) if first else m.addAction(live)
            m.insertAction(first, balance) if first else m.addAction(balance)

    # Talk (hold) on the toolbar, next to Monitor
    btn = QPushButton("Talk")
    btn.setToolTip("Hold to talk into the singers' headphones")
    btn.setFocusPolicy(Qt.NoFocus)
    btn.pressed.connect(lambda: setattr(win.engine, "talk", True))
    btn.released.connect(lambda: setattr(win.engine, "talk", False))
    btn._sib_cond = lambda: sum(1 for q in win.engine.people if q.get("enabled")) > 1
    win.talk_btn = btn
    try:
        mon = win._tb_items.get("monitor", [None])[-1]
        lay = mon.parentWidget().layout() if mon is not None else None
        if lay is not None:
            lay.insertWidget(lay.indexOf(mon) + 1, btn)
            win._tb_items.setdefault("monitor", []).append(btn)
    except Exception:
        pass
    _update_talk(win)
