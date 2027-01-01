"""Portable Beat Maker controls. Keep IDs, availability and edits with the players."""
from __future__ import annotations

from pathlib import Path

from . import compare, director_chops, engine as E, instrument, producer, sketching, songbook


def _creation_preset(source):
    """Offer the original vocal arrangement only when the singer is selected."""
    idea = source["idea"]
    clean = (idea.replace(", sung verses and a sung refrain", "")
             .replace(", vocal runs, harmonies and chops", "")
             .replace(" and a sung refrain", "").replace(" and a sung hook", "")
             .replace(" and a vocal duet", "").replace(" and a wordless duet", "")
             .replace(", sung answers and", " and").replace(" and vocal chops", "")
             .replace("bells, choir and", "bells and").replace("singing glass", "glass")
             .replace("Halo Pad", "Drift Pad"))
    if clean == idea:
        return source
    spec = dict(source, idea=clean)
    if E.voices.request(idea):
        spec["vocalIdea"] = idea
    return spec


PRESETS = [_creation_preset(p) for p in E.BEAT_PRESETS]


# Short, editable phrases supported by the shared offline request reader.
# Selecting a cue changes only the text. Hand-set controls still win.
CUES = {
    "Hook": ["Three note falling one-bar riff", "Four note rising hook", "Two note repeated hook",
             "Hold the first note", "Let the notes ring", "Clipped melody",
             "High register melody", "Low register melody"],
    "Players": ["Grand piano lead and nylon guitar answers", "Chimes lead and soft glass replies",
                "Swinging jazz piano lead, Stage 73 chords, tenor sax replies",
                "Short brass stabs, open trumpet lead", "Clavinet lead and plucked string answers",
                "Clean electric guitar lead and felt piano chords"],
    "Drums": ["Clap on 2 and 4", "Snare on 3", "Sparse kicks", "Offbeat kicks",
              "Driving kicks", "Hats only in the chorus"],
    "Bass and chords": ["Long 808", "Tight 808", "Bass only in the hook",
                        "One chord vamp", "Two alternating chords", "Changing chords"],
    "Resample": list(director_chops.CUES),
    "Breaks": ["Drop bass on beat four", "Cut the band on beat four", "DJ scratch answers"],
    "Into the hook": ["Hold the last chord into the hook", "Echo the lead before the hook",
                      "Rising pickup into the hook", "Falling pickup into the hook",
                      "No transition effects", "Riser before the hook"],
    "Replies": ["Short piano runs", "Syncopated answers", "Echoed replies", "Long answers",
                "Chopped answers", "No melodic fills"],
    "Song": ["Interlocking intro", "Bring back the intro", "Sparse intro", "Filtered intro", "Sparse verses",
             "Filtered verses", "Two-stage hook", "Staggered return", "Stop before the final hook", "Big final hook"],
}


