"""Write and measure mixdowns for delivery."""
from __future__ import annotations

import os
import tempfile
from contextlib import contextmanager
from dataclasses import dataclass

import numpy as np

from . import analysis, dsp
from .audio_io import load_audio, portable_basename, save_audio


@contextmanager
def staged_file(path):
    """Publish one complete export without truncating a previous save on failure."""
    path = os.path.abspath(path)
    fd, temp = tempfile.mkstemp(prefix=".sib-save-", suffix=os.path.splitext(path)[1],
                                dir=os.path.dirname(path))
    os.close(fd)
    try:
        yield temp
        if not os.path.getsize(temp):
            raise ValueError("The exported file was empty.")
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def show_mix_path(path):
    base, extension = os.path.splitext(path)
    return f"{base}_ShowMix{extension}"


def check_destination(project, path, *extensions):
    """Validate a Beat Maker save before starting a render or writing a file."""
    if not str(path).lower().endswith(extensions):
        raise ValueError(f"Choose a filename ending in {extensions[0]}.")
    if project and os.path.exists(path) and project.pool.owns_path(path):
        raise ValueError("This file contains project audio. Choose a different filename.")


def write_mix(path, mix, sr, bit_depth, ceiling=None, cancel=None, report=None):
    """Encode and verify a mix next to its destination before replacing the requested file."""
    def check_cancelled():
        if cancel is not None and cancel():
            raise InterruptedError()

    mix = np.asarray(mix, dtype=np.float32)
    if not mix.size or not np.isfinite(mix).all():
        raise ValueError("The mix is empty or contains invalid audio samples.")
    path = os.path.abspath(path)
    folder = os.path.dirname(path)
    extension = os.path.splitext(path)[1].lower()
    os.makedirs(folder, exist_ok=True)
    check_cancelled()
    fd, staged = tempfile.mkstemp(prefix=".sib-export-", suffix=extension, dir=folder)
    os.close(fd)
    try:
        trim = 0.0
        if ceiling is not None:
            # A little margin keeps quantization and the meter's display rounding from flirting with the limit.
            trim = min(0.0, ceiling - analysis.true_peak_db(mix, sr) - 0.02)
        for attempt in range(3):
            check_cancelled()
            if report:
                report("Encoding mixdown…" if attempt == 0 else "Adjusting headroom after encoding…", 0.85)
            samples = mix * dsp.db_to_lin(trim) if trim else mix
            save_audio(staged, samples, sr, bit_depth)
            del samples
            check_cancelled()
            decoded, actual_rate = load_audio(staged)
            if not len(decoded) or not np.isfinite(decoded).all():
                raise ValueError("The encoded file contains no valid audio.")
            meter_peak = analysis.true_peak_db(decoded, actual_rate)
            if ceiling is None or meter_peak <= ceiling + 0.005 or attempt == 2:
                break
            del decoded
            trim -= meter_peak - ceiling + 0.08
        details = check(decoded, actual_rate, measured_peak=meter_peak)
        details.update(sample_rate=actual_rate, seconds=len(decoded) / actual_rate, gain_db=trim)
        if ceiling is not None and meter_peak > ceiling + 0.005:
            details["lines"].insert(0, ("warn", f"The encoded file exceeds the requested {ceiling:g} dBTP ceiling."))
        if ceiling is None and not (extension == ".wav" and bit_depth in (32, "float")):
            clipped = np.count_nonzero(np.abs(mix) > 1.0)
            if clipped:
                details["lines"].insert(0, ("warn", f"{clipped:,} samples exceeded full scale before encoding. Enable peak protection to preserve them."))
        check_cancelled()
        os.replace(staged, path)
        return details
    finally:
        if os.path.exists(staged):
            os.unlink(staged)


def stem_filename(name, used):
    """Allocate a portable filename unique within one stem export."""
    base = portable_basename(name)
    filename = f"{base}.wav"
    suffix = 2
    while filename.casefold() in used:
        filename = f"{base} ({suffix}).wav"
        suffix += 1
    used.add(filename.casefold())
    return filename


@dataclass(frozen=True)
class StagedStems:
    folder: str
    destination: str
    count: int

    def publish(self):
        """Keep earlier packs intact when a mix is exported again."""
        number = 1
        while True:
            name = self.destination if number == 1 else f"{self.destination} ({number})"
            if not os.path.lexists(name):
                try:
                    os.rename(self.folder, name)
                    return name
                except FileExistsError:
                    pass
            number += 1


def write_beat_stems(parent, plan, stems, mix, sr, *, processed=None):
    """Create a separate, complete Beat Maker pack on every export."""
    from .beatgen import engine, workstation

    name = portable_basename(plan.get("title"), "Beat", 64)
    destination = os.path.join(parent, name + " - Stems")
    with tempfile.TemporaryDirectory(prefix=".sib-beat-", dir=parent) as stage:
        pack = os.path.join(stage, "pack")
        written = engine.export_stems_pack(plan, stems, mix, sr, pack, processed=processed)
        workstation.stem_metadata(plan, workstation.exchange_plan(plan), written)
        return len(written), StagedStems(pack, destination, len(written)).publish()


