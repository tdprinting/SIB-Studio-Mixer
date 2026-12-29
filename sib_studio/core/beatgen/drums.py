"""Drum grooves for each style, plus SIB's own synthesized drum kit (808s, claps, hats, shakers, crashes…).

Grids are 16 steps per bar; each voice is a list of 16 probabilities (1.0 = always).
Events are (step: float, voice, velocity 0-127); hat rolls use fractional steps.
"""
from __future__ import annotations

import numpy as np
from scipy import signal

VOICES = ["kick", "snare", "clap", "hat", "openhat", "rim", "perc"]
EXTRA_VOICES = ("shaker", "crash", "logdrum", "snap", "cowbell", "htom","ltom","ride","pedal","cabasa","deadpluck")
# These players share a row in the sequencer but keep their own samples.
GRID_ROWS = {"shaker": "hat", "snap": "clap"}


def grid_players(rests, play):
    """Resolve shared sequencer rows for one visit to a section."""
    players = {}
    for other, row in GRID_ROWS.items():
        if row in rests and play and other in play:
            players[row] = other
        elif other in rests and row not in rests:
            players[row] = row
    return players


def _g(*steps, p=1.0, n=16):
    g = [0.0] * n
    for s in steps:
        if isinstance(s, tuple):
            g[s[0]] = s[1]
        else:
            g[s] = p
    return g


