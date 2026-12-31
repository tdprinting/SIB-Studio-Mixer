"""Dialogs: audio settings, export, Audition export, new project, about/credits."""
from __future__ import annotations

import os
from contextlib import contextmanager
from PySide6.QtCore import Qt, QSettings
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (QDialog, QFormLayout, QComboBox, QSpinBox, QDoubleSpinBox, QDialogButtonBox,
                               QVBoxLayout, QLabel, QCheckBox, QLineEdit, QPushButton, QHBoxLayout, QFileDialog,
                               QGroupBox, QRadioButton, QButtonGroup, QTabWidget, QWidget, QMessageBox)

from .. import APP_NAME, APP_LONG_NAME, __version__, CREATORS, DEDICATION
from . import theme, glass
from .audio_engine import list_devices, default_devices
from ..core.audition import find_audition
from ..core.audio_io import portable_basename
from ..core.delivery import show_mix_path


@contextmanager
def temporary_dialog(dialog):
    """Read the result while the dialog lives, then release its widgets and song."""
    try:
        yield dialog
    finally:
        dialog.deleteLater()


def settings():
    """App preferences (Windows registry). SIB_SETTINGS_INI=<file> points them at a scratch .ini instead,
    so test runs and screenshot scripts never change the user's real settings."""
    ini = os.environ.get("SIB_SETTINGS_INI")
    if ini:
        return QSettings(ini, QSettings.IniFormat)
    return QSettings("SIB", "SIB Studio Mixer")


def audio_device_index(prefs, key, devices):
    """Use a saved device name and host API, or migrate the old PortAudio index."""
    endpoint = prefs.value(f"audio/{key}_label", "", str)
    if endpoint:
        return next((i for i, label, *_ in devices if label == endpoint), -1)
    legacy = prefs.value(f"audio/{key}", -1)
    try:
        legacy = int(legacy)
    except (TypeError, ValueError):
        return -1
    return legacy if any(i == legacy for i, *_ in devices) else -1


