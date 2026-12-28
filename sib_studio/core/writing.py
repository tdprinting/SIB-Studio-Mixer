"""Writing helper: live rhymes while you type + ideas that fit the song's concept.

Everything here is offline. Rhymes come from the bundled CMU dictionary (see lyrics.py).
"Ideas" come from a hand-written theme bank: each theme has trigger keywords, a word bank
and short line starters. The concept box and the lyrics you've already written decide
which themes are active; rhymes for the line you're answering are then ranked so words
that fit the theme (and that you haven't already used) come first.
"""
from __future__ import annotations

import re
from collections import Counter
from functools import lru_cache

from . import lyrics as L

# ---------------------------------------------------------------------------- theme bank
# keywords: words in the concept/lyrics that switch the theme on
# words:    vocabulary that fits the theme (used to rank rhymes + as a word bank)
# starters: half-lines to spark a bar; the rhyme word goes at the end
THEMES = {
    "Come-up": dict(
        keywords="bottom nothing broke struggle rise climb started came up mud grind poor block humble from",
        words="rise climb top bottom mud dirt ground broke grind patience work earn up start dream build lift "
              "level steps ladder growth gain shine prove came made fight hunger chase late night rent struggle "
              "humble ceiling floor door roof road",
        starters=["Started with nothing but a dream and a", "Came from the bottom, every step was a",
                  "Used to count coins, now I'm counting the", "Nobody believed it, so I built my own",
                  "Every no they told me turned into a", "From the mud to the light, I kept my"]),
    "Money": dict(
        keywords="money cash rich bands paper racks bag bread stack million dollar bank wealth paid",
        words="cash bands racks bag bread paper stacks bank vault safe rich wealth paid profit gold check "
              "deal invest fortune million green coins wallet stack rolls spend save worth price cost own "
              "business boss",
        starters=["Stacking up paper till it touch the", "Every deal I close, another", "Money talk but I just let it",
                  "Count it twice, never trust a", "Bag secure, now I'm thinking about the",
                  "Got a plan for every dollar and a"]),
    "Grind": dict(
        keywords="grind work hustle late nights focus sleep early dedication discipline practice studio booth",
        words="grind work hustle focus late nights sleep alarm early studio booth practice discipline sweat "
              "routine pressure clock time effort push drive goal plan task mission motion progress repeat "
              "bars notes verses",
        starters=["Up before the sun, I been chasing the", "No days off, I'm in love with the",
                  "Studio lights on, I'm in here till the", "While they was sleeping I was perfecting the",
                  "Same routine but I'm sharper every", "Locked in the booth, turning pain into"]),
    "Pain": dict(
        keywords="pain hurt scars tears cry broken lost dark demons trauma struggle sad grief alone cold",
        words="pain scars tears rain storm cold dark alone broken heavy weight wound bleed ache grief lost "
              "shadow night silence empty hollow burden ghosts demons fight survive heal mend bruise chains "
              "pressure",
        starters=["Carry all this weight but I never let it", "Scars on my soul but they taught me to",
                  "Cried in the dark so nobody saw the", "Every wound I got turned into a",
                  "Demons in my head but I'm louder than the", "Pain was my teacher, I studied the"]),
    "Loyalty": dict(
        keywords="loyal loyalty day ones brothers team squad family trust real ride crew gang",
        words="loyal real trust day ones brothers team squad crew family ride side bond blood word promise "
              "code circle together stand back support true solid respect honor faith count",
        starters=["Day ones with me, we been down since the", "Real ones never switch when it's",
                  "Keep my circle small, every link is", "My word is my bond, I don't break a",
                  "We ride together, no matter the", "If you with me, then I'm with you through the"]),
    "Betrayal": dict(
        keywords="fake snake betray switched traitor lie lies two-faced backstab envy jealous haters",
        words="fake snake lies switch knife back betray envy jealous mask smile shade grass venom bite "
              "trust broken cut ties distance enemy traitor secrets whisper rumors faces games",
        starters=["Smiling in my face while they plotting my", "Cut the snakes off, now the grass is",
                  "Thought you was my brother, now you just a", "Same ones that doubted want a piece of the",
                  "I see through the mask and the", "Learned the hard way, trust is a"]),
    "Love": dict(
        keywords="love girl her baby heart relationship romance ride or die kiss forever",
        words="love heart soul baby queen forever kiss touch eyes smile warm hold close mine together "
              "devotion beauty glow fire passion trust ride vibe night moon sweet",
        starters=["Every time you smile, I forget about the", "You my peace when the world get",
                  "Hold me down when I'm far from the", "Could have anyone but I chose the",
                  "Your love hit different, like the", "We was made for each other, like the"]),
    "Heartbreak": dict(
        keywords="heartbreak breakup ex left gone over miss cheated lonely goodbye",
        words="gone goodbye leave left miss memories photos ex alone cold empty tears broken shattered "
              "regret apart distance silence lies ghost healing closure last call text",
        starters=["Read your last text like a thousand", "Thought we was forever, now it's just",
                  "Still got your pictures but I'm burning the", "You left me in the cold with the",
                  "Every song remind me of the", "I'm better on my own, now I see the"]),
    "Street": dict(
        keywords="street streets block hood corner trap city projects sirens police",
        words="block streets corner hood city sirens lights concrete alley night trap stories survive "
              "pressure code rules risk danger cops court bail cell freedom neighborhood",
        starters=["Grew up on the block where the", "Sirens singing lullabies, I was raised by the",
                  "Concrete taught me lessons that no school could", "Every corner got a story and a",
                  "Streets don't love you, they just test your", "Made it out the hood but I kept the"]),
    "Family": dict(
        keywords="mom mother dad father family son daughter kids grandma brother sister home",
        words="mama mother father family son daughter kids home blood name legacy proud sacrifice "
              "lessons table roof provide protect future generations love blessing raise",
        starters=["Mama worked two jobs so I could chase the", "Doing this for family, they the reason for the",
                  "Want my kids to never know about the", "Put my last name on the",
                  "Grandma told me pray when you feel the", "Every win I get, I bring it back to the"]),
    "Faith": dict(
        keywords="god pray faith blessed heaven church soul spirit angel lord grace believe",
        words="pray faith blessed grace heaven soul spirit angels light god believe hope sky above "
              "mercy guide path purpose calling miracle trust peace saved",
        starters=["Thank God for the blessings and the", "Pray every night that I keep my",
                  "Angels on my shoulder when I walk through the", "Faith over fear when I'm facing the",
                  "Heaven got a plan even when I can't see the", "Grace kept me standing in the"]),
    "Flex": dict(
        keywords="flex drip ice chain fresh designer whip shine boss goat best king winning confident",
        words="drip ice chain fresh shine flex whip wrist gold diamonds designer style king boss crown "
              "winning best top first legend goat swagger presence glow wave lane",
        starters=["Walk in the room and they feeling the", "Ice on my wrist, it's colder than the",
                  "They copy my wave but they can't find the", "Crown on my head, I'm the king of the",
                  "Different breed, I'm in a class of my", "I don't chase trends, I set the"]),
    "Fame": dict(
        keywords="fame famous industry label deal fans stage spotlight crowd tour viral charts",
        words="fame stage lights crowd fans spotlight tour label deal charts radio viral cameras "
              "interview headline sold out arena encore mic name noise",
        starters=["Spotlight on me but I'm still the same", "Sold out the venue, they screaming the",
                  "Label want the rights but I own the", "Cameras flashing, can't forget the",
                  "Fans know the words to every", "Industry games but I'm playing the"]),
    "Mind": dict(
        keywords="mind mental anxiety depression thoughts overthinking head peace therapy stress",
        words="mind thoughts head peace stress anxious overthink quiet calm noise pressure therapy "
              "breathe balance focus clarity heavy voices war healing patience",
        starters=["Overthinking every move till I lose the", "Trying to find peace in the middle of the",
                  "Voices in my head, I had to turn down the", "Breathe in, breathe out, let go of the",
                  "Fighting a war that nobody else can", "Learning to be still in the"]),
    "Night": dict(
        keywords="night shadows dark moon midnight booth eyes red blue city lights late",
        words="night shadows dark moon midnight stars city lights neon eyes red blue booth smoke "
              "silence echo glow fade dawn sleep dreams streets late",
        starters=["Shadows in the booth when the city gets", "Red eyes, blue eyes, we awake through the",
                  "Midnight thoughts got me writing the", "Neon on the window, I'm alone with the",
                  "Moonlight on my pages while the", "Late night sessions turning into the"]),
    "Legacy": dict(
        keywords="legacy forever remember history legend immortal time future name generations",
        words="legacy forever history legend name future time remember stone story chapters "
              "generations mark echo immortal timeless built foundation monument",
        starters=["Writing my name where the legends", "When I'm gone I want my story to",
                  "Building something that outlives the", "Every bar a brick in the",
                  "Time is the only thing I can't get", "They'll remember the sound and the"]),
}

