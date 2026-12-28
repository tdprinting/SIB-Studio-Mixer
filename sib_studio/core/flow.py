"""Flow checker: finds the lines that throw off a bar and offers fixes you can drop in.

What "flow" means here (after Adams, "On the Metrical Techniques of Flow in Rap Music", and
Wadsworth & Needle on rhyme placement):
  - density: syllables per bar. Lines in a section should sit near the same count unless you
    switch flows on purpose (laid-back ~6-9 per bar, steady ~10-13, busy ~14-16, double-time 17+).
  - accents: stressed syllables are what land on the beat. A long pile-up of stressed syllables
    with nothing between them is hard to fit in the pocket and sounds choppy.
  - rhyme placement: the end rhyme should land on a strong (stressed) syllable; a line that
    ends on "the"/"to"/"of" lets the bar fizzle out.
  - rhyme scheme: a line whose ending doesn't answer its partner breaks the pattern the ear expects.
  - sound devices: alliteration (same opening consonant on nearby stressed words), assonance and
    internal rhyme make a bar bounce. They're shown as strengths and offered as boosts.

Every Issue carries Suggestions with a ready-made replacement line, so the GUI can insert it
with one click (and Ctrl+Z puts it back).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from statistics import median

from . import lyrics as L

WORD_RE = re.compile(r"[A-Za-z][A-Za-z']*")

FUNCTION = set("""a an the and or but nor so yet to of in on at by for with from as into onto upon off
is am are was were be been being do does did have has had will would shall should can could may might must
i me my you your he him his she her it its we us our they them their this that these those
who whom whose which what if than then just like""".split())

FILLER = ["like", "just", "really", "literally", "actually", "basically", "totally", "kinda", "sorta",
          "very", "so", "uh", "um", "yeah", "you know"]

# rap-friendly contractions: (pattern, replacement); each saves at least one syllable
CONTRACT = [
    (r"\bgoing to\b", "gonna"), (r"\bwant to\b", "wanna"), (r"\bgot to\b", "gotta"), (r"\btrying to\b", "tryna"),
    (r"\bi am\b", "I'm"), (r"\bi will\b", "I'll"), (r"\bi have\b", "I've"), (r"\bi would\b", "I'd"),
    (r"\byou are\b", "you're"), (r"\bwe are\b", "we're"), (r"\bthey are\b", "they're"),
    (r"\bit is\b", "it's"), (r"\bthat is\b", "that's"), (r"\bwhat is\b", "what's"), (r"\bthere is\b", "there's"),
    (r"\bdo not\b", "don't"), (r"\bdoes not\b", "doesn't"), (r"\bdid not\b", "didn't"), (r"\bcannot\b", "can't"),
    (r"\bcan not\b", "can't"), (r"\bwill not\b", "won't"), (r"\bis not\b", "ain't"), (r"\bare not\b", "ain't"),
    (r"\bbecause\b", "'cause"), (r"\babout\b", "'bout"), (r"\buntil\b", "'til"), (r"\bbefore\b", "'fore"),
    (r"\bprobably\b", "prolly"), (r"\beverything\b", "it all"), (r"\bmoney\b", "cash"), (r"\bdollars\b", "bucks"),
    (r"\bremember\b", "recall"), (r"\bfamily\b", "fam"), (r"\bbrother\b", "bro"), (r"\bpolice\b", "cops"),
    (r"\bautomobile\b", "car"), (r"\bbeautiful\b", "fine"), (r"\bmyself\b", "me"), (r"\bthemselves\b", "them"),
]

# short punchy adjectives/verbs for alliteration boosts, by opening sound (first CMU phone)
ALLIT_BANK = {
    "B": ["big", "bold", "bad", "bright", "brand-new", "broke"], "K": ["cold", "clean", "cool", "crazy", "cut-throat"],
    "D": ["deep", "dark", "dirty", "dope", "dead"], "F": ["fast", "fresh", "fly", "faded", "fake"],
    "G": ["gold", "grim", "gutter", "grown", "gritty"], "HH": ["hard", "hot", "hungry", "heavy", "high"],
    "JH": ["jaded", "juiced"], "L": ["loud", "lost", "lit", "lonely", "late"], "M": ["mad", "mean", "major", "mental"],
    "N": ["new", "nice", "numb", "nasty"], "P": ["pure", "proud", "paid", "poor", "plain"],
    "R": ["real", "raw", "rich", "rough", "rare"], "S": ["slick", "smooth", "sharp", "silent", "solid", "street"],
    "SH": ["shiny", "shady", "sharp"], "T": ["tough", "tight", "true", "top", "tired"], "TH": ["thick", "thirsty"],
    "V": ["vicious", "vivid"], "W": ["wild", "wise", "wicked", "wet"], "Y": ["young"], "CH": ["cheap", "chosen"],
    "Z": ["zoned"],
}

VOWEL_SET = L.VOWELS

try:
    from .writing import STOP as _STOP
except Exception:  # pragma: no cover
    _STOP = set()
# words that leave a line unfinished when they come last (pronouns like 'it'/'me' are fine endings)
DANGLING = set("a an the and or but nor of to in on at by for with from as into onto than if so my your his her our their".split())
WEAK = FUNCTION | _STOP | {"here", "there", "out", "up", "down", "yeah"}


@dataclass
class Suggestion:
    label: str                  # short button text: "Use contractions"
    new_text: str               # replacement for the line (may contain "\n" when it splits/merges)
    why: str = ""
    lines: int = 1              # how many lines this replaces (2 for a merge)


@dataclass
class Issue:
    kind: str                   # crowded | sparse | pileup | weak_end | rhyme_break | repeat_end | padding | too_fast
    severity: int               # 1 mild, 2 noticeable, 3 breaks the bar
    message: str
    span: tuple | None = None   # (start, end) character range inside the line to underline
    suggestions: list = field(default_factory=list)


@dataclass
class LineFlow:
    index: int                  # line number in the text (matches the editor block)
    text: str                   # the line as typed (without a "{2}" prefix)
    prefix: str                 # "{2} " etc. kept when rewriting
    section: str
    bars: float
    syllables: int
    per_bar: float
    stresses: list              # 1/0 per syllable
    words: list                 # (word, start, end, syllables, first_phone)
    allit: list = field(default_factory=list)       # [(start, end, sound)] strengths
    internal: list = field(default_factory=list)    # [(start, end)] words rhyming with the line's end
    issues: list = field(default_factory=list)

    @property
    def score(self):
        return max(0, 100 - sum(i.severity * 12 for i in self.issues))

    @property
    def rhythm(self):
        """Stress pattern for display: ● = stressed (lands on a beat), · = unstressed."""
        return "".join("●" if s else "·" for s in self.stresses)


@dataclass
class FlowReport:
    lines: list
    sections: dict              # name -> dict(per_bar, label, lines)
    score: int

    def issues(self):
        return [(ln, iss) for ln in self.lines for iss in ln.issues]


# ------------------------------------------------------------------ helpers
def flow_label(per_bar):
    if per_bar <= 0:
        return ""
    if per_bar < 9:
        return "laid-back"
    if per_bar < 13.5:
        return "steady"
    if per_bar < 17:
        return "busy"
    return "double-time"


def _word_stresses(word):
    ph = L.phones(word)
    st = [1 if p[-1] in "12" else 0 for p in ph if p[:2] in VOWEL_SET]
    if not st:
        st = [1]
    if len(st) == 1:                            # one-syllable words: content words carry the beat
        st = [0 if word.lower().strip("'") in FUNCTION else 1]
    return st


def _first_phone(word):
    ph = L.phones(word)
    return ph[0].rstrip("012") if ph else ""


def _rhymes(a, b):
    if not a or not b:
        return False
    a, b = a.lower(), b.lower()
    if a == b:
        return True
    ka, kb = L.slant_key(a, 1), L.slant_key(b, 1)
    return bool(ka) and ka == kb


def _tail_rhymes(a, b):
    """Stricter: same vowel sounds from the stressed vowel to the end (for internal rhymes)."""
    ka, kb = L.tail_key(a), L.tail_key(b)
    if not ka or ka != kb:
        return False
    if "-" in ka:                       # multi-syllable vowel match ("fire"/"higher") is enough
        return True
    pa, pb = (L.perfect_key(x) or "" for x in (a, b))
    strip = lambda k: re.sub(r"( S| Z)$", "", k)
    return strip(pa) == strip(pb)


def _split_prefix(raw):
    m = re.match(r"^(\s*\{(\d+(?:\.\d+)?)\}\s*)(.*)$", raw)
    if m:
        return m.group(1), m.group(3), float(m.group(2))
    return "", raw.strip(), None


def _syl(text):
    return L.line_syllables(text)


def _clean(text):
    text = re.sub(r"\s{2,}", " ", text).strip()
    text = re.sub(r"\s+([,.!?])", r"\1", text)
    text = re.sub(r"^[,\s]+", "", text)
    return text[:1].upper() + text[1:] if text else text


def _replace_last_word(text, new):
    ms = list(WORD_RE.finditer(text))
    if not ms:
        return text
    m = ms[-1]
    w = m.group(0)
    if w[:1].isupper() and len(ms) > 1:
        new = new.capitalize()
    return text[:m.start()] + new + text[m.end():]


# ------------------------------------------------------------------ analysis
def _analyse_line(i, raw, section, bars_per_line):
    prefix, text, nb = _split_prefix(raw)
    bars = nb if nb is not None else bars_per_line
    words, stresses = [], []
    for m in WORD_RE.finditer(text):
        w = m.group(0)
        st = _word_stresses(w)
        words.append((w, m.start(), m.end(), len(st), _first_phone(w)))
        stresses += st
    syl = len(stresses)
    ln = LineFlow(i, text, prefix, section, bars, syl, syl / max(bars, 0.25), stresses, words)
    # alliteration: 3+ content words close together (gap <= 2 words) sharing their opening consonant,
    # or 2 back-to-back. Vowel openings don't count (that's assonance territory).
    content = [(k, w) for k, w in enumerate(words) if w[0].lower() not in WEAK and w[4] and w[4][:2] not in VOWEL_SET]
    run = []
    for k, w in content:
        if run and w[4] == run[-1][1][4] and k - run[-1][0] <= 3:
            run.append((k, w))
        else:
            if len(run) >= 2 and (len(run) >= 3 or run[-1][0] - run[0][0] == 1):
                ln.allit.append((run[0][1][1], run[-1][1][2], run[0][1][4]))
            run = [(k, w)]
    if len(run) >= 2 and (len(run) >= 3 or run[-1][0] - run[0][0] == 1):
        ln.allit.append((run[0][1][1], run[-1][1][2], run[0][1][4]))
    # internal rhymes with the end word
    if len(words) >= 3:
        end = words[-1][0]
        for w in words[:-1]:
            if w[0].lower() not in WEAK and w[0].lower() != end.lower() and _tail_rhymes(w[0], end):
                ln.internal.append((w[1], w[2]))
    return ln


def analyse(text, bars_per_line=1.0, bpm=0.0, concept=""):
    """Look at every lyric line and flag what breaks the flow, with drop-in fixes."""
    raw_lines = (text or "").splitlines()
    section = ""
    lines = []
    for i, raw in enumerate(raw_lines):
        if not raw.strip():
            continue
        if L.is_section(raw.strip()):
            section = re.sub(r"[\[\]():]", "", raw.strip()).strip()
            continue
        lines.append(_analyse_line(i, raw, section, bars_per_line or 1.0))
    # themes for rhyme suggestions
    try:
        from . import writing as W
        themes = W.detect_themes(concept, text)
    except Exception:       # pragma: no cover
        W, themes = None, []
    secs = {}
    for ln in lines:
        secs.setdefault(ln.section, []).append(ln)
    song_base = median([ln.per_bar for ln in lines if ln.syllables]) if lines else 0
    sections = {}
    for name, group in secs.items():
        vals = [ln.per_bar for ln in group if ln.syllables]
        base = median(vals) if len(vals) >= 3 else (song_base or (median(vals) if vals else 0))
        sections[name] = dict(per_bar=base, label=flow_label(base), lines=len(group))
        _check_section(group, base, bpm, text, themes, W)
    score = round(sum(ln.score for ln in lines) / len(lines)) if lines else 100
    return FlowReport(lines, sections, score)


def _check_section(group, base, bpm, text, themes, W):
    # does this section have a rhyme scheme at all? (share of lines whose end rhymes with a neighbour)
    ends = [ln.words[-1][0] if ln.words else "" for ln in group]
    paired = [any(_rhymes(ends[k], ends[j]) for j in (k - 2, k - 1, k + 1, k + 2) if 0 <= j < len(ends) and j != k)
              for k in range(len(ends))]
    has_scheme = len(group) >= 4 and sum(paired) >= 0.6 * len(group)
    seen_ends = {}
    for k, ln in enumerate(group):
        if not ln.words:
            continue
        nxt = group[k + 1] if k + 1 < len(group) else None
        _density(ln, nxt, base, bpm)
        _pileup(ln)
        _weak_end(ln, group, k, ends, W, themes, text)
        if has_scheme and not paired[k] and not any(i.kind == "weak_end" for i in ln.issues):
            _rhyme_break(ln, group, k, ends, W, themes, text)
        e = ends[k].lower()
        j = seen_ends.get(e)
        phrase = (j is not None and len(ln.words) > 1 and len(group[j].words) > 1
                  and _rhymes(ln.words[-2][0], group[j].words[-2][0]))
        same_line = j is not None and ln.text.strip().lower() == group[j].text.strip().lower()
        if e and j is not None and k - j <= 4 and e not in FUNCTION and not phrase and not same_line:
            alts = [w for w, *_ in (W.ranked_rhymes(e, themes, text, limit=20) if W else [])
                    if abs(L.syllables(w) - L.syllables(e)) <= 1][:4]
            ln.issues.append(Issue("repeat_end", 1, f"Ends on '{e}' again (line {group[seen_ends[e]].index + 1}). "
                                   "Same-word rhymes feel lazy; a fresh word that rhymes hits harder.",
                                   (ln.words[-1][1], ln.words[-1][2]),
                                   [Suggestion(f"→ {a}", ln.prefix + _replace_last_word(ln.text, a),
                                               "Rhymes with the line it answers") for a in alts]))
        seen_ends.setdefault(e, k)


def _density(ln, nxt, base, bpm):
    if base <= 0 or not ln.syllables:
        return
    d = ln.per_bar - base
    tol = max(3.0, 0.28 * base)
    sugg = []
    if d > tol:
        sev = 3 if d > 2 * tol else 2
        # 1) contractions / tighter words  2) drop fillers  3) spread over 2 bars
        tight = ln.text
        for pat, rep in CONTRACT:
            tight = re.sub(pat, lambda m, rep=rep: rep if not m.group(0)[:1].isupper() else rep[:1].upper() + rep[1:],
                           tight, flags=re.I)
        if _syl(tight) < ln.syllables:
            sugg.append(Suggestion(f"Tighten words ({_syl(tight)} syl)", ln.prefix + _clean(tight),
                                   "Contractions and shorter words say the same thing in fewer syllables"))
        nofill = _drop_fillers(tight if _syl(tight) < ln.syllables else ln.text)
        if _syl(nofill) < min(ln.syllables, _syl(tight)):
            sugg.append(Suggestion(f"Cut filler words ({_syl(nofill)} syl)", ln.prefix + _clean(nofill),
                                   "Words like 'just', 'really', 'like' pad the bar without adding meaning"))
        if ln.per_bar >= 1.5 * base and not ln.prefix:
            sugg.append(Suggestion("Spread over 2 bars", "{2} " + ln.text,
                                   "Gives the line two bars so it can breathe (the {2} mark tells the app)"))
        ln.issues.append(Issue("crowded", sev,
                               f"Crowded: {ln.per_bar:.0f} syllables per bar where this section sits around {base:.0f}. "
                               "You'll have to rush it, and the words land off the beat.", None, sugg))
    elif d < -tol:
        sev = 2 if d < -2 * tol else 1
        end = ln.words[-1][0]
        sugg.append(Suggestion("Echo ad-lib", ln.prefix + ln.text.rstrip(" .,!") + f" ({end.lower()}!)",
                               "Fills the gap at the end of the bar with an ad-lib of the rhyme word"))
        boost = _alliteration_boost(ln)
        if boost:
            sugg.append(boost)
        if nxt is not None and nxt.index == ln.index + 1 and nxt.per_bar - base < -tol and not ln.prefix and not nxt.prefix:
            merged = ln.text.rstrip(" .,") + ", " + nxt.text[:1].lower() + nxt.text[1:]
            sugg.append(Suggestion("Merge with next line", merged,
                                   "Two short lines become one full bar", lines=2))
        ln.issues.append(Issue("sparse", sev,
                               f"Sparse: only {ln.syllables} syllables where this section sits around {base:.0f} per bar. "
                               "Either hold the words out on purpose, or fill the space.", None, sugg))
    if bpm and ln.per_bar * bpm / 240.0 > 7.5 and ln.per_bar > base + 1:
        ln.issues.append(Issue("too_fast", 1, f"About {ln.per_bar * bpm / 240.0:.1f} syllables a second at {bpm:.0f} BPM: "
                               "that's double-time speed. Fine if intended; practise it with the Teleprompter loop."))


def _drop_fillers(text):
    out = text
    for f in FILLER:
        out = re.sub(rf"(^|[\s,])({re.escape(f)})(?=[\s,.!?]|$)", r"\1", out, flags=re.I)
    return out


def _pileup(ln):
    best, run, start = 0, 0, 0
    pos = []                     # syllable -> word index
    for k, w in enumerate(ln.words):
        pos += [k] * w[3]
    bstart = 0
    for i, s in enumerate(ln.stresses):
        if s:
            if run == 0:
                start = i
            run += 1
            if run > best:
                best, bstart = run, start
        else:
            run = 0
    if best >= 5 and pos:
        w0, w1 = ln.words[pos[bstart]], ln.words[pos[min(bstart + best - 1, len(pos) - 1)]]
        sugg = []
        # give the run a breath: put a small unstressed word in the middle of it
        mid = pos[bstart + best // 2]
        if 0 < mid < len(ln.words):
            w = ln.words[mid]
            filler = "and" if ln.words[mid - 1][0].lower() not in ("and",) else "the"
            sugg.append(Suggestion(f"Add '{filler}' before '{w[0]}'", ln.prefix + ln.text[:w[1]] + filler + " " + ln.text[w[1]:],
                                   "A light syllable between hard ones lets the stresses fall on the beat"))
        ln.issues.append(Issue("pileup", 1 if best < 7 else 2,
                               f"{best} stressed syllables in a row ('{ln.text[w0[1]:w1[2]]}'). "
                               "Hard to keep in the pocket; it comes out choppy unless you want that staccato feel.",
                               (w0[1], w1[2]), sugg))


def _weak_end(ln, group, k, ends, W, themes, text):
    w = ln.words[-1]
    if w[0].lower() not in DANGLING or len(ln.words) < 3:
        return
    # suggestion: drop the weak word if the word before it can carry the rhyme
    strong = [x for x in ln.words[:-1] if x[0].lower() not in FUNCTION]
    if not strong:
        return
    prev = strong[-1]
    cut = ln.text[:prev[2]]
    sugg = [Suggestion(f"End on '{prev[0]}'", ln.prefix + _clean(cut), "The rhyme lands on a strong word")]
    partner = ends[k - 1] if k > 0 else (ends[k + 1] if k + 1 < len(ends) else "")
    if partner and W:
        for r, *_ in W.ranked_rhymes(partner, themes, text, limit=6)[:3]:
            sugg.append(Suggestion(f"Finish with '{r}'", ln.prefix + ln.text.rstrip(" ,.") + " " + r,
                                   f"Completes the phrase and lands on a word that rhymes with '{partner}'"))
    ln.issues.append(Issue("weak_end", 2, f"Ends on a weak word ('{w[0]}'). The rhyme should land on a stressed "
                           "syllable, on the beat; this one fizzles out.", (w[1], w[2]), sugg))


def _rhyme_break(ln, group, k, ends, W, themes, text):
    if not W:
        return
    # couplets are the default in rap: answer the line before (2nd of a pair) or after (1st)
    partner_k = k - 1 if k % 2 == 1 else k + 1
    if not (0 <= partner_k < len(group)) or not ends[partner_k]:
        partner_k = k - 1 if k > 0 else None
    if partner_k is None:
        return
    target = ends[partner_k]
    cur = ln.words[-1]
    cands = [w for w, *_ in W.ranked_rhymes(target, themes, text, limit=40)
             if abs(L.syllables(w) - cur[3]) <= 1 and w.lower() != cur[0].lower()][:4]
    sugg = [Suggestion(f"→ {c}", ln.prefix + _replace_last_word(ln.text, c), f"Rhymes with '{target}'") for c in cands]
    # also offer swapping in a word from inside the line that already rhymes (flip the order)
    ln.issues.append(Issue("rhyme_break", 2, f"Breaks the rhyme: '{cur[0]}' doesn't answer '{target}' "
                           f"(line {group[partner_k].index + 1}). The ear is waiting for the rhyme here.",
                           (cur[1], cur[2]), sugg))


def _alliteration_boost(ln):
    """Put a short adjective before a content word with the same opening sound."""
    for w in reversed(ln.words):
        word, s, e, syl, fp = w
        if word.lower() in FUNCTION or not fp or fp[:2] in VOWEL_SET:
            continue
        k = ln.words.index(w)
        before = ln.words[k - 1][0].lower() if k > 0 else ""
        bank = [a for a in ALLIT_BANK.get(fp, []) if a not in (word.lower(), before)]
        if bank:
            a = bank[0]
            return Suggestion(f"Add '{a} {word}'", ln.prefix + ln.text[:s] + a + " " + ln.text[s:],
                              f"Alliteration ('{a} {word}') adds a syllable and some bounce")
    return None


def strengths(ln):
    """Plain-language list of what's working in a line."""
    out = []
    for s, e, snd in ln.allit:
        out.append(f"alliteration: '{ln.text[s:e]}'")
    if ln.internal:
        out.append("internal rhyme: " + ", ".join(f"'{ln.text[s:e]}'" for s, e in ln.internal[:3]))
    return out
