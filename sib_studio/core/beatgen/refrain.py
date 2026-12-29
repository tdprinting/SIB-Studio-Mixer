"""A recurring vocal refrain with independent layers and samples cut from the lead."""
from bisect import bisect_right
import random

import numpy as np

from . import phrases


LAYERS = {"lead": "Lead singer", "reply": "Answer singer",
          "harmony": "Backing harmonies", "cut": "Vocal chops"}


def available(plan):
    hook = plan.get("vocal_hook") or {}
    if hook.get("version") not in (2, 3) or plan.get("sounds", {}).get("counter") != "live:voxair":
        return ()
    mode = hook.get("mode")
    if mode == "chop":
        return ("cut",)
    if "counter" in plan.get("edited_parts", ()):
        return ("lead",)
    if mode == "duet":
        return tuple(LAYERS)
    if mode in ("refrain", "ensemble"):
        from . import songcraft
        if songcraft.sung_country(plan):
            return ("lead", "harmony")
        return ("lead", "harmony", "cut")
    return ("lead", "harmony") if mode == "harmony" else ("lead",)


def layer(role):
    return "harmony" if role in ("low", "high") else role


def muted_layers(plan):
    """Only apply switches the current singer and arrangement actually support."""
    muted = (plan.get("vocal_hook") or {}).get("muted")
    return set(muted).intersection(available(plan)) if muted else set()


def audible(plan, notes):
    """Written notes heard on the vocal bus, excluding muted layers."""
    muted = muted_layers(plan)
    if not muted:
        return notes
    roles = getattr(notes, "roles", {})
    return [n for n in notes if layer(roles.get((n[0], n[2]), "lead")) not in muted]


def toggle(plan, key, enabled):
    if key not in available(plan):
        raise ValueError("This vocal layer is unavailable.")
    hook = dict(plan["vocal_hook"])
    muted = set(hook.get("muted", ()))
    if enabled:
        muted.discard(key)
    else:
        muted.add(key)
    if muted:
        hook["muted"] = sorted(muted)
    else:
        hook.pop("muted", None)
    return dict(plan, vocal_hook=hook)


def write(plan, *, vary=False):
    """Repeat a two-bar call. Change the last syllable and the ending on its return."""
    from .singing import _neighbor
    scale = phrases.pitches(plan["root"], plan["scale"])
    rng = random.Random(plan["seed"] ^ 0x5439)
    target = rng.choice((65, 66, 67, 68))
    start = rng.choice((2, 4, 4, 6))
    turn = rng.choice(((2, 1, 0), (1, 2, 0), (0, 1, 0), (2, 1, 0)))
    tail = rng.choice(((1, 2, 1, 0), (2, 1, -1, 0), (1, 0, -1, 0)))
    # Beat spacing and the speed of a sung grace note need different clocks.
    grace = min(1.56, max(.66, plan["bpm"]*.0092))
    hold, answer, answer_hold = 3.25, 1.5, 1.8
    approach = 1
    if vary:
        # Keep the same call on bars one and three. A longer opening note
        # delays the turn; the following bar answers on a different beat.
        timing = random.Random(plan["seed"] ^ 0x53E7)
        start = timing.choice((0., 1., 2., 3., 4., 4., 6.))
        hold = timing.choice((2., 2.75, 3.25, 4., 4.5))
        answer = timing.choice((0., 1.5, 2., 3., 4.))
        answer_hold = timing.choice((1.5, 2., 2.75, 3.5))
        turn = timing.choice(((2, 1, 0), (1, 2, 0), (0, 1, 0), (0, -1, 0),
                              (-1, 1, 0), (-2, -1, 0), (2, 1, -1, 0)))
        approach = -1 if turn[0] > 0 else 1
    result = []
    for i, pcs in enumerate(phrases.harmony(plan["chords"], plan["loop_bars"])):
        chord = pcs or {n%12 for n in scale}
        anchor = phrases.nearest(target-(2 if i%2 else 0), chord, 61, 70)
        slot = i%4
        if slot in (0, 2):
            shape = (0, 1, 2, 1, 0) if i == 6 else turn
            lengths = [hold] + [grace]*(len(shape)-2)
            t = min(start, 13.5-sum(lengths)) if vary else start
            lengths += [min(4.5, 15.7-t-sum(lengths))]
        elif slot == 1:
            t = answer if i == 1 else min(5., answer+1.5)
            shape = (approach, 0)
            if vary:
                previous = result[-1][2]
                if abs(previous - _neighbor(scale, anchor, approach)) > 6:
                    shape = (-approach, 0)
            lengths = [answer_hold, min(6.4 if i == 1 else 4., 10.7-t-answer_hold)]
        else:
            t = 0 if i == 3 else 2
            shape = tail if i == 3 else (2, 1, 0, -1, 0)
            lengths = [2.65] + [grace]*(len(shape)-2) + [4.6]
        for j, (distance, length) in enumerate(zip(shape, lengths)):
            m = _neighbor(scale, anchor, distance) if distance else anchor
            vel = (89 if j == 0 else 84 if j == len(shape)-1 else 76)+rng.randint(-3, 4)
            result.append((round(i*16+t, 5), round(length, 5), m, vel))
            t += length
    return result