# style -> settings. bpm range, swing (0 = straight, 0.5 = full shuffle), grids, hat mode, sounds
STYLES = {
    "country": dict(name="Country", bpm=(86, 122), swing=.055, mood="happy", hats="straight", has808=False,
                    grids=dict(kick=_g(0, 8, (6, .24), (14, .25)), snare=_g(4, 12),
                               hat=_g(*range(0, 16, 2)), openhat=_g((14, .12)), perc=_g((10, .12))),
                    melody=("violin", "guitar", "piano"), chords=("guitar", "piano"),
                    counter=("guitar", "violin"), chord_rhythm="pulse", density=.46),
    "trap": dict(name="Trap", bpm=(130, 160), swing=0.0, mood="dark", hats="trap", has808=True,
                 grids=dict(kick=_g(0, (3, .35), (6, .5), (7, .3), (10, .55), (11, .25), (14, .3)),
                            snare=_g(8), clap=_g(8, p=.6), hat=_g(*range(0, 16, 2)), openhat=_g((14, .2)),
                            perc=_g((5, .15), (13, .15))),
                 melody=("bells", "pluck", "piano", "flute", "choir"), chords=("pad", "strings", "choir"),
                 counter=("bells", "arp", "flute", "pluck"),
                 chord_rhythm="sustain", density=0.45),
    "melodic_trap": dict(name="Melodic Trap", bpm=(136, 164), swing=0.0, mood="emotional", hats="trap", has808=True,
                         grids=dict(kick=_g(0, (3, .25), (6, .55), (10, .6), (11, .2), (14, .25)),
                                    snare=_g(8), clap=_g(8, p=.85), hat=_g(*range(0, 16, 2)),
                                    openhat=_g((6, .25), (14, .3)), rim=_g((3, .2), (11, .25)),
                                    perc=_g((15, .15))),
                         melody=("piano", "guitar", "bells", "violin"), chords=("piano", "strings", "pad"),
                         counter=("bells", "violin", "flute", "arp"),
                         chord_rhythm="broken", density=0.5, glide=0.25),
    "rage": dict(name="Rage / Hypertrap", bpm=(140, 158), swing=0.0, mood="hype", hats="trap", has808=True,
                 grids=dict(kick=_g(0, (3, .45), (6, .6), (10, .65), (12, .25), (14, .4)),
                            snare=_g(8, p=.5), clap=_g(8), hat=_g(*range(0, 16, 2)),
                            openhat=_g((2, .35), (10, .35), (14, .3)), perc=_g((7, .25), (15, .25))),
                 melody=("rage", "synth", "bells"), chords=("rage", "pad", "synth"),
                 counter=("arp", "bells", "synth"),
                 chord_rhythm="pulse", density=0.55, glide=0.35, distort808=True),
    "drill": dict(name="Drill", bpm=(138, 146), swing=0.0, mood="dark", hats="drill", has808=True,
                  grids=dict(kick=_g(0, (3, .35), (10, .55), (11, .25), (13, .25)),
                             snare=_g(8, (14, .78), (12, .15)), clap=_g(),
                             hat=_g(0, 3, 6, 8, 11, 14, (7, .35)),
                             openhat=_g((6, .2)), perc=_g((5, .3), (9, .25))),
                  melody=("strings", "piano", "choir", "bells"), chords=("strings", "choir", "pad"),
                  counter=("choir", "violin", "bells"),
                  chord_rhythm="pulse", density=0.4, glide=0.65),
    "detroit": dict(name="Detroit / Flint", bpm=(184, 198), swing=0.0, mood="aggressive", hats="eighths", has808=True,
                    grids=dict(kick=_g(0, (3, .45), (6, .55), (10, .7), (13, .4), (15, .3)),
                               snare=_g(8, p=.7), clap=_g(8), hat=_g(*range(0, 16, 2)),
                               openhat=_g((4, .3), (12, .35)), rim=_g((2, .25), (14, .3)),
                               perc=_g((5, .35), (11, .35))),
                    melody=("piano", "organ", "bells", "synth"), chords=("piano", "organ", "strings"),
                    counter=("bells", "arp", "brass"),
                    chord_rhythm="syncopated", density=0.55, glide=0.15, distort808=True),
    "pluggnb": dict(name="Pluggnb / Cloud", bpm=(126, 142), swing=0.04, mood="chill", hats="trap", has808=True,
                    grids=dict(kick=_g(0, (6, .45), (10, .55), (14, .2)),
                               snare=_g(8, p=.5), clap=_g(8), hat=_g(*range(0, 16, 2)),
                               openhat=_g((2, .35), (10, .3)), rim=_g((4, .25), (14, .35)),
                               perc=_g((7, .2), (15, .25))),
                    melody=("rhodes", "bells", "flute", "pluck"), chords=("rhodes", "pad", "strings"),
                    counter=("bells", "arp", "flute"),
                    chord_rhythm="sustain", density=0.42, glide=0.22),
    "boombap": dict(name="Rap · Boom Bap", bpm=(84, 96), swing=0.28, mood="emotional", hats="eighths", has808=False,
                    grids=dict(kick=_g(0, (7, .45), (10, .8), (2, .2), (15, .2)), snare=_g(4, 12),
                               clap=_g(), hat=_g(*range(0, 16, 2)), openhat=_g((6, .25), (14, .2)),
                               rim=_g((14, .15)), perc=_g()),
                    melody=("piano", "rhodes", "sax", "guitar", "strings"), chords=("rhodes", "piano", "strings"),
                    counter=("sax", "flute", "guitar", "bells"),
                    chord_rhythm="stabs", density=0.4, bass="upright"),
    "lofi": dict(name="Lo-fi", bpm=(70, 88), swing=0.33, mood="chill", hats="eighths", has808=False,
                 grids=dict(kick=_g(0, (7, .4), (10, .6), (11, .2)), snare=_g(4, 12), clap=_g(),
                            hat=_g(*range(0, 16, 2), p=.95), openhat=_g(), rim=_g((7, .15)), perc=_g((15, .1))),
                 melody=("rhodes", "guitar", "piano", "flute"), chords=("rhodes", "piano", "guitar"),
                 counter=("flute", "bells", "guitar"),
                 chord_rhythm="sustain", density=0.35, bass="soft", lofi=True),
    "rnb": dict(name="R&B", bpm=(64, 80), swing=0.15, mood="romantic", hats="eighths", has808=True,
                grids=dict(kick=_g(0, (3, .3), (7, .4), (9, .3), (11, .25)), snare=_g(), clap=_g(4, 12),
                           hat=_g(*range(0, 16, 2)), openhat=_g((10, .2)), rim=_g((6, .3), (14, .25)), perc=_g()),
                melody=("rhodes", "guitar", "pad", "bells"), chords=("rhodes", "pad", "strings"),
                counter=("bells", "flute", "arp", "guitar"),
                chord_rhythm="broken", density=0.35, glide=0.2),
    "westcoast": dict(name="West Coast", bpm=(88, 100), swing=0.12, mood="chill", hats="sixteenths", has808=False,
                      grids=dict(kick=_g(0, (6, .3), (8, .5), (10, .7)), snare=_g(), clap=_g(4, 12),
                                 hat=_g(*range(16), p=.9), openhat=_g((14, .3)), rim=_g(), perc=_g()),
                      melody=("whine", "synth", "piano"), chords=("organ", "rhodes", "pad"),
                      counter=("whine", "brass", "pluck"),
                      chord_rhythm="stabs", density=0.45, bass="synth"),
    "phonk": dict(name="Phonk", bpm=(128, 145), swing=0.0, mood="aggressive", hats="trap", has808=True,
                  grids=dict(kick=_g(0, (3, .4), (6, .5), (10, .6), (11, .3)), snare=_g(8), clap=_g(8),
                             hat=_g(*range(0, 16, 2)), openhat=_g((4, .3), (12, .3)), perc=_g(), rim=_g()),
                  melody=("cowbell", "bells", "synth"), chords=("pad", "choir"),
                  counter=("bells", "choir", "synth"),
                  chord_rhythm="sustain", density=0.6, glide=0.4, distort808=True),
    "afro": dict(name="Afrobeats", bpm=(100, 116), swing=0.1, mood="happy", hats="shaker", has808=False,
                 grids=dict(kick=_g(0, 6, 10, (14, .3), (11, .25)), snare=_g(), clap=_g((8, .45)),
                            hat=_g(*range(16), p=.9), openhat=_g(), rim=_g(3, 6, 10, 12, (14, .5)),
                            perc=_g((2, .4), (7, .4), (13, .4))),
                 melody=("pluck", "guitar", "marimba", "flute"), chords=("pad", "piano", "guitar"),
                 counter=("marimba", "flute", "kalimba", "arp"),
                 chord_rhythm="syncopated", density=0.5, bass="synth"),
    "latin_trap": dict(name="Latin Trap / Reggaeton", bpm=(90, 102), swing=0.04, mood="romantic", hats="eighths", has808=True,
                       grids=dict(kick=_g(0, 4, 8, 12), snare=_g(3, 6, 11, 14), clap=_g((6, .45), (14, .45)),
                                  hat=_g(*range(0, 16, 2)), openhat=_g((10, .25)),
                                  rim=_g((3, .5), (11, .5)), perc=_g((7, .3), (15, .3))),
                       melody=("guitar", "pluck", "flute", "bells"), chords=("pad", "guitar", "rhodes"),
                       counter=("flute", "pluck", "arp"),
                       chord_rhythm="syncopated", density=0.45, glide=0.25),
    "jersey": dict(name="Jersey Club", bpm=(138, 145), swing=0.0, mood="hype", hats="eighths", has808=True,
                   grids=dict(kick=_g(0, 4, 8, 11, 14), snare=_g(), clap=_g(4, 12), hat=_g(2, 6, 10, 14),
                              openhat=_g(), rim=_g(), perc=_g((7, .5), (15, .5))),
                   melody=("pluck", "synth", "choir"), chords=("pad",),
                   counter=("arp", "bells", "choir"),
                   chord_rhythm="pulse", density=0.55),
    "pop": dict(name="Pop Rap", bpm=(88, 104), swing=0.05, mood="happy", hats="eighths", has808=True,
                grids=dict(kick=_g(0, (6, .4), 8, (10, .4)), snare=_g(4, 12), clap=_g(4, 12, p=.7),
                           hat=_g(*range(0, 16, 2)), openhat=_g((14, .3)), rim=_g(), perc=_g()),
                melody=("piano", "guitar", "pluck", "bells"), chords=("piano", "pad", "guitar"),
                counter=("arp", "bells", "guitar"),
                chord_rhythm="pulse", density=0.45),
}
STYLE_WORDS = {
    "country": ["country", "honky tonk", "honky-tonk", "nashville", "bluegrass", "americana",
                "western swing", "texas shuffle"],
    "rage": ["rage", "hypertrap", "carti", "yeat", "ken carson", "opium", "supersaw"],
    "melodic_trap": ["melodic trap", "piano trap", "polo g", "lil durk", "rod wave", "lil baby", "pain beat",
                      "psychedelic trap", "hazy trap", "atmospheric trap", "ambient trap", "spacious trap"],
    "detroit": ["detroit", "flint", "tee grizzley", "michigan", "rio da yung"],
    "pluggnb": ["pluggnb", "plugg", "cloud rap", "summrs", "autumn", "dreamy trap"],
    "latin_trap": ["latin trap", "reggaeton", "dembow", "bad bunny", "perreo", "latin"],
    "trap": ["trap", "atlanta", "atl", "808 mafia", "future", "metro", "southside"],
    "drill": ["drill", "uk drill", "ny drill", "chicago", "pop smoke", "sliding"],
    "boombap": ["boom bap", "boombap", "90s", "old school", "classic", "east coast", "nas", "golden era"],
    "lofi": ["lofi", "lo-fi", "lo fi", "study", "jazzy", "vinyl", "dusty"],
    "rnb": ["r&b", "rnb", "r and b", "slow jam", "sensual", "neo soul", "neo-soul", "rhythm and blues"],
    "westcoast": ["west coast", "g-funk", "gfunk", "la ", "dre", "cali", "lowrider"],
    "phonk": ["phonk", "memphis", "cowbell", "drift"],
    "afro": ["afro", "afrobeat", "afrobeats", "amapiano", "dancehall", "burna", "wizkid"],
    "jersey": ["jersey", "jersey club", "bed squeak", "baltimore"],
    "pop": ["pop", "radio", "catchy", "commercial", "mainstream"],
}


