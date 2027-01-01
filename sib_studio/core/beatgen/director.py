"""Offline Beat Director. Read a brief, write a performance, check the band.

All work is deterministic given the same seed, options and optional study.
A saved take contains its decisions. Playback never consults the library.
"""
from __future__ import annotations

import random
import re
import statistics

from . import director_band, director_memory as memory, director_score as score, director_theme
from . import director_reply, director_story, director_taste as taste, engine, prompt, song_lead, song_pocket, theory
from .brain import melody_features

_NAMES = {"space": "Leave room", "lift": "Big hook", "pulse": "Driving drums"}
_NUMBERS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
_HOOK = r"(?:hook|chorus|refrain)"
_TOP = r"(?:hi[ -]?)?hats?"
_ROLES = ("Intro", "Verse", "Hook", "Bridge", "Outro")


_RESERVE = re.compile(
    r"\b(?P<lane>(?:hi[ -]?)?hats?|bass|sub|808s?) only (?:in|on|during|for) (?:the )?"
    r"(?:hooks?|chorus(?:es)?|refrain)\b(?![ -](?:[0-9]|one|two|three|and|or|&|only)\b)", re.I)


def entrances(text):
    """Distinguish a late entrance from 'only hats in the hook' (a solo)."""
    def reserve(m):
        if re.search(r"(?:\bonly|\band|\bwith only|[+&])\s+(?:the\s+)?$", m.string[:m.start()], re.I):
            return m[0]
        return "save " + m["lane"] + " for the hook"
    return _RESERVE.sub(reserve, text or "")


def brief(idea):
    """Interpret a small musical vocabulary. Other fields belong to the editor."""
    t = entrances(idea).lower().replace("’", "'")
    def has(pattern):
        return bool(re.search(r"\b(?:"+pattern+r")\b", t))
    ask = {}
    from . import director_recall, director_register
    if hand := director_register.request(t):
        ask['register'] = hand
    if director_recall.request(t):
        ask["recall"] = True
    if figure := director_reply.request(t):
        ask["figure"] = figure
    if gesture := director_story.request(t):
        ask["story"] = gesture
    if m := re.search(r"\b([2-6]|two|three|four|five|six)[ -]notes?\b", t):
        ask["count"] = _NUMBERS.get(m[1]) or int(m[1])
    for key, term in (("rise", "rising|ascending|climbing"), ("fall", "falling|descending|downward"),
                      ("reach", "leaping|soaring"), ("turn", "stepwise"), ("pulse", "repeated[ -]note|repeated")):
        if has(f"(?:{term}) (?:[a-z0-9-]+ ){{0,2}}(?:motif|theme|figure|melody|notes?|riff|lead|hook)"):
            ask["shape"] = key
            break
    if has("staccato|short notes|clipped (?:notes|lead|melody|hook)|muted plucks"):
        ask["gate"] = "short"
    elif has("long notes|let (?:it|the notes|the lead|the melody) ring|(?:sustained|ringing) (?:lead|melody|hook)"):
        ask["gate"] = "ring"
    if has(r"(?:hold|stretch|sustain) (?:the )?(?:first|opening) note|long (?:opening|first) note"):
        ask["hold_first"] = True
    if has("syncopated|off[ -]?beat (?:melody|riff|hook)"):
        ask["syncopate"] = True
    if has(r"(?:sparse|empty|open|quiet|stripped[ -]back|spacious|bare|roomy|minimal) verses?|"
           r"(?:leave|make|give|lots of|plenty of) (?:some )?(?:room|space)|room (?:for|to)|"
           r"less busy|space for (?:vocals|rap|a singer)|let (?:it|the verses?) breathe"):
        ask["room"] = True
    if has(r"(?:big(?:ger)?|huge|wide|anthemic|full|explosive|lift(?:ing)?) (?:final |last )?"
           r"(?:\w+ )?"+_HOOK+r"|"+_HOOK+r" (?:opens up|lifts|hits hard|explodes)|"
           r"lift (?:the )?(?:last |final )?"+_HOOK):
        ask["lift"] = True
    if has(r"(?:driving|punchy|bouncing|rolling|hard[ -]hitting|forward) (?:drums|rhythm|groove|pocket|beat)"
           r"|drum[ -]led|more bounce"):
        ask["pulse"] = True
    if has(r"(?:save|hold|keep|delay|wait (?:on|for)) (?:the )?"+_TOP+
           r" (?:back )?(?:until|for|till)|(?:late|delayed) "+_TOP):
        ask["late_hats"] = True
    if has(r"(?:save|hold|keep|delay) (?:the )?(?:bass|sub|808s?) (?:back )?(?:until|for|till)|"
           r"bass (?:arrives|enters|comes in) (?:on|in|at) (?:the )?"+_HOOK):
        ask["late_bass"] = True
    if has("staggered (?:return|entrance|build)|rebuild the drums|drums back in stages|"
           "bring (?:the )?drums back (?:slowly|gradually)|build (?:up )?(?:the )?bridge"):
        ask["pickup"] = True
    if has(r"(?:stop|silence|pause|cut|air|break) (?:right )?before (?:the )?(?:final|last) "+_HOOK):
        ask["stop"] = True
    if has(r"(?:no|without|avoid|skip)(?: a| any)? (?:stops?|silence|pauses?|cuts?|breaks?)|play through"):
        ask["through"] = True
        ask.pop("stop", None)
    if has("no (?:new )?melody|keep the melody|keep the hook|same melody"):
        ask["keep"] = True
    return ask


