"""Tuning and attack preparation for the recorded instruments in Studio depth."""
from __future__ import annotations

import re

import numpy as np


# Corrections in cents, measured across the sustained part of these bank
# recordings. Keep the original approach, vibrato and small tuning variations.
# Each correction is part of the existing sampler transposition, so there is
# only one resampling pass. Other files (including replacement banks) default
# to the tuning of their own sample zone.
_CENTS = {
    "glass/0.flac": 7,
    "players/flute_long/2.flac": 24,
    "players/flute_short/10.flac": 10,
    "solo/7.flac": -20, "solo/10.flac": 15, "solo/14.flac": -18, "solo/20.flac": -8,
    "players/strings_short/2.flac": 8, "players/strings_short/3.flac": 7,
    "players/strings_short/4.flac": 20, "players/strings_short/5.flac": 21,
    "players/strings_short/6.flac": 8, "players/strings_short/11.flac": 11,
    "players/strings_short/12.flac": -9, "players/strings_short/15.flac": 8,
    "players/strings_short/16.flac": -7,
    "players/strings_short/17.flac": -11, "players/strings_short/18.flac": 6,
    "players/strings_short/19.flac": 10,
    "banjo/3.flac": -27, "banjo/15.flac": 9, "banjo/20.flac": 12,
    "banjo/37.flac": 8, "banjo/45.flac": 14,
    "harp/2.flac": 11, "players/harp/2.flac": 8, "players/harp/3.flac": 11,
    "harp/5.flac": 8, "harp/7.flac": 10, "players/harp/7.flac": 11,
    "harp/9.flac": 8, "players/harp/9.flac": 9,
}

# In milliseconds, preserve some of the breath or bow before the main note.
_FRONT = {"strings": 56, "cello": 46, "solo": 28, "harmonica": 24,
          "glass": 42, "flute": 30, "clarinet": 34, "horn": 44, "brass": 32}
SUSTAINED = frozenset(_FRONT) | {"sax", "trumpet", "ocarina", "organ"}

# Keep the original short strokes on styles with and without Studio depth.
SECTION_BOW = 4
SECTION_BOW_PLAIN = 5
COUNTRY_UPRIGHT = 6
TINE_PIANO = 7
SOFT_BASS = 8
PIANO_HAND = 9
SECTION_BLEND = 10
BAND_TOUCH = 11
TEXTURE_TOUCH = 12
BRASS_TOUCH = 13
BRASS_PUSH = 14
BRASS_DRIVE = 15


def enabled(plan, part):
    from . import studio_depth
    sound = plan["sounds"].get(part, "")
    name = sound.removeprefix("live:")
    return (sound.startswith("live:") and (name in SUSTAINED or name in ("harp", "banjo"))
            and part not in plan.get("edited_parts", ()) and studio_depth.active(plan))


