"""Producer mix for generated beats: cleanup, per-part processing, transitions and a master chain.

Goal: a beat that sounds finished and leaves room for a rap vocal.
  drums   per-drum EQ (kick punch, snare crack, hats/shakers/crashes cleaned), short room on snares, bus glue + tape
  808     cleaned sub, harmonics so it reads on phones, steady level, click-free kick sidechain duck
  chords  rumble/mud cut, Mid/Side vocal pocket (1-4 kHz dip in center), width, plate reverb, gentle sidechain pump
  melody  Mid/Side vocal pocket, tempo-synced ping-pong delay, plate reverb
  fx      risers into hooks/arrivals, impacts on hook downbeats, filtered intro/bridge/outro sweeps
  master  phase-coherent mono bass < 120 Hz, tonal balance, glue, soft clip, Hook-weighted LUFS, -1.4 dBTP ceiling
"""
from __future__ import annotations

import functools
import numpy as np

from .. import analysis, dsp
from . import rap, texture, motion, interplay, guitar, balance, ambience, flow, continuity, production_mix, studio_depth, sends
from .drums import apply_swing, swing_for
from . import country_player, country_trap, echo_pocket


def _eq(x, sr, *bands):
    return dsp.eq_bands(x, sr, [dict(type=t, freq=f, gain=g, q=q, enabled=True) for t, f, g, q in bands])


def _st(x):
    x = np.asarray(x, np.float32)
    return np.stack([x, x], 1) if x.ndim == 1 else x


def _fit(a, n):
    a = _st(a)
    return a[:n] if len(a) >= n else np.pad(a, ((0, n - len(a)), (0, 0)))


def _pan(a, pan):
    l, r = dsp.pan_gains(pan)
    return a * np.array([l, r], np.float32)


def _ms_pocket_eq(a, sr, mid_bands, side_bands=()):
    """Apply deeper vocal-pocket carving on Mid while keeping the Side image wide and lush."""
    a = _st(a)
    mid = ((a[:, 0] + a[:, 1]) * 0.5)[:, None]
    side = ((a[:, 0] - a[:, 1]) * 0.5)[:, None]
    if mid_bands:
        mid = _eq(mid, sr, *mid_bands)
    if side_bands:
        side = _eq(side, sr, *side_bands)
    out = np.empty((len(a), 2), np.float32)
    np.add(mid, side, out=out[:, :1])
    np.subtract(mid, side, out=out[:, 1:])
    return out


