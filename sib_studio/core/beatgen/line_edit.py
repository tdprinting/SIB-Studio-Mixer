"""Delivery and opt-in, single-line lyric revisions. No text leaves the notebook."""
from __future__ import annotations

import re

from . import flow_coach as coach
from .. import flow, lyrics


_PREFIX = re.compile(r"([ \t]*)(?:\{(\d+(?:\.\d+)?)\}[ \t]*)?")
_NEGATIVE = re.compile(
    r"\b(?:not|no|never|neither|nor|none|nothing|nowhere|nobody|cannot|without|barely|hardly|"
    r"[a-z]+n't|(?:ai|ca|do|does|did|wo|would|could|should|is|are|was|were|has|have|had|must)nt)\b", re.I)
_LINK = {"but", "then", "and", "when", "while", "before", "until", "because", "if", "yet", "so"}
_PARTICIPLES = set("been seen heard felt kept walked stayed tried taken left lost made known waited".split())
_VERBS = set("be keep leave stay meet wait go find ride make take hold pay see hear write call come catch "
             "turn run drive sing tell put bring give let look show carry say get walk stand sleep".split())
_LIGHT = flow.FUNCTION | _LINK | set("through above over under behind around between about across before "
                                     "have has had will would can could should might it this that these those".split())
_SHORT = {"i am": "'m", "we are": "'re", "you are": "'re", "they are": "'re",
          "he is": "'s", "she is": "'s", "it is": "'s"}
_AUX = re.compile(r"(?<![\w'-])(I|i|[Yy]ou|[Ww]e|[Tt]hey|[Hh]e|[Ss]he|[Ii]t) "
                  r"(am|are|is|will|have)(?= ([a-z]+)\b)")


def _tighten(body):
    """Keep negatives, names, similes, intensifiers, emphasis and end words intact."""
    if _NEGATIVE.search(body.replace("’", "'")) or any(c in body for c in '"“”'):
        return body

    def shorten(m):
        subject, aux, following = m.groups()
        if aux == "will" and following in _VERBS:
            suffix = "'ll"
        elif aux == "have" and subject.lower() in ("i", "you", "we", "they") and following in _PARTICIPLES:
            suffix = "'ve"
        elif (following.endswith("ing") and len(following) >= 5) or following in ("here", "ready", "still", "home"):
            suffix = _SHORT.get(m[0].lower())
        else:
            suffix = None
        if not suffix:
            return m[0]
        return subject + (suffix.replace("'", "’") if "’" in body else suffix)

    # A bare hesitation between commas is optional. "Like", "just" and
    # "really" can change a comparison, a time reference or an emphasis.
    body = re.sub(r", (?:um|uh|erm), (?=\w)", " ", body, count=1)
    return _AUX.sub(shorten, body)


def _anchor(events):
    return next((e for beat in ("backbeat", "kick") for e in events if e["stress"] and e["accent"] == beat
                 and e["word"].lower() not in _LIGHT and e["word"].isalpha() and len(e["word"]) >= 3), None)


def _delivery(events, first):
    if not events:
        return "Break at a change of thought, or give this line more beats."
    strong = [e for e in events if e["stress"]]
    anchor = _anchor(events)
    tail = strong[-1] if strong else events[-1]
    cue = f"Come in on {events[0]['beat']}. "
    if anchor:
        cue += f"Land “{anchor['word']}” with the {anchor['accent']} on {coach._count(anchor, first)}."
    else:
        cue += f"Lean on “{tail['word']}” at {coach._count(tail, first)}."
    if marked := coach._marked_breath(events, first):
        return cue + " " + marked[1]
    # Hear an internal rhyme in the writer's own words. Avoid changing
    # the subject to force a dictionary rhyme.
    if tail["word"].lower() not in flow.DANGLING:
        for e in strong:
            if e["step"]+2 <= tail["step"] and coach._rhyme(e["word"], tail["word"]) == 2:
                if e is anchor:
                    return cue + f" Answer it with “{tail['word']}” on {coach._count(tail, first)}."
                return cue + (f" Echo “{e['word']}” on {coach._count(e, first)} "
                              f"with “{tail['word']}” on {coach._count(tail, first)}.")
    if anchor and tail["word"] != anchor["word"]:
        cue += f" Let “{tail['word']}” land on {coach._count(tail, first)}."
    return cue


def _emphasis(body, events):
    hit = _anchor(events)
    if not hit or not hit["word"].islower() or _NEGATIVE.search(body.replace("’", "'")):
        return None
    words = [m for m in lyrics.WORD_RE.finditer(body.replace("’", "'")) if m[0].strip("'")]
    j = sum(e["part"] == 1 for e in events if e["step"] <= hit["step"]) - 1
    if j < 0 or j >= len(words):
        return None
    start, end = words[j].span()
    if (body[start:end] != hit["word"] or start and body[start-1] not in " \t"
            or end < len(body) and body[end] not in " \t.,!?;"):
        return None
    return body[:start] + hit["word"].upper() + body[end:]


