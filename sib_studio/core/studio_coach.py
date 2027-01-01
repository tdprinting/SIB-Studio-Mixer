"""Studio Coach: holistic offline writing, producing, recording, vocal/ad-lib mixing & mastering coach.

Inspects the whole song — lyrics & flow, beat pocket & arrangement, every vocal recording,
multi-track interaction between Lead, Doubles, Ad-libs and Beat, and the final stereo master —
then scores each pillar out of 100 and provides concrete studio explanations with one-click fixes.
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field

import numpy as np

from . import analysis, automatch, checklist, dsp, flow, lyrics as L, presets, vocal_check as V, writing as W
from .audio_io import to_mono
from .effects import eq_bands_from_params, new_instance
from .project import Marker

PILLARS = ["Writing", "Production", "Recording", "Mixing", "Mastering"]

PILLAR_WEIGHTS = {
    "Writing": 0.16,
    "Production": 0.16,
    "Recording": 0.22,
    "Mixing": 0.30,
    "Mastering": 0.16,
}

QUICK_TOPICS = [
    ("Make vocals sit cleanly on the beat", "vocals buried by beat"),
    ("Make ad-libs & doubles pop around lead", "how to mix adlibs and doubles"),
    ("Fix muddy or boxy vocal tone", "my vocals sound muddy"),
    ("Tame harsh S sounds & brightness", "vocals sound harsh and sibilant"),
    ("Dial in reverb & delay space", "reverb and delay settings for rap"),
    ("Tighten flow, rhymes & hook", "help with writing flow and hook"),
    ("Get clean studio recording levels", "recording levels clipping noise breaths"),
    ("Master loud & streaming-ready", "mastering loudness lufs and true peak"),
]


@dataclass
class CoachItem:
    pillar: str
    severity: int                 # 0 = strength, 1 = polish tip, 2 = should fix, 3 = critical
    title: str
    detail: str
    fix_label: str = ""
    fix: dict | None = None
    action: str = ""              # UI navigation action (lyrics, automatch, mixer, ...)
    action_label: str = ""
    metric: str = ""
    track_id: str = ""


@dataclass
class PillarReport:
    name: str
    score: int
    summary: str
    items: list[CoachItem] = field(default_factory=list)
    metrics: dict = field(default_factory=dict)

    @property
    def verdict(self) -> str:
        if self.score >= 88:
            return "Studio-ready"
        if self.score >= 72:
            return "Strong"
        if self.score >= 52:
            return "In progress"
        return "Needs focus"


@dataclass
class SongCoachReport:
    song_name: str
    overall_score: int
    stage_label: str
    next_priority: str
    pillars: dict[str, PillarReport] = field(default_factory=dict)
    metrics: dict = field(default_factory=dict)

    def all_items(self) -> list[CoachItem]:
        out = []
        for name in PILLARS:
            pr = self.pillars.get(name)
            if pr:
                out.extend(pr.items)
        return out

    def fixable_items(self) -> list[CoachItem]:
        return [it for it in self.all_items() if it.fix and it.severity >= 1]

    def top_actions(self, limit: int = 5) -> list[CoachItem]:
        order = {p: i for i, p in enumerate(PILLARS)}
        cands = [it for it in self.all_items() if it.severity >= 1]
        cands.sort(key=lambda it: (-it.severity, order.get(it.pillar, 9), 0 if it.fix else 1))
        return cands[:limit]


# ------------------------------------------------------------------ helpers
def _enabled_fx(track, eid: str):
    return next((e for e in track.fx if e["id"] == eid and e.get("enabled", True)), None)


def _track_hpf_hz(track) -> float:
    hpf = 0.0
    for e in track.fx:
        if e["id"] != "eq" or not e.get("enabled", True):
            continue
        params = e["params"]
        if params.get("bands") is not None:
            for b in eq_bands_from_params(params):
                if b.get("type") == "highpass" and b.get("enabled", True):
                    hpf = max(hpf, float(b.get("freq", 0.0)))
        elif params.get("hpf_on", True):
            hpf = max(hpf, float(params.get("hpf_freq", 0.0)))
    return hpf


def _active_lufs(audio_mono: np.ndarray, sr: int) -> float:
    if len(audio_mono) < sr // 4:
        return -90.0
    val = float(analysis.integrated_lufs(audio_mono, sr))
    return val if np.isfinite(val) else -90.0


def _score_from_items(items: list[CoachItem], floor: int = 0) -> int:
    penalties = {0: 0, 1: 4, 2: 11, 3: 20}
    total_pen = sum(penalties.get(it.severity, 0) for it in items)
    return int(max(floor, min(100, 100 - total_pen)))


def _active_overlap_ratio(lead_off: int, lead_mono: np.ndarray, layer_off: int, layer_mono: np.ndarray, sr: int) -> float:
    """Fraction of layer's active 50 ms frames where the lead vocal is also active."""
    hop = max(1, int(0.05 * sr))
    end = max(lead_off + len(lead_mono), layer_off + len(layer_mono))
    if end <= 0 or len(layer_mono) < hop or len(lead_mono) < hop:
        return 0.0
    n_frames = max(1, int(np.ceil(end / hop)))
    lead_env = np.zeros(n_frames, np.float32)
    layer_env = np.zeros(n_frames, np.float32)

    def fill(buf, off, dst):
        f0 = off // hop
        n = min(len(buf) // hop, n_frames - f0)
        if n <= 0:
            return
        blk = buf[: n * hop].reshape(n, hop)
        dst[f0:f0 + n] = np.sqrt(np.mean(blk ** 2, axis=1))

    fill(lead_mono, lead_off, lead_env)
    fill(layer_mono, layer_off, layer_env)
    l_thr = max(1e-3, float(np.percentile(layer_env, 85)) * 0.22)
    v_thr = max(1e-3, float(np.percentile(lead_env, 85)) * 0.22)
    layer_on = layer_env > l_thr
    if not np.any(layer_on):
        return 0.0
    both_on = layer_on & (lead_env > v_thr)
    return float(np.sum(both_on) / np.sum(layer_on))


# ------------------------------------------------------------------ 5 Pillars
def _audit_writing(project) -> PillarReport:
    items: list[CoachItem] = []
    lyr = project.lyrics or {}
    text = (lyr.get("text") or "").strip()
    concept = (lyr.get("concept") or "").strip()
    bpl = float(lyr.get("bars_per_line") or 1.0)
    bpm = float(project.bpm or 90.0)
    metrics: dict = {"has_concept": bool(concept)}

    if not concept:
        items.append(CoachItem(
            "Writing", 1, "No song concept set yet",
            "Writing down a one-line concept anchors your hook, verse imagery and ad-lib choices so the song tells one story.",
            action="lyrics", action_label="Open Lyrics",
        ))
    else:
        themes = W.detect_themes(concept, text)
        metrics["themes"] = [t for t, _ in themes]
        if themes:
            items.append(CoachItem(
                "Writing", 0, f"Clear theme direction ({', '.join(t for t, _ in themes[:2])})",
                f"Concept: \"{concept[:70]}\". Live rhymes and Ideas are tuned to this theme.",
                metric=themes[0][0],
            ))

    if not text:
        items.append(CoachItem(
            "Writing", 3, "Lyrics pad is empty",
            "Start with a 2–4 bar [Hook] that captures your main idea, then loop 8 bars of the beat and draft Verse 1.",
            action="lyrics", action_label="Start writing",
        ))
        return PillarReport("Writing", 20 if concept else 10, "Draft your hook and verses in the Lyrics tab.", items, metrics)

    sheet = L.parse(text, float(lyr.get("start_bar") or 1.0), bpl, lyr.get("timings", {}), lyr.get("section_bars", {}))
    st = L.stats(sheet, bpm, project.time_sig)
    fl = flow.analyse(text, bpl, bpm, concept)
    metrics.update(lines=st["lines"], bars=st["bars"], words=st["words"],
                   avg_syl=round(st["avg_syl"], 1), syl_per_sec=round(st["syl_per_sec"], 2),
                   flow_score=fl.score, sections=[name for name, _ in sheet.sections])

    heads = [name.lower() for name, _ in sheet.sections]
    has_hook = any(("hook" in h or "chorus" in h) for h in heads)
    has_verse = any("verse" in h for h in heads)

    if not has_hook:
        items.append(CoachItem(
            "Writing", 2, "No [Hook] / [Chorus] section yet",
            "The hook is the anchor listeners remember. Add a [Hook] section with 2–4 punchy, repeatable lines.",
            action="lyrics", action_label="Open Lyrics",
        ))
    if st["lines"] < 12:
        items.append(CoachItem(
            "Writing", 2, f"Only {st['lines']} lyric lines written",
            "A full track typically has a 4–8 bar hook plus two 12–16 bar verses (24–40 lines total).",
            action="lyrics", action_label="Continue writing", metric=f"{st['lines']} lines",
        ))
    elif has_hook and has_verse:
        items.append(CoachItem(
            "Writing", 0, f"Structured lyrics ({st['lines']} lines · {st['bars']:g} bars)",
            f"Average density is {st['avg_syl']:.1f} syllables/bar ({L.density_label(st['avg_syl'])}, "
            f"{st['syl_per_sec']:.1f} syl/sec at {bpm:.0f} BPM).",
            metric=f"{st['bars']:g} bars",
        ))

    flow_issues = fl.issues()
    severe_flow = [x for x in flow_issues if x[1].severity >= 2]
    if severe_flow:
        kinds = sorted({iss.kind.replace("_", " ") for _, iss in severe_flow})
        items.append(CoachItem(
            "Writing", 2 if len(severe_flow) >= 3 else 1,
            f"Flow score {fl.score}/100 ({len(severe_flow)} bar{'s' if len(severe_flow) != 1 else ''} off-pocket)",
            f"Issues spotted: {', '.join(kinds[:4])}. Open Lyrics > Flow tab for one-click tighter rewrites.",
            action="lyrics", action_label="Open Flow check", metric=f"{fl.score}/100",
        ))
    elif st["lines"] >= 4:
        items.append(CoachItem(
            "Writing", 0, f"Tight lyric flow ({fl.score}/100)",
            "Syllable density, stress accents and rhyme scheme sit smoothly on the beat.",
            metric=f"{fl.score}/100",
        ))

    if st["syl_per_sec"] > 6.8:
        items.append(CoachItem(
            "Writing", 1, f"Fast delivery pace ({st['syl_per_sec']:.1f} syl/sec)",
            "Double-time bars need planned breath spots. Rehearse with the Teleprompter loop or use {2} for 2-bar lines.",
            action="rehearsal", action_label="Rehearse section", metric=f"{st['syl_per_sec']:.1f} syl/s",
        ))

    for tip in W.writing_tips(concept, text)[:2]:
        if "No [Hook]" in tip or "Type your song's concept" in tip:
            continue
        items.append(CoachItem("Writing", 1, "Writing polish", tip, action="lyrics", action_label="Edit lyrics"))

    if sheet.sections and not any(m.kind == "section" for m in project.markers):
        items.append(CoachItem(
            "Writing", 1, "Lyric sections aren't on the timeline yet",
            "Placing your [Intro] / [Verse] / [Hook] markers onto the timeline makes punch-in recording and rehearsal effortless.",
            fix_label="Add section markers", fix=dict(type="section_markers"),
        ))

    score = _score_from_items(items)
    if fl.score < 70 and st["lines"] >= 4:
        score = min(score, max(35, fl.score))
    summary = (f"{st['lines']} lines · Flow {fl.score}/100 · {L.density_label(st['avg_syl'])}"
               if st["lines"] else "Ready to write")
    return PillarReport("Writing", score, summary, items, metrics)


def _audit_production(project) -> PillarReport:
    items: list[CoachItem] = []
    metrics: dict = {}
    beats = V.audible_lanes(project, "beat")
    clips = [c for t in beats for c in t.clips if c.length > 0 and not c.muted]
    start = min((c.start for c in clips), default=0)
    span = max((c.end for c in clips), default=0) - start
    if span <= project.sr // 2:
        items.append(CoachItem(
            "Production", 3, "No audible beat yet",
            "Import a beat (Ctrl+B) or generate one in the Beat Maker so SIB can lock key, tempo, tuning and EQ pockets.",
            action="beatmaker", action_label="Open Beat Maker",
        ))
        return PillarReport("Production", 15, "Load or generate a beat to start producing.", items, metrics)

    beat_dur = span / project.sr
    beat_mono = V._beat_window(project, start, min(span, project.sr * 180))
    metrics["beat_duration_s"] = round(beat_dur, 1)
    metrics["bpm"] = float(project.bpm)
    metrics["key"] = analysis.key_name(project.key_root, project.key_scale)

    if not project.analysis:
        items.append(CoachItem(
            "Production", 2, "Beat hasn't been analysed yet",
            "Analysing the beat finds its real key, BPM and A4 tuning so SIB Tune, delays and reverbs stay locked.",
            action="analyse", action_label="Analyse beat",
        ))
    else:
        cents = float(project.analysis.get("tuning_cents", 0.0))
        items.append(CoachItem(
            "Production", 0, f"Beat locked: {metrics['key']} · {project.bpm:.1f} BPM",
            f"Tuning A4 = {project.a4:.1f} Hz ({cents:+.0f} cents)."
            + (" Beat isn't at A440 — SIB Tune 'Auto' matches it automatically." if abs(cents) >= 12 else ""),
            metric=f"{project.bpm:.0f} BPM",
        ))

    try:
        pocket = automatch.beat_pocket(beat_mono, project.sr)
        metrics["pocket"] = pocket
        if pocket["low_heavy"] > 2.5:
            items.append(CoachItem(
                "Production", 1, "Beat has heavy 808 / sub weight",
                f"Low end is +{pocket['low_heavy']:.1f} dB above average. Keep Lead HPF around 100–120 Hz and "
                "Doubles/Ad-libs at 180–200 Hz so vocals never fight the 808.",
                metric=f"+{pocket['low_heavy']:.1f} dB sub",
            ))
        if pocket["mud_excess"] > 2.5:
            items.append(CoachItem(
                "Production", 1, f"Beat low-mids are dense around {pocket['mud_hz']:.0f} Hz",
                f"Carve 2–4 dB around {pocket['mud_hz']:.0f} Hz on your vocals (Auto-Match does this automatically) "
                "so the voice stays clear without touching the beat.",
                metric=f"{pocket['mud_hz']:.0f} Hz",
            ))
        if pocket["tilt"] < -4.0:
            items.append(CoachItem(
                "Production", 1, "Beat has a dark / lo-fi top end",
                "Keep vocal air subtle and warm (tape saturation + gentle top rolloff) so the vocal feels glued into the beat.",
                metric="dark beat",
            ))
        else:
            items.append(CoachItem(
                "Production", 0, f"Open vocal pocket at {pocket['pocket_hz']:.0f} Hz",
                f"The beat naturally leaves space around {pocket['pocket_hz']:.0f} Hz — ideal spot for vocal presence.",
                metric=f"{pocket['pocket_hz']:.0f} Hz",
            ))
    except Exception:
        pass

    if beat_dur < 45.0:
        items.append(CoachItem(
            "Production", 1, f"Short arrangement ({beat_dur:.0f}s loop)",
            "Great for drafting a hook or verse. Duplicate the beat or build a full-song arrangement in Beat Maker when ready.",
            action="beatmaker", action_label="Beat Maker", metric=f"{beat_dur:.0f}s",
        ))

    if not project.markers:
        items.append(CoachItem(
            "Production", 1, "No arrangement markers on timeline",
            "Markers (Intro, Verse 1, Hook, Verse 2, Outro) let you jump straight to sections and rehearse on loop.",
            fix_label="Add song markers", fix=dict(type="section_markers"),
        ))

    roles_present = {t.role for t in project.vocal_tracks()}
    missing_roles = [r for r in ("Lead", "Double", "Ad-lib") if r not in roles_present]
    if missing_roles:
        items.append(CoachItem(
            "Production", 1, f"Missing vocal lane(s): {', '.join(missing_roles)}",
            "A studio rap template separates Lead (centre), Doubles (L/R), Hook and Ad-libs (wide + delay) onto dedicated lanes.",
            fix_label="Build studio vocal stack", fix=dict(type="setup_vocal_stack"),
        ))

    voc_with_audio = V.audible_lanes(project, "vocal")
    has_doubles = any(t.role in ("Double", "Harmony") and t.clips for t in voc_with_audio)
    has_adlibs = any(t.role == "Ad-lib" and t.clips for t in voc_with_audio)
    if voc_with_audio and not has_adlibs:
        items.append(CoachItem(
            "Production", 1, "No ad-libs recorded or placed yet",
            "Ad-libs in the gaps between bars add energy, bounce and call-and-response movement. Record a pass or drop from the Ad-lib library.",
            action="adlibs", action_label="Open Ad-libs",
        ))
    if voc_with_audio and not has_doubles:
        items.append(CoachItem(
            "Production", 1, "No doubles or vocal stacks yet",
            "Doubling punchlines and the hook makes key moments jump out. Record a Double pass or use Track > Make instant double.",
            action="record_double", action_label="Arm Double",
        ))

    score = _score_from_items(items)
    summary = f"{metrics['key']} · {project.bpm:.0f} BPM · {beat_dur:.0f}s arrangement"
    return PillarReport("Production", score, summary, items, metrics)


def _audit_recording(project, vocal_reports: dict[str, V.VocalReport]) -> PillarReport:
    items: list[CoachItem] = []
    metrics: dict = {}
    vocs = V.audible_lanes(project, "vocal")
    if not vocs:
        items.append(CoachItem(
            "Recording", 3, "No audible vocals yet",
            "Check clip mute and track solos first. To record, arm the Lead Vocal track and press R.",
            action="record", action_label="Arm Lead & Record",
        ))
        return PillarReport("Recording", 10, "Record or import your lead vocal first.", items, metrics)

    leads = [t for t in vocs if t.role == "Lead"]
    metrics["vocal_tracks"] = len(vocs)
    max_takes = max((c.take for t in leads for c in t.clips), default=1)
    metrics["lead_takes"] = max_takes

    if leads and max_takes < 2 and len([c for t in leads for c in t.clips if not c.is_comp]) < 2:
        items.append(CoachItem(
            "Recording", 1, "Single lead take — consider comping 2–3 takes",
            "Recording 2–3 loop takes of the hook and verses lets Take Coach compare and comp the strongest phrasing.",
            action="take_coach", action_label="Take Coach", metric="1 take",
        ))

    any_breath_clean = any(_enabled_fx(t, "breath_control") or t.breath_regions for t in vocs)
    if not any_breath_clean:
        items.append(CoachItem(
            "Recording", 1, "Breaths haven't been tamed yet",
            "Compression brings up loud inhales between bars. Turn breaths down 8–12 dB (don't mute them completely) in the Breaths tab.",
            action="breaths", action_label="Open Breaths",
        ))

    for t in vocs:
        rep = vocal_reports.get(t.id)
        if rep is None:
            continue
        for tip in rep.tips:
            if tip.area in ("Recording", "Timing", "Pitch"):
                items.append(CoachItem(
                    "Recording", tip.severity,
                    f"{t.name}: {tip.title}" if len(vocs) > 1 else tip.title,
                    tip.detail,
                    fix_label=tip.fix_label,
                    fix=(dict(type="vocal_fix", track_id=t.id, inner=tip.fix) if tip.fix else None),
                    metric=tip.metric,
                    track_id=t.id,
                ))

    score = _score_from_items(items)
    summary = f"{len(vocs)} vocal track{'s' if len(vocs) != 1 else ''} audited"
    return PillarReport("Recording", score, summary, items, metrics)


def _audit_mixing(project, vocal_reports: dict[str, V.VocalReport]) -> PillarReport:
    items: list[CoachItem] = []
    metrics: dict = {}
    vocs = V.audible_lanes(project, "vocal")
    if not vocs:
        items.append(CoachItem(
            "Mixing", 3, "Nothing to mix yet",
            "Record or import vocals over a beat, then press Auto-Match (Ctrl+M) to build a studio starting mix.",
            action="automatch", action_label="Auto-Match",
        ))
        return PillarReport("Mixing", 10, "Add vocals to begin mixing.", items, metrics)

    # Pull Tone & Mix tips from Vocal Check for every active vocal track
    for t in vocs:
        rep = vocal_reports.get(t.id)
        if rep is None:
            continue
        for tip in rep.tips:
            if tip.area in ("Tone", "Mix"):
                items.append(CoachItem(
                    "Mixing", tip.severity,
                    f"{t.name}: {tip.title}" if len(vocs) > 1 else tip.title,
                    tip.detail,
                    fix_label=tip.fix_label,
                    fix=(dict(type="vocal_fix", track_id=t.id, inner=tip.fix) if tip.fix else None),
                    metric=tip.metric,
                    track_id=t.id,
                ))

    # Multi-track interaction: Lead vs Doubles & Ad-libs
    leads = [t for t in vocs if t.role in ("Lead", "Hook")]
    layers = [t for t in vocs if t.role in ("Double", "Ad-lib", "Harmony")]
    lead_track = next((t for t in leads if t.role == "Lead"), leads[0] if leads else None)

    if lead_track is not None and lead_track.id in vocal_reports:
        measured = vocal_reports[lead_track.id].metrics
        metrics.update({k: measured[k] for k in ("vocal_vs_beat_lu", "presence_gap", "overlap_s") if k in measured})

    if lead_track is not None and layers:
        l_off, l_arr = project.track_audio(lead_track)
        l_mono = to_mono(l_arr) * float(dsp.db_to_lin(lead_track.volume_db)) if len(l_arr) else np.zeros(0, np.float32)
        lead_lufs = _active_lufs(l_mono, project.sr)
        metrics["lead_lufs"] = round(lead_lufs, 1)

        need_blend = False
        adlib_overlap_high = []
        layer_metrics = {}

        for lt in layers:
            o_off, o_arr = project.track_audio(lt)
            o_mono = to_mono(o_arr) * float(dsp.db_to_lin(lt.volume_db)) if len(o_arr) else np.zeros(0, np.float32)
            o_lufs = _active_lufs(o_mono, project.sr)
            ov = _active_overlap_ratio(l_off, l_mono, o_off, o_mono, project.sr)
            rel_lu = o_lufs - lead_lufs if ov > 0.1 and lead_lufs > -70 and o_lufs > -70 else None
            layer_metrics[lt.name] = dict(role=lt.role, pan=lt.pan, rel_lu=(round(rel_lu, 1) if rel_lu is not None else None))

            # Relative level vs Lead
            if rel_lu is not None:
                lo_tgt, hi_tgt = (-12.5, -6.5) if lt.role == "Ad-lib" else (-10.5, -4.5)
                if rel_lu > hi_tgt or rel_lu < lo_tgt - 4.0:
                    metrics.setdefault("layer_steps", {})[lt.id] = -1.5 if rel_lu > hi_tgt else 1.5
                if rel_lu > hi_tgt:
                    need_blend = True
                    items.append(CoachItem(
                        "Mixing", 2, f"{lt.name} competes with {lead_track.name} ({rel_lu:+.1f} LU)",
                        f"{lt.role}s sound cleanest sitting {abs(hi_tgt):.0f}–{abs(lo_tgt):.0f} dB under the lead so the main "
                        "lyrics stay effortlessly intelligible.",
                        fix_label="Blend layers around lead", fix=dict(type="blend_layers"),
                        metric=f"{rel_lu:+.1f} LU vs lead", track_id=lt.id,
                    ))
                elif rel_lu < lo_tgt - 4.0:
                    need_blend = True
                    items.append(CoachItem(
                        "Mixing", 1, f"{lt.name} is very quiet under {lead_track.name} ({rel_lu:+.1f} LU)",
                        f"Bring {lt.name} up closer to {hi_tgt:.0f} to {lo_tgt:.0f} LU under the lead so listeners feel the hype.",
                        fix_label="Blend layers around lead", fix=dict(type="blend_layers"),
                        metric=f"{rel_lu:+.1f} LU vs lead", track_id=lt.id,
                    ))

            # Call-and-response overlap check for Ad-libs
            if lt.role == "Ad-lib" and len(l_mono) > project.sr // 2 and len(o_mono) > project.sr // 2:
                layer_metrics[lt.name]["overlap"] = round(ov, 2)
                if ov > 0.78:
                    adlib_overlap_high.append((lt.name, ov))

            if abs(lt.pan) < 0.15 or _track_hpf_hz(lt) < 150:
                need_blend = True

        metrics["layers"] = layer_metrics

        # Check stereo L/R symmetry when multiple layers exist
        if len(layers) >= 2:
            pans = [t.pan for t in layers]
            if all(p >= 0.1 for p in pans) or all(p <= -0.1 for p in pans):
                need_blend = True
                side = "right" if pans[0] > 0 else "left"
                items.append(CoachItem(
                    "Mixing", 2, f"All backing layers lean {side}",
                    "Spread doubles and ad-libs across both left and right so the stereo image feels balanced and wide.",
                    fix_label="Blend layers and spread L/R", fix=dict(type="blend_layers"),
                    metric=f"all {side}",
                ))

        for name, ov in adlib_overlap_high:
            items.append(CoachItem(
                "Mixing", 1, f"{name} overlaps the lead {ov * 100:.0f}% of the time",
                "Ad-libs pop hardest in the breathing gaps at bar endings (call-and-response). Try the Ad-libs tab's "
                "'In lead vocal gaps' placement, or pan wider + add 1/4 delay so they sit behind the lead.",
                action="adlibs", action_label="Open Ad-libs", metric=f"{ov * 100:.0f}% overlap",
            ))

        if not need_blend:
            items.append(CoachItem(
                "Mixing", 0, "Lead, doubles and ad-libs are cleanly separated",
                "Backing layers sit under the lead with stereo width and low-end cleanup.",
            ))

    # Shared send buses check
    any_send = any(t.send_active(bus) and not project.sends[bus].get("mute", False)
                   for t in vocs for bus in ("delay", "reverb"))
    if not any_send and len(vocs) >= 2 and not any(t.send_automation for t in vocs):
        items.append(CoachItem(
            "Mixing", 1, "Shared Reverb & Delay buses aren't used yet",
            "Sending Lead, Doubles and Ad-libs into the same Reverb/Delay buses glues every vocal into one cohesive studio space.",
            fix_label="Wire studio sends", fix=dict(type="shared_sends"),
        ))
    elif any_send:
        items.append(CoachItem(
            "Mixing", 0, "At least one vocal send is active",
            "Check each return in the full mix for tails that blur the next line.",
        ))

    score = _score_from_items(items)
    summary = f"{len(vocs)} active vocal lane{'s' if len(vocs) != 1 else ''}" + (f" · {len(layers)} backing layer{'s' if len(layers) != 1 else ''}" if layers else "")
    return PillarReport("Mixing", score, summary, items, metrics)


def _audit_mastering(project) -> PillarReport:
    items: list[CoachItem] = []
    metrics: dict = {}
    active = [c for t in project.audible_tracks() for c in t.clips if not c.muted and c.length > 0]
    if not active:
        items.append(CoachItem(
            "Mastering", 3, "No audio to master yet",
            "Once your beat and vocals are arranged and mixed, check loudness, true peak and phase here before exporting.",
            action="export", action_label="Export",
        ))
        return PillarReport("Mastering", 10, "Mix the song first, then run mastering checks.", items, metrics)

    # Audition the first vocal entry or, on instrumentals, the first playing clip.
    sr = project.sr
    vocs = V.audible_lanes(project, "vocal")
    if vocs:
        v0 = min(c.start for t in vocs for c in t.clips if not c.muted)
        v1 = max(c.end for t in vocs for c in t.clips if not c.muted)
        win_start = max(0, v0)
        win_end = min(project.length, max(win_start + sr * 4, min(v1, win_start + sr * 45)))
    else:
        win_start = min(c.start for c in active)
        win_end = min(project.length, win_start + sr * 30)

    mix = project.mixdown(win_start, win_end, master=True)
    if len(mix) < sr // 2 or float(np.max(np.abs(mix))) <= 1e-5:
        items.append(CoachItem(
            "Mastering", 2, "Mixdown is silent",
            "Unmute your tracks or check fader levels before mastering.",
            action="mixer", action_label="Open Mixer",
        ))
        return PillarReport("Mastering", 25, "Mixdown produced silence.", items, metrics)

    lufs = float(analysis.integrated_lufs(mix, sr))
    tp = float(analysis.true_peak_db(mix, sr))
    corr = float(dsp.correlation(mix))
    bands = analysis.band_energies(to_mono(mix), sr)
    metrics.update(lufs=round(lufs, 1), true_peak_db=round(tp, 2), correlation=round(corr, 2), bands=bands)

    master_fx = next((e for e in project.master_fx if e["id"] == "mastering" and e.get("enabled", True)), None)
    limiter = any(e["id"] == "limiter" and e.get("enabled", True) for e in project.master_fx)
    if master_fx is None and not limiter:
        items.append(CoachItem(
            "Mastering", 1, "No final limiter enabled",
            "If this is the release master, try the Streaming preset and check the full export.",
            fix_label="Enable Streaming Master (-14 LUFS)", fix=dict(type="master_preset", mode="streaming"),
        ))

    if tp > -0.99:
        can_set = master_fx is not None and master_fx["params"].get("ceiling_db", 0) > -1.0
        items.append(CoachItem(
            "Mastering", 3 if tp >= 0 else 1, f"Check true-peak headroom ({tp:+.1f} dBTP)",
            "Leave about 1 dB for encoding. Check the last processor and remeasure after export.",
            fix_label="Set -1.0 dBTP ceiling" if can_set else "",
            fix=dict(type="master_ceiling") if can_set else None,
            metric=f"{tp:+.1f} dBTP",
        ))
    else:
        items.append(CoachItem(
            "Mastering", 0, f"True-peak headroom ({tp:+.1f} dBTP)",
            "This excerpt has headroom. Check the full export for peaks in other sections.",
            metric=f"{tp:+.1f} dBTP",
        ))

    if np.isfinite(lufs):
        quiet, hot = lufs < -17.5, lufs > -6.5
        items.append(CoachItem(
            "Mastering", 2 if hot else int(quiet), f"Auditioned {len(mix)/sr:.0f} s at {lufs:.1f} LUFS",
            ("Check for flattened drums and clipped consonants. Try less limiting." if hot else
             "Compare the full song at matched volume before raising the target." if quiet else
             "Check transitions and compare drum punch with a level-matched reference."),
            metric=f"{lufs:.1f} LUFS",
        ))

    if corr < 0.25:
        items.append(CoachItem(
            "Mastering", 2, f"Stereo phase risk (correlation {corr:+.2f})",
            "Low phase correlation means wide effects or doubles may cancel out on phones and club mono systems. "
            "Pull back stereo width or doubler mix slightly.",
            metric=f"corr {corr:+.2f}",
        ))
    else:
        items.append(CoachItem(
            "Mastering", 0, f"Solid mono compatibility (correlation {corr:+.2f})",
            "Listen in mono for any layers that drop back in other sections.",
            metric=f"{corr:+.2f}",
        ))

    exp_dir = os.path.join(project.folder, "Exports")
    has_export = os.path.isdir(exp_dir) and any(os.path.isfile(os.path.join(exp_dir, f)) for f in os.listdir(exp_dir))
    metrics["exported"] = has_export
    if not has_export:
        items.append(CoachItem(
            "Mastering", 1, "Not exported yet",
            "Export a mixdown (Ctrl+E) and audition it on phone speakers, earbuds and a car stereo before final release.",
            action="export", action_label="Export mixdown",
        ))
    else:
        items.append(CoachItem(
            "Mastering", 0, "Mixdown exported",
            "Check Exports/ and compare against a pro reference on multiple playback systems.",
        ))

    score = _score_from_items(items)
    summary = f"{lufs:.1f} LUFS · {tp:+.1f} dBTP · phase {corr:+.2f}" if np.isfinite(lufs) else "Check mix levels"
    return PillarReport("Mastering", score, summary, items, metrics)


# ------------------------------------------------------------------ main entry
def audit_song(project, progress=None) -> SongCoachReport:
    """Run a complete 5-pillar Studio Coach audit on the entire project."""
    say = progress or (lambda *_: None)
    say("Reviewing lyrics & flow…", 0.1)
    p_write = _audit_writing(project)

    say("Analysing beat & arrangement…", 0.25)
    p_prod = _audit_production(project)

    vocs = V.audible_lanes(project, "vocal")
    vocal_reports: dict[str, V.VocalReport] = {}
    for i, t in enumerate(vocs):
        frac = 0.35 + 0.35 * (i / max(len(vocs), 1))
        say(f"Listening to {t.name}…", frac)
        try:
            vocal_reports[t.id] = V.check_vocal(project, t)
        except Exception:
            pass

    say("Checking recordings & timing…", 0.72)
    p_rec = _audit_recording(project, vocal_reports)

    say("Auditing vocal, ad-lib & beat mix…", 0.82)
    p_mix = _audit_mixing(project, vocal_reports)

    say("Checking master loudness & phase…", 0.92)
    p_mast = _audit_mastering(project)

    pillars = {
        "Writing": p_write,
        "Production": p_prod,
        "Recording": p_rec,
        "Mixing": p_mix,
        "Mastering": p_mast,
    }
    overall = int(round(sum(pillars[k].score * PILLAR_WEIGHTS[k] for k in PILLARS)))

    # Determine current song stage
    has_beat = bool(p_prod.metrics.get("beat_duration_s"))
    has_vocs = bool(vocs)
    if not has_beat:
        stage = "Prep · Pick a beat"
    elif not has_vocs:
        stage = "Writing & Prep" if p_write.metrics.get("lines", 0) < 8 else "Ready to Record"
    elif p_rec.score < 65:
        stage = "Tracking & Comping"
    elif p_mix.score < 78:
        stage = "Vocal & Ad-lib Mixing"
    elif p_mast.score < 82:
        stage = "Mastering & Final Polish"
    else:
        stage = "Release-Ready"

    ck = checklist.status(project)
    top = None
    for it in SongCoachReport(project.name, overall, stage, "", pillars).top_actions(1):
        top = it
    next_priority = (
        f"{top.pillar}: {top.title}" if top is not None
        else (f"Next checklist step: {ck['next']['step'].title}" if ck.get("next") else "Song is release-ready!")
    )

    say("Studio Coach ready", 1.0)
    return SongCoachReport(
        song_name=project.name,
        overall_score=overall,
        stage_label=stage,
        next_priority=next_priority,
        pillars=pillars,
        metrics=dict(
            bpm=float(project.bpm),
            key=analysis.key_name(project.key_root, project.key_scale),
            checklist_done=ck["done"],
            checklist_total=ck["total"],
            vocal_scores={tid: r.score for tid, r in vocal_reports.items()},
        ),
    )


# ------------------------------------------------------------------ one-click fixes & workflow automation
def setup_vocal_stack(project) -> str:
    """Ensure a complete studio rap vocal layout: Beat, Lead, Double L/R, Ad-libs L/R, Hook + shared sends."""
    added = []
    if not project.beat_tracks():
        project.add_track("Beat", "beat", "Beat")
        added.append("Beat")

    def has_role(role, min_count=1):
        return sum(1 for t in project.vocal_tracks() if t.role == role) >= min_count

    specs = [
        ("Lead Vocal", "Lead", 0.0, 0.0, "Pro Rap Lead (radio-ready)", {"reverb": -16.0, "delay": -24.0}),
        ("Hook", "Hook", -0.5, 0.0, "Hook / Chorus", {"reverb": -14.0, "delay": -18.0}),
        ("Double L", "Double", -7.5, -0.35, "Doubles / Stacks", {"reverb": -12.0, "delay": -60.0}),
        ("Double R", "Double", -7.5, 0.35, "Doubles / Stacks", {"reverb": -12.0, "delay": -60.0}),
        ("Ad-libs L", "Ad-lib", -9.5, -0.55, "Ad-libs", {"reverb": -10.0, "delay": -8.0}),
        ("Ad-libs R", "Ad-lib", -9.5, 0.55, "Ad-libs", {"reverb": -10.0, "delay": -8.0}),
    ]
    existing_names = {t.name.lower() for t in project.tracks}
    role_counts = {}
    for t in project.vocal_tracks():
        role_counts[t.role] = role_counts.get(t.role, 0) + 1

    want_counts = {"Lead": 1, "Hook": 1, "Double": 2, "Ad-lib": 2}
    for name, role, vol, pan, style, sends in specs:
        if role_counts.get(role, 0) >= want_counts[role]:
            continue
        if name.lower() in existing_names:
            continue
        t = project.add_track(name, "vocal", role)
        t.volume_db = vol
        t.pan = pan
        t.fx = presets.style_chain(style)
        t.sends = dict(sends)
        role_counts[role] = role_counts.get(role, 0) + 1
        added.append(name)

    setup_shared_sends(project, only_if_off=True)
    project.dirty = True
    if not added:
        return "Studio vocal stack is already in place (sends refreshed)"
    return f"Added {len(added)} track(s): {', '.join(added)}"


def setup_shared_sends(project, only_if_off: bool = False) -> str:
    """Configure BPM-synced Reverb & Delay return buses and role-balanced sends on all vocal tracks."""
    bpm = float(project.bpm or 90.0)
    beat_s = 60.0 / max(bpm, 40.0)
    rev_fx = project.sends["reverb"]["fx"]
    if rev_fx and rev_fx[0]["id"] == "reverb":
        rev_fx[0]["params"]["decay_s"] = float(np.clip(beat_s * 2.0, 0.8, 2.4))
        rev_fx[0]["params"]["predelay_ms"] = float(np.clip(beat_s / 16 * 1000, 15.0, 50.0))
        rev_fx[0]["params"]["duck"] = 30.0
    dly_fx = project.sends["delay"]["fx"]
    if dly_fx and dly_fx[0]["id"] == "delay":
        dly_fx[0]["params"].update(sync=True, division="1/4", ping_pong=True, feedback=28.0, duck=45.0)

    role_sends = {
        "Lead": {"reverb": -16.0, "delay": -24.0},
        "Hook": {"reverb": -13.0, "delay": -16.0},
        "Double": {"reverb": -12.0, "delay": -60.0},
        "Harmony": {"reverb": -10.0, "delay": -18.0},
        "Ad-lib": {"reverb": -10.0, "delay": -8.0},
    }
    touched = 0
    for t in project.vocal_tracks():
        targets = role_sends.get(t.role, {"reverb": -14.0, "delay": -60.0})
        t.sends = dict(t.sends or {"reverb": -60.0, "delay": -60.0})
        for bus, db in targets.items():
            if t.send_automation.get(bus):
                continue
            if only_if_off and t.sends.get(bus, -60.0) > -59.5:
                continue
            t.sends[bus] = db
        touched += 1
    project.dirty = True
    return f"Configured studio Reverb & Delay buses for {touched} vocal track(s)"


def blend_layers_around_lead(project) -> str:
    """Carve, pan, level and add space to Doubles, Ad-libs and Harmonies so they frame the Lead cleanly."""
    vocs = project.vocal_tracks()
    leads = [t for t in vocs if t.role in ("Lead", "Hook")]
    lead_ref_db = leads[0].volume_db if leads else 0.0
    for lt in leads:
        if abs(lt.pan) > 0.05:
            lt.pan = 0.0

    # Measure active lead LUFS if audio exists so backing layers can be loudness-matched against it
    lead_lufs = None
    lead_with_clips = next((t for t in leads if t.role == "Lead" and t.clips),
                           next((t for t in leads if t.clips), None))
    if lead_with_clips is not None:
        _, la = project.track_audio(lead_with_clips)
        if len(la):
            val = _active_lufs(to_mono(la) * float(dsp.db_to_lin(lead_with_clips.volume_db)), project.sr)
            if val > -70:
                lead_lufs = val

    role_groups: dict[str, list] = {}
    for t in vocs:
        if t.role in ("Double", "Ad-lib", "Harmony"):
            role_groups.setdefault(t.role, []).append(t)

    changed = []
    pan_spread = {"Double": 0.35, "Harmony": 0.45, "Ad-lib": 0.60}
    rel_target = {"Double": -7.0, "Harmony": -8.5, "Ad-lib": -9.5}
    hpf_target = {"Double": 180.0, "Harmony": 160.0, "Ad-lib": 200.0}

    for role, tracks in role_groups.items():
        spread = pan_spread[role]
        for idx, t in enumerate(tracks):
            # Alternate Left / Right across tracks of the same role
            sign = -1.0 if idx % 2 == 0 else 1.0
            if len(tracks) == 1 and role == "Ad-lib":
                sign = 1.0
            t.pan = round(sign * spread, 2)

            # Ensure HPF + mud cut so backing layers never cloud the lead's chest tone
            if not t.fx:
                t.fx = presets.style_chain(presets.ROLE_STYLE.get(role, "Doubles / Stacks"))
            eq = next((e for e in t.fx if e["id"] == "eq" and e.get("enabled", True)
                       and e["params"].get("bands") is None), None)
            if eq is None:
                eq = new_instance("eq", hpf_on=True, hpf_freq=hpf_target[role], mud_freq=300.0, mud_gain=-3.5,
                                  nasal_gain=0.0, presence_gain=0.0, air_gain=0.0)
                t.fx.insert(0, eq)
            else:
                eq["enabled"] = True
                eq["params"]["hpf_on"] = True
                eq["params"]["hpf_freq"] = max(float(eq["params"].get("hpf_freq", 0.0)), hpf_target[role])
                eq["params"]["mud_gain"] = min(float(eq["params"].get("mud_gain", 0.0)), -3.0)

            # Level relative to Lead (LUFS-guided if audio present, otherwise fader offset)
            if lead_lufs is not None and t.clips:
                _, oa = project.track_audio(t)
                if len(oa):
                    cur_lufs = _active_lufs(to_mono(oa) * float(dsp.db_to_lin(t.volume_db)), project.sr)
                    if cur_lufs > -70:
                        desired = lead_lufs + rel_target[role]
                        t.volume_db = float(np.clip(t.volume_db + (desired - cur_lufs), -24.0, 6.0))
                    else:
                        t.volume_db = float(np.clip(lead_ref_db + rel_target[role], -24.0, 6.0))
            else:
                t.volume_db = float(np.clip(lead_ref_db + rel_target[role], -24.0, 6.0))

            # Space sends
            t.sends = dict(t.sends or {"reverb": -60.0, "delay": -60.0})
            if not t.send_automation.get("reverb"):
                t.sends["reverb"] = -10.0 if role == "Ad-lib" else -12.0
            if role == "Ad-lib" and not t.send_automation.get("delay"):
                t.sends["delay"] = -8.0

            project.invalidate(t)
            changed.append(t.name)

    setup_shared_sends(project, only_if_off=True)
    project.dirty = True
    if not changed:
        return "No double, ad-lib or harmony tracks to blend"
    return f"Blended {len(changed)} layer(s) around lead ({', '.join(changed)})"


def apply_master_preset(project, mode: str = "streaming") -> str:
    """Configure the Master bus mastering effect for streaming (-14 LUFS) or loud rap (-10 LUFS)."""
    target = -10.0 if mode == "loud" else -14.0
    masters = [e for e in project.master_fx if e["id"] == "mastering"]
    inst = next((e for e in masters if e.get("enabled", True)), masters[0] if masters else None)
    if inst is None:
        inst = new_instance("mastering")
        project.master_fx.append(inst)
    inst["enabled"] = True
    inst["params"].update(target_lufs=target, ceiling_db=-1.0)
    project.dirty = True
    label = "Loud Rap (-10 LUFS, -1 dBTP)" if mode == "loud" else "Streaming (-14 LUFS, -1 dBTP)"
    return f"Master bus set to {label}"


def create_song_markers(project) -> str:
    """Place section markers on the timeline from lyric sections (or a standard rap arrangement grid)."""
    bar_s = project.samples_per_beat() * project.time_sig
    offset = int(round(project.beat_offset_s * project.sr))
    existing = {m.name.lower() for m in project.markers}
    added = 0

    lyr = project.lyrics or {}
    text = (lyr.get("text") or "").strip()
    if text:
        sheet = L.parse(text, float(lyr.get("start_bar") or 1.0), float(lyr.get("bars_per_line") or 1.0),
                        lyr.get("timings", {}), lyr.get("section_bars", {}))
        timed = L.line_times(sheet, project)
        for name, first_idx in sheet.sections:
            if name.lower() in existing:
                continue
            hit = next((start for start, _, ln in timed if ln.index > first_idx), None)
            if hit is not None:
                project.markers.append(Marker(int(max(0, hit)), name, "section"))
                existing.add(name.lower())
                added += 1

    if added == 0:
        # Standard 4/8/16-bar rap arrangement skeleton
        layout = [(0, "Intro"), (4, "Verse 1"), (20, "Hook"), (28, "Verse 2"), (44, "Hook 2"), (52, "Outro")]
        max_len = max(project.length, int(offset + 56 * bar_s))
        for bar_idx, name in layout:
            pos = int(max(0, offset + bar_idx * bar_s))
            if pos < max_len and name.lower() not in existing:
                project.markers.append(Marker(pos, name, "section"))
                existing.add(name.lower())
                added += 1

    project.markers.sort(key=lambda m: m.pos)
    project.dirty = True
    return f"Added {added} section marker(s) to the timeline" if added else "Section markers already present"


def apply_coach_fix(project, fix: dict) -> tuple[str, list[str], str]:
    """Execute a Studio Coach fix on the project model.
    Returns (message, modified_track_ids, special_signal) where special_signal is '', '__send__', or '__master__'."""
    kind = fix.get("type", "")
    if kind == "coach_faders":
        tracks = current_faders(project, fix)
        if not tracks:
            return "", [], ""
        for t in tracks:
            t.volume_db += fix["delta"]
        project.dirty = True
        return f"Moved {len(tracks)} fader(s) by {fix['delta']:+g} dB", [t.id for t in tracks], ""
    if kind == "vocal_fix":
        t = project.track(fix["track_id"])
        if t is None:
            return "", [], ""
        inner = fix["inner"]
        msg = V.apply_fix(project, t, inner)
        if inner["type"] in ("nudge", "clip_gain"):
            project.invalidate(t)
        ids = [t.id] + ([inner["track"]] if inner.get("track") else [])
        special = "__send__" if inner["type"] == "send" else ""
        return msg, ids, special
    if kind == "setup_vocal_stack":
        return setup_vocal_stack(project), [t.id for t in project.vocal_tracks()], "__send__"
    if kind == "blend_layers":
        return blend_layers_around_lead(project), [t.id for t in project.vocal_tracks()], "__send__"
    if kind == "shared_sends":
        return setup_shared_sends(project), [t.id for t in project.vocal_tracks()], "__send__"
    if kind == "master_ceiling":
        master = next((e for e in project.master_fx if e["id"] == "mastering" and e.get("enabled", True)), None)
        if master is None or master["params"].get("ceiling_db", 0) <= -1.0:
            return "", [], ""
        master["params"]["ceiling_db"] = -1.0
        project.dirty = True
        return "Master ceiling set to -1 dBTP", [], "__master__"
    if kind == "master_preset":
        return apply_master_preset(project, fix.get("mode", "streaming")), [], "__master__"
    if kind == "section_markers":
        return create_song_markers(project), [], ""
    if kind == "studio_polish":
        return studio_polish(project), [t.id for t in project.vocal_tracks()], "__send__"
    return "", [], ""


def studio_polish(project) -> str:
    """One-click studio polish: blend layers around lead, wire ducked Reverb/Delay sends,
    add phrase-ending delay throws on Lead, add section markers if missing, and enable Mastering."""
    from . import vocal_throws

    done = []
    if any(t.role in ("Double", "Ad-lib", "Harmony") for t in project.vocal_tracks()):
        blend_layers_around_lead(project)
        done.append("blended layers L/R")
    setup_shared_sends(project)
    done.append("wired ducked Reverb/Delay sends")

    lead = next((t for t in project.vocal_tracks() if t.role == "Lead" and t.clips), None)
    if lead is not None:
        added_throws = vocal_throws.auto_detect_throws(project, lead, kind="delay", amount_db=-10.5)
        if added_throws:
            done.append(f"+{len(added_throws)} phrase delay throw{'s' if len(added_throws) != 1 else ''}")

    if not project.markers:
        create_song_markers(project)
        done.append("added section markers")

    if not any(e["id"] in ("mastering", "limiter") and e.get("enabled", True) for e in project.master_fx):
        apply_master_preset(project, "loud")
        done.append("enabled -10 LUFS master")

    project.dirty = True
    return "Studio Polish: " + ", ".join(done)


# ------------------------------------------------------------------ interactive offline Q&A coach
# A fader request must describe one complete, relative move. Never turn
# an incidental word in a longer request into a project edit.
_FADER_ROLE = {
    "lead": "Lead", "lead vocal": "Lead", "lead vocals": "Lead", "hook": "Hook", "hook vocal": "Hook",
    "double": "Double", "doubles": "Double", "ad lib": "Ad-lib", "ad libs": "Ad-lib",
    "harmony": "Harmony", "harmonies": "Harmony", "beat": "Beat", "instrumental": "Beat",
    "vocal": "vocal", "vocals": "vocal", "voice": "vocal",
}


def _level_request(q):
    m = re.fullmatch(
        r"(?:(?:can|could|would) you |i want (?:to )?)?(?:please )?"
        r"(?:(raise|lower|turn|bring|pull|make|take|bump) )?(?:(up|down) )?"
        rf"(?:both |all )?(?:the |my |our )?({'|'.join(_FADER_ROLE)})(?: volume| fader| level)?"
        r"(?:(?: is| are| sounds?| feels?)? (up|down|louder|softer|quieter|too loud|too quiet))?"
        r"(?: (?:by )?(\d+(?:\.\d+)?) ?db)?(?: please)?[?.!]*", q)
    if not m:
        return
    verb, before, noun, after, db = m.groups()
    role = _FADER_ROLE.get(noun)
    moves = [v for v in (before, after, verb if verb in ("raise", "lower") else None) if v]
    if role and len(moves) == 1:
        amount = float(db or 1.5)
        return role, (amount if moves[0] in ("up", "louder", "raise", "too quiet") else -amount)


def _fader_targets(project, role):
    return [t for t in V.audible_lanes(project, "beat" if role == "Beat" else "vocal")
            if not t.mute and (role in ("Beat", "vocal") or t.role == role)]


def current_faders(project, fix):
    """Recheck all members and their gains before undo capture and again at commit."""
    tracks = _fader_targets(project, fix["role"])
    delta = fix["delta"]
    if (0.1 <= abs(delta) <= 3 and {t.id: t.volume_db for t in tracks} == fix["before"]
            and all(-60 <= t.volume_db + delta <= 12 for t in tracks)):
        return tracks
    return []


def ask_coach(project, question: str, report: SongCoachReport | None = None) -> dict:
    """Answer a creator's writing, recording, mixing or mastering question using their live project context.
    Returns dict(title, answer, steps, fix_label, fix, action, action_label)."""
    q = " ".join((question or "").strip().lower().replace("’", "'").split())
    q = re.sub(r"\bad[-‑ ]?lib(s?)\b", r"ad lib\1", q)
    key = analysis.key_name(project.key_root, project.key_scale)
    bpm = float(project.bpm or 90.0)
    beat_ms = 60000.0 / max(bpm, 40.0)
    vocs = V.audible_lanes(project, "vocal")
    leads = [t for t in vocs if t.role in ("Lead", "Hook")]
    layers = [t for t in vocs if t.role in ("Double", "Ad-lib", "Harmony")]

    pk = report.pillars["Production"].metrics.get("pocket") if report and report.pillars.get("Production") else {}
    mix = report.pillars["Mixing"].metrics if report and report.pillars.get("Mixing") else {}

    def resp(title, answer, steps, fix_label="", fix=None, action="", action_label=""):
        return dict(title=title, answer=answer, steps=steps, fix_label=fix_label, fix=fix,
                    action=action, action_label=action_label)

    def _has(*terms):
        return any(re.search(rf"\b{re.escape(w)}", q) for w in terms)

    # Only a full, unambiguous command can change the faders. Keep the
    # review, choice of tool and the actual Apply step separate.
    request = _level_request(q)
    if request:
        role, delta = request
        tracks = _fader_targets(project, role)
        names = ", ".join(t.name for t in tracks)
        faders = dict(type="coach_faders", role=role, delta=delta,
                      before={t.id: t.volume_db for t in tracks})
        if not tracks:
            problem = f"No audible {role} clips. Check track roles, mute, solo and clip mute."
        elif len(tracks) > 1 and not (len(tracks) <= 6 and re.search(r"\b(?:doubles|harmonies|ad libs)\b", q)):
            problem = f"More than one {role} track is playing. Choose a specific fader in Mixer."
        elif not current_faders(project, faders):
            problem = "Try one relative move from 0.1 to 3 dB within the fader range."
        else:
            change = (f"{tracks[0].volume_db:+g} to {tracks[0].volume_db + delta:+g} dB"
                      if len(tracks) == 1 else f"{delta:+g} dB on each of {len(tracks)} tracks")
            return resp(f"Adjust {role} level", f"{names} · {change}.",
                        ["Only the listed faders move. Automation, inserts and send settings stay in place.",
                         "Loop a busy line and compare with Ctrl+Z."],
                        f"Apply {delta:+g} dB", faders, "mixer", "Open Mixer")
        return resp("Check the faders", problem, ["Try “lower my doubles by 2 dB” or “lead up 1 dB”."],
                    action="mixer", action_label="Open Mixer")

    # Reuse the same offline writer as Lyrics. Preview only, with no edits
    # or assumptions that imported audio has a usable beat map.
    new_beat = re.search(r"\b(?:make|create|produce|build|generate|write|compose) (?:me )?(?:a |an )?"
                         r"(?:(?!(?:bars?|lines?|verse|hook|lyrics?|vocals?|voice|lead|over|on|to)\b)\w+ ){0,3}"
                         r"(?:beat|instrumental)\b", q)
    if not new_beat and (
            _has("write", "writing", "lyric", "rhyme", "flow", "draft", "stuck", "give me a verse", "give me a hook")
            or re.search(r"\b(?:a|one|another|next|two|some) (?:bars?|lines?)\b", q)
            or q in ("hook", "verse", "bar", "bars", "lyric")):
        from .beatgen import flow_coach
        part = "Hook" if _has("hook", "chorus") else "Verse"
        about = re.search(r"\babout (.+?)(?: over (?:this|the|my) beat)?[?.!]*$", question, re.I)
        idea = about[1].strip() if about else str((project.lyrics or {}).get("concept") or "").strip()
        chart = flow_coach.project_map(project)
        pair = flow_coach.suggest(chart, concept=idea, material="idea" if idea else "", section=part,
                                  bpm=None if chart else bpm, bars_per_line=1)
        if pair["blocked"]:
            return resp(f"{part} idea", pair["blocked"], ["In Lyrics, open Director and choose My idea."],
                        action="lyrics", action_label="Open Lyrics")
        return resp(
            f"{part} starter · {pair['bpm']:g} BPM", "\n".join(pair["lines"]),
            [pair["cue"], pair["note"],
             "In Lyrics, open Director. Try My idea with a phrase or My line for a reply to your current line."],
            action="lyrics", action_label="Open Lyrics",
        )

    mentions_voice = _has("lead", "voice", "vocal", "ad lib", "double", "harmon", "sing", "rap over")
    beat = _has("beat", "instrumental", "kick", "snare", "808", "drums", "hi-hat", "hihat")
    master = _has("master", "lufs", "export", "streaming", "spotify", "true peak", "finish the song")
    if beat and not (mentions_voice or master) and _has(
            "mix", "balance", "improve", "fix", "check", "mask", "mud", "punch", "bass",
            "louder", "quieter", "too loud"):
        return resp(
            "Check the instrumental mix",
            "With an editable take, open Beat Maker and expand Beat Director. Select the passage and use Check mix.",
            ["Use Hear A/B to compare the proposed move. Apply only if the groove or melody is clearer.",
             "For a stereo backing in Mixer, try “beat down 1 dB”. Its kick and bass share that fader."],
            action="beatmaker", action_label="Open Beat Maker",
        )

    protected = re.search(r"\b(?:no|never|not|without|avoid|don'?t)\b", q)
    if master:
        return resp(
            "Check the master",
            "Replay the loudest hook against a quieter verse. Watch the peak meter and compare at matched level.",
            ["Choose a LUFS target in Master and listen for lost kick attack or distortion on the loudest line.",
             "Use the REF button for a level-matched comparison. Check the exported WAV in mono too."],
            action="export", action_label="Export Mixdown",
        )
    if new_beat or _has("beat director", "beat maker"):
        return resp(
            "Plan a beat around your vocal",
            "In Beat Maker, choose Leave room in Beat Director to keep the verses open.",
            [
                "Try “dark trap at 140 BPM, sparse verses and a big piano hook”.",
                "Audition the result under a verse before changing the vocal chain.",
            ],
            action="beatmaker", action_label="Open Beat Maker",
        )

    # Prioritize advice by track ID. Two lanes can share a name. Only
    # recommend the existing audit's local fixes, never a stack-wide recipe.
    layer_roles = [role for role, hint in (("Double", "double"), ("Ad-lib", "ad lib"), ("Harmony", "harmon"))
                   if _has(hint)]
    backing = bool(layer_roles) or _has("stack", "layer", "backing vocal")
    if backing:
        focus = [t for t in layers if not layer_roles or t.role in layer_roles]
    elif _has("hook") and not _has("lead"):
        focus = [t for t in leads if t.role == "Hook"]
    else:
        focus = [t for t in leads if t.role == "Lead"] or ([] if _has("lead") else leads)
    focus_ids = {t.id for t in focus}
    issues = sorted([i for i in report.all_items() if i.track_id in focus_ids and i.severity > 0],
                    key=lambda i: (-i.severity, i.track_id not in mix.get("layer_steps", {}) or
                                   (i.fix or {}).get("type") != "blend_layers")) if report else []
    if _has("compress", "dynamics", "uneven"):
        spread = next((i.metric for i in issues if (i.fix or {}).get("inner", {}).get("type") == "compress"), "")
        return resp(
            "Control the loudest words",
            (f"The audit found a {spread} spread. " if spread else "") +
            "Compare a loud and soft word on the same track before adding compression.",
            ["Select that track in FX. Start at 2:1 and aim for 2–3 dB of reduction on the strongest words.",
             "Match the bypass level. If consonants disappear, slow the attack. Ride one stray word by hand."],
            action="fx", action_label="Open FX Rack",
        )

    if _has("record", "mic", "clip", "noise", "breath", "take", "pop filter", "plosive") or re.search(
            r"\bcomp(?:ing)?\b", q):
        return resp(
            "Getting Clean Studio Recordings at the Mic",
            "Great mixes start with a clean recording: no clipping, low room noise and confident delivery.",
            [
                "Set your interface preamp so your loudest shout peaks between -10 and -6 dBFS (never red / 0 dB).",
                "Stand 4–6 inches from the mic with a pop filter, angled slightly off-axis to cut P/B pops and sharp esses.",
                "Record 3–4 full loop passes of each section, then open Take Coach to level-match A/B and comp the best lines.",
                "Use the Breaths tab to pull breaths down 8–12 dB (keeping natural rhythm) before heavy compression.",
            ],
            action="take_coach", action_label="Open Take Coach",
        )

    if _has("mud", "boxy", "boomy", "muffled", "unclear"):
        return resp(
            "Cleaning Up Muddy / Boxy Vocals",
            (f"The audited beat has a low-mid peak near {pk['mud_hz']:.0f} Hz. Check that area against the voice."
             if pk and pk.get("mud_hz") else "Start by checking the 200–450 Hz region during a crowded phrase."),
            [
                "Compare a line alone and with the beat. If the issue starts with the beat, check the backing first.",
                "Try a broad 1–2 dB cut in the crowded range and bypass the EQ at matched volume.",
                "Back off if the voice loses body. High-pass only as far as needed to remove rumble.",
            ],
            action="fx", action_label="Open FX Rack",
        )

    if _has("harsh", "sibilan", "sharp", "esses", "de-ess", "deess", "bright", "thin", "pierc"):
        return resp(
            "Taming Harshness & Sharp 'S' Sounds",
            "Compression and air boosts bring up 5–9 kHz sibilance and 2.5–4 kHz bite. De-essing after compression fixes it cleanly.",
            [
                "Place De-Esser AFTER your main compressor (target 5.5–7.5 kHz, 4–6 dB max reduction — don't over-do it or it sounds like a lisp).",
                "Check 2.5–4 kHz on your EQ: if the mic is already bright, keep presence boosts gentle (+1 to +2 dB) or use Dynamic EQ.",
                "Warm up a thin mic with Tape Saturation (20–30% mix) and a tiny +1 dB low shelf around 180 Hz on the Lead.",
            ],
            action="fx", action_label="Open FX Rack",
        )

    if _has("reverb", "delay", "space", "echo", "dry", "throw", "wet"):
        return resp(
            f"Dialing In Studio Space at {bpm:.0f} BPM",
            f"Locking time-based FX to {bpm:.0f} BPM keeps the groove tight: 1/4 note = {beat_ms:.0f} ms, "
            f"1/8 note = {beat_ms / 2:.0f} ms, 1/16 note = {beat_ms / 4:.0f} ms.",
            [
                "Keep the Lead mostly dry and upfront: send around -16 dB to the shared Reverb bus with 25–40 ms pre-delay.",
                f"For width without wash, use a subtle mono slap delay (90–110 ms) or quiet 1/4-note delay ({beat_ms:.0f} ms) on the Lead.",
                "Send Doubles (-12 dB) and Ad-libs (-10 dB rev / -8 dB delay) wetter so they sit physically behind the Lead.",
                "Select the last word of a bar and use Vocal > Delay throw on selection for radio-style echoes.",
            ],
            action="mixer", action_label="Open Mixer",
        )

    if _has("tune", "pitch", "auto-tune", "autotune", "key", "melod", "off key"):
        return resp(
            f"Studio Auto-Tune & Pitch Setup ({key})",
            f"Your project is currently set to {key} at A4 = {project.a4:.1f} Hz. Matching the beat's exact A4 tuning "
            "is crucial — many beats are slightly sharp or flat of 440 Hz.",
            [
                "Make sure Auto-Match > Listen to beat has run so Key, Scale and A4 Hz are locked.",
                "Natural rap: Retune 40–60 ms, Humanize 30%, Flex-Tune 25–30 cents.",
                "Melodic rap (Juice/Roddy style): Retune 12–20 ms, Humanize 15–25%, Flex-Tune 10 cents.",
                "Hard Trap (Travis/T-Pain style): Retune 0–5 ms, Humanize 0%, Flex-Tune 0 cents.",
                "For one stray flat note, fix just that word in the Pitch / Key editor instead of cranking retune speed.",
            ],
            action="pitch", action_label="Open Pitch / Key",
        )

    if _has("pan", "wide", "stereo"):
        return resp("Check width in mono", "Start with the lead in the centre.",
                    ["Try two different double takes 30% left and right. Compare with the lead in mono.",
                     "A second copy of the same recording usually just makes it louder."],
                    action="mixer", action_label="Open Mixer")

    if re.search(r"\b(?:louder|quieter|raise|lower|softer|turn up|down|too loud|too quiet)\b|\d\s*db\b", q):
        return resp("Choose one level move", "I can propose a small relative move on one vocal role or the beat.",
                    ["Try “lower doubles by 1 dB”, “beat down 2 dB” or “lead up 1 dB”.",
                     "For a single named track or a change in one section, use Mixer or automation."],
                    action="mixer", action_label="Open Mixer")

    if not backing and (beat or _has("buried", "cut through", "sit", "blend", "mask", "loud enough", "vocal level")):
        gap, presence = mix.get("vocal_vs_beat_lu"), mix.get("presence_gap")
        if gap is None:
            return resp(
                "Check the lead against the beat",
                "Run Audit full song with the lead and instrumental playing together.",
                ["Check clip placement, mute and solo. The comparison needs at least a second of vocal audio.",
                 "Loop one busy line. Start with its fader and listen for the ends of words before adding EQ."],
                action="mixer" if report else "audit", action_label="Open Mixer" if report else "Audit full song",
            )
        detail = f"Last audit across {mix.get('overlap_s', 0):.1f} s of shared phrases in mono. Lead or hook vs beat {gap:+.1f} LU."
        if presence is not None:
            detail += f" In 2–5 kHz the difference was {presence:+.1f} dB."
        move = "Keep the fader steady and compare a consonant-heavy line with the backing muted."
        if abs(gap) > 3:
            move = ("Raise" if gap < 0 else "Lower") + " the lead by 1–3 dB and listen again before touching EQ."
        elif presence is not None and presence < -3 and presence < gap - 2:
            move = "Check the instrument competing with consonants. Try a slight 2–5 kHz dip there while the words play."
        fader = next((i for i in issues if (i.fix or {}).get("inner", {}).get("type") == "volume"), None)
        if fader and not protected and abs(gap) > 3 and len(leads) == 1:
            return resp("Lead and beat balance", detail, [move, "Loop the same phrase and compare with Ctrl+Z."],
                        fader.fix_label, fader.fix, "mixer", "Open Mixer")
        return resp(
            "Lead and beat balance", detail,
            [move, "Compare the same phrase in stereo and mono, then audit the result."],
            action="mixer", action_label="Open Mixer",
        )

    if backing or mentions_voice or _has("hook", "mix", "pan", "wide"):
        title = "Ad-libs & doubles" if backing else ("Hook vocal" if _has("hook") else "Lead vocal")
        if len(layer_roles) == 1:
            title = {"Double": "Doubles", "Ad-lib": "Ad-libs", "Harmony": "Harmonies"}[layer_roles[0]]
        elif len(focus) == 1 and not backing:
            title = focus[0].role
        if not focus:
            return resp(
                f"{title} · find the vocal first",
                "I found no matching active vocal clips. Check track roles, solo and mute in Mixer.",
                ["Add a vocal or enable a take before asking for a measured change."],
                action="mixer", action_label="Open Mixer",
            )
        if not report:
            return resp(
                f"{title} · listen first",
                f"{len(focus)} matching vocal track(s). Audit the mix for a suggestion tied to your recordings.",
                [("Listen for doubles covering the lead. Try ad-libs at the ends of lines." if backing else
                  "Loop a line with the beat playing. Listen to where the last syllables disappear."),
                 "For a direct move try “lead up 1 dB” or “ad libs down 2 dB”."],
                action="audit", action_label="Audit full song",
            )
        if issues:
            issue = issues[0]
            track = project.track(issue.track_id)
            fix = issue.fix or {}
            label = issue.fix_label
            delta = mix.get("layer_steps", {}).get(track.id)
            if delta and fix.get("type") == "blend_layers" and -60 <= track.volume_db + delta <= 12:
                fix = dict(type="vocal_fix", track_id=track.id, inner=dict(type="volume", db=track.volume_db + delta))
                label = f"Try {delta:+g} dB on this track"
            inner = fix.get("inner", {})
            suitable = (inner.get("type") in ("pan", "volume") or
                        (not track.fx_bypass and (inner.get("type") == "eq" or inner.get("fx") == "deesser")))
            if protected or fix.get("type") != "vocal_fix" or fix.get("track_id") != track.id or not suitable:
                fix = None
            return resp(
                f"{title} · {issue.title}", issue.detail,
                [f"Check {track.name} on a busy phrase with all the other parts playing.",
                 "Compare one change at a time with Ctrl+Z. Audit again after changing the mix."],
                label if fix else "", fix, "mixer", "Open Mixer",
            )
        return resp(f"{title} · check the phrasing", "No track-specific issue came up for these lanes.",
                    ["Listen to the strongest line in mono and stereo.",
                     "Keep the lead clear, with backing parts emphasizing only the words that need it."],
                    action="mixer", action_label="Open Mixer")

    # Default holistic roadmap answer
    next_msg = report.next_priority if report else "Run a full song audit to see your highest-impact next step."
    return resp(
        f"Your Song Roadmap ({project.name})",
        f"Current session: {key} · {bpm:.0f} BPM · {len(vocs)} active vocal track(s). Priority right now: {next_msg}.",
        [
            "1. Write: Lock concept + hook + 2 verses in Lyrics, check Flow score, and tap-sync for the Teleprompter.",
            "2. Track: Record 2–3 loop passes of Lead, then punch Doubles on key words and Ad-libs in bar gaps.",
            "3. Clean & Tune: Tame breaths (Breaths tab), align doubles (Vocal > Align vocal stack), lock Pitch / Key.",
            "4. Mix: Run Auto-Match (Ctrl+M), blend Doubles & Ad-libs L/R around Lead, and wire shared Reverb/Delay sends.",
            "5. Finish: Compare against a Reference track (REF), set Master target (-14 or -10 LUFS), and export (Ctrl+E).",
        ],
        action="audit", action_label="Audit full song",
    )


# ------------------------------------------------------------------ Song Builder & Ad-lib Cue Coach
SONG_VIBES = {
    "Modern Trap": dict(
        bpm=140.0, style="Pro Rap Lead (radio-ready)", template="modern_rap",
        adlib_calls=["yeah!", "let's go!", "uh!", "facts!", "skrrt!", "ayy!"],
        pocket_tip="Leave half-bar pockets on bars 4 & 8 for wide ping-pong ad-libs and 1/4-note delay throws.",
    ),
    "Melodic Rap / R&B": dict(
        bpm=128.0, style="Melodic Rap", template="melodic_rnb",
        adlib_calls=["ooh!", "yeah-yeah", "mmm", "stay with me", "woah!"],
        pocket_tip="Hold the last note of each hook line; stack soft harmonies ±45% L/R behind the centre lead.",
    ),
    "Drill / Aggressive": dict(
        bpm=142.0, style="Drill / Aggressive", template="modern_rap",
        adlib_calls=["grrt!", "bow!", "look!", "facts!", "what!"],
        pocket_tip="Keep the lead tight and dry with fast 6:1 compression; punch doubles on every rhyme word.",
    ),
    "Boom Bap / Lyrical": dict(
        bpm=92.0, style="Boom Bap / Old School", template="boom_bap",
        adlib_calls=["uh!", "yo!", "check it", "word!", "c'mon!"],
        pocket_tip="Aim for 10–13 syllables per bar with internal rhymes; double only the hardest punchlines.",
    ),
    "Hard Auto-Tune (Trap)": dict(
        bpm=136.0, style="Hard Auto-Tune (Trap)", template="modern_rap",
        adlib_calls=["yeah!", "it's lit!", "straight up!", "oh!", "alright!"],
        pocket_tip="Lock SIB Tune to the beat's exact A4 tuning, set 0–5 ms retune, and send ad-libs heavy into delay + reverb.",
    ),
}

SONG_STRUCTURES = {
    "Hook-First Radio (Intro · Hook · V1 · Hook · V2 · Hook · Outro)": [
        ("Intro", 4), ("Hook", 8), ("Verse 1", 16), ("Hook", 8), ("Verse 2", 16), ("Hook", 8), ("Outro", 4),
    ],
    "Classic 2-Verse (Intro · V1 · Hook · V2 · Hook · Outro)": [
        ("Intro", 4), ("Verse 1", 16), ("Hook", 8), ("Verse 2", 16), ("Hook", 8), ("Outro", 4),
    ],
    "3-Verse Storytelling (Intro · V1 · Hook · V2 · Hook · V3 · Outro)": [
        ("Intro", 4), ("Verse 1", 12), ("Hook", 8), ("Verse 2", 12), ("Hook", 8), ("Verse 3", 12), ("Outro", 4),
    ],
    "Short Banger / Reel (Intro · Hook · Verse · Hook)": [
        ("Intro", 4), ("Hook", 8), ("Verse 1", 16), ("Hook", 8),
    ],
}


def build_song_blueprint(concept: str, vibe: str = "Modern Trap",
                         structure_name: str | None = None) -> dict:
    """Generate a structured, theme-seeded lyrics blueprint, section bars, ad-lib cues, and mix recipe."""
    v = SONG_VIBES.get(vibe, SONG_VIBES["Modern Trap"])
    sname = structure_name if structure_name in SONG_STRUCTURES else next(iter(SONG_STRUCTURES))
    sections = SONG_STRUCTURES[sname]

    themes = W.detect_themes(concept or "", "")
    starters = []
    word_bank = []
    for tname, _ in themes[:2]:
        starters.extend(W.THEMES[tname]["starters"])
        word_bank.extend(W.THEMES[tname]["words"].split()[:12])
    if not starters:
        starters = list(W.THEMES["Grind"]["starters"][:3]) + list(W.THEMES["Night"]["starters"][:3])
        word_bank = W.THEMES["Grind"]["words"].split()[:12]

    lines_out = []
    section_bars = []
    cur_bar = 0
    si = 0
    for sec_name, n_bars in sections:
        section_bars.append((cur_bar, sec_name))
        lines_out.append(f"[{sec_name}]")
        low = sec_name.lower()
        if "intro" in low:
            lines_out.append(f"({v['adlib_calls'][0]}  {v['adlib_calls'][1]}  — set the energy over {n_bars} bars)")
        elif "outro" in low:
            lines_out.append(f"({v['adlib_calls'][0]} — fade out / echo tail)")
        elif "hook" in low:
            h1 = starters[0] + " …"
            h2 = starters[min(1, len(starters) - 1)] + " …"
            lines_out.append(h1)
            lines_out.append(h2)
            lines_out.append(f"{h1}  ({v['adlib_calls'][0]})")
            lines_out.append(f"{h2}  ({v['adlib_calls'][1]})")
        else:
            # Verse: give 2 seeded openers + structured bar placeholders in 4-bar blocks
            for b in range(min(4, n_bars // 4)):
                if b == 0 and si < len(starters):
                    lines_out.append(starters[si % len(starters)] + " …")
                    si += 1
                else:
                    lines_out.append(f"(bar {b * 4 + 1}–{b * 4 + 4}: build the story — double the bar-{b * 4 + 4} punchline)")
        lines_out.append("")
        cur_bar += n_bars

    return dict(
        vibe=vibe,
        structure=sname,
        recommended_bpm=v["bpm"],
        vocal_style=v["style"],
        pocket_tip=v["pocket_tip"],
        themes=[t for t, _ in themes],
        word_bank=word_bank[:20],
        adlib_calls=list(v["adlib_calls"]),
        section_bars=section_bars,
        lyrics_text="\n".join(lines_out).strip() + "\n",
    )


def suggest_adlib_cues(project, vibe: str = "Modern Trap") -> list[dict]:
    """Scan the project's lyrics and suggest concrete ad-lib echoes & double punchlines per line."""
    v = SONG_VIBES.get(vibe, SONG_VIBES["Modern Trap"])
    text = ((project.lyrics or {}).get("text") or "").strip()
    if not text:
        return [
            dict(section="Starter", line="(write a few bars in Lyrics first)",
                 echo=c, role="Ad-lib", tip="Drop this in bar-4 / bar-8 breathing gaps with Alternate L/R pan.")
            for c in v["adlib_calls"][:4]
        ]

    cues = []
    section = "Song"
    line_num_in_sec = 0
    for raw in text.splitlines():
        s = raw.strip()
        if not s:
            continue
        if L.is_section(s):
            section = re.sub(r"[\[\]():]", "", s).strip()
            line_num_in_sec = 0
            continue
        clean = re.sub(r"^\{[\d.]+\}\s*", "", s)
        words = W._WORDS_RE.findall(clean)
        if not words:
            continue
        line_num_in_sec += 1
        end_w = words[-1]
        is_hook = "hook" in section.lower() or "chorus" in section.lower()
        if is_hook or line_num_in_sec % 2 == 0:
            last_two = " ".join(words[-2:]) if len(words) >= 2 and len(words[-2]) <= 6 else end_w
            hype = v["adlib_calls"][(line_num_in_sec - 1) % len(v["adlib_calls"])]
            if is_hook:
                cues.append(dict(
                    section=section, line=clean, echo=f"{last_two}! ({hype})", role="Double + Ad-lib",
                    tip="Double the ending L/R (±35%) and echo the hype ad-lib wide (±55%) into the Delay bus.",
                ))
            elif line_num_in_sec % 4 == 0:
                cues.append(dict(
                    section=section, line=clean, echo=f"{end_w}! / {hype}", role="Ad-lib + Throw",
                    tip="Strong 4-bar turn: echo the rhyme word on Ad-libs + add a 1/4-note Delay throw on the lead.",
                ))
            else:
                cues.append(dict(
                    section=section, line=clean, echo=f"{end_w}!", role="Ad-lib",
                    tip="Echo the rhyme word right in the breath gap after the bar.",
                ))
    return cues[:16]
