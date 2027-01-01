"""On-demand, read-only rehearsal of the section under the lyric cursor.

All counts are proposed delivery, never a measurement of a recorded vocal.
Use the edited kit and both foreground masks on the same grid as My line.
"""
from __future__ import annotations

from collections import Counter
import re

from .. import flow
from . import flow_coach as coach, line_edit

_LIMIT = 24


def _get(mapping, i):
    if isinstance(mapping, dict):
        return mapping.get(str(i), mapping.get(i))


def _part(sheet, row):
    """Match the visit under the cursor, even between two identically named verses."""
    visits = Counter()
    role, header, name = "Verse", -1, "Verse"
    end = None
    for title, i in sheet.sections:
        if i > row:
            end = i
            break
        role, header = coach._role(title), i
        number = re.search(r"(\d{1,3})\s*$", title)
        visits[role] = max(1, int(number[1])) if number else visits[role]+1
        name = role if visits[role] == 1 else f"{role} {visits[role]}"
        if "final" in title.lower():
            name = f"Final {role}"
    return role, name, header, end, -1 if name.startswith("Final") else max(0, visits[role]-1)


def _where(t):
    return str(t%16//4+1)+("", "e", "&", "a")[t%4]


def _word(event):
    return "“" + event["word"] + "”"


def _lean(events, first, fallback):
    hit = line_edit._anchor(events)
    if hit:
        return f"Put {_word(hit)} on the {hit['accent']} at {coach._count(hit, first)}."
    if fallback:
        last = next((e for e in reversed(events) if e["stress"]), events[-1])
        return f"Hold {_word(last)} on {coach._count(last, first)}."
    return ""


def _trim(text, need):
    """Quote one safe saving. Never offer a replacement for the complete lyric."""
    if need <= 3:
        shorter = line_edit._tighten(text)
        if shorter != text:
            old, new = text.split(), shorter.split()
            for i, (a, b) in enumerate(zip(old, new)):
                if a != b:
                    if i+1 < len(old) and ("'" in b or "’" in b) and b.startswith(a):
                        return f"Try “{b}” for “{a} {old[i+1]}”."
                    break
    words = list(re.finditer(r"[A-Za-z][A-Za-z'’]*", text))
    choices = []
    for i in range(2, len(words)-2):
        a, b = words[i-1], words[i]
        if a[0].lower() in flow.FUNCTION or line_edit._NEGATIVE.search(a[0]):
            continue
        pause = text[a.end():b.start()].strip() in (",", ";", "!", "?", ".")
        if pause or b[0].lower() in line_edit._LINK | {"on", "all", "just", "by", "from"}:
            choices.append((abs(i-len(words)/2)-2*pause, i))
    if choices:
        _, i = min(choices)
        return f"Try splitting the thought before “{text[words[i].start():words[i+2].end()]}”."
    return "Keep the last word and shorten the run into it." if need <= 3 else "Try two shorter phrases."


def _line(line, start, width, stop, next_line, tapped, row_at, number, tempo, swing, rate, edge):
    first, offset = divmod(start, 16)
    n = min(width, stop-start)
    raw = line.text
    sounds = coach._sounds(raw[:320].replace("’", "'"))
    size = len(sounds)
    label = f"Line {line.index+1} · Bar {number(first)+1}" + (" · Tap" if tapped else "")
    info = dict(index=line.index, text=raw if len(raw) < 110 else raw[:107].rstrip()+"…", label=label)
    if not sounds or len(raw) > 320 or not 4 <= width <= 64:
        return dict(info, status="Check", cue="Use an English line between a quarter bar and four bars for this check.")
    info["label"] += f" · {size} syl"
    if n < 1 or (edge is not None and start >= edge):
        message = ("This starts past the section. Check the bar lengths above it."
                   if edge is not None and start >= edge else "Two entrances overlap. Check the next tap or bar number.")
        return dict(info, status="Check cue", cue=message)
    rows = [row_at(i) for i in range(first, first+6)]
    # Reserve a little separation for a strong entrance, especially when
    # the next tap cuts off part of this line's usual space.
    kick, back, _, onset, _ = coach._accents(rows, offset+n)
    hit = "kick" if kick else "backbeat" if back else ""
    room = n - int(bool(hit or onset) and next_line is not None and n >= 6)
    budget = max(1, min(room, int(room*15/tempo*rate)))
    if size > budget:
        need = size-budget
        boundary = (f"the {hit} on {_where(start+n)} of bar {number((start+n)//16)+1}" if hit else
                    f"line {next_line.index+1}" if next_line and n == stop-start else "the end of the phrase")
        tip = f"Aim for {budget} syllable{'s' if budget != 1 else ''} before {boundary}."
        if n < width:
            tip = f"Only {n/4:g} beat{'s' if n != 4 else ''} here. " + tip
        mark = next((s[0] for s in sounds if s[3] & coach._BREATH), None)
        advice = f"Give the break after “{mark}” more time." if mark else _trim(raw, need)
        return dict(info, status="Tighten", cue=f"{tip} {advice}", pressure=need)
    events = coach._place(sounds, n, offset, rows, first, tempo, swing, fixed=tapped)
    for event in events:
        event["bar"] = number(event["bar"]-1)+1
    if not events:
        return dict(info, status="Check cue", cue="Check where this line starts against the next entrance.")
    if marked := coach._marked_breath(events, number(first)):
        return dict(info, status="Breathe" if marked[0] else "Tighten", cue=marked[1])
    tail = events[-1]
    beat = _lean(events, number(first), False)
    # Air is useful only after the final vowel actually fits. Listen for
    # a reply from the lead or the kit before the next written start.
    rest = first*16+tail["step"]
    for at in range(rest+2, start+n):
        kick, back, _, lead, _ = coach._accents(rows, at-first*16)
        sound = "lead" if lead else "backbeat" if back else "kick" if kick else ""
        if sound:
            when = _where(at)
            if at//16 != first:
                when += f" of bar {number(at//16)+1}"
            lift = f"Lift after {_word(tail)}. Let the {sound} on {when} answer."
            return dict(info, status="Leave space", cue=lift)
    breath = line_edit._breath(raw, events, number(first))
    if breath:
        return dict(info, status="Breathe", cue=breath[1])
    if next_line and stop-rest <= 2 and stop-start <= width:
        word = next((e[0] for e in coach._sounds(next_line.text[:64].replace("’", "'"))), "")
        if word:
            return dict(info, status="Connect", cue=f"Clip {_word(tail)} to make room for “{word}” on the next line.")
    if not beat:
        beat = _lean(events, number(first), True)
    air = (rest+5)//4*4
    if next_line and air+4 <= start+n:
        # Point out a full open beat before a quick entrance. Otherwise
        # the accent itself is enough instruction for this bar.
        density = next_line.syllables / max(.25, coach._num(next_line.bars, 1))
        if density*tempo/240 > .8*rate:
            when = _where(air)
            if air//16 != first:
                when += f" of bar {number(air//16)+1}"
            beat += f" Breathe on {when} before line {next_line.index+1}."
    return dict(info, status="Count", cue=beat)


def _hook(lines, form, chart, origin, tempo, swing, rate):
    """Audition one complete line at the next hook. Repeated phrasing gets first listen."""
    hooks = [(i, end) for role, i, end in form if role == "Hook"]
    first, end = next((h for h in hooks if h[0] >= origin), hooks[0] if hooks else (None, None))
    rows = chart["bars"][first:min(first+2, end)] if first is not None else []
    singles, pairs = Counter(), Counter()
    options = []
    for line in lines:
        if len(line.text) > 110 or re.search(r"[<>{}]|https?://", line.text):
            continue
        sounds = coach._sounds(line.text.replace("’", "'"))
        words = tuple(s[0].lower() for s in sounds if s[1] == 1)
        singles[words] += 1
        pairs.update(set(zip(words, words[1:])))
        if (not 3 <= len(sounds) <= min(11, int(240/tempo*rate)) or len(words) < 2
                or words[-1] in flow.DANGLING or words[0] in ("and", "but", "because", "then", "while")
                or not any(w not in line_edit._LIGHT for w in words)):
            continue
        options.append((line, sounds, words))

    def rank(item):
        _, sounds, words = item
        echoed = any(pairs[p] > 1 and set(p)-line_edit._LIGHT for p in zip(words, words[1:]))
        return 5*(singles[words] > 1) + 2*echoed + sounds[-1][2] - .32*abs(len(sounds)-6)

    if not options:
        return
    def listen(item):
        events = coach._place(item[1], 16, 0, rows, first or 0, tempo, swing)
        if not events:
            return -100, events
        hit = line_edit._anchor(events)
        covered = sum(coach._accents(rows, e["step"])[3] for e in events if e["stress"])
        return rank(item) + 1.25*bool(hit) - .6*covered, events

    # Only audition a few strong candidates. Favor a line whose stressed
    # words can answer a real drum without competing with the lead.
    top = sorted(options, key=rank, reverse=True)[:4]
    (line, sounds, words), (_, events) = max(((q, listen(q)) for q in top), key=lambda v: v[1][0])
    if not events:
        return
    label = f"Hook idea · Line {line.index+1}"
    if first is not None:
        label += f" · Bar {first+1}"
    repeated = singles[words] > 1
    reason = "Bring this line back." if repeated else "Try this as the refrain."
    cue = reason + " " + _lean(events, first or 0, True)
    if len(rows) > 1:
        answer = coach._place(sounds, 16, 16, rows, first, tempo, swing, delay=2)
        if answer and (hit := line_edit._anchor(answer)):
            head = line_edit._anchor(events)
            if head and (head["word"], head["beat"]) == (hit["word"], hit["beat"]):
                cue += f" Repeat the same count in bar {first+2}."
            else:
                cue += f" Repeat it, leaning on {_word(hit)} at {hit['beat']} in bar {first+2}."
    return dict(index=line.index, label=label, text=line.text, status="Hook", cue=cue)


def review(sheet, row, *, chart=None, bpm=90, start=1, anchors=None, times=None, rate=1, passage=None, offset=0):
    """Use one parsed sheet and a compact score. Taps are samples on PC, seconds on phone."""
    chart = coach.clean_snapshot(chart) or {}
    tempo = coach._num(chart.get("bpm", bpm), 90, 30, 300)
    role, name, header, end, visit = _part(sheet, row)
    scoped = [ln for ln in sheet.lines if ln.index > header and (end is None or ln.index < end)]
    title = f"{name} · {tempo:g} BPM"
    if not scoped:
        return dict(title=title, summary="Write a few lines here, then check the section again.", hook=None, lines=[])
    # Review a manageable group around the cursor on very long pasted pages.
    total = len(scoped)
    active = next((i for i, ln in enumerate(scoped) if ln.index >= row), total-1)
    left = max(0, min(active-_LIMIT//2, total-_LIMIT))
    lines = scoped[left:left+_LIMIT]
    form, cursor = [], 0
    masks = chart.get("bars", [])
    for part, length in chart.get("form", ()):
        if cursor >= len(masks):
            break
        form.append((part, cursor, min(len(masks), cursor+length)))
        cursor += length
    anchor = _get(anchors, header) if header >= 0 else None
    if anchor is None and header <= 0 and coach._num(start) > 1:
        anchor = start
    choices = [(a, b) for r, a, b in form if r == role]
    base, edge, cycle = 0, None, None
    mapped = bool(masks)
    if anchor is not None:
        base = coach._num(anchor, 1, 1)-1
    elif header < 0 and isinstance(passage, dict) and type(passage.get("bar")) is int and 0 <= passage["bar"] < len(masks):
        base = passage["bar"]
        role = coach._role(passage.get("part"))
        title = f"{role} · {tempo:g} BPM"
        cycle = min(4, len(masks)-base)
    elif len(form) == 1 and form[0][0] == "Loop":
        cycle = len(masks)
    elif choices and visit < len(choices):
        base, edge = choices[visit]
    elif form:
        mapped = False
    if not mapped:
        base = coach._num(scoped[0].bar, 1, 1)-1
    elif edge is None and not cycle:
        edge = len(masks)
    if end is not None and (given := _get(anchors, end)) is not None:
        edge = min(edge or 9999, coach._num(given, 1, 1)-1)
    edge = round(edge*16) if edge is not None else None

    def number(i):
        return base+(i-base) % cycle if cycle else i

    def row_at(i):
        bar = number(i)
        return masks[bar] if mapped and 0 <= bar < len(masks) else coach._EMPTY

    def position(ln):
        value = _get(times, ln.index) if times is not None else ln.time
        tap = coach._num(value, -1, -1, 1e10)
        if tap >= 0 and type(value) is not bool:
            seconds = tap/coach._num(rate, 1, 1, 768000) - coach._num(offset, 0, -9999)
            return max(0, round(seconds*tempo/15)), True
        elapsed = coach._num(ln.bar)-coach._num(scoped[0].bar)
        return max(0, round(16*(base+elapsed))), False

    if end is not None:
        following = next((ln for ln in sheet.lines if ln.index > end), None)
        if following:
            step, tapped = position(following)
            if tapped:
                edge = min(edge, step) if edge is not None else step
    style = chart.get("style", "").lower()
    pace = 5.1 if style in ("rnb", "r&b") else 5.7 if "country" in style else 6.6
    swing = chart.get("swing", [0.]*4)
    report = []
    for i, line in enumerate(lines, left):
        t, tapped = position(line)
        width = round(16*coach._num(line.bars, 1, 0, 8))
        nxt = scoped[i+1] if i+1 < total else None
        stop = position(nxt)[0] if nxt else t+width
        if edge is not None:
            stop = min(stop, edge)
        report.append(_line(line, t, width, stop, nxt, tapped, row_at, number, tempo, swing, pace, edge))
    issues = [x for x in report if x["status"] in ("Tighten", "Check cue", "Check")]
    summary = "Beat grid" if mapped else "Practice grid · 4/4"
    if total > _LIMIT:
        summary += f" · {_LIMIT} of {total} lines"
    if issues:
        focus = max(issues, key=lambda x: x.get("pressure", 0))
        summary += f" · Check line {focus['index']+1} first."
    else:
        summary += " · Try these counts out loud."
    hook = _hook(lines, form, chart, base, tempo, swing, pace) if role == "Verse" and len(lines) >= 2 else None
    return dict(title=title, summary=summary, hook=hook, lines=report)
