"""Automatic instrument balance and supporting drum parts on newly written songs."""
from __future__ import annotations

from functools import lru_cache

import numpy as np

from . import balance, beat_switch, country_trap, flow, interplay, studio_depth


def supported(plan):
    return (plan.get("writing") == 1 and (plan.get("design") or {}).get("version") == 2
            and not plan.get("reference") and bool(plan.get("rhythm")))


def active(plan):
    return (plan.get("design") or {}).get("production_mix") == 1 and supported(plan) and balance.active(plan)


def change(plan, enabled):
    if not supported(plan):
        raise ValueError("Studio balance needs a generated arrangement.")
    design = dict(plan["design"])
    if enabled:
        design["production_mix"] = 1
    else:
        design.pop("production_mix", None)
    return dict(plan, design=design)


def _drummer(plan):
    # The sequencer, clip analysis and explicitly busy patterns own their hits.
    return (active(plan) and plan.get("density") != "full" and not plan.get("sketch")
            and "drums" not in plan.get("edited_parts", ())
            and plan["rhythm"].get("fills") != "more" and flow.mode(plan))


def room_kit(plan):
    """Choose how much of the recorded kit's microphone tone survives."""
    # Committing a grid changes ownership of the strokes, not the microphone.
    if active(plan) and plan.get("palette") != "acoustic":
        return flow.mode(plan)


def studio_kit(plan):
    """The same close microphones must feed the raw take and its fader meter."""
    if (not active(plan) or not studio_depth.active(plan)
            or plan["style"] == "country" and not country_trap.active(plan) or plan.get("palette") != "session"):
        return None
    from . import session, songcraft, texture
    if (texture.active(plan) and plan["sounds"]["drums"].removeprefix("kit:") in session.KITS
            and session.installed()):
        return "float" if country_trap.active(plan) else songcraft.profile(plan)


def kit_presence(plan):
    """Match the stick and snare mic to the kit when mixing a new performance."""
    if ((plan.get("design") or {}).get("kit_presence") != 1 or not active(plan)
            or plan.get("palette") != "session" or not studio_depth.active(plan)):
        return
    kit = plan["sounds"]["drums"]
    if plan["style"] == "country" and not country_trap.active(plan):
        if (kit in ("kit:country", "kit:roadhouse")
                and (plan.get("playing") or {}).get("country") == "highway"):
            return "highway"
    elif (plan["style"] == "melodic_trap" or country_trap.active(plan)) and studio_kit(plan) in ("float", "swing", "late"):
        return {"kit:melodic_trap": "velvet", "kit:dryroom": "dry",
                "kit:softroom": "soft"}.get(kit)
    elif plan["style"] == "rnb" and kit == "kit:rnb" and studio_kit(plan):
        return "after_hours"


def balance_hats(plan):
    """Meter both printed and untreated cymbals on newly recorded kits."""
    design = plan.get("design") or {}
    if (design.get("stick_motion") != 1 or not active(plan)
            or not (design.get("drill_hands") == 1 or studio_depth.active(plan))
            or plan.get("palette") != "session"
            or plan.get("kit_source") or plan.get("sketch") or plan.get("density") == "original"
            or plan.get("style") == "country"
            or (plan.get("treatment") and not plan["treatment"].get("enabled"))):
        return False
    from . import session
    return plan["sounds"]["drums"].removeprefix("kit:") in session.KITS and session.installed()


def kit_attacks(plan, hits, sr):
    """Locate the recorded strikes that set the drum balance for this take."""
    if not hits:
        return {}
    studio = studio_kit(plan)
    # West Coast and pop may have an untreated player with no texture
    # insert. Keep the rest of that kit dry, and still meter the cymbals.
    if not studio and not balance_hats(plan):
        return {}
    from . import drums
    events = {}
    for t, voice, velocity in drums.swing_hits(hits, drums.swing_for(plan)):
        if voice in (_STRIKES if studio else ("hat", "openhat")):
            events.setdefault(voice, []).append((int(t*(15./plan["bpm"])*sr), velocity))
    return events


def kick_attack(plan, audio, hits, sr):
    """Bring the recorded beater through on small speakers, leaving the low note alone.

    Use the same gain on every strike. Only the first few milliseconds of
    the close microphone feed the parallel band, so the kick never acquires
    a sustained buzz and a soft pickup stays behind a downbeat.
    """
    if not hits or sr < 8000 or not studio_kit(plan):
        return
    from scipy import signal
    from . import drums

    swing = drums.swing_for(plan)
    step = 15./plan["bpm"]
    size, before = round(sr*.04), round(sr*.004)
    starts = [int(drums.apply_swing(t, swing)*step*sr) for t, name, _ in hits if name == "kick"]
    starts = [i for i in starts if 0 <= i <= len(audio)-size]
    if not starts:
        return
    # Include the preceding waveform when two kicks are close. A filter
    # started at a nonzero sample could otherwise synthesize a false click.
    pieces = np.zeros((len(starts), before+size), np.float32)
    for row, i in zip(pieces, starts):
        row[max(0, before-i):] = audio[max(0, i-before):i+size, 0]
    room = kit_presence(plan) == "after_hours" and plan["design"].get("inside_kick") != 1
    if room:
        # The R&B room mic carries the mallet mostly below 1.5 kHz.
        # A zero-phase parallel band keeps the original low cycles aligned
        # with the bass, even when the kit is playing very soft pickups.
        band = signal.butter(2, [400., min(4800., sr*.43)], "bandpass", fs=sr, output="sos")
        attack = signal.sosfiltfilt(band, pieces, axis=1)[:, before:].astype(np.float32)
    else:
        band = signal.butter(3, [1580., min(5300., sr*.43)], "bandpass", fs=sr, output="sos")
        attack = signal.sosfilt(band.astype(np.float32), pieces, axis=1)[:, before:]
    t = np.arange(size, dtype=np.float32)/sr
    window = np.minimum(1., t/.00045)*np.clip((.031-t)/.021, 0., 1.)**2
    attack *= window
    dry = pieces[:, before:]
    energies = np.einsum("ij,ij->i", dry, dry)
    selected = energies > max(1.e-8, .08*energies.max())
    if not selected.any():
        return
    brightness = np.einsum("ij,ij->i", attack, attack)[selected]/energies[selected]
    ratio = float(np.sqrt(np.median(brightness)))
    target = {"trap": .088, "melodic_trap": .073, "rnb": .165 if room else .054}.get(
        "melodic_trap" if country_trap.active(plan) else plan["style"])
    if not target or ratio < 1.e-5 or ratio >= target:
        return
    peak = .24 if room else .16
    gain = min(6. if room else 15., target/ratio - 1., peak/max(1.e-6, float(np.max(abs(attack)))))
    for i, stroke in zip(starts, attack):
        audio[i:i+size] += (stroke*gain)[:, None]