def grid_sample(rng, probs, anchor_min=0.95):
    return [i for i, p in enumerate(probs) if p >= anchor_min or rng.random() < p]


def blend_grids(template, learned, w):
    if not learned or w <= 0:
        return template
    out = {}
    for v in set(template) | set(learned):
        a = template.get(v, [0.0] * 16)
        b = learned.get(v, a)
        out[v] = [(1 - w) * x + w * y for x, y in zip(a, b)]
    return out


def make_pattern(style, rng, bars=4, grids=None, energy=1.0, fills=True, half=False, humanize=0.2):
    """-> (events, kick_steps_by_bar). energy < 0.6 thins the groove (verse intros)."""
    st = STYLES[style]
    grids = grids or st["grids"]
    hat_mode = st["hats"]
    events = []
    kick_by_bar = []
    base = {v: grid_sample(rng, grids.get(v, [0] * 16)) for v in VOICES}
    alt = {v: grid_sample(rng, grids.get(v, [0] * 16)) for v in VOICES}
    hum = max(0.0, min(1.0, float(humanize or 0.0)))

    def _vel(v_base):
        if hum <= 0:
            return int(max(1, min(127, v_base)))
        return int(max(18, min(127, v_base + rng.uniform(-10, 10) * hum)))

    def _jitter(step, voice):
        if hum <= 0 or voice == "kick":
            return step
        # Boom bap & lo-fi pocket: laid-back snare on 2 & 4, slightly relaxed off-beat hats
        if style in ("boombap", "lofi"):
            s_mod = step % 16
            if voice in ("snare", "clap") and (abs(s_mod - 4) < 0.1 or abs(s_mod - 12) < 0.1):
                return max(0.0, step + (0.065 + rng.uniform(0.0, 0.035)) * hum)
            if voice in ("hat", "shaker") and int(round(step)) % 4 == 2:
                return max(0.0, step + (0.16 + rng.uniform(-0.025, 0.025)) * hum)
        if step % 4 == 0 and voice in ("snare", "clap"):
            return step
        return max(0.0, step + rng.uniform(-0.045, 0.045) * hum)

    for b in range(bars):
        use = base if b % 2 == 0 else (alt if rng.random() < 0.5 else base)
        o = b * 16
        kicks = sorted(set(use["kick"]) | {0})
        if len(kicks) == 1 and energy >= 0.7:
            kicks.append(rng.choice([6, 10, 11] if st["has808"] else [7, 10]))
        if b % 4 == 2 and energy >= 0.7 and style not in ("latin_trap", "jersey", "afro"):
            # Answer the first two bars by displacing just one late hit.
            late = [k for k in kicks if k >= 9]
            if late:
                target = late[-1]
                kicks = sorted((set(kicks) - {target}) | {target + 1 if target < 14 else target - 1})
        # Preserve a backbeat even if a reference or learned grid dilutes the anchors.
        anchors = [8] if hat_mode in ("trap", "drill") or style == "detroit" else [4, 12]
        if style not in ("afro", "latin_trap"):
            for s in anchors:
                if s not in use["snare"] and s not in use["clap"]:
                    events.append((o + s, "snare" if any(st["grids"]["snare"]) else "clap", _vel(110)))
        if energy < 0.6:
            kicks = [k for k in kicks if k in (0, 8, 10)] or [0]
        elif energy > 1.1 and rng.random() < 0.35:
            extra_k = rng.choice([3, 6, 11, 14])
            if extra_k not in kicks:
                kicks = sorted(kicks + [extra_k])
        kick_by_bar.append(kicks)
        for s in kicks:
            events.append((o + s, "kick", _vel(118 if s % 8 == 0 else 104)))
        for v in ("snare", "clap", "rim", "perc", "openhat"):
            for s in use[v]:
                if energy < 0.6 and v in ("perc", "openhat"):
                    continue
                vel = 112 if v in ("snare", "clap") else 86
                if v == "clap" and s in use["snare"]:
                    vel = 86
                events.append((_jitter(o + s, v), v, _vel(vel)))
        # Afrobeats / Amapiano woody logdrum accents on bars 2 & 4
        if style == "afro" and energy >= 0.65 and b % 2 == 1:
            for ls, lv in ((6, 88), (11, 82), (14, 92)):
                if rng.random() < 0.75:
                    events.append((_jitter(o + ls, "logdrum"), "logdrum", _vel(lv)))
        # Subtle ghost snares for pocket in boom bap, lo-fi, R&B
        if style in ("boombap", "lofi", "rnb") and energy >= 0.7 and rng.random() < 0.55:
            gs = rng.choice([7, 9, 15])
            events.append((_jitter(o + gs, "snare"), "snare", _vel(42)))
        last = (b % 4 == 3)
        roll = (fills and last) or rng.random() < .35
        if hat_mode == "trap" and b%2 == 0:
            roll = False
        hat_ev = _hats(rng, hat_mode, o, use["hat"], energy, roll=roll)
        for st_h, vh, vel_h in hat_ev:
            events.append((_jitter(st_h, vh), vh, _vel(vel_h)))
        if fills and last and energy >= 0.6:
            if style == "jersey":
                # Iconic Jersey Club bar-4 triplet kick/perc stutter
                for k_idx, off in enumerate((12.0, 13.333, 14.667)):
                    if off not in kicks:
                        events.append((o + off, "kick", _vel(104 + 6 * k_idx)))
                    events.append((o + off, "perc", _vel(80 + 6 * k_idx)))
            elif rng.random() < 0.7:
                if style in ("boombap", "lofi"):
                    events.append((o + 15, "snare", _vel(74)))
                    if rng.random() < 0.5:
                        events.append((o + 14, "snare", _vel(56)))
                elif style == "drill":
                    events += [(o + 13 + k * 0.75, "snare", _vel(64 + 14 * k)) for k in range(4)]
                elif rng.random() < 0.55:
                    events += [(o + 14 + k * 0.5, "snare", _vel(58 + 16 * k)) for k in range(4)]
                else:
                    if 15 not in kicks:
                        events.append((o + 15, "kick", _vel(102)))
                    events.append((o + 14.5, "perc", _vel(78)))
    # One strike at each onset, even where fills coincide with the basic groove.
    clean = {}
    for st, voice, vel in events:
        key = (round(st * 8), voice)
        if key not in clean or vel > clean[key][2]:
            clean[key] = (st, voice, vel)
    return sorted(clean.values()), kick_by_bar