STOP = set("""a an the and or but if then so to of in on at by for with from up down out over under is are was were
be been being am i me my mine you your yours he him his she her hers it its we us our they them their this that
these those there here what who whom which when where why how all any each few more most other some such no nor not
only own same than too very can will just don should now im i'm you're it's dont don't cant can't aint ain't got get
gotta gonna wanna like yeah uh ay oh hey let lets do does did done""".split())

_WORDS_RE = re.compile(r"[A-Za-z][A-Za-z']*")


@lru_cache(maxsize=None)
def _theme_words(name):
    return frozenset(THEMES[name]["words"].split())


@lru_cache(maxsize=None)
def _theme_keys(name):
    return frozenset(THEMES[name]["keywords"].split()) | _theme_words(name)


def _tokens(text):
    return [w.lower().strip("'") for w in _WORDS_RE.findall(text or "")]


def detect_themes(concept="", text="", top=3):
    """-> [(theme, score)] best first. The concept counts 3x more than the lyrics."""
    c = Counter(t for t in _tokens(concept) if t not in STOP)
    l = Counter(t for t in _tokens(text) if t not in STOP)
    scores = []
    for name in THEMES:
        keys = _theme_keys(name)
        kw = set(THEMES[name]["keywords"].split())
        s = sum(3 * n * (2 if w in kw else 1) for w, n in c.items() if w in keys)
        s += sum(n * (1.5 if w in kw else 1) for w, n in l.items() if w in keys)
        if s:
            scores.append((name, round(s, 1)))
    scores.sort(key=lambda x: -x[1])
    return scores[:top]


