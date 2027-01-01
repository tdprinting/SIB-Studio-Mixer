"""Offline lyric practice on the arranged beat, or just a tempo when writing.

snapshot runs in the audio engine. The writing notebook needs only this
module, verse_book and the existing offline writing helpers. No PCM,
imported samples, text, private project paths or random state in the map.
"""
from __future__ import annotations

import math
import re

from . import verse_book


_ROLES = ("Intro", "Pre-Hook", "Hook", "Verse", "Bridge", "Outro", "Loop")
_HALF = {"trap", "melodic_trap", "drill", "rage", "phonk", "detroit", "pluggnb"}
_EMPTY = (0, 0, 0, 0, 0)


def _num(value, default=0, lo=0, hi=9999):
    try:
        x = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return min(hi, max(lo, x)) if math.isfinite(x) else default


def _clean(value, size=128):
    return value[:size].strip().replace("’", "'") if isinstance(value, str) else ""


def _role(name):
    name = _clean(name, 48).lower().replace("-", "").replace(" ", "")
    if "prehook" in name or "prechorus" in name:
        return "Pre-Hook"
    if any(k in name for k in ("chorus", "refrain", "hook")):
        return "Hook"
    return next((r for r in _ROLES if r.lower() in name), "Verse")


def clean_snapshot(data):
    """Copy only score masks and short labels from a saved writing map."""
    if not isinstance(data, dict) or data.get("flow") != 1:
        return None
    rows = data.get("bars")
    bpm = _num(data.get("bpm"))
    if not 30 <= bpm <= 300 or not isinstance(rows, list) or not 0 < len(rows) <= 256:
        return None
    if any(not isinstance(row, list) or len(row) != 5 or
           any(type(x) is not int or not 0 <= x <= 65535 for x in row) for row in rows):
        return None
    form = data.get("form")
    sections = []
    for part in form[:256] if isinstance(form, list) else ():
        if isinstance(part, list) and len(part) == 2 and type(part[1]) is int and 0 < part[1] <= 256:
            sections.append([_role(part[0]), part[1]])
    swing = data.get("swing")
    swing = [_num(x, hi=.9) for x in swing] if isinstance(swing, list) and len(swing) == 4 else [0.]*4
    return dict(flow=1, bpm=bpm, style=_clean(data.get("style"), 64), mood=_clean(data.get("mood"), 64),
                form=sections, bars=[list(row) for row in rows], swing=swing)


def bind(snapshot, files):
    """The committed backing follows project undo. A lyric sheet carries only the score."""
    chart = clean_snapshot(snapshot)
    if (not chart or not isinstance(files, (list, tuple)) or not 0 < len(files) <= 64
            or any(not isinstance(fid, str) or not 0 < len(fid) <= 128 for fid in files)):
        return None
    return dict(chart, files=sorted(files))


def project_map(project):
    """Use a detached sheet only without audio. A different or shifted beat invalidates its map."""
    if project is None:
        return None
    tracks = [t for t in project.beat_tracks() if t.clips]
    if not tracks:
        return clean_snapshot(project.lyrics.get("flow"))
    data = getattr(project, "beat_flow", None)
    if (not data or project.time_sig != 4 or abs(_num(project.beat_offset_s, 1, -9999)) > .001
            or abs(_num(project.bpm) - data["bpm"]) > .01):
        return None
    active = [t for t in tracks if not t.mute]
    active = [t for t in active if t.solo] or active
    clips = [c for t in active for c in t.clips if not c.muted and c.length]
    if any(c.start or c.src_in for c in clips) or sorted(c.file_id for c in clips) != data["files"]:
        return None
    return clean_snapshot(data)


def absent_parts(plan, mutes=None):
    """Only recheck a mixer change when one of the three scored parts enters or leaves."""
    from . import engine
    levels = plan.get("gains") or {}
    silence = engine.mix_mutes(plan, mutes)
    return {name for name in ("drums", "melody", "counter") if name in silence or not levels.get(name, 1)}