def session_dynamics(events, style, amount):
    """Use a single hi-hat. Relax the tops on a backbeat and accent pickups."""
    open_steps = {round(s * 4) for s, v, _ in events if v == "openhat"}
    backbeats = {round(s * 4) for s, v, vel in events if v in ("snare", "clap") and vel >= 80}
    depth = min(1., amount * 3.)
    result = []
    for s, voice, vel in events:
        step = round(s * 4)
        if voice == "hat" and step in open_steps:
            continue
        if voice in ("hat", "shaker"):
            if step in backbeats:
                vel -= round(depth * 12)
            elif step % 16 == 8 and style in ("boombap", "lofi", "rnb", "afro"):
                vel += round(depth * 7)
        elif voice == "snare" and vel > 90 and style in ("boombap", "lofi", "pop"):
            vel += round(depth * (5 if round(s) % 16 == 12 else -3))
        result.append((s, voice, min(127, max(1, vel))))
    return result


def _hats(rng, mode, o, steps, energy, roll=False):
    ev = []
    if energy < 0.5:
        v_nm = "shaker" if mode == "shaker" else "hat"
        return [(o + s, v_nm, 70) for s in range(0, 16, 4)]
    if mode == "sixteenths":
        return [(o + s, "hat", 90 if s % 4 == 0 else 62 + (s % 2) * 10) for s in range(16) if s in steps or s % 2 == 0]
    if mode == "shaker":
        return [(o + s, "shaker", 82 if s % 4 == 2 else (68 if s % 2 == 0 else 52)) for s in range(16)]
    if mode == "drill":
        for s in steps:
            ev.append((o + s, "hat", 94 if s in (0, 3, 6, 11) else 74))
        if roll:
            s = rng.choice([4, 12])
            ev += [(o + s + k / 3 * 2, "hat", 62 + 11 * k) for k in range(3)]   # triplet skip
        return ev
    if mode == "trap":
        roll_beats = set()
        if roll:
            roll_beats = {rng.choice([1, 2, 3])}
        for beat in range(4):
            s0 = beat * 4
            if beat in roll_beats:
                kind = rng.choice(["32", "trip", "trip16", "trip16"])
                if kind == "32":
                    n, span = 8, 4
                elif kind == "trip":
                    n, span = 6, 4
                else:
                    n, span = 3, 2
                for k in range(n):
                    ev.append((o + s0 + k * span / n, "hat", int(46 + 35 * k / max(1, n - 1))))
                if span == 2:
                    ev += [(o + s0 + 2, "hat", 80)]
            else:
                for s in (s0, s0 + 2):
                    ev.append((o + s, "hat", 96 if s % 4 == 0 else 72))
                if rng.random() < 0.25:
                    ev.append((o + s0 + 3, "hat", 60))
        return ev
    # eighths (boom bap, lofi, pop, detroit, latin_trap, jersey)
    for s in steps:
        ev.append((o + s, "hat", 92 if s % 4 == 0 else 66))
    return ev


def events_to_grid(events, bar=0):
    """Extract a 16-step boolean grid per voice from bar `bar` of a drum event list (for the Step Sequencer)."""
    grid = {v: [False] * 16 for v in VOICES}
    lo, hi = bar * 16, (bar + 1) * 16
    for st, v, _vel in events:
        v_map = GRID_ROWS.get(v, v)
        if v_map in grid and lo - 0.25 <= st < hi - 0.01:
            idx = int(round(st - lo)) % 16
            grid[v_map][idx] = True
    return grid


def apply_grid_to_events(events, grid, bars=4, *, players=None):
    """Replace quantized drum steps across `bars` with the user's 16-step sequencer grid (preserving fractional rolls)."""
    out = []
    players = players or {}
    # Keep fractional hat/snare rolls from existing events if that voice is enabled at all
    for st, v, vel in events:
        v_map = GRID_ROWS.get(v, v)
        if abs(st - round(st)) > 0.08 and v_map in grid and any(grid[v_map]):
            out.append((st, players.get(v_map, v), vel))
    kick_by_bar = []
    for b in range(bars):
        o = b * 16
        kicks = [s for s, on in enumerate(grid.get("kick", [False] * 16)) if on] or [0]
        kick_by_bar.append(kicks)
        for v in VOICES:
            steps = grid.get(v, [False] * 16)
            for s, on in enumerate(steps):
                if not on:
                    continue
                if v == "kick":
                    vel = 118 if s % 8 == 0 else 104
                elif v in ("snare", "clap"):
                    vel = 112
                elif v == "hat":
                    vel = 94 if s % 4 == 0 else 72
                else:
                    vel = 88
                out.append((float(o + s), players.get(v, v), vel))
    out.sort(key=lambda e: e[0])
    return out, kick_by_bar


def _slot(st, voice):
    """Cell shown for a performed stroke, including anticipated downbeats."""
    b, s = divmod(max(0, int(st + .08)), 16)
    return b, GRID_ROWS.get(voice, voice), s