# ---------------------------------------------------------------- parts
def drums_bus(d, sr, plan, hits=()):
    """d: {voice: stereo} -> processed drum bus."""
    if not d:
        return None
    n = max(len(a) for a in d.values())
    bus = np.zeros((n, 2), np.float32)
    room_send = np.zeros((n, 2), np.float32)
    modern = balance.active(plan)
    soft = continuity.active(plan) and "drums" not in plan.get("edited_parts", ())
    natural = plan["style"] == "country" and not country_trap.active(plan)
    acoustic = natural and country_player.phrasing(plan, "drums")
    train = acoustic and country_player.kit(plan) == "train"
    brushes = acoustic and not train
    wire = brushes and plan["sounds"]["drums"] == "kit:brushroom"
    from . import country_lines
    band = (natural and "drums" not in plan.get("edited_parts", ()) and country_lines.enabled(plan)
            and plan["sounds"]["drums"] in ("kit:brushroom", "kit:roadhouse", "kit:country")
            and studio_depth.active(plan))
    from . import song_lead
    support = production_mix.active(plan) and not natural
    focused = (support and song_lead.active(plan) and "drums" not in plan.get("edited_parts", ())
               and plan.get("style") in (*song_lead.RAP, *song_lead.SOUL))
    strokes = production_mix.kit_attacks(plan, hits, sr)
    mic = production_mix.kit_presence(plan)
    road = (band and plan["sounds"]["drums"] in ("kit:country", "kit:roadhouse")
            and country_player.band_performance(plan) == "highway")
    nashville_mix = natural and (plan.get("design") or {}).get("studio_mix") == 1 and not brushes and not train
    send = sends.route(plan, "drums")
    depth = room_ir = hand = None
    hand_room = 1.
    if plan.get("director"):
        from . import director_depth, director_hands
        hand = director_hands.player(plan)
        if hand and send.room == "auto":
            hand_room = director_hands.room(hand)
        tone = director_depth.kit(plan)
        if tone and len(tone) >= 5 and tone[4]:
            depth = tone[:5]
            if send.room == "auto" and tone[2] and tone[3]:
                room_ir = director_depth.room(sr, depth[-1])
    for v, a in d.items():
        a = _fit(a, n)
        # The built-in kits share one mono buffer between L and R. Run the
        # filters once and let pan / bus summation spread it back to stereo.
        if a.strides[1] == 0:
            a = a[:, :1]
        if v == "kick":
            a = dsp.highpass(a, sr, 30)
            if road:
                # The felt beater and the electric bass overlap around
                # 145 Hz. Keep the pick audible under the backbeat.
                a = _eq(a, sr, ("lowshelf", 70, -.75, .8), ("peak", 145, -2.65, 1.15),
                        ("peak", 345, -1.6, 1.22), ("peak", 3120, 2.65, .86))
            elif wire:
                # This shorter beater already has a quiet low end.
                a = _eq(a, sr, ("peak", 84, -1.6, 1.1))
            elif brushes:
                # The low string, upright and felt beater share the downbeat.
                # Keep the beater audible without adding a fourth bass note.
                a = _eq(a, sr, ("peak", 153, -2.8, 1.35), ("peak", 350, -2., 1.2))
            else:
                a = _eq(a, sr, ("lowshelf", 60, 2.0, 0.7), ("peak", 350, -3.0, 1.2), ("peak", 4000, 2.0, 1.0))
            a = dsp.transient_shaper(a, sr, attack_db=.65 if brushes else 1.35 if road else 1.25 if support else 3.0)
            if not depth:
                production_mix.kick_attack(plan, a, hits, sr)
            g = 1.0
        elif v in ("snare", "clap", "snap"):
            a = dsp.highpass(a, sr, 140)
            if train and v == "snare":
                if plan["sounds"]["drums"] == "kit:brushroom":
                    a = _eq(a, sr, ("peak", 340, -2.1, 1.1))
                else:
                    # A fast roll can turn these two shell resonances into
                    # a pitched drone. Follow the tuning of this particular kit.
                    tuning = plan["design"].get("kit_setup") or (0., 0.)
                    ratio = 2**(tuning[1]/12.)
                    a = _eq(a, sr, ("peak", 298*ratio, -5., 3.4), ("peak", 419*ratio, -5., 4.1))
            elif wire and v == "snare":
                a = _eq(a, sr, ("peak", 320, -1.7, 1.2))
                if band:
                    # Soften the close wire microphone, keeping the brush
                    # sweep after the initial contact with the head.
                    a = _eq(a, sr, ("highshelf", min(2300, sr*.27), -2.15, .75))
            elif brushes and v == "snare":
                # The forte brush take has a pitched shell ring near 420 Hz
                # before the plan's tuning. Keep the softer wire attack.
                tuning = plan["design"].get("kit_setup") or (0., 0.)
                ring = 419.*2**(tuning[1]/12.)
                a = _eq(a, sr, ("peak", ring, -4.7, 4.5), ("highshelf", min(3500, sr*.29), 1., .8))
            else:
                a = _eq(a, sr, ("peak", 220, 1.5, 1.0), ("peak", 5000, .25 if soft else 2.5, 0.9))
            if v == "snare" and v in strokes and plan["style"] == "trap":
                a = _eq(a, sr, ("peak", 220, -2., 1.1), ("highshelf", min(2700, sr*.31), 4.3, .73))
            elif v == "snare" and v in strokes and mic in ("velvet", "dry", "soft"):
                # Keep the shell and lift the wire above the hat. The close
                # mic is metered after this EQ, retaining its written accents.
                brightness = {"velvet": 3.6, "dry": 4.5, "soft": 5.6}[mic]
                a = _eq(a, sr, ("highshelf", min(1850, sr*.22), brightness, .72))
            room_send += a * (.5*hand_room)
            g = (.68 if wire else .82) if v == "snare" else .7
            if plan.get("rhythm"):
                g *= .77 if plan.get("direction") in ("night","story","haze") else .91
        elif v in ("hat", "openhat", "shaker"):
            a = dsp.highpass(a, sr, 480)
            if v=="hat" and rap.steady(plan):
                # Carry the clock on small speakers below the cymbal's top octave.
                a = _eq(a,sr,("peak",min(sr*.31,5400),5.,.95),("highshelf",min(sr*.43,9700),-3.,.8))
            elif v == "hat" and v in strokes and plan["style"] == "rnb":
                a = _eq(a, sr, ("peak", min(sr*.33, 5600), 2.6, .82))
            a = _eq(a, sr, ("highshelf", min(sr*.39, 8200), -1.8, .7) if soft
                    else ("highshelf", 10000, 1.5, 0.7))
            a = dsp.lowpass(a, sr, min(17000, sr * 0.47))
            a = _pan(a, -0.20 if v == "shaker" else 0.18)
            g = 0.36 if v == "shaker" else (0.42 if v == "hat" else 0.38)
            if (plan.get("rap") or {}).get("lane")=="bay" and v!="shaker":
                g *= .65
        elif v == "crash":
            a = dsp.highpass(a, sr, 380)
            a = dsp.stereo_width(_pan(a, -0.22), 1.3)
            room_send += a * 0.65
            g = 0.34
        elif v == "accents":
            a = dsp.highpass(a, sr, 69)
            room_send += a * .34
            g = .9
        elif v == "logdrum":
            a = dsp.highpass(a, sr, 42)
            a = _eq(a, sr, ("peak", 110, 2.5, 1.1), ("peak", 900, 1.5, 1.0))
            g = 0.68
        elif v == "rim":
            a = dsp.highpass(a, sr, 300)
            if soft:
                a = _eq(a, sr, ("peak", min(sr*.36, 3600), -2., .95))
                room_send += a * (.22*hand_room)
            a = _pan(a, -0.25)
            g = 0.5
        else:                                          # perc / cowbell
            a = dsp.highpass(a, sr, 250)
            a = _pan(a, -0.3)
            if not modern and send.echo:
                a = dsp.delay(a, sr, bpm=plan["bpm"], division="1/8", feedback=0.2, mix=0.12)
            g = 0.45
        if texture.active(plan):
            g *= {"hat":1.59,"openhat":.84,"clap":1.05,"crash":.45,
                  "accents":.59,"perc":.72,"snare":.89,"rim":1.04}.get(v,1.)
        if rap.steady(plan):
            g *= {"hat":1.66,"clap":.61,"openhat":.79,"crash":.76}.get(v,1.)
        if modern:
            # A saturated kick can sustain almost as loudly as its attack.
            # Keep headroom before the bus compressor and leave hats behind it.
            if v == "kick" and not natural:
                g *= .72
            if v in ("clap", "snare", "rim", "snap") and not natural:
                g *= .81
            if v in ("hat", "shaker", "openhat", "crash", "accents"):
                g *= .72 if plan["density"] == "open" else .87
                if v == "hat" and rap.steady(plan):
                    g *= .76
        if natural and (plan.get("guitar") or {}).get("version") in (2,3):
            g *= {"kick":.74,"crash":.68,"accents":.78}.get(v,1.)
        if natural and (plan.get("playing") or {}).get("country"):
            g *= {"kick":.78,"rim":.68,"snare":.92,"hat":.84,"crash":.78}.get(v,1.)
            if v == "hat" and mic == "highway":
                # Carry the eighths through the doubled strumming.
                g *= 1.24 if band else 1.58
            elif brushes and v in ("hat", "openhat"):
                g *= 1.43
            if v in ("kick","snare","hat","rim","accents"):
                room_send += a*.19
        if support:
            # A hard, wide clap shouldn't take the front of the mix from
            # the singer. Keep a little room tone behind the quieter strike.
            if v in ("snare", "clap", "snap", "rim"):
                g *= .8 if v != "rim" else .86
            elif v in ("crash", "accents", "openhat"):
                g *= .78
        if v in strokes:
            g = production_mix.strike_gain(plan, v, a, sr, strokes[v], g)
        if train and v == "snare":
            g *= .58 if plan["sounds"]["drums"] == "kit:brushroom" else .84
        if wire and production_mix.active(plan) and song_lead.active(plan):
            # The brush kit already has the shell and wire on one mic.
            # Put its broad accent behind the fiddle and acoustic pick.
            if v == "snare":
                g *= .76
            elif v == "hat":
                g *= 1.1
        if band:
            if wire and v == "snare":
                g *= .83
            elif v == "rim":
                g *= .78
            elif v == "perc" and plan["playing"]["country"] == "radio":
                # The tambourine shares the snare attack. Keep its
                # high-frequency jingle behind the lead and steel strings.
                g *= .62
        if focused:
            # Metering a 40 ms attack misses the length of a clap and
            # the accumulated weight of tightly spaced hats. Preserve
            # the stick velocities, fills and a strong centre kick.
            if v in ("clap", "snare", "snap"):
                g *= .79 if v == "clap" else .84
                if v == "snare" and plan["sounds"]["drums"] == "kit:crossstick":
                    g *= .79
            elif v in ("hat", "openhat"):
                g *= .77 if soft or plan["design"].get("lean") else .84
                if (v == "hat" and plan["design"].get("phrase_dynamics") == 1
                        and plan["style"] == "melodic_trap" and plan["sounds"]["drums"] == "kit:melodic_trap"):
                    # This kit's short closed hat cuts through a held guitar
                    # even after matching the attack level. Keep open lifts.
                    g *= .84
            elif v == "rim":
                g *= .86
        if natural and plan["sounds"]["drums"] == "kit:livesticks":
            # Match the close mics to the quieter overheads. Save a little
            # of the room for the two backbeats, leaving the kick dry.
            g *= {"hat": 1.43, "kick": 1.16, "snare": .86, "rim": .71, "openhat": 1.14}.get(v, 1.)
            if send.room == "auto" and v in ("snare", "rim"):
                room_send += a*.42
        if nashville_mix:
            # Real Nashville studio kit presence: punchy kick, cracking snare
            # in a short studio room, and clear steady 8th-note hi-hats.
            if v == "kick":
                a = _eq(a, sr, ("lowshelf", 68, 2.0, .75), ("peak", 285, -2.4, 1.15), ("peak", 2900, 2.2, .95))
                g *= 1.48
            elif v in ("snare", "rim"):
                if v == "snare":
                    a = _eq(a, sr, ("peak", 205, 1.9, 1.0), ("peak", 4600, 2.4, .85))
                g *= 1.78 if v == "snare" else 1.35
                if send.room == "auto":
                    room_send += a * .48
            elif v in ("hat", "openhat", "ride"):
                a = _eq(a, sr, ("highshelf", min(8500, sr * .38), 1.3, .7))
                g *= 1.75 if v == "hat" else 1.45
        if road:
            g *= {"kick": .815, "rim": .92, "hat": .91, "openhat": .91}.get(v, 1.)
            if send.room == "auto" and v in ("snare", "rim"):
                room_send += a*.58
        if depth:
            g = director_depth.direct(depth, v, g, a, send, room_send, hand_room=hand_room)
        if hand and v in ("clap", "rim", "snare", "snap"):
            g *= director_hands.gain(hand, v)
        bus += a * g
        del a
    if send.level:
        decay = {"close": .47, "hall": 1.25}.get(send.room, .95 if nashville_mix else .8)
        predelay = 14 if (nashville_mix and send.room == "auto") else 8
        high_cut = 6800 if (nashville_mix and send.room == "auto") else 8000
        return_level = .42 if road and send.room == "auto" else (.34 if nashville_mix and send.room == "auto" else .25)
        bus += dsp.reverb(room_send, sr, decay_s=decay, predelay_ms=predelay, size=0.45 if nashville_mix else 0.4,
                          mix=1.0, wet_only=True, low_cut=260 if nashville_mix else 300, high_cut=high_cut,
                          partitioned=studio_depth.active(plan), ir=room_ir) * (return_level*send.level)
    del room_send
    if modern and not natural:
        bus *= .68
    bus = dsp.compressor(bus, sr, threshold_db=-14, ratio=2.5, attack_ms=25, release_ms=120, auto_makeup=not modern)
    bus = dsp.saturation(bus, sr, drive_db=4.0, mode="tape", mix=0.25)
    return dsp.soft_clipper(bus, sr, drive_db=1.5, ceiling_db=-1.0)


