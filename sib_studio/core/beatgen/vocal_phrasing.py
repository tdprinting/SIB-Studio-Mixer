"""Return to a recognizable refrain and join sung attacks and releases to the line."""
import math

import numpy as np

from . import phrases


OPTIONS = {"syllables": "Sung syllables", "live": "Live phrasing", "vary": "Vary hook endings"}


def supports(plan, key):
    hook = plan.get("vocal_hook") or {}
    if (hook.get("version") != 3 or "counter" in plan.get("edited_parts", ())
            or plan.get("sounds", {}).get("counter") != "live:voxair"):
        return False
    if key == "vary":
        return hook.get("mode") in ("runs", "ensemble", "refrain", "harmony", "duet")
    return key in ("syllables", "live") and hook.get("mode") != "chop"


def switch(plan, key, on):
    if not supports(plan, key):
        raise ValueError("This performance option is unavailable.")
    hook = dict(plan["vocal_hook"])
    if on:
        hook[key] = True
    else:
        hook.pop(key, None)
    return dict(plan, vocal_hook=hook)


def entrance(plan, bar, notes, lead):
    """Hint at the answer before the first chorus and open up a returning call."""
    from . import flow
    hook = plan.get("vocal_hook") or {}
    if (not notes or bar.role not in ("Intro", "Hook")
            or (plan.get("design") or {}).get("sung_answers") != 1
            or not hook.get("vary") or hook.get("mode") not in ("ensemble", "refrain")
            or not supports(plan, "vary") or not flow.mode(plan) or plan.get("vocal_fit")
            or plan.get("custom_sections") or plan.get("songbook") or plan.get("instrument_clip")
            or {"melody", "chords"}.intersection(plan.get("edited_parts", ()))):
        return notes
    if bar.role == "Intro":
        # Keep the actual hook tones. Enter partway through the call, then
        # hold just the destination vowel under the final chord of the intro.
        if not bar.last:
            heard = notes[-2:] if len(notes) >= 3 else notes[-1:]
            return [(t, d, m, max(1, round(v*.84))) for t, d, m, v in heard]
        t, d, m, v = notes[-1]
        end = min(bar.cut-1, t+d)
        start = max(notes[0][0], end-7)
        for s, length, *_ in lead:
            if s < end and s+length > start:
                start = max(start, s+length+.5)
        if end-start < 2:
            return []
        return [(start, end-start, m, max(1, round(v*.82)))]

    if bar.i != 2 or bar.last or len(notes) < 2:
        return notes
    t, d, m, v = notes[0]
    dest, _, pitch, _ = notes[1]
    if d < 4 or abs(t+d-dest) > .001:
        return notes
    if bar.final_hook and 4 <= abs(pitch-m) <= 8:
        # Approach a wide leap from inside the held vowel, leaving the
        # consonant on its original beat. Use one short step of the scale.
        scale = phrases.pitches(plan["root"], plan["scale"])
        options = [p for p in scale if min(pitch,m) < p < max(pitch,m)
                   and abs(p-pitch) <= 2 and abs(p-m) <= 5]
        if options:
            through = min(options, key=lambda p: abs(p-m))
            glide = max(.75, min(1.6, plan["bpm"]*.009))
            return [(t, d-glide, m, v), (dest-glide, glide, through, max(1, round(v*.8))),
                    *notes[1:]]
    if (len(notes) == 3 and m == notes[-1][2] and abs(m-pitch) <= 3
            and not bar.visit and t < 2):
        # A repeated three-note question gets an eighth of breathing room.
        return [(t+2, d-2, m, max(1, round(v*.92))), *notes[1:]]
    return notes