# ---------------------------------------------------------------------------- rhyme target
def _lyric_lines(text):
    """-> list of (line_index, text, section) for real lyric lines."""
    out, section = [], ""
    for i, raw in enumerate(text.splitlines()):
        s = raw.strip()
        if not s:
            continue
        if L.is_section(s):
            section = s
            continue
        out.append((i, re.sub(r"^\{[\d.]+\}\s*", "", s), section))
    return out


def last_word(line):
    w = _WORDS_RE.findall(line or "")
    return w[-1].strip("'") if w else ""


SCHEMES = ["Previous line", "Two lines up (ABAB)", "Section's main rhyme"]


def rhyme_target(text, line_index, scheme="Previous line"):
    """The word the line at line_index should rhyme with. -> (word, source_line_index) or ("", -1).
    Only looks at lines above, inside the same section."""
    lines = _lyric_lines(text)
    cur_section = ""
    for i, raw in enumerate(text.splitlines()):
        if i > line_index:
            break
        if raw.strip() and L.is_section(raw.strip()):
            cur_section = raw.strip()
    above = [(i, t) for i, t, s in lines if i < line_index and s == cur_section]
    if not above:
        return "", -1
    if scheme.startswith("Two") and len(above) >= 2:
        i, t = above[-2]
        return last_word(t), i
    if scheme.startswith("Section"):
        keys = Counter(L.tail_key(last_word(t)) for _, t in above if last_word(t))
        if keys:
            k, n = keys.most_common(1)[0]
            if n >= 2:
                for i, t in reversed(above):
                    if L.tail_key(last_word(t)) == k:
                        return last_word(t), i
    i, t = above[-1]
    return last_word(t), i


def typing_prefix(line_text, col):
    """Letters of the word being typed just before the cursor ('' if the cursor isn't at a word end)."""
    left = line_text[:col]
    m = re.search(r"([A-Za-z']+)$", left)
    if not m:
        return ""
    if col < len(line_text) and re.match(r"[A-Za-z']", line_text[col]):
        return ""      # cursor is in the middle of a word
    return m.group(1).lower()


@lru_cache(maxsize=256)
def _rhymes_cached(word):
    return L.find_rhymes(word, 120)


def used_end_words(text):
    return Counter(last_word(t).lower() for _, t, _ in _lyric_lines(text) if last_word(t))


def ranked_rhymes(target, themes=(), text="", prefix="", limit=40):
    """Rhymes for target, best first, as [(word, kind, tag)].
    kind: perfect | multi | slant.  tag: theme name if the word fits an active theme, else ''."""
    if not target:
        return []
    r = _rhymes_cached(target.lower())
    used = used_end_words(text)
    tw = {name: _theme_words(name) for name, _ in themes} if themes else {}
    out = []
    base = {"multi": 0.0, "perfect": 0.4, "near": 1.2}
    for kind in ("multi", "perfect", "near"):
        for rank, w in enumerate(r.get(kind, [])):
            if prefix and not w.startswith(prefix):
                continue
            tag = next((name for name, words in tw.items() if w in words), "")
            score = base[kind] + rank / 60.0 - (1.5 if tag else 0) + (2.0 if used.get(w) else 0)
            out.append((score, w, "slant" if kind == "near" else kind, tag))
    seen, res = set(), []
    for score, w, kind, tag in sorted(out):
        if w not in seen:
            seen.add(w)
            res.append((w, kind, tag))
    return res[:limit]


