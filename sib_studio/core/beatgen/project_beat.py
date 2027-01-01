"""Keep the original editable score alongside a rendered SIB backing.

A project is also a mixing and recording document. Reading it must never
require the sample library, decode a private take or render the arrangement.
"""
from __future__ import annotations

import json

MAX_BYTES = 524288
_LANES = ("drums", "bass", "chords", "melody", "counter")
_EVENTS = ("melody", "chords", "bass", "bass_verse", "counter", "drum_events", "drum_events_verse")


def _portable(data):
    if not isinstance(data, dict):
        return False
    sounds = data.get("sounds")
    return (isinstance(sounds, dict) and all(isinstance(sounds.get(k), str) for k in _LANES)
            and sounds["drums"] != "kit:ref"
            and not any(data.get(k) for k in ("reference", "kit_source", "embedded_kit", "instrument_clip",
                                              "_audition", "_fallbacks", "_skip_directions")))


def stored(data):
    """An optional, bounded JSON score. A bad extra must not hide a valid mix."""
    if not _portable(data):
        return None
    try:
        encoded = json.dumps(data, separators=(",", ":"), allow_nan=False, ensure_ascii=False)
        if len(encoded) <= MAX_BYTES and len(encoded.encode("utf-8")) <= MAX_BYTES:
            return json.loads(encoded)
    except (ValueError, TypeError, OverflowError, RecursionError):
        pass
    return None


def capture(plan):
    """Never silently embed an imported clip or sampled kit in a .sibproj."""
    if not _portable(plan):
        return None
    from . import engine
    try:
        return stored(engine.serializable_plan(plan))
    except (ValueError, TypeError, OverflowError, RecursionError):
        return None


def check(plan):
    """The editor and phone share the same limits on an imported score."""
    from . import engine
    if not (isinstance(plan, dict) and 40 <= plan["bpm"] <= 220 and 1 <= plan["loop_bars"] <= 16
            and all(k in plan["sounds"] for k in engine.PARTS)):
        raise ValueError("Open a SIB beat plan with a tempo between 40 and 220 BPM.")
    for k in _EVENTS:
        if len(plan.get(k) or ()) > 8192:
            raise ValueError("This beat has too many notes to open on a phone.")
    if len(plan.get("custom_sections") or ()) > 80:
        raise ValueError("Too many sections for this device.")
    sections = engine.sections(plan)
    if not sections or any(n < 1 or n > 128 for _, n, *_ in sections) or sum(s[1] for s in sections) > 256:
        raise ValueError("Choose a song up to 256 bars.")
    for sound in plan["sounds"].values():
        if not isinstance(sound, str):
            raise ValueError("Missing sound selection.")
    return plan


def read_plan(data):
    """Always validate an imported beat before opening it in the editor."""
    if not isinstance(data, dict):
        raise ValueError("Choose an editable SIB beat (.sibbeat.json).")
    from . import engine
    try:
        return check(engine.deserialize_plan(data))
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("This beat plan is incomplete. Open an editable SIB beat (.sibbeat.json).") from exc


def restore(project):
    """Make a detached working score. Editing it does not change the timeline."""
    data = stored(getattr(project, "beat_plan", None))
    if data is None:
        raise ValueError("No editable score was saved in this project. Use Open to choose a .sibbeat.json file.")
    return read_plan(data)
