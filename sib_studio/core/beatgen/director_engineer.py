"""Measure a selected phrase and suggest one reversible level ride."""
from __future__ import annotations

import numpy as np

from . import auto_mix, compare, director_moves as moves, drums, engine, voices


def _measure(plan, region, samples, progress, cancel):
    """Read the same processed players used by the directed A/B monitor."""
    sr = 44100 if samples is not None else 24000
    sps = 15./plan["bpm"]

    def update(text, fraction):
        if cancel and cancel():
            raise InterruptedError
        if progress:
            progress(text, fraction)

    update("Preparing this passage…", .01)
    raw, events = engine.render_raw(plan, sr, update, samples, region=region)
    excerpt = compare.excerpt_plan(plan, region)
    units = engine.process_stems(excerpt, raw, events, sr, sps, False, progress=update)
    del raw
    count = region[1][1]
    loop = dict(excerpt, loop_bars=count, custom_sections=None,
                _audition=dict(excerpt["_audition"], role=region[1][0]))
    update("Checking the balance…", .93)
    levels = {}

    class Reader:
        def __setitem__(self, part, audio):
            # Capture after saved rides and user gains. Release each bus
            # as soon as it is summed, including on the phone.
            if part in engine.PARTS and np.any(audio):
                levels[part] = auto_mix.measure(audio[:round(16*count*sps*sr)], sr)

    engine._sum_buses(loop, units, None, sr, sps, None, consume=True, capture=Reader())
    update("Comparing the players…", .98)
    return levels, events, sr


def _overlaps(plan, meters, events, sr, notes):
    """Rank simultaneous centre energy, never note counts alone."""
    if len(meters) < 2 or any(not len(m.spectrum) for m in meters.values()):
        return
    hop = next(iter(meters.values())).step
    seconds = hop/sr
    bar = 240./plan["bpm"]
    times = (1+np.arange(min(len(m.spectrum) for m in meters.values())))*seconds
    vocal = voices.vocal_parts(plan)
    pairs = [("melody", "chords"), ("melody", "counter")]
    if vocal:
        pairs = [(lead, bed) for lead in ("counter", "melody") if lead in vocal
                 for bed in ("chords", "melody", "counter") if bed not in vocal]
    for lead, bed in pairs:
        if lead not in meters or bed not in meters:
            continue
        target, backing = meters[lead], meters[bed]
        whole = target.active()[:len(times)]
        floor = max(-51., float(whole.max())-18.)
        name = "vocal" if lead in vocal else "melody"
        for lo, hi, label in ((3, 5, "180–510"), (5, 7, "510–1,280"), (7, 9, "1,280–3,250")):
            a = target.bands(lo, hi)[:len(times)]
            b = backing.bands(lo, hi)[:len(times)]
            # Ignore faint room tails and harmonics far below the main line.
            playing = (a >= floor) & (a >= whole-7.)
            shared = auto_mix._match(target, backing, lo, hi)[:len(times)]
            close = playing & (b >= a-2.) & (shared >= .55)
            for i in range(4):
                inside = (times >= i*bar) & (times < (i+1)*bar)
                together = close & inside
                duration = float(together.sum()*seconds)
                coverage = together.sum()/max(1, (inside & playing).sum())
                if duration < min(.32, bar*.22) or coverage < .42:
                    continue
                gap = float(np.median(b[together]-a[together]))
                amount = 1.5 if gap < 0. else 2 if gap < 3. else 2.5
                part = {"chords": "Chords", "melody": "Melody", "counter": "Replies"}[bed]
                why = (f"{part} and {name} overlap for {duration:.1f} s in the {label} Hz band. "
                       f"Listen for a clearer {name}.")
                score = coverage*.5 + min(1., duration/bar)*.5 + min(.14, max(0., gap*.025))
                yield score, i, bed, amount, why

    if "drums" not in meters or "bass" not in meters:
        return
    kit, bass = meters["drums"], meters["bass"]
    # Compare the first low cycles of actual kicks against the audible
    # bass, including its existing sidechain release and manual fader.
    low = kit.bands(0, 3)[:len(times)]
    sub = bass.bands(0, 3)[:len(times)]
    common = auto_mix._match(kit, bass, 0, 3)[:len(times)]
    swing = drums.swing_for(plan)
    attacks = [set() for _ in range(4)]
    for step, name, velocity in events.get("drums", ()):
        if name != "kick" or velocity < 55:
            continue
        t = drums.apply_swing(step, swing)*bar/16
        if not 0. <= t < 4*bar:
            continue
        hit = np.flatnonzero((times >= t) & (times <= t+.094))
        if len(hit):
            peak = hit[int(np.argmax(low[hit]))]
            if low[peak] > max(-48., float(low.max())-15.):
                attacks[int(t/bar)].add(peak)
    checked = [j for peaks in attacks for j in peaks]
    if checked:
        ahead = sum(bool(low[j] >= sub[j]+2.) for j in checked)
        notes.append(f"Below 180 Hz the drums lead the bass by at least 2 dB at {ahead} of {len(checked)} kicks.")
    for i, peaks in enumerate(attacks):
        close = sum(bool(sub[j] >= low[j]-2. and common[j] >= .48) for j in peaks)
        if close >= 2 and close >= len(peaks)*.5:
            why = (f"Bass overlaps the drum at {close} of {len(peaks)} kick attacks below 180 Hz. "
                   "Listen for a more distinct kick without losing the bass line.")
            yield .43+.45*close/len(peaks), i, "bass", 2, why


