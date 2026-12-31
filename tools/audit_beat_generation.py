"""Audit the exported Beat Maker examples and optionally replay each WAV from its saved plan."""
import argparse
from collections import Counter
import os
from pathlib import Path
import sys
import tempfile

os.environ.setdefault("OPENBLAS_NUM_THREADS","1")
import numpy as np
import soundfile as sf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from sib_studio.core import analysis
from sib_studio.core.beatgen import arrangement, backbeat, drumcraft, engine as E, flow, production_mix, rap


def _accents(plan, bar, hits, mode):
    """Count hands on the backbeat, preserving duplicate strikes and timing errors."""
    result = []
    pickup = drumcraft.ghost_phase(plan, bar) is not None
    layered = mode == "stack" or mode == "hooks" and bar.role == "Hook"
    pairs = {t for t, voice, _ in hits if voice == "snare"} if layered else set()
    for t, voice, level in hits:
        # A soft pickup still needs its own loud backbeat. Admit only one
        # written ghost in a bar, immediately either side of beat three.
        if pickup and voice in ("snare", "clap") and t in (7, 9) and 38 <= level <= 56:
            pickup = False
            continue
        if voice == "clap" and t in pairs and abs(t-8) < .16:
            pairs.remove(t)
            continue
        result.append(t)
    return result


def check_pulse(plan, events):
    """Check the expected pulse only where the automatic arrangement calls for it."""
    if not rap.steady(plan) or not rap.automatic(plan) or plan.get("edited_parts"):
        return ""
    kicks = {s for s,v,_ in events["drums"] if v=="kick"}
    # The drummer may cross-stick a verse or play a snap instead of a clap.
    # Ghost rim taps in the pickup are a different part of the performance.
    mode = backbeat.style(plan)
    # An electric-piano verse can cross-stick the softened snare. Check
    # its actual beat-three position so a quiet offbeat can't take its place.
    soft = plan["rhythm"].get("soft_snare", plan["sounds"].get("chords") == "live:stage73")
    back = [(s,v,vel) for s,v,vel in events["drums"]
            if v in ("clap","snare") or (v in ("rim","snap") and
                (vel >= 65 or soft and vel >= 45 and abs(s % 16-8) <= .16))]
    low = {n[0] for n in events["bass"]}
    start = 0
    count = 0
    form = E.sections(plan)
    hooks = sum(role == "Hook" for role,*_ in form)
    visits = Counter()
    for section,(role,bars,energy,parts) in enumerate(form):
        visit = visits[role]
        visits[role] += 1
        if role in ("Verse","Bridge","Hook") and "drums" in parts:
            for i in range(bars):
                t = start+16*i
                final = role == "Hook" and visit == hooks-1 and hooks > 1
                leads = section+1 < len(form) and form[section+1][0] == "Hook"
                bar = arrangement.Bar(role, visit, i, bars, final, leads, energy, 16)
                accents = _accents(plan, bar, [(s-t,v,vel) for s,v,vel in back if t<=s<t+16], mode)
                if len(accents)!=1 or abs(accents[0]-8)>.16:
                    raise ValueError(f"{role} bar {i+1} has backbeats {accents}")
                if any(t<=s<t+16 and s not in kicks for s in low):
                    raise ValueError(f"{role} bar {i+1} has a bass attack outside the kick pattern")
                resting = (role == "Verse" and not visit and plan["rap"].get("low_break")
                           and i//4 == (1 if bars >= 12 else 0))
                if not resting and (t not in kicks or ("bass" in parts and t not in low)):
                    # A written suspension still has to return on the exact
                    # offbeat, with both instruments. An empty bar fails.
                    first = 0
                    if flow.mode(plan):
                        written = production_mix.feet(plan, bar, flow.feet(plan, bar))
                        first = written[0] if written else 0
                    if t+first not in kicks or ("bass" in parts and t+first not in low):
                        raise ValueError(f"{role} bar {i+1} is missing the pulse at step {first}")
                count+=1
        start+=bars*16
    return f" | {count} half-time bars"


def check_midi(plan, reference):
    with tempfile.TemporaryDirectory() as tmp:
        dest = Path(tmp)/"score.mid"
        E.write_midi(plan,dest)
        if dest.read_bytes() != reference.read_bytes():
            raise ValueError(f"MIDI does not match the stored performance: {reference}")


def audit(path, replay):
    base = path.name.removesuffix(".sibbeat.json")
    plan = E.load_plan_json(path)
    events,bars = E.arrange(plan)
    pulse = check_pulse(plan,events)
    check_midi(plan, path.with_name(base+".mid"))
    wav = path.with_name(base+".wav")
    info = sf.info(wav)
    if (info.channels,info.subtype,info.samplerate)!=(2,"PCM_24",44100):
        raise ValueError("Expected stereo 24-bit / 44.1 kHz")
    sr=info.samplerate
    report = ""
    if replay:
        raw, mix = E.render(plan,sr)
        del raw
        if len(mix)!=info.frames:
            raise ValueError("The replay has a different length")
        pos, error = 0, 0.
        for block in sf.blocks(wav,blocksize=sr,dtype="float32"):
            ref=mix[pos:pos+len(block)]
            if not np.isfinite(ref).all():
                raise ValueError("Non-finite render")
            error=max(error,float(np.max(np.abs(ref-block))))
            pos+=len(block)
        del mix
        if error>2.e-5:
            raise ValueError(f"Replayed WAV differs by up to {error:.3g}")
        report=f" | max replay error {error:.3g}"
    x,_=sf.read(wav,dtype="float32")
    loud=analysis.integrated_lufs(x,sr)
    peak=analysis.true_peak_db(x,sr)
    if not np.isfinite([peak,loud]).all() or peak>-.9:
        raise ValueError(f"Unexpected loudness or peak ({loud}, {peak})")
    if len(x)<round(bars*240/plan["bpm"]*sr):
        raise ValueError("Truncated song")
    print(f"{base} | {bars} bars | {loud:.2f} LUFS | {peak:.2f} dBTP{pulse}{report}",flush=True)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--replay",action="store_true",help="Render each plan and compare it with the saved mix.")
    mode.add_argument("--midi-only", action="store_true",
                      help="Check every plan with a matching MIDI file, including subfolders.")
    parser.add_argument("directory",nargs="?",type=Path,default=ROOT/"docs/audio/Studio 1.13")
    args=parser.parse_args()
    files=sorted(args.directory.glob("**/*.sibbeat.json" if args.midi_only else "*.sibbeat.json"))
    if not files:
        parser.error("No saved plans found")
    checked = 0
    for f in files:
        try:
            if args.midi_only:
                midi = f.with_name(f.name.removesuffix(".sibbeat.json") + ".mid")
                if midi.exists():
                    check_midi(E.load_plan_json(f), midi)
                    checked += 1
            else:
                audit(f,args.replay)
        except Exception as exc:
            raise RuntimeError(f"{f.name} failed audit") from exc
    if args.midi_only:
        if not checked:
            parser.error("No plans with matching MIDI files found")
        print(f"{checked} MIDI files matched byte for byte; {len(files)-checked} plans had no reference MIDI.")
