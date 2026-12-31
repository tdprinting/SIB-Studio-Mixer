"""Leave audible gaps in the bass and the middle of a full backing track.

The drummer and bass player share one score (including MIDI). After the
performance, ease crowded low mids and the occasional steel-string strum
that hits hard on top of a backbeat.
"""
from __future__ import annotations

from bisect import bisect_left
import re

import numpy as np
from scipy import signal

from . import drums, flow, production_mix, sub_bass


_HELD = re.compile(
    r"\b(?:long|held|sustained|sustaining|continuous|legato|ringing|pedal|unbroken)"
    r"(?:[ -]\w+){0,3}[ -](?:808s?|sub|bass)\b|"
    r"\b(?:808s?|sub|bass)(?:[ -]\w+){0,2}[ -](?:hold|held|ring|long|sustain|sustains)\b", re.I)


def enabled(plan):
    return ((plan.get("design") or {}).get("studio_pocket") == 1
            and plan.get("density") != "original"
            and not (plan.get("reference") or plan.get("sketch") or plan.get("instrument_clip"))
            and plan["sounds"].get("drums") != "kit:ref")


def releases(plan, notes, hits, chart):
    """Lift the automatic sub in time for a backbeat or a pickup.

    The anchors alternate by phrase, not per note. Operate after the slide
    writer so a bent note AND its landing always survive as a pair.
    """
    # The saved rhythm owns the gate lengths. Swapping just the bass
    # sound (or rerolling another part) must not change the written line.
    if (not enabled(plan) or not notes or not plan.get("rhythm")
            or not sub_bass._auto_sub(plan)
            or plan["design"].get("slide_request") == 1
            or sub_bass.glide_amount(plan.get("idea")) is not None
            or sub_bass.pickup_request(plan.get("idea")) is not None
            or _HELD.search(plan.get("idea") or "")):
        return
    anchors = {}
    kicks = set()
    for start, sound, vel in hits:
        idx = int(start//16)
        if sound == "kick":
            kicks.add(idx)
        if sound in ("clap", "snare", "rim", "snap") and (vel >= 65 or (
                plan["rhythm"].get("backbeat_anchor") == 1 and abs(start % 16 - 8) < .16)):
            anchors.setdefault(idx, []).append(start)
    swing = drums.swing_for(plan)
    feel = flow.mode(plan)
    # Leave space before the backbeat for a harder pocket. The late
    # player is more inclined to lean past it and breathe afterwards.
    mode = (plan.get("arrangement_seed", plan["seed"]) ^ 0x4BF1) % 3
    weight = {"float": .76, "push": .61, "late": .71, "swing": .67}.get(feel, .71)
    weight += (.04, -.035, 0.)[mode]
    step_seconds = 15. / plan["bpm"]
    for j, (t, d, pitch, v, bend) in enumerate(notes):
        idx = int(t//16)
        if (idx not in kicks or d < 5.75 or bend is not None
                or (j or plan.get("length") in ("loop", "loop8")) and notes[j-1][-1] is not None
                or idx >= len(chart)):
            continue
        bar, _, parts = chart[idx]
        if bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B") or "drums" not in parts:
            continue
        downbeat = t % 16 < .1
        # A long second-bar answer distinguishes the floating groove
        # from the same attacks played with the shorter driving feel.
        if downbeat and feel == "float" and bar.i % 4 == 1 and d >= 12 and bar.role != "Verse":
            continue
        if downbeat and ((bar.role == "Hook" and not bar.i)
                         or (bar.i + 2*bar.visit + mode) % 4 == 0):
            continue
        if downbeat and (plan.get("rap") or {}).get("color") == "bass_first":
            continue
        stop = t + min(10., max(4., weight*d))
        # Use a nearby hand accent when possible. Otherwise lift on the
        # nearest eighth. Keep the sub's release clear of the next attack.
        hand = min((s for s in anchors.get(idx, ()) if t+4 <= s < t+d-1),
                   key=lambda s: abs(s-stop), default=None)
        if hand is not None and abs(hand-stop) <= 1.8 and (feel != "late" or mode == 1):
            stop = hand
        else:
            stop = 2*round(stop/2)
        gate = drums.apply_swing(stop, swing)-drums.apply_swing(t, swing)-.032/step_seconds
        gate = min(d, max(3.5, min(gate, .88*d)))
        notes[j] = t, round(gate, 4), pitch, v, bend


_KEYS = frozenset(("grand", "c5grand", "piano", "felt", "fmkeys", "stage73", "pianet",
                   "cp80", "wurli", "tapekeys", "epiano", "organ", "drawbar", "clavi"))
_PLUCKS = frozenset(("clean", "jazzgtr", "bridgegtr", "steelgtr", "guitar", "nylon",
                     "vibes", "harp", "handpan", "chimes", "glass", "kalimba", "marimba"))


def bed_bars(score):
    """Only a shared kick and bass bar affects the center of the harmony."""
    bars = {int(s//16) for s, voice, _ in score.get("drums", ()) if voice == "kick"}
    bars.intersection_update(int(n[0]//16) for n in score.get("bass", ()))
    return bars


def _curves(plan, score, part, steps):
    """Small control-rate envelopes, indexed in swung sixteenths."""
    swing = drums.swing_for(plan)
    onsets = np.array([drums.apply_swing(t, swing) for t, *_ in score[part]], dtype=float)
    onsets.sort()
    # Attacks stay open, then the player lifts a little in sustained gaps.
    prev = np.searchsorted(onsets, steps, side="right")
    edges = np.r_[-100., onsets, np.inf]
    after = np.clip((steps-edges[prev]-1.55)/2.25, 0., 1.)
    before = np.clip((edges[prev+1]-steps)/.45, 0., 1.)
    # No new pumping when there is no drummer or bass player under the
    # keys. Ramp near section boundaries, not on each individual kick.
    bed = np.zeros(1+int(steps[-1]//16), np.float32)
    for b in bed_bars(score):
        if 0 <= b < len(bed):
            bed[b] = 1.
    indices = (steps//16).astype(int)
    active = bed[indices]
    phase = steps % 16
    active *= np.where(np.r_[0., bed][indices], 1., np.minimum(1., phase/1.75))
    active *= np.where(np.r_[bed[1:], 0.][indices], 1., np.minimum(1., (16.-phase)/1.75))
    return active, after*before


def _tone(audio, sr, plan, part):
    """Seat bright foreground attacks after level matching, before user faders."""
    if (part == "bass" and plan.get("songbook") and plan["style"] == "country"
            and plan["sounds"][part] == "live:upright" and part not in plan.get("edited_parts", ())):
        audio *= .82
    if (plan.get("songbook") and part == "chords" and plan["design"].get("theme_accompaniment")
            and part not in plan.get("edited_parts", ())):
        # Leave room for the printed line even when the accompaniment is
        # playing an exposed sustained chord. Country strums peak higher.
        sound = plan["sounds"][part]
        db = -2.9 if sound in ("live:steelgtr", "live:strings", "live:cello") else -1.85
        audio *= 10**(db/20)
    shaped = (plan.get("design") or {}).get("phrase_development") == 1 and enabled(plan)
    fitted = (plan.get("vocal_fit") or {}).get("performance") == 1
    if (not (shaped or fitted) or part not in ("chords", "melody", "counter", "bass")
            or part in plan.get("edited_parts", ()) or not len(audio)):
        return
    source = plan["sounds"].get(part)
    if part == "bass":
        if source != "live:pickbass":
            return
        # A plectrum can stick out over a quiet verse even when the low
        # fundamental meters like a fingered note. Keep the pick audible.
        gain, shelf, hz = -1.65, -2.1, 1150.
    elif source == "live:chimes":
        gain, shelf, hz = (-2.9 if part == "melody" else -1.6), -3., 2250.
        if part == "counter" and production_mix.player_margin(plan, part) is not None:
            # A brief bell answer can outshine the lead even with lower
            # 200 ms energy. Leave the mallet intact and soften its ring.
            gain, shelf, hz = -4.1, -6., 1650.
    elif source == "live:bridgegtr":
        gain, shelf, hz = (-1.45 if part == "melody" else -.65), -2.6, 1650.
    elif source == "live:trumpet" and part == "counter":
        gain, shelf, hz = -1.8, -1.4, 2400.
    else:
        return
    # One gentle high shelf. Process both channels with identical
    # coefficients and carry filter state between bounded mobile blocks.
    pole = np.exp(-2*np.pi*hz/sr)
    high = 10**(shelf/20)
    b = np.array([1-pole+high*pole, -high*pole], np.float32) * np.float32(10**(gain/20))
    a = np.array([1., -pole], np.float32)
    state = np.zeros((1, audio.shape[1]), np.float32)
    for start in range(0, len(audio), 131072):
        chunk = audio[start:start+131072]
        chunk[:], state = signal.lfilter(b, a, chunk, axis=0, zi=state)


def balance_strums(plan):
    """Only the automatic country accompanist in new Songbook arrangements."""
    return bool(plan.get("songbook") and plan.get("style") == "country"
                and (plan.get("design") or {}).get("theme_accompaniment") == 1
                and plan["sounds"].get("chords") == "live:steelgtr"
                and (plan.get("guitar") or {}).get("mode", "auto") == "auto"
                and "chords" not in plan.get("edited_parts", ()))


def _ease_strums(audio, sr, plan, score):
    """Soften a brush of several strings with the snare. Leave picked notes alone."""
    if not score.get("drums") or not score.get("chords") or not len(audio):
        return
    swing = drums.swing_for(plan)
    seconds = 15. / plan["bpm"]
    strings = sorted((drums.apply_swing(t, swing) * seconds, pitch)
                     for t, _, pitch, v, *_ in score["chords"] if v >= 40)
    beats = sorted(drums.apply_swing(t, swing) * seconds for t, voice, v in score["drums"]
                   if voice in ("snare", "rim", "clap") and v >= 68)
    # String separation is a physical stroke time, independent of BPM.
    # Use the very same swung onsets as the renderer, even in excerpts.
    envelope = None
    last = -1.
    for beat in beats:
        i = bisect_left(strings, (beat - .032,))
        if i + 1 >= len(strings) or strings[i][0] > beat + .028:
            continue
        start, pitch = strings[i]
        if start - last < .16:
            continue
        j = i + 1
        while j < len(strings) and strings[j][1] == pitch:
            j += 1
        if j == len(strings) or strings[j][0] > start + .052:
            continue
        last = start
        if envelope is None:
            envelope = np.interp(np.arange(round(.18*sr))/sr,
                                 [0., .018, .073, .12, .18],
                                 [1., .69, .69, .88, 1.]).astype(np.float32)
        first = round((start - .018)*sr)
        a, b = max(0, first), min(len(audio), first + len(envelope))
        if b > a:
            gain = envelope[a-first:b-first]
            audio[a:b] *= gain[:, None] if audio.ndim == 2 else gain


def shape(audio, sr, plan, part, score):
    """Ride the mid channel only where keyboard or string body masks the rhythm.

    Measure each bus independently, so solo and stem renders share the
    full mix's moves. Process with bounded scratch space on mobile.
    """
    _tone(audio, sr, plan, part)
    if part == "chords" and balance_strums(plan):
        _ease_strums(audio, sr, plan, score)
    if (part not in ("chords", "melody") or not enabled(plan) or not production_mix.active(plan)
            or part in plan.get("edited_parts", ()) or not len(audio)
            or not score.get(part) or not score.get("bass") or not score.get("drums")):
        return
    source = plan["sounds"][part].partition(":")[-1]
    if source not in _KEYS | _PLUCKS:
        return
    keys = source in _KEYS
    lead = part == "melody"
    step = sr*15./plan["bpm"]
    block = max(1, round(sr*.01))
    clock = np.arange(0, len(audio)+block, block)
    active, decay = _curves(plan, score, part, clock/step)
    if not active.any():
        return
    # A sparse, bright part barely engages the bell. Dark keys rich in
    # 210–480 Hz need more space at the centre than on the sides.
    freq = 325. if keys else 285.
    b, a = (coef.astype(np.float32) for coef in signal.iirpeak(freq, 1.0, fs=sr))
    state = np.zeros(2, np.float32)
    release = (1.45 if lead else 3.4) * (1. if keys else .65)
    if plan["style"] in ("rnb", "pop", "westcoast", "boombap"):
        release *= .68
    if plan.get("density") == "full":
        release *= .76
    if plan.get("chord_rhythm") == "sustain" and not lead:
        release *= .70
    maximum = (2.45 if lead else 4.1) * (1. if keys else .78)
    last = previous = 0.
    # Local RMS ratios are smoothed across chunks, never tied to the
    # global peak. Silence and a single low note don't bias the song.
    for start in range(0, len(audio), block*160):
        frames = audio[start:start+block*160]
        mid = (frames[:, 0]+frames[:, 1])*.5
        band, state = signal.lfilter(b, a, mid, zi=state)
        idx = np.arange(0, len(mid), block)
        total = np.add.reduceat(mid*mid, idx)
        body = np.add.reduceat(band*band, idx)
        pressure = np.clip((body/(total+1.e-7)-.13)*1.85, 0., 1.)
        pressure, carry = signal.lfilter([.09], [1., -.91], pressure, zi=[last])
        last = carry[0]
        pressure = np.r_[previous, pressure]
        previous = pressure[-1]
        i = start//block
        amount = active[i:i+len(pressure)]
        tail = decay[i:i+len(pressure)]
        trim = 1.-10**(-maximum*pressure*amount*(.62+.38*tail)/20)
        gain = 10**(-release*amount*tail/20)
        idx = np.arange(len(pressure))*block
        t = np.arange(len(mid))
        cut = band*np.interp(t, idx, trim).astype(np.float32)
        frames -= cut[:, None]
        frames *= np.interp(t, idx, gain).astype(np.float32)[:, None]
