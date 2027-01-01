"""Musical cohesion pass: motivic unity, kick-pocket lock, cadential arc & register clarity.

Every transform is gated by `design["musical_cohesion"] == 1` so legacy
`.sibbeat.json` files stay bit-identical when reopened or re-rendered.
"""
from __future__ import annotations

import random

from . import theory as T

_LOW_HIGH = (62, 81)


def active(plan: dict) -> bool:
    """True when this plan opts into the 1.33 musical cohesion layer."""
    if not isinstance(plan, dict):
        return False
    design = plan.get("design") or {}
    if design.get("musical_cohesion") != 1:
        return False
    if plan.get("density") == "original" or plan.get("direction") == "switch":
        return False
    if plan.get("reference") or plan.get("sketch") or plan.get("songbook") or plan.get("instrument_clip"):
        return False
    return True


def _chord_pcs_by_bar(chords: list[tuple], bars: int) -> list[set[int]]:
    pcs = [set() for _ in range(bars)]
    for t, _, m, _ in chords or ():
        b = int(t // 16)
        if 0 <= b < bars:
            pcs[b].add(m % 12)
    return pcs


def _nearest_in_set(target: int, allowed: set[int], low: int = 58, high: int = 84) -> int:
    if not allowed:
        return max(low, min(high, target))
    candidates = [p for p in range(low, high + 1) if p % 12 in allowed]
    if not candidates:
        candidates = [p for p in range(48, 96) if p % 12 in allowed]
    return min(candidates, key=lambda p: (abs(p - target), p))


def _fold_into_range(pitch: int, low: int, high: int) -> int:
    while pitch < low:
        pitch += 12
    while pitch > high:
        pitch -= 12
    return pitch


def _smooth_bar(notes: list[tuple], low: int = _LOW_HIGH[0], high: int = _LOW_HIGH[1],
                chord_pcs: set[int] | None = None) -> list[tuple]:
    """Fold jarring >7-semitone leaps into range and break 3+ consecutive identical pitches."""
    if not notes:
        return []
    out: list[tuple] = []
    for t, d, m, v in sorted(notes, key=lambda x: x[0]):
        p = _fold_into_range(int(m), low, high)
        if out:
            prev = out[-1][2]
            if abs(p - prev) > 7:
                for shift in (-12, 12):
                    cand = p + shift
                    if low - 2 <= cand <= high + 2 and abs(cand - prev) < abs(p - prev):
                        p = cand
        if len(out) >= 2 and out[-1][2] == p and out[-2][2] == p and chord_pcs:
            alt = [c for c in range(max(low, p - 5), min(high, p + 5) + 1)
                   if c % 12 in chord_pcs and c != p]
            if alt:
                p = min(alt, key=lambda c: abs(c - p))
        out.append((t, d, p, v))
    return out


def _align_to_kick(notes: list[tuple], kicks: list[int], min_gap: float = 1.0) -> list[tuple]:
    """Lock at most one non-downbeat structural accent per call bar to the kick pocket."""
    if not notes or not kicks:
        return notes
    sync_kicks = [int(k) % 16 for k in kicks if 1 <= int(k) % 16 <= 13]
    if not sync_kicks:
        return notes
    out = list(notes)
    # Find the closest non-downbeat melody onset within 1 sixteenth of a syncopated kick.
    best: tuple[float, int, int] | None = None
    for idx, (t, d, m, v) in enumerate(out):
        local = t % 16
        if local < 0.5 or local > 14.0:
            continue
        for k in sync_kicks:
            dist = abs(local - k)
            if 0.05 < dist <= 1.05:
                # Avoid colliding with neighboring melody notes.
                prev_t = (out[idx - 1][0] % 16) if idx > 0 else -10.0
                next_t = (out[idx + 1][0] % 16) if idx + 1 < len(out) else 30.0
                if (k - prev_t) >= min_gap and (next_t - k) >= min_gap:
                    cand = (dist, idx, k)
                    if best is None or cand < best:
                        best = cand
    if best is None:
        return out
    _, idx, k = best
    t, d, m, v = out[idx]
    bar0 = int(t // 16) * 16
    new_t = round(bar0 + k, 3)
    # Adjust previous note's gate if it would now overlap the snapped attack.
    if idx > 0:
        pt, pd, pm, pv = out[idx - 1]
        if pt + pd > new_t - 0.1:
            out[idx - 1] = (pt, max(0.25, round(new_t - pt - 0.1, 3)), pm, pv)
    out[idx] = (new_t, d, m, min(127, v + 3))
    return out


def _project_contour(template_bar: list[tuple], bar_idx: int, target_pcs: set[int],
                     scale_pcs: set[int], prev_pitch: int | None,
                     *, pitch_lift: int = 0, low: int = _LOW_HIGH[0], high: int = _LOW_HIGH[1]) -> list[tuple]:
    """Reuse a template bar's rhythmic DNA and contour shape over a new bar's chord."""
    if not template_bar:
        return []
    base_pitch = template_bar[0][2]
    contour = [n[2] - base_pitch for n in template_bar]
    out: list[tuple] = []
    last = prev_pitch
    for idx, ((t, d, _, v), rel) in enumerate(zip(template_bar, contour)):
        local_t = t % 16
        # Keep strong beats and final landing strictly on chord tones; weak passing notes can use scale.
        on_strong = (idx == 0 or idx == len(template_bar) - 1 or round(local_t) % 4 == 0)
        pool = target_pcs if (on_strong and target_pcs) else (scale_pcs or target_pcs)
        anchor = (base_pitch + pitch_lift) + rel
        if idx == 0 and last is not None and abs(anchor - last) > 7:
            anchor = _fold_into_range(anchor, last - 5, last + 5)
        pitch = _nearest_in_set(anchor, pool, low=low, high=high)
        if last is not None and idx > 0 and abs(pitch - last) > 7:
            pitch = _nearest_in_set(last + max(-5, min(5, rel)), pool, low=low, high=high)
        out.append((bar_idx * 16 + local_t, d, pitch, v))
        last = pitch
    return out


def _sanitize_bar(notes: list[tuple], bar_idx: int, chord_pcs: set[int] | None,
                  low: int = _LOW_HIGH[0], high: int = _LOW_HIGH[1]) -> list[tuple]:
    """Guarantee strict non-overlap, bar-boundary clipping, and beat-chord agreement."""
    if not notes:
        return []
    bar0 = bar_idx * 16
    bar_end = bar0 + 16.0
    ordered = sorted(notes, key=lambda x: x[0])
    out: list[tuple] = []
    for idx, (t, d, m, v) in enumerate(ordered):
        local = t - bar0
        if local < 0 or local >= 16.0:
            continue
        # Every note on a quarter-note beat must belong to the bar's sounding chord.
        if chord_pcs and abs(local - round(local)) < 0.01 and round(local) % 4 == 0:
            if m % 12 not in chord_pcs:
                m = _nearest_in_set(m, chord_pcs, low=low, high=high)
        next_t = ordered[idx + 1][0] if idx + 1 < len(ordered) else bar_end
        max_d = min(bar_end - t, max(0.05, next_t - t))
        dur = round(max(0.05, min(d, max_d)), 4)
        if out and out[-1][0] + out[-1][1] > t:
            pt, pd, pm, pv = out[-1]
            out[-1] = (pt, round(max(0.05, t - pt), 4), pm, pv)
        out.append((t, dur, int(m), int(v)))
    return out


def _cadence_note(notes: list[tuple], bar_idx: int, allowed_pcs: set[int],
                  chord_pcs: set[int], *, sustain: bool = False,
                  low: int = _LOW_HIGH[0], high: int = _LOW_HIGH[1]) -> list[tuple]:
    """Aim the final note of a phrase at an open (bar 4) or resolved (bar 8) chord tone."""
    if not notes:
        return []
    out = list(notes)
    t, d, m, v = out[-1]
    # Always stay inside chord_pcs so beat-aligned notes and landings stay consonant.
    in_chord = (allowed_pcs & chord_pcs) if chord_pcs else allowed_pcs
    pool = in_chord or chord_pcs or allowed_pcs
    target = _nearest_in_set(m, pool, low=low, high=high)
    local_t = t - bar_idx * 16
    # Odd bars leave a 1-beat breath before the next bar's downbeat (s%16 + d <= 12).
    cap = (12.0 - local_t) if (bar_idx % 2 == 1 and local_t < 11.95) else (16.0 - local_t)
    if sustain:
        room = min(cap, max(min(d, cap), min(6.0, cap)))
        out[-1] = (t, round(max(0.05, room), 3), target, max(60, min(115, v - 2)))
    else:
        room = min(cap, max(min(d, cap), min(4.5, cap)))
        out[-1] = (t, round(max(0.05, room), 3), target, v)
    return out


def unify_melody(mel: list[tuple], chords: list[tuple], bars: int, root: int, scale: str,
                 kick_by_bar: list[list[int]] | None, style: str, seed: int,
                 *, anthem: bool = False) -> list[tuple]:
    """Shape a 4- or 8-bar melody into a cohesive A – A' – A2 – B period.

    Preserves exact bar-0 ↔ bar-2 rhythmic identity (never breaking drill/hook
    symmetry), guarantees strict non-overlap and beat-chord agreement, and
    shapes bars 3 & 7 toward open half-cadence and authentic tonic landings.
    """
    if not mel or bars < 4:
        return mel
    rng = random.Random(seed ^ 0xC04E51)
    chord_pcs = _chord_pcs_by_bar(chords, bars)
    scale_pcs = set(T.scale_notes(root, scale))
    tonic_pc = T.degree_pitch(root, scale, 0) % 12
    mediant_pc = T.degree_pitch(root, scale, 2) % 12
    supertonic_pc = T.degree_pitch(root, scale, 1) % 12
    dominant_pc = T.degree_pitch(root, scale, 4) % 12
    leading_pc = T.degree_pitch(root, scale, 6) % 12

    low, high = (60, 81) if not anthem else (62, 82)
    by_bar: list[list[tuple]] = [
        sorted([n for n in mel if int(n[0] // 16) == b], key=lambda x: x[0])
        for b in range(bars)
    ]
    if not by_bar[0]:
        return mel

    # Statement A (bars 0–1): smooth leaps; only kick-align if anthem (preserve exact grid on drill/standard hooks).
    a0 = _smooth_bar(by_bar[0], low, high, chord_pcs[0])
    if anthem and kick_by_bar:
        a0 = _align_to_kick(a0, kick_by_bar[0])
    a0 = _sanitize_bar(a0, 0, chord_pcs[0], low, high)

    a1 = _sanitize_bar(_smooth_bar(by_bar[1], low, high, chord_pcs[1]), 1, chord_pcs[1], low, high) if by_bar[1] else []

    result: list[list[tuple]] = [a0, a1]
    prev_end = (a1[-1][2] if a1 else a0[-1][2])

    # Response A' (bars 2–3): mirror A's exact onset rhythm over bar 2's chord, land open on bar 3.
    a2_src = by_bar[2]
    if a2_src and _onset_overlap(a0, a2_src) >= 0.99:
        b2 = _smooth_bar(a2_src, low, high, chord_pcs[2])
    else:
        b2 = _project_contour(a0, 2, chord_pcs[2], scale_pcs, prev_end, low=low, high=high)
    b2 = _sanitize_bar(b2, 2, chord_pcs[2], low, high)
    prev_end = b2[-1][2] if b2 else prev_end

    b3 = _smooth_bar(by_bar[3], low, high, chord_pcs[3]) if by_bar[3] else []
    if not b3 and a1:
        b3 = _project_contour(a1, 3, chord_pcs[3], scale_pcs, prev_end, low=low, high=high)
    open_pool = {p for p in (dominant_pc, supertonic_pc, leading_pc) if p in chord_pcs[3]}
    if not open_pool:
        open_pool = (chord_pcs[3] - {tonic_pc}) or chord_pcs[3]
    b3 = _cadence_note(b3, 3, open_pool, chord_pcs[3], sustain=False, low=low, high=high)
    b3 = _sanitize_bar(b3, 3, chord_pcs[3], low, high)
    result.extend([b2, b3])
    prev_end = b3[-1][2] if b3 else prev_end

    if bars >= 8:
        lift = 2 if anthem else 0
        b4_src = by_bar[4]
        if not anthem and b4_src and _onset_overlap(a0, b4_src) >= 0.99:
            b4 = _smooth_bar(b4_src, low, high, chord_pcs[4])
        else:
            b4 = _project_contour(a0, 4, chord_pcs[4], scale_pcs, prev_end,
                                  pitch_lift=lift, low=low, high=high)
        b4 = _sanitize_bar(b4, 4, chord_pcs[4], low, high)
        prev_end = b4[-1][2] if b4 else prev_end

        if a1:
            b5_src = by_bar[5]
            if b5_src and _onset_overlap(a1, b5_src) >= 0.5:
                b5 = _smooth_bar(b5_src, low, high, chord_pcs[5])
            else:
                b5 = _project_contour(a1, 5, chord_pcs[5], scale_pcs, prev_end,
                                      pitch_lift=0 if lift == 0 else 1, low=low, high=high)
        else:
            b5 = _smooth_bar(by_bar[5], low, high, chord_pcs[5])
        b5 = _sanitize_bar(b5, 5, chord_pcs[5], low, high)
        prev_end = b5[-1][2] if b5 else prev_end

        b6 = _smooth_bar(by_bar[6], low, high, chord_pcs[6]) if by_bar[6] else (
            _project_contour(a0, 6, chord_pcs[6], scale_pcs, prev_end, low=low, high=high)
        )
        b6 = _sanitize_bar(b6, 6, chord_pcs[6], low, high)
        prev_end = b6[-1][2] if b6 else prev_end

        b7 = _smooth_bar(by_bar[7], low, high, chord_pcs[7]) if by_bar[7] else (
            _project_contour(a1 or a0[:2], 7, chord_pcs[7], scale_pcs, prev_end, low=low, high=high)
        )
        resolve_pool = {p for p in (tonic_pc, mediant_pc) if p in chord_pcs[7]}
        if not resolve_pool:
            resolve_pool = chord_pcs[7] or {tonic_pc}
        b7 = _cadence_note(b7, 7, resolve_pool, chord_pcs[7], sustain=True, low=low, high=high)
        b7 = _sanitize_bar(b7, 7, chord_pcs[7], low, high)
        result.extend([b4, b5, b6, b7])

        for b in range(8, bars):
            result.append(_sanitize_bar(_smooth_bar(by_bar[b], low, high, chord_pcs[b]),
                                        b, chord_pcs[b], low, high))

    merged = [nt for bar in result for nt in bar]
    return sorted(merged, key=lambda x: (x[0], x[2]))


def _onset_overlap(bar_a: list[tuple], bar_b: list[tuple]) -> float:
    """Fraction of bar_a's sixteenth-note onsets shared within 0.5 steps by bar_b."""
    if not bar_a or not bar_b:
        return 0.0
    slots_a = {round((n[0] % 16) * 2) / 2 for n in bar_a}
    slots_b = {round((n[0] % 16) * 2) / 2 for n in bar_b}
    hits = sum(1 for a in slots_a if any(abs(a - b) <= 0.6 for b in slots_b))
    return hits / len(slots_a)


def _median_pitch(notes: list[tuple]) -> float | None:
    if not notes:
        return None
    pitches = sorted(n[2] for n in notes)
    mid = len(pitches) // 2
    return float(pitches[mid]) if len(pitches) % 2 else 0.5 * (pitches[mid - 1] + pitches[mid])


def separate_registers(mel: list[tuple], chords: list[tuple], counter: list[tuple],
                       sound_mel: str = "", sound_chords: str = "", sound_counter: str = ""
                       ) -> tuple[list[tuple], list[tuple], list[tuple]]:
    """Keep chords cleanly beneath the melody and prevent counter collisions."""
    out_mel = list(mel or ())
    out_chords = list(chords or ())
    out_counter = list(counter or ())

    mel_med = _median_pitch(out_mel)
    chd_med = _median_pitch(out_chords)
    if mel_med is not None and chd_med is not None:
        # Lower chords when they actually overlap the melody center (never hoist melody up an octave).
        if chd_med >= mel_med - 2.0:
            min_chd = min(n[2] for n in out_chords)
            if min_chd - 12 >= 48:
                out_chords = [(t, d, m - 12, v) for t, d, m, v in out_chords]

    # Nudge counter notes that collide in unison or minor-second with simultaneous melody notes.
    if out_mel and out_counter:
        fixed_counter: list[tuple] = []
        for t, d, m, v in out_counter:
            clashes = [
                mm for mt, md, mm, _ in out_mel
                if mt < t + d and t < mt + md and abs(mm - m) in (0, 1, 13)
            ]
            if clashes:
                # Try moving a 3rd/5th or an octave away to preserve harmonic consonance.
                shifted = None
                for delta in (12, -12, 3, -3, 4, -4):
                    cand = m + delta
                    if 55 <= cand <= 88 and all(abs(mm - cand) not in (0, 1, 13) for mm in clashes):
                        shifted = cand
                        break
                if shifted is not None:
                    m = shifted
            fixed_counter.append((t, d, m, v))
        out_counter = fixed_counter

    return out_mel, out_chords, out_counter


def verse_comp_mode(plan: dict, bar) -> str | None:
    """Provide a cohesive 2-state verse groove for anthem and Nashville arrangements.

    Bars 0–2 hold the primary accompaniment texture so the vocal sits over a
    steady bed; bar 3 introduces a subtle turnaround variation. Returns None
    when the caller should use its legacy mode selection.
    """
    if not active(plan) or bar.role != "Verse" or plan.get("custom_sections"):
        return None
    design = plan.get("design") or {}
    is_anthem = (plan.get("rap") or {}).get("color") == "anthem"
    if not (is_anthem or design.get("nashville_strum") == 1):
        return None
    verse_modes = design.get("verse") or ("hold", "off", "original", "pick")
    primary = verse_modes[0] if not bar.visit else verse_modes[1]
    if bar.i % 4 == 3:
        return "pick" if primary in ("hold", "off") else "off"
    if bar.i % 8 == 6 and not bar.last:
        return "hold"
    return primary


def connect_upbeats(design, line, chords, scale, low, high):
    """Connect pentatonic pickups to a sung landing, retaining the original pulse."""
    if design.get("mix_pass") != 1:
        return
    # Work back from the landing. Keep a good neighbour or passing step;
    # avoid leaping away from an exposed extension on a short upbeat.
    for j in reversed(range(len(line)-1)):
        t, d, pitch, velocity = line[j]
        pcs = chords[int(t//16)]
        if not pcs or pitch % 12 in pcs or not t % 4:
            continue
        arrival, _, goal, _ = line[j+1]
        approach = arrival-t <= 4 and goal % 12 in chords[int(arrival//16)]
        if approach and abs(goal-pitch) in (1, 2):
            continue
        previous = line[j-1][2] if j and t-line[j-1][0] <= 6 else None
        candidates = [p for p in range(low, high+1) if p % 12 in pcs
                      or (approach and p % 12 in scale and abs(goal-p) in (1, 2))]
        if not candidates:
            continue
        def cost(p):
            span = abs(p-previous) if previous is not None else 0
            return (abs(p-pitch) + .3*abs(p-goal) + .24*span + max(0, span-5)
                    + 3*(p == previous) + 3*(p == goal))
        note = min(candidates, key=cost)
        line[j] = t, d, note, velocity if note % 12 in pcs else max(1, velocity-4)


def singing_country_melody(plan: dict) -> list[tuple]:
    """Write a lyrical, vocal-arc Country melody (especially for pedal steel & Nashville leads).

    Uses major/minor pentatonic + sweet chord tones (3rds, 5ths, 6ths, roots),
    long sustained singing holds, generous breathing space on answering bars,
    an open half-cadence question at bar 4, a chorus lift at bars 5–6, and a
    warm authentic tonic resolution at bar 8.
    """
    from . import drums, phrases

    bars = plan["loop_bars"]
    chords = plan.get("chords") or []
    chord_pcs = _chord_pcs_by_bar(chords, bars)
    if not any(chord_pcs):
        return plan.get("melody") or []

    root = int(plan["root"])
    scale = plan["scale"]
    scale_notes = T.scale_notes(root, scale)
    scale_pcs = set(scale_notes)
    pent_idx = (0, 1, 2, 4, 5) if scale == "major" else (0, 2, 3, 4, 6)
    pent_pcs = {scale_notes[i % len(scale_notes)] for i in pent_idx}

    tonic_pc = scale_notes[0]
    supertonic_pc = scale_notes[1]
    mediant_pc = scale_notes[2]
    dominant_pc = scale_notes[4]

    steel = plan["sounds"].get("melody") == "live:pedalsteel"
    is_90s = (plan.get("design") or {}).get("nashville_90s") == 1
    rng = random.Random(plan["seed"] ^ 0x9E04C0)
    # Sweet singing tessitura cleanly above acoustic guitar chords (E4–E5 for 90s E9 steel).
    low, high = (64, 76) if (steel and is_90s) else (64, 76) if steel else (64, 79)
    home_center = 72 if (steel and is_90s) else 69 if steel else rng.randint(67, 72)

    if steel and is_90s:
        # Paul Franklin 90s Nashville E9 Pedal Steel phrasing:
        # Spacious, soaring sustained pedal-steel swells on the main bars (0, 2, 4, 6)
        # leaving bars 1, 3, 5, 7 wide open for Brent Mason Telecaster double-stop
        # answers and vocal breathing space!
        out: list[tuple] = []
        for b in range(bars):
            pcs = chord_pcs[b] or scale_pcs
            bar0 = b * 16
            pos = b % 8
            if pos in (0, 2, 4, 6):
                target_hi = home_center + (4 if pos == 4 else 2 if pos == 2 else 1 if pos == 0 else 0)
                lead1 = _nearest_in_set(target_hi, pcs, low, high)
                settle_pool = (pcs - {lead1 % 12}) or pcs
                lead2 = _nearest_in_set(lead1 - 4, settle_pool, low, high)
                out.append((bar0 + 0.0, 9.5, lead1, 88 + (3 if pos == 4 else 0)))
                out.append((bar0 + 10.0, 5.5, lead2, 80))
            elif pos == 3:
                q_pool = ({dominant_pc, supertonic_pc} & pcs) or (pcs - {tonic_pc}) or pcs
                q_note = _nearest_in_set(home_center + 1, q_pool, low, high)
                out.append((bar0 + 0.0, 6.5, q_note, 82))
            elif pos == 7:
                r_pool = ({tonic_pc} & pcs) or ({mediant_pc} & pcs) or pcs
                r_note = _nearest_in_set(home_center - 3, r_pool, low, high)
                out.append((bar0 + 0.0, 7.5, r_note, 84))
        return out

    if steel:
        # Weeping, sustained pedal-steel phrasing with space to let bends & swells bloom.
        call_rhythm = rng.choice(((0, 2, 4, 8), (0, 4, 8), (2, 4, 8)))
        sigh_rhythm = rng.choice(((0, 4), (0, 6), (2, 6)))
        lift_rhythm = rng.choice(((0, 4, 8), (0, 2, 4, 8)))
        close_rhythm = (0, 4)
    else:
        call_rhythm = rng.choice(((0, 2, 4, 8), (0, 4, 6, 10), (2, 4, 8, 10)))
        sigh_rhythm = rng.choice(((0, 4, 8), (0, 4), (2, 6)))
        lift_rhythm = rng.choice(((0, 4, 6, 10), (0, 2, 4, 8)))
        close_rhythm = (0, 4)

    # Melodic contour shapes in semitone offsets around each bar's chord anchor.
    call_contours = (
        (-5, -3, 0, 4),   # rising pickup into sweet 3rd/5th (Neon Moon sigh feel)
        (0, 2, 4, 2),     # warm arch
        (4, 2, 0, 2),     # descending sigh into held chord tone
        (-3, 0, 4, 2),    # tender leap and settle
    )
    contour = rng.choice(call_contours)

    out: list[tuple] = []
    prev_pitch = _nearest_in_set(home_center, chord_pcs[0] or pent_pcs, low, high)

    for b in range(bars):
        pcs = chord_pcs[b] or scale_pcs
        bar0 = b * 16
        pos = b % 8

        if pos in (0, 2):
            times = call_rhythm
            center = home_center + (2 if pos == 2 else 0)
            rel = contour
            bar_end = 15.0 if steel else 14.5
        elif pos == 1:
            times = sigh_rhythm
            center = home_center
            rel = (2, 0, -2)
            bar_end = 12.5  # Breathing room for rhythm guitar & counter reply
        elif pos == 3:
            times = sigh_rhythm
            center = home_center + 1
            rel = (-2, 2, 0)
            bar_end = 13.0
        elif pos == 4:
            # Chorus lift: reach warmly into the upper sweet spot!
            times = lift_rhythm
            center = min(high - 2, home_center + 4)
            rel = (2, 0, -3, -5)
            bar_end = 15.0 if steel else 14.5
        elif pos == 5:
            times = sigh_rhythm
            center = home_center + 2
            rel = (2, -1, 2)
            bar_end = 13.5
        elif pos == 6:
            times = call_rhythm
            center = home_center + 1
            rel = contour
            bar_end = 14.5
        else:
            # Bar 7: authentic sighing resolution to tonic!
            times = close_rhythm
            center = home_center
            rel = (2, 0)
            bar_end = 14.0

        anchor = _nearest_in_set(center, pcs, low, high)
        bar_notes: list[tuple] = []
        for j, t in enumerate(times):
            last = j == len(times) - 1
            strong = (j == 0 or last or t % 4 == 0)
            pool = pcs if strong else (pent_pcs & scale_pcs) or pcs

            if pos == 3 and last:
                # Open half-cadence question (prefer dominant / supertonic in chord)
                q_pool = ({dominant_pc, supertonic_pc} & pcs) or (pcs - {tonic_pc}) or pcs
                pitch = _nearest_in_set(prev_pitch + 2, q_pool, low, high)
            elif pos == 7 and last:
                # Authentic home resolution onto tonic (or sweet mediant if tonic not in bar 7 chord)
                r_pool = ({tonic_pc} & pcs) or ({mediant_pc} & pcs) or pcs
                pitch = _nearest_in_set(home_center, r_pool, low, high)
            elif pos == 7 and j == 0:
                # Stepwise sigh from 2nd or 3rd down into tonic
                approach_pool = ({supertonic_pc, mediant_pc} & (pcs | pent_pcs)) or pent_pcs
                pitch = _nearest_in_set(home_center + 2, approach_pool, low, high)
            else:
                target = anchor + rel[j % len(rel)]
                if prev_pitch is not None and abs(target - prev_pitch) > 7:
                    target = prev_pitch + max(-5, min(5, target - prev_pitch))
                pitch = _nearest_in_set(target, pool, low, high)
                # Avoid static 3-in-a-row repeated pitches
                if j > 0 and bar_notes[-1][2] == pitch and len(pool) > 1:
                    alt = pool - {pitch % 12}
                    pitch = _nearest_in_set(pitch + (2 if pos in (0, 4) else -2), alt, low, high)

            nxt = times[j + 1] if not last else bar_end
            gap = max(0.5, nxt - t)
            if last:
                hold = min(gap, 9.5 if (steel and pos == 7) else 7.5 if steel else 5.5)
            else:
                hold = gap * (0.96 if steel else 0.90)
            vel = (88 if j == 0 else 92 if (last and pos in (0, 4, 7)) else 84) + rng.randint(-3, 3)
            bar_notes.append((bar0 + t, round(hold, 3), pitch, max(55, min(115, vel))))
            prev_pitch = pitch

        out.extend(_sanitize_bar(bar_notes, b, pcs, low, high))

    connect_upbeats(plan.get("design") or {}, out, chord_pcs, scale_pcs, low, high)
    return phrases.swing_releases(out, drums.swing_for(plan)) or plan.get("melody") or []


def nashville_telecaster_counter(plan: dict) -> list[tuple]:
    """Write Brent Mason-style Telecaster double-stop 3rds/6ths trading with the pedal steel."""
    bars = plan["loop_bars"]
    chords = plan.get("chords") or []
    chord_pcs = _chord_pcs_by_bar(chords, bars)
    if not any(chord_pcs):
        return []
    root = int(plan["root"])
    scale = plan["scale"]
    scale_notes = T.scale_notes(root, scale)
    scale_pcs = set(scale_notes)
    out: list[tuple] = []

    def double_stop(bar_idx: int, step_pos: float, dur: float, target: int, pcs: set[int], vel: int):
        hi = _nearest_in_set(target, pcs or scale_pcs, 64, 76)
        lo_cands = [p for p in range(hi - 5, hi - 2) if p % 12 in (pcs or scale_pcs)]
        if not lo_cands:
            lo_cands = [p for p in range(hi - 5, hi - 2) if p % 12 in scale_pcs]
        lo = lo_cands[-1] if lo_cands else hi - 4
        t0 = bar_idx * 16 + step_pos
        out.append((t0, dur, lo, max(50, vel - 4)))
        out.append((round(t0 + 0.06, 3), dur, hi, vel))

    for b in range(bars):
        pcs = chord_pcs[b] or scale_pcs
        pos = b % 8
        if pos in (1, 5):
            double_stop(b, 8.0, 1.85, 69, pcs, 82)
            double_stop(b, 10.0, 1.85, 71, scale_pcs, 84)
            double_stop(b, 12.0, 3.4, 73, pcs, 82)
        elif pos == 3:
            double_stop(b, 8.0, 2.3, 71, pcs, 82)
            double_stop(b, 10.5, 4.4, 73, pcs, 80)
        elif pos == 7:
            double_stop(b, 8.0, 1.85, 73, pcs, 82)
            double_stop(b, 10.0, 1.85, 71, scale_pcs, 80)
            double_stop(b, 12.0, 3.5, 69, pcs, 82)
    return sorted(out, key=lambda x: (x[0], x[2]))


def anthem_melody(plan: dict) -> list[tuple]:
    """Write a singable, syncopated Post Malone guitar-trap / pop-trap lead hook.

    Features an infectious syncopated call motif on bars 0 & 2, breathing vocal
    replies ending cleanly by step 11.5 on odd bars, a soaring emotional chorus
    lift on bar 4, an open half-cadence at bar 3, and a warm tonic landing at bar 7.
    """
    from . import drums, phrases, registers

    bars = int(plan["loop_bars"])
    chords = plan.get("chords") or []
    chord_pcs = _chord_pcs_by_bar(chords, bars)
    if not any(chord_pcs):
        return plan.get("melody") or []

    root = int(plan["root"])
    scale = plan["scale"]
    scale_notes = T.scale_notes(root, scale)
    scale_pcs = set(scale_notes)
    pent_idx = (0, 1, 2, 4, 5) if scale == "major" else (0, 2, 3, 4, 6)
    pent_pcs = {scale_notes[i % len(scale_notes)] for i in pent_idx}

    tonic_pc = scale_notes[0]
    supertonic_pc = scale_notes[1]
    mediant_pc = scale_notes[2]
    dominant_pc = scale_notes[4]

    lo, hi = registers.lead_bounds(plan["sounds"]["melody"])
    low = max(lo, 62)
    high = min(hi, 81)
    if high - low < 8:
        low, high = lo, hi

    rng = random.Random(plan["seed"] ^ 0x9057E1)
    # Infectious Circles / Better Now / Sunflower syncopated vocal-hook cells:
    # Bar 0 & Bar 2 share exact onsets for instant hook recall!
    call_pat, reply_pat = rng.choice((
        ((0, 3, 6, 10), (0, 4, 8)),
        ((0, 6, 10), (0, 3, 6)),
        ((0, 4, 6, 10), (2, 6)),
        ((0, 3, 6, 12), (0, 6)),
    ))
    contour = rng.choice((
        (0, 2, 4, 2),   # soaring anthemic arch
        (4, 2, 0, 2),   # yearning sigh & rise
        (0, 3, 2, 5),   # uplifting Circles hook climb
        (2, 0, -2, 0),  # warm nostalgic sway
    ))
    bottom, top = max(low + 3, 68), min(high - 3, 73)
    if bottom > top:
        # A cello's upper limit is already below the usual vocal centre.
        # Give it a middle register with room on both sides of the hook.
        bottom, top = (low + high)//2, high - 3
    center = rng.randint(bottom, max(bottom, top))
    out: list[tuple] = []
    prev_pitch = _nearest_in_set(center, chord_pcs[0] or pent_pcs, low, high)

    for b in range(bars):
        pcs = chord_pcs[b] or scale_pcs
        bar0 = b * 16
        pos = b % 8
        if pos in (0, 2):
            times = call_pat
            bar_center = center + (2 if pos == 2 else 0)
            rel = contour
            bar_end = 15.2
        elif pos == 4:
            # Anthemic second-half chorus lift!
            times = call_pat
            bar_center = min(high - 2, center + 4)
            rel = tuple(r + (1 if j == 1 else 0) for j, r in enumerate(contour))
            bar_end = 15.2
        elif pos == 6:
            times = call_pat[:3]
            bar_center = center + 2
            rel = contour
            bar_end = 15.0
        elif pos == 1:
            times = reply_pat
            bar_center = center
            rel = (2, 0, -2)
            bar_end = 11.6  # Clean gap for counter-melody answer!
        elif pos == 3:
            times = reply_pat[:2]
            bar_center = center + 1
            rel = (0, 2)
            bar_end = 11.4
        elif pos == 5:
            times = reply_pat
            bar_center = center + 2
            rel = (3, 1, 0)
            bar_end = 11.6
        else:
            # Bar 7: warm tonic arrival with generous breathing tail
            times = (0, 4) if len(reply_pat) >= 2 else (0,)
            bar_center = center
            rel = (2, 0)
            bar_end = 11.8

        anchor = _nearest_in_set(bar_center, pcs, low, high)
        bar_notes: list[tuple] = []
        for j, t in enumerate(times):
            last = j == len(times) - 1
            strong = (j == 0 or last or t % 4 == 0)
            pool = pcs if strong else (pent_pcs & scale_pcs) or pcs

            if pos == 3 and last:
                q_pool = ({dominant_pc, supertonic_pc} & pcs) or (pcs - {tonic_pc}) or pcs
                pitch = _nearest_in_set(prev_pitch + 2, q_pool, low, high)
            elif pos == 7 and last:
                r_pool = ({tonic_pc} & pcs) or ({mediant_pc} & pcs) or pcs
                pitch = _nearest_in_set(center, r_pool, low, high)
            else:
                target = anchor + rel[j % len(rel)]
                if prev_pitch is not None and abs(target - prev_pitch) > 7:
                    target = prev_pitch + max(-5, min(5, target - prev_pitch))
                pitch = _nearest_in_set(target, pool, low, high)
                if j > 0 and bar_notes[-1][2] == pitch and len(pool) > 1:
                    alt = pool - {pitch % 12}
                    pitch = _nearest_in_set(pitch + (2 if pos in (0, 4) else -2), alt, low, high)

            nxt = times[j + 1] if not last else bar_end
            gap = max(0.5, nxt - t)
            hold = min(gap * (0.94 if last else 0.88), 6.2 if last else 4.2)
            vel = (92 if j == 0 else 88 if last else 80) + rng.randint(-3, 3)
            if pos == 4:
                vel += 4
            bar_notes.append((bar0 + t, round(hold, 3), pitch, max(58, min(115, vel))))
            prev_pitch = pitch

        out.extend(_sanitize_bar(bar_notes, b, pcs, low, high))

    connect_upbeats(plan.get("design") or {}, out, chord_pcs, scale_pcs, low, high)
    return phrases.swing_releases(out, drums.swing_for(plan)) or plan.get("melody") or []


def rich_answers(plan: dict, *, anthem: bool = False) -> list[tuple]:
    """Write a lush, active 2–3 note call-and-response counter melody in every odd bar's gap.

    Cleanly separated in register from the lead so Hook 1, Hook 2, and Loops
    sound like layered multi-instrument studio productions rather than empty sketches.
    """
    from . import registers

    melody = plan.get("melody") or []
    bars = int(plan["loop_bars"])
    chords = plan.get("chords") or []
    chord_pcs = _chord_pcs_by_bar(chords, bars)
    if not any(chord_pcs):
        return []

    root = int(plan["root"])
    scale = plan["scale"]
    scale_notes = T.scale_notes(root, scale)
    scale_pcs = set(scale_notes)
    pent_idx = (0, 1, 2, 4, 5) if scale == "major" else (0, 2, 3, 4, 6)
    pent_pcs = {scale_notes[i % len(scale_notes)] for i in pent_idx}

    lo, hi = registers.bounds(plan["sounds"]["counter"], (58, 84))
    mel_med = _median_pitch(melody) or 70.0
    # Sit tastefully above the lead (sparkle) for bells/vibes/glass/harp, or warmly mid-high for guitar/strings
    csound = plan["sounds"].get("counter", "")
    sparkle = csound in ("live:vibes", "live:glass", "live:harp", "live:chimes", "live:handpan", "synth:bell", "synth:arp")
    target_center = min(hi - 3, int(mel_med + (6 if sparkle else 2)))
    target_center = max(lo + 3, target_center)

    rng = random.Random(plan["seed"] ^ (0xA47E55 if anthem else 0x57D10C))
    motifs = ((0, 3, 5), (4, 2, 0), (0, 4, 2), (2, 5, 3))
    shape = rng.choice(motifs)
    out: list[tuple] = []

    for b in range(bars):
        pcs = chord_pcs[b] or scale_pcs
        bar0 = b * 16
        # Answer in every odd bar (1, 3, 5, 7) where the lead leaves breathing space!
        if b % 2 == 1:
            in_bar = [n for n in melody if bar0 <= n[0] < bar0 + 16]
            lead_end = max((n[0] + n[1] - bar0 for n in in_bar), default=6.0)
            # Start cleanly right after the lead finishes (around step 8, 10, or 12)
            start_step = max(8.0, float(int(lead_end + 1.5) // 2 * 2))
            if start_step > 12.0:
                start_step = 12.0
            steps = [s for s in (start_step, start_step + 2.0, start_step + 4.0) if s <= 14.5]
            if not steps:
                steps = [12.0]
            anchor = _nearest_in_set(target_center + (2 if b % 4 == 1 else 0), pcs, lo, hi)
            prev = None
            for idx, st in enumerate(steps):
                last = idx == len(steps) - 1
                pool = pcs if (idx == 0 or last) else (pent_pcs | pcs)
                goal = anchor + shape[idx % len(shape)]
                pitch = _nearest_in_set(goal, pool, lo, hi)
                if prev is not None and pitch == prev and len(pool) > 1:
                    pitch = _nearest_in_set(goal + (3 if idx % 2 else -2), pool - {prev % 12}, lo, hi)
                nxt = steps[idx + 1] if not last else 15.6
                dur = round(min(nxt - st - 0.1, 3.6 if last else 1.85), 3)
                vel = (78 if anthem else 74) - idx * 3 + rng.randint(-2, 2)
                out.append((bar0 + st, max(0.4, dur), pitch, max(52, min(100, vel))))
                prev = pitch
        elif anthem and b % 4 == 2:
            # Subtle anthemic mid-phrase sparkle / harmonic chime on bar 2 & bar 6!
            in_bar = [n for n in melody if bar0 <= n[0] < bar0 + 16]
            clashes = {n[2] % 12 for n in in_bar}
            pool = (pcs - clashes) or pcs
            pitch = _nearest_in_set(target_center + 3, pool, lo, hi)
            out.append((bar0 + 12.0, 3.4, pitch, 72))

    if (plan.get("design") or {}).get("voice_leading") == 1:
        from . import melodic_period
        return melodic_period.interlock_answers(plan, out, chord_pcs, scale_pcs, lo, hi, sparkle)
    return sorted(out, key=lambda x: (x[0], x[2]))
