"""Render an isolated A/B at the input and output of one effect slot."""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import analysis, dsp
from .audio_io import to_stereo
from .automation import InsertEnvelope, blend_insert
from .effects import METERED_INSERTS, REGISTRY, detector_source, process_chain
from .eq import solo_band, spectrum


REMOVAL_INSERTS = frozenset(("noise_reduction", "adaptive_noise", "deesser", "declick", "dereverb"))


def choose_span(project, track, selection, playhead):
    """Use the selected range, or an excerpt near the playhead and inside the source."""
    if track is not None:
        clips = [c for c in track.clips if not c.muted and c.length > 0]
        if not clips:
            return None
        low, high = max(0, min(c.start for c in clips)), track.end
    else:
        low, high = 0, project.length
    if low >= high:
        return None
    limit = 12 * project.sr
    if selection:
        a, b = max(low, selection[0]), min(high, selection[1])
        b = min(b, a + limit)
        return (a, b) if b > a and (track is None or any(c.start < b and a < c.end for c in clips)) else None
    a = min(max(low, playhead), max(low, high - min(project.sr * 2, high - low)))
    if track is not None and not any(c.start <= a < c.end for c in clips):
        a = max(0, min(clips, key=lambda c: min(abs(a - c.start), abs(a - c.end))).start)
    return a, min(high, a + 8 * project.sr)


@dataclass(frozen=True)
class InsertPreview:
    buffers: tuple[np.ndarray, ...]
    peak_reduction: float | None = None


@dataclass(frozen=True)
class InsertInput:
    audio: np.ndarray
    first: int
    head: int
    context: dict


@dataclass(frozen=True)
class EQPreview:
    buffers: tuple[np.ndarray, np.ndarray]
    spectra: tuple[np.ndarray, np.ndarray, np.ndarray]


def render_insert_input(project, target, track, chain, index, span, cancel=None):
    """Render up to the chosen slot, including the preroll for its processing."""
    sr = project.sr
    start, end = span
    first = max(0, start - 2 * sr)
    if track is not None:
        _, source = project.render_track_dry(track, first, end)
    elif target == "master":
        source = project.mixdown(first, end, master=False, cancel=cancel)
    else:
        source = project.render_send_input(target[5:], first, end, cancel=cancel)
    if len(source) != end - first:
        raise ValueError("There is no audio feeding this insert in the selected range.")
    head = start - first
    active = chain[:index]
    context = project.effect_context([*active, {**chain[index], "enabled": True}], first, end,
                                     exclude_track=track.id if track is not None else None, cancel=cancel)
    before = to_stereo(process_chain(source, sr, active, context, cancel=cancel, start=first))
    if not np.any(np.abs(before[head:]) > 1e-8):
        raise ValueError("Choose a range where audio reaches this insert.")
    return InsertInput(before, first, head, context)


def render_eq_preview(source, sr, inst, bands, trim, solo=None, cancel=None):
    """Compare the actual EQ input and output at their original relative levels."""
    draft = {**inst, "enabled": True, "params": {**inst["params"], "bands": bands, "output_db": trim}}
    if solo is not None:
        draft.pop("automation", None)
        draft["params"].update(bands=[solo_band(bands[solo])], output_db=0.0)
    processed = process_chain(source.audio, sr, [draft], source.context, cancel=cancel, start=source.first)
    dry, wet = source.audio[source.head:], to_stereo(processed)[source.head:]
    hz, input_db = spectrum(dry, sr)
    _, output_db = spectrum(wet, sr)
    fade = min(round(sr * .004), len(dry) // 4)
    peak = max(float(np.max(np.abs(a))) for a in (dry, wet))
    scale = min(1.0, float(dsp.db_to_lin(-1.0)) / max(peak, 1e-8))
    pair = tuple(dsp.apply_fade(a, fade, fade, "linear") * scale for a in (dry, wet))
    return EQPreview(pair, (hz, input_db, output_db))


def render_preview(project, target, track, chain, index, span, cancel=None):
    sr = project.sr
    source = render_insert_input(project, target, track, chain, index, span, cancel)
    before, first, head, ctx = source.audio, source.first, source.head, source.context
    chosen = {**chain[index], "enabled": True}
    effect_id = chosen["id"]
    effect = REGISTRY[effect_id]
    if cancel and cancel():
        raise InterruptedError()
    params = {**effect.defaults(), **chosen.get("params", {})}
    reduction = None
    removed = None
    if effect_id in METERED_INSERTS:
        if effect_id == "deesser":
            params["listen"] = False
        after, envelope = effect.fn(before, sr, params, ctx, return_gr=True)
        reduction = max(0.0, -float(envelope[head // dsp.CTRL_BLOCK:].min(initial=0.0)))
        mix = InsertEnvelope.compile(chosen.get("automation"), sr)
        if mix is not None:
            after = blend_insert(before, to_stereo(after), mix.gain(first, len(before)))
    elif effect_id == "dereverb":
        # Audition the spectral reduction separately from the post-effect level trim.
        untrimmed = effect.fn(before, sr, {**params, "output_db": 0}, {**ctx, "cancel": cancel})
        removed = before - untrimmed
        after = untrimmed * np.float32(dsp.db_to_lin(params["output_db"])) if params["output_db"] else untrimmed
        mix = InsertEnvelope.compile(chosen.get("automation"), sr)
        if mix is not None:
            gain = mix.gain(first, len(before))
            after = blend_insert(before, after, gain)
            removed *= gain
    else:
        after = process_chain(before.copy(), sr, [chosen], ctx, cancel=cancel, start=first)
    before, after = before[head:], to_stereo(after)[head:]
    fade = min(round(sr * 0.004), len(before) // 4)
    pair = [dsp.apply_fade(audio, fade, fade, "linear") if fade else audio for audio in (before, after)]
    buffers = analysis.match_preview_levels(pair, sr)
    if effect_id in REMOVAL_INSERTS or effect.needs_sidechain:
        if effect.needs_sidechain:
            detector = ctx["detector_sources"].get(detector_source(chosen))
            extra = dsp.apply_fade(detector[head:], fade, fade, "linear") if detector is not None else np.zeros_like(before)
        elif removed is not None:
            extra = dsp.apply_fade(removed[head:], fade, fade, "linear") if fade else removed[head:]
        else:
            extra = pair[0] - pair[1]
        peak = float(np.max(np.abs(extra)))
        limit = float(dsp.db_to_lin(-1.0))
        if peak > limit:
            extra *= limit / peak
        buffers += (extra,)
    return InsertPreview(buffers, reduction)
