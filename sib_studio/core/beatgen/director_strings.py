"""Pick the bass strings under an exposed guitar melody.

The extra plucks live on the lead's own editable score. One player, no
copied accompaniment, and no additional notes behind the vocal sections.
"""
from __future__ import annotations

from functools import lru_cache
import re

from . import director_band, fretboard, guitar

_PLAYERS = ("live:clean", "live:jazzgtr", "live:nylon", "live:steelgtr", "live:guitar", "live:bridgegtr")
_MODIFIERS = r"(?:(?:soft|clean|jazz|steel(?: string)?|electric|acoustic|nylon(?: string)?) ){0,3}"


def active(plan):
    design = plan.get("design") or {}
    setup = plan.get("guitar") or {}
    return (plan["sounds"].get("melody") in _PLAYERS
            and setup.get("version") == 3 and setup.get("mode") not in ("written", "strum")
            and setup.get("solo") != "on" and plan.get("style") != "country"
            and plan.get("humanize", .2) > 0 and plan.get("density") != "original"
            and not any(plan.get(k) for k in ("instrument_clip", "songbook", "reference", "vocal_fit",
                                             "sketch", "vocal_hook", "custom_sections"))
            and not (plan.get("octaves") or {}).get("melody")
            and not (design.get("manual_comp") or design.get("section_parts") or design.get("omit_parts")
                     or design.get("keyboard_ranges") or design.get("player_edits"))
            and not set(plan.get("edited_parts", ())).intersection(("chords", "counter", "melody")))


def request(plan, *, prefer=None):
    if not active(plan):
        return
    d = plan["director"]
    text = re.sub(r"[\s–-]+", " ", (plan.get("idea") or "").casefold())
    if re.search(r"\b(?:no|without|skip|avoid|don't use) (?:the |a |any )?"
                 r"(?:finger(?:style| ?pick(?:ing|ed)?)|palm mut(?:es?|ing|ed)|picked|muted|extra notes?)\b", text):
        return
    if re.search(rf"\b(?:palm muted|muted|damped) {_MODIFIERS}guitar(?! (?:chords?|replies|answers))\b", text):
        return "palm"
    if (re.search(r"\b(?:single notes?|monophonic|only the melody|no chords?|one string|"
                  r"keep (?:the )?(?:melody|guitar)|as written)\b", text)
            or not d.get("theme")):
        return
    if (re.search(rf"\b(?:picked|finger ?picked|fingerstyle) {_MODIFIERS}guitar(?! (?:chords?|replies|answers))\b", text)
            or re.search(r"\b(?:finger ?pick|pluck) (?:the )?(?:intro|lead|low strings?)\b", text)):
        return "finger"
    if prefer in ("finger", "palm"):
        return prefer
    if (d.get("staging") or {}).get("kind") == "pluck" and d.get("mode") == "pulse" and plan["seed"] % 3:
        return "finger"


@lru_cache(maxsize=256)
def _shape(pitches, chord, root, previous):
    """Find two real lower strings within the same four frets as the melody."""
    limit = min(pitches)-4
    tuning = fretboard.TUNING
    best = None
    for first in range(1, 14):
        frets = (0, *range(first, first+4)) if first <= 4 else range(first, first+4)
        # Top notes can change strings, but cannot occupy a ringing one.
        top = [max((k for k in range(3, 6) if p-tuning[k] in frets), default=0) for p in pitches]
        if not min(top):
            continue
        low = [(i, tuning[i]+f) for i in range(3) for f in frets
               if (tuning[i]+f) % 12 == root and tuning[i]+f <= min(57, limit-3)]
        for s, bass in low:
            for j in range(s+1, min(top)):
                for fret in frets:
                    inner = tuning[j]+fret
                    if (not 3 <= inner-bass <= 12 or inner > limit or inner % 12 not in chord
                            or any((pitch-inner) % 12 in (1, 11) for pitch in pitches)):
                        continue
                    score = (abs(bass-previous)*.44 + abs(inner-bass-7)
                             + abs(bass-51)*.25 + abs(limit-inner-3)*.21 + .03*first)
                    row = score, (s, bass), (j, inner)
                    if best is None or row < best:
                        best = row
    return best[1:] if best else None


