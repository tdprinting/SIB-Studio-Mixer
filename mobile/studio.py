"""Worker entry points. The same SIB score, players, arrangement, FX and MIDI run locally."""
import json
import io
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from functools import lru_cache
from zipfile import ZipFile

import numpy as np
import soundfile as sf
from js import loadPack, report
from sib_studio.core.beatgen import (engine as E, session, producer, mixing, compare,
    instrument, sketching, tapping, humming, voices, refrain)

with open("samples.json") as stream:
    groups = json.load(stream)


@lru_cache(maxsize=5)
def _pack(name):
    return ZipFile(io.BytesIO(loadPack(name).to_py()))


def _read(file):
    return _pack(groups[file]).read(file)


session._sample_bytes = _read


def progress(text, fraction):
    report(text, float(fraction))


def check(plan):
    if not (isinstance(plan,dict) and 40 <= plan["bpm"] <= 220 and 1 <= plan["loop_bars"] <= 16
            and all(k in plan["sounds"] for k in E.PARTS)):
        raise ValueError("Open a SIB beat plan with a tempo between 40 and 220 BPM.")
    for k in ("melody","chords","bass","counter","drum_events","drum_events_verse"):
        if len(plan.get(k) or ()) > 8192:
            raise ValueError("This beat has too many notes to open on a phone.")
    if len(plan.get("custom_sections") or ()) > 80:
        raise ValueError("Too many sections for this device.")
    sections=E.sections(plan)
    if not sections or any(n < 1 or n > 128 for _,n,*_ in sections) or sum(s[1] for s in sections)>256:
        raise ValueError("Choose a song up to 256 bars.")
    for k,sound in plan["sounds"].items():
        if not isinstance(sound,str):
            raise ValueError("Missing sound selection.")
        if sound.startswith(("vst:","sf:","sf2:")) or sound=="kit:ref":
            plan["sounds"][k]=("kit:"+plan["style"] if k=="drums" else
                                E.S.portable_sound(sound,k))
    return plan


def compose(req):
    options = {k:v for k,v in req["options"].items() if k in (
        "idea","style","mood","bpm","root","scale","length","seed","swing","humanize",
        "glide","energy","bass_drive","chord_rhythm","palette","direction","density","environment",
        "flow","progression","sounds","vocal_pocket","beat_vocals") and v is not None}
    options.setdefault("beat_vocals",False)
    options.setdefault("environment","off")
    pads=req.get("pads",[])
    if req.get("source") or pads:
        progress("Listening to the phrase",.03)
        tempo=options.get("bpm")
        mode=req.get("source")
        if mode:
            y=np.fromfile("/tmp/phrase",dtype="<f4")
            rate=req["rate"]
            os.remove("/tmp/phrase")
        if mode in ("replay","sample"):
            options["sketch"]=instrument.build(instrument.analyze(y,rate),bpm=tempo,
                       keep=mode=="sample",played=pads,clean=True)
        else:
            notes=humming.detect(y,rate) if mode=="hum" else []
            hits=tapping.detect(y,rate) if mode=="beatbox" else pads
            options["sketch"]=sketching.snap(int(tempo or sketching.tempo(hits or notes)),notes,hits)
        options["bpm"]=options["sketch"].bpm
    progress("Writing the arrangement",.06)
    plans=producer.shortlist(**options) if req.get("takes") else [E.make_plan(**options)]
    return [edit(p,req.get("edit",{})) for p in plans]


def edit(p,ops):
    if ops.get("reroll") in E.PARTS:
        p=E.reroll(p,ops["reroll"])
    if ops.get("form"):
        p=producer.expand(p,ops["form"])
    if ops.get("sounds"):
        p=dict(p,sounds=dict(p["sounds"],**ops["sounds"]))
    scene=ops.get("scene")
    level=ops.get("sceneLevel")
    if scene in E.ambience.SCENES or level in E.ambience.LEVELS:
        p=E.ambience.change(p,scene=scene,level=level)
    if ops.get("voice") and ops["voice"]!=(p.get("vocal_hook") or {}).get("mode","off"):
        p=voices.change(p,ops["voice"])
    for k,v in ops.get("layers",{}).items():
        if k in refrain.available(p):
            p=refrain.toggle(p,k,v)
    for k in ("bass","fills"):
        if ops.get(k) and ops[k]!=(p.get("rhythm") or {}).get(k):
            p=E.set_rhythm(p,k,ops[k])
    for k,v in ops.get("gains",{}).items():
        if k in (*E.PARTS,"fx"):
            p.setdefault("gains",{})[k]=max(0,min(float(v),1.5))
    if "muted" in ops:
        p["mixer"]=dict(muted=ops["muted"],solo=[])
    if "beatVocals" in ops and voices.vocal_parts(p):
        p=dict(p,mixer=voices.vocal_mixer(p,ops["beatVocals"]))
    if "texture" in ops and p.get("treatment"):
        p=E.set_texture(p,ops["texture"])
    if "studio" in ops and E.production_mix.supported(p):
        p=E.production_mix.change(p,ops["studio"])
    if ops.get("grid"):
        p=E.apply_drum_grid_bars(p,ops["grid"])
    if ops.get("solo"):
        p=E.vary_solo(p)
    if ops.get("sections"):
        p=dict(p,custom_sections=ops["sections"])
    if ops.get("notes"):
        p=E.apply_note_edits(p,ops["notes"])
    if ops.get("chord"):
        p=E.update_chord_bar(p,*ops["chord"])
    return check(p)