def snapshot(plan, *, mutes=None, arranged=None):
    """Capture up to 256 bars. Each row uses five 16-bit masks in score time."""
    if not plan:
        return None
    from . import drums, engine
    score, bars = arranged if arranged is not None else engine.arrange(plan)
    rows = [[0]*5 for _ in range(min(256, bars))]
    form = []
    remaining = len(rows)
    for name, size, *_ in engine.sections(plan):
        if remaining <= 0:
            break
        form.append([_role(name), min(remaining, size)])
        remaining -= size
    muted = absent_parts(plan, mutes)
    if "drums" not in muted:
        for when, name, velocity in score.get("drums", ()):
            if name == "kick" and velocity >= 45:
                lane = 0
            elif name in ("snare", "clap", "rim", "snap") and velocity >= 48:
                lane = 1
            elif name in ("hat", "openhat", "ride", "pedal") and velocity >= 36:
                lane = 2
            else:
                continue
            i, at = divmod(round(when), 16)
            if 0 <= i < len(rows):
                rows[i][lane] |= 1 << at
    for part in ("melody", "counter"):
        if part in muted:
            continue
        for when, length, _, level, *_ in score.get(part, ()):
            if level < 38:
                continue
            t = round(when)
            if 0 <= t < len(rows)*16:
                rows[t//16][3] |= 1 << (t%16)
            for s in range(max(0, t), min(len(rows)*16, round(when+length))):
                rows[s//16][4] |= 1 << (s%16)
    swing = drums.swing_for(plan)
    return dict(flow=1, bpm=float(plan["bpm"]), style=plan["style"], mood=plan.get("mood"),
                form=form, bars=rows, swing=[round(drums.apply_swing(t, swing)-t, 5) for t in range(4)])


def _window(data, section, offset):
    """Prefer the requested occurrence, then a loop or the first available bar."""
    rows = data.get("bars")
    if not isinstance(rows, (list, tuple)) or not rows:
        return 0, [], [0.]*4
    choices = []
    cursor = 0
    form = data.get("form")
    for row in form[:256] if isinstance(form, (list, tuple)) else ():
        if not isinstance(row, (list, tuple)) or len(row) != 2:
            continue
        length = int(_num(row[1], hi=256))
        if length and _role(row[0]) == _role(section):
            choices.append((cursor, length))
        cursor += length
    visit = re.search(r"\d{1,3}", section)
    index = int(visit.group())-1 if visit else -1 if "final" in section.lower() else 0
    start, length = choices[max(-1, min(index, len(choices)-1))] if choices else (0, len(rows))
    loop = form == [["Loop", len(rows)]]
    first = offset % len(rows) if loop else min(len(rows)-1, start+min(offset, length-1))
    selected = []
    for pos in range(first, first+8 if loop else min(len(rows), first+8)):
        row = rows[pos % len(rows)]
        if isinstance(row, (tuple, list)) and len(row) == 5:
            selected.append(tuple(int(_num(k, hi=65535)) for k in row))
        else:
            selected.append(_EMPTY)
    swing = data.get("swing")
    if not isinstance(swing, (list, tuple)) or len(swing) != 4:
        swing = [0.]*4
    return first, selected, [_num(x, hi=.9) for x in swing]


def tap_bar(chart, value, rate=1):
    """Nearest sixteenth for an existing tap, in samples or seconds."""
    if not chart or value is None or type(value) is bool:
        return
    seconds = _num(value, -1, -1, 1e10) / _num(rate, 1, 1, 768000)
    t = round(seconds*_num(chart.get("bpm"), 90, 30, 300)/15)
    if seconds >= 0 and 0 <= t < 16*len(chart.get("bars", ())):
        return t/16


def _accents(rows, at):
    row = rows[at//16] if at//16 < len(rows) else _EMPTY
    return tuple(bool(mask & 1 << (at%16)) for mask in row)


# Existing punctuation shapes the rhythm. A separate flag reserves an
# explicit breath without moving a break that already fits the delivery.
_PUNCTUATION = 1
_BREATH = 2
_SLASH = re.compile(r"[^\w/\n]*[ \t]/[ \t][^\w/\n]*")


def _breath_room(steps, seconds):
    """Use the same swung onset interval for suggesting and honoring a break."""
    return steps >= 2 and round(seconds, 4) >= .31


def _marked_breath(events, first):
    """Report a crowded slash first. Avoid claiming an actual sung duration."""
    cues = []
    for a, b in zip(events, events[1:]):
        if not a.get("breath_mark"):
            continue
        if not _breath_room(b["step"]-a["step"], b["time"]-a["time"]):
            return False, f"The break after “{a['word']}” is tight. Allow more time before “{b['word']}”."
        if len(cues) < 2:
            cues.append(f"Try a breath after “{a['word']}”. Start “{b['word']}” on {_count(b, first)}.")
    if cues:
        return True, " ".join(cues)


def _sounds(line):
    """One event per vowel, using the same stresses as the desktop editor."""
    from .. import flow, lyrics
    words = list(lyrics.WORD_RE.finditer(line))
    sounds = []
    for i, word in enumerate(words):
        value = word.group()[:48].strip("'")
        if not value:
            continue
        stress = flow._word_stresses(value)
        # An ordinary pronoun plus auxiliary is a pickup. Preserve explicit
        # emphasis, negative contractions and a deliberate line ending.
        if (i < len(words)-1 and len(stress) == 1 and not value.isupper()
                and re.fullmatch(r"(?:i|you|he|she|it|we|they)'(?:d|ll|m|re|s|ve)", value.lower())):
            stress = [0]
        if i == len(words)-1 and len(stress) == 1 and value.lower() not in flow.DANGLING:
            stress = [1]
        pause = _PUNCTUATION if word.end() < len(line) and line[word.end()] in ",.?!" else 0
        if "/" in line and i+1 < len(words) and _SLASH.fullmatch(line, word.end(), words[i+1].start()):
            pause |= _BREATH
        for n, emph in enumerate(stress):
            sounds.append((value, n+1, bool(emph), pause if n == len(stress)-1 else 0))
    return sounds


def _last_stress(row):
    """The rhyme can arrive before the final syllable, as in 'waiting'."""
    last = row[-1]
    return next((e for e in reversed(row[-last["part"]:]) if e["stress"]), last)


def _place(sounds, width, offset, rows, first, tempo, swing, *, delay=0, fixed=False, landing=None):
    """Fit stresses to the actual kit, releasing early for a breath at the end."""
    count = len(sounds)
    if not count or count > width:
        return []
    # Short answers may leave a whole beat free. A run of syllables needs
    # less air between the last word and the next downbeat.
    stop = max(count-1, width-max(2, min(8, round(width/count*1.75))))
    delay = min(delay, max(0, width-count))
    step = min(5., (stop-delay)/max(1, count-1))
    slots = [_accents(rows, offset+t) for t in range(width)]
    times = [round((pos+swing[pos%4])*15/tempo, 4) for pos in range(offset, offset+width)]
    paths = {}
    last = next((k for k in range(count-1, count-sounds[-1][1]-1, -1) if sounds[k][2]), count-1)
    for i, (_, part, stress, _) in enumerate(sounds):
        best = {}
        for t in range(i, width-count+i+1):
            kick, back, hat, onset, held = slots[t]
            pos = t+offset
            beat = pos%4 == 0
            aim = min(stop, delay+i*step)
            price = .09*abs(t-aim) + .03*(t-aim)**2
            if stress:
                price -= 2.15*kick + 1.35*back + .38*beat + .18*(pos%2 == 0)
                price += 1.95*onset + .55*held
            else:
                price += .58*(kick or back) + .24*beat - .18*hat + .32*onset
            if i == count-1:
                price += .45*abs(t-aim)
            if i == last and landing is not None:
                # Answer the stressed vowel even on a two-syllable rhyme.
                price += .68*min((pos-landing) % 16, (landing-pos) % 16)
            if not i:
                if delay <= t <= (delay if fixed else 4):
                    best[t] = 0, price, (t,)
                continue
            pause = sounds[i-1][3] & _PUNCTUATION
            marked = sounds[i-1][3] & _BREATH
            light = part > 1 or not stress and not sounds[i-1][2]
            gap = min(step, 2.) if light else step+.9*pause
            for prev in range(max(0, t-8), t):
                if prev not in paths:
                    continue
                missed, cost, chain = paths[prev]
                # Honor as many written slashes as the bar allows, then use
                # the usual stress, kit and lead costs to choose the phrasing.
                if marked and not _breath_room(t-prev, times[t]-times[prev]):
                    missed += 1
                cost += price + .21*(t-prev-gap)**2
                if t-prev == 1 and (pause or stress and sounds[i-1][2]):
                    cost += .56
                if t not in best or (missed, cost) < best[t][:2]:
                    best[t] = missed, cost, chain+(t,)
        paths = best
    if not paths:
        return []
    out = []
    for (word, part, stress, pause), t in zip(sounds, min(paths.values())[2]):
        pos = t+offset
        kick, back, hat, onset, held = slots[t]
        accent = "kick" if kick else "backbeat" if back else "hat" if hat else "beat" if not pos%4 else "gap"
        beat = str(pos%16//4+1) + ("", "e", "&", "a")[pos%4]
        out.append(dict(word=word, part=part, stress=stress, step=pos, beat=beat, bar=first+pos//16+1,
                        time=times[t], accent=accent))
        if pause & _BREATH:
            out[-1]["breath_mark"] = True
    return out


def _rhyme(a, b):
    from .. import lyrics
    if not a or not b:
        return 0
    if a.lower() == b.lower():
        return -1
    if lyrics.perfect_key(a) and lyrics.perfect_key(a) == lyrics.perfect_key(b):
        return 2
    return int(bool(lyrics.tail_key(a)) and lyrics.tail_key(a) == lyrics.tail_key(b))


_PERSONAL = ("About your idea", "From your verse", "Same image", "Echo the rhyme")


def _passage(text, row):
    """Through the cursor in this occurrence of the section, even if its title repeats."""
    from .. import lyrics
    lines = text[:32768].splitlines()[:row+1]
    start = next((i for i in range(len(lines)-1, -1, -1) if lyrics.is_section(lines[i].strip())), -1)
    return lines[start+1:]


def _borrow(goal, end, source, lines, options=None):
    """An optional word to write toward, never a mechanical substitution."""
    from .. import flow, lyrics
    from . import line_edit, personal_phrase
    if not goal:
        return
    pattern = flow._word_stresses(end) if end else None
    used = set(verse_book._words(source).split()) | {end.lower(), goal.lower()}
    for raw in reversed(lines[-8:]):
        line = re.sub(r"^\{[\d.]+\}\s*", "", raw.strip()).replace("’", "'")
        norm = verse_book._words(line)
        if (len(line) > 240 or not personal_phrase._safe(line) or personal_phrase._REQUEST.match(line)
                or line_edit._NEGATIVE.search(line) or norm in verse_book._STORY_LINES
                or norm in verse_book._STARTERS or norm in personal_phrase._LEADS):
            continue
        # Interior words only. Leave names, directions and earlier end
        # rhymes alone. The proposed word must fit the same stressed slot.
        for word in reversed(re.findall(r"(?<![\w'-])[A-Za-z]+(?![\w'-])", line)[1:-1]):
            if (3 <= len(word) <= 20 and word.isalpha() and word.islower() and word not in used
                    and word not in flow.FUNCTION and word not in personal_phrase._WEAK
                    and (options is None or word in options) and _rhyme(goal, word) == 2
                    and (not pattern or flow._word_stresses(word) == pattern)):
                return word


def _ending_option(goal, end, key, theme):
    """Look in the current lyric's vocabulary for an alternative on the same stress."""
    from .. import flow, writing
    if not goal or not end:
        return
    # The phone can do this without searching an entire pronunciation dictionary.
    _, _, verse, hook = verse_book._STORIES.get(key, ("", "", (), ()))
    words = [writing.last_word(s).lower() for s in verse+hook]
    words += writing.THEMES.get(theme, {}).get("words", "").split()
    pattern = flow._word_stresses(end)
    slant = None
    for word in dict.fromkeys(words):
        if (len(word) < 3 or not word.isalpha() or word in flow.FUNCTION or word == end.lower()
                or flow._word_stresses(word) != pattern):
            continue
        match = _rhyme(goal, word)
        if match == 2:
            return word
        if match == 1 and not slant:
            slant = word
    return slant


def _rhyme_note(a, b):
    match = _rhyme(a, b)
    if match == 2:
        return f"Let “{a}” and “{b}” land on the same count."
    if match == 1:
        return f"Stretch the shared vowel in “{a}” and “{b}” for a slant rhyme."
    if match < 0:
        return f"Repeat “{a}” on purpose, or try a different ending on the second line."
    return f"Use the same rhythm on “{a}” and “{b}” to connect the two endings."


def _draft(text, line_index, bars, scheme):
    from .. import lyrics, writing
    if not isinstance(text, str) or not text:
        return None, "", ""
    # Keep the local writing context small even on pasted notebooks.
    text = text[:32768].replace("’", "'")
    rows = text.splitlines()
    last = int(_num(line_index, len(rows)-1, hi=len(rows)-1))
    for i in range(last, max(-1, last-64), -1):
        raw = _clean(rows[i], 512)
        if not raw:
            continue
        if lyrics.is_section(raw):
            break
        parsed = lyrics.parse(raw, bars_per_line=bars).lines
        if not parsed or not parsed[0].syllables:
            continue
        line = parsed[0]
        span = _num(line.bars, bars, .5, 4)
        passage = _passage(text, i)
        prior, _ = writing.rhyme_target("\n".join(passage), len(passage)-1, scheme)
        return (i, line.text, round(span*16)), prior[:32], writing.last_word(line.text)[:32]
    return None, "", ""


def _context(text, line_index, section):
    """Only the sheet through the cursor can establish or advance a scene."""
    from .. import lyrics
    if not isinstance(text, str) or not text:
        return (), (), ()
    lines = text[:32768].splitlines()
    end = 1+int(_num(line_index, len(lines)-1, hi=len(lines)-1))
    past, current, verses = [], [], []
    header = None
    for raw in lines[max(0, end-64):end]:
        row = _clean(raw, 512)
        if lyrics.is_section(row):
            if _role(row) == "Verse" and verses and verses[-1]:
                verses.append("")  # A new heading breaks an adjacent pair.
            current.clear()
            header = _role(row)
            continue
        line = verse_book._words(re.sub(r"^\{[\d.]+\}\s*", "", row))
        if line:
            past.append(line)
            current.append(line)
        if header in ("Verse", None):
            verses.append(re.sub(r"^\{[\d.]+\}\s*", "", raw.strip()) if line and len(raw) <= 256 else "")
    return past, current if not header or header == _role(section) else [], verses


def _count(event, first):
    if event["bar"] == first+1:
        return event["beat"]
    return f"{event['beat']} of bar {event['bar']}"


def _fit(count, width, tempo, placed, first):
    bars = width/16
    unit = "bar" if bars == 1 else "bars"
    prefix = f"{count} syllables in {bars:g} {unit}."
    if marked := _marked_breath(placed, first):
        speed = " Fast delivery." if count*tempo/(width*15) > 6.6 else ""
        return f"{prefix}{speed} {marked[1]}"
    if count > width or count*tempo/(width*15) > 6.6:
        if bars <= 2:
            return f"{prefix} Try splitting the line or give it {2*bars:g} bars to breathe."
        return f"{prefix} Split the thought at the first natural pause."
    if not placed:
        return prefix
    last = next((p for p in reversed(placed) if p["stress"]), placed[-1])
    if count*tempo/(width*15) < 2.35:
        return f"{prefix} Hold “{last['word']}” on {_count(last, first)} and let the beat answer."
    cue = next((p for p in placed[1:] if p["stress"] and p["accent"] in ("backbeat", "kick")), None)
    if cue:
        return f"{prefix} Put “{cue['word']}” on the {cue['accent']} at {_count(cue, first)}."
    return f"{prefix} Lean on “{last['word']}” at {_count(last, first)}, then leave a breath."


def suggest(plan, *, text="", concept="", section="Verse", bar=0, take=0, bpm=None,
            style="", mood="", theme="", line_index=None, bars_per_line=None, scheme="Previous line",
            material="", tapped=False):
    """Plan, snapshot or None. Bar is zero-based within the requested section.

    Output bars are one-based on the song clock. Steps and seconds are
    relative to its first bar, including swing in seconds only. Each
    lane gives the starting sixteenth and duration on that clock.
    """
    from .. import writing
    data = plan if isinstance(plan, dict) else {}
    if data and data.get("flow") != 1 and "design" in data:
        data = snapshot(data)
    section = _clean(section, 48) or "Verse"
    first, rows, swing = _window(data, section, int(_num(bar)))
    style = _clean(style) or _clean(data.get("style")) or "rap"
    tempo = _num(bpm or None, _num(data.get("bpm"), 90, 40, 260), 40, 260)
    backs = [row[1] for row in rows[:4]]
    half = (sum(bool(mask & 1 << 8) for mask in backs) >
            sum(bool(mask & ((1 << 4) | (1 << 12))) for mask in backs))
    if not any(backs):
        half = tempo >= 118 and style.lower() in _HALF
    bars = 2 if (half and tempo >= 112) or tempo >= 158 else 1
    own = material in ("idea", "line")
    width = round(16*_num(bars_per_line or None, bars, .25 if own else .5, 4))
    draft, prior, ending = _draft(text, line_index, width/16, _clean(scheme))
    history, current, verses = _context(text, line_index, section)
    prior_scene = next((verse_book._STARTERS[s] for s in reversed(history) if s in verse_book._STARTERS), None)
    topic = (verse_book.topic(_clean(theme)) or verse_book.topic(_clean(concept, 384))
             or (prior_scene and prior_scene[0])
             or verse_book.topic(draft[1] if draft else "")
             or verse_book.topic(_clean(mood) or _clean(data.get("mood")))
             or ("Hometown" if "country" in style.lower() else "Love" if style.lower() in ("rnb", "r&b")
                 else "Come-up"))
    choices = verse_book.pairs(topic, style, section)
    order = verse_book._order(style)
    hook = _role(section) in ("Hook", "Pre-Hook")
    heard = set(current if hook else history)

    if not hook:
        choices = tuple(verse_book._continue(topic, slot, heard) for slot in order)

    def rank(item):
        index, pair = item
        match = _rhyme(ending, writing.last_word(pair[0]))
        repeated = any(verse_book._words(s) in heard for s in pair)
        # The same scene in the other section outranks a coincidental rhyme.
        partner = (bool(prior_scene) and prior_scene[:2] == (topic, order[index])
                   and (not hook or not prior_scene[2]))
        return index - 1.3*match + 24*repeated - 10*partner
    ordered = sorted(enumerate(choices), key=rank)
    scene, lines = ordered[int(_num(take)) % len(ordered)]
    count = len(ordered)
    treatment = blocked = ""
    reply = material == "line"
    span = width
    offset = 0
    goal = ""
    key = None
    if own:
        from . import personal_phrase
        source = concept
        offset = round(16*(_num(bar) % 1))
        if reply:
            source = text[:32768].splitlines()[draft[0]].strip() if draft else ""
            m = re.match(r"^\{(\d+(?:\.\d+)?)\}\s*", source)
            if m:
                span = round(16*_num(m[1], 0, 0, 8))
                source = source[m.end():]
        passage = _passage(text, draft[0]) if reply and draft else []
        if passage and _clean(scheme).startswith(("Two", "Section")):
            goal, _ = writing.rhyme_target("\n".join(passage), len(passage), _clean(scheme))
        earlier = verses if hook else passage[:-1]
        pair = personal_phrase.make(source, _role(section), _clean(theme), (span, width),
                                    tempo, int(_num(take)), reply=reply, history=history, current=current,
                                    concept=_clean(concept, 240), style=style, target=goal, verses=verses,
                                    earlier=earlier)
        if not 4 <= span <= 64 or _num(bars_per_line, 1) > 4:
            pair = "Choose a line between a quarter bar and four bars for this preview."
        if isinstance(pair, personal_phrase._Prompt):
            # The writer can still rehearse their exact text at the selected
            # tap. A question never becomes an insertable bar.
            lines, blocked, count, scene = (source, ""), str(pair), 0, 0
            topic = "Your idea"
        elif isinstance(pair, str):
            lines, blocked, count, scene, span = ("", ""), pair, 0, 0, width
        else:
            lines, treatment, scene, count = pair
            key = next((verse_book._STORY_LINES.get(verse_book._words(s)) for s in lines
                        if verse_book._words(s) in verse_book._STORY_LINES), None)
            if key and not verse_book.topic(_clean(theme)):
                topic = verse_book._STORIES[key][0] or "Your idea"
            elif not key and not theme and treatment in _PERSONAL:
                topic = "Your idea"
            elif treatment == "Same scene":
                topic = verse_book._STARTERS[verse_book._words(source)][0]
    sounds = [_sounds(line.replace("’", "'")) for line in lines]
    # A long verse cannot fit on eight sixteenths without a double-time
    # burst. Keep the user's half-bar slot for their own line check.
    if not own and max(len(row) for row in sounds) > width:
        width = span = 16
    lanes = [(offset, span), (offset+span, width)]
    placed = []
    # A reply following ABAB can be answering a different bar altogether.
    # Don't align a rhyme to the intervening line or claim to know an old tap.
    separate = bool(reply and goal and goal.lower() != ending.lower())
    tails = [writing.last_word(s.replace("’", "'")) for s in lines]
    align = own and not separate and _rhyme(*tails) > 0
    for i, (row, (at, n)) in enumerate(zip(sounds, lanes)):
        landing = _last_stress(placed[0])["step"] % 16 if i and align and placed[0] else None
        delay = 2 if i and treatment in ("Repeat it late", "Echo the ending") else 0
        placed.append(_place(row, n, at, rows, first, tempo, swing, delay=delay,
                             fixed=reply and tapped and not i, landing=landing))
    syllables = [len(row) for row in sounds]
    cue = ""
    if placed[0]:
        target = next((p for p in placed[0][1:] if p["stress"] and p["accent"] in ("kick", "backbeat")),
                      next((p for p in placed[0] if p["stress"]), placed[0][0]))
        cue = f"Come in on {placed[0][0]['beat']}. Lean on “{target['word']}” at {_count(target, first)}"
        if target["accent"] in ("backbeat", "kick"):
            cue += f" with the {target['accent']}"
        cue += "."
    if own and placed[1]:
        answer = next((e for e in placed[1] if e["stress"] and e["accent"] in ("kick", "backbeat")),
                      next((e for e in placed[1] if e["stress"]), placed[1][0]))
        cue += f" Answer with “{answer['word']}” on {_count(answer, first)}."
    written = None
    if draft:
        index, line, span = draft
        tokens = _sounds(line)
        attempts = placed[0] if reply and placed[0] else _place(tokens, span, 0, rows, first, tempo, swing)
        written = dict(line_index=index, bars=span/16, syllables=len(tokens), placements=attempts)
        fit = _fit(len(tokens), span, tempo, attempts, first)
    else:
        fit = _fit(syllables[0], width, tempo, placed[0], first)
    a, b = (prior, ending) if prior and ending and not own else tails
    if material == "idea":
        fit = _fit(syllables[0], width, tempo, placed[0], first)
    note = f"Count at {tempo/2:g} BPM in half-time." if half else f"Count four at {tempo:g} BPM."
    if not rows:
        note += " This uses a straight practice grid."
    elif not any(any(r[:3]) for r in rows[:math.ceil(2*width/16)]):
        note += " Keep counting through the drum break."
    elif rows[0][4]:
        space = [i for i in range(4) if not rows[0][4] & (15 << (4*i))]
        if space:
            note += f" The lead leaves beat {space[0]+1} open in bar {first+1}."
    if own and rows and offset+sum(n for _, n in lanes) > len(rows)*16:
        note += " The part beyond the beat uses a practice grid."
    if own and not blocked:
        # A personal tag is an intentional repetition. Give a delivery cue.
        wanted = goal if separate else a
        match = _rhyme(wanted, b)
        borrowed = (_borrow(wanted, b, source+" "+lines[1], earlier)
                    if reply and match in (0, 1) else None)
        # An unknown subject can inherit an unrelated mood. Keep the
        # writer's words and coach their actual landing instead.
        personal = not key and treatment in _PERSONAL
        option = _ending_option(wanted, b, key, topic) if not (personal or match or borrowed) else None
        if borrowed and placed[1]:
            when = _count(_last_stress(placed[1]), first)
            rhyme = f"Bring back “{borrowed}” from your earlier line on {when} to rhyme with “{wanted}”."
        elif option and placed[1]:
            when = _count(_last_stress(placed[1]), first)
            kind = "a rhyme" if _rhyme(wanted, option) == 2 else "a slant rhyme"
            echo = any(s.rsplit(" ", 1)[-1] == option for s in history)
            action = "bring back" if echo else "write toward"
            rhyme = f"For {kind} with “{wanted}”, {action} “{option}” on {when}."
        elif separate and placed[1]:
            when = _count(_last_stress(placed[1]), first)
            match = _rhyme(goal, b)
            if match == 2:
                rhyme = f"Answer “{goal}” with “{b}” on {when}."
            elif match == 1:
                rhyme = f"Carry the vowel from “{goal}” into “{b}” on {when}."
            elif match == -1:
                rhyme = f"Bring “{b}” back on {when} as a deliberate repeat."
            else:
                rhyme = f"Your rhyme target is “{goal}”. Try a closer ending than “{b}” on {when}."
        elif _rhyme(a, b) == -1:
            rhyme = f"Soften the second “{b}” and let the last vowel ring."
        else:
            rhyme = _rhyme_note(a, b)
            if all(placed) and ((personal and not match)
                                or (match == 2 and _last_stress(placed[0])["beat"] != _last_stress(placed[1])["beat"])):
                left, right = (_count(_last_stress(row), first) for row in placed)
                rhyme = f"Land “{a}” on {left}. Answer with “{b}” on {right}."
    else:
        rhyme = _rhyme_note(a, b) if not blocked else ""
    return dict(title=f"{topic} · {_role(section)}", note=note, lines=list(lines), syllables=syllables,
                material=material if own else "", treatment=treatment, choices=count, lanes=lanes,
                blocked=blocked, insert=[] if blocked else list(lines[1:] if reply else lines),
                theme=topic, scene=scene, placements=placed, written=written, cue=cue, fit=fit,
                rhyme=rhyme, bpm=tempo, half_time=half, bars_per_line=width/16,
                bar=first+1, start_s=round(240*first/tempo, 4))
