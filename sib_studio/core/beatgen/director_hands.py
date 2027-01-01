"""Short, clear hand accents for automatic Director Session kits."""
from __future__ import annotations

import numpy as np

from . import director_depth, director_presence, session
from .texture import _filter


def player(plan):
    """Return a small render key including the shape of the measured hand."""
    d = plan.get("director")
    design = plan.get("design") or {}
    if (not isinstance(d, dict) or d.get("pocket") != 2 or d.get("mode") == "classic"
            or not (d.get("band") or d.get("staging")) or plan.get("palette") != "session"
            or plan.get("kit_source") or plan.get("embedded_kit")
            or design.get("session_mix") != 1 or design.get("backbeat", "written") != "written"):
        return
    edits = (plan.get("rhythm") or {}).get("hook_edits") or ()
    if any(isinstance(row, dict) and any(v in row for v in ("snare", "rim", "clap", "snap"))
           for row in edits):
        return
    tone = director_depth.kit(plan)
    if (not tone or len(tone) != 6 or not tone[2]
            or (plan.get("sounds") or {}).get("drums", "").removeprefix("kit:") not in session.KITS
            or not session.installed()):
        return
    result = (tone[0], tone[1], tone[4] == "soft", *tone[5][2:5])
    presence = director_presence.profile(plan)
    return (*result, presence) if presence else result


def room(player):
    """Use the guide's release to vary just the automatic hand send."""
    tail = player[5]
    if not player[1]:
        return .81
    return (.35 if player[2] else .20)+.031*(tail+20.)


def gain(player, voice):
    # The straight rap kits use quieter side stick and palm microphones.
    if not player[1]:
        return 1.44 if voice == "rim" else 1.34
    if voice == "snare":
        return 1.03 if player[2] else 1.23 if player[3] > 1.5 else 1.15
    return 1.06