def color(plan, bar, result, chord):
    """Alter the response on later passes without displacing the signature call."""
    from .singing import _harmony
    from . import songcraft
    if not result or "counter" in plan.get("edited_parts", ()):
        return result
    mode = plan["vocal_hook"]["mode"]
    if mode not in ("ensemble", "refrain", "harmony"):
        return result
    if bar.role in ("Intro", "Outro", "Verse"):
        return result
    leads = [n for n in result if n[4] == "lead"]
    if not leads:
        return result
    if mode == "refrain" and bar.role == "Hook" and bar.visit and bar.i == 4:
        # One exposed pickup before the higher answer.
        result = [n for n in result if n[4] == "lead"]
    if bar.role == "Bridge" or bar.final_hook or (bar.i%4 == 3 and bar.visit):
        # Follow a held harmony into the turn, moving to the nearest consonance.
        for role in ("low", "high"):
            backing = [n for n in result if n[4] == role]
            if not backing:
                continue
            end = backing[-1]
            prev = end[2]
            additions = []
            for t,d,m,v,_ in reversed(leads):
                if t >= end[0]:
                    continue
                # A harmony that arrives partway through this vowel already
                # belongs to it. Extending it back would sing it twice, with
                # the first note-off also choking the delayed one in MIDI.
                if (songcraft.active(plan) or songcraft.active(plan, "studio_depth")) and any(
                        a < t+d-.001 and a+length > t+.001 for a, length, *_ in backing):
                    break
                if t+d < end[0]-.05 or any(a == t for a,*_ in backing):
                    break
                k = _harmony(m, chord, role == "high")
                if k is None or abs(k-prev) > 5:
                    break
                note = (t, d, k, round(v*.54), role)
                additions.append(note)
                end, prev = note, k
                if len(additions) == 2:
                    break
            result.extend(additions)
    if (mode == "refrain" and not songcraft.sung_country(plan)
            and bar.i%4 == 3 and bar.role in ("Hook", "Loop", "Loop B")
            and bar.visit and not bar.last and max(t+d for t,d,*_ in result) <= 12):
        result.extend([(12, 1.36, leads[-1][2], 70, "cut"),
                       (14, 1.1, leads[-1][2], 63, "cut")])
    return result

def _capture(source, line, y, step, sr):
    """Index the steady parts of each sung syllable, after scoops and before joins."""
    for t,d,m,_,_ in line:
        if d*step < .13:
            continue
        start = round(((t-line[0][0])*step+.036)*sr)
        end = round((t-line[0][0]+d)*step*sr) - round(.018*sr)
        clip = y[start:end]
        if len(clip) >= .078*sr and np.max(np.abs(clip)) > .022:
            source.append((t, m, clip))