def play(plan, out, chart, rows):
    lead = out["melody"]
    if not active(plan) or not lead or not hasattr(lead, "fingers"):
        return
    by_bar = {lane: director_band._by_bar(out[lane], len(chart))
              for lane in ("drums", "bass", "chords", "counter", "melody")}
    previous = 51
    extra = []
    for i, (bar, chord, seats) in enumerate(chart):
        notes = by_bar["melody"][i]
        if (bar.role not in ("Intro", "Outro", "Bridge") or "melody" not in seats
                or i in lead.solos or not 1 <= len(notes) <= 3 or min(rows[i][-1], bar.cut) < 15
                or not chord or bar.root_pc is None or not rows[i][3]
                or any(by_bar[k][i] for k in ("bass", "chords", "counter"))
                or any(key in ("kick", "snare", "clap") for _, key, _ in by_bar["drums"][i])):
            continue
        pitches = tuple(sorted({m for _, _, m, _ in notes}))
        shape = _shape(pitches, tuple(sorted(chord)), bar.root_pc, previous)
        if not shape:
            continue
        thumb, finger = shape
        previous = thumb[1]
        base = 16*i
        high = [n[0]-base for n in notes]
        # An alternating thumb on beat one or a pinched double stop. The
        # second finger picks in the space before an upper answer.
        taps = [(0., thumb)]
        second = next((s for s in (2., 4., 6.) if all(abs(s-t) >= 1.75 for t in high)), None)
        if second is not None and (i % 4 != 3 or len(notes) == 1):
            taps.append((second, finger))
        if (bar.i % 2 and not bar.last and len(notes) == 1 and max(high) <= 6.
                and taps[-1][0] <= 4.):
            taps.append((10., finger))
        # Revisit a low string after an exposed treble note. A measured
        # pulse gives the thumb a job only in the otherwise empty back half.
        intro = (plan.get("director") or {}).get("prelude")
        if (intro and intro[0] >= 4 and bar.role == "Intro" and not bar.last
                and len(taps)+len(high) < intro[0] and taps[-1][0] <= 6.):
            for slot in (8., 10., 12.):
                if all(abs(slot-t) >= 1.75 for t in high) and slot-taps[-1][0] >= 3:
                    taps.append((slot, thumb if slot == 8. else finger))
                    break
        volume = max(n[3] for n in notes)
        for j, (at, (string, pitch)) in enumerate(taps):
            if at == 0 and .01 < high[0] < 1.45:
                continue
            stop = min([s for s, (k, _) in taps[j+1:] if k == string] or [15.4])
            length = min(stop-at-.28, (9.85 if j else 11.4) if not bar.last else 8.45)
            velocity = max(32, min(74, round(volume*(.85 if not j else .73 if j == 1 else .61))))
            extra.append((base+at, round(length, 3), pitch, velocity))
            lead.fingers[base+at, pitch] = string
    if extra:
        lead.extend(extra)
        lead.sort(key=lambda n: (n[0], n[2]))


def bass_pick(plan, string, note, at, span, velocity, unit, strength, swing):
    from . import drums
    pick = (plan["seed"]+round(at)*17+note*41) % 7
    # Let a simultaneous thumb speak just before the upper string without
    # advancing a downbeat into a previous bar.
    when = drums.apply_swing(at, swing)+unit*strength*(.003+.0013*pick)
    touch = guitar.Touch(string, soft=string > 1 and pick % 3 == 0, balanced=True,
                         expressive=True, release=.126, pick_pressure=.32+.036*pick,
                         contact=.16+.025*pick, pick_take=pick, precise_tuning=True)
    return when, span, note, velocity, touch