def alignment(plan, part, sound=None):
    """Select the saved sampler preparation, also for an alternate player."""
    if sound is not None:
        plan = dict(plan, sounds=dict(plan["sounds"], **{part: sound}))
    design = plan.get("design") or {}
    if plan.get("director"):
        from . import director_color
        if isinstance(plan["director"], dict) and plan["director"].get("brass_touch"):
            from . import director_horns
            if key := director_horns.voice(plan, part):
                return key
        player = director_color.player(plan, part)
        if director_color.texture(plan, player):
            return TEXTURE_TOUCH
        if player in director_color.PIANOS + director_color.BARS + ("clean", "tapekeys"):
            return BAND_TOUCH
    if (design.get("voice_leading") == 1 and plan.get("humanize", .2) > 0
            and part not in plan.get("edited_parts", ())
            and plan["sounds"].get(part) in ("live:grand", "live:piano", "live:c5grand", "live:felt")):
        return PIANO_HAND
    if (design.get("period") == 1 and plan["sounds"].get(part) == "live:stage73"
            and plan.get("humanize", .2) > 0 and part not in plan.get("edited_parts", ())):
        return TINE_PIANO
    # Keep the saved instrument when a player edits a bass note in the grid.
    plucked = ((design.get("country_plucks") == 1 and plan.get("style") == "country")
               or design.get("period") == 1)
    if (part == "bass" and design.get("voice_leading") == 1 and plan["sounds"].get(part) == "live:softbass"
            and part not in plan.get("edited_parts", ())):
        return SOFT_BASS
    if part == "bass" and plucked and plan["sounds"].get(part) == "live:upright":
        return COUNTRY_UPRIGHT
    if (part == "chords" and design.get("song_pocket") == 1
            and plan["sounds"].get(part) == "live:strings" and plan.get("humanize", .2) > 0
            and part not in plan.get("edited_parts", ()) and plan.get("chord_rhythm") != "stabs"):
        from . import song_lead, songcraft
        if song_lead.active(plan):
            if design.get("bow_lines") == 1 and enabled(plan, part):
                return SECTION_BLEND if design.get("session_touch") == 1 else SECTION_BOW
            # Drill and other styles without a Studio depth control don't
            # have the bow_lines flag. Respect an explicit detached attack.
            if not songcraft.supported(plan) and not re.search(
                    r"\b(?:staccato|spiccato|detached|short (?:strings|bows|violins))\b",
                    plan.get("idea") or "", re.I):
                return SECTION_BOW_PLAIN
    if not enabled(plan, part):
        return 0
    if ((plan.get("design") or {}).get("bow_lines") == 1 and part in ("melody", "counter")
            and plan["sounds"][part] == "live:strings" and plan.get("humanize", .2) > 0):
        return 3
    if ((plan.get("design") or {}).get("recorded_attack") == 1
            and plan["sounds"][part] in ("live:glass", "live:ocarina")):
        return 2
    return 1


def shift(file, semitones):
    cents = _CENTS.get(file)
    return semitones + cents/100. if cents else semitones


def piano_image(wave, sr):
    """Narrow just the stereo keys that lose their center on a single speaker.

    Use one gain pair for the whole strike. Match the original two-channel
    power over the first 400 ms. No polarity flips or synthetic delays.
    """
    if wave.shape[1] != 2:
        return 1., 1.
    x = wave[:round(.4*sr)].astype(np.float64, copy=False)
    mid, side = x[:, 0]+x[:, 1], x[:, 0]-x[:, 1]
    m, s = float(mid @ mid), float(side @ side)
    if m < 1.e-10 or m >= .62*(m+s):
        return 1., 1.
    center = min(1.57, (.62*(m+s)/m)**.5)
    return center, ((m+s-center**2*m)/s)**.5


def section_group(note, velocity, group, index):
    """Use the recorded lower section below the violin's open G string."""
    if note < 55:
        if any(abs(root-note) <= 3 for root in index.get("cello", ())):
            return "cello"
    elif velocity < 94 and any(abs(root-note) <= 3 for root in index.get("strings_soft", ())):
        return "strings_soft"
    return group