def bass_bus(a, sr, plan, kick_times_s):
    if a.ndim == 2 and a.shape[1] == 2 and np.array_equal(a[:,0],a[:,1]):
        a = a[:, :1]
    a = dsp.highpass(_st(a), sr, 30, order=4)
    drive_amt = plan.get("bass_drive")
    is_808 = plan["sounds"].get("bass", "").endswith("808")
    recorded = plan["sounds"].get("bass", "").startswith("live:")
    if not recorded and (is_808 or plan.get("distort808") or (drive_amt and drive_amt > 0.2)):
        if drive_amt is not None:
            drv_db = 2.0 + 12.0 * float(np.clip(drive_amt, 0.0, 1.0))
        else:
            drv_db = 9.0 if plan.get("distort808") else 6.0
        a = dsp.saturation(a, sr, drive_db=drv_db, mode="tube", mix=0.38)
    elif recorded and (plan.get("design") or {}).get("studio_mix") == 1:
        # Warm fundamental weight + crisp finger/pick articulation for recorded bass.
        a = _eq(a, sr, ("peak", 85, 1.5, .9), ("peak", 820, 1.4, 1.1))
    a = dsp.compressor(a, sr, threshold_db=-18, ratio=3.0, attack_ms=15, release_ms=150, auto_makeup=True)
    a = dsp.lowpass(a, sr, min(6000, sr * 0.46))
    m = a if a.shape[1] == 1 else a.mean(axis=1, keepdims=True)
    duck_depth = 0.70 if is_808 else (0.25 if recorded else 0.42)
    duck_rel = float(np.clip(18 / plan["bpm"], .11, .20))
    if plan.get("rhythm"):
        # Let the transient through, then recover in time for the next
        # syncopation. A real finger attack should still be audible.
        duck_depth = .53 if is_808 else (.16 if recorded else .33)
        duck_rel = float(np.clip(13.5 / plan["bpm"], .075, .16))
    profile = studio_depth.sub_profile(plan)
    hold = 0.
    if profile:
        # Let the recorded kick's first two cycles finish before the sub
        # returns. A longer release alone softens the next bass pickup too.
        hold = .033 if profile == "push" else .027
        duck_depth = .70 if profile == "push" else .68
    if profile and plan.get("director"):
        from . import director_depth, sub_bass
        if director_depth.stage(plan, "bass") and sub_bass.harmonics(plan):
            hold, duck_depth = .055, .79
            duck_rel = max(duck_rel, .146)
    mono = m * _duck(kick_times_s, len(a), sr, depth=duck_depth, release=duck_rel,
                     attack_ms=3.5, hold=hold)
    return np.broadcast_to(mono, (len(a), 2))


