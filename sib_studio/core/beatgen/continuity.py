"""Connect sections of a generated rap performance on the shared MIDI/audio score."""
from __future__ import annotations

from . import balance, flow, interplay, phrases


def supported(plan):
    return bool(flow.mode(plan) and (plan.get("design") or {}).get("performance") == 2
                and interplay.supported(plan))


def active(plan):
    return (plan.get("design") or {}).get("continuity") == 1 and supported(plan)


def change(plan, enabled):
    if not supported(plan):
        raise ValueError("Choose a recorded rap flow to connect phrases.")
    design = dict(plan["design"])
    if enabled:
        design["continuity"] = 1
    else:
        design.pop("continuity", None)
    return dict(plan, design=design)


def connected_voice(plan):
    return (active(plan) and flow.mode(plan) == "push"
            and (plan.get("vocal_hook") or {}).get("mode") in ("ensemble", "refrain", "harmony")
            and "counter" not in plan.get("edited_parts", ()))


def topline(plan, chords):
    """Let a fast four-note call spill into the answer, with a breath on its return."""
    from . import vocal_takes
    notes = vocal_takes.breathe(plan, plan["counter"], chords)
    out = []
    for i, (t, d, m, v) in enumerate(notes):
        slot = int(t//16)
        # The old articulation clipped the first note of *every* figure,
        # splitting even short ascending runs into two separate syllables.
        if i+1 < len(notes) and slot % 8 in (0, 3, 4, 7):
            next_t, _, next_m, _ = notes[i+1]
            if (int(next_t//16) == slot and 0 < next_t-t-d < 2.5
                    and 0 < abs(next_m-m) <= 5):
                d = next_t-t
        if slot % 8 == 3 and (i+1 == len(notes) or int(notes[i+1][0]//16) != slot):
            d = max(d, min(5.3, 15-t%16))
        out.append((t, d, m, v))
    return out


def hands(plan, bar, hits):
    """Keep the pulse audible under a change of kit density without moving the feet."""
    if (not hits or bar.role != "Verse" or not balance.automatic(plan)
            or plan.get("take") == "Space"
            or plan["energy"] < .75 or plan["rhythm"]["fills"] in ("less", "off")):
        return hits
    key = flow.mode(plan)
    # Play the hook's syncopation very softly on the hat, then answer on
    # the other side of the backbeat. The returning verse starts on the answer.
    accent = flow.pair(key, plan["rhythm"]["seed"])[0][1]
    phase = (bar.i + 2 * bar.visit) % 4
    reply = {"float": 14, "late": 11, "push": 10, "swing": 10}[key]
    touch = (1., .84, .91, .82)
    result = [(t, name, round(v * touch[(round(t)//4) % 4]))
              if name == "hat" and round(t) % 4 == 0 else (t, name, v)
              for t, name, v in hits]
    # In the fast rap break the whole band can stop two beats early.
    # Leave the low end out and let the drummer count the band back in.
    if (key == "push" and plan["rap"]["lane"] == "bars" and not bar.visit
            and bar.i == 3 and not bar.last and bar.cut == 16
            and all(t < 7.75 for t, _, _ in hits)):
        result.extend(((8, "snare", 84), (12, "hat", 52)))
    if bar.i < 4:
        steps = ((accent,), (reply,), (accent, reply), (6,))[phase]
        if plan.get("density") == "open":
            steps = steps[:1] if phase != 3 else ()
        for t in steps:
            if t < bar.cut and all(abs(t-u) >= .9 for u, name, _ in result if name != "kick"):
                result.append((t, "hat", 54 if t == accent else 46))
    # No roll over an existing fill. Briefly open a closing stroke to
    # signal the next phrase, leaving the pre-hook silence intact.
    if (bar.i % 4 == 3 and bar.cut == 16
            and not any(t > 12 and name != "kick" for t, name, _ in result)):
        t = 14 if key != "late" else 13
        result.append((t, "openhat" if bar.i == 3 else "hat", 47))
    return sorted(result)


def _staggered(pairs, guides, hand, end, volume, foreground, collision, *, upper=False):
    """Let one bow carry the harmony while the other enters around the singer."""
    # When a ninth is a semitone below the singer's third, a sustained
    # pair can omit the extension. Let one player change bow in a gap.
    # Keep the other voice still, with no more than two players sounding.
    # Try a shorter second bow between the lead's notes first. In a minor
    # ninth the melody can lean on the third at both ends of the bar.
    options = []
    for low, high in pairs:
        anchor, moving = (high, low) if upper else (low, high)
        if any(pc not in (low%12, high%12) for pc in guides):
            continue
        if collision(anchor, 0, end):
            continue
        stops = [(t, t+d) for t,d,m,_ in foreground if abs(m-moving) in (1, 13)]
        start = 0
        for onset, release in sorted(stops)+[(end+.25, end)]:
            duration = min(end, onset-.25)-start
            if duration >= 2.65:
                effort = (abs(hand[0]-low)+abs(hand[1]-high)-.4*duration
                          + collision(moving, start, start+duration))
                options.append((effort, low, high, start, duration))
            start = max(start, round(release+.2, 4))
    if options:
        _, low, high, start, length = min(options)
        if upper:
            return ([(0, end, high, round(volume*.86)),
                     (start, round(length, 4), low, round(volume*.83))], (low, high))
        return ([(0, end, low, round(volume*.83)),
                 (start, round(length, 4), high, round(volume*.86))], (low, high))


def _moving_guide(pairs, guides, hand, end, volume, foreground, collision):
    """Play a requested color on just one side of a held passing note."""
    part = _staggered(pairs, guides, hand, end, volume, foreground, collision)
    if part:
        return part
    options = []
    for t in (8, 4, 12):
        if t > end-3.:
            continue
        for first in pairs:
            if not any(n % 12 in guides for n in first):
                continue
            for moving in (0, 1):
                anchor = first[1-moving]
                start = first[moving]
                if collision(anchor, 0, end) or collision(start, 0, t):
                    continue
                for second in pairs:
                    finish = second[moving]
                    if (second[1-moving] != anchor or not 1 <= abs(start-finish) <= 6
                            or any(pc not in (anchor%12, start%12, finish%12) for pc in guides)
                            or collision(finish, t, end)):
                        continue
                    effort = (sum(abs(m-k) for m,k in zip(first, hand))
                              + .7*abs(start-finish) + .25*abs(8-t))
                    options.append((effort, first, second, moving, t))
    if not options:
        return
    _, first, second, moving, t = min(options)
    line = [(0, t-.4 if i == moving else end, key, round(volume*(.83 if i == 0 else .9)))
            for i, key in enumerate(first)]
    line.append((t, end-t, second[moving], round(volume*.84)))
    return line, second


def _bow(notes, chord, previous, bar, broken, busy, foreground=(), *, handover=False, stagger=False,
         upper_anchor=False):
    """Give the section a moving upper line over a held inner voice.

    Doubling a sub root with a violin sample required an extreme downward
    pitch shift. Choose playable inversions instead, preferring small moves.
    """
    choices = [m for m in range(55, 74) if m % 12 in chord]
    pairs = [(a, b) for a in choices for b in choices if 3 <= b-a <= 10]
    if not pairs or bar.cut < 4:
        return notes, None
    center = (58, 64 if busy else 67)
    low, high = previous or center
    end = bar.cut - (.95 if bar.last else .25)
    # Keep the rhythm of a broken chord in the staggered bow entries.
    beats = sorted({round(n[0]) for n in notes if 1 <= n[0] <= end-3})
    entry = (beats[0] if beats else 4) if broken or bar.i % 2 else 0
    if entry > end-3:
        entry = 0
    def collision(pitch, start, stop=end):
        cost = 0.
        for t, d, key, _ in foreground:
            held = min(t+d, stop) - max(t, start)
            if held > .9 and abs(pitch-key) == 1:
                cost += 2.8 * min(held, 4.)
            elif held > 1.2 and abs(pitch-key) == 13:
                cost += 1.95 * min(held, 4.)
            elif held > 0 and pitch == key and abs(t-start) < .28:
                cost += 4.
        return cost
    # Evaluate the small pitch range once before testing every pair.
    lower = {m: collision(m, 0) for m in choices}
    upper = {m: collision(m, entry) for m in choices}
    def cost(pair):
        a, b = pair
        color = 0.
        if bar.guides:
            for pc in bar.guides:
                if pc not in (a % 12, b % 12):
                    color += 19.
                elif previous and any(m % 12 == pc and p-m in (1, 2) for p, m in zip(previous, pair)):
                    # A fourth can fall to the third without changing bows.
                    color -= 2.5
        return (abs(a-low) + abs(b-high) + .42*(abs(a-center[0])+abs(b-center[1]))
                + lower[a] + upper[b] + color
                + (2 if a % 12 == low % 12 and b == high and not bar.i % 2 else 0))
    base, top = min(pairs, key=cost)
    v = min(87, max(56, max(n[3] for n in notes)))
    release = end
    for t, d, key, _ in foreground:
        # A suspended chord may have no nearby inversion clear of the
        # entire answer. Once the upper bow is carrying it, let the lower
        # player lift before a sustained passing note. Keep the opening
        # attack long enough for the strings to speak.
        # On the offbeat just before beat two the upper bow may enter
        # with the passing note itself. Hand over there if that bow is clear.
        early = handover and t >= max(3., entry) and abs(top-key) not in (1, 13)
        if ((early or t >= max(3.5, entry+.5)) and abs(base-key) in (1, 13)
                and min(end-t, d) > (1.6 if early else 1.9)):
            release = min(release, round(t*.91-.22, 4))
    if foreground:
        # A suspended chord can leave the *upper* bow a semitone from a
        # held lyric. Keep a lower player's early lift when it already works.
        # Otherwise try a nearby inversion before accepting the tension.
        def rub(pitch, start, stop):
            return any(abs(pitch-key) in (1, 13) and min(t+d, stop)-max(t, start) > 1.2
                       for t,d,key,_ in foreground)
        if rub(base, 0, release) or rub(top, entry, end):
            clear = [(a,b) for a,b in pairs if abs(a-base) <= 7 and abs(b-top) <= 7
                     and not rub(a, 0, end) and not rub(b, entry, end)]
            if clear:
                base, top = min(clear, key=cost)
                release = end
    # If all nearby pairs conflict at the first attack, delay one of the
    # bows until the vocalist moves. Keep the other one on the downbeat.
    missing = any(pc not in (base%12, top%12) for pc in bar.guides)
    if missing or (handover and stagger and foreground and (rub(base, 0, release) or rub(top, entry, end))):
        change = _moving_guide(pairs, bar.guides, (low, high), end, v, foreground, collision)
        if not change and upper_anchor:
            # A duet can occupy every lower inversion at the downbeat.
            # Reverse the handover while keeping both players in range.
            change = _staggered(pairs, bar.guides, (low, high), end, v, foreground, collision, upper=True)
        if change:
            return change
    result = [(0, release, base, round(v * .83))]
    # Only change bow on the moving part. Avoid a flourish under the singer.
    other = [m for m in choices if base+3 <= m <= base+11 and 2 <= abs(m-top) <= 5]
    split = next((t for t in beats if max(8, entry+4) <= t <= end-3), 10)
    if other and not busy and bar.i % 2 and entry+4 <= split <= end-3:
        # The approach only sounds before the split. A late singer can take
        # that pitch after the bow has moved on. Hold if every approach rubs.
        other = [m for m in other if collision(m, entry, split) <= collision(top, entry, split)
                 and (not foreground or not rub(m, entry, split))]
    else:
        other = []
    if other:
        neighbor = min(other, key=lambda m: abs(m-top)+collision(m, entry, split))
        result += [(entry, split-entry, neighbor, round(v*.82)), (split, end-split, top, v)]
    else:
        result.append((entry, end-entry, top, round(v * (.9 if busy else 1.))))
    return result, (base, top)


def _keys(notes, bar, busy, accent):
    """Hold the left hand while the right hand answers the kick."""
    if (bar.role != "Verse" or busy or len(notes) < 2 or bar.cut < 12
            or any(t > .4 or d < 11 for t, d, *_ in notes)):
        return notes
    high = max(n[2] for n in notes)
    phase = (bar.i + bar.visit + bar.phrase) % 4
    if phase not in (1, 2):
        return notes
    result = []
    for t, d, m, v in notes:
        if m != high:
            result.append((t, d, m, v))
        elif phase == 1:
            result.append((accent, t+d-accent, m, round(v*.92)))
        else:
            result.extend(((t, 6.7, m, v), (10, t+d-10, m, round(v*.74))))
    return sorted(result)


def _echo(plan, bar, chord, last, scale):
    """Answer a pickup, or quote the first interval in a vacant verse bar."""
    source = [n for n in plan["melody"] if n[0] < 16]
    if not source or not chord or bar.cut < 12 or bar.last:
        return []
    key = flow.mode(plan)
    if bar.i == 0 and last and last[0] >= 12:
        # Resolve the exposed last pluck into the new harmony on beat one.
        pitch = phrases.nearest(last[2], chord, 55, 76)
        return [(0, 6.7, pitch, round(last[3]*.78))]
    slot = {"late": 1, "push": 0, "float": 1, "swing": 2}[key]
    if bar.i != (slot if not bar.visit else 5 + slot % 2):
        return []
    if last and last[0] + last[1] > 13:
        return []
    a, b = (source[:2] if len(source) > 1 else source * 2)
    # Invert the fragment on the return. Keep the destination a chord tone.
    start = {"late": 7, "push": 3, "float": 5, "swing": 6}[key]
    interval = max(-5, min(5, (b[2]-a[2]) * (-1 if bar.visit else 1)))
    end = phrases.nearest(min(72, b[2]), chord, 55, 76)
    if (plan["design"].get("line_spacing") == 1 and bar.root_pc is not None
            and not (plan["scale"] == "phrygian" and bar.root_pc == plan["root"])
            and not plan.get("fixed_harmony") and not plan.get("custom_sections")
            and "chords" not in plan.get("edited_parts", ())):
        # The echo has only two attacks. Keep the pickup's length and
        # direction, but leave a flat ninth over the bass to shorter runs.
        # A Phrygian tonic has a dedicated short pickup after this pass.
        avoid = (bar.root_pc+1) % 12
        if avoid not in chord:
            scale = scale - {avoid}
    first = phrases.nearest(end-interval, scale, 55, 76)
    if first == end:
        return [(start, min(6., bar.cut-start-.3), end, round(a[3]*.68))]
    step = min(4, max(2, round(b[0]-a[0])))
    return [(start, step-.38, first, round(a[3]*.66)),
            (start+step, min(4.4, bar.cut-start-step-.3), end, round(b[3]*.73))]


def arrange(plan, score, chart):
    if not active(plan):
        return
    edits = plan.get("edited_parts", ())
    sound = plan["sounds"]["chords"]
    strings = sound == "live:strings" and plan.get("chord_rhythm") not in ("stabs", "pulse")
    keys = sound in ("live:grand", "live:felt", "live:piano", "live:stage73", "live:fmkeys")
    comp = "chords" not in edits and (strings or keys)
    from . import songcraft
    listen = strings and songcraft.active(plan) and not {"melody", "counter"}.intersection(edits)
    replies = (interplay.active(plan, "replies") and plan.get("take") != "Space"
               and plan.get("melody") and plan.get("density") != "original")
    scale = {k % 12 for k in phrases.pitches(plan["root"], plan["scale"])}
    accent = flow.pair(flow.mode(plan), plan["rhythm"]["seed"])[0][1]
    lanes = {}
    for part in ("melody", "counter", "chords"):
        lanes[part] = [[] for _ in chart]
        for t, *args in score[part]:
            lanes[part][int(t//16)].append((t % 16, *args))
    previous = None
    lifted = {}
    for i, (bar, chord, parts) in enumerate(chart):
        notes = lanes["chords"][i]
        line = lanes["melody"][i]
        vocal = lanes["counter"][i]
        if (replies and not line and not vocal and bar.role == "Verse"
                and parts & {"melody", "melody_soft"} and i not in getattr(score["melody"], "solos", ())):
            prior = lanes["melody"][i-1] if i else []
            echo = _echo(plan, bar, chord, prior[-1] if prior else None, scale)
            if (echo and plan["scale"] == "phrygian" and plan["design"].get("modal_turns") == 1
                    and songcraft.active(plan) and not plan.get("fixed_harmony") and "chords" not in edits):
                echo = songcraft.phrygian_turn(echo, plan["root"], chord, plan["bpm"])
            line.extend(echo)
        if comp and notes and strings:
            broken = plan.get("chord_rhythm") in ("broken", "arp")
            front = line + vocal if listen else ()
            lanes["chords"][i], previous = _bow(
                notes, chord, previous, bar, broken, bool(vocal), front,
                handover=plan["design"].get("ring_clearance") == 1,
                stagger=plan["design"].get("harmony_performance") == 1,
                upper_anchor=plan["design"].get("line_spacing") == 1 and bar.role == "Pre-Hook")
            # A later motif can replace the passing note that made the
            # lower bow lift early. Keep the inversion and the upper line;
            # a moving guide that changes pitch needs its original gate.
            if (previous and front and
                    (bar.role == "Pre-Hook" and (plan["design"].get("pre_hook_theme")
                                                  or plan["design"].get("vocal_lift")) or
                     bar.role == "Bridge" and plan["design"].get("bridge_theme"))):
                first, *others = lanes["chords"][i]
                end = max(t+d for t,d,*_ in others)
                if first[2] == previous[0] and first[1] < end:
                    lifted[i] = first[2], end
        elif comp and notes and keys:
            lanes["chords"][i] = _keys(notes, bar, line or vocal, accent)
        else:
            previous = None
    for part, changed in (("melody", replies), ("chords", comp)):
        if changed:
            score[part][:] = [(16*i+t, *args) for i, group in enumerate(lanes[part])
                              for t, *args in group]
    return lifted


def finish_bows(score, lifted):
    """Keep the low bow under a new melody when the old dissonance is gone."""
    if not lifted:
        return
    for part in ("melody", "counter"):
        for t, _, pitch, _ in score[part]:
            i = int(t//16)
            if i in lifted and abs(lifted[i][0]-pitch) in (1, 13):
                del lifted[i]
    for j, (t, d, pitch, v) in enumerate(score["chords"]):
        i = int(t//16)
        if not t % 16 and i in lifted and pitch == lifted[i][0]:
            score["chords"][j] = t, lifted[i][1], pitch, v