def ease_exposed(audio, sr, plan, hits):
    """Lean back on a bare, sharp hand after the kit has been calibrated."""
    from collections import Counter
    from scipy import signal
    from . import balance, drums, sends
    if not hits or sr < 12000 or not balance.active(plan):
        return
    tone = player(plan)
    route = sends.route(plan, "drums")
    if not tone or route.room != "auto" or not route.echo:
        return
    # director_print pins these endpoints for explicit hand directions.
    # Keep a measured kit at the same extremes intact too.
    chest, wire, tail = tone[3:6]
    if wire in (-12., -1.) or chest == 6. or tail in (-20., -6.):
        return
    played = sorted(drums.swing_hits(hits, drums.swing_for(plan)))
    support = Counter(round(t)//16 for t, voice, _ in played if voice not in balance.BACK)
    sps = 15./plan["bpm"]
    before, after = round(.010*sr), round(.105*sr)
    contact = slice(before, before+round(.040*sr))
    time = np.arange(-before, after)/sr
    taper = np.interp(time, (-.006, -.001, .007, .025, .042, .094),
                      (0., 1., 1., .79, .79, 0.)).astype(np.float32)
    # With some pulse underneath, keep more midrange in a short, dry hit.
    dry = min(1., max(0., (-tail-11.)/3.))
    split = tuple(signal.butter(2, hz, btype="highpass", fs=sr, output="sos").astype(np.float32)
                  for hz in (735., 735.+755.*dry))
    margin = min(8., max(0., tail+19.))
    for j, (t, voice, velocity) in enumerate(played):
        if voice not in balance.BACK or velocity < 65:
            continue
        # Leave busy bars and overlapping hits (including kick stacks) alone.
        count = support[round(t)//16]
        if (count >= 9 or (j and (t-played[j-1][0])*sps < .070)
                or (j+1 < len(played) and (played[j+1][0]-t)*sps < .105)):
            continue
        at = int(t*sps*sr)
        if at < before or at+after > len(audio):
            continue
        block = audio[at-before:at+after]
        # Filter in both directions, leaving the shell and stereo timing intact.
        sos = split[int(count > 0)]
        edge = signal.sosfilt(sos, block, axis=0)
        edge = signal.sosfilt(sos, edge[::-1], axis=0)[::-1]
        level = 10.*np.log10(max(1.e-10, float(np.mean(edge[contact]**2))))
        body = 10.*np.log10(max(1.e-10, float(np.mean((block[contact]-edge[contact])**2))))
        # Sparse, very dry hits tolerate less edge than a ringing backbeat.
        # Cap by both absolute level and shell balance, with sub-unity slopes.
        exposed = min(level+36., level-body-margin)
        cut = min(6.8+2.*max(0, 3-count), .85*exposed)*min(1., (9-count)/5.)
        if cut <= 0.:
            continue
        delta = edge*(1.-np.power(10., -cut/20.*taper))[:, None]
        delta[block == 0.] = 0.
        block -= delta


def _soften_wire(y, sr, t, length):
    """Ease a brittle strike without softening the body or moving its attack.

    A strong measured hand can be brightened by both the kit voicing and
    the extra shoulder. Compare the two sides on the final combined hit.
    """
    from scipy import signal
    if sr < 12000 or length < 48 or len(y) < length:
        return
    split = signal.butter(2, 2220., btype="highpass", fs=sr, output="sos")
    edge = signal.sosfilt(split, y)
    edge = signal.sosfilt(split, edge[::-1])[::-1]
    upper = float(np.mean(edge[:length]**2))
    body = float(np.mean((y[:length]-edge[:length])**2))
    if upper <= 2.*max(1.e-8, body):
        return
    cut = min(3.7, .87*(10.*np.log10(upper/max(1.e-8, body))-3.))
    gate = np.interp(t, (0., .001, .023, .083, .132), (0., 1., 1., .75, 0.))
    peak = float(np.max(np.abs(y)))
    y -= edge*(1.-np.power(10., -gate*cut/20.))
    np.clip(y, -peak, peak, out=y)


def play(x, sr, step, voice, velocity, rr, player, cache):
    """Keep the selected mic, varying the edge of its attack and release."""
    if x.ndim != 1 or sr < 8000 or len(x) < 48:
        return x
    bar, slot = divmod(round(step), 16)
    # Anchor this to beat order. A pickup or fill must not shift every
    # subsequent accent or give the pad preview a different sound.
    echo = slot == 12 or (slot == 8 and voice == "clap" and bar % 2)
    kind = "ghost" if velocity < 55 else "answer" if echo else "main"
    carry = (len(player) == 7 and velocity >= 88 and voice in ("snare", "clap")
             and (slot in (4, 12) or slot in player[6][1]))
    key = ("palm", id(x), sr, voice, rr, player, kind, carry)
    if key in cache:
        return cache[key]
    seed, fast, _, chest, wire, tail = player[:6]
    n = min(len(x), round(.23*sr))
    w = min(n, round(.04*sr))
    level = float(np.dot(x[:w], x[:w]))
    if level < 1.e-7:
        return x
    ghost = kind == "ghost"
    palm = voice == "clap"
    air = (wire+12.)/11.
    length = (tail+20.)/14.
    loose = kind == "answer"
    open_amount = length if loose else 0.
    t = np.arange(n, dtype=np.float32)/sr
    weight = .25 if ghost else .40 if palm or chest > 1.5 else .31
    y = x[:n].copy()
    if not fast or wire < -9 or chest < -2:
        y = _filter(y, sr, 425 if voice == "snare" else 870, "highpass")
    if ghost:
        y = _filter(y, sr, 2910., "lowpass")
    elif wire < -9 and voice == "snare":
        y = .68*y + .32*_filter(y, sr, 3070., "lowpass")
    # The tip is short even on a broad kit. The answering shoulder can
    # carry some of the high wire farther through beat four.
    damping = max(0., (7. if palm else 15.)+11.*(1.-length)-28.*open_amount)
    y *= np.exp(-np.maximum(0., t-.014)*damping)
    rng = np.random.default_rng((seed+rr*239+19353) % 2**32)
    noise = rng.standard_normal(n).astype(np.float32)
    edge = 1240.+air*960.+rng.uniform(-120, 120)
    focus = _filter(_filter(noise, sr, edge*.62, "highpass"),
                    sr, edge*1.37, "lowpass")
    noise = _filter(_filter(noise, sr, 1470., "highpass"),
                    sr, 2700.+air*5400., "lowpass")
    focus += noise*(.09 if ghost else .16+.39*air)
    cloud = np.minimum(1., t*1660.)*np.exp(-t*((39. if palm else 51.)-27.*open_amount))
    if palm or loose:
        dt = np.maximum(0., t-(.006+.0015*rr))
        decay = (29. if palm else 37.)-22.*open_amount
        cloud += .83*np.minimum(1., dt*1700.)*np.exp(-dt*decay)
    grain = focus*cloud
    if open_amount > .25 or palm:
        # A quieter palm follows the first contact, inside the same strike.
        dt = np.maximum(0., t-(.013+.001*rr))
        shoulder = np.minimum(1., dt*530.)*np.exp(-dt*(28.-19.*open_amount))
        grain += noise*shoulder*(.31+.43*open_amount)
    if (chest > 0 or wire < -9) and not ghost:
        hz = (940. if wire < -9 else 675. if palm else 245.+95.*air)+9.*(seed % 5)
        skin = np.sin(2*np.pi*(hz*t+.57*(1.-np.exp(-130.*t))))
        body = .86 if wire < -9 else .53 if palm else .78+.13*chest
        grain += body*skin*np.minimum(1., t*950.)*np.exp(-t*65.)
    ratio = (level/max(1.e-7, float(np.dot(grain[:w], grain[:w]))))**.5
    y *= 1.-weight
    y += grain*min(1.7, weight*ratio)
    fade = min(n, round(.018*sr))
    y[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)
    scale = (.87 if ghost else 1.)*(level/max(1.e-7, float(np.dot(y[:w], y[:w]))))**.5
    y *= min(2., scale, 1.01*float(np.max(abs(x[:n])))/max(1.e-7, float(np.max(abs(y)))))
    if carry:
        director_presence.shoulder(y, noise, t, length, player[6][0], w)
        if wire > -6. and chest < -3. and player[6][0] > 0.:
            _soften_wire(y, sr, t, w)
    out = np.zeros_like(x)
    out[:n] = y
    cache[key] = out
    return out
