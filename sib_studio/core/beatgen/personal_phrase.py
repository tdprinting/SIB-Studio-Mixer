"""Build a short call and response around the writer's own words, offline."""
from __future__ import annotations

import re

from .. import flow, lyrics, writing
from . import verse_book


_WEAK = flow.DANGLING | set("never not no without don't wont won't can't cant didn't isn't ain't i'm we i".split())


def _safe(s):
    return (bool(s.strip()) and not lyrics.is_section(s.strip()) and bool(lyrics.WORD_RE.search(s))
            and not re.search(r"[<>{}\[\]\x00-\x1f\x7f-\x9f\u2028-\u202e\u2066-\u2069]|https?://", s, re.I))


def _breaks(source):
    """Prefer a whole clause and a reasonable breath on each side."""
    candidates = []
    for gap in re.finditer(r" +", source):
        a, b = source[:gap.start()], source[gap.end():]
        if not (_safe(a) and _safe(b)) or writing.last_word(a).lower() in _WEAK:
            continue
        m, n = (lyrics.line_syllables(s.replace("’", "'")) for s in (a, b))
        if min(m, n) < 2:
            continue
        pause = a[-1] in ",.?!:;—…"
        if not pause and (min(m, n) < 3 or re.match(r"and (?:i|me|you|him|her)\b", b, re.I)
                          or re.search(r"\b(?:since|when|while|unless|until|because)$", a, re.I)):
            continue
        turn = b.split()[0].lower() in {"but", "and", "then", "till", "before", "when", "while", "so", "if", "since"}
        phrase = b.split()[0].lower() in {"at", "in", "on", "under", "over", "with", "by", "from",
                                          "back", "across", "through", "against", "i", "he", "she", "we", "you"}
        if not (pause or turn or phrase):
            continue
        cost = abs(m-n) - 6*pause - 3*turn
        candidates.append((cost, a, b))
    return sorted(candidates)


_REQUEST = re.compile(
    r"^(?:(?:can|could|would) you )?(?:please )?"
    r"(?:(?:write|draft|give|make)(?: me)?|help me write|i (?:need|want)) "
    r"(?:(?:a|an|some) )?(?:short )?(?:(?:\d{1,2}|four|eight|sixteen)(?:[ -]bar)? )?"
    r"(?:(?:rap|hip[ -]hop|melodic trap|trap|r&b|country) )?"
    r"(?:lyrics|bars?|verses?|hook|chorus|song) (?:about|on) (.+)$", re.I)


# Open calls let the writer supply an unfamiliar subject verbatim as
# the answer. Use short ones when the beat leaves less time to sing.
_CALLS = {
    "sound": ("I'd know that sound through two closed doors", "One note, I'm ten again",
              "The last sound on the stairs", "Turn it up for me"),
    "place": ("One place I could draw by heart", "Where'd we lose the time",
              "Our last stop before the sun came up", "Meet me where we met"),
    "object": ("I wrapped it in my Sunday shirt", "One thing I kept",
               "Guess what turned up in the bottom drawer", "I'd know it by touch"),
    "open": ("You asked me what I still remember", "Funny what I miss",
             "The part I left out of the story", "Say that part again"),
}
_AFTER = {
    "sound": ("I keep a little of that tune", "It finds me in a crowded room",
              "I hum along", "Two notes wrong"),
    "place": ("I count the windows from the street", "I know the one beside your seat",
              "One window lit", "Where we used to sit"),
    "object": ("I run my thumb along the side", "A little less of you each time",
               "A faded mark", "I know it in the dark"),
    "open": ("My finger taps the table twice", "I take a breath and tell it right",
             "My fingers tap", "It all comes back"),
}
# A specific action can be stronger than an incidental mood word. Each
# opening has its own follow-up, including the shorter performance.
_ACTIONS = {
    "stitch": ("I bite the thread and pull it tight", "The knot stays tucked away from sight",
               "I bite the thread", "One last stitch"),
    "fold": ("My thumbnail runs along the crease", "I make it small enough to keep",
             "One more crease", "Small enough to keep"),
    "pipes": ("Two knocks for yes and one for no", "I put my ear against the wall",
              "Two taps for yes", "One tap for no"),
    "instrument": ("My fingers play the chorus on my knee", "A silent solo meant for only me",
                   "My fingers play", "My knee keeps time"),
    "shadow": ("A streetlight draws a ring around my feet", "For once I get the pavement to myself",
               "One pool of light", "Just me tonight"),
    "stayed": ("My bag is packed beside the same front door", "The wheels have worn two dents into the floor",
               "Same packed bag", "Same front step"),
    "unreached": ("My finger gets there on a paper map", "One crooked line, I trace it back",
                  "Ink on a map", "I trace it back"),
    "train": ("The rails keep humming long after it’s gone", "I let that note go on and on",
              "The rails still hum", "I let it fade"),
    "practice": ("One note at a time, I let it ring", "The note that used to crack begins to sing",
                 "One note at a time", "I let it ring"),
    "absent": ("I drew one in the margin of my book", "The paper thins each time I look",
               "I drew one once", "In pencil marks"),
}
_LEADS = {verse_book._words(s) for groups in (_CALLS, _AFTER, _ACTIONS) for lines in groups.values() for s in lines}