def music_bus(a, sr, plan, kind, duck, *, score=None):
    a = _st(a)
    from . import song_lead
    studio = studio_depth.active(plan)
    automatic = studio and kind not in plan.get("edited_parts", ())
    focused = (song_lead.active(plan) and production_mix.active(plan)
               and kind not in plan.get("edited_parts", ()))
    send = sends.route(plan, kind)
    band = (plan.get("playing") or {}).get("country")
    natural = bool(band)
    ir = None
    if plan.get("director"):
        from . import director_color
        a, ir = director_color.mix(a, plan, kind, sr, send)
    if (natural and band != "trap" and automatic and focused and send.room == "auto"
            and plan["sounds"].get(kind, "").startswith("live:")
            and plan["sounds"][kind] != "live:voxair"):
        from . import country_lines
        if country_lines.enabled(plan):
            ir = studio_depth.tracking_room(sr, band == "brushes")
    road = (ir is not None and band == "highway" and guitar.active(plan, kind)
            and country_player.band_performance(plan) == "highway")
    room = functools.partial(send.reverb, plan=plan, partitioned=studio, ir=ir)
    lead_clock = None
    if (kind == "melody" and send.echo and echo_pocket.enabled(plan)
            and score is not None and "melody" in score):
        lead_clock = echo_pocket.LeadClock(plan, sr, score)
    if not country_trap.active(plan):
        a = texture.print_part(a,sr,plan,kind,lead_clock=lead_clock)
    a = motion.process(a,sr,plan,kind,score=score)
    recorded = plan["sounds"].get(kind, "").startswith("live:")
    tone = production_mix.tone(plan, kind)
    if automatic and natural and plan["sounds"].get(kind) == "live:harmonica":
        # The high draw reeds have a second, much louder cluster around
        # 4–5 kHz. Tame it before saturation and before feeding the room.
        shelf, reed = (-7.5, -4.4) if tone == "reed" else (-6.3, -3.)
        a = _eq(a, sr, ("highshelf", min(3240, sr*.32), shelf, .75),
                ("peak", min(4360, sr*.39), reed, 1.4))
    pocket = plan.get("vocal_pocket", True)
    if kind == "chords":
        studio_mix_on = (plan.get("design") or {}).get("studio_mix") == 1
        is_anthem = (plan.get("rap") or {}).get("color") == "anthem"
        is_pop = plan.get("style") == "pop"
        is_melodic_trap = plan.get("style") == "melodic_trap"
        a = dsp.highpass(a, sr, (110 if studio_mix_on else 96) if natural else 142, order=4)
        double_tracked = False
        if (studio_mix_on and plan["sounds"].get("chords") in ("live:steelgtr", "live:guitar", "live:nylon", "live:clean", "live:bridgegtr")
                and (natural or is_anthem or is_pop)):
            # Real Nashville / studio double-tracked stereo guitar bed:
            # Clear acoustic boxiness, then split into warm Left and micro-delayed (+13 ms)
            # subtly brighter Right takes so the center stays wide open for bass, snare, and lead!
            a = _eq(a, sr, ("peak", 275, -3.0, 1.1), ("peak", 1900, -1.1, 1.0),
                    ("highshelf", min(7200, sr * .36), 1.6, .7))
            a = a * (0.62 if natural else 0.84)
            mono_g = a.mean(axis=1, keepdims=True)
            shift = max(1, round(sr * 0.013))
            right_g = np.zeros_like(mono_g)
            if shift < len(mono_g):
                right_g[shift:] = mono_g[:-shift]
            right_g = _eq(right_g, sr, ("peak", 295, 0.5, 1.0), ("highshelf", min(6500, sr * .35), 1.2, 0.7))
            a = _pan(np.broadcast_to(mono_g, (len(a), 2)), -0.54) * 0.68 + _pan(np.broadcast_to(right_g, (len(a), 2)), 0.54) * 0.68
            double_tracked = True
        elif (studio_mix_on and (is_melodic_trap or is_pop or is_anthem)
              and plan["sounds"].get("chords") in ("live:felt", "live:grand", "live:piano", "live:c5grand", "live:stage73", "live:cp80")):
            # Studio piano/Rhodes sheen: clear low-mid mud and add silky air.
            a = _eq(a, sr, ("peak", 280, -2.0, 1.1), ("highshelf", min(8500, sr * .38), 1.4, 0.7))
        if pocket:
            a = _ms_pocket_eq(
                a, sr,
                mid_bands=[("peak", 330, -3.0, 1.0), ("peak", 2800, -3.5, 0.85), ("highshelf", 9000, 0.5, 0.7)],
                side_bands=[("peak", 330, -1.2, 1.0), ("peak", 2800, -0.8, 0.9), ("highshelf", 9000, 1.8, 0.7)],
            )
        else:
            a = _eq(a, sr, ("peak", 350, -2.5, 1.0), ("highshelf", 9000, 1.0, 0.7))
        if not send.dry and any(k in plan["sounds"].get("chords", "") for k in ("pad", "choir", "rage", ":89", ":94", ":99", ":90")):
            a = dsp.chorus(a, sr, mix=0.2)
        if not double_tracked:
            a = dsp.stereo_width(a, 1.35)
        a = room(a, sr, decay_s=1.25 if double_tracked else (1.55 if recorded else 2.2), predelay_ms=18 if double_tracked else 20,
                 mix=.16 if double_tracked else (.22 if road or not recorded else .14))
        if natural and not double_tracked:
            a = _pan(a,-.18)
        depth = .32 if production_mix.active(plan) else .6
        a = a * (1 - depth * (1 - duck))
    elif plan["sounds"].get(kind)=="live:voxair":
        # Preserve the low vowel fundamental. A centered dry singer feeds
        # darker stereo repeats and a longer space behind the phrase.
        a = dsp.highpass(a,sr,135,order=2)
        a = _eq(a,sr,("peak",610,-1.7,1.),("highshelf",3700,1.4,.7))
        feel = flow.mode(plan) if plan.get("vocal_hook") and "counter" not in plan.get("edited_parts", ()) else None
        depth, decay, delay, wet = {
            "float": (1.32, 3.8, 52, .36),
            "push": (.77, 1.8, 25, .21),
            "swing": (.54, 2.1, 19, .24),
            "late": (1.48, 4.3, 68, .42),
        }.get(feel, (1.1, 3.1, 37, .29))
        from . import vocal_takes
        if vocal_takes.active(plan):
            # Keep the actual voice close and the filtered returns behind it.
            wet *= .83
            depth *= .85
        if natural and studio_depth.active(plan) and kind not in plan.get("edited_parts", ()):
            # Give the singer the band's room. A long, tempo-synced repeat
            # here can sound like a second syllable over the fiddle answer.
            soft = (plan.get("playing") or {}).get("country") == "brushes"
            decay, delay, wet = (1.95, 38, .18) if soft else (1.45, 24, .15)
            if send.level:
                a = studio_depth.acoustic_room(a, sr)
        elif send.echo:
            a = motion._dusk(a,sr,15*sr/plan["bpm"],{"phase":1,"depth":depth})
        a = room(a,sr,decay_s=decay,predelay_ms=delay,mix=wet)
        a = dsp.stereo_width(a,1.36)
        a *= (1-.25*(1-duck))
    elif kind == "counter":
        # A short answer has the lead's space to itself. Keep the body of
        # the instrument and let its echoes fade before the next call.
        replying = interplay.reply_part(plan) == kind and not guitar.active(plan, kind)
        cutoff = 145 if plan["sounds"].get(kind) == "live:cello" else 230
        a = dsp.highpass(a, sr, cutoff if replying or natural else 420, order=4)
        if pocket:
            a = _ms_pocket_eq(
                a, sr,
                mid_bands=[("peak", 2600, -3.8, 0.9), ("highshelf", 8000, 1.0, 0.7)],
                side_bands=[("peak", 2600, -1.0, 0.9), ("highshelf", 8000, 2.0, 0.7)],
            )
        else:
            a = _eq(a, sr, ("peak", 2600, -1.0, 0.9), ("highshelf", 8000, 1.5, 0.7))
        tele_slap = (natural and (plan.get("design") or {}).get("studio_mix") == 1
                     and (plan.get("design") or {}).get("nashville_strum") == 1
                     and plan["sounds"].get("counter") in ("live:twang", "live:clean", "live:bridgegtr"))
        steel_counter = (natural and (plan.get("design") or {}).get("studio_mix") == 1
                         and (plan.get("design") or {}).get("nashville_strum") == 1
                         and plan["sounds"].get("counter") == "live:pedalsteel")
        if tele_slap:
            # Brent Mason Telecaster presence + authentic 90s Nashville 1/16 stereo slapback echo!
            a = _eq(a, sr, ("peak", 450, 1.4, 1.0), ("peak", 2900, 1.8, 1.1),
                    ("highshelf", min(6500, sr * .35), -1.2, 0.7))
            a = send.delay(a, sr, bpm=plan["bpm"], division="1/16", feedback=0.14, mix=0.18, ping_pong=True)
        elif steel_counter:
            # Warm Fender Twin / Peavey Nashville amp tone + subtle chorus for country pedal-steel replies!
            a = _eq(a, sr, ("peak", 420, 1.5, .9), ("peak", 2600, 0.6, 1.1),
                    ("highshelf", min(6800, sr * .36), -1.6, .7))
            if not send.dry:
                a = dsp.chorus(a, sr, mix=0.14)
        elif not natural:
            a = send.delay(a, sr, bpm=plan["bpm"], division="1/4", feedback=.15 if replying else .3,
                           mix=.09 if replying else .2, ping_pong=True)
        a = room(a, sr, decay_s=2.2 if steel_counter else (1.45 if tele_slap else (1.35 if replying else 2.)),
                 predelay_ms=26 if steel_counter else (22 if tele_slap else 25),
                 mix=.30 if steel_counter else (.22 if tele_slap else (.17 if replying else .26)))
        a = dsp.stereo_width(a, 1.35 if tele_slap else 1.45)
        modern_pan = ((plan.get("design") or {}).get("studio_mix") == 1
                      and ((plan.get("rap") or {}).get("color") == "anthem"
                           or plan.get("style") in ("pop", "melodic_trap")))
        a = _pan(a, .30 if tele_slap else (.24 if modern_pan else (.21 if natural else -0.15)))
        a = a * (1 - 0.25 * (1 - duck))
    else:
        a = dsp.highpass(a, sr, 113 if natural else 185, order=4)
        if pocket:
            a = _ms_pocket_eq(
                a, sr,
                mid_bands=[("peak", 480, -1.8, 1.0), ("peak", 2900, -2.6, 0.9)],
                side_bands=[("peak", 480, -0.8, 1.0), ("highshelf", 9500, 1.2, 0.7)],
            )
        else:
            a = _eq(a, sr, ("peak", 500, -1.5, 1.0))
        if tone in ("soft", "pluck"):
            # Give the upper notes definition below the vocal pocket.
            # Keep the dark top octave and the level of the direct attack.
            lift = 2.35 if tone == "soft" else 1.35
            a = _eq(a, sr, ("peak", 390, -.24*lift, .88), ("peak", 1370, lift, 1.02))
        a = dsp.saturation(a, sr, drive_db=2.0, mode="tape", mix=0.2)
        if plan["sounds"].get("melody") in ("synth:bell", "synth:arp", "synth:cowbell"):
            a = _eq(a, sr, ("highshelf", 3400, -4., .72))
        if natural:
            a = _eq(a,sr,("peak",2600,-1.8,1.1))
            if (plan.get("design") or {}).get("studio_mix") == 1 and plan["sounds"].get("melody") == "live:pedalsteel":
                # Warm Fender Twin / Peavey Nashville amp curve + subtle chorus shimmer
                a = _eq(a, sr, ("peak", 420, 1.6, .9), ("peak", 2600, 1.4, 1.1),
                        ("highshelf", min(7000, sr * .36), -1.0, .7))
                if not send.dry:
                    a = dsp.chorus(a, sr, mix=0.14)
        else:
            # Keep the continuous delay's pitch stable. Let the scored throws
            # carry the groove and clear this quieter bed at the next pick.
            direct = a
            level = .075 if recorded else .13
            a = send.delay(direct, sr, bpm=plan["bpm"], division="1/8D", feedback=0.28,
                           mix=level*.7 if lead_clock is not None else level, ping_pong=True)
            if lead_clock is not None:
                lead_clock.protect(a, direct=direct)
            del direct
        if (natural and (plan.get("design") or {}).get("studio_mix") == 1
                and plan["sounds"].get("melody") == "live:pedalsteel" and send.room == "auto"):
            a = _pan(a, -0.22)
            a = room(a, sr, decay_s=2.35, predelay_ms=26, mix=.32)
        elif ((plan.get("rap") or {}).get("color") == "anthem"
                and (plan.get("design") or {}).get("studio_mix") == 1 and send.room == "auto"):
            if plan["sounds"].get("melody") in ("live:clean", "live:bridgegtr", "live:steelgtr", "live:nylon"):
                a = _eq(a, sr, ("peak", 3200, 1.5, 1.0), ("highshelf", min(8500, sr * .38), 1.2, 0.7))
                if not send.dry:
                    a = dsp.chorus(a, sr, mix=0.14)
            a = _pan(a, -0.12)
            a = room(a, sr, decay_s=2.35, predelay_ms=28, mix=.27)
        elif focused and automatic and recorded and send.room == "auto":
            # A longer, quieter space behind held notes. Do not double
            # echoes or turn up an explicitly selected room.
            dark = plan.get("mood") in ("dark", "emotional", "sad", "mysterious", "romantic")
            beats = 4.6 if dark else 3.3
            decay = max(1.45, min(2.55, beats*60/plan["bpm"]))
            a = room(a, sr, decay_s=round(decay, 2), predelay_ms=34, mix=.26 if dark else .195)
        else:
            a = room(a, sr, decay_s=1.6, predelay_ms=30, mix=.30 if road else .16)
        a = dsp.stereo_width(a, 1.2)
        a = a * (1 - 0.3 * (1 - duck))
    if plan.get("direction"):
        a = _section_color(a, sr, plan, kind)
    if plan.get("lofi"):
        a = dsp.lowpass(a, sr, min(6500, sr * 0.45))
        if not send.dry:
            a = dsp.chorus(a, sr, rate_hz=0.3, depth_ms=1.5, delay_ms=8, mix=0.25)   # tape wow
    if automatic or focused:
        studio_depth.focus(a, kind)
    if plan.get("rap"):
        from . import rap
        from .engine import sections
        cut = rap.phrase_cut(plan,sections(plan))
        if cut:
            _cut_backing(a,sr,plan["bpm"],cut)
    return a