def _shape(guide):
    """Read broad sections, not audio samples, exact pitches or song titles."""
    if not guide or "shape" not in guide:
        return []
    rows = guide["shape"]
    roles = {r[2] for r in rows["sections"]}
    if not {1, 2} <= roles or any(n > 128 for _, n, *_ in rows["sections"]):
        return []
    form = []
    for start, count, role, _ in rows["sections"]:
        power = statistics.mean(b[3] for b in rows["bars"][start:start+count])
        # The players use the Hook/Verse energy threshold for their hands.
        base, width = ((28, 18), (64, 21), (92, 8), (43, 30), (24, 16))[role]
        form.append([_ROLES[role], count, round(base+width*power/7)])
    return form


def _theme(p, request, data):
    if (not song_lead.active(p) or p["style"] == "country" or p.get("vocal_hook")
            or request.get("keep") or p.get("custom_sections")
            or "melody" in p["design"].get("omit_parts", ())
            or (p.get("rap") or {}).get("color") == "anthem"):
        return
    specific = any(key in request for key in ("count", "shape", "gate", "hold_first", "syncopate", "riff", "register"))
    # Preserve other performances too. A new melodic approach is especially
    # useful on measured imports, which already supply an arrangement.
    if not specific and (p["fixed_harmony"] and not data.get("vamp") or p["design"].get("manual_comp")
                         or "source" not in data and p["seed"] % 5 in (1, 4)):
        return
    result = None
    if "riff" in request:
        from . import director_riff
        result = director_riff.develop(p, request)
        if result:
            data["riff"] = 1
    if not result:
        result = director_theme.develop(p, request)
    if not result:
        return
    from . import director_register
    line, kind, shape, size = result
    p["melody"] = director_register.place(p, line, request)
    data["theme"] = [kind, shape, size]
    if request.get("count"):
        data["opening"] = size
    p["counter"] = song_lead.answers(p)
    p["melody_rhythms"], p["melody_steps"] = melody_features(p["melody"], p["root"], p["scale"])
    p["design"].pop("hook_accents", None)
    if any(steps := song_pocket.cues(p)):
        p["design"]["hook_accents"] = steps


def _priority(mode, ask):
    if mode in memory.MODES:
        return mode
    if ask.get("lift"):
        return "lift"
    if ask.get("pulse"):
        return "pulse"
    if ask.get("room"):
        return "space"


def _follow(options, guide):
    """A written key, genre or tempo wins over the corresponding measurement."""
    text = options.get("idea", "")
    parsed = engine.parse_idea(text)
    if not (options.get("style") or parsed.get("style") or options.get("direction")):
        options["style"] = guide["style"]
    if options.get("use_ref_tempo", True):
        if options.get("bpm") is None and not parsed.get("bpm"):
            options["bpm"] = guide["bpm"]
        if (options.get("root") is None and parsed.get("root") is None
                and "root" in guide and not engine.chord_palette.split(text, validate=False)[1]):
            options["root"] = guide["root"]
            if not (options.get("scale") or parsed.get("scale")):
                options["scale"] = guide["scale"]
    if options.get("swing") is None and "swing" in guide and not prompt.straight(text):
        options["swing"] = guide["swing"]
    if not options.get("length") and not re.search(r"\b(?:loop|(?:4|8|four|eight)[ -]bar(?:s)?$)\b", text, re.I):
        options["length"] = "auto_song"