class _Prompt(str):
    """A question for the writer. Keep scanning the line but offer no insertion."""


def _question(source, stem, negative, place):
    """Ask for a consequence in the writer's scene without asserting it happened."""
    if negative:
        if re.match(r"^(?:i|we) (?:won t|refuse|will not) ", stem):
            return _Prompt(f"Keep “{source}”. What do you choose instead? Start the next line with that action.")
        return _Prompt(f"Keep “{source}” as written. What happens around you in that moment?")
    if place:
        return _Prompt(f"Which sound would you recognize in {place[1]} with your eyes closed? Try it in the next bar.")
    if re.match(r"^(?:i|we) (?:hear|heard|listen|listened) ", stem):
        return _Prompt(f"After “{source}”, what answers that sound? Give it the next bar.")
    if re.match(r"^(?:i|we) (?:hide|hid|keep|kept|tuck|tucked) .+ (?:in|inside|under|behind|into) ", stem):
        return _Prompt(f"Stay with “{source}”. What small detail gives the hiding place away?")
    if " / " in source:
        return _Prompt(f"Keep your pause. What happens just after “{source.split(' / ')[-1]}”?")
    return _Prompt(f"Stay with “{source}”. What can you hear or feel in that moment? Try that detail next.")


def _action(source, stem, earlier, short):
    """Only unbriefed verses. Keep negated journeys and literal verbs distinct."""
    from . import line_edit
    for group in _ACTIONS.values():
        for a, b in (group[:2], group[2:]):
            if stem == verse_book._words(a):
                return (b,)
            if stem == verse_book._words(b):
                return _Prompt("What happened just after that? Try one detail only you could add.")
    if (stem in _LEADS or stem in verse_book._STORY_LINES or stem in verse_book._STARTERS
            or _REQUEST.match(source) or verse_book._event(stem)):
        return
    stem = re.sub(r"\b(don|won|didn|couldn|wouldn|can)t\b", r"\1 t", stem)
    direct = verse_book._direct(stem)
    negative = line_edit._NEGATIVE.search(source.replace("’", "'"))
    place = re.search(r"\b(?:in|to|from|out of) ([A-Z][a-z]+(?: [A-Z][a-z]+){0,2})[.!?]?$", source)
    absent = re.fullmatch(r"(?:i (?:never had|wouldn t buy|couldn t buy|didn t own) (?:a|an)|"
                          r"(?:someone|they) stole (?:my|the)) (.+)", stem)
    trip = re.match(r"^i (?:never|didn t|couldn t|did not|could not) "
                    r"(?:(?:made|make) it (out of|to)|set foot in) (.+)", stem)
    if re.match(r"^i (?:don t|do not) miss .+ i miss ", stem):
        actual = re.split(r"\bi miss ", source, flags=re.I)[-1]
        return _Prompt(f"Stay with what you miss in “{actual}”. What sound or habit brings it back?")
    if trip and (place or direct == "desert" or trip[2] in ("town", "this town", "my town")):
        key = "stayed" if trip[1] == "out of" else "unreached"
    elif trip:
        return _question(source, stem, negative, None)
    elif re.match(r"^i (?:(?:never|didn t|won t|couldn t|did not|will not) (?:take|board|catch|took|caught)|missed) "
                  r"(?:the|that|a|my) (?:last |first |early |late )?train\b", stem):
        key = "train"
    elif re.match(r"^i train (?:my voice|my ear|to sing)\b", stem):
        key = "practice"
    elif re.search(r"\b(?:i|we) (?:tap|knock on) (?:the|these|our) pipes\b", stem):
        key = "pipes"
    elif direct in (None, "desert", "night", "town") and not negative and re.match(
            r"^i fold(?:ed)? .+ (?:in|into|on) (?:a |the |my )?(?:napkin|map|matchbook|paper)\b", stem):
        key = "fold"
    elif re.match(r"^i left my (?:old )?(?:trumpet|violin|banjo|fiddle|flute|saxophone|guitar) (?:at|in|by) ", stem):
        key = "instrument"
    elif re.match(r"^i left my shadow (?:at|in|by) ", stem):
        key = "shadow"
    elif re.match(r"^i train (?:for|to|with|in|at|my) ", stem):
        return _Prompt(f"Stay with “{source}”. Which part of the practice do you repeat? Let it set the rhythm.")
    elif direct or len(stem.split()) < 5:
        return
    elif any(s in verse_book._STORY_LINES or s in _LEADS or verse_book._direct(s)
             for raw in earlier[-6:] if (s := verse_book._words(raw[:240]))):
        return
    elif absent and verse_book._image(absent[1]):
        key = "absent"
    elif not negative and re.search(r"\b(?:(?:i|we) (?:stitch|sew|sewed|embroider)|stitched|embroidered)\b", stem):
        key = "stitch"
    elif len(source) <= 90 and (re.match(r"^(?:i|we) ", stem) or " / " in source and " my " in stem):
        return _question(source, stem, negative, place)
    else:
        return
    full, _, quick, _ = _ACTIONS[key]
    return (quick, full) if short else (full, quick)