def lift_replies(audio, sr, plan, part, notes, sections):
    """Bring quiet answers forward as a group, before the user's volume fader.

    Measure the actual attacks instead of the gaps between them. One capped
    gain for every hook preserves dynamics and leaves instrumental solos alone.
    """
    step = sr*15 / plan["bpm"]
    swing = swing_for(plan)
    solos = getattr(notes, "solos", ())
    levels, spans = [], []
    end = 0
    for role, bars, _, parts in sections:
        start, end = end, end+16*bars
        if role not in ("Loop", "Loop A", "Loop B", "Hook") or not {"melody", "counter"} <= parts:
            continue
        if any(start <= 16*b < end for b in solos):
            continue
        count = len(levels)
        for t, d, *_ in notes:
            if not start <= t < end:
                continue
            i = round(apply_swing(t, swing)*step)
            attack = audio[i:i+round(min(.26*sr, d*step+.04*sr))]
            if len(attack):
                levels.append(float(np.sqrt(np.mean(attack**2))))
        if len(levels) > count:
            spans.append((round(start*step), round(end*step)))
    if not levels:
        return
    target, cap = (.037, 2.2) if part == "counter" else (.045, 1.45)
    if plan.get("take") == "Space":
        cap = 1.16
    gain = min(cap, target/max(1.e-6, float(np.median(levels))))
    if gain <= 1.:
        return
    for i, j in spans:
        line = audio[i:j]
        fade = min(round(.018*sr), len(line)//2)
        if fade:
            ramp = np.linspace(1., gain, fade, dtype=np.float32)[:, None]
            line[:fade] *= ramp
            line[fade:-fade] *= gain
            line[-fade:] *= ramp[::-1]


def _cut_backing(a,sr,bpm,cut):
    """Close the returns too, so the next pickup starts in clear space."""
    left,right = (round(s*sr*15/bpm) for s in cut)
    if right>len(a):
        return
    n=min(round(.008*sr),(right-left)//2)
    if n:
        fade=np.linspace(0,1,n,dtype=np.float32)[:,None]
        a[left:left+n]*=fade[::-1]
        a[left+n:right-n]=0
        a[right-n:right]*=fade


def _section_color(a, sr, plan, part):
    """Automate the backing arrangement. Keep every effect on its own stem."""
    from .engine import sections
    route = plan["direction"]
    send = sends.route(plan, part)
    step = sr*15/plan["bpm"]
    form = sections(plan)
    first_section = plan.get("_audition", {}).get("section", 0)
    two_part_loop = (plan.get("design") or {}).get("loop_edges") == 1
    bar = 0
    for local,(name,bars,_,parts) in enumerate(form):
        i = first_section + local
        hook = name in ("Hook", "Loop") or two_part_loop and name in ("Loop A", "Loop B")
        lo,hi = round(bar*16*step),min(len(a),round((bar+bars)*16*step))
        bar += bars
        if hi<=lo:
            continue
        segment = a[lo:hi]
        cutoff = None
        if route=="night" and part in ("chords","counter"):
            cutoff = 1450 if name in ("Verse","Bridge","Intro") else 4700
            if plan["sounds"].get(part)=="live:voxair":
                cutoff = max(cutoff,3300)
        elif route=="night" and part=="melody":
            cutoff = 3400 if hook else 2200
        elif route=="haze" and part in ("melody","counter"):
            cutoff = 4800
        elif route=="switch" and part=="melody" and (name == "Intro" or hook):
            cutoff = 3200 if i<4 else 7400
        elif route=="story" and name=="Verse" and part=="chords":
            cutoff = 3800 if i<3 else 6700
        elif route in ("haze","switch") and part=="chords":
            cutoff = 1900 if name in ("Bridge","Intro") else 5500
        if cutoff:
            wet = dsp.lowpass(segment,sr,min(cutoff,sr*.41))
            fade = min(hi-lo,round(step*1.9))
            ramp = np.linspace(0.,1.,fade,dtype=np.float32)[:,None]
            wet[:fade] += (segment[:fade]-wet[:fade])*(1-ramp)
            wet[-fade:] += (segment[-fade:]-wet[-fade:])*ramp
            segment[:] = wet
        # The new performance already has a chord pickup and timed answers.
        # A second fixed tap could play under the singer or across a dropout.
        if part == "melody" and studio_depth.active(plan):
            # A keys-free switch can still use the incoming lead as its
            # pickup. Never double a keyboard swell or fill a written rest.
            if (route != "switch" or name != "Hook" or "chords" in parts
                    or not lo or form[local-1][0] != "Intro"
                    or "melody" in plan.get("edited_parts", ())):
                continue
        if send.reverse and route in ("haze","switch") and part=="melody" and lo>0 and name=="Hook":
            # Reverse the tail of this performance into its own downbeat.
            # A short fade on both ends prevents a click at the join.
            n = min(lo,hi-lo,round(6*step))
            swell = dsp.highpass(segment[:n][::-1,::-1].copy(),sr,470)
            # float32 pi rounds up and can give sin(pi) a negative tail.
            shape = np.hanning(n).astype(np.float32)**.8
            a[lo-n:lo] += swell*(.38*shape[:,None])
        if send.echo and route in ("night","haze","coast") and part=="melody" and name in ("Hook","Loop","Loop B"):
            # A filtered stereo answer only in the gap at the end of each
            # four-bar phrase, never a delay on every single lead note.
            for end in range(4,bars+1,4):
                b = lo+round(end*16*step)
                start = b-round(step*8)
                n = min(round(3*step), (hi-start)//2)
                if n>0:
                    tap = dsp.lowpass(a[start:start+n,::-1].copy(),sr,min(3500,sr*.42))
                    tap *= np.hanning(n).astype(np.float32)[:,None]
                    a[start+n:start+2*n] += tap*.32
    return a


def _duck(times_s, n, sr, depth=0.35, release=0.18, attack_ms=3.5, hold=0.):
    """Click-free sidechain ducking envelope with a smooth half-cosine attack ramp."""
    g = np.ones(n, np.float32)
    att = max(4, int(attack_ms * 0.001 * sr))
    rel = max(1, int(release * sr))
    att_curve = (1.0 - depth * (0.5 - 0.5 * np.cos(np.linspace(0.0, np.pi, att)))).astype(np.float32)
    rel_curve = (1.0 - depth * np.exp(-np.linspace(0.0, 5.0, rel))).astype(np.float32)
    flat = np.full(max(0, round(hold*sr)), 1.-depth, np.float32)
    full_env = np.concatenate([att_curve, flat, rel_curve])
    lead = att // 2
    for t in times_s:
        i0 = int(t * sr) - lead
        s0 = max(0, i0)
        e_off = s0 - i0
        j = min(n, i0 + len(full_env))
        if j > s0:
            seg_len = j - s0
            g[s0:j] = np.minimum(g[s0:j], full_env[e_off:e_off + seg_len])
    return g[:, None]


# ---------------------------------------------------------------- transitions
@functools.lru_cache(maxsize=24)
def _cached_riser(sr: int, n: int, seed: int, room=True):
    rng = np.random.default_rng(seed)
    x = rng.standard_normal(n).astype(np.float32) * 0.5
    x = np.asarray(dsp.filter_sweep(_st(x), sr, kind="highpass", f_start=200.0, f_end=min(7000.0, sr * 0.45), q=1.2))
    env = (np.linspace(0, 1, n) ** 2.2)[:, None]
    out = x * env
    if room:
        out = dsp.reverb(out, sr, decay_s=1.5, mix=0.35).astype(np.float32)
    out.setflags(write=False)
    return out


def riser(sr, length_s, seed=0):
    n = max(16, int(length_s * sr))
    return _cached_riser(int(sr), n, int(seed)).copy()


@functools.lru_cache(maxsize=24)
def _cached_impact(sr: int, seed: int, room=True):
    n = int(2.0 * sr)
    t = np.arange(n) / sr
    boom = np.sin(2 * np.pi * (45 + 60 * np.exp(-t * 18)) * t) * np.exp(-t * 2.2)
    rng = np.random.default_rng(seed + 1)
    crash = dsp.highpass(rng.standard_normal(n).astype(np.float32), sr, min(3500, sr * 0.42))[:, 0] * np.exp(-t * 2.5) * 0.35
    x = _st((0.8 * boom + crash).astype(np.float32))
    out = dsp.reverb(x, sr, decay_s=2.5, mix=0.3).astype(np.float32) if room else x
    out.setflags(write=False)
    return out


def impact(sr, seed=0):
    return _cached_impact(int(sr), int(seed)).copy()


def transition_track(plan, sections, sps, n, sr):
    """Create the same transition stem for live previews, exports and offline mixes."""
    fx = _transitions(plan, sections, sps, n, sr)
    if (plan.get("ambience") or {}).get("scene", "off") != "off":
        if fx is None:
            fx = np.zeros((n, 2), np.float32)
        fx = ambience.add(fx, plan, sections, sps, sr)
    if fx is not None and any((plan.get("design") or {}).get(k) for k in ("section_parts", "player_edits")):
        from . import arrangement
        studio_depth.close_tails(fx, sr, arrangement.section_rests(plan, sections, "fx"), sps*sr)
    return fx


def _transitions(plan, sections, sps, n, sr):
    if plan.get("style") == "country" or ("drums" in (plan.get("design") or {}).get("omit_parts", ())
                                          and not any("drums" in parts for _, _, _, parts in sections)):
        return None
    from . import session
    cfg = sends.controls(plan)
    if set(sends.PARTS) <= set(cfg.get("dry", ())):
        return None
    # Preserve the transition stem on projects saved before vinyl became
    # an optional ambience scene. New lo-fi beats have no built-in hiss.
    lofi = (bool(plan.get("lofi")) and plan.get("palette") != "acoustic"
            and not (plan.get("ambience") or {}).get("surface_control"))
    if plan.get("length", "loop") == "loop" and not lofi and not plan.get("custom_sections"):
        return None
    kit = plan["sounds"]["drums"].partition(":")[2]
    if kit not in session.KITS or not session.installed():
        kit = None
    from . import director_handoff
    reverse = cfg.get("reverse", True) and not director_handoff.active(plan, sections)
    if not reverse and not lofi:
        return None
    fx = fx_track(sections, sps, n, sr, plan.get("arrangement_seed",plan["seed"]) if plan.get("rhythm")
                  else plan["seed"], lofi=lofi, recorded_kit=kit, groove=plan.get("rhythm"),
                  restrained=balance.active(plan), room=cfg.get("room") != "off", reverse=reverse,
                  rests=studio_depth.hook_rests(plan, sections) if studio_depth.active(plan) else (),
                  arrivals=studio_depth.arrivals(plan, sections))
    if texture.active(plan):
        fx *= .45
    return fx


def fx_track(sections, sps, n, sr, seed, lofi=False, recorded_kit=None, groove=None, restrained=False,
             *, rests=(), room=True, reverse=True, arrivals=None):
    """Risers & impacts into hooks and major section arrivals (+ optional lo-fi vinyl texture)."""
    out = np.zeros((n, 2), np.float32)
    bar = 0
    counts, hits = {}, {}
    pickups = {end: stop for stop, end, _ in rests}
    for i, (name, bars, energy, _parts) in enumerate(sections):
        if not reverse or (restrained and ("drums" not in _parts or not sections[i-1][3])):
            bar += bars
            continue
        if i > 0 and (name in ("Hook", "Loop B") or (sections[i - 1][0] == "Intro" and energy >= 0.7)):
            boundary = bar * 16
            # Swell into the stop instead of putting the loud end of the
            # riser over the rest. Never borrow a prior muted section.
            start = int(pickups.get(boundary, boundary) * sps * sr)
            floor = int((bar-sections[i-1][1])*16*sps*sr)
            _, _, amount, length = (arrivals or {}).get(i, (1., 1., 1., 1.))
            if start <= floor:
                bar += bars
                continue
            if recorded_kit:
                from . import session
                # The hook already lands on a recorded crash. Swell into its attack
                # from the previous beat and leave the low end free for the kick.
                voice = "crash"
                if groove and "roomRide" in session._zones():
                    voice = ("ride","crash","openhat")[(i+groove["orbit"])%3]
                wave = session.hit(recorded_kit, voice, 95, sr, counts, hits)
                size = min(start-floor, len(wave), int(sps * sr * (4 if name == "Loop B" else 8)*length))
                if size > 1:
                    gain = np.linspace(0, 1, size, dtype=np.float32) ** 1.6
                    gain[-min(size, 220):] *= np.linspace(1, 0, min(size, 220))
                    level = (.15 if restrained else .28)*amount
                    out[start-size:start] += (wave[:size][::-1] * gain * level)[:, None]
                bar += bars
                continue
            r = _cached_riser(int(sr), max(16, int(16 * sps * sr * length)), int(seed + i), room)
            a = max(floor, start - len(r))
            r_gain = (0.12 if name == "Loop B" else 0.18)*amount
            out[a:start] += r[len(r) - (start - a):] * r_gain
            if name == "Hook" and not restrained:
                im = _cached_impact(int(sr), int(seed + i), room)
                arrival = min(n, int(boundary * sps * sr))
                j = min(n, arrival + len(im))
                out[arrival:j] += im[: j - arrival] * 0.34
        bar += bars
    if lofi:
        rng = np.random.default_rng(seed)
        crackle = (rng.random(n) > 0.9993).astype(np.float32) * rng.uniform(-0.18, 0.18, n).astype(np.float32)
        hiss = np.asarray(dsp.highpass(rng.standard_normal(n).astype(np.float32) * 0.0028, sr, min(3000, sr * 0.42)))[:, :1]
        out += np.stack([crackle, crackle], 1) + hiss
    return out


def _join_sweep(dry, wet, sr, *, start=True, end=True):
    """Blend filter start-up and phase changes back to dry at a section seam."""
    size = min(len(dry)//2, round(sr*.075))
    if size < 2:
        return
    ramp = np.sin(np.linspace(0., np.pi/2, size, dtype=np.float32))[:, None]**2
    if start:
        wet[:size] += (dry[:size]-wet[:size]) * ramp[::-1]
    if end:
        wet[-size:] += (dry[-size:]-wet[-size:]) * ramp


def _passage_filter(x, sr, lo, hi, *, offset=0, total=None):
    """Ride the cutoff smoothly, even on a held note under a fast opening.

    Changing an IIR's coefficients underneath its existing state produces a
    series of small transients. Warm each adjacent filter on the same source
    and crossfade its output instead. Anchor the ramps to the complete section
    so that a later four-bar audition follows the very same curve.
    """
    total = max(1, (len(x) if total is None else total)-1)
    span = np.log(hi/lo)
    # Limit both the pitch distance between filters and temporary allocations.
    hop = max(1, min(8192, int(total*.008/max(.0001, abs(span)))))
    history = round(.014*sr)
    out = np.zeros_like(x, dtype=np.float32)
    for center in range((offset//hop)*hop, offset+len(x)+hop, hop):
        i = center-offset
        a, b = max(0, i-hop), min(len(x), i+hop)
        if b <= a:
            continue
        hz = lo*np.exp(span*min(1.,center/total))
        first = max(0, a-history)
        band = dsp.sosfilt(dsp.biquad_sos("lowpass", hz, sr, q=.9), x[first:b])[a-first:]
        weight = 1.-np.abs(np.arange(a-i, b-i, dtype=np.float32))/hop
        out[a:b] += band*weight[:, None]
    return out


def _block_sweep_excerpt(x, sr, lo, hi, *, offset, total):
    """Match the full depth-off sweep's 512-frame cutoff changes on a short audition."""
    block = 512
    first, pad = divmod(offset, block)
    last = (offset + len(x) - 1) // block
    intervals = max(1, (total - 1) // block)
    # Start on the same block boundary without allocating earlier bars.
    if pad:
        x = np.pad(x, ((pad, 0), (0, 0)))
    return dsp.filter_sweep(x, sr, f_start=lo*(hi/lo)**(first/intervals),
                            f_end=lo*(hi/lo)**(last/intervals), block=block)[pad:]


def _song_sweeps(x, sr, plan, sections, sps, *, depth=True):
    """Apply a song's filters, bridge brake and cadence to a mix or an excerpt."""
    cfg = plan.get("transitions") or {}
    clock = plan.get("_audition", {})
    gaps = studio_depth.breaks(plan, sections)
    sweep = _passage_filter if depth else _block_sweep_excerpt
    connected = depth or continuity.active(plan)
    step = sps*sr
    pos = 0
    for i, (name, bars, _, _) in enumerate(sections):
        a, b = round(pos*step), min(len(x), round((pos+bars*16)*step))
        pos += bars*16
        if b <= a:
            continue
        role = clock.get("role", name)
        if role not in ("Intro", "Bridge", "Outro"):
            continue
        local = clock.get("local", 0)
        size = clock.get("sweep_bars", bars)
        offset = round(local*16*step)
        first, last = local == 0, local+bars == size
        before = i or clock.get("section", 0)
        after = clock.get("after") if clock else sections[i+1][0] if i+1 < len(sections) else None
        total = round(size*16*step) if clock else b-a
        if not depth:
            # Only an excerpt reaches this branch. The original filter
            # truncates absolute frame positions, including at odd tempos.
            origin = clock["start"] - local*16
            base = int(origin*sps*sr)
            offset = int(clock["start"]*sps*sr) - base
            total = int((origin+size*16)*sps*sr) - base
            b = min(len(x), int((clock["start"]+bars*16)*sps*sr) - base - offset)
        section_end = b
        country = plan.get("style") == "country"
        brake = cfg.get("bridge_tape_stop", False)
        cutoff = None
        if role == "Intro" and cfg.get("intro_sweep", True):
            cutoff = 900., min(16000., sr*.46)
        elif role == "Bridge" and (not country or brake):
            cutoff = 2400., min(9000., sr*.45)
        elif role == "Outro":
            if after is None:
                total += len(x)-b
                b = len(x)
            if not country:
                cutoff = min(16000., sr*.46), 600.
        if cutoff:
            segment = x[a:b]
            wet = sweep(segment, sr, *cutoff, offset=offset, total=total)
            if connected:
                _join_sweep(segment, wet, sr, start=first and (role != "Intro" or bool(before)),
                            end=last and role != "Outro")
            segment[:] = wet
        if role == "Bridge" and last and brake and (after == "Hook" or after and plan.get("direction") == "switch"):
            from .. import beat_arrange
            end = min(b, round((pos-gaps[i])*step)) if depth else b
            length = min(end-a, int(8*step))
            if length > .1*sr:
                x[end-length:end] = beat_arrange.tape_stop_audio(x[end-length:end], sr)
                if clock:
                    x[end:] = 0.
        elif role == "Outro" and last:
            start = max(a, round((pos-16)*step) if depth else section_end-int(16*sps*sr))
            x[start:b] *= np.linspace(1., 0., b-start, dtype=np.float32)[:, None]**1.5


def apply_section_sweeps(x, sr, plan, sections, sps, *, inplace=False):
    """Apply filter sweeps and tape-stop. Only disposable print buffers may be modified."""
    depth = studio_depth.active(plan)
    rests = list(studio_depth.hook_rests(plan, sections)) if depth else ()
    loop = plan.get("length", "loop") in ("loop", "loop8")
    # A four-bar song audition uses the loop master but keeps its section
    # clock. Studio depth changes the filter implementation, not the user's
    # intro, bridge and ending choices. True loops have no sweep clock.
    if ((plan.get("design") or {}).get("smooth_sweeps") == 1
            and ((depth and not loop) or plan.get("_audition", {}).get("sweep_bars"))):
        if not inplace:
            x = x.copy()
        _song_sweeps(x, sr, plan, sections, sps, depth=depth)
        if rests:
            studio_depth.close_tails(x, sr, rests, sps*sr)
        return x
    if loop:
        if rests:
            if not inplace:
                x = x.copy()
            studio_depth.close_tails(x, sr, rests, sps*sr)
        return x
    if not inplace:
        x = x.copy()
    trans = plan.get("transitions") or {}
    intro_sweep = trans.get("intro_sweep", True)
    bridge_stop = bool(trans.get("bridge_tape_stop", False))
    connected = continuity.active(plan) or depth
    bar = 0
    for i, (name, bars, _, _) in enumerate(sections):
        a, b = int(bar * 16 * sps * sr), int((bar + bars) * 16 * sps * sr)
        b = min(b, len(x))
        if name == "Intro" and intro_sweep and b > a:
            seg = np.asarray(dsp.filter_sweep(x[a:b], sr, kind="lowpass", f_start=900.0, f_end=min(16000.0, sr * 0.46)))
            if connected:
                _join_sweep(x[a:b], seg, sr, start=a > 0)
            x[a:b] = seg[: b - a]
        elif name == "Bridge" and b > a and (plan.get("style")!="country" or bridge_stop):
            seg = np.asarray(dsp.filter_sweep(x[a:b], sr, kind="lowpass", f_start=2400.0, f_end=min(9000.0, sr * 0.45)))
            if connected:
                _join_sweep(x[a:b], seg, sr)
            x[a:b] = seg[: b - a]
            if bridge_stop and i + 1 < len(sections) and (
                    sections[i + 1][0] == "Hook" or plan.get("direction")=="switch"):
                from .. import beat_arrange
                # Finish the slowdown before an arranged rest, so a two-beat
                # stop followed by a two-beat drop can be heard in full.
                end = b
                if rests and sections[i+1][0] == "Hook":
                    boundary = (bar+bars)*16
                    stop = next((t for t, u, _ in rests if u == boundary), boundary)
                    end = min(b, max(a, round(stop*sps*sr)))
                stop_len = min(end - a, int(8 * sps * sr))
                if stop_len > int(0.1 * sr):
                    x[end - stop_len:end] = beat_arrange.tape_stop_audio(x[end - stop_len:end], sr)[:stop_len]
        elif name == "Outro" and b > a:
            if plan.get("style")!="country":
                seg = np.asarray(dsp.filter_sweep(x[a:], sr, kind="lowpass", f_start=min(16000.0, sr * 0.46), f_end=600.0))
                if connected:
                    _join_sweep(x[a:], seg, sr, end=False)
                x[a:] = seg[: len(x) - a]
            # Let the cadence land before fading the last chord into its tail.
            start = max(a, b-int(16*sps*sr)) if plan.get("writing") else a
            fade = np.linspace(1, 0, len(x) - start) ** 1.5
            x[start:] *= fade[:, None]
        bar += bars
    if rests:
        studio_depth.close_tails(x, sr, rests, sps*sr)
    return x


# ---------------------------------------------------------------- master
def smooth_loop(audio, sr, *, start=0, release=.0025):
    """Ease a loop through zero at its true bar line, without moving the attack.

    A circular buffer can start in the middle of the section, e.g. after a
    pause. Leave that position alone and taper only the actual join. Work on
    a private print; the same linear curves apply to every exported part.
    """
    size = len(audio)
    if size < 2:
        return audio
    for seconds, direction in ((.0007, 1), (release, -1)):
        width = min(size//2, max(2, round(seconds*sr)))
        gain = .5 - .5*np.cos(np.linspace(0., np.pi, width, dtype=np.float32))
        if start == 0:
            edge = audio[:width] if direction > 0 else audio[-width:][::-1]
            edge *= gain[:, None]
        else:
            indices = (start - (direction < 0) + direction*np.arange(width)) % size
            audio[indices] *= gain[:, None]
    return audio


def smooth_print(plan):
    return ((plan.get("design") or {}).get("loop_edges") == 1 and studio_depth.active(plan)
            and plan.get("length") in ("loop", "loop8") and not plan.get("custom_sections"))


def finish_length(x, sr, plan, sections, sps, *, final=True):
    """Loop WAVs have an exact bar count. Wrap ringing notes onto the next downbeat."""
    if plan.get("length") not in ("loop", "loop8") or plan.get("custom_sections"):
        return x
    n = round(sum(bars for _, bars, _, _ in sections) * 16 * sps * sr)
    smooth = final and smooth_print(plan)
    if n >= len(x) and not smooth:
        return x
    result = x[:n].copy()
    tail = x[n:n + n].copy()
    fade = min(len(tail), int(.04 * sr))
    if fade:
        tail[-fade:] *= np.linspace(1, 0, fade, dtype=np.float32)[:, None]
    result[:len(tail)] += tail
    return smooth_loop(result, sr) if smooth else result


def _true_peak_finish(x, sr, ceiling_db=-1.4):
    """Trim isolated intersample overs where they occur, preserving the stereo image.

    The regular limiter already handles sustained loud passages. A single
    bright snare can still reconstruct much higher than its samples, especially
    on the 24 kHz phone print. Keep both ends of that short window protected.
    """
    if not len(x):
        return
    hop = max(1, round(.004*sr))
    peaks = analysis.true_peak_windows(x, sr, hop)
    ceiling = 10**(ceiling_db/20)
    highest = peaks.max()
    if highest <= ceiling:
        return
    # A tiny uniform trim doesn't need a second pass or a moving envelope.
    if highest < ceiling*1.012:
        x *= ceiling/highest
        return
    trim = np.maximum(0., 20*np.log10(np.maximum(peaks, 1.e-10)/ceiling) + .042)
    # Work on a low-rate envelope, with a short anticipation and a slower,
    # smooth recovery. A later transient can interrupt the release.
    knots = np.maximum(np.r_[trim, 0.], np.r_[0., trim])
    gain = knots.copy()
    for delay in range(1, min(3, len(knots))):
        gain[:-delay] = np.maximum(gain[:-delay], knots[delay:]*(1.-delay/3))
    for delay in range(1, min(13, len(knots))):
        weight = .5+.5*np.cos(np.pi*delay/13)
        gain[delay:] = np.maximum(gain[delay:], knots[:-delay]*weight)
    gain = 10**(-gain/20)
    for i in range(0, len(peaks), 1024):
        part = x[i*hop:(i+1024)*hop]
        nodes = gain[i:i+1025]
        if nodes.min() == 1.:
            continue
        scale = np.interp(np.arange(len(part)), np.arange(len(nodes))*hop, nodes)
        part *= scale.astype(np.float32)[:, None]
    # Verify the ramps and their filter tails. Untouched parts of a long
    # mix can reuse the exact measurements from the first pass.
    analysis.refresh_true_peaks(x, sr, hop, peaks, gain)
    final = peaks.max()
    if final > ceiling:
        x *= ceiling/final


def master(x, sr, plan, sections, sps, target_lufs=None, sweeps_applied=False, return_gain=False):
    from . import finisher
    if finisher.active(plan):
        return finisher.finish_master(
            x, sr, plan, sections, sps,
            target_lufs=target_lufs, sweeps_applied=sweeps_applied, return_gain=return_gain,
        )
    modern = production_mix.active(plan)
    if target_lufs is None:
        target_lufs = -11.5 if modern else -10.
    # The master filters can move a ringing bass away from zero again.
    # Keep the attack intact until the final limiter, then taper just once.
    x = finish_length(x, sr, plan, sections, sps, final=False)
    x = dsp.remove_dc(_st(x), sr)
    x = dsp.highpass(x, sr, 25, order=4)
    # Keep the direct center intact. Older takes retain their original crossover.
    mid = (x[:, 0] + x[:, 1]) * 0.5
    side_raw = (x[:, 0] - x[:, 1]) * 0.5
    if studio_depth.active(plan):
        side = studio_depth.center_bass(side_raw, sr)
    else:
        side = side_raw - dsp.lowpass(side_raw, sr, 120, order=4)[:, 0]
    x = np.empty((len(mid), 2), dtype=np.float32)
    np.add(mid, side, out=x[:, 0])
    np.subtract(mid, side, out=x[:, 1])
    del mid, side, side_raw
    x = _eq(x, sr, ("peak", 300, -1.0, 0.8), ("highshelf", min(12000, sr * 0.45), .55 if modern else 1.5, 0.7))
    x = dsp.compressor(x, sr, threshold_db=-10, ratio=1.8, attack_ms=30, release_ms=150, auto_makeup=False)
    if not sweeps_applied:
        x = apply_section_sweeps(x, sr, plan, sections, sps)
    x = dsp.soft_clipper(x, sr, drive_db=1.0, ceiling_db=-0.8)
    try:
        # Measure loudness over active Hook/Verse sections on full songs (capped at 20 s for speed)
        # so quiet Intros don't skew loudness and _remix() stays snappy.
        ref_audio = x
        if plan.get("length", "loop") not in ("loop", "loop8") and sections:
            chunks = []
            bar = 0
            for name, bars, _, _ in sections:
                a, b = int(bar * 16 * sps * sr), min(len(x), int((bar + bars) * 16 * sps * sr))
                if name in ("Hook", "Verse") and b > a:
                    chunks.append(x[a:b])
                bar += bars
            if chunks:
                if modern:
                    # A long first verse used to set the level of every hook.
                    # Sample the body of each section, including the final lift.
                    width = max(1, int(24*sr/len(chunks)))
                    starts = [max(0, (len(c)-width)//2) for c in chunks]
                    cat = np.concatenate([c[a:a+width] for c,a in zip(chunks, starts)])
                else:
                    cat = np.concatenate([c[:int(24 * sr)] for c in chunks[:2]], axis=0)[: int(24 * sr)]
                if len(cat) >= int(1.5 * sr):
                    ref_audio = cat
        lufs_active = analysis.integrated_lufs(ref_audio, sr)
        gain_db = float(np.clip(target_lufs - lufs_active, -11.0, 12.0))
    except Exception:
        gain_db = 0.0
    x = dsp.limiter(x, sr, ceiling_db=-1.4, input_gain_db=gain_db)
    x = np.asarray(x, np.float32)
    loop = plan.get("length") in ("loop", "loop8") and not plan.get("custom_sections")
    if smooth_print(plan):
        smooth_loop(x, sr)
    else:
        x = dsp.apply_fade(x, fade_in=int(0.0006 * sr), fade_out=int((.001 if loop else .05) * sr))
    if modern and (plan.get("design") or {}).get("print_dynamics") == 1:
        _true_peak_finish(x, sr)
    else:
        peak = analysis.true_peak_db(x, sr)
        if peak > -1.4:
            x *= 10 ** ((-1.4 - peak) / 20)
    out = np.asarray(x, np.float32)
    return (out, gain_db) if return_gain else out