class AudioSettingsDialog(QDialog):
    def __init__(self, engine, parent=None, *, default_sr=None):
        super().__init__(parent)
        self.setWindowTitle("Studio settings")
        self.engine = engine
        self.resize(590, 470)
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs, 1)
        audio = QWidget()
        f = QFormLayout(audio)
        f.setContentsMargins(15, 13, 15, 13)
        tabs.addTab(audio, "Audio")
        prefs = settings()
        ins, outs = list_devices()
        di, _ = default_devices()
        channels = {i: count for i, _, count, _ in ins}
        self.inp = self._device_combo(ins, "in", engine.in_device)
        self.out = self._device_combo(outs, "out", engine.out_device)
        f.addRow("Microphone / interface input", self.inp)
        self.ch = QSpinBox()
        self.ch.setRange(1, max(32, engine.input_channel + 1))
        self.ch.setValue(engine.input_channel + 1)

        def input_changed():
            dev = self.inp.currentData()
            self.ch.setMaximum(channels.get(di if dev == -1 else dev, 32))

        self.inp.currentIndexChanged.connect(input_changed)
        input_changed()
        f.addRow("Input channel", self.ch)
        f.addRow("Output (headphones)", self.out)
        self.sr = QComboBox()
        for r in (44100, 48000, 88200, 96000):
            self.sr.addItem(str(r), r)
        self.sr.setCurrentText(str(engine.sr if default_sr is None else default_sr))
        f.addRow("New projects", self.sr)
        self.sr.setToolTip("Default sample rate in Hz for new projects. The open project has its own rate.")
        f.addRow("Current project", QLabel(f"{engine.sr:,} Hz"))
        self.bs = QComboBox()
        for b in (64, 128, 256, 512, 1024, 2048):
            preset = {128: "Tracking", 256: "Balanced", 1024: "Mixing"}.get(b)
            label = f"{b} samples · {b / engine.sr * 1000:.1f} ms"
            self.bs.addItem(f"{preset}  ·  {label}" if preset else label, b)
        self._select(self.bs, engine.blocksize)
        f.addRow("Buffer size", self.bs)
        self.bs.setToolTip("Buffer duration at the project sample rate. Driver and effect latency are extra.")
        self.lat = QDoubleSpinBox(); self.lat.setRange(-200, 500); self.lat.setValue(engine.latency_comp_ms)
        self.lat.setSuffix(" ms")
        self.lat.setToolTip("Extra recording offset. If your takes land late, increase this.")
        f.addRow("Recording offset", self.lat)
        from ..core.paths import low_latency_hint
        hint = QLabel(low_latency_hint() + "\n"
                      "Use headphones while recording so the beat doesn't bleed into the mic.")
        hint.setObjectName("muted")
        hint.setWordWrap(True)
        f.addRow(hint)
        self.device_result = QLabel()
        self.device_result.setWordWrap(True)
        self.device_result.setObjectName("muted")
        check = QPushButton("Check device settings")
        check.setEnabled(engine.available)
        check.clicked.connect(self._check_devices)
        f.addRow(check)
        f.addRow(self.device_result)
        if not engine.available:
            self.device_result.setText("Install sounddevice to enable playback and recording.")

        desk = QWidget()
        form = QFormLayout(desk)
        form.setContentsMargins(15, 13, 15, 13)
        tabs.addTab(desk, "Workspace")
        from . import levels, theme
        self.theme_box = QComboBox()
        for key in theme.THEME_ORDER:
            spec = theme.THEMES[key]
            self.theme_box.addItem(f"{spec['name']}  —  {spec['subtitle'].split(',')[0]}", key)
        idx_t = self.theme_box.findData(theme.current_theme())
        if idx_t >= 0:
            self.theme_box.setCurrentIndex(idx_t)
        self.theme_box.setToolTip("Choose Shadows in the Booth, Glass, Simplistic or Detailed")
        form.addRow("Theme", self.theme_box)
        self.level = QComboBox()
        self.level.addItems(levels.LEVELS)
        self.level.setCurrentIndex(levels.level())
        form.addRow("Experience", self.level)
        self.count_in = QComboBox()
        self.count_in.addItems(["Off", "1 bar", "2 bars"])
        self.count_in.setCurrentIndex(max(0, min(2, prefs.value("audio/count_in_bars", 1, int))))
        form.addRow("Record count-in", self.count_in)
        self.reduce_motion = QCheckBox("Reduce interface motion")
        self.reduce_motion.setChecked(glass.reduced_motion())
        form.addRow(self.reduce_motion)
        self.follow_guide = QCheckBox("Open songs at the suggested stage")
        self.follow_guide.setChecked(prefs.value("ui/follow_guide", True, bool))
        form.addRow(self.follow_guide)
        self.start_card = QCheckBox("Show the start card in an empty session")
        self.start_card.setChecked(prefs.value("ui/start_card", True, bool))
        form.addRow(self.start_card)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        layout.addWidget(bb)

    def _check_devices(self):
        from . import audio_engine
        sd = audio_engine.sd
        messages = []
        for name, probe, item, channels in (
            ("Input", sd.check_input_settings, self.inp.currentData(), self.ch.value()),
            ("Output", sd.check_output_settings, self.out.currentData(), 2),
        ):
            try:
                self.engine._make(probe, device=None if item == -1 else item, channels=channels,
                                  samplerate=self.engine.sr, dtype="float32")
                messages.append(f"{name} supports {self.engine.sr:,} Hz.")
            except Exception as exc:
                messages.append(f"{name}: {exc}")
        self.device_result.setText("\n".join(messages))

    @classmethod
    def _device_combo(cls, devices, key, active_index):
        labels = {i: label for i, label, *_ in devices}
        saved = settings().value(f"audio/{key}_label", "", str)
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(22)
        combo.addItem("System default", -1)
        label_role = Qt.ItemDataRole.UserRole + 1
        combo.setItemData(0, "", label_role)
        for i, label, channels, _ in devices:
            combo.addItem(f"{label}  ({channels} ch)" if key == "in" else label, i)
            combo.setItemData(combo.count() - 1, label, label_role)
        if saved and saved not in labels.values():
            combo.addItem("Unavailable · using system default", -1)
            combo.setItemData(combo.count() - 1, saved, label_role)
            combo.setItemData(combo.count() - 1, saved, Qt.ItemDataRole.ToolTipRole)
            combo.setCurrentIndex(combo.count() - 1)
        elif saved:
            combo.setCurrentIndex(combo.findData(saved, label_role))
        else:
            cls._select(combo, active_index)
        return combo

    @staticmethod
    def _select(combo, value):
        for i in range(combo.count()):
            if combo.itemData(i) == (value if value is not None else -1):
                combo.setCurrentIndex(i)
                return

    def apply(self):
        e = self.engine
        e.configure(blocksize=self.bs.currentData(), in_device=self.inp.currentData(),
                    out_device=self.out.currentData(), input_channel=self.ch.value() - 1,
                    latency_comp_ms=self.lat.value())
        s = settings()
        s.setValue("audio/in", self.inp.currentData())
        s.setValue("audio/out", self.out.currentData())
        s.setValue("audio/in_label", self.inp.currentData(Qt.ItemDataRole.UserRole + 1))
        s.setValue("audio/out_label", self.out.currentData(Qt.ItemDataRole.UserRole + 1))
        s.setValue("audio/ch", self.ch.value() - 1)
        s.setValue("audio/bs", self.bs.currentData())
        s.setValue("audio/lat", self.lat.value())
        s.setValue("audio/sr", self.sr.currentData())
        s.setValue("audio/count_in_bars", self.count_in.currentIndex())
        s.setValue("ui/follow_guide", self.follow_guide.isChecked())
        s.setValue("ui/start_card", self.start_card.isChecked())
        from . import levels
        levels.set_level(self.level.currentIndex())
        glass.set_reduced_motion(self.reduce_motion.isChecked())