def _kind(subject):
    from . import line_edit
    words = verse_book._words(subject)
    parts = words.split()
    if (not 1 <= len(parts) <= 8 or line_edit._NEGATIVE.search(subject.replace("’", "'"))
            or not re.fullmatch(r"[A-Za-z][\w '’-]*[a-zA-Z]", subject)):
        return None
    if words in _LEADS:
        return None
    direct = verse_book._direct(words)
    if direct not in (None, "family", "court", "door", "studio"):
        return None
    # Avoid introducing a preamble before a full sentence or a request.
    if parts[0] not in {"my", "your", "our", "his", "her", "the", "an", "a", "that", "those", "these"}:
        if len(parts) > 3 or set(parts) & flow.FUNCTION:
            return None
    if any(w in {"i", "we", "you", "they", "it", "was", "were", "am", "is", "are", "will", "do", "did",
                 "has", "had", "have", "but", "and", "or", "when"} for w in parts[1:]):
        return None
    end = parts[-1]
    if end in ("harmonica", "chimes", "banjo", "guitar", "violin", "piano", "whistle", "trumpet", "saxophone"):
        return "sound"
    if end in ("diner", "laundromat", "rink", "fair", "pier", "apartment", "market", "arcade", "carnival"):
        return "place"
    if end in ("compass", "key", "comb", "glove", "ring", "wallet", "coin", "locket", "scarf", "medal"):
        return "object"
    return "open" if not direct else None