IDEAS = [
    "late-night rap instrumental with Tape Keys, nylon guitar and a deep 808",
    "psychedelic trap instrumental with Prism Pluck and Drift Pad",
    "dark trap instrumental with a beat switch, glass, Tape Keys and 808",
    "hazy trap instrumental with chopped chords, glass, Tape Keys and a deep 808",
    "after hours R&B beat, Stage 73, clean guitar and strings",
    "country ballad with fiddle and fingerpicked steel-string guitar",
    "back porch country instrumental with acoustic guitar, harmonica and upright bass",
    "country rock backing beat with twang guitar, piano and electric bass",
    "modern country radio instrumental with clean guitar and pedal steel",
    "country rap beat with banjo, steel-string guitar, deep sliding 808 and triplet hats",
    "honky-tonk country shuffle with fiddle, steel-string guitar, piano and upright bass",
    "country ballad instrumental with pedal steel, fingerpicked acoustic guitar and piano",
    "country instrumental with fiddle, acoustic guitar and pedal steel",
    "dark trap with bells and hard 808s",
    "emotional melodic piano trap, rainy night",
    "rage hypertrap supersaw banger at 148 bpm",
    "uk drill with sliding 808s and strings",
    "fast detroit piano beat at 190 bpm",
    "dreamy pluggnb cloud beat with rhodes",
    "chill lo-fi with rhodes and vinyl",
    "west coast g-funk whine, lowrider vibes",
    "90s boom bap with jazzy piano",
    "romantic r&b slow jam with guitar",
    "latin trap reggaeton dembow with nylon guitar",
    "happy afrobeats with marimba",
    "aggressive phonk cowbell",
    "epic cinematic trap with strings",
    "bouncy jersey club pluck",
    "late-night rap instrumental with granular Tape Keys in the hooks, nylon guitar and a deep round 808",
    "psychedelic trap instrumental with granular Drift Pad, glass lead and descending hat rolls",
    "late night rap beat, from heartbreak to hope, felt piano chords and clean guitar replies",
    "tense trap instrumental with Alloy Bell, Drift Pad and a deep sliding 808, tension and release",
    "nostalgic boom bap beat with jazz guitar and upright piano",
    "tender R&B backing beat with a slow build",
    "country instrumental with a quiet start and a defiant finish, fiddle and steel-string guitar",
    "Post Malone type guitar trap anthem with steel-string guitar, clean guitar and deep 808",
    "sunlit pop-trap instrumental with clean electric guitar, Stage 73, vibraphone and round 808",
    "Post Malone country pop song with clean guitar, steel-string guitar, pedal steel and live sticks drums",
    "classic 90s country slow two-step with weeping pedal steel, rolling acoustic guitar and walking bass",
]
PRESET_DEFAULTS = dict(style=None, mood=None, progression="auto", chord_rhythm="auto", flow="auto",
                       emotion=None, arc=None, bpm=0, energy=100, swing=-1, drive=-1, glide=-1, humanize=20)
BREAKS = {0.: "Play through", .5: "Half-beat pause", 1.: "1-beat pause",
          1.5: "1½-beat pause", 2.: "2-beat pause"}
SCENES = {key: name for key, name in E.ambience.SCENES.items() if key not in ("auto", "off")}
CLIP_PLAYERS = {
    "auto": "Auto instrument", "band": "Match genre", "live:steelgtr": "Steel-string",
    "live:nylon": "Nylon guitar", "live:clean": "Clean electric", "live:twang": "Twang guitar",
    "live:grand": "Grand piano", "live:stage73": "Electric piano", "live:solo": "Fiddle",
    "live:c5grand": "C5 concert grand", "live:bridgegtr": "Bridge electric guitar",
    "live:handpan": "Handpan", "live:chimes": "Tubular bells",
    "": "Notes only",
}
SKETCH_BARS = ((1, 2, 4, 8), (1, 2, 4))
TAKE_SECONDS = 36


def sketch(sung, played, bpm=None, *, index=None, bars=0, rhythm_bars=0, keep=False,
           player="auto", clean=True):
    """Follow a stable tapped pulse, then the melody. An explicit tempo wins."""
    if isinstance(sung, instrument.Take):
        if player not in CLIP_PLAYERS:
            raise ValueError("Choose a player for this recording.")
        target = bpm or (sketching.tempo(played) if len(played) >= 3 else None)
        return instrument.build(sung, index=index, bpm=target, bars=bars, keep=keep, played=played,
                                rhythm_bars=rhythm_bars, player=player, clean=clean)
    tempo = bpm or sketching.tempo(played if len(played) >= 3 else sung)
    return sketching.snap(int(tempo), sung, played, bars, rhythm_bars)


def clip_starts(take):
    """Use the same detected attacks for both platform menus."""
    return [(i, f"From {take.events[i][0]:.2f} s") for i in instrument.starts(take, 8)[1]]


def change_sounds(plan, changes):
    """A new player replaces the heard source. Keep the original clip available."""
    if any(k not in E.PARTS or not isinstance(v, str) or not v for k, v in changes.items()):
        raise ValueError("Choose a Beat Maker player.")
    if ("counter" in changes and changes["counter"] != E.voices.VOICE and E.voices.active(plan)
            and "counter" not in plan.get("edited_parts", ())):
        # Recover the instrumental phrase parked behind the singer. A harp
        # shouldn't inherit every syllable, grace note and vocal double.
        plan = E.voices.change(plan, "off")
    p = dict(plan, sounds={**plan["sounds"], **changes})
    if "melody" in changes and plan.get("instrument_clip"):
        p["instrument_clip"] = dict(plan["instrument_clip"], enabled=False)
    if "counter" in changes and changes["counter"] != E.voices.VOICE:
        p.pop("vocal_hook", None)
    if "_fallbacks" in plan:
        p["_fallbacks"] = {k: pair for k, pair in plan["_fallbacks"].items() if k not in changes}
    return p