def word_card(word):
    """Dictionary facts for one word."""
    w = (word or "").lower().strip("'")
    if not w:
        return {}
    ph = L.phones(w)
    known = w in L._load()
    return dict(word=w, syllables=L.syllables(w), sounds=" ".join(p.rstrip("012").lower() for p in ph),
                known=known, rhyme_sound=L.perfect_key(w) or "")


# ---------------------------------------------------------------------------- ideas
def suggestions(concept, text, line_index, scheme="Previous line", prefix=""):
    """Everything the Ideas tab shows for the line being written."""
    themes = detect_themes(concept, text)
    target, src = rhyme_target(text, line_index, scheme)
    endings = ranked_rhymes(target, themes, text, prefix, 40) if target else []
    themed_endings = [e for e in endings if e[2]][:12]
    bank = []
    used = set(_tokens(text))
    for name, _ in themes:
        for w in THEMES[name]["words"].split():
            if w not in bank and w not in used:
                bank.append(w)
    sketches = []
    ends = [w for w, _, _ in themed_endings]
    ends += [w for w, _, _ in endings if w not in ends]
    ends = ends[:10]
    for ti, (name, _) in enumerate(themes or []):
        for si, st in enumerate(THEMES[name]["starters"]):
            if ends:
                sketches.append(f"{st} … {ends[(ti * 3 + si) % len(ends)]}")
            else:
                sketches.append(f"{st} …")
    if not themes:
        sketches = []
    return dict(themes=themes, target=target, target_line=src, endings=endings, themed_endings=themed_endings,
                word_bank=bank[:40], sketches=sketches[:10], tips=writing_tips(concept, text, line_index))


def writing_tips(concept, text, line_index=-1):
    tips = []
    lines = _lyric_lines(text)
    if not lines:
        if concept.strip():
            tips.append("Start with the hook: one short line that says the concept in your own words, then build verses around it.")
        else:
            tips.append("Type your song's concept above (e.g. 'came up from nothing, loyal to my day ones') to get themed ideas.")
        return tips
    syl = [L.line_syllables(t) for _, t, _ in lines]
    avg = sum(syl) / len(syl)
    cur = next(((i, t) for i, t, _ in lines if i == line_index), None)
    if cur:
        s = L.line_syllables(cur[1])
        if len(lines) >= 4 and s > avg + 5:
            tips.append(f"This line has {s} syllables (your average is {avg:.0f}). Trim it, or start it with {{2}} to give it two bars.")
        elif len(lines) >= 4 and 0 < s < avg - 5:
            tips.append(f"Short line ({s} syllables vs {avg:.0f} average). Good for impact, or add an internal rhyme.")
    ends = used_end_words(text)
    for w, n in ends.most_common(2):
        if n >= 3:
            alts = [x for x, _, _ in ranked_rhymes(w, (), text, "", 6) if x != w][:4]
            tips.append(f"You've ended {n} lines on '{w}'. Switch it up: {', '.join(alts)}." if alts else
                        f"You've ended {n} lines on '{w}'.")
    content = Counter(t for t in _tokens(text) if t not in STOP and len(t) > 3)
    for w, n in content.most_common(1):
        if n >= 5:
            tips.append(f"'{w}' shows up {n} times. Unless it's the hook, try a fresh image.")
    sections = [s for _, _, s in lines]
    if len(lines) >= 8 and not any(re.search(r"hook|chorus", s, re.I) for s in sections):
        tips.append("No [Hook] yet. A hook is usually 2–4 short lines that repeat and sum up the concept.")
    # rhyme density in the last 4 lines
    last = [last_word(t) for _, t, _ in lines[-4:]]
    if len(last) == 4:
        keys = [L.tail_key(w) for w in last]
        if len(set(keys)) == 4:
            tips.append("Your last 4 lines don't rhyme with each other. Try pairing them up (AABB) or alternating (ABAB).")
    if concept.strip():
        ck = [t for t in _tokens(concept) if t not in STOP and len(t) > 3]
        missing = [w for w in ck if w not in content]
        if ck and len(missing) == len(ck) and len(lines) >= 6:
            tips.append(f"Your concept mentions {', '.join(ck[:3])}, but the lyrics haven't touched it yet.")
    return tips[:5]