def slice_lead(source, event, step, sr):
    """Pick a nearby preceding vowel. Repeat the same attack for the stutter."""
    t, d, m, v, _ = event
    stop = int(t//16)*16
    pool = [(abs(m-k) + .026*(stop-s), -s, k, y)
            for s,k,y in source if s < stop and abs(k-m) <= 4 and s >= stop-256]
    if not pool:
        return None
    _, _, k, clip = min(pool, key=lambda r:r[:2])
    rate = 2.**((m-k)/12.)
    # A short sample leaves a rest, rather than looping a cut through its release.
    count = min(round(d*step*sr), int((len(clip)-1)/rate))
    if count < 5:
        return None
    idx = np.arange(count)*rate
    i = idx.astype(np.intp)
    y = clip[i]+(clip[i+1]-clip[i])*(idx-i)
    y *= np.clip(.113/max(.002, np.std(y)), .56, 2.) * (v/103.)**1.2
    onset = min(count//2, round(.005*sr))
    end = min(count//2, round(.025*sr))
    y[:onset] *= np.sin(np.linspace(0, np.pi/2, onset))**2
    y[-end:] *= np.cos(np.linspace(0, np.pi/2, end))**2
    return y.astype(np.float32)


def detailed_pitch(pitch, x, f0, path):
    """Keep a little of the singer's short-term pitch motion around the written notes."""
    take = np.interp(path, x, f0)
    # A symmetric 80 ms average separates slow sweeps from faster fluctuations.
    c = np.cumsum(np.pad(take, (21, 20), mode="edge"))
    deviations = take - (c[41:]-c[:-41])/41
    return pitch + np.clip(.58*deviations, -.14, .14)


def vowel(line, slot, mode):
    """Keep a singer's vowel through a run and vary the next phrase's attack."""
    if mode == "hum":
        return "air" if slot%2 else "hush"
    if len(line) >= 4:
        return ("turn", "run", "round", "air")[slot]
    if mode == "answer" or mode == "refrain":
        return ("na", "round", "air", "open")[slot]
    return ("hush", "air", "open", "round")[slot]


def join(notes, step):
    """Sustain a backing pitch through the turn rather than reattacking each note."""
    prev = None
    for nt in notes:
        if prev is not None:
            t,d,m,v,r = prev
            if m == nt[2] and abs(nt[0]-t-d)*step < .045:
                prev = (t, nt[0]+nt[1]-t, m, v, r)
                continue
            yield prev
        prev = nt
    if prev is not None:
        yield prev


def leave_space(plan, score):
    """Let a fast vocal turn take the place of a hat roll, preserving the backbeat."""
    edits = plan.get("edited_parts", ())
    voice = score["counter"]
    if "counter" in edits or not voice or plan.get("reference"):
        return
    spans = [(t, t+d) for t,d,m,_ in voice if voice.roles[t,m] in ("lead", "reply", "cut")]
    starts = [a for a,_ in spans]

    def singing(t):
        i = bisect_right(starts, t+.18)-1
        return i >= 0 and t < spans[i][1]+.12

    if "drums" not in edits:
        hits = []
        for t,key,vel in score["drums"]:
            if key in ("hat", "openhat", "shaker") and singing(t):
                if key == "hat" and abs(t-2*round(t/2)) > .18:
                    continue
                vel = round(vel*(.87 if round(t)%4 == 0 else .64))
            hits.append((t,key,vel))
        score["drums"] = hits
    if "melody" not in edits and not (plan.get("guitar") or {}).get("feature"):
        melody = score["melody"]
        solos = getattr(melody, "solos", ()) if (plan.get("design") or {}).get("piano_roll") == 1 else ()
        for i,(t,d,m,v,*rest) in enumerate(melody):
            if t//16 not in solos and singing(t):
                melody[i] = (t,d,m,round(v*.61),*rest)