class Session:
    """One brief for the entire draft comparison. Discarded at commit."""
    def __init__(self, mode, options):
        if mode not in (*memory.MODES, "auto"):
            raise ValueError("Choose a Beat Director mode or Classic.")
        self.text = options.get("idea") or ""
        self.ask = brief(self.text)
        self.mode = _priority(mode, self.ask)
        self.brain = options.get("brain")
        self.mix_brain = self.brain if options.get("seed") is None else None
        self.locked = tuple(options.get("part_gains") or ())
        self.guide = None
        self.ensemble = None
        self.vamps = {}
        self.want = memory.requests(self.text, self.ask, self.mode)
        self.studies = {}
        self.pinned = bool(options.get("transitions") or prompt.hook_breaks(self.text)[1])
        ref = options.get("reference")
        if ref and not (options.get("sketch") or options.get("theme_id") or options.get("custom_sections")
                        or options.get("density") == "original" or ref.get("kit")
                        or (options.get("sounds") or {}).get("drums") == "kit:ref"):
            self.guide = memory.guide(ref)
            if self.guide and self.guide.get("shape"):
                _follow(options, self.guide)
                if self.guide.get("ensemble"):
                    from . import study_band
                    self.ensemble = study_band.follow(options, self.guide, engine.parse_idea(self.text))
                    if self.ensemble and not self.mode:
                        self.mode = self.ensemble.get("focus")
                if options.get("length") not in ("loop", "loop8"):
                    options.pop("reference", None)
        self.auto_chords = (options.get("progression") in (None, "auto", "")
                            and not options.get("chord_qualities") and options.get("density") != "original"
                            and not any(options.get(k) for k in ("sketch", "theme_id", "reference", "custom_sections"))
                            and not engine.chord_palette.split(self.text, validate=False)[1]
                            and not any(engine.chord_palette.requests(self.text)))
        if not options.get("length") and not any(options.get(k) for k in ("sketch", "theme_id", "reference")):
            # A two-bar *motif* describes the hook. It does not limit song length.
            from . import director_chops, director_handoff
            if (self.ask or director_handoff.request(self.text) or director_chops.request(self.text) or
                    re.search(r"\b(?:make|write|produce|create|build|design)\b", self.text, re.I)):
                length = engine.suggested_length(self.text, style=options.get("style"))
                if length == "loop" and not re.search(r"\b(?:loop|(?:4|four)[ -]bars?)\b", self.text, re.I):
                    options["length"] = "auto_song"

    def casting_text(self, text):
        # Keep explicit player solos in source-bound sessions.
        return entrances(text) if self.ask.get("late_hats") or self.ask.get("late_bass") else text

    def _source(self, plan):
        """Keep the same study for the chords, band, and all three comparisons."""
        if self.guide or not self.brain:
            return self.guide
        key = (plan["style"], plan["bpm"], plan["seed"])
        if key not in self.studies:
            self.studies[key] = memory.study(plan, self.brain, want=self.want)
        return self.studies[key]

    def harmony(self, style, bpm, scale, seed, length, learned):
        """Choose harmonic pace after tempo and key, before writing any players."""
        if not self.auto_chords or scale not in ("major", "minor") or style == "country":
            return
        source = self._source(dict(seed=seed, style=style, bpm=bpm, length=length))
        literal = director_band.pace_for(self.text, None)
        pace = director_band.pace_for(self.text, source)
        if not literal and not self.guide:
            # A suggestion, never an instruction. Some drafts keep the band's
            # harmonic journey, even with a whole library of one-chord tracks.
            if length != "auto_song" or learned.get("progression"):
                return
            rng = random.Random(seed ^ 0x234C)
            prefs = taste.preferences(self.brain, style)
            chance = .68 if pace in ("pedal", "pair") else .0
            if "pace" in prefs and director_band.free_pace(self.text):
                weights = [(.6 if v == pace else .15)*2**(2.2*taste.weight(prefs, "pace", i))
                           for i, v in enumerate(("pedal", "pair", "journey"))]
                pace = rng.choices(("pedal", "pair", "journey"), weights)[0]
                chance = .78
            if rng.random() >= chance:
                return
        if pace in ("pedal", "pair"):
            self.vamps[seed] = pace
            return director_band.progression(pace, scale, seed, literal=bool(literal))

    def draft(self, plan):
        data = dict(version=1, mode=memory.select(plan, self.brain, self.mode))
        plan["director"] = data
        request = dict(self.ask, mode=data["mode"])
        design = plan["design"]
        protected = any(plan.get(k) for k in ("reference", "songbook", "sketch", "custom_sections",
                                               "instrument_clip", "vocal_fit"))
        if protected or plan.get("density") == "original" or plan.get("direction") == "switch":
            data["preserve"] = True
            return plan
        from . import director_balance, director_titles
        if plan["style"] != "country":
            plan["title"] = director_titles.name(plan)
        director_balance.apply(plan, self.mix_brain, self.locked)
        data["pocket"] = 2
        source = self._source(plan)
        full = plan.get("length") == "auto_song" and song_lead.active(plan)
        if source:
            data["source"] = "reference" if self.guide else "library"
            if source.get("grids"):
                data["groove"] = source["grids"]
                if "half" in source:
                    data["half"] = source["half"]
            for field in ("balance", "kit_profile", "hat_groups", "hat_pulse"):
                if source.get(field):
                    data[field] = source[field]
            kick = source.get("grids", {}).get("kick")
            if kick:
                accent = max((2, 3, 6, 10, 11, 12), key=lambda i: kick[i])
                if kick[accent] >= .2:
                    request["accent"] = accent
            if (self.guide and full and not any(design.get(k) for k in (
                    "section_lengths", "verse_count", "requested_visits", "intro_length"))
                    and not re.search(r"\b(?:hook|verse|chorus)[ -]first\b", self.text, re.I)
                    and "intro_length" not in design
                    and (form := _shape(source))):
                data["form"] = form
        from . import director_requests
        director_requests.write(plan, self.want)
        if full and data.get("groove"):
            data["phrase_touch"] = 1
        if plan["seed"] in self.vamps:
            data["vamp"] = self.vamps[plan["seed"]]
        if not self.guide and not plan["design"].get("manual_comp") and not self.mode:
            taste.suggest(taste.preferences(self.brain, plan["style"]), plan["seed"], request)
        from . import director_riff
        from . import study_band
        learned = study_band.mark(plan, self.ensemble, request)
        if source and source.get("upper_touch") and not request.get("keep"):
            request["upper_touch"] = True
        if (pattern := director_riff.request(plan, request, source, prefer=learned == "riff")) is not None:
            request["riff"] = pattern
        _theme(plan, request, data)
        clean = full and not (design.get("omit_parts") or design.get("section_parts") or
                              design.get("omit_hits") or plan.get("vocal_hook"))
        if clean:
            _arrange(plan, data, request, source, pinned=self.pinned)
            if (self.auto_chords and not request.get("keep") and not director_band.pace_for(self.text, None)
                    and not re.search(r"\b(?:(?:same|fixed|unchanged) (?:chords?|progression|harmony)|"
                                      r"no (?:new )?chord changes?)\b", self.text, re.I)):
                director_band.cadence(plan, engine.sections(plan))
            director_band.configure(plan, source)
            sections = engine.sections(plan)
            director_story.direct(plan, sections, request, source)
            from . import director_bottom, director_brass, director_breaks, director_jazz
            if director_brass.requested(plan, prefer=learned == "brass"):
                data["signature"] = "brass"
                if plan["style"] in ("trap", "melodic_trap", "drill", "rage"):
                    data["brass_touch"] = 1
            elif director_jazz.requested(plan, prefer=learned == "jazz"):
                data["signature"] = "jazz"
            from . import director_strings
            if not request.get("keep") and (touch := director_strings.request(plan, prefer=learned)):
                data["string_touch"] = touch
            from . import director_releases
            director_releases.write(plan, sections, source, request, pinned=self.pinned)
            from . import director_intro, director_recall
            director_intro.choose(plan, request, source)
            director_recall.choose(plan, request, source)
            director_breaks.write(plan, sections, request)
            director_bottom.plan_line(plan, source)
            if source and data.get("groove"):
                from . import director_presence
                if director_presence.profile(plan, writing=True):
                    data["hand_response"] = 1
            # The scored band can change which accompaniment suits the take.
            # Save the choice on the normal, editable instrument effect slot.
            if (plan.get("effect") or {}).get("mode") in ("off", "dusk", "tape", "rotate"):
                from . import motion
                if motion.keyboard_fx.preferred(plan, self.text.lower()):
                    plan["effect"] = motion.choose(plan)
        from . import director_hats
        if director_hats.player(plan, writing=True):
            data["hat_stick"] = 1
        return plan

    def match(self, p, features, preview=None, chosen=()):
        """Judge the performed choices, including rests the editor wrote."""
        _, occupancy, bounce = features
        data = p["director"]
        mode = data["mode"]
        # Compare freely chosen country bands on the same scale. One draft's
        # randomly chosen focus shouldn't penalise a different drummer for
        # leaving space. Keep written priorities, taste and study scores.
        compare_bands = not self.mode and (p.get("design") or {}).get("auto_country_band") == 1
        if compare_bands:
            mode = None
        bias = (0. if compare_bands else .78*bounce if mode == "pulse" else -1.6*occupancy if mode == "space"
                else -.8*abs(occupancy-.54))
        if data.get("preserve") or not preview:
            return bias
        score, width = preview
        width = width or (128 if p["length"] == "loop8" else 64)
        prefs = memory.available(self.brain, p["style"], self.want)
        if prefs and not self.guide:
            bias += taste.score_traits(prefs, taste.describe(p, score, width))
        if self.mix_brain and not self.guide:
            from . import director_lessons
            bias += director_lessons.affinity(self.mix_brain, p, score)
        if getattr(score, "verse", None) is not None:
            hook, overlap = taste.room(score, 0, width)
            verse, crowded = taste.room(score, width, 64)
            # The verse and hook should feel different without forcing a
            # second solo into the refrain. Reward changes, then saturate.
            if self.ask.get("room") or mode == "space":
                bias -= 1.75*max(0., verse-.09) + .9*crowded
            if self.ask.get("lift") or mode == "lift":
                bias += 1.48*min(.32, max(-.24, hook-verse)) - .64*overlap
        source = self._source(p)
        if source:
            bias += taste.agreement(score, width, source) * (.74 if self.guide else .38)
            if not self.guide and source.get("ensemble"):
                # A library example can favour a matching sound among existing
                # drafts. Only a pinned example chooses instruments directly.
                band = source["ensemble"]["players"]
                bias += .085*sum(p["sounds"].get(k) == sid for k, sid in band.items())
            # Only a free choice of second or third take should yield to a
            # different rhythm. A requested study or gesture has priority.
            if (chosen and not self.guide and not self.want and not prefs and data.get("groove")
                    and any(q.get("director", {}).get("groove") == data["groove"] for q in chosen)):
                bias -= .85
        if self.ask.get("count") or self.ask.get("shape"):
            bias += .57 if data.get("theme") else 0.
        return bias

    def commit(self, p):
        if self.pinned:
            from . import director_handoff
            # A written rest still belongs to the artist, even without FX.
            entry = "clean" if director_handoff.request(self.text) == "clean" else None
        else:
            entry = (self._source(p) or {}).get("entry", "")
        review(p, self.ask, entry=entry)
        from . import director_chops, director_moves
        if (not p["director"].get("preserve") and not self.ask.get("keep")
                and (cue := director_chops.request(self.text))):
            try:
                return director_moves.apply(p, cue)
            except ValueError as error:
                notes = p["director"]["notes"]
                notes[:] = [str(error), *notes[:5]]
        return p


