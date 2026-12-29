"""A second player joins selected held notes when the instrumental hook returns."""
from __future__ import annotations

import re

from . import drums, prompt


def request(text):
    """Read an instrumental harmony instruction independently of vocal casting."""
    text = (text or "").lower().replace("’", "'")
    hook = prompt.HOOK
    if "harmon" not in text:
        return
    if prompt.declined_layer(text, "harmony", vocal=False) or re.search(
            rf"\b(?:no|without|skip|avoid|don't|do not) (?:a |the |any |added |extra )*"
            rf"harmoni[sz](?:e|ed|ing) (?:the )?{hook}\b", text):
        return False
    text = re.sub(r"\b(?:sung|vocal) harmon(?:y|ies)\b", "", text)
    if re.search(rf"\b(?:harmoni[sz]e(?:d)? (?:the )?{hook}|(?:{hook}|instrumental) harmon(?:y|ies)|"
                 rf"harmon(?:y|ies) (?:on|in|for) (?:the )?{hook})\b", text):
        return True


def can_play(plan):
    """A loop or a single chorus has no return. Honor hand-written section masks."""
    from .engine import sections
    hooks = [parts for name, _, _, parts in sections(plan) if name == "Hook"]
    return len(hooks) > 1 and {"chords", "melody", "counter"} <= hooks[-1]


def _register(sound):
    if sound == "live:cello":
        return 48, 68
    if sound == "live:glass":
        return 70, 86
    if sound == "live:ocarina":
        return 66, 84
    if sound in ("live:solo", "live:harmonica", "live:flute"):
        return 60, 79
    if sound in ("live:banjo", "live:pedalsteel"):
        return 57, 75
    return 56, 80


def _connects(entry, length, pitch, neighbors, clock):
    """Give the player time to cross registers or rearticulate a reply."""
    for t, d, key, _ in neighbors:
        if t < entry:
            gap = min(entry-t, clock(entry)-clock(t)) - d
        else:
            gap = min(t-entry, clock(t)-clock(entry)) - length
        if gap < .35 or (gap < 1.25 and pitch == key) or (gap < 4 and abs(pitch-key) > 7):
            return False
    return True


def _phrase(plan, bar, chord, call, replies, keys, neighbors, *, suspended=False, wide=False):
    """Find one or two consonant notes after the lead's attack, before the reply."""
    sw = drums.swing_for(plan)
    def clock(t):
        return drums.apply_swing(t, sw)
    sound = plan["sounds"]["counter"]
    low, high = _register(sound)
    bowed = sound in ("live:strings", "live:cello", "live:pedalsteel")
    step = 15./plan["bpm"]
    intervals = (5, 7) if suspended else (3, 4, 8, 9)
    if wide:
        intervals = (15, 16)
    elif sound == "live:cello":
        intervals += (17, 19) if suspended else (15, 16)
    # Do not follow the current bass *take*: a bassist's reroll must not
    # re-write the second player's part. Leave space over any chord member.
    tones = [n for n in range(low, high+1) if n % 12 in chord and (n-1) % 12 not in chord
             and not any(abs(n-k) in (1, 13) for k in keys)]
    if not tones:
        return
    center = sum(k for _, _, k, _ in neighbors)/len(neighbors) if neighbors else plan["counter"][0][2]
    # Hold back on the first downbeat. Let the returning tune come through
    # clearly before the second player joins in.
    choices = []
    for j, (t, d, m, v) in enumerate(call):
        if m % 12 not in chord or v < 54 or j == 0 and bar.i == 0:
            continue
        start = clock(t)
        stop = min(start+d, bar.cut-.22, call[j+1][0] if j+1 < len(call) else 16)
        for u,w,*_ in replies:
            if clock(u)+w > start-.5:
                stop = min(stop, u-.48)
        # Offset a third or sixth from the strum. On a long held note the
        # bowed player can enter an eighth later and let the note bloom.
        delay = 2 if d >= 5.5 and (bowed or not bar.i % 2) else 1
        entry = t+delay
        at = clock(entry)
        length = min(6.5, (stop-at-.15)*(.91 if bowed and d < 4 else .83))
        if length < max(1.12, (.235 if bowed else .155)/step):
            continue
        for n in tones:
            interval = abs(n-m)
            if interval not in intervals:
                continue
            if not _connects(entry, length, n, neighbors, clock):
                continue
            # Leave a little extra room for the release of a pluck or bow.
            if any(abs(n-k) in (0,1,13) and clock(a) < at+length*1.32 and clock(a)+w*1.2 > at
                   for a,w,k,_ in call):
                continue
            quality = (.48*min(4., length) - .12*abs(n-center) - .68*(n in keys)
                       + .36*(interval in (3,4)) - .45*bool(replies))
            vel = max(48, min(75, round(v*(.77 if bowed else .71))))
            choices.append((quality, j, (entry, round(length,4), n, vel), m))

    if suspended and choices:
        # A suspended vamp may have no thirds anywhere. Hold one open
        # interval without moving in parallel fifths or adding a third.
        quality, _, event, _ = max(choices)
        return quality, [event]

    # Prefer two connected thirds or sixths in one breath. Keep both on
    # the same side of the lead, with no large jumps or doubled attacks.
    best = None
    for quality, j, event, lead in choices:
        first, _, pitch, _ = event
        option = (quality, [event])
        for other, k, next_event, dest in choices:
            u, _, n, _ = next_event
            if (k != j+1 or not 1 <= abs(n-pitch) <= 5 or (pitch-lead)*(n-dest) <= 0
                    or u-first > 8 or clock(first)+event[1] >= u):
                continue
            paired = .5*(quality+other)+.9-.09*abs(n-pitch)
            if paired > option[0]:
                option = (paired, [event, next_event])
        if best is None or option[0] > best[0]:
            best = option
    return best