def data_for(p):
    return dict(plan=E.serializable_plan(p), vocalParts=sorted(voices.vocal_parts(p)), passages=list(compare.passages(p)),
                markers=E.section_markers(p), parts=E.serialize_sections(p),
                layers={k:refrain.LAYERS[k] for k in refrain.available(p)},
                studio=E.production_mix.supported(p), solo=bool(E.solo_part(p)),
                grid=E.serializable_plan(E.pattern_for_editing(p)).get("drum_grid_bars",[]))


def render(p,part,sr,stems=False):
    sps=15/p["bpm"]
    if part and part!="full" and compare.passages(p):
        choices=compare.passages(p)
        region=choices.get(part,choices.get("Hook",next(iter(choices.values()))))
        silent=voices.vocal_parts(p) & E.mix_mutes(p)
        raw,ev=E.render_raw(p,sr,progress,parts=[k for k in E.PARTS if k not in silent],region=region)
        segment=compare.excerpt_plan(p,region)
        units=E.process_stems(segment,raw,ev,sr,sps,False,progress=progress)
        del raw
        fx=mixing.transition_track(segment,[region[1]],sps,max(map(len,units.values())),sr)
        master=dict(segment,loop_bars=4,custom_sections=None,
                    _audition=dict(segment["_audition"],role=region[1][0]))
        progress("Balancing the hook",.94)
        audio=E.master_from_processed(master,units,fx,sr,sps)[:round(sr*64*sps)]
    else:
        duration=sum(s[1] for s in E.sections(p))*16*sps
        if duration*sr>4000000:
            sr=16000
        if duration*sr>5500000:
            raise ValueError("Choose a shorter arrangement for this phone, or export the beat plan for desktop.")
        # Leave the score intact, but skip synthesis and effects for silent singers.
        silent=voices.vocal_parts(p) & E.mix_mutes(p)
        frames=int((duration+2.5)*sr)
        zeros=np.broadcast_to(np.zeros((1,2),np.float32),(frames,2))
        units=E.render_units(p,sr,progress,reuse={k:zeros for k in silent})
        fx=mixing.transition_track(p,E.sections(p),sps,max(map(len,units.values())),sr)
        progress("Mastering the song",.94)
        audio=E.master_from_processed(p,units,fx,sr,sps)
        if stems:
            progress("Packing aligned stems",.97)
            with TemporaryDirectory() as tmp, ZipFile("/tmp/stems.zip","w") as pack:
                E.export_stems_pack(p,None,audio,sr,tmp,processed=(units,fx))
                for f in Path(tmp).rglob("*"):
                    if f.is_file():
                        pack.write(f,f.relative_to(tmp).as_posix())
                        f.unlink()
            return sr
    if not np.isfinite(audio).all():
        raise ValueError("The mix failed the audio check. Try another sound.")
    with sf.SoundFile("/tmp/output.wav","w",samplerate=sr,channels=2,subtype="PCM_16") as dest:
        if voices.used(p):
            dest.comment=voices.CREDIT
        dest.write(audio)
    return sr


def run(payload):
    req=json.loads(payload)
    action=req["action"]
    if action=="compose":
        plans=compose(req)
    else:
        plans=[edit(check(E.deserialize_plan(req["plan"])),req.get("edit",{}))]
    if action=="midi":
        E.write_midi(plans[0],"/tmp/song.mid")
        return "{}"
    result=dict(takes=[data_for(p) for p in plans])
    if action!="inspect":
        result["sr"]=render(plans[0],req.get("part","full"),req.get("sr",24000),action=="stems")
    return json.dumps(result,default=lambda o:o.item() if isinstance(o,np.generic) else list(o),allow_nan=False)