def _grid_hits(events, bars):
    """Retain the played positions and dynamics behind each visible sequencer cell."""
    by_slot = {}
    for st, v, vel in events:
        b, v_map, s = _slot(st, v)
        if b >= bars or v_map not in VOICES:
            continue
        # A drummer can anticipate beat one. Display that hit in the next
        # bar's first cell, retaining the small negative offset for playback.
        local = max(0.0, st) - b * 16
        by_slot.setdefault((b, v_map, s), []).append((local, v, int(max(1, min(127, vel)))))
    return by_slot


def events_to_grid_bars(events, bars=4):
    """Convert `events` into a multi-bar rich sequencer model:
    list (len `bars`) of {voice: [dict(on=bool, vel=int, div=int) x 16]}."""
    default_vels = {"kick": 112, "snare": 112, "clap": 108, "hat": 86, "openhat": 84, "rim": 84, "perc": 84}
    grid_bars = [
        {v: [dict(on=False, vel=default_vels[v], div=1) for _ in range(16)] for v in VOICES}
        for _ in range(max(1, int(bars)))
    ]
    for (b, v_map, s), hits in _grid_hits(events, len(grid_bars)).items():
        cell = grid_bars[b][v_map][s]
        cell["on"] = True
        cell["vel"] = max(vel for _, _, vel in hits)
        cell["div"] = min(4, len(hits))
    return grid_bars


def apply_grid_bars_to_events(grid_bars, style="trap", *, performed=(), original=(), players=None):
    """Expand a multi-bar rich sequencer model (with velocity + 1x/2x/3t/4x rolls) into drum events & kick_by_bar."""
    out = []
    kick_by_bar = []
    played = _grid_hits(performed, len(grid_bars))
    unedited = _grid_hits(original, len(grid_bars)) if original else {}
    voices = {"hat": "shaker"} if STYLES.get(style, {}).get("hats") == "shaker" else {}
    voices.update(players or {})
    for b, bar_dict in enumerate(grid_bars):
        o = b * 16
        kicks = []
        for v in VOICES:
            cells = bar_dict.get(v) or []
            for s in range(min(16, len(cells))):
                c = cells[s]
                on = bool(c.get("on")) if isinstance(c, dict) else bool(c)
                if not on:
                    continue
                vel = int(max(18, min(127, c.get("vel", 100) if isinstance(c, dict) else 100)))
                div = int(max(1, min(4, c.get("div", 1) if isinstance(c, dict) else 1)))
                if v == "kick":
                    kicks.append(s)
                # A two-step triplet spans two cells (two attacks, then one).
                # Preserve the exact strokes when editing another cell or just
                # adjusting velocity. A new subdivision deliberately replaces it.
                hits = played.get((b, v, s), ())
                # Restoring a deleted stroke or undoing a roll should recover
                # its played offset and accents, not quantize it to the grid.
                if unedited and isinstance(c, dict):
                    old = unedited.get((b, v, s), ())
                    if div == min(4, len(old)) and (div != min(4, len(hits))
                            or c.get("vel") == max(w for _, _, w in old)):
                        hits = old
                # A roll on an existing snap or shaker should still use that
                # recording, even if the same row has claps or hats elsewhere.
                emit_v = voices.get(v, v)
                if hits and all(h == hits[0][1] for _, h, _ in hits):
                    emit_v = hits[0][1]
                if isinstance(c, dict) and div == min(4, len(hits)):
                    peak = max(w for _, _, w in hits)
                    if c.get("vel") == peak:
                        vel = peak
                    out.extend((o+t, voice, max(1, round(w*vel/peak))) for t, voice, w in hits)
                elif div <= 1:
                    out.append((float(o + s), emit_v, vel))
                else:
                    for k in range(div):
                        sub_vel = int(max(24, min(127, round(vel * (0.68 + 0.32 * k / max(1, div - 1))))))
                        out.append((round(o + s + k / float(div), 4), emit_v, sub_vel))
        kick_by_bar.append(sorted(set(kicks)) or [0])
    out.sort(key=lambda e: e[0])
    return out, kick_by_bar


def hook_changes(original, edited, bars, *, link_backbeat=False, previous=(), local_kit=False):
    """Keep only changed cells. Unwritten cells can still vary on returning hooks."""
    before, after = (_grid_hits(events, bars) for events in (original, edited))
    linked = ("snare", "clap", "rim") if link_backbeat else ()
    changes = [{} for _ in range(bars)]
    for b, voice, step in sorted(before.keys() | after.keys()):
        slot = b, voice, step
        old, new = before.get(slot, []), after.get(slot, [])
        if old != new:
            # A velocity change follows the drummer. A returning hook may
            # have a different roll here, or no hit at this step at all.
            same = [(t, v) for t, v, _ in old] == [(t, v) for t, v, _ in new]
            changes[b].setdefault(voice, {})[str(step)] = max(w for _, _, w in new) if same else new
    for b, row in enumerate(changes):
        if linked:
            # A programmed snare/clap blend belongs to this step, even
            # after choosing another automatic backbeat in Sounds. Freeze
            # just the edited step, including the empty layer(s) and lag.
            steps = {s for voice in linked for s in row.get(voice, ())}
            for s in sorted(steps, key=int):
                written = [v for v in linked if s in row.get(v, ())]
                for voice in linked:
                    hits = after.get((b, voice, int(s)), [])
                    # A linked layer is part of the edited hand's sound. If a
                    # different visit rests that hand, leave its substitute
                    # alone, especially an isolated snap on the clap row.
                    if local_kit and voice not in written:
                        hits = {"with": written, "hits": hits}
                    row.setdefault(voice, {})[s] = hits
        if "kick" in row and any(not isinstance(value, int) for value in row["kick"].values()):
            # Replacing the kick rhythm programs that bar on every hook.
            # The drummer's variations may otherwise add an unwanted kick
            # or omit the one that the new bass pickup resolves against.
            row["kick"] = {str(s): after.get((b, "kick", s), []) for s in range(16)}
        # A cleared row is a rest even if a later hook would add a fill.
        for voice in row:
            if voice not in linked and not any((b, voice, s) in after for s in range(16)):
                row[voice] = {}
        if row and b < len(previous):
            # Writing a new pattern onto an explicitly cleared row must not
            # bring the returning drummer's old fills back into its gaps.
            # Restoring the original row hands it back to the player.
            for voice, prior in previous[b].items():
                if voice in row and row[voice] and (not prior or len(prior) == 16):
                    row[voice] = {str(s): after.get((b, voice, s), []) for s in range(16)}
        if row and not any((b, voice, s) in after for voice in VOICES for s in range(16)):
            changes[b] = {voice: {} for voice in VOICES}
    return changes


