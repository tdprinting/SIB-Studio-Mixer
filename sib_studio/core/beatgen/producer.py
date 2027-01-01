"""Offline composition search. Compare note plans before spending time synthesizing one."""
from __future__ import annotations

import random

from . import engine, theory, sounds, variation, motion, hook_harmony
from .brain import melody_features


class _HookScore(dict):
    """The editable excerpt, plus the song clock needed to hear its players."""

    def __init__(self, score, start, width, verse):
        spans = [(start, width)]
        if verse is not None:
            spans.append((verse, 64))
        super().__init__(engine.arrangement.excerpt(score, spans))
        self.source = score
        self.start = start
        self.verse = verse


def _played_hook(plan, score, width):
    """Use the same attack order and player histories as a regional audition.

    Playing the sliced notes as a fresh loop changes bow entrances, guitar
    gates and sung replies. Keep the original score for counting rests and
    finding repeated gestures; use the heard intervals for vertical harmony.
    """
    from . import performance
    source = getattr(score, "source", score)
    start = getattr(score, "start", 0)
    heard = {}
    muted = engine.refrain.muted_layers(plan)
    for part in ("melody", "counter", "chords", "bass"):
        written = source[part]
        first = sum(n[0] < start for n in written) if start else 0
        # The singer must perform the complete line before we mute a layer.
        # Removing a syllable first would change the timing of later attacks.
        vocals = part == "counter" and muted
        count = (sum(n[0] < start+width for n in written)-first if vocals
                 else sum(n[0] < width for n in score[part]))
        line = heard[part] = []
        if not count:
            continue
        notes, swing, _ = performance.perform(plan, part, written)
        for t, d, key, velocity, *role in notes[first:first+count]:
            if vocals and role and engine.refrain.layer(role[0]) in muted:
                continue
            onset = engine.D.apply_swing(t, swing)-start
            end = min(width, onset+d)
            if end > max(0., onset):
                line.append((max(0., onset), end, key, velocity))
    return heard


def _harmonic_cost(plan, score, width, *, heard=None):
    """Favor a clear hook over held clashes, keeping fast passing notes free."""
    if not engine.songcraft.active(plan):
        return _clashes(score, width)
    rows = heard if heard is not None else _played_hook(plan, score, width)
    minimum = max(1.2, .165*plan["bpm"]/15.)
    cost = 0.
    for solo in ("melody", "counter"):
        for t, end, pitch, velocity in rows[solo]:
            if velocity < 40:
                continue
            for support in ("chords", "bass"):
                for u, stop, key, level in rows[support]:
                    if u >= end:
                        break
                    if stop <= t or level < 40:
                        continue
                    duration = min(end, stop)-max(t, u)
                    distance = abs(pitch-key)
                    # A damped string in a grip is less likely to bury the
                    # tune than an equally loud sustained key in its register.
                    weight = min(1., level/velocity)
                    if support == "bass":
                        # A brief ninth over an approaching root is normal.
                        if distance % 12 == 1 and duration > minimum+.6:
                            cost += .6*weight*duration
                    elif distance in (1, 13) and duration > minimum:
                        cost += (1.5 if distance == 1 else 1.)*weight*duration
                    elif not distance and abs(t-u) < .28:
                        cost += weight*min(2., duration)
    return cost*64/width


def _clashes(score, length):
    """Sustained seconds and unison attacks in the same register as the hook."""
    hook = [(t,d,m) for part in ("melody", "counter")
            for t,d,m,v in score.get(part, ()) if t < length]
    accompaniment = [(t,d,m) for t,d,m,v in score["chords"] if t < length]
    # A brief passing tone is fine. A long minor second against the same
    # register, or repeated unison attacks, can hide the whole topline.
    overlap = 0.
    for t,d,m in hook:
        for u,w,k in accompaniment:
            if u>=t+d:
                break
            held = min(t+d,u+w)-max(t,u)
            if held>.9 and abs(m-k)==1:
                overlap += held
            if held > 0 and m==k and abs(t-u)<.28:
                overlap += min(2.,held)
    return overlap*64/length