def _profile(role, record, mode, quiet):
    """Translate a measured energy curve into instructions for new players."""
    low, drums, hats, intensity, pause = record
    kit = score.PLAY
    if drums < 2 or pause == 2:
        kit = score.REST
    elif low <= 2:
        kit = score.HANDS if hats <= 4 else score.TOP
    elif hats <= 2:
        # Some productions keep a singing sub under the exposed keys.
        kit = score.NO_HATS if drums >= 4 else score.HANDS
    elif drums <= 3:
        kit = score.TOP if hats >= 5 else score.SOFT
    elif intensity >= 6 and role == "Hook":
        kit = score.LIFT
    bass = score.REST if low <= 2 else score.SOFT if low <= 4 else score.PLAY
    if drums >= 6 and low >= 6 and role == "Hook":
        bass = score.LIFT
    # Always leave a foreground player on a stripped passage.
    call = score.PLAY if role not in ("Verse", "Bridge") or drums <= 2 else score.SOFT
    reply = score.SOFT if role == "Verse" else score.PLAY
    if role == "Verse" and quiet and drums > 2:
        reply = score.REST
    if intensity <= 3:
        keys = score.SOFT if drums or low > 3 else score.PLAY
    else:
        keys = score.PLAY
    return [kit, bass, keys, call, reply, 14 if pause == 1 else 16]


