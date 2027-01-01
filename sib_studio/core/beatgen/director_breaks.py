"""Keep the tune audible through a kit dropout, then open up into the return."""
from __future__ import annotations

from itertools import groupby
import re


def valid(windows, total):
    if not isinstance(windows, list) or not 1 <= len(windows) <= 128:
        return False
    end = 0
    for w in windows:
        if (not isinstance(w, list) or len(w) != 2 or not all(type(i) is int for i in w)
                or not end <= w[0] < w[1] <= total):
            return False
        end = w[1]
    return True


def write(plan, sections, ask):
    d = plan["director"]
    if not d.get("staging") or ask.get("keep"):
        return
    rows = d["parts"]
    text = plan.get("idea", "").lower().replace("-", " ")
    if re.search(r"\b(?:no|without|skip|avoid) (?:any )?(?:filters?|effects|filtering|filtered)|\bdry mix\b", text):
        return
    wanted = set()
    for term, role in (("intro", "Intro"), ("bridge", "Bridge"), ("breakdown", "Bridge"), ("outro", "Outro")):
        if re.search(r"\b(?:underwater|filtered|low pass|muffled|lo fi) "+term+r"\b|"
                     r"\b(?:filter|low pass|muffle) (?:the )?"+term+r"\b", text):
            wanted.add(role)
    selected = [False]*len(rows)
    for first, size, cue in d["staging"]["cues"]:
        if cue == "distant":
            selected[first:first+size] = [True]*size
    cursor = 0
    for role, width, *_ in sections:
        span = rows[cursor:cursor+width]
        if role in wanted:
            selected[cursor:cursor+width] = [True]*width
        elif (d.get("form") and ask.get("story") != "bass"
              and role in ("Hook", "Verse", "Bridge")):
            # An active sub with the whole kit out is a musical breakdown.
            # A single missed kick, breath or edit is not one.
            i = cursor
            for quiet, group in groupby(span, key=lambda row: not row[0] and bool(row[1]) and row[-1] >= 12):
                count = len(list(group))
                if quiet and count >= 2:
                    selected[i:i+count] = [True]*count
                i += count
        cursor += width
    spans = []
    i = 0
    for selected_here, group in groupby(selected):
        n = len(list(group))
        if selected_here:
            spans.append([i, i+n])
        i += n
    if spans:
        d["breaks"] = spans


def behind(notes, source, i, chord, bar, plan, cut, swing):
    """Give the keys the hook's entrance rhythm, with a held note underneath.

    Stay inside the existing keyboard part. Bowed lines and plucked guitar
    keep their original fingering and timing, only sitting further back.
    """
    from . import director_band, drums, registers

    def soften():
        notes[:] = [(t, span, pitch, max(1, round(v*.74))) for t, span, pitch, v in notes]

    if not director_band.supports_score(plan) or cut < 5:
        soften()
        return
    sid = plan["sounds"]["chords"]
    lo, hi = registers.bounds(sid, (48, 76))
    bottom = [m for _, _, m, _ in notes if m % 12 in chord and lo <= m <= min(hi-4, 62)]
    if not bottom:
        soften()
        return
    t0 = i*16
    anchor = min(bottom, key=lambda m: abs(m-55))
    low = max(lo, anchor+4, 60)
    top = [m for m in range(low, min(hi, 76)+1) if m % 12 in chord]
    if not top:
        soften()
        return
    first = notes[0][0] - t0
    if not 0 <= first < 4 or drums.apply_swing(first, swing) >= cut-1:
        soften()
        return
    strength = max(28, min(67, round(.82*max(n[3] for n in notes))))
    length = min(cut-drums.apply_swing(first, swing)-.22, 9.75 if bar.i % 2 else 12.5)
    figure = [(t0+first, round(length, 3), anchor, max(1, strength-8))]
    cells = []
    # Lift the hook's two most prominent attacks. Never promote a
    # pickup over a stop or place two strikes on the same piano key.
    for t, _, m, v in source[bar.i % min(2, len(source))]:
        attack = t % 16
        at = drums.apply_swing(attack, swing)
        if at > cut-1 or attack < first or cells and at < cells[-1][0]+2:
            continue
        want = 64 + (m-64+5) % 12 - 5
        pitch = min(top, key=lambda k: (abs(k-want), k))
        cells.append((at, attack, pitch, min(strength+4, round(.67*v))))
        if len(cells) == 2:
            break
    if not cells:
        at = min(6., cut-2)
        cells.append((drums.apply_swing(at, swing), at, min(top, key=lambda k: abs(k-65)), strength))
    for j, (at, attack, pitch, v) in enumerate(cells):
        edge = cells[j+1][0] if j+1 < len(cells) else cut
        span = min(6.35 if j else 8.2, edge-at-.22)
        if span >= .5:
            figure.append((t0+attack, round(span, 3), pitch, max(1, v-(5 if j else 0))))
    notes[:] = figure