class ExportDialog(QDialog):
    FORMATS = (("WAV 24-bit", ".wav", 24), ("WAV 16-bit", ".wav", 16),
               ("WAV 32-bit float", ".wav", "float"), ("MP3 (compressed)", ".mp3", 24),
               ("FLAC 24-bit", ".flac", 24))
    DELIVERY_PRESETS = (
        ("Streaming (Spotify / Apple Music · -14 LUFS)", 0, True, -14.0, -1.0),
        ("Loud Rap / SoundCloud / Club (-10 LUFS)", 0, True, -10.0, -1.0),
        ("YouTube / Music Video (-14 LUFS · -1 dBTP)", 0, True, -14.0, -1.0),
        ("Pre-Master (No Mastering · 24-bit WAV)", 0, False, -14.0, -1.0),
        ("Quick Share MP3 (-11 LUFS)", 3, True, -11.0, -1.0),
    )

    def __init__(self, project, has_selection, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export audio")
        self._project = project
        self.resize(520, 440)
        f = self.form = QFormLayout(self)
        self.delivery_preset = QComboBox()
        self.delivery_preset.addItem("Custom settings", None)
        for idx, (label, *_) in enumerate(self.DELIVERY_PRESETS):
            self.delivery_preset.addItem(label, idx)
        self.delivery_preset.setToolTip("One-click studio delivery targets for streaming, club, video or pre-master")
        self.delivery_preset.currentIndexChanged.connect(self._apply_delivery_preset)
        f.addRow("Delivery preset", self.delivery_preset)
        row = QHBoxLayout()
        title = portable_basename(project.name, "Mix")
        self.path = QLineEdit(os.path.join(project.folder, "Exports", f"{title}.wav"))
        b = QPushButton("…")
        b.clicked.connect(self._browse)
        row.addWidget(self.path, 1)
        row.addWidget(b)
        f.addRow("File or pack name", row)
        self.fmt = QComboBox()
        self.fmt.addItems([name for name, _, _ in self.FORMATS])
        self.fmt.currentIndexChanged.connect(self._fmt)
        self.range = QComboBox()
        self.range.addItems(["Whole song"] + (["Selection"] if has_selection else []) + (["Loop region"] if project.loop else []))
        f.addRow("Range", self.range)
        self.mixdown = QCheckBox("Stereo mixdown")
        self.mixdown.setChecked(True)
        f.addRow("Export", self.mixdown)
        self.show_mix = QCheckBox("Performance / Show mix (no lead vocal — keeps beat, hook, doubles & ad-libs)")
        self.show_mix.setToolTip("Exports an extra '_ShowMix' track with Lead tracks muted for live shows and music videos")
        f.addRow("", self.show_mix)
        self.stems = QCheckBox("Processed stems")
        self.stems.setToolTip("Includes track FX, throws, pan, faders, automation, send buses and master fader.")
        f.addRow("", self.stems)
        self.dry_stems = QCheckBox("Dry stems")
        self.dry_stems.setToolTip("Clip timing, clip gain and fades are kept. Track FX and the mixer are bypassed.")
        f.addRow("", self.dry_stems)
        self.stem_depth = QComboBox()
        self.stem_depth.addItem("WAV 32-bit float", "float")
        self.stem_depth.addItem("WAV 24-bit PCM", 24)
        self.stem_depth.setToolTip("32-bit float preserves peaks above full scale for further mixing.")
        f.addRow("Stem format", self.stem_depth)
        f.addRow("Mix format", self.fmt)
        self.master = QCheckBox("Apply master chain (glue + loudness)")
        self.master.setChecked(True)
        f.addRow(self.master)
        self.lufs = QDoubleSpinBox(); self.lufs.setRange(-24, -6); self.lufs.setSuffix(" LUFS")
        m = next((e for e in project.master_fx if e["id"] == "mastering" and e.get("enabled", True)), None)
        self.lufs.setValue(m["params"]["target_lufs"] if m else -10.0)
        self._has_mastering = m is not None
        self.lufs.setToolTip("Requires an active Mastering insert and the master chain applied to the export.")
        f.addRow("Loudness target", self.lufs)
        self.peak = QComboBox()
        self.peak.addItem("−1 dBTP", -1.0)
        self.peak.addItem("−2 dBTP", -2.0)
        self.peak.addItem("Off", None)
        self.peak.setToolTip("Lower the mix only if needed to leave headroom. The exported file is measured after encoding.")
        f.addRow("Peak protection", self.peak)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.export_button = bb.button(QDialogButtonBox.Ok)
        self.export_button.setText("Export")
        bb.accepted.connect(self._confirm)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        for box in (self.mixdown, self.show_mix, self.master, self.stems, self.dry_stems):
            box.toggled.connect(self._update_outputs)
        self._update_outputs()

    def _apply_delivery_preset(self, _index):
        pid = self.delivery_preset.currentData()
        if pid is None:
            return
        _, fmt_i, master_on, lufs_val, ceil_val = self.DELIVERY_PRESETS[pid]
        self.fmt.setCurrentIndex(fmt_i)
        self.master.setChecked(master_on)
        self.lufs.setValue(lufs_val)
        ci = self.peak.findData(ceil_val)
        if ci >= 0:
            self.peak.setCurrentIndex(ci)
        self._update_outputs()

    def _update_outputs(self):
        mix = self.mixdown.isChecked() or self.show_mix.isChecked()
        stems = self.stems.isChecked() or self.dry_stems.isChecked()
        for widget in (self.fmt, self.master, self.peak):
            widget.setEnabled(mix)
            self.form.setRowVisible(widget, mix)
        self.lufs.setEnabled(mix and self.master.isChecked() and self._has_mastering)
        self.form.setRowVisible(self.lufs, mix)
        self.stem_depth.setEnabled(stems)
        self.form.setRowVisible(self.stem_depth, stems)
        self.export_button.setEnabled(mix or stems)

    def _fmt(self, _index):
        path = self.path.text().strip()
        if path:
            self.path.setText(self._with_extension(path))

    def _with_extension(self, path):
        base, suffix = os.path.splitext(path)
        extension = self.FORMATS[self.fmt.currentIndex()][1]
        return (base if suffix.lower() in (".wav", ".mp3", ".flac") else path) + extension

    def _browse(self):
        p, _ = QFileDialog.getSaveFileName(self, "Export to", self.path.text(),
                                           "Audio (*.wav *.mp3 *.flac)", options=QFileDialog.Option.DontConfirmOverwrite)
        if p:
            suffix = os.path.splitext(p)[1].lower()
            if suffix and suffix != self.FORMATS[self.fmt.currentIndex()][1]:
                index = next((i for i, (_, ext, _) in enumerate(self.FORMATS) if ext == suffix), None)
                if index is not None:
                    self.fmt.setCurrentIndex(index)
            self.path.setText(self._with_extension(p))

    def _confirm(self):
        if not self.export_button.isEnabled():
            return
        path = self.path.text().strip()
        if not path or path.endswith(("/", "\\")) or os.path.isdir(path):
            QMessageBox.warning(self, APP_NAME, "Choose a filename or a stem pack name.")
            return
        path = os.path.abspath(self._with_extension(path))
        self.path.setText(path)
        outputs = ([path] if self.mixdown.isChecked() else []) + ([show_mix_path(path)] if self.show_mix.isChecked() else [])
        existing = [target for target in outputs if os.path.exists(target)]
        if existing:
            pool = self._project.pool
            if any(pool.owns_path(target) for target in existing):
                QMessageBox.warning(self, APP_NAME, "This export would replace source audio used by this project. "
                                    "Choose a different filename.")
                return
        if existing and QMessageBox.question(
                self, "Replace exported audio?", "Replace the following exported audio?\n\n" + "\n".join(existing),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.accept()

    def bit_depth(self):
        return self.FORMATS[self.fmt.currentIndex()][2]


class AuditionDialog(QDialog):
    def __init__(self, project, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Export to Adobe Audition")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Creates an Audition multitrack session (.sesx) with all your tracks,\n"
                             "clip positions, fades, volumes, tempo and markers."))
        g = QGroupBox("What to send")
        gl = QVBoxLayout(g)
        self.both = QRadioButton("Processed tracks + dry originals (dry ones muted)  — recommended")
        self.proc = QRadioButton("Processed tracks only (SIB effects printed)")
        self.dry = QRadioButton("Dry clips only (edit everything in Audition)")
        self.both.setChecked(True)
        for r in (self.both, self.proc, self.dry):
            gl.addWidget(r)
        lay.addWidget(g)
        self.breaths = QCheckBox("Add a marker at every detected breath")
        lay.addWidget(self.breaths)
        row = QHBoxLayout()
        self.dir = QLineEdit(os.path.join(project.folder, "Audition"))
        b = QPushButton("…")
        b.clicked.connect(lambda: self.dir.setText(QFileDialog.getExistingDirectory(self, "Folder", self.dir.text()) or self.dir.text()))
        row.addWidget(self.dir, 1)
        row.addWidget(b)
        lay.addLayout(row)
        exe = find_audition()
        self.open_after = QCheckBox("Open in Audition when done" + ("" if exe else " (Audition not found - will use file association)"))
        self.open_after.setChecked(True)
        lay.addWidget(self.open_after)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def mode(self):
        return "both" if self.both.isChecked() else "processed" if self.proc.isChecked() else "dry"


class NewProjectDialog(QDialog):
    def __init__(self, default_dir, default_sr=44100, parent=None):
        super().__init__(parent)
        self.setWindowTitle("New project")
        self.setMinimumWidth(460)
        from ..core import templates as T
        f = QFormLayout(self)
        self.name = QLineEdit("New Song")
        f.addRow("Song name", self.name)
        self.filename_hint = QLabel()
        self.filename_hint.setTextFormat(Qt.PlainText)
        self.filename_hint.setWordWrap(True)
        self.filename_hint.setObjectName("muted")
        self.filename_hint.hide()
        self.name.textChanged.connect(self._show_filename)
        f.addRow("", self.filename_hint)
        row = QHBoxLayout()
        self.dir = QLineEdit(default_dir)
        b = QPushButton("…")
        b.clicked.connect(lambda: self.dir.setText(QFileDialog.getExistingDirectory(self, "Folder", self.dir.text()) or self.dir.text()))
        row.addWidget(self.dir, 1)
        row.addWidget(b)
        f.addRow("Projects folder", row)
        self.template = QComboBox()
        for tmpl in T.TEMPLATES:
            self.template.addItem(tmpl.name, tmpl.id)
        self.template.addItem("Custom track count", "custom")
        f.addRow("Studio template", self.template)
        self.tmpl_desc = QLabel(T.TEMPLATES[0].subtitle)
        self.tmpl_desc.setWordWrap(True)
        self.tmpl_desc.setObjectName("muted")
        f.addRow("", self.tmpl_desc)
        self.sr = QComboBox()
        for r in (44100, 48000):
            self.sr.addItem(str(r), r)
        self.sr.setCurrentText(str(default_sr))
        f.addRow("Sample rate", self.sr)
        self.tracks = QSpinBox(); self.tracks.setRange(1, 12); self.tracks.setValue(3)
        f.addRow("Vocal tracks", self.tracks)
        self.markers = QCheckBox("Add starter section markers (Intro / Hook / Verses / Outro)")
        self.markers.setChecked(True)
        f.addRow("", self.markers)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        f.addRow(bb)
        self.template.currentIndexChanged.connect(self._tmpl_changed)
        self._tmpl_changed()

    def project_name(self):
        return portable_basename(self.name.text().strip(), "New Song", 90)

    def _show_filename(self):
        name = self.project_name()
        self.filename_hint.setText(f"Will save as {name}.sibproj")
        self.filename_hint.setVisible(name != self.name.text().strip())

    def accept(self):
        if not self.dir.text().strip():
            self.dir.setFocus()
            QMessageBox.warning(self, APP_NAME, "Choose a projects folder.")
            return
        path = os.path.join(self.dir.text().strip(), self.project_name())
        if os.path.lexists(os.path.join(path, self.project_name()+".sibproj")):
            self.name.setFocus()
            self.name.selectAll()
            QMessageBox.warning(self, APP_NAME, "That project already exists. Choose a new name.")
            return
        super().accept()

    def _tmpl_changed(self):
        from ..core import templates as T
        tid = self.template.currentData()
        custom = tid == "custom"
        self.tracks.setEnabled(custom)
        if custom:
            self.tmpl_desc.setText("Create a Beat track plus your chosen number of vocal tracks.")
        else:
            tmpl = T.TEMPLATES_BY_ID.get(tid, T.TEMPLATES[0])
            self.tmpl_desc.setText(tmpl.subtitle)


class AboutDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"About {APP_NAME}")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        logo = QLabel()
        pm = QPixmap(os.path.join(theme.BOOTH, "cover.jpg"))
        if pm.isNull():
            pm = QPixmap(os.path.join(os.path.dirname(__file__), "..", "..", "assets", "brand", "logo_wide.png"))
        if not pm.isNull():
            dpr = self.devicePixelRatioF()
            pm = pm.scaledToWidth(int(340 * dpr), Qt.SmoothTransformation)
            pm.setDevicePixelRatio(dpr)
            logo.setPixmap(pm)
            logo.setAlignment(Qt.AlignCenter)
            logo.setStyleSheet("background: #050506; border-radius: 14px; padding: 6px;")
            lay.addWidget(logo)
        t = QLabel(f"<div style='text-align:center'>"
                   f"<b style='font-size:14pt'>{APP_NAME}</b><br>{APP_LONG_NAME}<br>"
                   f"<span style='color:{theme.MUTED}'>Version {__version__}</span></div>")
        t.setAlignment(Qt.AlignCenter)
        lay.addWidget(t)
        cols = [theme.THEMES["booth"][c] for c in ("RED", "BLUE")]
        cred = "<br>".join(
            f"<span style='font-size:12pt'><b style='color:{cols[i % 2]}'>{nick}</b> ({n})</span>"
            for i, (n, nick) in enumerate(CREATORS))
        c = QLabel(f"<div style='text-align:center'><span style='color:{theme.MUTED}'>CREATED BY</span><br>{cred}</div>")
        c.setAlignment(Qt.AlignCenter)
        lay.addWidget(c)
        d = QLabel(f"<i>{DEDICATION}</i><br>— Tevin")
        d.setWordWrap(True)
        d.setContentsMargins(24, 8, 24, 8)
        d.setAlignment(Qt.AlignCenter)
        d.setObjectName("muted")
        lay.addWidget(d)
        bb = QDialogButtonBox(QDialogButtonBox.Ok)
        bb.accepted.connect(self.accept)
        lay.addWidget(bb)