def _cuts(raw, limit):
    """Offer the full thought, a self-contained pickup or a rhyming noun phrase."""
    from . import line_edit
    norm = verse_book._words(raw)
    if (not norm or len(raw) > 180 or len(raw.split()) > 26 or not _safe(raw) or _REQUEST.match(raw)
            or norm in verse_book._STORY_LINES or norm in verse_book._STARTERS or norm in _LEADS):
        return []
    candidates = [(raw, "whole")]
    if (not line_edit._NEGATIVE.search(raw.replace("’", "'"))
            and not re.search(r"\b(?:unless|until|but|except|if)\b", norm)):
        for _, left, right in _breaks(raw):
            if len(left.split()) >= 3 and re.match(r"^(?:by|with|from|in|at|on|and|under|when|against)\b", right, re.I):
                candidates.append((left.rstrip(",;:"), "call"))
            elif re.match(r"^(?:I|we|you|they) ", right, re.I) and re.match(r"^(?:Every|On|At|By) ", left, re.I):
                candidates.append((right, "call"))
        end = re.search(r"\b(?:my|your|the|our|his|her|that|those|these|a|an) [\w'’]+(?: [\w'’]+){0,2}[.!?]?$",
                        raw, re.I)
        if end and end.start() and not (set(verse_book._words(end[0]).split()[1:]) & flow.FUNCTION):
            candidates.append((end[0][:1].upper()+end[0][1:], "tag"))
    for_fit = []
    for line, kind in candidates:
        n = lyrics.line_syllables(line.replace("’", "'"))
        if 3 <= n <= limit and writing.last_word(line).lower() not in _WEAK:
            for_fit.append((line, kind, n))
    return for_fit


def _refrains(verses, current, width, bpm):
    """Lift two adjacent lines into a shorter refrain in their original order."""
    from . import flow_coach
    limit = min(9, width, round(4.3*width*15/bpm))
    rows = [_cuts(s, limit) for s in verses[-12:]]
    for age, (one, two) in enumerate(reversed(list(zip(rows, rows[1:])))):
        for a, left, m in one:
            for b, right, n in two:
                if left == right == "whole" or a == b:
                    continue
                if any(verse_book._words(s) in current for s in (a, b)):
                    continue
                rhyme = flow_coach._rhyme(writing.last_word(a), writing.last_word(b))
                if "tag" in (left, right) and (left != right or rhyme < 1):
                    continue
                price = .9*age + abs(m-n) + .4*(abs(5-m)+abs(5-n)) - 2*rhyme
                yield price, a, b