# Reference dBFS in the first 40 ms at full velocity, and a make-up limit.
# A closed hat at velocity 58 will still be nearly 8 dB below its reference.
_STRIKES = {"hat": (-20., 6.7), "openhat": (-21., 6.), "rim": (-19.5, 5.),
            "clap": (-16.5, 9.5), "snare": (-15., 6.), "snap": (-20., 5.)}


def strike_gain(plan, voice, audio, sr, strokes, gain):
    """Set one fader per mic, retaining dynamics, alternate samples and rolls."""
    width = round(.04*sr)
    cymbal = voice in ("hat", "openhat") and balance_hats(plan)
    peaks = []
    readings = []
    for i, (at, v) in enumerate(strokes):
        if v < 42 or at < 0 or at+width > len(audio):
            continue
        # Ignore the body of a preceding strike and extremely close rolls.
        if ((i and at-strokes[i-1][0] < .09*sr)
                or (i+1 < len(strokes) and strokes[i+1][0]-at < width)):
            continue
        x = audio[at:at+width]
        power = float(np.einsum("ij,ij->", x, x))/x.size
        if power > 1.e-7:
            readings.append(power*(127./v)**2.3)
            if cymbal:
                peaks.append(float(np.max(np.abs(x)))*(127./v)**1.15)
    if not readings:
        return gain
    # Undo only the performance velocity when metering. Do not normalize
    # individual hits; a ghost note must stay a ghost note at any level.
    ref = 10*np.log10(np.percentile(readings, 65)*gain*gain)
    target, limit = _STRIKES[voice]
    mic = kit_presence(plan)
    # Quiet palm samples can hit the make-up limit several dB below the
    # intended level. Keep the same ceiling on a naturally louder clap.
    if voice == "clap" and mic == "velvet":
        limit += 2.65
    elif voice == "hat" and mic == "soft":
        target -= 1.3
    elif voice == "hat" and mic == "after_hours":
        limit += 2.4
    if plan.get("density") == "open":
        target -= 1.6
    if voice in ("hat", "openhat"):
        target += .6 if flow.mode(plan) == "push" else -1. if plan.get("direction") == "night" else 0.
        if voice == "openhat":
            limit += 3.5
        elif plan["style"] == "trap":
            limit += 6.
        elif plan["style"] == "rnb":
            limit += 1.5
    if cymbal:
        if voice == "hat" and (plan.get("design") or {}).get("hat_style") == "sixteenths":
            target -= 1.65
        if not studio_kit(plan):
            # A close but unprocessed stick can sit 20 dB below the
            # backbeat after the rap fader. Keep a softer articulation.
            # The longer, partly open sample stays audible well after
            # that first 40 ms. Leave more room under its decay.
            limit = 10.5 if voice == "hat" else 5.5
            target -= 2.
        # A tightly closed hat can have a very brief, bright crest even
        # when its body measures quietly. Reserve headroom for the kick.
        # Set one ceiling for the whole mic, leaving the rolls untouched.
        ceiling = (-4. if voice == "hat" else -3.) - 20*np.log10(np.percentile(peaks, 75)*gain)
        return gain*10**(float(np.clip(min(target-ref, ceiling), -4., limit))/20.)
    return gain*10**(float(np.clip(target-ref, -1.8, limit))/20.)


def _cell(plan):
    """Hear the syncopation in the tune. Keep it when the verse changes harmony."""
    seed = plan["rhythm"]["seed"]
    melody = [n for n in interplay.kick_accents(plan) if n[0] < 32 and 2 <= n[0] % 16 <= 7]
    candidates = [n for n in melody if round(n[0]) % 4]
    if candidates:
        t = max(candidates, key=lambda n: n[2])[0]
        return round(t % 16)
    if beat_switch.supported(plan):
        return plan["rhythm"]["cell"][0]
    return flow.pair(flow.mode(plan), seed)[0][1]


def _answer(plan, slot, late):
    """Follow a played accent in this bar or echo it half a bar later."""
    lo, hi = (9, 14) if late else (2, 7)
    notes = [n for n in interplay.kick_accents(plan) if n[0]//16 == slot % plan["loop_bars"]
             and lo <= round(n[0] % 16) <= hi]
    if notes:
        return round(max(notes, key=lambda n: (n[2], n[1]))[0] % 16)
    return min(hi, _cell(plan) + (8 if late else 0))


def phrasing(plan):
    """Keep the recorded kick and bass phrasing in earlier songs intact."""
    return ((plan.get("design") or {}).get("rhythm_phrasing") == 1 and _drummer(plan)
            and "bass" not in plan.get("edited_parts", ()) and plan.get("take") != "Bounce")


def turns(plan):
    return (plan.get("design") or {}).get("flow_turns") == 1 and phrasing(plan)