@contextmanager
def stage_stems(path, project, start, end, *, processed, dry, bit_depth, cancel=None, report=None):
    """Write one aligned pack in a temporary sibling folder until it is ready to publish."""
    if not (processed or dry) or not 0 <= start < end:
        raise ValueError("Choose a stem type and a nonempty export range.")
    destination = os.path.splitext(os.path.abspath(path))[0] + "_stems"
    parent = os.path.dirname(destination)
    os.makedirs(parent, exist_ok=True)
    sr = project.sr
    frame_count = end - start
    modes = []
    if processed:
        modes.append(("Processed", False))
    if dry:
        modes.append(("Dry", True))
    notes = [
        f"{project.name} — SIB Studio Mixer stems", "",
        f"Sample rate: {sr} Hz · WAV {'32-bit float' if bit_depth == 'float' else '24-bit PCM'}",
        f"Tempo: {project.bpm:g} BPM · {project.time_sig}/4",
        f"Song range: samples {start}–{end} (end excluded)",
        f"Start offset: {start / sr:.6f} s · {frame_count} samples in every stem",
        "Import all files from one folder at the same position. Use the start offset to line them up with the full song.",
        "The export follows the session mute and solo states. Reference tracks are excluded.",
    ]
    if processed:
        notes.append("Processed includes track effects, throws, faders, pan, automation, send buses and the master fader. "
                     "Sum the files at unity for the mix before the master chain and export peak protection.")
    if dry:
        notes.append("Dry keeps clip timing, fades and clip gain. It bypasses track effects, faders, pan, automation and sends.")

    count = 0
    master_gain = float(dsp.db_to_lin(project.master_volume_db))
    with tempfile.TemporaryDirectory(prefix=".sib-stems-", dir=parent) as staging:
        folder = os.path.join(staging, "pack")
        os.mkdir(folder)
        for label, is_dry in modes:
            if cancel and cancel():
                raise InterruptedError()
            subdir = os.path.join(folder, label)
            os.mkdir(subdir)
            names = set()
            notes.extend(["", label])
            for name, audio in project.stems(start, end, is_dry, cancel, dry_pre_fader=True, include_empty=False):
                if report:
                    report(f"Writing {label.lower()} stem · {name}", 0.2)
                if not is_dry and master_gain != 1.0:
                    audio *= master_gain
                if not np.isfinite(audio).all():
                    raise ValueError(f"{name} contains invalid audio samples.")
                if bit_depth == 24 and (np.max(audio) > 1.0 or np.min(audio) < -1.0):
                    raise ValueError(f"{name} exceeds 24-bit PCM headroom. Choose 32-bit float stems or lower the level.")
                filename = stem_filename(name, names)
                save_audio(os.path.join(subdir, filename), audio, sr, bit_depth)
                count += 1
                notes.append(f"  {filename}")
        if not count:
            raise ValueError("There are no audible tracks to export as stems.")
        if cancel and cancel():
            raise InterruptedError()
        with open(os.path.join(folder, "Stem notes.txt"), "w", encoding="utf-8") as file:
            file.write("\n".join(notes) + "\n")
        yield StagedStems(folder, destination, count)


def check(mix, sr, measured_peak=None):
    """Measure loudness, peaks, silence at the edges and stereo compatibility."""
    mix = np.asarray(mix, np.float32)
    if mix.ndim == 1:
        mix = mix[:, None]
    lufs = analysis.integrated_lufs(mix, sr)
    tp = analysis.true_peak_db(mix, sr) if measured_peak is None else measured_peak
    lines = []
    if tp <= -90:
        return dict(lufs=lufs, true_peak=tp, lines=[("warn", "The mixdown contains no appreciable signal.")], platforms=[])
    if tp > -1.0:
        lines.append(("warn", "True peak is above −1 dBTP. Leave more headroom if this mix will be encoded again."))
    # https://support.spotify.com/artists/article/loudness-normalization/
    reference = "Default normalization targets −14 LUFS. Playback gain depends on settings and headroom."
    plats = [("Spotify", reference)]
    # silence at the ends
    mono = np.abs(mix).max(axis=1)
    nz = np.flatnonzero(mono > 10 ** (-60 / 20))
    if len(nz):
        lead_s, tail_s = nz[0] / sr, (len(mono) - nz[-1] - 1) / sr
        if lead_s > 1.5:
            lines.append(("tip", f"{lead_s:.1f} s of silence before the song starts; trim it so it starts right away."))
        if tail_s > 4.0:
            lines.append(("tip", f"{tail_s:.1f} s of silence at the end."))
    # mono compatibility (phones, club systems, Bluetooth speakers)
    if mix.shape[1] == 2:
        l, r = mix[:, 0].astype(np.float64), mix[:, 1].astype(np.float64)
        den = np.sqrt(np.sum(l * l) * np.sum(r * r)) + 1e-12
        corr = float(np.sum(l * r) / den)
        if corr < 0.2:
            lines.append(("warn", f"Stereo correlation {corr:+.2f}: parts may vanish on a phone speaker (mono). "
                                  "Check wide effects and doubles panned with phase tricks."))
    dc = float(np.abs(mix.mean(axis=0)).max())
    if dc > 0.01:
        lines.append(("tip", "DC offset in the mix; add Channel Tools > DC removal on the master."))
    return dict(lufs=lufs, true_peak=tp, lines=lines, platforms=plats)


def format_report(rep):
    icon = {"ok": "✓", "tip": "•", "warn": "⚠"}
    out = [f"{icon[lvl]} {txt}" for lvl, txt in rep["lines"]]
    if rep["platforms"]:
        if out:
            out.append("")
        out += [f"{name} reference · {txt}" for name, txt in rep["platforms"]]
    return "\n".join(out)