def section_pressure(wave, sr):
    """Measure one section recording, retaining its bow motion and vibrato."""
    block = max(1, round(.02*sr))
    frames = min(140, len(wave)//block)
    if frames < 11:
        return 0, (0,), (1.,)
    x = wave[:frames*block].reshape(frames, -1)
    power = np.einsum("ij,ij->i", x, x)/x.shape[1]
    # The quiet ensemble takes build for up to two seconds. Ease that
    # slow crescendo over a broad window rather than riding each cycle.
    level = np.sqrt(np.convolve(power, np.full(11, 1./11.), mode="valid"))
    trim = min(21, int(np.argmax(level > .056)))
    time = (np.arange(len(level))+5-trim)*block
    gain = np.clip((.102/np.maximum(.015, level))**.78, .33, 1.68)
    gain *= np.interp(time/sr, (0., .18, .48, 1.65), (.88, .91, 1., .87))
    return trim*block, time, gain


def section_attack(phrase, sr, note, velocity, time, gain):
    """Ease independent bows into a chord, leaving the original gate and tail intact."""
    phrase *= np.interp(np.arange(len(phrase)), time, gain).astype(np.float32)[:, None]
    rise = max(1, round(sr*(.142-.0006*(velocity-60)+.008*(note % 4))))
    end = min(rise, len(phrase))
    phrase[:end] *= np.sin(np.arange(end, dtype=np.float32)*(.5*np.pi/rise))[:, None]**2


def bow_stroke(events, i, group, index):
    """Keep a short down-bow at an entrance, then join the moving notes.

    The soft section sample has a gentler bow than the detached take.
    Judge the previous gap on the performed clock, including its swing.
    A repeated pitch, leap or rest gives the section a new attack.
    """
    t, key, vel, length, _ = events[i]
    if not i:
        return group, False
    at, previous, _, held, _ = events[i-1]
    gap = t - at - held
    joined = (0 < abs(key-previous) <= 4 and -.028 < gap < .096 and held >= .105
              and length >= .144 and vel < 90)
    if (joined and group == "strings_short"
            and any(abs(p-key) <= 2 for p in index.get("strings_soft", ()))):
        group = "strings_soft"
    return group, joined


def phrase_bow(wave, sr, group, joined, velocity):
    """Carry pressure into a slur, softening the scrape on detached notes."""
    if group == "strings_short":
        end = min(len(wave), int(.19*sr))
        if end:
            amount = float(np.clip((102-velocity)/36, .15, 1.))
            # The short articulation has a louder, brighter transient
            # than the sustain. Ease the attack, retain the recorded tail.
            wave[:end] *= np.linspace(1.-.43*amount, 1., end, dtype=np.float32)[:,None]
    elif joined:
        end = min(len(wave), int(sr*.32))
        if end:
            wave[:end] *= np.interp(np.arange(end), (0, .32*end, .78*end, end),
                                    (.83, 1.08, 1.04, 1.)).astype(np.float32)[:,None]


def prepare(wave, sr, name, *, group=None, align_attack=False):
    """Measure the source once per zone, independent of played velocity and gate."""
    if name == "softbass":
        # The soft double bass has a much longer lead-in than the plucked
        # bass. Keep the finger noise and a gentle attack before the body
        # speaks. Measure each zone once, without moving a single note.
        block = max(1, round(.003*sr))
        frames = min(50, len(wave)//block)
        if frames < 8:
            return 0, 1., 1.
        x = wave[:frames*block].reshape(frames, -1)
        power = np.einsum("ij,ij->i", x, x)
        attack = int(np.argmax(power > power.max()*.38**2))
        trim = min(16, max(0, attack-4))
        return trim*block, 1., 1.
    if name not in _FRONT and not (align_attack and name == "ocarina"):
        return 0, 1., 1.
    block = max(1, round(.01*sr))
    frames = min(95, len(wave)//block)
    if frames < 8:
        return 0, 1., 1.
    x = wave[:frames*block].reshape(frames, -1)
    level = np.sqrt(np.einsum("ij,ij->i", x, x)/x.shape[1])
    if group == "strings_short":
        # The release can occupy most of a short stroke. Measure the bow
        # itself so a zone with a long recorded tail doesn't jump in level.
        pressure = float(np.percentile(level[:36], 90))
        if pressure < .0001:
            return 0, 1., 1.
        attack = int(np.argmax(level > pressure*.34))
        trim = min(max(0, attack-4), 14)
        gain = float(np.clip((.145/pressure)**.82, .40, 1.35))
        return trim*block, gain, 1.
    body = float(np.percentile(level, 77))
    if body < .0001:
        return 0, 1., 1.
    if align_attack and name in ("glass", "ocarina"):
        # The high ocarina has a quiet breath before the pitch. A glass
        # swells and recedes several times during a note. Time the pickup
        # from its first sustained rise, preserving the later undulations.
        pressure = np.convolve(level, [.5, .5], mode="valid")
        rise = int(np.argmax(pressure > body*.55))
        if name == "ocarina":
            return min(10, max(0, rise-3))*block, 1., 1.
        trim = min(13, max(0, rise-2))
        front = float(np.percentile(level[trim:trim+14], 75))
        gain = float(np.clip((.115/body)**.51, .72, 1.58))
        support = float(np.clip((body/max(front, .001))**.55, 1., 1.32))
        return trim*block, gain, support
    # A few soft strings take more than a quarter-second to speak. Trim
    # quiet pre-roll only, retaining the attack even on very short answers.
    if name == "solo":
        # A single noisy bow scrape can precede the sustained attack by
        # 150 ms. Require bow pressure over four windows before trimming.
        sustained = np.convolve(level, [.25]*4, mode="valid")
        attack = int(np.argmax(sustained > body*.38))+1
    elif group == "strings_soft":
        # Keep the bow noise but wait for sustained pressure. Some takes
        # include a quiet initial scrape and a very slow crescendo.
        attack = int(np.argmax(np.convolve(level, [.25]*4, mode="valid") > body*.46))+1
    else:
        attack = int(np.argmax(level > body*.34))
    front_blocks = 4 if group == "strings_soft" else round(_FRONT[name]/10)
    trim = min(max(0, attack-front_blocks), 32 if name == "solo" or group == "strings_soft" else 27)
    front = float(np.percentile(level[trim:trim+16], 75))
    support = float(np.clip((body/max(front, .001))**.66, 1., 2.25))
    # Do not turn a section's soft bow into a forte attack. The range is
    # wider for a featured soloist whose quiet notes can otherwise vanish.
    solo = name in ("solo", "harmonica", "flute")
    gain = float(np.clip((.115/body)**(.74 if solo else .51), .56 if solo else .72, 2.15 if solo else 1.58))
    return trim*block, gain, support


def shape(phrase, sr, trim, gain, support):
    """Ease into the first sample and let the full recording take over."""
    if trim:
        rise = min(len(phrase)//3, round(.015*sr))
        phrase[:rise] *= np.linspace(0., 1., rise, dtype=np.float32)[:,None]
    if gain != 1.:
        phrase *= gain
    if support > 1.:
        bloom = min(len(phrase), round(.43*sr))
        phrase[:bloom] *= np.linspace(support, 1., bloom, dtype=np.float32)[:,None]


def sustain(wave, sr, length):
    """Carry a held bow or breath past the end of its recorded zone.

    Find a similar stretch of the *same* pitched take. Both channels move
    together and the attack stays untouched. Never loop a released tail.
    """
    n = len(wave)
    if length <= n or n < max(80, round(.28*sr)):
        return wave
    from scipy import signal
    width = min(round(.105*sr), n//10)
    end = min(round(.84*n), n-width)
    first = max(n//3, end-round(1.35*sr))
    last = end - min(round(.52*sr), n//4)
    if width < 2 or first >= last:
        return wave
    window = wave[end:end+width]
    earlier = wave[first:last+width]
    energy = float(np.sum(window**2))
    if energy < 1.e-9*width:
        return wave
    power = np.cumsum(np.r_[0., np.sum(earlier**2, axis=1)], dtype=np.float64)
    totals = power[width:]-power[:-width]
    # Normalizing by the mean energy also favors similar bow pressure.
    dot = sum(signal.correlate(a, b, mode="valid", method="fft")
              for a, b in zip(earlier.T, window.T))
    match = 2.*dot/(totals+energy)
    pos = int(np.argmax(match))
    begin = first + pos
    if totals[pos] < 1.e-9*width:
        return wave
    # A linear mix of correlated waveforms keeps a steady level. Compensate
    # for the small power dip when the bow or breath is less periodic.
    correlation = np.clip(dot[pos]/np.sqrt(totals[pos]*energy), 0., 1.)
    w = (.5-.5*np.cos(np.linspace(0., np.pi, width, dtype=np.float32)))[:, None]
    gain = np.sqrt(1.-2.*(1.-correlation)*w*(1.-w))
    joined = np.empty((length, wave.shape[1]), wave.dtype)
    joined[:end] = wave[:end]
    joined[end:end+width] = (window*(1.-w) + wave[begin:begin+width]*w)/gain
    # The overlap is inside the repeated segment. Immediately after it the
    # recording continues from the next frame, with no skipped samples.
    cursor = end+width
    start = begin+width
    while cursor < length:
        size = min(cursor-start, length-cursor)
        joined[cursor:cursor+size] = joined[start:start+size]
        cursor += size
    return joined
