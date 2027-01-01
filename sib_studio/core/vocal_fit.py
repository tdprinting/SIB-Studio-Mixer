"""Compose an original SIB song to an isolated vocal. Analysis stays local."""
from __future__ import annotations

from dataclasses import dataclass
import math
import random
import re

import numpy as np

from .beatgen import engine as E, ensemble, theory as T
from .vocal_timing import Clock, beat_clock


@dataclass(frozen=True)
class Options:
    style: str | None = None
    mood: str | None = None
    bpm: float | None = None
    key: tuple[int, str] | None = None
    project_grid: bool = True
    intro: int = 0
    full_song: bool = False


@dataclass(frozen=True)
class Song:
    plan: dict
    clock: Clock
    key_source: str
    accents: int


def _delivery(analysis, tempo):
    duration = sum(p.end-p.start for p in analysis.phrases)
    rate = len(analysis.onsets)/max(duration, 1.)
    sung = analysis.pitch_confidence >= .34 and bool(analysis.notes)
    bright = analysis.scale == "major"
    if sung:
        style = "pop" if bright and tempo < 122 else "rnb" if tempo < 95 else "melodic_trap"
        mood = "happy" if bright else "emotional" if rate > 1.5 else "mysterious"
    else:
        style = "trap" if tempo >= 115 else "westcoast" if bright else "boombap"
        mood = "aggressive" if rate > 4.3 else "dark" if rate > 2.25 else "chill"
    return style, mood, rate


def _feels(analysis, clock, rate, style):
    """Audition two feels supported by the phrasing and one freer interpretation."""
    beat = clock.bar/4
    late = np.mean([.19 < (p.start+clock.pad)/clock.bar % 1 < .8 for p in analysis.phrases])
    halves = [((o.time+clock.pad)/beat) % 1 for o in analysis.onsets]
    offbeats = [x for x in halves if .35 <= x <= .76]
    swung = (len(offbeats) >= 4 and .565 <= np.median(offbeats) <= .72)
    if swung or style in ("boombap", "westcoast") and rate < 3.8:
        return "swing", "late", "auto"
    if rate > 3.75:
        return "push", "swing", "auto"
    if late > .55:
        return "late", "float", "auto"
    if analysis.pitch_confidence > .42 or rate < 1.85:
        return "float", "late", "auto"
    return "push", "float", "auto"


def _key(take, analysis, options, rng, mood):
    if options.key is not None:
        root, scale = options.key
        if root not in range(12) or scale not in T.SCALES:
            raise ValueError("Choose a supported musical key.")
        return root, scale, "manual"
    project_scale = (take.key_scale or "").lower()
    known = take.key_root is not None and project_scale in T.SCALES
    if analysis.root is not None and analysis.scale in T.SCALES and (
            analysis.key_confidence >= .38 or not known):
        return analysis.root, analysis.scale, "vocal"
    if known:
        return take.key_root, project_scale, "project"
    if analysis.notes and analysis.pitch_confidence > .25:
        anchor = max(analysis.notes, key=lambda n: (n.end-n.start)*n.confidence)
        return anchor.midi % 12, T.MOODS[mood][0], "sustained note"
    return rng.choice([0, 2, 3, 5, 7, 9, 10]), T.MOODS[mood][0], "beat"


