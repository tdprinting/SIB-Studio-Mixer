"""Opt-in transport for a kit extracted from a musician's own recording.

Plans normally contain analysis only. The portable form holds at most
four short mono one-shots, at their original sample rate. Reopening and
saving on a phone never replaces the original audio with a preview.
"""
from __future__ import annotations

import base64
import binascii

import numpy as np

from . import reference


_LIMITS = {"kick": .45, "snare": .35, "hat": .12, "808": 1.5}
_RATES = (8000, 11025, 12000, 16000, 22050, 24000, 32000, 44100, 48000, 88200, 96000)
_BAD = "This beat's drum samples are incomplete. Save the beat again with the original kit."


def _check_hit(name, data, rate):
    if (name not in _LIMITS or data.ndim != 1 or not 0 < len(data) <= round(rate*_LIMITS[name])
            or not np.isfinite(data).all() or np.max(np.abs(data)) > 2):
        raise ValueError(_BAD)


def attach(plan, samples, rate):
    """Return an export copy. Never implicitly carry the underlying recording."""
    if rate not in _RATES or not samples or plan["sounds"]["drums"] != "kit:ref":
        raise ValueError("Select the extracted kit before saving its sounds.")
    hits = {}
    for name, raw in samples.items():
        if name == "808_midi":
            continue
        data = np.asarray(raw, dtype="<f4")
        _check_hit(name, data, rate)
        hits[name] = base64.b64encode(data.tobytes()).decode("ascii")
    identity = reference.kit_id(samples, int(rate))
    expected = (plan.get("kit_source") or plan.get("reference") or {}).get("kit_id")
    if expected and identity != expected:
        raise ValueError("The selected recording does not match this beat's drum kit.")
    kit = dict(version=1, rate=int(rate), hits=hits, kit_id=identity)
    if "808_midi" in samples:
        kit["808_midi"] = int(samples["808_midi"])
    result = dict(plan, embedded_kit=kit, kit_source={"kit_id": identity})
    unpack(result)
    return result


def unpack(plan, rate=None):
    """Check the original one-shots, then convert only the local playback copy."""
    kit = plan.get("embedded_kit")
    if kit is None:
        return None
    if not isinstance(kit, dict) or kit.get("version") != 1 or kit.get("rate") not in _RATES:
        raise ValueError(_BAD)
    sr, hits = int(kit["rate"]), kit.get("hits")
    if not isinstance(hits, dict) or not hits or not hits.keys() <= _LIMITS.keys():
        raise ValueError(_BAD)
    samples = {}
    for name, encoded in hits.items():
        if not isinstance(encoded, str) or len(encoded) > 4*((4*round(sr*_LIMITS[name])+2)//3):
            raise ValueError(_BAD)
        try:
            hit = np.frombuffer(base64.b64decode(encoded, validate=True), dtype="<f4")
        except (ValueError, binascii.Error):
            raise ValueError(_BAD) from None
        _check_hit(name, hit, sr)
        samples[name] = hit
    if "808_midi" in kit:
        pitch = kit["808_midi"]
        if "808" not in hits or type(pitch) is not int or not 0 <= pitch <= 127:
            raise ValueError(_BAD)
        samples["808_midi"] = pitch
    expected = (plan.get("kit_source") or plan.get("reference") or {}).get("kit_id")
    if not kit.get("kit_id") or (expected and expected != kit["kit_id"]) or reference.kit_id(samples, sr) != kit["kit_id"]:
        raise ValueError(_BAD)
    if rate is not None and rate != sr:
        from .sounds import _resample
        for name in hits:
            samples[name] = _resample(samples[name], sr, int(rate))
    return samples


def playback(plan, rate, supplied=None):
    if plan["sounds"].get("drums") == "kit:ref" and plan.get("embedded_kit") is not None:
        return unpack(plan, rate)
    return supplied
