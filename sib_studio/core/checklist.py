"""Song checklist: the steps from "beat is done" to "song is finished", in order.

Each step can tick itself by looking at the project (beat loaded, lyrics written, doubles
recorded, vocals tuned, exported…). Steps the app can't see (rehearsing, a listening check)
are ticked by hand; those ticks live in project.checklist. The first unfinished step is the
"next step" the checklist box points to, with a button that jumps to the right tool.

The order follows the usual hip-hop vocal workflow: prep the beat, write, rehearse, record
the lead in several takes and comp the best parts, add doubles and ad-libs, clean and tune,
build the vocal chain with the beat playing, balance and add space, check against a
reference, then master and export.
"""
from __future__ import annotations

from .paths import keys
import os
from dataclasses import dataclass, field


@dataclass
class Step:
    id: str
    phase: str
    title: str
    why: str
    how: str
    action: str = ""            # app action id the "Do it" button triggers ("" = none)
    action_label: str = ""
    auto: bool = True           # False = can only be ticked by hand
    optional: bool = False


STEPS = [
    Step("beat", "Prep", "Load the beat",
         "Everything is built on top of the instrumental.",
         "File > Import beat, or drag it in from the Beats tab.", "import_beat", "Import beat"),
    Step("analyse", "Prep", "Find the key and tempo",
         "The tuner, delays and reverbs all lock to the beat's key and BPM.",
         "Auto-Match > Listen to beat. Check the BPM with Tap if it looks doubled or halved.",
         "analyse", "Analyse beat"),
    Step("concept", "Write", "Pick the concept",
         "A clear idea makes the hook and verses hang together.",
         "Type it into the Concept box in the Lyrics tab: what the song is about, in one line.",
         "lyrics", "Open lyrics"),
    Step("hook", "Write", "Write the hook",
         "The hook is what people remember. Write it first and the verses can orbit it.",
         "Add a [Hook] section: 2–4 short lines that repeat and sum up the concept.",
         "lyrics", "Open lyrics"),
    Step("verses", "Write", "Write the verses",
         "Most rap songs have 2 verses of 16 bars (or 3 of 12).",
         "Watch the syllables per bar; use live rhymes and 💡 Ideas when you get stuck.",
         "lyrics", "Open lyrics"),
    Step("rehearse", "Rehearse", "Rehearse with the beat",
         "Knowing the words cold is the biggest difference between an okay and a great take.",
         "Open the Teleprompter, loop 8 bars and rap along until the breath spots feel natural.",
         "teleprompter", "Teleprompter", auto=False),
    Step("setup", "Record", "Set up the mic and latency",
         "A clean level now saves hours of fixing later.",
         "File > Audio settings: pick your interface, buffer 256–512, record a test take. "
         "Loudest words should peak around -10 to -6 dB, never red.",
         "audio_settings", "Audio settings", auto=False),
    Step("lead", "Record", "Record the lead vocal",
         "The lead carries the song: energy and clarity first, perfection later.",
         "Arm the Lead track and press R. Do whole sections, not single words.",
         "record", "Arm lead + record"),
    Step("takes", "Record", "Record 3–4 takes and comp the best",
         "Comping (picking the best line from each take) gives a performance you couldn't do in one pass.",
         "Loop-record the section (L), then use Take Coach to score them and keep the best bits.",
         "take_coach", "Take Coach"),
    Step("doubles", "Record", "Record doubles",
         "Doubling key words and line endings adds punch and width.",
         "Record the same lines again on the Double track: all of the hook, and the ends of verse lines.",
         "record_double", "Arm double"),
    Step("adlibs", "Record", "Record ad-libs",
         "Ad-libs answer the lead and fill gaps; repeating rhyme words makes the rhyme scheme hit harder.",
         "Play the song and improvise on the Ad-libs track, or drop in saved ones from the Ad-libs tab.",
         "adlibs", "Ad-libs"),
    Step("clean", "Edit", "Clean up breaths and noise",
         "Loud breaths and room noise get louder after compression.",
         "Breaths tab: detect and turn down breaths (don't remove all of them, it sounds robotic).",
         "breaths", "Breaths"),
    Step("align", "Edit", "Tighten doubles to the lead",
         "Doubles that are a few ms late make the vocal sound messy.",
         "Select the doubles, then Vocal > Align vocal stack.", "align", "Align vocal stack", auto=False),
    Step("tune", "Edit", "Tune the vocals",
         "Even rapped vocals have pitched words; melodic parts need tuning to sit with the beat.",
         "Pitch tab: pick a Tune style (Natural, Melodic rap, Hard trap…), then fix stray notes by hand.",
         "pitch", "Pitch tab"),
    Step("chain", "Mix", "Build the vocal chain",
         "EQ, compression (a few dB at a time, in stages), de-essing and saturation make the vocal sound finished.",
         keys("Press Auto-Match (Ctrl+M) for a starting chain, then tweak in the FX Rack with the beat playing."),
         "automatch", "Auto-Match"),
    Step("balance", "Mix", "Balance levels and pan the layers",
         "The lead sits centre and on top; doubles and ad-libs sit lower and wider.",
         "Pan doubles left/right and ad-libs to the sides; keep them a few dB under the lead.",
         "mixer", "Mixer"),
    Step("space", "Mix", "Add space: reverb and delay",
         "A little shared reverb/delay glues the vocals to the beat; keep the lead fairly dry.",
         "Mix > Send all vocals to Reverb bus, and Send ad-libs to Delay bus. Add throws on line endings.",
         "sends", "Add sends"),
    Step("reference", "Mix", "Check against a reference song",
         "Your ears adjust over time; a pro song you like keeps you honest about level and tone.",
         "Mix > Import reference track, then press REF to switch between the two sources.",
         "reference", "Import reference", optional=True),
    Step("listen", "Finish", "Listen on other speakers",
         "Phone, car and earbuds reveal problems your headphones hide.",
         "Export a quick mix, listen on 2–3 systems and note anything that jumps out.",
         "", "", auto=False),
    Step("master", "Finish", "Master and export",
         "Mastering makes the song loud and even enough to stand next to released music.",
         "File > Export mixdown with mastering on (about -14 LUFS for streaming, -9 to -11 for a loud rap master).",
         "export", "Export"),
]
STEP_IDS = [s.id for s in STEPS]