def _hand_layers(row, silent):
    """Resolve companion layers without turning a skipped edit into a cleared row."""
    result = {}
    for voice, slots in row.items():
        if not slots or voice not in ("snare", "clap", "rim"):
            result[voice] = slots
            continue
        for step, value in slots.items():
            if isinstance(value, dict):
                if all(hand in silent for hand in value["with"]):
                    continue
                value = value["hits"]
            result.setdefault(voice, {})[step] = value
    return result


def edit_hooks(events, chart, changes, *, rests=(), players=None):
    """Apply sparse edits after fills, respecting section masks and rests."""
    edits = {}
    for i, (bar, _, parts) in enumerate(chart):
        if bar.role != "Hook" or "drums" not in parts:
            continue
        row = changes[bar.i % len(changes)]
        if row:
            silent = rests[i].difference((players or {}).get(i, ())) if rests else ()
            edits[i] = _hand_layers(row, silent)
    peaks = {}
    for t, v, vel in events:
        key = _slot(t, v)
        peaks[key] = max(peaks.get(key, 0), vel)
    result = []
    for t, v, vel in events:
        b, voice, step = _slot(t, v)
        row = edits.get(b)
        if row and voice in row and (not row[voice] or str(step) in row[voice]):
            change = row[voice].get(str(step))
            if not isinstance(change, int):
                continue
            vel = max(1, round(vel*change/peaks[b, voice, step]))
        result.append((t, v, vel))
    for b, row in edits.items():
        for slots in row.values():
            for hits in slots.values():
                if not isinstance(hits, int):
                    result.extend((16*b+t, v, vel) for t, v, vel in hits)
    # Clear hats/perc also clears accompanying tom and pedal fills. A blank
    # bar stays silent, including crash cymbals for a returning hook.
    sounding = {_slot(t, v)[0] for t, v, _ in result if v in VOICES or v in GRID_ROWS}
    tops = {_slot(t, v)[0] for t, v, _ in result if v in ("hat", "shaker", "openhat", "rim", "perc")}
    rests = edits.keys() - sounding
    played_tops = {_slot(t, v)[0] for t, v, _ in events if v in ("hat", "shaker", "openhat", "rim", "perc")}
    cleared = {b for b in edits if b in played_tops and b not in tops}
    kept = []
    for t, v, vel in result:
        b = _slot(t, v)[0]
        if b in rests or b in cleared and v in EXTRA_VOICES and v not in ("crash", "snap"):
            continue
        # An anticipated downbeat belongs to the next bar. After an explicit
        # bar of silence let it enter exactly on one, preserving its accent.
        if t < b*16 and b-1 in rests:
            t = b*16
        kept.append((t, v, vel))
    return sorted(kept, key=lambda hit: hit[0])


class _SwingV2(float):
    """Render-time amount. Keep the stored setting and legacy scalar API unchanged."""


class _EighthSwing(float):
    """Swing the two eighths within each beat, including the notes between them."""


def swing_for(plan):
    amount = plan["swing"]
    if (plan.get("design") or {}).get("swing_division") == 8:
        return _EighthSwing(amount)
    return _SwingV2(amount) if (plan.get("rhythm") or {}).get("groove_version") == 2 else amount


def apply_swing(step, swing):
    """Continuous swing on the written subdivision, shared by MIDI and audio."""
    if isinstance(swing, _EighthSwing):
        # At 1/3 the two eighths divide a beat 2:1. A triplet fill can
        # occupy steps 0, 1 and 2. Preserve the player's small timing
        # offsets around the heel and the late upstroke.
        distance = abs(step % 4. - 2.)
        return step + 2*swing*min(1., max(0., (1.9-distance)/1.8))
    if isinstance(swing, _SwingV2):
        # Keep small performance offsets around each anchor intact. Interpolate
        # between them so a displaced attack cannot pass the next subdivision.
        # At maximum swing (.45), the minimum slope is 1 - .45 / .80 > 0.
        distance = abs(step % 2. - 1.)
        weight = min(1., max(0., (.9 - distance) / .8))
        return step + swing * weight
    i = int(round(step))
    if abs(step - i) < 0.09 and i % 2 == 1:
        return step + swing
    return step