def _players(plan):
    """The singer temporarily parks the Counter instrument for replies and vocal-off playback."""
    players = dict(plan["sounds"])
    if E.voices.active(plan) and plan["vocal_hook"].get("sound"):
        players["counter"] = plan["vocal_hook"]["sound"]
    return players


def _with_players(plan, players):
    p = dict(plan, sounds=dict(players))
    if E.voices.active(plan) and plan["vocal_hook"].get("sound"):
        p["vocal_hook"] = dict(plan["vocal_hook"], sound=players["counter"])
        p["sounds"]["counter"] = E.voices.VOICE
    return p


def playback_plan(plan, *, desktop=False, reference=False):
    """Use available players locally. Never lose a saved ID because a bank is absent."""
    saved = _players(plan)
    sounds = dict(saved)
    for part, sid in saved.items():
        if sid == "kit:ref":
            if not reference and not E.portable_kit.unpack(plan):
                sounds[part] = "kit:sib"
        elif not desktop or not E.S.available(sid):
            sounds[part] = E.S.portable_sound(sid, part)
    if sounds == saved:
        return plan
    p = _with_players(plan, sounds)
    if desktop:
        # The desktop editor keeps the playable version open. Mobile keeps the
        # original model and only substitutes temporarily in its audio worker.
        p["_fallbacks"] = {k: (sid, sounds[k]) for k, sid in saved.items() if sounds[k] != sid}
    return p


def exchange_plan(plan):
    """Restore unavailable choices unless a new instrument has taken their place."""
    if not plan.get("_fallbacks"):
        return plan
    sounds = _players(plan)
    for k, (saved, local) in plan["_fallbacks"].items():
        if sounds.get(k) == local:
            sounds[k] = saved
    p = _with_players(plan, sounds)
    p.pop("_fallbacks")
    return p


def stem_metadata(local, original, written):
    """Audio uses the audible players. MIDI and the editable plan keep the source IDs."""
    saved, heard = _players(original), _players(local)
    if saved == heard:
        return
    files = [Path(name) for name in written]
    E.save_plan_json(original, next(f for f in files if f.name.endswith(".sibbeat.json")))
    E.write_midi(original, next(f for f in files if f.suffix == ".mid"))
    with next(f for f in files if f.name == "Stem notes.txt").open("a", encoding="utf8") as notes:
        notes.write("\nPlayback substitutes (original choices saved in the beat plan)\n")
        for key, sound in saved.items():
            if heard[key] != sound:
                notes.write(f"{key}: {sound} → {heard[key]}\n")


def _preset_comp(text, rhythm):
    """The cue pickers append sentences to the original preset request."""
    for spec in PRESETS:
        if spec.get("chord_rhythm") != rhythm:
            continue
        for key in ("idea", "vocalIdea"):
            base = spec.get(key)
            if not base or not text.startswith(base):
                continue
            tail = text[len(base):]
            if not tail:
                return True
            # Keep hand-written additions distinct from the shared controls.
            if tail.startswith(" " if base.endswith((".", "!", "?", ",")) else ". "):
                extra = tail.strip(". ").split(". ")
                if extra and all(any(s in group for group in CUES.values()) for s in extra):
                    return True
    return False


def compose(auto, *, director="classic", **options):
    """Both applications use the same twelve-draft search, or one unranked take."""
    # No remembered cast, idea, or preset constitutes an opt-in.
    options["beat_vocals"] = options.get("beat_vocals") is True
    options.setdefault("environment", "off")
    options.setdefault("flow", "auto")
    options.setdefault("focused", True)
    options.setdefault("mix_pass", True)
    rhythm = options.get("chord_rhythm")
    if rhythm and rhythm != "auto":
        # A preset describes the family of accompaniment. An explicit
        # choice on a custom idea is a written pattern and stays intact.
        text = (options.get("idea") or "").strip()
        options.setdefault("preset_comp", _preset_comp(text, rhythm))
    if director in (None, "", "classic"):
        return producer.shortlist(**options) if auto else [E.make_plan(**options)]
    from .director import Session
    session = Session(director, options)
    options["director_session"] = session
    choices = producer.shortlist(director=session, **options) if auto else [session.draft(E.make_plan(**options))]
    return [session.commit(p) for p in choices]


