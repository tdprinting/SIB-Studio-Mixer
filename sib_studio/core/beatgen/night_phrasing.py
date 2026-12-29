"""Resolve long sung notes and chopped replies in slow R&B arrangements."""
from __future__ import annotations

from itertools import product

from . import drums, performance, theory


def _held(plan, lead, swing):
    """Include pedal, breath and ringing strings on the player's clock."""
    held = performance.held_lead(plan, lead, swing) if plan.get("humanize") else ()
    if held:
        return held
    live = plan["sounds"]["melody"].startswith("live:")
    reach = 1 + .16*plan.get("humanize", 0.)**.5 if live else 1.
    starts = [drums.apply_swing(t, swing) for t,*_ in lead] + [16.]
    return [(starts[i], min(starts[i]+reach*d, starts[i+1]), m)
            for i, (_,d,m,_) in enumerate(lead)]


def _cuts(notes, windows, tones, bass, sounding, minimum):
    """Treat repeated slices as a single pitch decision, keeping every retrigger."""
    held = {}
    indices = []
    for j, (_,_,m,_,role) in enumerate(notes):
        if role != "cut":
            continue
        indices.append(j)
        start, end = windows[j]
        if end-start >= minimum:
            held.setdefault(m, set()).update(k % 12 for a,b,k in sounding
                                               if min(end,b)-max(start,a) >= minimum)
    if not held:
        return
    line = [notes[j][2] for j in indices]
    moves = {}
    for pitch, band in held.items():
        def clear(k):
            return all((k-m) % 12 not in (1, 11) for m in band)
        if clear(pitch) and (pitch % 12 in tones or (pitch-1) % 12 not in bass):
            continue
        keys = [k for k in range(max(57, pitch-7), min(76, pitch+7)+1)
                if k % 12 in tones and clear(k)]
        if keys:
            moves[pitch] = keys
    if not moves or len(moves) > 3:
        return

    # A generated chop figure has at most three different slices. Choose
    # them together so correcting the last one cannot introduce a new leap.
    def cost(keys):
        shift = dict(zip(moves, keys))
        pitches = [shift.get(m, m) for m in line]
        leaps = [abs(a-b) for a,b in zip(pitches, pitches[1:])]
        return (max(0, max(leaps, default=0)-7), len(line)-len(set(pitches)),
                sum(abs(k-m) + 3*(k % 12 in held[m]) for m,k in shift.items()), sum(leaps))
    choice = min(product(*moves.values()), key=cost)
    shift = dict(zip(moves, choice))
    for j in indices:
        t,d,m,v,role = notes[j]
        notes[j] = (t,d,shift.get(m,m),v,role)


def _singers(notes, windows, tones, root, sounding, minimum, verse):
    """A transposed hook can leave a held neighbour over a new bass root.

    Retain the direction of the pickup when possible. If the backing voice
    blocks the resolution, move the pair to a nearby third or sixth.
    """
    for j, (_,_,pitch,_,role) in enumerate(notes):
        if role not in ("lead", "reply"):
            continue
        start, end = windows[j]
        if end-start < minimum:
            continue
        band = [k for a,b,k in sounding if min(end,b)-max(start,a) >= minimum]
        rub = any(abs(k-pitch) in (1,13) for k in band)
        neighbour = (pitch % 12 not in tones and ((pitch-root) % 12 == 1 or
                     verse and (pitch-root) % 12 == 5 and (pitch-1) % 12 in tones))
        if not rub and not neighbour:
            continue
        voices = [i for i, (a,b) in enumerate(windows) if notes[i][4] in ("low","high")
                  and min(end,b)-max(start,a) > .05]
        earlier = next((i for i in reversed(range(j)) if notes[i][4] == role), None)
        later = next((i for i in range(j+1, len(notes)) if notes[i][4] == role), None)
        close = [notes[i][2] for i in (earlier, later) if i is not None]
        choices = []
        for k in range(max(56, pitch-6), min(77, pitch+6)+1):
            if (k % 12 not in tones or any(abs(k-n) in (1, 13) for n in band)
                    or any(abs(k-n) > max(7, abs(pitch-n)) for n in close)):
                continue
            mapped = []
            for index in voices:
                n = notes[index][2]
                a,b = windows[index]
                held = [m for s,e,m in sounding if min(e,b)-max(s,a) >= minimum]
                keys = [m for m in range(max(55,n-5), min(77,n+5)+1)
                        if m % 12 in tones and (n-pitch)*(m-k) > 0 and abs(k-m) in (3,4,5,7,8,9)
                        and all(abs(m-w) not in (1,13) for w in held)]
                if not keys:
                    break
                mapped.append(min(keys, key=lambda m: (abs(m-n), abs(abs(k-m)-4))))
            else:
                moves = sum(3+abs(m-notes[i][2]) for i,m in zip(voices, mapped) if m != notes[i][2])
                # Keep inflections on connected syllables. A repeated pitch
                # costs less than turning the phrase into a leap.
                price = abs(k-pitch) + 3*(k in band) + moves
                price += sum(4*(k == n) + 2*max(0, abs(k-n)-4) + ((n-k)*(n-pitch) < 0) for n in close)
                choices.append((price, k, mapped))
        if not choices:
            continue
        _, key, harmony = min(choices)
        for index, m in zip([j, *voices], [key, *harmony]):
            t,d,_,v,r = notes[index]
            notes[index] = t,d,m,v,r


def arrange(plan, bar, chord, degree, lead, notes, feature):
    """Follow the written change, independently of later bass and drum edits."""
    from . import songcraft
    if (not notes or not chord or plan.get("fixed_harmony") or plan.get("custom_sections")
            or not songcraft.active(plan) or bar.root_pc not in chord
            or {"melody","counter","chords"}.intersection(plan.get("edited_parts", ()))):
        return songcraft.behind_solo(plan, notes, chord, lead, feature, degree=degree)
    mode = plan["vocal_hook"]["mode"]
    if mode != "chop":
        notes = songcraft.behind_solo(plan, notes, chord, lead, feature, degree=degree)
    swing = drums.swing_for(plan)
    windows = [(drums.apply_swing(t,swing), drums.apply_swing(t+d,swing)) for t,d,*_ in notes]
    sounding = _held(plan, lead, swing)
    # The pianist can omit a fifth in a four-note ninth. The bass can
    # still land on it; the singer may also supply the missing fifth.
    fifth = theory.degree_pitch(plan["root"], plan["scale"], degree+4) % 12
    tones = set(chord)
    if len(chord) == 4 and (fifth-bar.root_pc) % 12 == 7:
        tones.add(fifth)
    result = list(notes)
    # A duet's sampled answers already have a place in the phrase. Keep
    # them in tune with their singer and let the keyboard lift first.
    # Over the major seventh with a raised ninth in harmonic minor, the
    # bass approaches the tonic a semitone below the omitted fifth. Keep
    # the sampled reply on the actual keyboard voicing through that turn.
    altered = {(bar.root_pc+step) % 12 for step in (3, 4, 11)} <= chord
    _cuts(result, windows, chord if altered else tones, chord | {fifth}, sounding if feature or mode == "chop" else (),
          .18*plan["bpm"]/15)
    if mode != "chop" and (mode != "duet" or feature):
        _singers(result, windows, tones, bar.root_pc, sounding if feature or mode == "hum" else (),
                 .215*plan["bpm"]/15, bar.role == "Verse")
    return result