def write(plan, score, chart):
    """Write at most one short overdub per four bars from the original handovers."""
    from . import songcraft
    if not songcraft.active(plan, "hook_harmony"):
        return []
    counter = score["counter"]
    solos = set(getattr(counter, "solos", ())) | set(getattr(score["melody"], "solos", ()))
    last = {i for i, (bar, _, _) in enumerate(chart) if bar.final_hook}
    if not last:
        return []
    lanes = {}
    for part in ("melody", "counter", "chords"):
        indices = last if part != "counter" else last | {min(last)-1, max(last)+1}
        lanes[part] = {i: [] for i in indices}
        for t,d,m,v in score[part]:
            i = int(t//16)
            if i in indices:
                lanes[part][i].append((t%16,d,m,v))
    phrases = {}
    open_chords = []
    high_answers = []
    seed = plan["design"]["motif"]
    for i in sorted(last - solos):
        bar, chord, parts = chart[i]
        if not {"chords", "melody", "counter"} <= parts or not lanes["melody"][i]:
            continue
        other = lanes["counter"]
        nearby = [(t+(k-i)*16,d,m,v) for k in (i-1,i,i+1) for t,d,m,v in other.get(k, ())]
        keys = {m for _,_,m,_ in lanes["chords"][i]}
        players = bar, chord, lanes["melody"][i], other[i], keys, nearby
        choice = _phrase(plan, *players)
        if choice:
            weight, notes = choice
            # Let the answer change position when the second four arrive.
            preferred = (seed + 2*bar.phrase) % 4
            weight += .65*(bar.i % 4 == preferred) + .35*bar.last
            phrases.setdefault(bar.phrase, []).append((weight, i, notes))
        elif len(chord) == 3 and not any((n-k) % 12 in (3,4) for n in chord for k in chord):
            open_chords.append((i, players))
        elif plan["sounds"]["counter"] in ("live:glass", "live:ocarina"):
            high_answers.append((i, players))
    if not phrases:
        for i, players in open_chords:
            choice = _phrase(plan, *players, suspended=True)
            if choice:
                weight, notes = choice
                phrases.setdefault(0, []).append((weight, i, notes))
    if not phrases:
        # A guitar can carry the whole refrain below middle C. Let a high
        # instrument play a third one octave up, inside its recorded range.
        for i, players in high_answers:
            choice = _phrase(plan, *players, wide=True)
            if choice:
                weight, notes = choice
                phrases.setdefault(0, []).append((weight, i, notes))
    previous = -2
    overdub = []
    for group in phrases.values():
        possible = [item for item in group if item[1] > previous+1]
        if possible:
            _, previous, notes = max(possible)
            overdub.extend((previous*16+t,d,m,v) for t,d,m,v in notes)
    return overdub