def _breath(body, events, first):
    """Only mark natural word boundaries with space in the performed rhythm."""
    if not events or "/" in body or _NEGATIVE.search(body.replace("’", "'")):
        return None
    words = [m for m in lyrics.WORD_RE.finditer(body.replace("’", "'")) if m[0].strip("'")]
    onsets = [i for i, e in enumerate(events) if e["part"] == 1]
    if len(words) != len(onsets):
        return None
    choices = []
    for j in range(1, len(words)):
        i = onsets[j]
        if min(i, len(events)-i) < 3:
            continue
        left, right = words[j-1], words[j]
        join = body[left.end():right.start()]
        if left[0].lower() in flow.FUNCTION or not join.endswith(" "):
            continue
        punctuation = join.strip() in (",", ".", "!", "?", ";", "—", "…")
        if not punctuation and (join.strip() or right[0].lower() not in _LINK):
            continue
        a, b = events[i-1], events[i]
        gap = b["time"] - a["time"]
        if not coach._breath_room(b["step"] - a["step"], gap):
            continue
        weight = gap + .25*punctuation + .17*(b["step"] % 4 == 0) - .025*abs(i-len(events)/2)
        choices.append((weight, right.start(), i))
    if not choices:
        return None
    _, pos, i = max(choices)
    a, b = events[i-1], events[i]
    return (body[:pos] + "/ " + body[pos:],
            f"Take a quick breath after “{a['word']}”. Come back on {coach._count(b, first)} with “{b['word']}”.")


def preview(raw, *, chart=None, section="Verse", bar=0, bpm=90, bars=1, fixed=False, tapped=False):
    """Compare exact text against its current bar. Each proposal changes only this row."""
    if (not isinstance(raw, str) or len(raw) > 320 or len(raw.splitlines()) != 1
            or lyrics.is_section(raw.strip()) or re.search(r"[\x00-\x08\x0a-\x1f\x85\u2028\u2029<>]|https?://", raw)):
        return None
    m = _PREFIX.match(raw)
    prefix, body = m[0], raw[m.end():]
    span = float(m[2]) if m[2] else coach._num(bars)
    if not .25 <= span <= 4 or not body.strip() or "{" in body or "}" in body:
        return None
    data = chart if isinstance(chart, dict) and chart.get("flow") == 1 else {}
    first, rows, swing = coach._window(data, section, int(coach._num(bar)))
    tempo = coach._num(data.get("bpm", bpm), 90, 40, 260)
    choices = []

    def read(line, length):
        sounds = coach._sounds(line.replace("’", "'"))
        width = round(length*16)
        count = len(sounds)
        rate = count*tempo/(15*width)
        offset = round(16*(coach._num(bar) % 1))
        placed = coach._place(sounds, width, offset, rows, first, tempo, swing, fixed=tapped)
        meter = (f"{count} syllable{'s' if count != 1 else ''} · "
                 f"{length:g} bar{'s' if length != 1 else ''} · {rate:.1f} per second")
        return count, rate, placed, meter

    count, rate, events, meter = read(body, span)
    if not 1 <= count <= 64:
        return None
    tight = _tighten(body)
    if tight != body and not lyrics.is_section(tight.strip()):
        size, _, placed, pacing = read(tight, span)
        if 0 < size < count:
            choices.append(dict(label="Tighter wording", text=prefix + tight,
                                meter=pacing, cue=_delivery(placed, first),
                                note=f"Save {count-size} syllable{'s' if count-size > 1 else ''}. Keep the same ending."))
    pause = _breath(body, events, first)
    if pause:
        choices.append(dict(label="Mark a breath", text=prefix + pause[0], meter=meter,
                            cue=pause[1], note="The slash marks a pause. Your words and bar length stay the same."))
    if not fixed and not m[2] and span < 2 and count <= 32 and (not events or rate > 6.3):
        _, _, placed, pacing = read(body, 2)
        if placed:
            choices.append(dict(label="Spread over two bars", text=prefix + "{2} " + body, meter=pacing,
                                cue=_delivery(placed, first),
                                note="Adds {2} to this line. Later lines on the grid will start later."))
    accent = _emphasis(body, events)
    if accent:
        choices.append(dict(label="Mark the accent", text=prefix + accent, meter=meter,
                            cue=_delivery(events, first), note="Lean on the word in capitals. Keep the same rhythm."))
    return dict(raw=raw, meter=meter, cue=_delivery(events, first), choices=choices,
                clock=(f"Bar {first+1}" if rows else "Practice") + f" · {tempo:g} BPM")