def _title(lines, history, theme, width, bpm):
    """Borrow a whole personal line from the verse, never a fragment of a negative."""
    known = verse_book._STORY_LINES
    chosen = verse_book.topic(theme)
    remembered = next((known[line] for line in reversed(history) if line in known), None)
    limit = min(10, width, round(4.5*width*15/bpm)+1)
    candidates = []
    for i, raw in enumerate(reversed(lines)):
        norm = verse_book._words(raw)
        if (not norm or norm in known or norm in verse_book._STARTERS or norm in _LEADS or len(raw) > 240
                or not _safe(raw) or _REQUEST.match(raw) or raw.endswith((",", ":", ";", "—"))):
            continue
        plain = raw.replace("’", "'")
        n = lyrics.line_syllables(plain)
        if not 3 <= n <= limit or writing.last_word(plain).lower() in _WEAK:
            continue
        key = verse_book._story(raw, "", "", ())
        if chosen and chosen != verse_book._STORIES[key][0]:
            continue
        candidates.append((key != remembered, key == "detail", i//4, abs(n-6), i, raw))
    return min(candidates)[-1] if candidates else ""


# Short, verbatim phrases bounded by the writer's pauses or grammar.
# Require lower case inside an image, leaving names and initials alone.
_IMAGE = re.compile(
    r"\b(?i:my|your|our|the|a|an|that|these|those)(?: [a-z]{2,18}){1,3}?"
    r"(?=$|[,.;?!]| (?:in|at|on|of|under|above|out|behind|through|beside|with|by|for|from|"
    r"against|till|and|where|when|[a-z]{3,}ed)\b)")


def _tag_pair(earlier, source, goal, limit, strict):
    """When no scene fits, answer with two images from the current verse."""
    from . import flow_coach, line_edit
    pieces = []
    previous = ""
    used = verse_book._words(source)
    tags = set(source.lower().split(", "))
    matched = set()
    for age, raw in enumerate(reversed([*earlier[-4:], source])):
        if len(raw) > 180:
            break
        line = line_edit._PREFIX.sub("", raw.strip(), count=1)
        norm = verse_book._words(line)
        if (not _safe(line) or _REQUEST.match(line) or any(c in line for c in '"“”')
                or norm in verse_book._STORY_LINES or norm in _LEADS or norm in verse_book._STARTERS
                or verse_book._direct(norm) or verse_book._CHANGED.search(norm)
                or line_edit._NEGATIVE.search(line.replace("’", "'")) or re.search(r"\b(?:if|unless|except|but)\b", norm)):
            break
        if not age:
            continue
        if age == 1:
            previous = line
        for m in _IMAGE.finditer(line):
            tag = m[0]
            if tag.lower() in tags:
                matched.add(tag.lower())
                continue
            words = tag.lower().split()[1:]
            if (len(words) == 1 and not tag.lower().startswith(("my ", "your ", "our "))
                    or set(words) & line_edit._LIGHT or words[-1].endswith(("ing", "ed"))
                    or tag.lower() in used or tag == line):
                continue
            count = lyrics.line_syllables(tag)
            if 2 <= count <= 6:
                pieces.append((age, tag, words[-1], count))

    # An accepted tag can be answered with the actual preceding clause.
    if len(tags) == 2 and matched == tags:
        echo = re.search(r"(?:, | and | (?=just to ))((?:I|we|you|they|just to) [a-z ’']+)[.!?]?$", previous)
        if (echo and 3 <= lyrics.line_syllables(echo[1]) <= limit
                and flow_coach._rhyme(goal, writing.last_word(echo[1])) > 0):
            return echo[1][:1].upper()+echo[1][1:]

    # Cap comparisons on a long pasted stanza. Newest phrases come first.
    pieces = pieces[:12]
    options = []
    for i, a, head, m in pieces:
        for j, b, tail, n in pieces:
            if i == j or head == tail or m+n > limit:
                continue
            hit = flow_coach._rhyme(goal, tail)
            internal = flow_coach._rhyme(head, tail) == 2
            if hit < 1 and (strict or not internal or hit < 0):
                continue
            price = -(8 if strict else 3)*hit - 5*internal + .4*(i+j) + .5*abs(m-n) + (i < j)
            options.append((price, a[0].upper()+a[1:]+", "+b[0].lower()+b[1:]))
    return min(options)[1] if options else None


def make(source, role, theme, widths, bpm, take, *, reply=False, history=(), current=(),
         concept="", style="", target="", verses=(), earlier=()):
    """Return a placement-ready pair, a treatment label, and the choice number."""
    from . import flow_coach as coach, line_edit
    source = source.strip() if isinstance(source, str) else ""
    hook = role in ("Hook", "Pre-Hook")
    callback = hook and not reply and not source and bool(verses)
    lifts = []
    if callback:
        if not theme:
            lifts = sorted(_refrains(verses, current, min(widths), bpm))
        source = _title(verses, history, theme, widths[0], bpm) or (lifts[0][1] if lifts else "")
    if not source:
        return ("Place the cursor on a lyric first." if reply else
                "Type a subject or phrase in the song idea field. A comma marks a good place to breathe.")
    if len(source) > 240 or not _safe(source):
        return "Choose one plain lyric or phrase, up to 240 characters. Leave out headings and links."
    request = not reply and _REQUEST.match(source)
    if request:
        source = request[1].strip()
        if not _safe(source):
            return "Give your idea a few words to sing."
    words = source.replace("’", "'")
    ends = target or writing.last_word(words)
    count = lyrics.line_syllables(words)
    if not request and (count > sum(widths) or len(source.split()) > 45):
        return "Try a shorter thought, or increase Bars per line before fitting this phrase."
    key = verse_book._story(words, concept, theme, history, current if reply else ())
    verse, refrain = verse_book._material(key, words, concept, current)
    # The beat map and the writer's bar setting both affect the available
    # seconds. A double-time kit with two bars can still fit a long phrase.
    seconds = widths[1]*15/bpm
    voice = verse_book._order(style)[0]
    pace = 3.5 if hook else (4.7, 4., 3.8, 4.1)[voice]
    clipped = seconds*pace < 8
    body = verse[4:]+verse[:4] if clipped else verse
    group = refrain if hook else body
    other = body if hook else refrain
    used = set(current if hook else history)
    norm = verse_book._words
    stem = norm(source)
    # Continue after a chosen alternative, even if the writer changed the
    # tempo, opened the other editor or left the subject field empty.
    positions = {norm(s): i for i, s in enumerate(group)}
    # Identify pairs before rotating or removing lines already on the sheet.
    # Otherwise a rhyme can pick the payoff before its setup or a reply can
    # switch to the short version while a full couplet is still available.
    setups = {b: norm(a) for a, b in zip(group[::2], group[1::2])}
    preferred = set(group[:4])
    index = next((positions[s]+1 for s in reversed(history) if s in positions), 0)
    group = group[index:]+group[:index]
    fresh = [s for s in group if norm(s) not in used and norm(s) != stem]
    present = stem in current or any(stem == a+" "+b for a, b in zip(current, current[1:]))
    choices = {}

    def add(a, b, kind, price):
        if not (_safe(a) and _safe(b)):
            return
        sizes = [lyrics.line_syllables(v.replace("’", "'")) for v in (a, b)]
        if any(n < 1 or n > w for n, w in zip(sizes, widths)):
            return
        pressure = sum(max(0., n*bpm/(15*w)-pace-.7)**2 for n, w in zip(sizes, widths))
        choices.setdefault((a, b), (price+1.6*pressure, kind))

    if request and hook and verses and not theme:
        content = set(stem.split()) - flow.FUNCTION
        lifts = [(price, a, b) for price, a, b in _refrains(verses, current, min(widths), bpm)
                 if content and content <= set(norm(a+" "+b).split())]
    for price, a, b in lifts:
        add(a, b, "From your verse", -40+price)
    if reply and earlier and key == "detail" and stem not in verse_book._STORY_LINES:
        for price, a, b in _refrains([earlier[-1], source], (), min(widths), bpm):
            tag = a+", "+re.sub(r"^(?:My|Your|The|His|Her|Our|A|An|These|Those|That) ", lambda m: m[0].lower(), b)
            if (coach._rhyme(writing.last_word(a), writing.last_word(b)) == 2
                    and lyrics.line_syllables(tag) <= round(seconds*pace+1) and norm(tag) not in used):
                add(source, tag, "Echo the rhyme", -7+price)
    if reply and role == "Verse" and not (theme or concept or choices) and len(earlier) >= 2:
        tag = _tag_pair(earlier, source, ends, min(widths[1], round(seconds*pace)), bool(target))
        if tag and norm(tag) not in used:
            add(source, tag, "From your verse", -25)
    detail = source.rstrip(".!?") if request else source
    group_name = (_kind(detail) if not theme and stem not in verse_book._STORY_LINES
                  and stem not in verse_book._STARTERS else None)
    if reply and stem in _LEADS:
        for lines in _AFTER.values():
            for a, b in (lines[:2], lines[2:]):
                if norm(a) == stem and norm(b) not in used:
                    add(source, b, "Same image", -14)
    elif group_name and (present or reply):
        lines = _AFTER[group_name]
        a, b = lines[2:] if clipped or hook else lines[:2]
        if not {norm(a), norm(b)}.intersection(used):
            pair = (source, a) if reply else (a, b)
            add(*pair, "Same image", -23)
    elif not reply and not present and not theme:
        if request and key not in verse_book._EVENTS and re.match(r"^\w+ing ", detail, re.I):
            for _, a, b in _breaks(detail):
                if b.lower().startswith(("at ", "in ", "on ")):
                    add(a, b, "About your idea", -26)
        for j, call in enumerate(_CALLS.get(group_name, ())):
            if norm(call) not in history:
                # Match the length and vowel of a call to the requested subject.
                match = coach._rhyme(writing.last_word(call), writing.last_word(detail))
                balance = abs(lyrics.line_syllables(call)-count)
                price = -28+j*.2+2*((j % 2) != (clipped or hook))+.35*balance-match
                title = detail[:1].upper()+detail[1:] if request else detail
                add(call, title, "From your verse" if callback else "About your idea", price)

    if reply and stem in verse_book._STARTERS:
        # Moving from Starter to My line should keep the same narrator.
        title, slot, _ = verse_book._STARTERS[stem]
        verse_pair, chorus = verse_book._SCENES[title][slot]
        pool = chorus if hook else verse_pair+verse_book._FOLLOW[title][slot]
        start = next((j+1 for j, line in enumerate(pool) if norm(line) == stem), 0)
        for i, line in enumerate(pool[start:]):
            if norm(line) not in used:
                add(source, line, "Same scene", -12+i*2)

    if reply and role == "Verse" and not (choices or theme or concept):
        if answer := _action(source, stem, earlier, clipped):
            if isinstance(answer, _Prompt):
                return answer
            for i, line in enumerate(answer):
                if norm(line) not in used and lyrics.line_syllables(line.replace("’", "'")) <= 6.6*seconds:
                    add(source, line, "Same image", i*4)
            if not choices:
                return _Prompt("Give this answer more room or write the next detail in your own words.")
            ranked = sorted(choices, key=lambda k: choices[k][0])
            index = take % len(ranked)
            return ranked[index], "Same image", index, len(ranked)

    if (reply and stem not in verse_book._STORY_LINES and stem not in verse_book._STARTERS
            and not verse_book._CHANGED.search(stem)):
        options = {word for scene, word in verse_book._RETURNS if scene == key}
        if options:
            word = coach._borrow(ends, "", words, earlier, options)
            if word:
                answers = verse_book._RETURNS[key, word]
                for j, answer in enumerate(answers[::-1] if clipped or hook else answers):
                    if norm(answer) not in used and lyrics.line_syllables(answer) <= widths[1]:
                        add(source, answer, "Rhyme callback", -10+4*j)
                        break

    # A first use keeps the writer's exact words. Once they are in the
    # current section, offer fresh couplets before offering a refrain.
    if not reply and (present or request and key != "detail") and not (request and choices):
        for i in range(0, len(fresh)-1, 2):
            add(*fresh[i:i+2], "About your idea" if request else "Next two lines", -15+i*.8)
    if request and choices:
        ranked = sorted(choices, key=lambda k: choices[k][0])
        index = take % len(ranked)
        return ranked[index], choices[ranked[index]][1], index, len(ranked)
    breaks = [] if callback else _breaks(source)
    negative = line_edit._NEGATIVE.search(words)
    if not reply and not present:
        for j, (cost, a, b) in enumerate(breaks):
            if count >= 7 or a[-1] in ",!?." or count > widths[0]:
                add(a, b, "Two thoughts", -5+max(0, cost)*.3+6*j)
            if hook and j < 2 and 2 <= lyrics.line_syllables(b) <= 5 and not negative:
                echo = b.rstrip("!?.,")
                add(a, echo+", "+b, "Double the tag", -6+7*j)
    if hook and not negative:
        for _, a, b in breaks[:2]:
            if 2 <= lyrics.line_syllables(b) <= 6 and count >= 5 and norm(b) not in used:
                add(source, b, "Echo the ending", 1.5)
    if hook and count <= 7 and not reply and not present and not callback:
        add(source, source, "Repeat it late", 4)
    for i, answer in enumerate(fresh+list(other)):
        if norm(answer) in used or norm(answer) == stem:
            continue
        match = coach._rhyme(ends, writing.last_word(answer))
        size = lyrics.line_syllables(answer)
        # Prefer the next line of the chosen pair. Outside it, favour a
        # new couplet and a vowel that carries through the requested scheme.
        order = .65*i + .9*(i % 2) + 8*(i >= len(fresh))
        if not i and (index or key in verse_book._OBJECTS):
            order -= 3.5
        if not target and answer in setups and setups[answer] not in used and setups[answer] != stem:
            order += 3
        # Keep deliberate hook repeats, but try another complete verse
        # couplet before rhyming the writer's last word with itself.
        if match < 0 and not (hook or index or target):
            order += 2
        if not hook and index and answer not in preferred and answer in group:
            order += 6
        fit = .22*abs(size-min(11, max(4, seconds*pace)))
        cost = order + fit - (2.1 if target and not index else 1.2)*match
        kind = "From your verse" if callback else "Hook answer" if hook else "Call and answer"
        add(source, answer, kind, cost)
        if not reply and i < 3 and count <= 8 and not callback:
            add(answer, source, "Save the title" if hook else "Set the scene", cost+2.8)
    if not choices:
        if not fresh:
            return "Add another detail to your line or subject to start a fresh scene."
        return "Give the phrase more room in Bars per line, or shorten it before adding an answer."
    ranked = sorted(choices, key=lambda k: choices[k][0])[:5]
    index = take % len(ranked)
    chosen = ranked[index]
    return chosen, choices[chosen][1], index, len(ranked)