def carry(voices, i, bar, cut, rows, plan, written, swing):
    """Retain existing accompaniment. Extend a held sub only inside its free bar."""
    from . import drums
    if voices["melody"][i] and "counter" not in written:
        voices["counter"][i].clear()
    if "bass" in written or rows[i][0] or not rows[i][1] or cut < 16:
        return
    bass = voices["bass"][i]
    if (len(bass) != 1 or len(bass[0]) != 5 or bass[0][4] is not None
            or plan["sounds"].get("bass") != "synth:808"
            or (plan.get("rhythm") or {}).get("bass") != "auto"
            or (plan["director"].get("bottom") or [0, 1])[1] == 0):
        return
    t, span, pitch, v, slide = bass[0]
    local = drums.apply_swing(t - 16*i, swing)
    if local < 0 or local > 3 or span < 1.6 or span > 10.5:
        return
    if i+1 < len(voices["bass"]) and voices["bass"][i+1]:
        edge = drums.apply_swing(voices["bass"][i+1][0][0]-16*i, swing)
        cut = min(cut, edge)
    length = min(cut - .5 - local, (13.8 if bar.i%2 == 0 else 11.5))
    if length > span:
        bass[0] = (t, round(length, 4), pitch, v, slide)


def curve(plan, moves, part, total, sections):
    from . import director_score
    d = director_score.read(plan)
    values = [0]*total
    if (d.get("breaks") and part in ("chords", "melody", "counter") and not plan.get("custom_sections")
            and (plan.get("design") or {}).get("session_mix") == 1
            and part not in plan.get("edited_parts", ())
            and (plan.get("_audition") or d.get("layout") == director_score.layout(sections))):
        for a, b in d["breaks"]:
            for i in range(a, min(total, b)):
                values[i] = 1
    for m in moves:
        if m["action"] == "filter" and m["lane"] in (part, "all"):
            for a, b in m["windows"]:
                for i in range(a, min(total, b)):
                    values[i] = m["amount"]
    return values


def print_filter(audio, sr, levels, start, frames):
    """Work by phrase in stereo. Reopen over the last beat with no hard splice."""
    import numpy as np
    from scipy import signal
    bar = 0
    for setting, group in groupby(levels):
        n = len(list(group))
        a = round((bar-start)*frames)
        b = round((bar+n-start)*frames)
        bar += n
        if not setting or b <= 0 or a >= len(audio):
            continue
        lo, hi = max(0, a), min(len(audio), b)
        if hi <= lo:
            continue
        cutoff, mix = (1140., .73) if setting == 1 else (675., .94)
        sos = signal.butter(2, min(.90, 2*cutoff/sr), output="sos").astype(np.float32)
        # Carry filter state in small blocks. No length-sized temporary on a phone.
        prior = max(0, lo-round(.03*sr))
        state = np.zeros((len(sos), 2, *audio.shape[1:]), dtype=np.float32)
        rise = max(1, round(.042*sr))
        release = max(1, round(.28*frames))
        for chunk in range(prior, hi, 32768):
            end = min(hi, chunk+32768)
            wet, state = signal.sosfilt(sos, audio[chunk:end], axis=0, zi=state)
            begin = max(lo, chunk)
            if end <= begin:
                continue
            x = np.arange(begin, end, dtype=np.int64)
            fade = np.clip(np.minimum((x-a)/rise, (b-1-x)/release), 0., 1.).astype(np.float32)
            fade = (mix*fade*fade*(3.-2.*fade)).reshape((-1,)+(1,)*(audio.ndim-1))
            dry = audio[begin:end]
            dry += fade*(wet[begin-chunk:]-dry)