def _ensemble_fit(score, verse=64, *, lead_in_verse=False, overlap=None, omit=(), lock=None):
    """Measure the played hook and the opening four bars of the verse."""
    if overlap is None:
        overlap = _clashes(score, verse)
    # Favor a clear entry into the verse and room for a line of vocals.
    track = score["counter"] if lead_in_verse and hasattr(score["counter"], "roles") else score["melody"]
    lead_time = sum(d for t,d,*_ in track if verse <= t < verse+64)
    foundation = {int(t//16) for t,*_ in score["chords"] if verse <= t < verse+64}
    kicks = {round(t) for t,voice,_ in score["drums"] if voice=="kick"}
    if lock is None:
        bass = [round(t) for t,*_ in score["bass"]]
        lock = sum(t in kicks for t in bass)/max(1,len(bass))
    # A melody-led instrumental benefits from a complete four-bar sentence.
    # A backing beat should leave the first line clear for the person recording.
    excess = abs(lead_time-34) if lead_in_verse else max(0., lead_time-23)
    if getattr(score, "verse", 0) is None:
        excess = 0.
    missing_entry = "drums" not in omit and getattr(score, "verse", 0) is not None and verse not in kicks
    return (.25*lock + .1*len(foundation) - .07*overlap
            - .035*excess - .22*int(missing_entry))


def _preview(plan, *, ranking=False):
    """Rate the audible excerpt while retaining the unmuted performance clock."""
    score, width = _written_preview(plan, ranking=ranking)
    if engine.refrain.muted_layers(plan):
        if not isinstance(score, _HookScore):
            score = _HookScore(score, 0, 128 if plan["length"] == "loop8" else 64, None)
        written = score["counter"]
        active = engine.singing.Score()
        active.extend(engine.refrain.audible(plan, written))
        roles = getattr(written, "roles", {})
        active.roles.update({(t,m): roles.get((t,m), "lead") for t,d,m,v in active})
        score["counter"] = active
    return score, width


def _written_preview(plan, *, ranking=False):
    """Return the performed excerpt and the verse offset, or zero for a loop."""
    clip = engine.balance.active(plan) and (plan.get("sketch") or {}).get("follow")
    design = plan.get("design") or {}
    omitted = design.get("omit_parts") or design.get("section_parts") or design.get("omit_hits")
    counted = design.get("section_lengths")
    # A studio arrangement can move kicks in the hook even without an
    # interplay player. A fresh loop would remember a different groove.
    focused = engine.song_lead.active(plan)
    studio_song = (design.get("studio_pocket") == 1 or focused) and plan["length"] not in ("loop", "loop8")
    supported = (engine.interplay.supported(plan) or engine.songcraft.active(plan)
                 or studio_song or focused or clip or omitted) and not plan.get("custom_sections")
    if supported and plan["length"] in ("loop", "loop8"):
        return engine.arrange(plan)[0], 0
    audit = (supported or (plan.get("length") == "auto_song" and not plan.get("custom_sections")
             and not plan.get("reference") and plan["style"] == "country"))
    if not audit:
        loop = dict(plan, length="loop", loop_bars=4, custom_sections=None)
        return engine.arrange(loop)[0], 0

    # Slice *after* scoring. Truncating the sections before scoring would
    # turn bar four into a fake transition and change the kick and pickup.
    starts = {}
    cursor = 0
    sections = engine.sections(plan)
    for name, bars, *_ in sections:
        starts.setdefault(name, cursor)
        cursor += 16*bars
    if "Hook" not in starts or ("Verse" not in starts and not omitted):
        score, _ = engine.arrange(plan)
        return engine.arrangement.excerpt(score, [(0, 64)]), 0
    # A four-bar teaser can omit the answer and the pickup into the verse.
    # Use the same complete exchange as the piano roll, including bars 5–8.
    hook, length = starts["Hook"], 64
    if supported and (omitted or counted or studio_song):
        # An omitted lead cannot satisfy hook_start's two-player condition.
        # Match the fullest available passage in the comparison player.
        from . import compare
        choices = compare.passages(plan)
        if "Hook" in choices:
            hook = choices["Hook"][0]
            length = 128 if "Hook ending" in choices else 64
    elif supported:
        replies = engine.interplay.active(plan, "replies") or engine.songcraft.active(plan)
        for bars in (8, 4):
            exchange = engine.arrangement.hook_start(sections, bars, replies)
            if exchange is not None:
                hook, length = exchange, 16*bars
                break
    verse = starts.get("Verse")
    score = _ranking_score(plan, sections, hook, length, verse) if ranking else None
    if score is None:
        score, _ = engine.arrange(plan)
    return _HookScore(score, hook, length, verse), length


def _ranking_score(plan, sections, hook, length, verse):
    """Write the whole history and the next phrase for an automatic candidate.

    Only the comparison bars are rated. A sparse player's next entrance can
    set a repeated note's articulation across a long rest. Include that
    entrance, and keep the full form for guests and hand-edited material.
    """
    from . import performance
    design = plan.get("design") or {}
    if (verse is None or plan["length"] != "auto_song" or not engine.songcraft.active(plan)
            or plan.get("edited_parts") or plan.get("custom_sections") or design.get("omit_parts")
            or design.get("section_parts") or design.get("player_edits")
            or (plan.get("rhythm") or {}).get("hook_edits") or engine.songcraft.active(plan, "trade_leads")):
        return None
    stop = hook + length
    through = max(stop, verse+64)//16 + 4
    # Use the actual section masks: a switched verse can follow a bass-free
    # break, and a mallet reply can sit out a whole verse. Find their next
    # possible phrase before writing anything, so we rarely have to redo it.
    sensitive = {part for part in ("bass", "chords", "melody", "counter")
                 if performance.needs_next_pitch(plan, part)}
    waiting = sensitive.copy()
    cursor = 0
    for _, size, _, parts in sections:
        end = cursor + size
        if waiting and end > stop//16:
            entering = waiting.intersection(parts)
            if "melody" in waiting and "melody_soft" in parts:
                entering.add("melody")
            if entering:
                through = max(through, min(end, max(cursor, stop//16)+4))
                waiting -= entering
        cursor = end
    if through+4 >= cursor:
        return None
    score, _ = engine.arrangement.score(plan, sections, through_bar=through)
    for part in sensitive:
        # The part may be present in the mask but silent in the phrase.
        line = score[part]
        if line and hook <= line[-1][0] < stop:
            return None
    return score


def _crowding(events, window):
    """Penalize repeated stacks of independent attacks, especially under a pickup.

    Count one gesture for a strum, harmony or pair of voices. The bass and
    kick can lock without being penalized for sharing the same beat.
    """
    stacks = {}
    for part in ("drums", "bass", "chords", "melody", "counter"):
        for row in events[part]:
            t = row[0]
            if t >= window or row[2 if part=="drums" else 3] < 45:
                continue
            role = row[1] if part == "drums" else part
            stacks.setdefault(round(t), set()).add("bass" if role == "kick" else role)
    cost = sum(max(0, len(parts) - (4 if t%4 == 0 else 3))**2 for t,parts in stacks.items())
    return cost*16/window


def _melodic_intervals(melody, roles):
    """Two singers trading lines are free to use different registers."""
    gaps = [abs(a[2]-b[2]) if roles.get((a[0], a[2])) == roles.get((b[0], b[2])) else None
            for a, b in zip(melody, melody[1:])]
    triples = sum(a == b == 0 for a, b in zip(gaps, gaps[1:]))
    return [distance for distance in gaps if distance is not None], triples


def _hook_fit(plan, melody, answers, width):
    """Rate the whole performed exchange, including the return in bars five to eight."""
    if not melody:
        return -2.
    swing = engine.D.swing_for(plan)
    def spans(notes):
        return [(engine.D.apply_swing(t, swing), d, m) for t,d,m,_ in notes if t < width]
    lead, reply = spans(melody), spans(answers)
    clashes = 0.
    answered = set()
    for t, d, pitch in reply:
        # A supporting third under a sustained note is welcome. An independent
        # attack in unison or a semitone away can obscure the actual tune.
        clear = True
        for u, w, m in lead:
            if u >= t+d:
                break
            held = min(u+w, t+d)-max(u,t)
            if held <= .08:
                continue
            clear = False
            if abs(pitch-m) <= 1:
                clashes += min(4., held)
            if abs(t-u) < .35:
                clashes += 1.
        if clear:
            answered.add(int(t//32))
    # Reusing a short opening gesture establishes the hook; a different
    # cadence or an early release keeps it from looping unchanged.
    phrases = [tuple((round(t%32, 1), round(d, 1), m) for t,d,m,_ in melody if t//32 == i)
               for i in range(width//32)]
    a = phrases[0]
    score = -.19*clashes*64/width
    if len(phrases) >= 4 and a:
        recalls = sum(bool(p) and p[0][0] == a[0][0] and abs(p[0][2]-a[0][2]) <= 5 for p in phrases[1:])
        score += .26*min(2, recalls)
        if phrases[:2] == phrases[2:4]:
            score -= .9
        elif phrases[1] and phrases[3] and phrases[1][-1] != phrases[3][-1]:
            score += .32
    if plan.get("take") != "Space" and plan.get("density") != "open":
        score += .19 * min(2, len(answered))
        score -= .35 * sum(not p for p in phrases)
    return score


def _pocket_fit(kicks, bass, width):
    """One convincing low accent can carry a bar through several kicks.

    Score a shared attack, an anticipation that reaches the kick, or a held
    pedal underneath it. Passing notes need no matching drum. Count the
    strongest offbeat per bar fully and give a second accent less weight.
    """
    bars = width // 16
    anchors = {}
    sync = [(0., 0.)] * bars
    for t, velocity in kicks:
        bar = int(t // 16)
        weight = min(1., velocity / 100.)
        if abs(t - 4*round(t / 4)) > .2:
            first, second = sync[bar]
            sync[bar] = max(first, weight), max(second, min(first, weight))
        support = 0.
        for u, duration, _, level, *_ in bass:
            if u > t + .2:
                break
            if abs(t-u) <= .2:
                fit = 1.
            elif u + duration > t:
                fit = .9 if t-u <= 1.1 else .7
            else:
                continue
            support = max(support, fit * min(1., level / 90.))
        anchors[bar] = max(anchors.get(bar, 0.), weight * support)
    bounce = sum(first + .25*second for first, second in sync) / bars
    return sum(anchors.values()) / max(1, len(anchors)), bounce


def _written_pocket(plan):
    design = plan.get("design") or {}
    return engine.song_flow.mode(plan) or design.get("rap_pocket") or design.get("bass_pocket")


def _foundation(plan, score, width):
    """Rank backing parts directly when both foreground players are absent."""
    bars = width//16
    kick = {t for t, name, _ in score["drums"] if name == "kick" and t < width}
    bass = [n for n in score["bass"] if n[0] < width]
    low = {n[0] for n in bass}
    chords = {round(t) for t, *_ in score["chords"] if t < width}
    attacks = kick or low or chords or {round(t) for t, _, _ in score["drums"] if t < width}
    if not attacks:
        return -10., 0., 0.
    cells = [tuple(sorted(t % 16 for t in attacks if t//16 == i)) for i in range(bars)]
    coverage = sum(n[1] for n in bass)/width
    if kick and _written_pocket(plan):
        lock, bounce = _pocket_fit([(t, v) for t, k, v in score["drums"] if k == "kick" and t < width],
                                   bass, width)
    else:
        bounce = sum(t % 4 != 0 for t in attacks)/bars
        lock = len(low & kick)/len(low) if low and kick else 0.
    # Reward an accent that comes back and a different two-bar answer.
    # A sustained chord bed can have a single attack per measure.
    pulse = sum(0 in cell for cell in cells)/bars
    phrasing = .4*(cells[0] == cells[2]) + .5*(cells[1] != cells[3])
    variety = .25*min(3, len(set(cells)))
    touch = len({(round(t), k) for t, k, v in score["drums"] if t < width and v >= 46})
    occupancy = .55*coverage + .45*min(1., (touch+len(chords))/width)
    cost = abs(coverage-.55) if low else 0.
    return lock+pulse+phrasing+variety+.4*min(1., bounce)-cost, occupancy, bounce


def _space_between(score, start, length):
    """Measure the longest uninterrupted breath per bar and simultaneous parts.

    Count an arpeggio spread across the beat, but treat a piano grip as one
    entrance. Listen for rests in the band even when the melody is sparse.
    """
    ticks = int(length * 2)
    masks = [0] * ticks
    attacks = set()
    for bit, part in enumerate(("melody", "counter", "chords")):
        for t, duration, _, velocity, *_ in score[part]:
            if t < start or t >= start+length or velocity < 30:
                continue
            i = round((t-start)*2)
            attacks.add(round(t-start))
            for j in range(i, min(ticks, round((t-start+duration)*2))):
                masks[j] |= 1 << bit
    longest = []
    for i in range(0, ticks, 32):
        run = top = 0
        for active in masks[i:i+32]:
            run = 0 if active else run+1
            top = max(top, run)
        longest.append(top/2)
    stacks = sum(bool(v & (v-1)) for v in masks)/ticks
    return sum(longest)/len(longest), stacks, 16*len(attacks)/length


def _phrase_fit(plan, heard, melody, kicks, bass, *, lean):
    """Small tie-breaks for a connected gesture and an audible shared accent.

    Use the actual releases to distinguish a handoff from two separate
    phrases. A single link is enough. More notes don't earn more points.
    """
    unit = plan["bpm"]/15.
    foreground = sorted((t, end, m, part) for part in ("melody", "counter")
                        for t, end, m, v in heard[part] if v >= 42)
    reply = link = 0.
    for (t, end, m, voice), (u, _, note, next_voice) in zip(foreground, foreground[1:]):
        gap, distance = u-end, abs(m-note)
        if not -.02*unit <= gap <= .35*unit:
            continue
        if voice != next_voice:
            if distance >= 10:
                reply -= .18
            elif 0 < distance <= 5:
                link = max(link, .13)
        elif voice == "melody" and 0 < distance <= 2 and u-t <= 4.4:
            # A single stepwise connection can carry the tune over a
            # bar line. Keep long breaths free for sparse takes.
            link = max(link, .21 if int((t+.18)//16) != int((u+.18)//16) else .13)
    fit = link + max(-.45, reply)
    # Score the actual jump out of the last pickup, not the distance
    # between two theoretical chord roots. Keep octave answers and slides.
    breaks = sum(1 for a, b in zip(bass, bass[1:])
                 if b[0]-a[0]-a[1] <= 8 and abs(b[2]-a[2]) >= 10 and abs(b[2]-a[2]) != 12
                 and a[4] is None and b[4] is None)
    fit -= .15*min(3, breaks)
    # Country shuffles and train beats leave the upbeat to the brush,
    # snare or guitar. The kick is free to mark the alternating bass.
    country = engine.country.enabled(plan)
    if not lean and kicks and (not country or country == "trap"):
        sync = [t for t, d, *_ in melody if 2 <= t % 16 <= 13 and t % 4 and d >= 1.4]
        strong = [t for t, v in kicks if v >= 58]
        if len(sync) >= 2 and any(abs(t-u) < .22 for t in sync for u in strong):
            fit += .21
    return fit


def _song_fit(plan, score, width, verse, melody, answers, singers, omit):
    """Prefer a memorable two-bar rhythm, a clear answer, and room to rap."""
    bars = width//16
    lines = [{} for _ in range(bars)]
    feet = [set() for _ in range(bars)]
    for t, _, m, *_ in melody:
        if 0 <= t < width:
            lines[int(t//16)][round(t%16*2)] = m
    kicks = [(t, v) for t, key, v in score["drums"] if 0 <= t < width and key == "kick"]
    for t, v in kicks:
        if v >= 45:
            feet[int(t//16)].add(round(t%16*2))
    # A change of bass may ask for another melody pitch. Returning in
    # exactly the right place has more weight than copying every pitch.
    def repeat(rows):
        pairs = [(set(a), set(b)) for a, b in zip(rows, rows[2:]) if a or b]
        return sum(len(a & b)/len(a | b) for a, b in pairs)/max(1, len(pairs))
    anchored = [abs(a[t] - b[t]) for a, b in zip(lines, lines[2:]) for t in a.keys() & b.keys()]
    return_pitch = sum(1 if j == 0 else .6 if j <= 2 else 0 for j in anchored)/max(1, len(anchored))
    jumps, triples = _melodic_intervals(melody, singers)
    walk = sum(0 < j <= 5 for j in jumps)/max(1, len(jumps))
    span = max(n[2] for n in melody) - min(n[2] for n in melody)
    if not span:
        return_pitch = 0.
    phrase = .68*repeat(lines) + .43*return_pitch + .53*walk + .32*(3 <= span <= 12)
    phrase -= .14*sum(j >= 9 for j in jumps) + .23*triples + .4*(span == 0)
    # Identical bar after identical bar makes a great riff disappear.
    if len({tuple(sorted(row.items())) for row in lines}) == 1:
        phrase -= .85
    upper = {round(t*2) for t, *_ in melody}
    low = {round(t*2) for t, _ in kicks}
    if upper & low and upper - low:
        phrase += .25
    bass = [note for note in score["bass"] if 0 <= note[0] < width]
    lock, bounce = _pocket_fit(kicks, bass, width)
    rhythm = .57*repeat(feet) + .30*min(1., bounce)
    if "bass" not in omit and "drums" not in omit and kicks:
        rhythm += .58*lock - .24*max(0, len(kicks)/bars-3)
    # Compare the *played* players, including the actual piano register
    # after a guitar handover. Silent but assigned sounds add no points.
    lean = plan["density"] == "open" or plan.get("take") == "Space" or plan["design"].get("lean")
    heard = None
    if (plan["design"].get("voice_leading") == 1 and engine.songcraft.active(plan)
            and not plan.get("vocal_hook") and not plan.get("edited_parts")
            and not {"bass", "drums", "melody"}.intersection(omit)):
        heard = _played_hook(plan, score, width)
        phrase += _phrase_fit(plan, heard, melody, kicks, bass, lean=lean)
    overlap = _harmonic_cost(plan, score, width, heard=heard)
    silence, stacked, entrances = _space_between(score, 0, width)
    space = sum(n[1] for n in melody)/width
    other = sum(n[1] for n in answers)/width
    center = .46 if singers else .23 if lean else .33 if plan["vocal_pocket"] else .42
    crowd = .12*max(0, entrances-(4 if plan["bpm"] > 120 else 5)) + .76*max(0, stacked-.22)
    room = .08*min(silence, 4) - crowd - 1.9*abs(space-center)
    room -= .62*max(0, other-.08)
    if verse and getattr(score, "verse", None) is not None:
        carry = engine.songcraft.active(plan, "verse_lead") or engine.songcraft.active(plan, "verse_theme")
        room += _ensemble_fit(score, verse, lead_in_verse=carry, overlap=overlap, omit=omit, lock=lock)
        if not carry:
            rest, layers, strikes = _space_between(score, verse, 64)
            room += .04*min(rest, 6) - .7*max(0, layers-.13) - .08*max(0, strikes-3)
    else:
        room -= .07*overlap
    return phrase + rhythm + room, space + .6*other + .2*stacked, min(1.25, bounce)


def _features(plan, *, preview=None):
    melody, answer = plan["melody"], plan["counter"]
    bars = plan["loop_bars"]
    window = 64
    singers = {}
    omit = () if plan.get("custom_sections") else (plan.get("design") or {}).get("omit_parts", ())
    if plan.get("rhythm"):
        ev, verse = _preview(plan) if preview is None else preview
        if verse:
            window = verse
        elif (plan["length"] == "loop8" and not plan.get("custom_sections")
                and (engine.interplay.supported(plan) or engine.songcraft.active(plan)
                     or engine.song_lead.active(plan) or (plan.get("sketch") or {}).get("follow"))):
            window = 128
        if not plan.get("custom_sections") and (plan.get("design") or {}).get("section_parts"):
            omit = {part for part in engine.PARTS if not any(t < window for t, *_ in ev[part])}
        if (plan.get("sketch") or {}).get("follow") and engine.balance.active(plan):
            # The imported line is fixed. Rate the part that will actually
            # answer it, including rests, rather than a discarded draft.
            answer = [n for n in ev["counter"] if n[0] < window]
            melody = [n for n in melody if n[0] < window]
            bars = window//16
        if (omit or engine.song_lead.active(plan) or engine.interplay.active(plan, "replies") or engine.songcraft.active(plan)
                or engine.songcraft.active(plan, "open_hook")):
            # When the singers take the hook, the generated guitar is a reply.
            # Do not count parallel harmony parts as extra melodic leaps.
            front = [n for n in ev["melody"] if n[0] < window]
            other = [n for n in ev["counter"] if n[0] < window]
            if engine.voices.active(plan) and plan["vocal_hook"]["mode"] in engine.singing.MELODIC:
                roles = getattr(ev["counter"], "roles", {})
                solos = [n for n in other if roles.get((n[0], n[2]), "lead") in ("lead", "reply")]
                if solos:
                    front, other = solos, front
                    singers = roles
            if not front and (omit or engine.song_lead.active(plan) or engine.refrain.muted_layers(plan)):
                if not other:
                    return _foundation(plan, ev, window)
                front, other = other, []
            if front:
                melody, answer, bars = front, other, window//16
    pitches = [note[2] for note in melody]
    if not pitches:
        return -10., 0., 0.
    if plan.get("rhythm") and engine.song_lead.active(plan):
        return _song_fit(plan, ev, window, verse, melody, answer, singers, omit)
    jumps, triples = _melodic_intervals(melody, singers)
    # Favor short motifs with a distinctive interval, breathing room and some variation.
    repeated = sum(a == 0 for a in jumps) / max(1, len(jumps))
    motion = sum(1 <= a <= 5 for a in jumps) / max(1, len(jumps))
    leaps = sum(a > 9 for a in jumps)
    distinct = len(set(pitches))
    pocket = _written_pocket(plan)
    # A sustained call and a busier swung reply can have different useful
    # ranges. Don't push both toward exactly six notes spanning a minor 7th.
    tolerance = 2 if pocket else 0
    phrasing = (motion - repeated - .3 * leaps - .12 * max(0, abs(distinct - 6) - tolerance)
                - .15 * max(0, abs(max(pitches) - min(pitches) - 10) - tolerance))
    # Reward a recognizable opening contour with a different answer. A pitch
    # change alone doesn't fix repeating the same cadence every other bar.
    lines = [[(s%16,m) for s,d,m,v in melody if s//16==i] for i in range(4)]
    def contour(line):
        return [(b>a)-(b<a) for (_,a),(_,b) in zip(line,line[1:])]
    a,b = contour(lines[0]),contour(lines[2])
    phrasing += .4 * sum(x == y for x,y in zip(a,b)) / max(1,len(a))
    phrasing += .35 * ([s for s,_ in lines[1]] != [s for s,_ in lines[3]])
    phrasing -= .34 * triples
    phrasing -= .18 * sum(j >= 7 for j in jumps)
    # Penalize relentless note coverage and unison clutter, especially with vocals.
    space = sum(n[1] for n in melody) / (bars * 16)
    shadow = sum(n[1] for n in answer) / (bars * 16)
    occupancy = space + .6 * shadow
    groove = 0.
    cells = [tuple(row) for row in plan["kick_by_bar"]]
    if plan.get("rhythm"):
        # Audition the written rhythm before rendering any sound. A useful
        # pocket has shared accents, space after the low notes and a reply.
        kicks = [(s, level) for s, name, level in ev["drums"] if name == "kick" and s < window]
        attacks = [s for s, _ in kicks]
        bass = [note for note in ev["bass"] if note[0]<window]
        lock = None
        if pocket and kicks:
            lock, sync = _pocket_fit(kicks, bass, window)
        if verse:
            carry = engine.songcraft.active(plan, "verse_lead") or engine.songcraft.active(plan, "verse_theme")
            groove += _ensemble_fit(ev, verse, lead_in_verse=carry,
                                    overlap=_harmonic_cost(plan, ev, window), omit=omit, lock=lock)
        elif engine.interplay.supported(plan) or engine.songcraft.active(plan):
            groove -= .07 * _harmonic_cost(plan, ev, window)
        if engine.songcraft.active(plan):
            phrasing += _hook_fit(plan, melody, answer, window)
        if (plan.get("design") or {}).get("phrase_development") == 1:
            from . import phrase_development
            phrasing += phrase_development.contrast(plan, ev, window)
        if engine.balance.active(plan):
            penalty = .46 if plan["density"] == "open" or plan.get("take") == "Space" else .19
            groove -= penalty * _crowding(ev, window)
        no_kick = not attacks and ((plan.get("design") or {}).get("section_parts")
                                   or "kick" in (plan.get("design") or {}).get("omit_hits", ()))
        if "drums" in omit or no_kick:
            attacks = [n[0] for n in bass]
        coverage = sum(n[1] for n in bass)/window
        cells = [tuple(round(t%16,2) for t in attacks if b*16<=t<(b+1)*16) for b in range(window//16)]
        if (plan.get("design") or {}).get("phrasing")==2:
            # A hummable hook shares an accent with the rhythm section,
            # then sings through some kicks and answers others in the gaps.
            onsets = {s for s,*_ in melody if s<window}
            shared = {s for s in attacks if s%16 and s in onsets}
            phrasing += .25*bool(shared) + .20*bool(onsets-set(attacks))
            phrasing += .6*sum(0<j<=2 for j in jumps)/max(1,len(jumps))
        return_hits = set(cells[0]).intersection(cells[2]) - {0}
        groove += .28*bool(return_hits)
        if "bass" not in omit:
            if pocket:
                if lock is not None and "drums" not in omit:
                    groove -= .65 * (1.-lock)
                # The floating pedal intentionally rings through a response.
                center = .76 if pocket == "float" and plan["rhythm"]["sub"] else .56
                groove -= .65 * max(0., abs(coverage-center)-.1)
            else:
                if "drums" not in omit and not no_kick:
                    target = .36 if plan["style"]=="jersey" else .72 if plan["rhythm"]["sub"] else .79
                    groove -= .9*abs(len(bass)/max(1,len(attacks))-target)
                groove -= .65*abs(coverage-.56)
        groove -= .5*(bool(attacks) and len(set(cells))==1 and plan["style"] not in ("latin_trap","jersey"))
        if lock is None:
            sync = sum(t%4!=0 for t in attacks)/len(cells)
        bounce = sync + .4*(1-coverage)
    else:
        bounce = sum(t%4!=0 for row in cells for t in row)/max(1,len(cells))
    count = sum(map(len,cells))/max(1,len(cells))
    variety = [abs(len(set(cells[i:i+4]))-2) for i in range(0, len(cells), 4)]
    groove += min(1.,bounce) - .25*sum(variety)/max(1,len(variety)) - .2*max(0,count-4.25)
    contrast = len({plan["sounds"][k] for k in ("melody", "chords", "counter") if k not in omit})
    target = .31 if engine.songcraft.active(plan, "open_hook") else .59 if plan["vocal_pocket"] else .78
    score = phrasing + groove + .45 * contrast - 2 * abs(occupancy - target)
    return score, occupancy, bounce


def _bounce_backbeat(plan):
    """Open an extra mic only when it adds a different recorded sound."""
    if not engine.song_lead.active(plan) or plan["style"] not in ("trap", "melodic_trap"):
        return "hooks"
    if plan["rhythm"].get("soft_snare"):
        return "written"
    kit = plan["sounds"]["drums"]
    if kit == "kit:crossstick" or (kit == "kit:softroom" and plan["energy"] < .9):
        return "snare"
    if kit in ("kit:nightwire", "kit:dustcut") and plan["energy"] >= 1.05:
        return "hooks"
    # On Dry Room the clap pad is a side stick until the stack forces a
    # generic palm sample. Preserve the kit's own articulation and replies.
    return "written"


def _take(draft, label):
    """Prepare the actual performance before ranking it against other takes."""
    p = engine.arrangement.rnb_take(dict(draft, take=label), label)
    if engine.beat_switch.available(p) and not engine.beat_switch.span(p):
        # Compare three ways back into the hook. A count in the request
        # takes precedence across all three performances.
        p = engine.beat_switch.change(p, {"Hook": 4, "Space": 8, "Bounce": "verse"}[label])
    if (label == "Bounce" and (p.get("design") or {}).get("backbeat") == "written"
            and p["density"] != "original" and engine.backbeat.available(p)
            and not engine.backbeat.request(p.get("idea")) and p.get("palette") == "session"):
        p = engine.backbeat.change(p, _bounce_backbeat(p))
    if ("sub_voice" in (p.get("design") or {}) and engine.sub_bass.supported(p)
            and not engine.sub_bass.request(p.get("idea"))[0]):
        # Leave a sustained foundation under Space and articulate the extra
        # pickups in Bounce. A requested bass sound is shared across takes.
        if label in ("Space", "Bounce"):
            p = engine.sub_bass.change(p, tone="round" if label == "Space" else "punch")
    if (label == "Space" and not engine.song_lead.active(p) and "melody" not in p.get("edited_parts", ())
            and not engine.reinterpret.active(p) and not p.get("songbook")):
        # Leave beat four of each answer free for the artist.
        if engine.songcraft.active(p, "hook_harmony") and not hook_harmony.request(p.get("idea")):
            p = engine.songcraft.change(p, "hook_harmony", False)
        # The held rap answer can be a single entrance right on the clap.
        # Keep that entrance; the player will damp it before beat four.
        delayed = bool(p.get("rap")) and engine.beat_switch.reprise(p)
        p["melody"] = [n for n in p["melody"] if n[0] % 32 < 24 or delayed and n[0] % 32 == 24]
        p["melody"] = engine.interplay.space_melody(p)
        if not engine.voices.active(p) and "counter" not in p.get("edited_parts", ()):
            p["counter"] = [n for n in p["counter"] if n[0] % 32 >= 24]
            if not p["counter"]:
                p["counter"] = theory.counter_melody(
                    p["root"], p["scale"], p["progression"], p["loop_bars"], p["melody"],
                    theory.new_rng(p["seed"]), style=p["style"])
        if "bass_cues" in (p.get("design") or {}):
            p["design"] = dict(p["design"], bass_cues=engine.after_hours.suspension_cues(p))
    elif label == "Bounce" and "bass" not in p.get("edited_parts", ()):
        for part in ("bass", "bass_verse"):
            p[part] = [(s, round(d * .76, 3) if g is None else d, m, min(127, v + (8 if s % 4 else 0)), g)
                       for s, d, m, v, g in p[part]]
    return p


def _best_take(scores, flows, used, *, tolerance=.8):
    """Prefer a new flow only while the alternative is competitive."""
    best = max(range(len(scores)), key=scores.__getitem__)
    if flows[best] in used:
        fresh = [i for i, flow in enumerate(flows) if flow not in used]
        if fresh:
            alternative = max(fresh, key=scores.__getitem__)
            if scores[alternative] >= scores[best] - tolerance:
                return alternative
    return best


def _audition_style(plan):
    if (plan.get("design") or {}).get("auto_country_band") == 1:
        return engine.country.enabled(plan)
    return engine.song_flow.mode(plan)


def shortlist(*, seed=None, cancel=None, director=None, **options):
    """Return three editable variations with shared tempo, style and tonality."""
    rng = random.Random(seed)
    options.setdefault("flow", "auto")
    options.setdefault("beat_vocals", False)
    drafts = []
    for i in range(12):
        if cancel and cancel():
            raise InterruptedError
        p = engine.make_plan(seed=rng.randrange(1, 10**9), **options)
        for part, sid in p["sounds"].items():
            if part not in (options.get("sounds") or {}):
                p["sounds"][part] = sounds.portable_sound(sid, part)
        if not i:
            options.update({key: p[key] for key in ("style", "mood", "bpm", "root", "scale")})
            if p.get("direction"):
                options["direction"] = p["direction"]
        drafts.append(director.draft(p) if director else p)
    brain = options.get("brain")
    # A requested atmosphere is a small preference for the opening take,
    # not a requirement to keep all three performances in the same flow.
    preferred = (engine.rap.atmosphere(options.get("idea"))
                 if options.get("flow") in (None, "auto") and not options.get("direction") else None)
    # Read history once. Saving happens only on successful playback preparation.
    recent = list(brain.recent_songs(p["style"])) if brain and hasattr(brain, "recent_songs") else []
    # Within a single three-take comparison, same_lead / same_kit below
    # already hear every selected part. Only consult earlier sessions here.
    bands = [old.get("players") for old in reversed(recent) if isinstance(old, dict)]
    pinned = options.get("sounds") or {}
    chosen = []
    used_fx = []
    for label, rank in (
        ("Hook", lambda score, space, bounce: score),
        ("Space", lambda score, space, bounce: score * .4 - 4 * space),
        ("Bounce", lambda score, space, bounce: score * .5 + bounce),
    ):
        # The sparse and bouncy arrangements change the actual kicks, bass
        # durations, rests and replies. Rate each as it will sound.
        signatures = {}
        def score(p):
            if cancel and cancel():
                raise InterruptedError
            preview = None
            if variation.remembers_comparison(p):
                preview = _preview(p, ranking=True) if p["length"] == "auto_song" else _preview(p)
                features = _features(p, preview=preview)
                signature = variation.signature(p, played=preview[0])
            else:
                features = _features(p)
                signature = variation.signature(p)
            bias = director.match(p, features, preview, chosen) if director else 0.
            signatures[id(p)] = signature
            lead = p["sounds"]["melody"]
            pair = (lead,p["sounds"]["chords"])
            omit = () if p.get("custom_sections") else p["design"].get("omit_parts", ())
            if not p.get("custom_sections") and p["design"].get("section_parts"):
                omit = {part for part in engine.PARTS if not any(t < 64 for t, *_ in preview[0][part])}
            same_pair = not {"melody", "chords"}.intersection(omit) and any(
                (q["sounds"]["melody"],q["sounds"]["chords"])==pair for q in chosen)
            same_lead = "melody" not in omit and any(q["sounds"]["melody"]==lead for q in chosen)
            # A fixed score can sound alike on three different grand pianos.
            # Give the alternate takes a chance to change the articulation.
            similar_lead = (p.get("songbook") is not None and "melody" not in omit
                            and any(engine.ensemble.same_family(lead, q["sounds"]["melody"]) for q in chosen))
            structure = (p.get("design") or {}).get("structure")
            repeated = (p["length"]=="auto_song" and structure and not p.get("custom_sections")
                        and any(q["design"].get("structure")==structure for q in chosen))
            # The comparison opens on four bars. A different final cadence
            # alone will sound like the same progression in that window.
            same_opening = (not p.get("fixed_harmony") and engine.songcraft.active(p) and "chords" not in omit
                            and any(p["progression"][:4] == q["progression"][:4] for q in chosen))
            same_kit = (engine.songcraft.active(p) and "drums" not in omit and "drums" not in (options.get("sounds") or {})
                        and any(p["sounds"]["drums"] == q["sounds"]["drums"] for q in chosen))
            fit = .35 if label == "Hook" and preferred and engine.song_flow.mode(p) == preferred else 0.
            instruments = {k:s for k,s in signature.get("players", {}).items() if not pinned.get(k)}
            color = engine.ensemble.repetition(instruments, bands)
            return (rank(*features) + fit + bias - variation.familiarity(signature, recent) - color - .35*similar_lead
                    - .77*same_pair - .47*same_lead - .58*bool(repeated) - .8*same_opening - .37*same_kit)
        candidates = [_take(draft, label) for draft in drafts]
        used_flows = {_audition_style(q) for q in chosen}
        # Score each performed candidate once. A lone alternate can have a
        # poor answer, masked hook or a near-duplicate in recent history.
        # Within a country session a new band changes the drummer's pulse,
        # guitar hand and bass line. Allow the price of repeating the same
        # lead + chord player and half a kit when looking for a fresh band.
        bands_auto = (candidates[0]["design"].get("auto_country_band") == 1
                      and candidates[0]["design"].get("country_motion") == 1)
        idx = _best_take([score(q) for q in candidates],
                         [_audition_style(q) for q in candidates], used_flows,
                         tolerance=1.43 if bands_auto else .8)
        p = candidates[idx]
        if seed is not None:
            # A draft seed only identifies the underlying performance. Repeating
            # the three-way selection needs the seed that generated all twelve.
            p["session_seed"] = seed
        drafts.pop(idx)
        if p.get("effect"):
            # All three takes get distinct processing. Also avoid the last
            # heard effect on the first choice, even across app restarts.
            avoid = used_fx or [r.get("effect") for r in recent[-2:]]
            if p["effect"]["mode"] in avoid:
                p["effect"] = motion.choose(p,avoid)
            used_fx.append(p["effect"]["mode"])
        signature = signatures[id(p)]
        if signature and p.get("effect"):
            signature["effect"] = p["effect"]["mode"]
        recent.append(signature)
        p["melody_rhythms"], p["melody_steps"] = melody_features(p["melody"], p["root"], p["scale"])
        # A shared key and mood can also give two different recordings
        # the same generated file name. Keep saved project names intact.
        if any(other["title"] == p["title"] for other in chosen):
            p["title"] = f"{p['title']} ({label})"
        chosen.append(p)
    return chosen


def restructure(plan, name):
    """Switch the order of an automatic song without changing its material."""
    design = plan.get("design") or {}
    if (name not in engine.arrangement.STRUCTURES or "structure" not in design
            or plan.get("length")!="auto_song" or plan.get("custom_sections")
            or plan.get("reference")):
        raise ValueError("Choose a structure for an automatic song.")
    if (plan.get("director") or {}).get("form"):
        plan = dict(plan, director={k:v for k,v in plan["director"].items() if k != "form"})
    return dict(plan, design=dict(design,structure=name))


def can_set_intro(plan):
    """The section editor owns custom orders, including an absent opening."""
    return (plan.get("length") == "auto_song" and not plan.get("custom_sections")
            and not (plan.get("reference") or plan.get("sketch") or plan.get("instrument_clip"))
            and plan.get("sounds", {}).get("drums") != "kit:ref"
            and (plan.get("design") or {}).get("harmony_performance") == 1)


def set_intro(plan, bars):
    if not can_set_intro(plan) or bars not in engine.arrangement.INTRO_LENGTHS:
        raise ValueError("Choose an intro for an automatic song.")
    design = dict(plan["design"])
    if bars is None:
        design.pop("intro_length", None)
    else:
        design["intro_length"] = bars
    return dict(plan, design=design)


def set_verses(plan, count):
    """Keep the unused verse's length, switch sound and local rules for an expansion."""
    if not can_set_intro(plan) or count not in engine.arrangement.VERSE_COUNTS:
        raise ValueError("Choose one, two or three verses for an automatic song.")
    design = dict(plan["design"])
    if count == 2:
        design.pop("verse_count", None)
    else:
        design["verse_count"] = count
    return dict(plan, design=design)


def fit_lengths(plan, form):
    """Retain the automatic band when only whole four-bar phrases changed."""
    if not can_set_intro(plan):
        return None
    original = engine.sections(plan)
    if len(form) != len(original):
        return None
    from collections import Counter
    visits = Counter()
    rules = list(plan["design"].get("section_lengths", ()))
    for (role, count, level, parts), (name, size, energy, players) in zip(original, form):
        visits[role] += 1
        if (role, level, parts) != (name, energy, set(players)):
            return None
        if count == size:
            continue
        # The Intro menu handles automatic openings; the full editor also
        # supports nonstandard pickups and custom two-bar sections.
        if role == "Intro" or size not in (4, 8, 12, 16):
            return None
        visit = visits[role]
        rules = [r for r in rules if (r["role"], r["visit"]) != (role, visit)]
        rules.append(dict(role=role, visit=visit, bars=size))
    if rules == plan["design"].get("section_lengths", []):
        return plan
    return dict(plan, design=dict(plan["design"], section_lengths=rules))


def expand(plan, form):
    """Arrange the exact selected pattern, including hand edits and sound choices."""
    if form not in engine.SONG_FORMS or form in ("loop", "loop8"):
        raise ValueError("Select a song arrangement.")
    return dict(plan, length=form, custom_sections=None, writing=1,
                arrangement_seed=plan.get("arrangement_seed", plan["seed"]))


def change_instruments(plan, palette):
    """Recast a saved performance without regenerating any notes, section edits or gains."""
    if engine.voices.active(plan):
        # Recast the hidden instrumental reply while the singer stays on stage.
        hook = plan["vocal_hook"]
        backing = dict(plan, sounds=dict(plan["sounds"], counter=hook["sound"]))
        backing.pop("vocal_hook")
        recast = change_instruments(backing, palette)
        recast["vocal_hook"] = dict(hook, sound=recast["sounds"]["counter"])
        recast["sounds"] = dict(recast["sounds"], counter=engine.voices.VOICE)
        return recast
    if palette == "restore":
        restored = dict(plan)
        settings = restored.pop("_original_sounds", None)
        if settings:
            restored["sounds"], restored["palette"] = settings
        return restored
    if palette not in ("session", "acoustic") or not sounds.session.installed():
        raise ValueError("Recorded instruments are unavailable.")
    idea, _ = engine.beat_switch.split_keys(plan.get("idea"))
    idea, _ = engine.prompt.section_lengths(idea)
    idea, _ = engine.prompt.section_requests(idea)
    pinned = {"drums": "kit:ref"} if plan["sounds"]["drums"] == "kit:ref" else {}
    if engine.country_trap.active(plan):
        pinned["drums"] = plan["sounds"]["drums"]
        pinned["bass"] = sounds.session.bass_sound("melodic_trap", idea, palette == "acoustic")
    parsed = engine.parse_idea(idea)
    # Changing the band is not a request to cast a singer mentioned in the
    # old prompt. Keep any explicitly selected vocal instrument in its seat.
    # Halo is a formant pad. The singer switch can mute it, but an
    # acoustic-only recast should replace it like any other synth pad.
    pinned.update({part: plan["sounds"][part] for part in engine.voices.vocal_parts(plan)
                   if not (palette == "acoustic" and plan["sounds"][part] == "synth:halo")})
    roles = [role for role in parsed["roles"] if role not in ("choir", "voxair")]
    if plan.get("guitar"):
        if engine.country.enabled(plan) and engine.songcraft.active(plan):
            roles = engine.country.roles(roles, plan["guitar"])
        if engine.songcraft.supported(plan):
            roles = sounds.session.arrange_roles(roles, vocal=not parsed.get("no_voice") and bool(engine.voices.request(idea)),
                                                 solo=plan["guitar"]["solo"] == "on")
        roles = sounds.session.assign_parts(roles, parsed.get("players", {}), pinned,
                                            (plan.get("design") or {}).get("omit_parts", ()))
        if parsed.get("players", {}).get("melody") not in engine.guitar.ROLES:
            roles = engine.guitar.roles_for_band(roles,plan["guitar"],pinned)
        if "chords" not in pinned:
            roles = motion.assign(idea, roles)
    choices = sounds.session.choose(plan["style"], roles, idea,
                                    theory.new_rng(plan["seed"]), pinned, acoustic=palette == "acoustic")
    excluded = parsed.get("excluded_sounds", ())
    if choices["bass"] in excluded:
        choices["bass"] = "live:bass"
    engine.prompt.recast(choices, excluded, pinned, recorded=True, by_part=parsed.get("excluded_players"))
    choices = engine.voices.instrumental(choices, keep=pinned, excluded=excluded, recorded=True)
    initial = plan.get("_original_sounds", (dict(plan["sounds"]), plan.get("palette", "classic")))
    return dict(plan, sounds=choices, palette=palette, _original_sounds=initial)