def _map(analysis, clock):
    bar, pad = clock.bar, clock.pad
    # Reserve an actual ending and enough room for late manual nudges.
    body = math.ceil((analysis.phrases[-1].end+pad+.06)/bar)
    count = max(8, (body+1)//2*2 + (4 if body > 32 else 2),
                math.ceil((analysis.duration+pad+.35)/bar))
    if count > 256:
        raise ValueError("This take needs more than 256 bars. Select a shorter clip, reduce the intro or use half tempo.")
    grid = [[0]*6 for _ in range(count)]
    step = bar/16
    index = lambda t: max(0, min(count*16-1, round((t+pad)/step)))
    def setbit(at, column):
        grid[at//16][column] |= 1 << (at % 16)
    for phrase in analysis.phrases:
        start = index(phrase.start)
        setbit(start, 2)
        for i in range(start, max(start+1, index(phrase.end))):
            setbit(i, 0)
    for a,b in analysis.breaths:
        # Let the band answer a breath even inside a longer sung phrase.
        if b-a >= max(.34, 3*step):
            for i in range(index(a)+1, index(b)):
                grid[i//16][0] &= ~(1 << (i % 16))
    for onset in sorted(analysis.onsets, key=lambda o: -o.strength):
        idx = index(onset.time)
        row = grid[idx//16]
        s = idx % 16
        if (onset.strength >= .4 or not row[1]) and row[1].bit_count() < 4 and not (
                row[1] & (31 << max(0,s-2) if s >= 2 else (1 << (s+3))-1)):
            setbit(idx, 1)
    env = np.asarray(analysis.envelope)
    for i, row in enumerate(grid):
        if not row[0]:
            continue
        a, b = [max(0, round((j*bar-pad)/analysis.hop)) for j in (i,i+1)]
        x = env[a:b]
        intensity = float(np.sqrt(np.mean(x*x))) if len(x) else 0.
        row[3] = min(100, round(69*intensity + 3*row[1].bit_count() + 1.2*row[0].bit_count()))
    pitch = np.zeros((count, 12))
    last = None
    for note in analysis.notes:
        a,b = (note.start+pad)/bar, (note.end+pad)/bar
        for i in range(max(0, int(a)), min(count, math.ceil(b))):
            length = min(i+1, b)-max(i, a)
            pitch[i, note.midi%12] += max(0., length)*note.confidence
            if last is not None and abs(note.midi-last) >= 2:
                grid[i][5] = 1 if note.midi > last else -1
        last = note.midi
    return grid, pitch


def _marked(take, clock, start, stop):
    if not clock.project:
        return {}
    labels = {"chorus": "Hook", "refrain": "Hook", "hook": "Hook", "pre": "Pre-Hook",
              "verse": "Verse", "bridge": "Bridge", "break": "Bridge", "intro": "Intro", "outro": "Outro"}
    marks = {}
    for t, name, kind in take.markers:
        pos = (t+clock.pad)/clock.bar
        label = re.split(r"[\W\d_]+", name.lower().strip())[0]
        if (kind == "section" and label in labels and start <= round(pos) < stop
                and abs(pos-round(pos)) <= .2):
            marks[round(pos)] = labels[label]
    return marks if len(marks) <= 32 else {}


def _returns(chunks, grid, pitch):
    """A repeated, contrasting four-bar line can be the chorus even if it is quiet."""
    def similarity(a, b):
        x, y = chunks[a][0], chunks[b][0]
        if chunks[a][1] != 4 or chunks[b][1] != 4:
            return 0.
        timing = sum((grid[x+j][k] & grid[y+j][k]).bit_count()
                     for j in range(4) for k in (1,2))
        total = sum((grid[x+j][k] | grid[y+j][k]).bit_count()
                    for j in range(4) for k in (1,2))
        u, v = pitch[x:x+4].ravel(), pitch[y:y+4].ravel()
        weight = np.linalg.norm(u)*np.linalg.norm(v)
        rhythm = timing/max(total,1)
        return .55*rhythm+.45*float(u@v/weight) if weight > .05 else rhythm

    hooks = set()
    for a in range(len(chunks)-2):
        if not chunks[a][2]:
            continue
        for b in range(a+2,len(chunks)):
            if similarity(a,b) >= .78 and any(
                    chunks[j][2] and similarity(a,j) < .53 for j in range(a+1,b)):
                hooks.update((a,b))
                break
    return hooks


def _form(take, grid, pitch, clock):
    """Prefer the artist's markers, otherwise group contrasting phrases in fours."""
    voiced = [i for i,g in enumerate(grid) if g[0]]
    start = voiced[0]
    if grid[start][0] & 0xfff == 0 and len(voiced) > 1:
        start += 1   # a pickup at the end of the opening bar
    stop = min(len(grid)-1, start+math.ceil((voiced[-1]+1-start)/2)*2)
    marks = _marked(take, clock, start, stop)
    chunks = []
    i = start
    while i < stop:
        end = min([p for p in marks if p > i] + [stop, i+4])
        if end == i+4 and i+4 not in marks:
            # Find a strong new entrance at the two-bar midpoint after silence.
            if grid[i+2][2] and not grid[i+1][0]:
                end = i+2
        level = sum(g[3] for g in grid[i:end])/(end-i)
        chunks.append((i, end-i, level))
        i = end
    peak = max(range(len(chunks)), key=lambda k: (chunks[k][2], k))
    returns = _returns(chunks, grid, pitch)
    levels = [n for _,_,n in chunks if n > 0]
    threshold = max(np.median(levels)+6, max(levels)*.84) if levels else 0.
    records = []
    def add(role, size, intensity, force=False):
        if not size:
            return
        maximum = 16 if role in ("Verse", "Intro", "Outro") else 8
        while size:
            n = min(size, maximum)
            if (not force and records and records[-1][0] == role and records[-1][1]+n <= maximum):
                _, old, prev = records.pop()
                records.append((role, old+n, (prev*old+intensity*n)/(old+n)))
            else:
                records.append((role, n, intensity))
            size -= n
    add("Intro", start, 0)
    marked = None
    for k,(i,n,level) in enumerate(chunks):
        if i in marks:
            marked = marks[i]
        if marked:
            role = marked
        elif not level:
            role = "Bridge"
        elif k in returns or (not returns and (k == peak or level >= threshold)):
            role = "Hook"
        elif k+1 == peak and level < threshold*.64 and k > 0 and n <= 4:
            role = "Pre-Hook"
        else:
            role = "Verse"
        if not marked and role == "Hook" and records and records[-1][0] == "Hook" and records[-1][1] >= 8:
            role = "Verse"
        add(role, n, level, force=i in marks)
    # Let a one-line take receive a real rhythm-section answer before the
    # tail. A six-bar decrescendo after two sung bars feels like a false end.
    if stop <= 4 and len(grid)-stop >= 4 and records[-1][0] in ("Hook", "Verse"):
        add(records[-1][0], len(grid)-stop-2, records[-1][2])
        stop = len(grid)-2
    add("Outro", len(grid)-stop, 0.)
    result = []
    for role,n,level in records:
        parts = {"chords", "melody"}
        if role in ("Verse", "Hook", "Pre-Hook"):
            parts.update(("drums", "bass"))
        if role in ("Hook", "Bridge", "Outro") or role == "Intro" and n > 2:
            parts.add("counter")
        if role == "Bridge" or role in ("Intro", "Outro") and n >= 4:
            parts.add("bass")
        if role in ("Intro", "Outro") and n >= 8:
            parts.add("drums")
        energy = {"Hook": .94+level*.0018, "Verse": .68+level*.0021,
                  "Pre-Hook": .84, "Bridge": .71, "Intro": .63, "Outro": .57}[role]
        result.append([role, n, round(energy,3), sorted(parts)])
    return result


def _extend(form, grid, pitch, clock):
    """Complete a short performance as a radio-length song without looping the voice."""
    target = 8*round(148./clock.bar/8)
    if len(grid)+8 > target or form[-1][0] != "Outro":
        return pitch
    end = form.pop()
    occupied = len(grid)-end[1]
    total = min(256, target)
    verse = 16 if clock.bpm >= 106 else 12 if clock.bpm >= 80 else 8
    # Complete the phrase around the original take before the first change.
    extra = (-occupied) % 4
    if extra and form:
        form[-1][1] += extra
        occupied += extra
    band = ["bass", "chords", "drums", "melody"]
    chorus = band[:2]+["counter"]+band[2:]
    room = total-occupied-4
    while room >= 24:
        if form[-1][0] == "Hook":
            n = min(verse,room-16)
            form.append(["Verse", n, .80, list(band)])
        else:
            n = 8
            form.append(["Hook", n, 1.04, list(chorus)])
        room -= n
    if room > 8:
        role = "Bridge" if any(section[0]=="Verse" for section in form) else "Verse"
        parts = ["bass", "chords", "counter", "melody"] if role == "Bridge" else band
        # Keep a drumless release under eight bars. Bring the rhythm
        # section back under a rising lead-in to the last chorus.
        lift = 4 if role == "Bridge" and room >= 20 else 0
        form.append([role, room-8-lift, .74, parts])
        if lift:
            form.append(["Pre-Hook", lift, .91, list(band)])
        room = 8
    if room:
        form.append(["Hook", room, 1.10, list(chorus)])
    form.append(["Outro", 4, .57, ["bass","chords","counter","melody"]])
    extra = total-len(grid)
    grid.extend([[0]*6 for _ in range(extra)])
    return np.pad(pitch, ((0,extra),(0,0)))


def _harmony(plan, grid, pitch, confidence):
    """Choose complete chord paths, balancing sung harmony, voice leading and repetition."""
    progression = plan["progression"]
    expected = []
    last_voice = max(i for i,row in enumerate(grid) if row[0])
    for role,n,*_ in plan["custom_sections"]:
        path = progression
        if len(expected) > last_voice:
            # Move away from the verse tonic during the instrumental
            # middle eight, then turn through IV and V into the refrain.
            major = plan["scale"] == "major"
            if role == "Bridge":
                path = (5, 3, 0, 4, 1, 5, 3, 4) if major else (5, 2, 6, 3, 5, 2, 3, 4)
            elif role == "Pre-Hook":
                path = (1, 5, 3, 4) if major else (5, 6, 3, 4)
        expected.extend(path[j % len(path)] for j in range(n))
    if confidence < .16 or not np.any(pitch):
        expected[-1] = 0
        return expected, 0.
    table = np.zeros((7, 12))
    for d in range(7):
        triad = [m%12 for m in T.chord(plan["root"], plan["scale"], d)]
        for pc in range(12):
            if pc in triad:
                table[d,pc] = 1.
            elif any((pc-m)%12 in (1, 11) for m in triad):
                table[d,pc] = -.63
            elif (pc-triad[0]) % 12 in (2,9,10,11):
                table[d,pc] = .29
    fit = pitch @ table.T * min(1., confidence*2.)
    # Prefer the producer's progression when the singer is speaking or resting.
    # A clear held third or fifth can overrule the usual eight-bar cycle.
    scores, paths = [0.]*7, []
    for i, wanted in enumerate(expected):
        values, sources = [], []
        for d in range(7):
            moves = [scores[j] + (.03 if (d-j)%7 in (3,4) else -.046 if j == d else 0.) for j in range(7)]
            prior = max(range(7), key=moves.__getitem__)
            bonus = .23 if d == wanted else 0.
            if i == 0 and d == 0 or i == len(grid)-1 and d == 0:
                bonus += .36
            if d == (6 if plan["scale"] == "major" else 1):
                bonus -= .25
            values.append(float(fit[i,d]) + moves[prior] + bonus)
            sources.append(prior)
        scores = values
        paths.append(sources)
    d = max(range(7), key=scores.__getitem__)
    result = []
    for row in reversed(paths):
        result.append(d)
        d = row[d]
    result.reverse()
    return result, float(np.mean([fit[i,d]+.22*fit[i,w] for i,(d,w) in enumerate(zip(result, expected))]))


def _reprise(sections, grid, degrees):
    """Give an extended instrumental refrain the chord path that fit the voice.

    Keep the written answer on bars five to eight. A four-bar entrance in
    the original key lets the artist sing the same hook over the return.
    """
    cursor = 0
    source = None
    candidates = []
    last_voice = max(i for i,row in enumerate(grid) if row[0])
    for role, count, *_ in sections:
        if role == "Hook":
            if cursor > last_voice:
                candidates.append((cursor,count))
            else:
                strength = sum(row[3] for row in grid[cursor:cursor+min(4,count)] if row[0])
                if strength and (source is None or strength > source[0]):
                    source = strength, cursor, min(4,count,last_voice+1-cursor)
        cursor += count
    if source is None:
        return
    _, start, size = source
    for cursor, count in candidates:
        for i in range(min(size,count)):
            if grid[start+i][0]:
                degrees[cursor+i] = degrees[start+i]
    return (start, size) if candidates else None


def _call(entrance, grid, pitch, confidence):
    """Distil two bars to a few attacks and pitch classes, never a vocal clip.

    A spoken hook gives the instrumentalist a rhythm, a sung one also
    suggests a landing tone. Leave the second half to the generated tune.
    """
    if not entrance:
        return []
    start, size = entrance
    result = []
    for offset in range(min(size, 2)):
        i = start + offset
        mask, stress, entries, *_ = grid[i]
        if not mask:
            continue
        accents = (stress | entries) & mask or mask & -mask
        positions = [t for t in range(15) if accents & (1 << t)]
        picked = []
        for step in positions:
            if not picked or step-picked[-1] >= 3:
                picked.append(step)
        if len(picked) > 3:
            picked = [picked[0], picked[1], picked[-1]]
        pc = int(np.argmax(pitch[i])) if confidence > .33 and pitch[i].max() > .1 else -1
        for step in picked:
            result.append([offset*16+step, pc if step == picked[-1] else -1])
    return result


def _groove(plan, grid):
    """Compare the rhythm section the listener will hear, including generated fills."""
    score, count = E.arrange(plan)
    kicks = [0]*count
    lead = [0]*len(kicks)
    for t, part, _ in score["drums"]:
        if part == "kick":
            kicks[int(t//16) % len(kicks)] |= 1 << min(15, round(t%16))
    for t, _, _, _ in score["melody"]:
        lead[int(t//16) % len(lead)] |= 1 << min(15, round(t%16))
    costs = []
    for i,(mask,stress,entries,*_) in enumerate(grid):
        if mask:
            costs.append(.07*(kicks[i] & stress).bit_count() + .11*(kicks[i] & entries).bit_count()
                         - .024*(lead[i] & mask).bit_count() + .026*min(3,(lead[i] & ~mask).bit_count())
                         - .025*max(0,kicks[i].bit_count()-4))
    return sum(costs)/max(1,len(costs))


def compose(take, analysis, options=Options(), *, seed=None, progress=None, recent=()):
    """Write several fresh scores and keep the one that best supports the performance."""
    clock = beat_clock(take, analysis, bpm=options.bpm, use_project=options.project_grid, intro=options.intro)
    style, mood, rate = _delivery(analysis, clock.bpm)
    style, mood = options.style or style, options.mood or mood
    if style not in E.D.STYLES or mood not in T.MOODS:
        raise ValueError("Choose a supported beat style and mood.")
    rng = random.Random(seed)
    root, scale, source = _key(take, analysis, options, rng, mood)
    grid, pitch = _map(analysis, clock)
    sections = _form(take, grid, pitch, clock)
    if options.full_song:
        pitch = _extend(sections, grid, pitch, clock)
    strength = float(np.mean([row[3] for row in grid if row[0]]))
    energy = min(1.18, .70+.004*strength + min(.18, rate*.042))
    density = "open" if rate > 3. or analysis.pitch_confidence > .55 else "balanced"
    idea = f"{mood} {E.D.STYLES[style]['name']}"
    best = None
    for i,feel in enumerate(_feels(analysis, clock, rate, style)):
        if progress:
            progress(f"Writing drums, bass and harmony · {i+1} of 3", .025+i*.03)
        draft = rng.randrange(1, 10**9)
        players = (ensemble.backing_players(style, feel, draft)
                   if i == 1 or (not i and draft % 3 == 0) else {})
        candidate = E.make_plan(idea, style=style, mood=mood, bpm=clock.bpm, root=root, scale=scale,
                                seed=draft, sounds=players, length="auto_song", flow=feel,
                                energy=energy, density=density, beat_vocals=False, environment="off",
                                vocal_pocket=True, mix_pass=True, transitions={"hook_drop_beats": 0.})
        # Cast a full studio band before fitting it to the actual sections.
        # Passing a hand-authored form to the writer suppresses new casts.
        candidate["custom_sections"] = sections
        degrees, harmony = _harmony(candidate, grid, pitch, analysis.pitch_confidence)
        entrance = _reprise(sections, grid, degrees) if options.full_song else None
        bars = [[*row[:4], int(d), row[5]] for row,d in zip(grid, degrees)]
        candidate["vocal_fit"] = {"version": 1, "bars": bars, "performance": 1, "rhythm_version": 2}
        if call := _call(entrance, grid, pitch, analysis.pitch_confidence):
            candidate["vocal_fit"]["call"] = call
        score = harmony + _groove(candidate, grid) - .016*i - ensemble.repetition(candidate["sounds"], recent)
        if best is None or score > best[0]:
            best = score, candidate
    _, plan = best
    # The recording monitor keeps pre-master headroom. A later instrumental
    # export should start with space in the centre for this same singer.
    plan = E.finisher.change(plan, profile="vocal_ready")
    return Song(plan, clock, source, sum(row[1].bit_count() for row in grid))