def _clips(tracks):
    return [c for t in tracks for c in t.clips]


def _role_tracks(p, *roles):
    return [t for t in p.vocal_tracks() if t.role in roles]


def _lyric_lines(p):
    from . import lyrics as L
    text = (p.lyrics or {}).get("text", "") or ""
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    body = [ln for ln in lines if not L.is_section(ln)]
    heads = [ln for ln in lines if L.is_section(ln)]
    return body, heads


def detect(p):
    """-> {step_id: (done, detail)} from what's in the project. Hand-only steps come back (False, '')."""
    out = {}
    beats = p.beat_tracks()
    out["beat"] = (bool(_clips(beats)), "")
    out["analyse"] = (bool(p.analysis), f"{p.analysis.get('bpm', 0):.0f} BPM" if p.analysis else "")
    concept = ((p.lyrics or {}).get("concept") or "").strip()
    out["concept"] = (bool(concept), concept[:40])
    body, heads = _lyric_lines(p)
    hook = any(("hook" in h.lower() or "chorus" in h.lower()) for h in heads)
    out["hook"] = (hook, "")
    out["verses"] = (len(body) >= 16, f"{len(body)} lines written")
    lead = _role_tracks(p, "Lead")
    lead_clips = _clips(lead)
    out["lead"] = (bool(lead_clips), f"{len(lead_clips)} clip(s)" if lead_clips else "")
    max_take = max((c.take for c in lead_clips), default=0)
    out["takes"] = (max_take >= 2 or len(lead_clips) >= 3, f"{max_take} take(s)" if max_take else "")
    dbl = _clips(_role_tracks(p, "Double", "Harmony"))
    out["doubles"] = (bool(dbl), f"{len(dbl)} clip(s)" if dbl else "")
    ad = _clips(_role_tracks(p, "Ad-lib"))
    out["adlibs"] = (bool(ad), f"{len(ad)} clip(s)" if ad else "")
    voc = [t for t in p.vocal_tracks() if t.clips]
    has = lambda t, fid: any(e["id"] == fid and e.get("enabled", True) for e in t.fx)
    out["clean"] = (any(has(t, "breath_control") or t.breath_regions for t in voc), "")
    out["tune"] = (any(has(t, "sib_tune") for t in voc) or bool(p.checklist.get("_pitch_edited")), "")
    lead_fx = max((len([e for e in t.fx if e.get("enabled", True)]) for t in lead if t.clips), default=0)
    out["chain"] = (lead_fx >= 3, f"{lead_fx} effects on the lead" if lead_fx else "")
    others = [t for t in voc if t.role in ("Double", "Ad-lib", "Harmony")]
    out["balance"] = (bool(others) and all(abs(t.pan) >= 0.1 or t.role == "Harmony" for t in others)
                      and all(t.volume_db <= max((x.volume_db for x in lead), default=0) for t in others), "")
    out["space"] = (any(any(v > -59.5 for v in (t.sends or {}).values()) for t in voc), "")
    out["reference"] = (bool(_clips(p.reference_tracks())), "")
    exp = os.path.join(p.folder, "Exports")
    has_export = os.path.isdir(exp) and any(os.path.isfile(os.path.join(exp, f)) for f in os.listdir(exp))
    out["master"] = (has_export, "")
    for s in STEPS:
        if not s.auto:
            out[s.id] = (False, "")
    return out


def status(p):
    """-> list of dicts (one per step, in order) with done / how it was ticked, plus the next step."""
    auto = detect(p)
    ticks = p.checklist or {}
    rows = []
    for s in STEPS:
        a_done, detail = auto.get(s.id, (False, ""))
        manual = ticks.get(s.id)
        if manual is False:                 # user un-ticked an auto step ("not happy with it yet")
            done, how = False, "unticked"
        elif manual:
            done, how = True, "by you"
        elif a_done:
            done, how = True, "auto"
        else:
            done, how = False, ""
        rows.append(dict(step=s, done=done, how=how, detail=detail))
    nxt = next((r for r in rows if not r["done"] and not r["step"].optional), None) \
        or next((r for r in rows if not r["done"]), None)
    required = [r for r in rows if not r["step"].optional]
    return dict(rows=rows, next=nxt, done=sum(r["done"] for r in required), total=len(required))


def set_tick(p, step_id, value):
    """value: True (done), False (force not done), None (back to automatic)."""
    if value is None:
        p.checklist.pop(step_id, None)
    else:
        p.checklist[step_id] = bool(value)
    p.dirty = True