def _section(role, size, i, visit, last, kind, mode, quiet, lift):
    """Save a new color for a return. Most bars keep the band's original touch."""
    kit = bass = keys = call = reply = score.PLAY
    stop = 16
    if role == "Intro":
        if i < size//2:
            kit = bass = score.REST
            if size >= 8 and kind == "unveil":
                call = score.SOFT
        else:
            kit = score.TOP if kind == "unveil" else score.SOFT
            bass = score.REST if kind in ("unveil", "answer") else score.SOFT
    elif role == "Verse":
        if quiet:
            if i % 4 != 3:
                reply = score.REST
                call = score.REST if i % 4 < 2 else score.SOFT
            elif visit == 0:
                reply = score.SOFT
            if i < min(4, size//2):
                keys = score.SOFT
        if kind == "unveil" and visit == 0 and i < min(8, size//2):
            kit = score.NO_HATS
        elif kind == "answer" and visit > 0 and i < min(4, size//2):
            bass = score.REST
            kit = score.TOP if i < 2 else score.PLAY
        elif kind == "suspension" and visit == 1 and i < min(4, size//2):
            kit = score.REST if i < 2 else score.HANDS
            call = score.PLAY
        elif kind == "shadow" and i < min(4, size//2):
            kit = score.SOFT if not visit else score.NO_FOOT
        elif i >= 6 and i % 8 == 7 and i < size-1 and mode == "pulse":
            kit = score.NO_HATS
        if lift and i == size-1:
            reply = score.REST
    elif role == "Pre-Hook":
        if i < size//2 and lift:
            kit, bass = score.SOFT, score.REST
        if i == size-1:
            call = score.SOFT
    elif role == "Hook":
        if (not visit and i < 4 and lift) or (not last and quiet and i % 4 < 2):
            reply = score.REST
        if last and lift:
            kit, call = score.LIFT, score.LIFT
            if size >= 8 and i >= size-4:
                reply = score.LIFT
        if kind == "answer" and visit == 1 and size >= 8 and i in (4, 5) and not last:
            kit = score.HANDS
            bass = score.REST
        if kind == "unveil" and i == size-1 and not last:
            kit = score.NO_HATS
        if mode == "pulse" and i % 4 == 0:
            kit = score.LIFT
    elif role == "Bridge":
        if quiet or lift:
            kit = score.REST if i < size//2 else score.SOFT
            bass = score.REST if i < size//2 else score.SOFT
    elif role == "Outro":
        kit = score.REST if i >= size//2 else score.SOFT
        if i >= size//2:
            bass = reply = score.REST
            call = score.SOFT
    return [kit, bass, keys, call, reply, stop]


def _arrange(plan, d, ask, source, *, pinned):
    mode = d["mode"]
    quiet = mode == "space" or ask.get("room")
    lift = mode == "lift" or ask.get("lift")
    rng = random.Random(plan["seed"] ^ 0xA440)
    country = plan["style"] == "country"
    kind = rng.choice(("unveil", "shadow", "answer", "suspension"))
    if country:
        kind = rng.choice(("shadow", "answer"))
    if not d.get("form") and not country and plan["length"] == "auto_song":
        # A count-in is only appropriate when there is a live bass to join.
        if (ask.get("pickup") or (mode == "pulse" and rng.random() < .68)) and any(
                name == "Bridge" and size >= 4 and "bass" in players
                for name, size, _, players in engine.sections(plan)):
            d["pickup"] = True
    sections = engine.sections(plan)
    if (ask.get("recall") and not d.get("form") and not country and sections
            and sections[0][0] == "Intro" and sections[0][1] < 2
            and "intro_length" not in plan["design"] and not plan["design"].get("section_lengths")
            and not ask.get("keep")):
        # Give a returning idea time to speak. An explicitly written
        # one-bar pickup, a study's form or a custom form always wins.
        plan["design"]["intro_length"] = 4
        sections = engine.sections(plan)
    total = sum(s[1] for s in sections)
    if not 1 <= total <= memory.MAX_BARS:
        return
    records = []
    if source and source.get("shape"):
        records = memory.fingerprint(source, exact=bool(d.get("form")))
    visits = {}
    hooks = sum(role == "Hook" for role, *_ in sections)
    rows = []
    for index, (role, size, _, parts) in enumerate(sections):
        visit = visits.get(role, 0)
        visits[role] = visit+1
        matched = []
        if d.get("form"):
            matched = records[index][2]
        elif records and role in _ROLES:
            choices = [r[2] for r in records if _ROLES[r[0]] == role]
            if choices:
                matched = choices[visit % len(choices)]
        for i in range(size):
            row = _section(role, size, i, visit, visit == hooks-1, kind, mode, quiet, lift)
            if matched:
                # Personal memory lends a rhythm section to a phrase. Only an
                # explicitly chosen study can set the complete song shape.
                at = min(len(matched)-1, i if d.get("form") else i*len(matched)//size)
                example = _profile(role, matched[at], mode, quiet)
                if d.get("form"):
                    row = example
                elif role in ("Verse", "Bridge") and i < max(2, size//2):
                    row[:2] = example[:2]
                elif role == "Hook" and example[0] == score.LIFT:
                    row[0] = score.LIFT
            if country and not matched:
                # Preserve the picking hand, train pattern and shuffle. Use
                # touch and a short rest instead of a programmed kit change.
                row[0] = score.SOFT if row[0] in (score.NO_HATS, score.NO_FOOT, score.TOP) else row[0]
                if role == "Verse":
                    row[0:2] = [score.PLAY, score.PLAY]
            if d.get("pickup") and role == "Bridge":
                row[0] = score.COUNT_IN if i >= size-3 else score.REST
                if i == size-1 and not pinned and not ask.get("through"):
                    row[-1] = 12
            if role == "Verse" and ask.get("room") and i % 4 < 2:
                row[3] = row[4] = score.REST
            if role != "Hook" and ask.get("late_hats") and row[0] != score.REST:
                row[0] = score.NO_HATS
            if role != "Hook" and ask.get("late_bass"):
                row[1] = score.REST
            if pinned or ask.get("through"):
                row[-1] = 16
            if (i == size-1 and index+1 < len(sections) and sections[index+1][0] == "Hook"
                    and visits.get("Hook", 0) == hooks-1 and ask.get("stop") and not pinned):
                row[-1] = 12
            if role == "Hook" and visit == hooks-1 and ask.get("lift"):
                row[3] = score.LIFT
            rows.append(row)
    d.update(layout=score.layout(sections), parts=rows)


def _listen(events, total):
    bars = [{k: [] for k in score.LANES} for _ in range(total)]
    for k, lane in events.items():
        if k not in score.LANES:
            continue
        for note in lane:
            start = max(0, note[0])
            i = min(int((start+(.08 if k == "drums" else 0))//16), total-1)
            bars[i][k].append(note)
    return bars


def _overlap(lead, reply):
    return any(min(a+da, b+db) - max(a, b) > 1.1 and abs(ma-mb) < 9
               for a, da, ma, va in lead if va > 45 for b, db, mb, vb in reply if vb > 43)


def _repair(plan, sections, bars):
    """A rehearsal can revise the orchestration. Never rewrite a user's notes."""
    d = plan["director"]
    rows = score.cues(plan, sections)
    if not rows or plan.get("edited_parts"):
        return {}
    changes = {}
    index = 0
    cfg = plan["design"]
    for role, count, _, players in sections:
        for local in range(count):
            notes = bars[index]
            row = rows[index]
            line, answer = notes["melody"], notes["counter"]
            hands = notes["drums"]
            high = sum(hit[1] in ("hat", "openhat", "shaker") for hit in hands)
            # A hidden bass and a missing lead can accidentally reduce a bar
            # to silence. Restore just that bar, keeping the next entry intact.
            if not any(notes.values()) and row[-1] and role != "Outro":
                rows[index] = [score.PLAY]*5 + [row[-1]]
                changes.setdefault("restored", []).append(index+1)
            else:
                if (role in ("Verse", "Pre-Hook", "Bridge") and row[4] >= score.PLAY
                        and not cfg.get("manual_answer") and _overlap(line, answer)):
                    row[4] = score.SOFT
                    changes.setdefault("reply", []).append(index+1)
                if (role == "Verse" and high > 12 and row[0] == score.PLAY
                        and (plan.get("rhythm") or {}).get("fills") == "auto"
                        and cfg.get("hat_style", "auto") == "auto" and local % 4 != 3
                        and d["mode"] == "space"):
                    row[0] = score.SOFT
                    changes.setdefault("hats", []).append(index+1)
                if (not cfg.get("manual_comp") and "chords" in players and row[2] == score.PLAY
                        and notes["bass"] and line and len(notes["chords"]) >= 6
                        and any(note[2] < 54 for note in notes["chords"])
                        and _overlap(line, notes["chords"])):
                    row[2] = score.SOFT
                    changes.setdefault("bed", []).append(index+1)
            index += 1
    return changes


def review(plan, ask=None, *, entry=None):
    """Write an honest, short session note from the actual performance."""
    d = plan["director"]
    sections = engine.sections(plan)
    from . import director_variation
    compare_returns = (ask is not None and not ask.get("keep") and d.get("staging")
                       and not d.get("reprise") and not plan.get("directions")
                       and not re.search(r"\b(?:unchanged|identical|same|repeat(?:ed)?) (?:the )?"
                                         r"(?:hook|ending|melody|riff)\b", plan.get("idea") or "", re.I)
                       and director_variation.allowed(plan, "melody")
                       and sum(r == "Hook" and n >= 4 for r, n, *_ in sections) > 1)
    captured = []
    arrange_handoff = entry is not None and ask is not None and bool(d.get("parts"))
    collect = captured.append if compare_returns or arrange_handoff else None
    events, total = engine.arrange(plan, capture_kit=collect)
    bars = _listen(events, total)
    notes = []
    changes = _repair(plan, sections, bars) if ask is not None else {}
    if changes:
        d["revisions"] = changes
        events, total = engine.arrange(plan, capture_kit=collect)
        bars = _listen(events, total)
    if ask is not None and d.get("releases"):
        from . import director_releases
        director_releases.audition(plan, bars)
    if compare_returns and captured and (window := director_variation.repeated(events["melody"], sections)):
        changed = director_variation.reprise(plan, events, captured[-1].chart, window)
        if changed is not None:
            d["reprise"] = window
            notes.append(f"Bar {changed+1} · Changed the ending of a repeated hook, keeping the rhythm.")
            bars = _listen(events, total)
    if arrange_handoff and captured:
        from . import director_handoff
        director_handoff.write(plan, ask, entry, sections, bars, captured[-1].chart)
    d["summary"] = (f'{_NAMES[d["mode"]]} · {total} bars · {plan["bpm"]:g} BPM · '
                    f'{theory.key_name(plan["root"], plan["scale"])}')
    if d.get("initial_mix"):
        from . import director_balance
        notes.append("Starting levels from your mix · " + director_balance.summary(d["initial_mix"]))
    if d.get("preserve"):
        notes.append("Kept the source performance and its editor settings.")
    if d.get("form"):
        notes.append(f'Followed the reference across {len(sections)} sections. The band plays new notes.')
    elif d.get("source") == "library" and score.cues(plan, sections):
        notes.append("Borrowed the energy changes of a study with a similar tempo.")
    if d.get("theme") and "melody" not in plan.get("edited_parts", ()):
        kind, shape, size = d["theme"]
        words = {"wait": "delayed entrance", "hold": "long first breath", "skip": "short pair",
                 "push": "push ahead of the beat"}
        if d.get("riff"):
            notes.append(f'{size}-note riff in one bar. The fourth bar changes the ending.')
        elif d.get("signature") == "brass" and not d.get("opening"):
            notes.append("Short horn calls follow the rhythm section and leave space for replies.")
        else:
            notes.append(f'{size}-note call with a {words[kind]}. The second phrase changes its ending.')
    if "handoffs" in d and score.cues(plan, sections):
        from . import director_handoff
        if pickup := director_handoff.note(plan, sections):
            notes.append(pickup)
    if d.get("releases") and score.cues(plan, sections):
        from . import director_releases
        cuts = director_releases.active(plan, "bass")
        scratch = next((i for i, k in cuts.items() if k.startswith("scratch")), None)
        if scratch is not None:
            notes.append(f"Bar {scratch+1} · A DJ scratch answers the drums with a slice of this beat.")
        elif cuts:
            notes.append(f"Bar {next(iter(cuts))+1} · Bass leaves beat four to the other players.")
    if d.get("staging") and score.cues(plan, sections):
        if entry := director_story.note(d["staging"], bars):
            notes.append(entry)
    feet = [i+1 for i, b in enumerate(bars) if any(row[1] == "kick" for row in b["drums"])]
    low = [i+1 for i, b in enumerate(bars) if b["bass"]]
    top = [i+1 for i, b in enumerate(bars) if any(row[1] in ("hat", "openhat", "shaker") for row in b["drums"])]
    if feet or low or top:
        entries = [f"{lane} {at[0]}" for lane, at in (("kick", feet), ("bass", low), ("hats", top)) if at]
        notes.append("First bar for each part · " + " / ".join(entries))
    if d.get("revisions"):
        what = {"restored": "restored the band", "reply": "softened a competing reply",
                "hats": "thinned the hats", "bed": "tucked the chords under the lead"}
        examples = [f"bar {visits[0]} · {what[k]}" for k, visits in d["revisions"].items()
                    if k in what and visits]
        if examples:
            notes.append("After checking the score, " + " / ".join(examples[:2]) + ".")
    elif d.get("pickup"):
        notes.append("The bridge brings back the kit in stages before the next downbeat.")
    markers = []
    offset = 0
    for role, size, *_ in sections:
        if role in ("Hook", "Verse"):
            markers.append(f"{role} {offset+1}")
        offset += size
    if markers:
        notes.append("Writing cues · " + " / ".join(markers[:6]))
    d["notes"] = notes[:6]
    return plan