def catalog():
    """Select the portable instruments explicitly, independent of the build host's plugins."""
    groups = {name: {k:v for k,v in rows if E.S.portable_sound(k, "melody") == k}
              for name, rows in E.S.catalog_grouped()}
    melodic = {k:v for rows in groups.values() for k,v in rows.items()}
    bass = {k:v for k,v in E.S.catalog("bass") if E.S.portable_sound(k, "bass") == k}
    kits = {k:v for k,v in E.S.catalog("drums") if k != "kit:ref" and E.S.portable_sound(k, "drums") == k}
    from . import director_taste
    return dict(
        ratingFocus=director_taste.FOCUS, presets=PRESETS, defaults=PRESET_DEFAULTS, ideas=IDEAS, cues=CUES,
        songbook=songbook.catalog(), themeModes=songbook.MODES,
        styles={k:v["name"] for k,v in E.D.STYLES.items()},
        sounds={**melodic, **bass}, melodic=melodic, bassSounds=bass, kits=kits,
        instrumentGroups={name:list(rows) for name, rows in groups.items() if rows},
        scales=list(E.T.SCALES), forms={k:v[0] for k,v in E.SONG_FORMS.items()},
        countryFeels=E.country.FEELS, countryTempos=E.country.TEMPOS,
        countryTakeLabels=E.country.TAKE_LABELS, flows=E.song_flow.CHOICES,
        fills=E.rhythm.FILL_MODES, bass=E.rhythm.BASS_MODES,
        density=E.balance.DENSITY, ambience=E.ambience.SCENES, ambienceLevels=E.ambience.LEVELS,
        createScenes=SCENES, clipPlayers=CLIP_PLAYERS, sketchBars=SKETCH_BARS, takeSeconds=TAKE_SECONDS,
        vocals=E.voices.MODES, vocalSounds=sorted(E.voices.VOCAL_SOUNDS),
        credit=E.voices.CREDIT, moods=list(E.T.MOODS),
        emotions=E.expression.EMOTIONS, arcs=E.expression.ARCS,
        directions={k:v.name for k,v in E.production.DIRECTIONS.items()},
        progressions={**{k:v[0] for k,v in E.T.NAMED_PROGRESSIONS.items()}, **E.country.CHANGES},
        qualities=E.T.QUALITY_LABELS, chordRhythms=E.T.CHORD_RHYTHMS,
        monitors=compare.MONITORS, masks=E.sends.MASKS, sendParts=E.sends.PARTS,
        finisherChoices={k: {"label": v[0], "tip": v[1]} for k, v in E.finisher.CHOICES.items()},
        finisherProfiles={k: {"label": p.label, "lufs": p.target_lufs, "desc": p.description}
                          for k, p in E.finisher.PROFILES.items()})


def _short(labels):
    return {key:value[0] for key,value in labels.items()}


def has_written_part(plan, part):
    """A variation replaces the selected player's notes, hook grid or original take."""
    return (part in plan.get("edited_parts", ())
            or part == "drums" and bool((plan.get("rhythm") or {}).get("hook_edits"))
            or part == "melody" and bool(plan.get("instrument_clip") or (plan.get("sketch") or {}).get("follow")))