def _region(plan, passage):
    if isinstance(passage, str):
        if group := compare.runs(engine.sections(plan)).get(passage) or compare.passages(plan).get(passage):
            return group
    raise ValueError("Choose a passage in the current take.")


def listen(plan, passage, *, sr=24000, samples=None, progress=None, cancel=None):
    """Monitor the exact bars targeted by Check Mix."""
    group = _region(plan, passage)
    start = group[0]//16
    # Non-multiple endings can overlap the preceding four bars. Point to
    # the last beat's bar to select the region ending on the boundary.
    pos = start if compare._region_at(plan, start)[0] == group[0] else start+3
    return compare.render([plan], pos, sr, samples=samples, progress=progress, cancel=cancel)[0]


def review(plan, passage, *, samples=None, progress=None, cancel=None):
    """Return a checked edit for Hear A/B, or an observation without an edit."""
    region = _region(plan, passage)
    sections = engine.sections(plan)
    previous = moves.active(plan, sections)
    if plan.get("directions") and not previous:
        raise ValueError("Restore the previous arrangement or clear its directions first.")
    first = region[0]//16
    count = region[1][1]
    text = f"Bars {first+1}–{first+count} · " if count > 1 else f"Bar {first+1} · "
    meters, events, sr = _measure(plan, region, samples, progress, cancel)
    if len(meters) < 2:
        return dict(detail=text+"Play at least two parts together to compare their levels.")
    notes = []
    ranked = sorted(_overlaps(plan, meters, events, sr, notes), key=lambda row: -row[0])
    bars = sum(row[1] for row in sections)
    for _, i, part, amount, why in ranked:
        if i >= count:
            continue
        at = first+i
        # Do not undo a previous ride. A nonstandard section ending
        # must be measured and replayed from exactly the same downbeat.
        if (moves._curve(previous, part, bars)[at] or compare._region_at(plan, at)[0] != region[0]
                or not any(16*i <= n[0] < 16*(i+1) for n in events.get(part, ()))):
            continue
        request = f"Lower {part} {amount:g} dB in bar {at+1}"
        _, checked = moves.propose(plan, request)
        part = passage if passage in compare.passages(plan) else checked["part"]
        return dict(checked, request=request, part=part,
                    detail=f"Bar {i+1} of each pass · "+why)
    if ranked:
        return dict(detail=text+"The strongest overlap has a prior ride or a held note. No new cut suggested.")
    return dict(detail=text+" ".join(notes+["No clear overlap calls for a level change."]))