def swing_hits(events, swing):
    """Use the same drum times for audio, hat chokes and MIDI export.

    Generated hand rolls covering two steps in three equal strokes are already
    triplets. Keep that complete figure straight without exempting isolated
    fractional hits (including a sequencer roll inside one swung step).
    """
    if not isinstance(swing, _SwingV2) or not swing:
        return [(apply_swing(t, swing), v, vel) for t, v, vel in events]
    events = list(events)
    groups = {}
    for i, (t, voice, _) in enumerate(events):
        if voice in ("hat", "snare", "rim", "clap"):
            start = 2 * int((t + .05) // 2)
            groups.setdefault((start, voice), []).append((t, i))
            # A fill can hand the last two triplet strokes to the snare.
            groups.setdefault((start, None), []).append((t, i))
    straight = set()
    for (start, _), hits in groups.items():
        if len(hits) == 3 and all(abs(t - start - j * 2/3) < .05
                                   for j, (t, _) in enumerate(sorted(hits))):
            straight.update(i for _, i in hits)
    return [(t if i in straight else apply_swing(t, swing), v, vel)
            for i, (t, v, vel) in enumerate(events)]


# ---------------------------------------------------------------- synthesized kit
def _env(n, sr, attack=0.001, decay=0.2, curve=4.0):
    t = np.arange(n) / sr
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    return a * np.exp(-curve * t / max(decay, 1e-4))


def _noise(n, seed=0):
    return np.random.default_rng(seed).standard_normal(n).astype(np.float32)


def _bp(x, sr, lo, hi, order=2):
    hi_c = min(float(hi), sr * 0.48)
    lo_c = min(float(lo), hi_c * 0.8)
    sos = signal.butter(order, [max(15.0, lo_c), hi_c], btype="band", fs=sr, output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


def _hp(x, sr, f, order=2):
    sos = signal.butter(order, min(float(f), sr * 0.46), btype="high", fs=sr, output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


def _lp(x, sr, f, order=2):
    sos = signal.butter(order, min(float(f), sr * 0.48), btype="low", fs=sr, output="sos")
    return signal.sosfilt(sos, x).astype(np.float32)


def synth_hit(voice, sr, variant=0, vel=110, rr=0):
    """SIB's drum machine. `variant` picks kit flavour; `vel` shapes brightness; `rr` adds subtle round-robin."""
    seed_base = int(variant) * 31 + int(rr) * 7 + 7
    rng = np.random.default_rng(seed_base)
    v_norm = float(np.clip(vel / 127.0, 0.15, 1.0))
    rr_det = 1.0 + ((int(rr) % 5) - 2) * 0.006
    voice = {"cabasa":"shaker", "pedal":"hat", "ride":"openhat","deadpluck":"logdrum"}.get(voice,voice)
    if voice in ("htom","ltom"):
        t = np.arange(int(sr*.62))/sr
        f = rr_det * (168 if voice=="htom" else 108) * (1+.46*np.exp(-t*52))
        ph = np.cumsum(f)*2*np.pi/sr
        x = (np.sin(ph)+.22*np.sin(ph*1.54)) * np.exp(-t*8.8)
        x += .12*rng.standard_normal(len(t))*np.exp(-t*97)
        x *= np.minimum(1,t/.0015)
    elif voice == "kick":
        n = int(sr * 0.42)
        t = np.arange(n) / sr
        # Tight punchy 808-companion kicks (0, 2) + warm round boom-bap kicks (1, 3)
        presets = [
            (210, 52, 42, 0.17),
            (160, 46, 28, 0.32),
            (235, 55, 48, 0.14),
            (175, 48, 32, 0.28),
        ]
        f0, f1, drop, dec = presets[variant % len(presets)]
        f = (f1 + (f0 - f1) * np.exp(-t * drop)) * rr_det
        ph = 2 * np.pi * np.cumsum(f) / sr
        body = (np.sin(ph) + 0.24 * np.sin(2 * ph) * np.exp(-t * 28)) * _env(n, sr, 0.0004, dec, 3.8)
        body += .18 * np.sin(2 * np.pi * 118 * t) * _env(n, sr, .0008, .072, 4)
        click = _hp(_noise(n, 1 + seed_base), sr, 2200) * _env(n, sr, 0.0002, 0.006, 6) * (0.24 + 0.18 * v_norm)
        x = np.tanh((1.45 + 0.35 * v_norm) * (body + click))
    elif voice == "snare":
        n = int(sr * 0.28)
        t = np.arange(n) / sr
        f_sn = (178 + 14 * (variant % 3)) * rr_det
        tone = (np.sin(2 * np.pi * (f_sn + 48 * np.exp(-t * 45)) * t)
                + 0.35 * np.sin(2 * np.pi * f_sn * 1.58 * t) * np.exp(-t * 32)) * _env(n, sr, 0.0004, 0.085, 5)
        nz_hi = 5500 + 4500 * v_norm
        nz = _bp(_noise(n, 2 + seed_base), sr, 1300, nz_hi) * _env(n, sr, 0.0004, 0.165, 5)
        crack = _hp(_noise(n, 20 + seed_base), sr, 3800) * _env(n, sr, 0.0002, 0.022, 6) * (0.25 + 0.15 * v_norm)
        shell = _bp(_noise(n, 65 + seed_base), sr, 420, 1550) * _env(n, sr, .001, .135, 4)
        x = np.tanh(1.35 * (0.94 * tone + 0.75 * nz + crack + .62 * shell))
    elif voice == "clap":
        n = int(sr * 0.35)
        nz = _bp(_noise(n, 3 + seed_base), sr, 950, 5200 + 2400 * v_norm, 2)
        env = np.zeros(n)
        jitter = rng.uniform(-0.0012, 0.0012, 3) if rr else np.zeros(3)
        for k, d in enumerate((0.0, 0.010 + jitter[1], 0.021 + jitter[2])):
            i = max(0, int(d * sr))
            env[i:] += _env(n - i, sr, 0.0003, 0.012, 5) * (0.82 + 0.09 * k)
        i = int(0.029 * sr)
        env[i:] += _env(n - i, sr, 0.001, 0.19, 5) * 0.62
        x = nz * env
    elif voice in ("hat", "openhat"):
        dur = 0.052 if voice == "hat" else 0.42
        n = int(sr * (dur + 0.05))
        t = np.arange(n) / sr
        # Bandlimited 6-partial inharmonic FM metallic cluster (no aliasing np.sign squares)
        ratios = (318.5, 443.2, 589.7, 746.1, 895.4, 1112.0)
        metal = np.zeros(n, np.float32)
        for idx_f, base_f in enumerate(ratios):
            # Put the resonances inside the high-frequency passband.
            fc = base_f * 10.5 * rr_det * (1.0 + 0.02 * (variant % 3))
            if fc >= sr * 0.45:
                continue
            ph0 = float(rng.uniform(0, 2 * np.pi))
            fm = 0.65 * np.sin(2 * np.pi * min(fc * .14, sr * 0.45 - fc) * t + ph0) * np.exp(-t * 35.0)
            metal += np.sin(2 * np.pi * fc * t + fm + idx_f * 0.7).astype(np.float32)
        metal /= 6.0
        shimmer = _hp(_noise(n, 4 + seed_base), sr, 6200) * 0.45
        cut_hi = min(sr * 0.47, 7200.0 + 8800.0 * v_norm)
        x = _bp(.5 * metal + shimmer, sr, 5400, cut_hi, 2)
        x = x * _env(n, sr, 0.00025, dur * (0.8 + 0.23 * v_norm), 4.2)
    elif voice == "shaker":
        n = int(sr * 0.11)
        t = np.arange(n) / sr
        nz = _bp(_noise(n, 8 + seed_base), sr, 4200, min(14500, sr * 0.47), 2)
        env = np.maximum(0., np.sin(np.pi * np.clip(t / 0.075, 0, 1))) ** 1.6 * np.exp(-t * 14.0)
        x = nz * env
    elif voice == "crash":
        n = int(sr * 1.35)
        t = np.arange(n) / sr
        metal = sum(
            np.sin(2 * np.pi * f * rr_det * t + 1.1 * np.sin(2 * np.pi * (f * 0.71) * t) * np.exp(-t * 4.0))
            for f in (385.0, 528.0, 712.0, 964.0, 1290.0) if f < sr * 0.45
        ) / 5.0
        wash = _bp(_noise(n, 11 + seed_base), sr, 3400, min(15500, sr * 0.47), 2) * 0.65
        x = (metal.astype(np.float32) * 0.45 + wash) * _env(n, sr, 0.001, 0.85, 3.6)
    elif voice == "logdrum":
        n = int(sr * 0.34)
        t = np.arange(n) / sr
        f_ld = (72.0 + 110.0 * np.exp(-t * 36.0)) * rr_det
        ph = 2 * np.pi * np.cumsum(f_ld) / sr
        wood = np.sin(ph + 1.35 * np.sin(2.0 * ph) * np.exp(-t * 22.0))
        knock = _bp(_noise(n, 15 + seed_base), sr, 500, 2200) * _env(n, sr, 0.0002, 0.012, 6) * 0.28
        x = (wood * _env(n, sr, 0.0006, 0.22, 4.2) + knock).astype(np.float32)
    elif voice == "snap":
        n = int(sr * 0.09)
        t = np.arange(n) / sr
        pop = np.sin(2 * np.pi * (2150 * rr_det) * t) * _env(n, sr, 0.0002, 0.012, 6)
        nz = _bp(_noise(n, 18 + seed_base), sr, 1800, 7500) * _env(n, sr, 0.0002, 0.028, 6)
        x = 0.65 * pop + 0.75 * nz
    elif voice == "rim":
        n = int(sr * 0.08)
        t = np.arange(n) / sr
        x = (np.sin(2 * np.pi * 1720 * rr_det * t) * 0.65
             + _bp(_noise(n, 5 + seed_base), sr, 2000, 7200)) * _env(n, sr, 0.0002, 0.02, 6)
    elif voice == "perc":
        n = int(sr * 0.25)
        t = np.arange(n) / sr
        f = ((380 + 50 * (variant % 3)) + 300 * np.exp(-t * 26)) * rr_det
        x = np.sin(2 * np.pi * np.cumsum(f) / sr) * _env(n, sr, 0.0005, 0.12, 5)
    elif voice == "cowbell":
        n = int(sr * 0.35)
        t = np.arange(n) / sr
        # Bandlimited odd-harmonic square pair (540 Hz & 800 Hz) for classic 808 Memphis cowbell
        c1 = np.sin(2 * np.pi * 540 * t) + (1 / 3) * np.sin(2 * np.pi * 1620 * t) + (1 / 5) * np.sin(2 * np.pi * 2700 * t)
        c2 = np.sin(2 * np.pi * 800 * t) + (1 / 3) * np.sin(2 * np.pi * 2400 * t) + (1 / 5) * np.sin(2 * np.pi * 4000 * t)
        x = _bp((c1 + c2).astype(np.float32), sr, 500, 3400) * _env(n, sr, 0.0005, 0.21, 4)
    else:
        x = np.zeros(int(sr * 0.1))
    x = np.asarray(x, np.float32)
    return x / (np.abs(x).max() + 1e-9) * 0.9


def synth_808(midi, length_s, sr, glide_to=None, drive=0.35, decay=None, sample=None, sample_midi=None,
              glide_mode="auto"):
    """An 808 note: sine with a punchy pitch drop, long tail, saturation; optional glide.
    sample: a one-shot 808 cut from a reference beat, re-pitched to the note (including glide!)."""
    n = int(sr * max(0.08, length_s + 0.08))
    t = np.arange(n) / sr
    f = 440.0 * 2 ** ((midi - 69) / 12)
    mode = glide_mode
    if mode == "auto" and glide_to is not None:
        mode = "slide_into" if (length_s <= 0.36 or abs(glide_to - midi) >= 7) else "tail"
    if sample is not None and sample_midi:
        r1 = 2.0 ** ((midi - sample_midi) / 12.0)
        if glide_to is not None:
            r2 = 2.0 ** ((glide_to - sample_midi) / 12.0)
            g0 = int(n * (0.32 if mode == "slide_into" else 0.52))
            span = max(1, int(sr * (0.06 if mode == "slide_into" else 0.075)))
            k = np.clip((np.arange(n) - g0) / span, 0.0, 1.0)
            step_r = r1 * (1.0 - k) + r2 * k
            idx = np.cumsum(step_r) - step_r[0]
        else:
            idx = np.arange(n, dtype=np.float64) * r1
        valid = idx < (len(sample) - 1)
        y = np.zeros(n, np.float32)
        if np.any(valid):
            y[valid] = np.interp(idx[valid], np.arange(len(sample)), sample).astype(np.float32)
    else:
        fr = np.full(n, f, dtype=np.float64)
        fr *= 1.0 + 0.95 * np.exp(-t * 62.0)            # attack thump
        if glide_to is not None:
            f2 = 440.0 * 2 ** ((glide_to - 69) / 12)
            g0 = int(n * (0.32 if mode == "slide_into" else 0.52))
            span = max(1, int(sr * (0.06 if mode == "slide_into" else 0.075)))
            k = np.clip((np.arange(n) - g0) / span, 0.0, 1.0)
            # Smooth half-cosine S-curve pitch glide
            k = 0.5 - 0.5 * np.cos(np.pi * k)
            if mode == "performed":
                from .studio_depth import glide_window
                start, end = glide_window(length_s)
                x = np.clip((t-start)/(end-start), 0., 1.)
                fr *= 2**((glide_to-midi)/12.*(.5-.5*np.cos(x*np.pi)))
            else:
                fr = fr * (1.0 - k) + f2 * k
        ph = 2 * np.pi * np.cumsum(fr) / sr
        y = np.sin(ph) + 0.12 * float(drive) * np.sin(2 * ph)
        drv = 0.6 + 2.4 * max(0.0, float(drive))
        y = np.tanh(y * drv) / np.tanh(drv)
    d = decay if decay is not None else max(0.35, min(length_s, 1.6))
    env = np.minimum(1.0, t / 0.003) * np.exp(-t / (d * 0.9))
    rel = np.clip((length_s + 0.06 - t) / 0.05, 0, 1)
    return (y * env * rel).astype(np.float32) * 0.9