def settings(p, *, include_inactive=False):
    """Describe the performance. A form can request parked controls with their activation rules."""
    design = p.get("design") or {}
    edited = set(p.get("edited_parts", ()))
    form = E.sections(p)
    roles = [s[0] for s in form]
    active = E.balance.active(p)
    fields = {}

    def add(group, key, label, value, choices=None, *, when=None, enabled=True):
        if not enabled and not include_inactive:
            return
        field = dict(key=key, label=label, value=value)
        if when:
            field["when"] = when
        if choices is not None:
            # Pairs retain the types of zero, "verse" and the automatic None choice.
            field["choices"] = list(choices.items())
        fields.setdefault(group, []).append(field)

    band = "Performance"
    add(band, "density", "Density", p.get("density", "original"), E.balance.DENSITY)
    if E.expression.available(dict(p, density="balanced")):
        emotion, arc = E.expression.settings(dict(p, density="balanced"))
        for key, label, value, choices in (("emotion", "Emotion", emotion, E.expression.EMOTIONS),
                                           ("arc", "Song arc", arc, E.expression.ARCS)):
            add(band, key, label, value, choices, when={"density": [k for k in E.balance.DENSITY if k != "original"]},
                enabled=E.expression.available(p))
    if any(s.startswith("live:") and k not in edited for k,s in p["sounds"].items()):
        add(band, "feel", "Player feel", p.get("player_feel"),
            {None:"As arranged", **{k:k.capitalize() for k in E.performance.FEELS}})
    if E.continuity.supported(p):
        add(band, "continuity", "Connect phrases", E.continuity.active(p))
    for k, label in E.interplay.OPTIONS.items():
        if E.interplay.available(p, k):
            add(band, k, label, E.interplay.active(p, k))
    for k, label in E.voices.vocal_phrasing.OPTIONS.items():
        if E.voices.vocal_phrasing.supports(p, k):
            add(band, k, label, bool(p["vocal_hook"].get(k)))
    if p.get("instrument_clip"):
        for k, label in (("enabled", "Play original recording"), ("cleanup", "Clean up recording")):
            add(band, "clip_"+k, label, bool(p["instrument_clip"].get(k)))
    if any(E.guitar.active(p, k) for k in ("melody", "chords", "counter")):
        g = p["guitar"]
        if E.guitar.active(p, "chords") and g.get("comp"):
            add(band, "guitar_mode", "Guitar rhythm", g["mode"], E.guitar.MODES)
        if any(E.guitar.active(p,k) for k in ("melody","counter")):
            add(band, "guitar_solo", "Guitar solo", g["solo"], {"auto":"Auto", "on":"On", "off":"Off"})
        for k in ("slides","bends"):
            add(band, "guitar_"+k, "Guitar "+k, bool(g.get(k)))

    rhythm = "Drums & 808"
    if active and E.hi_hats.available(p):
        add(rhythm, "hats", "Hi-hats", E.hi_hats.style(p), _short(E.hi_hats.STYLES))
        add(rhythm, "timing", "Offbeat feel", design.get("hat_timing","written"), _short(E.hi_hats.TIMINGS),
            when={"hats": [s for s in E.hi_hats.STYLES if s != "off"]}, enabled=E.hi_hats.can_time(p))
        add(rhythm, "pitch", "Roll pitch", design.get("hat_pitch","flat"), _short(E.hi_hats.PITCHES),
            when={"hats": E.hi_hats.ROLL_STYLES}, enabled=E.hi_hats.can_tune(p))
    if active and E.backbeat.available(p):
        add(rhythm, "backbeat", "Backbeat", E.backbeat.style(p), _short(E.backbeat.STYLES))
    if E.sub_bass.supported(p):
        if E.studio_depth.active(p) and E.texture.active(p):
            add(rhythm, "tone", "808 sound", E.sub_bass.voice(p) or "classic", _short(E.sub_bass.VOICES))
            add(rhythm, "presence", "Low-note harmonics", design.get("sub_harmonics") == 1,
                when={"tone": E.sub_bass.HARMONIC_VOICES}, enabled=E.sub_bass.can_shape(p))
        if active and "bass" not in edited:
            add(rhythm, "lower", "Lower 808 register", bool(E.sub_bass.low(p)))
        if E.sub_bass.can_phrase(p):
            add(rhythm, "pickups", "Melodic 808 pickups", E.sub_bass.melodic(p))

    shape = "Song structure"
    if producer.can_set_intro(p):
        add(shape, "intro", "Intro", design.get("intro_length"), E.arrangement.INTRO_LENGTHS)
        add(shape, "verses", "Verses", design.get("verse_count",2), E.arrangement.VERSE_COUNTS)
    if (p["length"] == "auto_song" and not (p.get("custom_sections") or p.get("reference"))
            and design.get("structure") in E.arrangement.STRUCTURES):
        add(shape, "structure", "Order", design["structure"], _short(E.arrangement.STRUCTURES))
    switchable = roles.count("Verse") >= 2
    if E.beat_switch.available(p) and (switchable or producer.can_set_intro(p)):
        switch_rule = {"verses": [2, 3]} if producer.can_set_intro(p) else None
        add(shape, "span", "Beat switch", E.beat_switch.span(p), E.beat_switch.SPANS,
            when=switch_rule, enabled=switchable)
        keys = E.beat_switch.key_choices(p)
        if keys:
            add(shape, "keys", "Switch chords", design.get("switch_keys"),
                {None:"Original", **{k:E.beat_switch.KEYS[k] for k in keys}},
                when=switch_rule, enabled=switchable)
    if "Hook" in roles:
        tr = p.get("transitions") or {}
        add(shape, "hook_drop_beats", "Before hooks", tr.get("hook_drop_beats", .5), BREAKS)
        if roles.count("Hook") > 1:
            add(shape, "final_hook_drop_beats", "Final return", tr.get("final_hook_drop_beats"),
                {None:"Same as earlier hooks", **BREAKS})
        if "Bridge" in roles:
            add(shape, "bridge_tape_stop", "Tape stop at bridge exit", bool(tr.get("bridge_tape_stop")))
        if "Intro" in roles:
            add(shape, "intro_sweep", "Filtered intro", bool(tr.get("intro_sweep", True)))
    for k, label in E.songcraft.OPTIONS.items():
        if active and E.songcraft.available(p, k) and (k != "verse_lead" or "Verse" in roles):
            if k == "trade_leads":
                label = "Trade melody with "+E.S.label(p["vocal_hook"]["sound"])
            harmony = k == "hook_harmony" and E.songcraft.available(p, "open_hook")
            add("Songwriting", k, label, design.get(k) == 1,
                when={"open_hook": [False]} if harmony else None,
                enabled=not harmony or not E.songcraft.active(p, "open_hook"))

    fx = "Effects & sends"
    if p.get("effect"):
        add(fx, "effect", "Instrument effect", p["effect"]["mode"], E.motion.NAMES)
        enabled = p["effect"]["mode"] != "off"
        when = {"effect": list(E.motion.PART)}
        add(fx, "effect_amount", "Effect amount", p["effect"].get("amount", 100),
            E.motion.AMOUNTS, when=when, enabled=enabled)
        where = E.motion.placements(p)
        if len(where) > 1:
            add(fx, "effect_placement", "Apply effect to", p["effect"].get("placement", "all"),
                where, when=when, enabled=enabled)
    sends = E.sends.controls(p)
    add(fx, "room", "Reverb", sends.get("room","auto"), E.sends.ROOMS)
    for k,label in E.sends.SWITCHES.items():
        add(fx, k, label, sends.get(k, k != "duck"))

    fin_cfg = E.finisher.config(p)
    fin_active = E.finisher.active(p)
    fin_val = fin_cfg["profile"] if (fin_active or p.get("finisher")) else "off"
    active_profiles = [k for k in E.finisher.CHOICES if k != "off"]
    add("Mix & Master Finisher", "finisher_profile", "Mastering profile", fin_val,
        _short(E.finisher.CHOICES))
    add("Mix & Master Finisher", "finisher_bloom", "Chorus bloom", fin_cfg["chorus_bloom"],
        when={"finisher_profile": active_profiles}, enabled=fin_active)
    caption = "Auto mix" if E.auto_mix.supported(p) else "Lead & kick unmasking"
    add("Mix & Master Finisher", "finisher_unmask", caption, fin_cfg["unmask"],
        when={"finisher_profile": active_profiles}, enabled=fin_active)
    return fields