def ending(plan, bar, notes):
    """First sing the motif, then shorten the answer and finally turn back to the chord."""
    if (not plan["vocal_hook"].get("vary") or bar.role != "Hook" or not bar.visit
            or not notes or bar.i == 0 or not (bar.i % 4 == 3 or bar.last)):
        return notes
    t, d, m, v = notes[-1]
    end = min(bar.cut, t+d)
    left = notes[0][0]
    if end-left < 3.4:
        return notes
    if not bar.final_hook:
        # The short reply leaves the end of the fourth bar for a breath.
        a = notes[0]
        split = min(left+2.5, left+(end-left)*.4)
        # A rap duet can start with just two notes in the cadence. On
        # its middle visit let the second singer answer on the landing
        # alone, then sing the complete turn on the final return.
        short_duet = (len(notes) == 2 and plan["vocal_hook"]["mode"] == "duet"
                      and (plan.get("design") or {}).get("phrase_rhythm") == 1
                      and plan.get("density") != "original")
        if a[2] == m or short_duet:
            return [(left, (end-left)*.72, m, round(v*.93))]
        return [(left, split-left, a[2], a[3]),
                (split, (end-split)*.75, m, round(v*.92))]
    scale = phrases.pitches(plan["root"], plan["scale"])
    near = min(range(len(scale)), key=lambda j: abs(scale[j]-m))
    seed = plan["vocal_hook"].get("seed", plan["seed"])
    direction = -1 if m >= 69 or (m > 63 and (seed+bar.i//4) % 2) else 1
    # Guard the edge of a hand-supplied scale and avoid a leap out of the run.
    if not 1 <= near < len(scale)-1:
        return notes
    b = scale[near+direction]
    if abs(b-m)>4:
        return notes
    grace = min(1.42, max(.62, plan["bpm"]*.0088))
    hold = end-t-grace
    if hold < 2.1:
        return notes
    attack = min(1.95, .54*hold)
    # Leave the first phrase alone. Add the ornament only inside the resolving note.
    return [*notes[:-1], (t, attack, m, v), (t+attack, grace, b, round(.82*v)),
            (t+attack+grace, end-t-attack-grace, m, round(.91*v))]


def _join(x, take, offset, width, period, level=1.):
    """Match phase across one pitch period, then fade the two voiced sounds together.

    x owns the attack and take owns the end. The transition never changes the
    outer buffer length. The shift is at most one cycle inside the overlap.
    """
    n = min(width, len(x)-offset, len(take)-period)
    if n < 8:
        return x
    left = x[offset:offset+n]
    # A small decimated correlation is sufficient for crossfading sung vowels.
    stride = max(1, period//40)
    a = left[::stride]
    b = take[:n+period:stride]
    scores = np.correlate(b, a, "valid")
    shift = int(scores.argmax())*stride
    right = take[shift:shift+n]
    ratio = math.sqrt(float(np.dot(left, left))/max(1.e-8, float(np.dot(right, right))))
    gain = min(1.6, max(.52, ratio))*level
    overlap = min(len(x)-offset, len(take)-shift)
    result = x.copy()
    smooth = .5-.5*np.cos(np.linspace(0., np.pi, n))
    result[offset:offset+n] = left*(1-smooth)+right*(smooth*gain)
    result[offset+n:offset+overlap] = take[shift+n:shift+overlap]*gain
    return result


def _piece(clip, midi, duration, sr, release):
    """Tune a short articulation as a unit so its inner scoop and release survive."""
    y, rate, pitch = clip
    ratio = rate/sr * 2**((midi-float(np.median(pitch)))/12.)
    n = min(round(duration*sr), int((len(y)-1)/ratio))
    idx = np.arange(n)*ratio
    if release:
        idx += max(0., len(y)-2-idx[-1])
    i = np.minimum(idx.astype(np.intp), len(y)-2)
    return y[i]+(y[i+1]-y[i])*(idx-i)


def _period(midi, sr):
    return max(2, round(sr/(440*2**((midi-69)/12.))))


def articulate(y, line, step, sr, index, mode, singer=None):
    """Move from a consonant into a vowel and sometimes close to a hum."""
    from .singing import _index, _recording
    bank = _index()["recordings"]
    if len(y) < .29*sr or "em" not in bank:
        return y
    if singer is not None and singer+"_ya" not in bank:
        if singer != "f5":
            return y
        singer = None
    reply = singer in ("f3", "f8")
    _, first, a, *_ = line[0]
    _, last, b, *_ = line[-1]
    if mode != "hum" and first*step >= .19 and (index%2 == 0 or (reply and index%4 == 1)):
        key = ("la" if a <= 64 else "lai" if a <= 68 else "yah") if index%4 == 0 else "na"
        if reply:
            # Use the answering singer's own onset. Keep the bright syllables
            # in their recorded register so the vowels retain their character.
            syllable = ("oh" if index%4 == 0 else "ya") if a < 65 else ("ay" if index%4 else "na")
            key = singer+"_"+syllable
        elif singer and a <= 64:
            key = singer+("_ya" if index%4 else "_oh")
        duration = .32 if singer else .218
        piece = _piece(_recording(key), a, min(duration, first*step*.82), sr, False)
        # Crossfade in reverse so the sustain stays aligned to the score.
        period = _period(a, sr)
        n = min(len(piece)-period, len(y))
        width = min(round(sr*(.17 if singer else .138)), 2*n//3)
        if n > width+period:
            segment = _join(y[:n][::-1], piece[::-1], 0, width, period, .78 if reply else .85)
            # Taper the retained consonant at the start of the buffer.
            count = min(n, round(.02*sr))
            segment[-count:] *= np.linspace(1., 0., count)**2
            y[:n] = segment[::-1]
    if (singer and mode != "hum" and index%4 == 3 and len(line) > 1
            and last*step > .46 and line[-2][1]*step > .18 and 59 <= b <= 66):
        # Re-articulate the long resolution after a two-note glide. Leave
        # fast turns connected and never move the note in the score.
        pos = round((line[-1][0]-line[0][0])*step*sr)
        piece = _piece(_recording(singer+"_ya"), b, .265, sr, False)
        period = _period(b, sr)
        n = min(len(piece)-period, len(y)-pos)
        if n > period*3 and pos > round(.05*sr):
            width = min(round(.138*sr), n//2)
            change = _join(y[pos:pos+n][::-1], piece[::-1], 0, width, period, .79)
            dip = round(.045*sr)
            y[pos-dip:pos] *= np.linspace(1., .23, dip)
            fade = min(n//3, round(.028*sr))
            blend = np.linspace(0., 1., fade)
            change[-fade:] = change[-fade:]*blend[::-1] + y[pos:pos+fade][::-1]*.23*blend
            y[pos:pos+n] = change[::-1]
    if last*step >= .265 and index % 4 in (1, 2):
        key = "mm" if b <= 61 else "em" if b <= 65 else "eem" if b <= 68 else "en"
        if key == "em" and index%8 == 1:
            key = "om"
        if reply:
            if b > 68:
                return y
            key = "mm" if b <= 61 else "em"
        period = _period(b, sr)
        stop = len(y)
        length = {"mm":.325, "em":.31, "om":.292, "eem":.248, "en":.391}[key]
        if reply:
            key = singer+"_"+key
        take = _piece(_recording(key), b, min(length, last*step*.72+.102), sr, True)
        offset = stop-len(take)+period
        width = min(round(sr*.172), (stop-offset)*2//3)
        if offset > 0 and width > period:
            y = _join(y, take, offset, width, period, .68)
            count = min(round(.072*sr), len(y))
            y[-count:] *= np.linspace(1., 0., count)**2
    return y