def _floating_call(plan, bar, hits):
    """Answer the shared offbeat without filling the next bar's long rest."""
    if len(hits) != 3 or plan["density"] == "open" or plan["energy"] < .8:
        return hits
    seed = plan["rhythm"]["seed"]
    turn = ((seed ^ (seed >> 4)) + bar.visit + bar.i//8) % 10
    first, accent, tail = hits
    if turn < 2:
        # One kick under the phrase and a breath across the backbeat.
        return (first, accent) if not bar.final_hook else hits
    if turn < 5:
        return hits
    if turn < 8:
        return first, accent, (9, 12, 14)[turn-5]
    # Let the last kick lean into the following downbeat. Leave the clap
    # clear and at least two sixteenths between the two feet after swing.
    pickup = (9, 12) if tail == 10 else (10, 14) if tail == 11 else (11, 14)
    return first, accent, *pickup


def swing_pair(plan, bar):
    return ((plan.get("design") or {}).get("kick_answers") == 1 and turns(plan)
            and flow.mode(plan) == "swing" and flow.slot(bar) < 2
            and bar.role in ("Hook", "Loop", "Loop A") and not bar.last
            and not plan.get("instrument_clip") and plan["sounds"].get("drums") != "kit:ref"
            and plan["density"] != "open" and plan.get("take") != "Space" and plan["energy"] >= .8)


def _swing_pair(plan, bar):
    """Echo the riff's swung accent or let the bass play across the gap."""
    seed = plan["rhythm"]["seed"]
    call, reply = flow.pair("swing", seed)
    turn = (seed ^ (seed >> 5)) + bar.i//8 + bar.visit
    pickup = (11, 13)[(turn//7 + bar.visit) % 2]
    # A light tap in the answer replaces the first bar's last stroke.
    # Leave a rest on some takes; avoid both backbeats.
    if turn % 7 < 3:
        if bar.i % 2 and turn % 5 == 0:
            return 0, pickup
        tap = (3, reply[1], 7)[turn % 7]
        return (0, tap, pickup) if bar.i % 2 else call[:2]
    if bar.i % 2:
        return 0, pickup
    catch = _answer(plan, 0, True)
    tail = (call[-1], 11, 14, catch if catch != 12 else 13)[turn % 7 - 3]
    return 0, call[1], tail


def feet(plan, bar, written):
    hits = _trim_feet(plan, bar, written)
    if (not phrasing(plan) or not hits or bar.last
            or bar.role not in ("Hook", "Verse", "Loop", "Loop A", "Loop B")):
        return hits
    key = flow.mode(plan)
    i = flow.slot(bar)
    if key == "float" and not i and bar.role != "Verse" and turns(plan):
        return _floating_call(plan, bar, hits)
    if key == "swing" and swing_pair(plan, bar):
        return _swing_pair(plan, bar)
    # The opening accent is shared with the hook writer. The turnaround
    # belongs to the bassist. Shape the two bars in between as a reply.
    if i % 4 not in (1, 2):
        return hits
    seed = plan["rhythm"]["seed"]
    verse = bar.role == "Verse"
    space = plan["density"] == "open" or plan.get("take") == "Space" or plan["energy"] < .72
    turn = ((seed ^ (seed >> 5)) + bar.visit + bar.i//8 + int(verse)) % 2
    if key == "float":
        # Sustain through the vocal answer. Leave the returning pickup
        # intact before the turnaround in the last chorus.
        if i == 1 or (i == 5 and (space or verse)):
            return hits[:1]
        if i == 2 and (verse or space) and turn:
            return hits[:1]
    elif key == "late":
        # A recurring rest on beat one. Re-enter with the played offbeat
        # and let the snare answer it. The next bar resolves back on one.
        if i in (1, 5) and (i == 1 or turn or verse):
            onset = min(6, max(2, _answer(plan, i, False)))
            if len(hits) == 1 or space:
                return (onset,)
            return onset, _answer(plan, i, True)
    elif key == "push":
        # Answer with a short double on one side of the snare. Which
        # side depends on the lead and flips on the returning verse.
        if i in (2, 6) and not space and not bar.final_hook:
            # Keep the first lyric clear when the original line rests or
            # already answers after beat three. Give the rapper the first
            # four bars before putting the hook's double into the verse.
            if verse and not bar.visit and bar.i < 4:
                return hits
            placement = ((seed ^ (seed >> 7)) + bar.visit + bar.i//8 + i//4) % 4
            if placement == 0:
                return hits
            if placement == 1:
                late = min(12, _answer(plan, i, True))
                return 0, late, min(14, late + 2 + turn)
            early = min(5, _answer(plan, i, False) if placement == 2 else _cell(plan))
            return 0, early, min(7, early + 2 + turn)
    elif key == "swing" and len(hits) > 1:
        # Trade a pickup just before beat two with its echo a half bar
        # later. These odd steps inherit the song's own swing exactly once.
        early = 3 if _cell(plan) <= 5 else 7
        echo = 11 if _answer(plan, i, True) <= 11 else 13
        if i in (2, 6) and not bar.final_hook:
            return 0, early if (i == 2) != bool(turn) else echo
        if hits[0] == 0:
            return 0, echo if i == 1 else 7
    return hits


def _trim_feet(plan, bar, written):
    """Make space under the answer before the bassist plays the final kicks."""
    mode = _drummer(plan)
    if (not mode or not written or bar.role not in ("Hook", "Verse", "Loop", "Loop A", "Loop B")
            or "bass" in plan.get("edited_parts", ()) or plan.get("take") == "Bounce"):
        return written
    slot = flow.slot(bar)
    verse = bar.role == "Verse"
    # The hook writer and sequencer keep their opening accent in common.
    if bar.last or (not verse and slot == 0):
        return written
    seed = plan["rhythm"]["seed"]
    phr = bar.visit + bar.i//8
    sparse = plan["density"] == "open" or plan.get("take") == "Space"
    turn = (seed//13 + phr + bar.phrase) % 3
    if not verse and slot in (1, 5) and len(written) > 2:
        # The singer is still finishing the call. Keep the first foot,
        # then wait for the answer instead of adding a second double.
        answer = _answer(plan, slot, True)
        return written[0], answer
    if slot in (2, 6) and written[0] == 0 and len(written) >= 2:
        if (verse or sparse) and turn == 0:
            return (0,)
        if bar.final_hook and slot == 6:
            return 0, _answer(plan, slot, False), 14
        return 0, _answer(plan, slot, turn == 1)
    if not verse and slot == 4 and written[0] == 0 and not bar.final_hook:
        return (0,) if sparse or turn == 2 else (0, _answer(plan, slot, True))
    if verse and slot in (1, 5) and written[0] == 0 and not sparse:
        # Either let the long bass answer ring or place it behind the snare.
        if (seed//11 + phr + slot//4) % 3 == 1:
            return (0, 8 + _cell(plan)) if len(written) > 1 else written
        return (0,)
    if len(written) > 2 and (verse or sparse or (slot + seed//7 + phr) % 3 != 0):
        # Alternate between holding through beat three and stopping early.
        if (slot + phr + seed//5) % 2 and written[-1] >= 9:
            return written[0], written[-1]
        return written[:2]
    return written


def bass_gate(plan, bar, j, start, gap):
    """Release the bass in response to the space after this kick."""
    key = flow.mode(plan)
    gate, limit = flow.gate(key, bar, j)
    if (not phrasing(plan) or bar.role not in ("Verse", "Hook", "Loop", "Loop A", "Loop B")):
        return gate, limit
    if (key == "swing" and not plan["rhythm"].get("sub")
            and (plan.get("design") or {}).get("phrase_development") == 1
            and (plan.get("rap") or {}).get("lane") in ("bay", "soul")
            and not plan.get("custom_sections") and not plan.get("vocal_fit")
            and not plan.get("songbook") and plan["rhythm"].get("bass") == "auto"
            and not {"bass", "drums"}.intersection(plan.get("edited_parts", ()))):
        # A picked downbeat can carry a whole bar when the guitarist lifts.
        # Leave the turnaround short, then let alternate anticipated fifths
        # ring past beat three. The kick time and slide destination stay put.
        side = (bar.phrase + bar.visit + plan["rhythm"]["seed"]//11) % 2
        if not j and start < 1 and gap >= 9 and bar.i % 4 != 3:
            return (.90, 11.65) if bar.i % 2 == side or gap >= 14 else (.79, 7.7)
        if j and 5 <= start <= 8 and gap >= 6 and bar.i % 2 == side:
            return .87, 6.4
    if key == "push" and gap >= 8:
        # Give an isolated downbeat weight. Stop short before the snare.
        return (.84, 6.6) if not j else (.72, 4.5)
    if key == "late" and start and not j:
        return .91, 9.5
    if key == "swing" and start % 4 == 3:
        return .58, 2.8
    if key == "float" and not j and gap > 12 and bar.i % 2:
        return .96, 14.9
    return gate, limit


def hands(plan, bar, hits):
    """Let the hats and backbeat share the clock instead of doubling each other."""
    mode = _drummer(plan)
    half_time = False
    if not mode and beat_switch.phrased(plan):
        half_time = not beat_switch.double_time(plan, bar)
        mode = "late" if half_time else "push"
    if not mode or not hits:
        return hits
    seed = plan["rhythm"]["seed"]
    verse = bar.role == "Verse"
    spare = plan["density"] == "open" or plan.get("take") == "Space"
    accent = _cell(plan)
    # Repeat a two-bar hand pattern, then shift the answer in the second
    # four. The main snare is a time reference even with the hat lifted.
    side = (bar.i + bar.visit + seed//13) % 2
    phase = (seed//19 + bar.phrase + bar.visit) % 3
    back = {round(t) for t,v,w in hits if v in balance.BACK and w >= 62}
    # On returning to half time the side stick on three can be softer than
    # a snare ghost. Keep that downstroke and lift the hat above it.
    # A softer half-time snare can become a cross-stick in the verse.
    # Its *position* distinguishes it from a quiet fill. Keep the original
    # velocity, even as humanization moves it below the ghost threshold.
    anchor = half_time or plan["rhythm"].get("backbeat_anchor") == 1
    if anchor and any(abs(t-8) < .16 and v in balance.BACK for t,v,_ in hits):
        back.add(8)
    kicks = {round(t) for t,v,w in hits if v == "kick"}
    cuts = [n for n in hits if n[1] in ("hat", "openhat")]
    if not cuts:
        return hits
    pulse = {0, 4, 8, 12} - back
    off = {"push": (2, 6, 10, 14), "late": (6, 14, 2, 10),
           "float": (6, 10, 14, 2), "swing": (2, 10, 6, 14)}[mode]
    preferred = (accent, off[(phase + side*2) % 4])
    # Keep rolls as a unit. Do not displace one stroke of a triplet.
    roll = {t for t,_,_ in cuts if any(.25 < abs(s-t) < 1.25 for s,_,_ in cuts)}
    def priority(hit):
        t, v, w = hit
        step = round(t)
        return (step in preferred, step in kicks, v == "openhat" and side, w)

    count = 0 if spare and verse else 1 if spare or verse else 2
    if bar.final_hook or plan.get("take") == "Bounce":
        count += 1
    if bar.role in ("Bridge", "Intro", "Outro"):
        count = 0
    picks = [h for h in cuts if round(h[0]) not in pulse | back and h[0] not in roll]
    extras = sorted(picks, key=priority, reverse=True)[:count]
    allow_roll = (bar.last or bar.final_hook or not spare and not verse and phase == 0)
    out = []
    for hit in hits:
        t, v, w = hit
        step = round(t)
        if v in ("hat", "openhat"):
            if t in roll:
                if not allow_roll:
                    if step not in pulse or abs(step-t) > .12:
                        continue
                else:
                    out.append((t, v, max(1, round(w*.84))))
                    continue
            if step not in pulse and hit not in extras:
                continue
            if step == 0 and (0 in kicks or any(k == "crash" for _,k,_ in hits)):
                if (spare or phase == 1) and side and 4 in pulse:
                    continue
                w *= .79
            if step in (4,12) and (step == 4) == bool(side):
                w *= .82
            if step in preferred:
                w = min(85, w+6)
            w = max(1, round(w))
        elif v == "kick" and step and plan.get("humanize"):
            # The foot leans into the riff, then releases the beater on
            # a weaker step. This also selects a different recorded strike.
            weight = 1.025 if step == accent else .88 if step >= 12 else .925
            w = min(127, max(1, round(w*(1.+(weight-1.)*min(1., 4*plan["humanize"])))))
        elif (v in balance.BACK and w < 62 and (spare or verse or side)
              and not (anchor and abs(t-8) < .16)):
            continue
        elif v in ("perc", "shaker", "accents") and (verse or spare) and step in pulse | back:
            continue
        out.append((t, v, w))
    return out


def _levels(audio, sr):
    """200 ms K-weighted energy, in small chunks with continuous filter state."""
    from scipy.signal import sosfilt
    from ..analysis import _k_weight_sos
    block = max(1, round(sr/5))
    frames = len(audio)//block
    sos = np.asarray(_k_weight_sos(sr), np.float32)
    state = np.zeros((len(sos), 2, audio.shape[1]), np.float32)
    power = np.empty(frames, np.float32)
    for lo in range(0, frames, 24):
        hi = min(frames, lo+24)
        z, state = sosfilt(sos, audio[lo*block:hi*block], axis=0, zi=state)
        a = z.reshape(hi-lo, -1)
        power[lo:hi] = np.einsum("ij,ij->i", a, a)/a.shape[1]
    return power, block


def _reference(audio, sr):
    powers, _ = _levels(audio, sr)
    if not len(powers) or powers.max() < 1.e-9:
        return 0.
    return float(np.percentile(powers[powers > .01*powers.max()], 80))


def _chord_sample(player):
    """Keep the played voicing and its rhythm on both sides of a switch vamp."""
    from .drums import apply_swing
    plan, written, played, swing, _ = player
    if not written:
        return ()
    start = int(written[0][0]//16)
    # Verse two can change harmony at half the usual speed. Include a
    # two-bar answer from the next four, even in a sixteen-bar verse.
    bars = (0, 1, 4, 5) if written[-1][0] >= (start+5)*16 else (0, 1, 2, 3)
    step = 15./plan["bpm"]
    sample = []
    for row, (t, d, pitch, velocity) in zip(written, played):
        bar = int(row[0]//16)-start
        if bar in bars:
            # A bow can start a little before the written downbeat.
            at = apply_swing(t, swing)-16*(start+bar-bars.index(bar))
            sample.append((.075+at*step, d*step, pitch, velocity))
    return tuple(sample)


@lru_cache(maxsize=64)
def _player_level(sound, sample, expressive, natural, align, sr, *, chords=False, section=False):
    """Cache only the meter reading, never a recording or a complete plan."""
    from . import sounds
    duration = max(t+d for t,d,*_ in sample)+.09 if chords else len(sample)*.8
    audio = sounds.render_notes(sound, sample, 1., duration, sr,
                                expressive=expressive, natural=natural, align=align, section=section)
    if chords:
        # Match the sound reaching the fader. A very wide piano or a pad
        # with a strong left hand can lose energy on the Chords bus.
        from .. import dsp
        audio = dsp.stereo_width(dsp.highpass(audio, sr, 142, order=4), 1.35)
        studio_depth.focus(audio, "chords")
    return _reference(audio, sr)


def trade_levels(players, sr, part="melody"):
    """Use the same fader balance for a solo excerpt and a complete exchange.

    A four-bar verse can feature only the answering player. Sample each
    lead's velocity range across twelve attacks. Compare keyboard patches
    on the same four bars so a softer second verse stays softer.
    """
    from . import performance, recorded_tone, session
    chords = part == "chords"
    shared = _chord_sample(players[1]) if chords else None
    levels = []
    for player, _, notes, _, expressive in players:
        sound = player["sounds"][part]
        if not notes or not sound.startswith(("live:", "synth:")):
            return None
        if sound.startswith("live:") and not session.installed():
            return None
        if chords:
            if not shared:
                return None
            sample = shared
        else:
            played = sorted(notes, key=lambda n: n[3])
            count = min(12, len(played))
            sample = []
            for i in range(count):
                _, length, *rest = played[int((i+.5)*len(played)/count)]
                sample.append((i*.8, min(.64, length*15/player["bpm"]), *rest))
        natural = expressive and (player.get("design") or {}).get("performance") == 2
        levels.append(_player_level(sound, tuple(sample), expressive, natural,
                                    recorded_tone.alignment(player, part), min(24000, sr),
                                    chords=chords, section=chords and performance.section(player, part)))
    return levels


def trade(lead, guest, sr, levels=None, *, relative=.92):
    """Share a fader, matching the two players once across the entire take."""
    main, reply = levels or (_reference(lead, sr), _reference(guest, sr))
    gain = np.clip(relative*np.sqrt(main/reply), .15, 6.) if main and reply else 1.
    for i in range(0, len(lead), 131072):
        lead[i:i+131072] += guest[i:i+131072]*np.float32(gain)
    return lead


def _ride(audio, changes, width, *, sides=False):
    """Apply a gain ride with smooth joins. Never scale the same tail twice."""
    if not changes:
        return

    def apply(segment, gain):
        if not sides:
            if isinstance(gain, np.ndarray) or gain != 1.:
                segment *= gain
        elif isinstance(gain, np.ndarray) or gain != 1.:
            for i in range(0, len(segment), 131072):
                left, right = segment[i:i+131072].T
                amount = gain[i:i+len(left), 0] if isinstance(gain, np.ndarray) else gain
                change = (left-right)*(.5*(1.-amount))
                left -= change
                right += change

    cursor = 0
    current = changes[0][1]
    for i, (edge, target) in enumerate(changes[1:], 2):
        following = changes[i][0] if i < len(changes) else len(audio)
        reach = min(width, edge-cursor, (following-edge)//2)
        if reach < 1 or target == current:
            continue
        apply(audio[cursor:edge-reach], current)
        pos = np.linspace(0, np.pi, 2*reach, dtype=np.float32)
        curve = current + (target-current)*.5*(1.-np.cos(pos))
        apply(audio[edge-reach:edge+reach], curve[:, None])
        current = target
        cursor = edge+reach
    apply(audio[cursor:], current)


def _section_width(audio, part, sections, step):
    """Keep exposed players present in mono after a sound or arrangement change.

    A very centered second keyboard can mask a wide first one in the full-song
    meter. Check once per section after the other players' ducking, tapering
    only excess side level. The direct mono signal stays at its written level.
    """
    changes = []
    offset = 0
    for role, bars, _, parts in sections:
        start = round(offset*step)
        offset += 16*bars
        end = min(len(audio), round(offset*step))
        if start >= end:
            break
        gain = 1.
        if part in parts or part == "melody" and "melody_soft" in parts:
            mid, side = studio_depth.stereo_energy(audio[start:end])
            limit = .68 if part == "melody" else .74 if not {"bass", "drums"}.intersection(parts) else .84
            if side > limit**2*mid and mid > (end-start)*1.e-10:
                gain = max(.5, limit*float(np.sqrt(mid/side)))
        changes.append((start, gain))
    if any(gain < 1. for _, gain in changes):
        _ride(audio, changes, round(step*2), sides=True)


def _verse_player(plan, score):
    """The verse tune can live on the instrument or the lead vocal layer."""
    from . import refrain, songcraft, voices
    if not score or not (songcraft.active(plan, "verse_theme") or songcraft.active(plan, "verse_lead")):
        return None, ()
    if voices.active(plan):
        return "counter", refrain.audible(plan, score.get("counter", ()))
    return "melody", score.get("melody", ())


def bridge_lead(plan):
    """A written instrumental break hands the tune to the reply player."""
    from . import songcraft
    design = plan.get("design") or {}
    if design.get("section_balance") != 1 or design.get("bridge_balance") != 1:
        return False
    if plan.get("_audition"):
        return bool(plan["_audition"].get("bridge_lead"))
    return songcraft.active(plan, "bridge_theme")


def _bridge_lift(audio, section, notes, first, last, start, end, reach, trim):
    """Raise a featured line toward the melody fader, leaving its attacks intact."""
    # Ignore a pickup, an isolated answer, or just the previous room tail.
    if sum(first <= t < last for t, *_ in notes) < max(4, (last-first)//16) or not len(section):
        return 0.
    sounding = section[section > max(1.e-8, float(section.max())*.01)]
    if len(sounding) < max(4, .12*len(section)):
        return 0.
    level = 10*np.log10(float(np.percentile(sounding, 80))) + trim
    if level >= -25.8:
        return 0.
    # Include both sides of the crossfade in the peak allowance. A loud
    # answer in a distant chorus shouldn't hold a soft harp down here.
    window = audio[max(0, start-reach):end+reach]
    peak = max(float(np.max(window)), -float(np.min(window)), 1.e-6)
    headroom = 20*np.log10(.42/peak) - trim
    return max(0., min(-25.8-level, 7.5, headroom))


def tone(plan, part):
    """Which faders need a tonal adjustment on this take, before user gains."""
    if ((plan.get("design") or {}).get("tone_balance") != 1 or not active(plan)
            or part in plan.get("edited_parts", ()) or not studio_depth.active(plan)):
        return
    if part == "bass":
        if (studio_depth.sub_profile(plan) and plan["treatment"].get("enabled")
                and plan["design"].get("sub_voice")):
            return "sub"
        return
    sound = plan["sounds"].get(part)
    # The two players trading a fader can have very different spectra.
    # Don't brighten a reply tucked under a singer or a future vocal.
    if part == "melody" and plan.get("vocal_hook"):
        return
    if part in ("melody", "counter") and sound == "live:harmonica" and plan["style"] == "country":
        return "reed"
    if part != "melody" or plan["design"].get("open_hook"):
        return
    if sound in ("live:stage73", "live:felt", "live:vibes", "live:glass", "synth:tapekeys", "synth:prism",
                 "synth:alloy"):
        return "soft"
    if sound in ("live:grand", "live:banjo"):
        return "pluck"


def _mono_power(audio, block):
    samples = audio[:len(audio)//block*block, 0].reshape(-1, block)
    return np.einsum("ij,ij->i", samples, samples)/block


def _sub_trim(audio, block, trim, sparse):
    """Limit long fundamentals that fall below the K-weighting filter.

    A short kick or an octave reply must not pull down a whole take. Use
    the same active-block percentile as the fader ride, measured in mono
    before the user fader. Nothing here can turn up a quiet instrument.
    """
    power = _mono_power(audio, block)
    active = power[power > max(1.e-9, float(power.max())*.01)]
    if not len(active):
        return 0.
    body = 10*np.log10(float(np.percentile(active, 80))) + trim
    limit = -20.45 if sparse else -19.8
    return float(np.clip(limit-body, -1.5, 0.))


def _sub_correction(samples, sr, ramp):
    """Ease the crossover in after a rest, keeping the dry attack on its beat."""
    delta = studio_depth.center_bass(samples, sr)-samples
    # The backward filter can anticipate a hard 808 by several milliseconds.
    # Look for sustained silence, including the tiny tails of the bus filters.
    # A single zero crossing inside a held note must not reset the crossover.
    silent = np.abs(samples) < 1.e-7
    edges = np.flatnonzero(np.diff(silent, prepend=False, append=False)).reshape(-1, 2)
    for a, b in edges[edges[:, 1]-edges[:, 0] >= max(2, round(.001*sr))]:
        delta[a:b] = 0.
        before = delta[max(0, a-len(ramp)):a][::-1]
        after = delta[b:b+len(ramp)]
        before *= ramp[:len(before)]
        after *= ramp[:len(after)]
    return delta


def _deep_balance(audio, sr, block, weighted, trim, crossover):
    """Relieve sustained sub pressure without turning down the upper pitch cue.

    Compare exactly the same sounding 200 ms windows on both meters. A high
    808 or a short octave pickup needs no correction. One setting for the
    take preserves the accents, slides, kick ducking and section dynamics.
    """
    power = _mono_power(audio, block)
    if not len(power):
        return
    sounding = power > max(1.e-9, .01*float(power.max()))
    if np.count_nonzero(sounding) < 3:
        return
    p = power[sounding]
    gap = 10*np.log10(float(p.sum()) / max(1.e-10, float(weighted[sounding].sum())))
    level = 10*np.log10(float(np.percentile(p, 80))) + trim
    reduction = min(2.25 if crossover else 1.85, level + (22. if crossover else 21.65),
                    1.15*(gap - (1.85 if crossover else 2.25)))
    if reduction < .08:
        return
    # Bass is dual mono. Read the untouched right channel for the overlap
    # on both sides of every block. A phase-aligned crossover keeps the
    # note in time with the kick and leaves its upper harmonics in place.
    left, right = audio.T
    amount = np.float32(1.-10**(-reduction/20.))
    pad = round(.05*sr)
    ramp = (.5-.5*np.cos(np.linspace(0., np.pi, max(2, round(.003*sr))))).astype(np.float32)
    for start in range(0, len(audio), 131072):
        end = min(len(audio), start+131072)
        lo = max(0, start-pad)
        correction = _sub_correction(right[lo:end+pad], sr, ramp)
        left[start:end] += amount*correction[start-lo:end-lo]
    right[:] = left


def player_margin(plan, part):
    """Headroom above a player's usual strong notes before easing an accent."""
    if ((plan.get("design") or {}).get("player_dynamics") != 1 or not active(plan)
            or not studio_depth.active(plan) or part in plan.get("edited_parts", ())
            or plan.get("sketch") or plan.get("instrument_clip") or plan.get("vocal_fit")
            or plan.get("custom_sections") and not plan.get("_audition", {}).get("generated_form")):
        return None
    sound = plan["sounds"].get(part)
    if part == "melody" and not plan.get("vocal_hook") and (plan.get("guitar") or {}).get("solo") != "on":
        if sound in ("live:bridgegtr", "live:twang"):
            return 1.7
        if sound in ("live:clean", "live:nylon", "live:jazzgtr", "live:steelgtr", "live:guitar"):
            return 2.65
    if part == "counter" and sound == "live:chimes":
        return 1.6
    if part == "bass" and sound in ("live:upright", "live:pickbass", "live:bass", "live:softbass"):
        return 1.95
    if part == "chords" and sound in ("live:grand", "live:c5grand", "live:piano", "live:stage73"):
        return 4.25
    return None


def _ease_accents(audio, block, energy, reference, margin):
    """Catch an occasional punched note using the existing 200 ms meter.

    Start the fader before the pick arrives and let go over the decay.
    Stereo, printed stems and a soloed instrument follow the same move.
    """
    excess = 10*np.log10(np.maximum(energy, 1.e-12)) - (reference+margin)
    if len(excess) < 5 or np.max(excess) <= 0:
        return
    cut = np.clip(.7*excess, 0., 1.85)
    # Keep the release out of the way of the next note. A pair of loud
    # strokes shares one ride instead of dipping twice in quick succession.
    envelope = cut.copy()
    envelope[:-1] = np.maximum(envelope[:-1], .38*cut[1:])
    envelope[1:] = np.maximum(envelope[1:], .68*cut[:-1])
    envelope[2:] = np.maximum(envelope[2:], .28*cut[:-2])
    blocks = np.flatnonzero(np.diff(envelope, prepend=-1.))
    changes = [(int(i)*block, 10**(-float(envelope[i])/20)) for i in blocks]
    _ride(audio, changes, block//2)


def ride(audio, sr, plan, part, sections, sps, *, score=None):
    """Balance active tones after effects and ducking, before the user's faders.

    One reference for the performance preserves soft sections. Only the
    main sections get a bounded correction, so a reverb tail or a single
    exposed pickup never becomes the loudest instrument in the song.
    """
    if not active(plan) or part not in ("drums", "bass", "chords", "melody", "counter"):
        return
    from . import song_lead
    generated = part not in plan.get("edited_parts", ())
    depth = studio_depth.active(plan) and generated
    focused = generated and song_lead.active(plan)
    player, line = None, ()
    featured = ()
    sectional = (depth and plan["design"].get("section_balance") == 1
                 and any(role in ("Verse", "Hook", "Bridge", "Intro", "Outro") for role, *_ in sections))
    if (sectional or focused) and part in ("chords", "melody", "counter"):
        _section_width(audio, part, sections, sr*sps)
    if sectional and part in ("chords", "melody", "counter"):
        player, line = _verse_player(plan, score)
        if part == "counter" and score and bridge_lead(plan):
            featured = score.get("counter", ())
    energy, block = _levels(audio, sr)
    if not len(energy) or energy.max() < 1.e-7:
        return
    # Discard silence and long room tails, retaining the short, loud attacks.
    threshold = max(1.e-8, float(energy.max())*.01)
    def measure(a):
        return 10*np.log10(max(1.e-10, float(np.percentile(a, 80))))
    reference = measure(energy[energy > threshold])
    margin = player_margin(plan, part)
    country = plan["style"] == "country" and not country_trap.rhythm_bus(plan, part)
    voice = part == "counter" and plan["sounds"].get("counter") == "live:voxair"
    targets = {"drums": -21.45, "bass": -21.55, "chords": -25.45,
               "melody": -23.55, "counter": -23.5 if voice else -26.7}
    if country:
        targets.update(drums=-23.3, bass=-23.5, chords=-25.7, melody=-24.5)
    if depth and country and not voice:
        targets.update(melody=-23.9, counter=-25.85)
    if depth and part == "bass" and studio_depth.sub_profile(plan):
        targets["bass"] -= .95
    density = plan["density"]
    target = targets[part]
    # Keep the distance between players specific to the performance.
    feel = flow.mode(plan)
    if feel == "late" and part == "chords":
        target += .65
    elif feel == "swing" and part == "melody":
        target -= .65
    elif feel == "float" and voice:
        target -= .7
    elif feel == "push" and part == "bass":
        target += .4
    if part == "drums":
        target += {"open": -.9, "full": 1.15}.get(density, 0.)
    if part == "bass" and density == "open":
        target -= .4
    # Limit make-up on percussive sources. A deliberately quiet drum kit,
    # isolated vocal chop or edited part must retain its dynamics.
    limit = {"drums": .25, "bass": .65, "chords": 4., "melody": 1.9,
             "counter": 3.1 if voice else 1.8}[part]
    if margin is not None and part == "chords":
        # Let a softly played piano approach its target under a strong
        # walking bass. The same peak and section limits still apply.
        limit = 6.3
    if depth and country and not voice and part in ("melody", "counter"):
        limit = 6.5 if part == "counter" else 3.5
    limit = min(limit, 20*np.log10(.58/max(float(np.max(audio)), -float(np.min(audio)), 1.e-6)))
    trim = float(np.clip(target-reference, -4.8, limit))
    if (margin is not None and part == "bass"
            and plan["sounds"][part] in ("live:pickbass", "live:upright")):
        trim -= min(1.35, max(0., (reference+trim+25.3)*.65))
    if country and part == "drums" and plan["sounds"][part] == "kit:brushroom":
        from . import country_player
        if country_player.phrasing(plan, part):
            # Keep the lighter dynamic after the kit's peak normalization.
            trim -= .7
    if depth and part == "bass" and studio_depth.sub_profile(plan):
        from . import sub_bass
        if sub_bass.voice(plan) == "round":
            trim += _sub_trim(audio, block, trim, feel == "float" or plan["style"] == "rnb")
        if tone(plan, part) == "sub":
            _deep_balance(audio, sr, block, energy, trim, country_trap.active(plan))
    from . import country_lines
    country_lead = (focused and depth and part == "melody" and country
                    and country_lines.enabled(plan) and not country_trap.active(plan))
    if focused:
        source = plan["sounds"].get(part)
        # A sustaining part stays above the level of a short drum transient
        # for most of the bar. Leave the downbeat and the lead audible.
        if part == "bass":
            if source == "synth:808":
                trim -= float(np.clip(.48*(reference+trim+23.6), .25, 1.5))
            elif source == "live:pickbass" and margin is not None:
                trim -= .55
            else:
                trim -= float(np.clip(.6*(reference+trim+25.), .7, 1.95))
                if country and source == "live:upright" and plan["design"].get("country_plucks") == 1:
                    # The pluck has a stronger low-mid body than the older bass.
                    trim -= 1.1
        elif part == "chords" and source in ("live:strings", "live:horn", "live:brass", "live:drawbar"):
            # A dark registration can already be several dB behind the
            # melody after filtering. Only pull down a prominent bed.
            trim -= float(np.clip(.7*(reference+trim+28.), 0., 1.8))
        elif part == "melody":
            if source in ("live:strings", "live:solo", "live:brass", "live:trumpet"):
                trim -= 1.45
            elif source in ("live:clean", "live:bridgegtr", "live:twang", "live:pedalsteel", "live:nylon"):
                trim -= .85
            elif source == "live:felt":
                trim += .95
            elif (country_lead and source == "live:banjo" and plan["design"].get("country_plucks") == 1
                  and not plan.get("vocal_hook")):
                # Let a short roll speak through the acoustic guitar. Retain
                # the section and peak limits and leave supporting banjo alone.
                trim += 1.75
            elif country_lead and source == "live:harmonica":
                # The harmonica can sustain a loud upper partial throughout
                # a quiet bar. Leave a soft draw alone.
                trim -= float(np.clip(.78*(reference+trim+26.), 0., 2.1))
    changes = []
    reach = round(sr*sps*3)
    offset = 0
    for role, length, _, parts in sections:
        start = round(offset*16*sps*sr)
        offset += length
        end = round(offset*16*sps*sr)
        if start >= len(audio):
            break
        delta = 0.
        if (role in ("Verse", "Hook", "Loop", "Loop A", "Loop B")
                and part not in plan.get("edited_parts", ())
                and (part in parts or part == "melody" and "melody_soft" in parts)):
            segment = energy[round(start/block):round(end/block)]
            sounding = segment[segment > threshold]
            if len(sounding) >= max(4, .12*len(segment)):
                drift = reference-measure(sounding)
                # Preserve the lift at the hook. Let the harmony carry a
                # verse when the top line drops out, with a softer rhythm bed.
                verse = role == "Verse"
                bias = {"drums": -1., "bass": -.55, "chords": .6}.get(part, 0.) if verse else 0.
                if verse and focused and part == "bass" and "drums" in parts:
                    bias -= .6 if plan["sounds"][part] == "synth:808" else 1.
                if (verse and line and part in ("chords", player)
                        and "chords" in parts and {"drums", "bass"}.intersection(parts)):
                    # With a complete tune the verse needs less harmonic support
                    # than an open rap pocket. Keep the solo and short fills up.
                    first, last = (offset-length)*16, offset*16
                    played = sum(min(d, last-t) for t,d,*_ in line if first <= t < last)
                    weight = min(1., max(0., (played/(last-first)-.12)/.23))
                    bias -= weight*(1.48 if part == "chords" else .85)
                delta = bias + float(np.clip(.46*drift, -1.3, 1.6))
                if (country_lead and verse and player == "melody" and plan.get("vocal_pocket", True)
                        and "chords" in parts and {"drums", "bass"}.intersection(parts)):
                    # A quiet response is intentional. Don't bring it up
                    # to the sound of the opening chorus over a singer.
                    delta = min(-.75, delta-.85)
        gain = min(trim+delta, limit)
        if role == "Bridge" and featured:
            from . import bridge_theme
            if bridge_theme.featured(role, length, parts):
                gain += _bridge_lift(audio, energy[round(start/block):round(end/block)], featured,
                                     (offset-length)*16, offset*16, start, end, reach, gain)
        changes.append((start, 10**(gain/20)))
    _ride(audio, changes, reach)
    if margin is not None:
        # If the entire player is already quiet, retain the contrast.
        _ease_accents(audio, block, energy, max(reference, target-trim-1.), margin)