def apply_settings(plan, changes):
    """Dispatch only controls the user touched; respect hand edits and parked choices."""
    if not changes:
        return plan
    available = {f["key"]:f for fields in settings(plan, include_inactive=True).values() for f in fields}
    proposed = {k:f["value"] for k,f in available.items()}
    proposed.update(changes)
    for key,value in changes.items():
        field = available.get(key)
        if (not field or any(proposed.get(k) not in allowed for k,allowed in field.get("when", {}).items())
                or (not isinstance(value,bool) if "choices" not in field else
                         not any(type(k) is type(value) and k == value or
                                 type(k) in (int,float) and type(value) in (int,float) and k == value
                                  for k,_ in field["choices"]))):
            raise ValueError("Choose a setting available on this take: "+key)
    p = plan
    for key, fn in (("structure",producer.restructure), ("intro",producer.set_intro),
                    ("verses",producer.set_verses), ("span",E.beat_switch.change),
                    ("keys",E.beat_switch.change_keys), ("continuity",E.continuity.change),
                    ("hats",E.hi_hats.change), ("backbeat",E.backbeat.change),
                    ("timing",E.hi_hats.change_timing), ("pitch",E.hi_hats.change_pitch),
                    ("effect",E.motion.change)):
        if key in changes:
            p = fn(p, changes[key])
    for k,v in changes.items():
        if k in E.songcraft.OPTIONS:
            p = E.songcraft.change(p,k,v)
        elif k in E.interplay.OPTIONS:
            p = E.interplay.switch(p,k,v)
        elif k in E.voices.vocal_phrasing.OPTIONS:
            p = E.voices.vocal_phrasing.switch(p,k,v)
        elif k.startswith("guitar_"):
            p = E.guitar.change(p,k[7:],v)
        elif k.startswith("clip_"):
            p = dict(p, instrument_clip=dict(p["instrument_clip"], **{k[5:]:v}))
        elif k in ("hook_drop_beats","final_hook_drop_beats","bridge_tape_stop","intro_sweep"):
            tr = dict(p.get("transitions") or {})
            if v is None:
                tr.pop(k,None)
            else:
                tr[k] = v
            p = dict(p, transitions=tr)
        elif k == "feel":
            p = dict(p, player_feel=v)
        elif k == "density":
            p = dict(p, density=v)
    if "emotion" in changes or "arc" in changes:
        p = E.expression.change(p, emotion=changes.get("emotion"), arc=changes.get("arc"))
    sub = {k:changes[k] for k in ("tone","lower","pickups","presence") if k in changes}
    if sub:
        p = E.sub_bass.change(p,**sub)
    if "effect_amount" in changes or "effect_placement" in changes:
        p = E.motion.set_print(p, amount=changes.get("effect_amount"), placement=changes.get("effect_placement"))
    sends = {k:changes[k] for k in ("room", *E.sends.SWITCHES) if k in changes}
    if sends:
        p = E.sends.change(p,**sends)
    if any(k in changes for k in ("finisher_profile", "finisher_bloom", "finisher_unmask")):
        p = E.finisher.change(
            p,
            profile=changes.get("finisher_profile"),
            chorus_bloom=changes.get("finisher_bloom"),
            unmask=changes.get("finisher_unmask"),
        )
    return p


def arrange(plan, sections):
    previous = E.sections(plan)
    form = [(role, n, energy, set(parts)) for role, n, energy, parts in sections]
    if form == previous:
        return plan
    if fitted := producer.fit_lengths(plan, sections):
        return fitted
    design = plan.get("design") or {}
    if (design.get("song_pocket") and not plan.get("custom_sections")
            and not design.get("section_parts") and not design.get("omit_parts")
            and len(previous) == len(form) and all(a[:3] == b[:3] for a, b in zip(previous, form))):
        # Editing one chair is not a new form. Keep the timed arrangement
        # and attach only the differences to each occurrence of a section.
        config = dict(design)
        config.pop("player_edits", None)
        base = E.sections(dict(plan, design=config))
        visits, changes = {}, {}
        for (role, _, _, old), (_, _, _, new) in zip(base, form):
            visit = visits.get(role, 0)
            if old != new:
                changes[f"{role}/{visit}"] = [sorted(new-old), sorted(old-new)]
            visits[role] = visit+1
        if changes:
            config["player_edits"] = changes
        return dict(plan, design=config)
    result = dict(plan, custom_sections=sections)
    # Only a newly isolated player takes over a missing backing band's
    # bars. Editing another row must not change an old saved solo.
    if "player_edits" in design:
        design = dict(design)
        design.pop("player_edits")
        result["design"] = design
    earlier = design.get("exposed_sections", ())
    exposed = [i for i, (role, size, _, parts) in enumerate(form)
               if (i in earlier or i >= len(previous) or (role, parts) != (previous[i][0], previous[i][3]))
               and E.arrangement.exposed_player(plan, role, size, parts)]
    if exposed or earlier:
        result["design"] = dict(design, exposed_sections=exposed)
    return result
