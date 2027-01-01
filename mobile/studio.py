"""Worker entry points. The same SIB score, players, arrangement, FX and MIDI run locally."""
import json
import io
import random
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from functools import lru_cache
from zipfile import ZipFile

import numpy as np
import soundfile as sf
from sib_studio.core.beatgen import (engine as E, session, producer, mixing, compare, gm_bank, portable_synths,
    instrument, sketching, tapping, humming, voices, refrain, workstation, brain, reference)

from sib_studio.core.beatgen.project_beat import check, read_plan

TMP = Path("/tmp")
PRINT_RATES = (44100, 32000, 24000, 22050, 16000)
# Include the release of the last note. A stem archive retains the individual
# player buses until the shared headroom trim has been measured.
MIX_FRAMES = 8_400_000
STEM_FRAMES = 5_650_000


@lru_cache(maxsize=5)
def _pack(name):
    return ZipFile(io.BytesIO(loadPack(name).to_py()))


def _read(file):
    return _pack(groups[file]).read(file)


if sys.platform == "emscripten":
    from js import loadPack, report, archiveChunk
    with open("samples.json") as stream:
        groups = json.load(stream)
    session._sample_bytes = _read
    portable_synths._sample_bytes = _read
    gm_bank.set_reader(_read)
else:
    # The native test runner uses the installed banks, without a browser or network.
    def report(text, fraction):
        pass


def progress(text, fraction):
    report(text, float(fraction))


class _Transfer(io.RawIOBase):
    """Non-seekable ZIP output. Keep the growing archive outside the Python heap."""
    def writable(self):
        return True

    def write(self, buf):
        archiveChunk(buf)
        return len(buf)


def _archive_output():
    if sys.platform == "emscripten":
        return io.BufferedWriter(_Transfer(), buffer_size=1024*1024)
    return (TMP/"stems.zip").open("wb")


def export_rates(p):
    duration = sum(s[1] for s in E.sections(p))*16*(15./p["bpm"])+2.5
    return {kind:[rate for rate in PRINT_RATES if int(duration*rate) <= limit]
            for kind,limit in (("mix",MIX_FRAMES), ("stems",STEM_FRAMES))}


def portable(plan):
    """Audition a computer-only plugin with a local player, preserving the saved choice."""
    return workstation.playback_plan(plan)


def follow_groove(req):
    """Use the Windows analyzer. Keep audio only when the user chose to sample the kit."""
    rate=req.get("rate")
    path=TMP/"phrase"
    try:
        if type(rate) is not int or rate not in (22050,24000,32000,44100,48000):
            raise ValueError("Choose a standard audio sample rate.")
        if path.stat().st_size%4:
            raise ValueError("Choose a complete audio file.")
        x=np.fromfile(path,dtype="<f4",count=rate*reference.MAX_SECONDS+1)
    finally:
        path.unlink(missing_ok=True)
    if len(x)<rate*4 or not np.isfinite(x).all() or max(x.max(),-x.min())<.001:
        raise ValueError("Record at least four seconds with a clear pulse.")
    keep=req.get("useRefKit") is True
    features,hits=reference.analyse(x,rate,progress,kit=keep)
    if req.get("truncated") or len(x)>rate*reference.MAX_SECONDS:
        features.pop("shape",None)
        features["truncated"]=True
    if not keep:
        features.pop("kit",None)
        hits={}
    elif not hits:
        raise ValueError("No clear hits. Try a drum break or turn off Keep drum hits and 808.")
    return features,hits


def sketch_for(req, options):
    """Build the preview and the final arrangement from identical input settings."""
    mode=req.get("source")
    played=req.get("pads",[])
    fields=req.get("phrase",{})
    sung=[]
    def read(file, rate, seconds):
        path=TMP/file
        try:
            return np.fromfile(path,dtype="<f4",count=round(rate*seconds))
        finally:
            path.unlink(missing_ok=True)
    def hits(file, rate, kind):
        rows=tapping.detect(read(file,rate,workstation.TAKE_SECONDS),rate,beatbox=kind=="beatbox")
        if not rows:
            raise ValueError("No clear hits. Try distinct taps with space between them.")
        return rows
    progress("Listening to the phrase",.03)
    if mode in ("replay","sample"):
        rate=req["rate"]
        sung=instrument.analyze(read("phrase",rate,instrument.MAX_SECONDS),rate)
    elif mode=="hum":
        rate=req["rate"]
        sung=humming.detect(read("phrase",rate,workstation.TAKE_SECONDS),rate)
        if not sung:
            raise ValueError("No clear notes. Hum a steady tune closer to the microphone.")
    elif mode in ("beatbox","taps"):
        played=hits("phrase",req["rate"],mode)
    if req.get("drumSource"):
        played=hits("rhythm",req["drumRate"],req["drumSource"])
    tempo=options.get("bpm") or E.parse_idea(options.get("idea",""))["bpm"]
    sketch=workstation.sketch(sung,played,tempo,index=fields.get("index"),bars=fields.get("bars",0),
                              rhythm_bars=fields.get("rhythmBars",0),keep=mode=="sample",
                              player=fields.get("player","auto"),clean=fields.get("clean",True))
    return sketch,sung


def compose(req, memory=None):
    options = {k:v for k,v in req["options"].items() if k in (
        "idea","style","mood","bpm","root","scale","length","seed","swing","humanize",
        "glide","energy","bass_drive","chord_rhythm","palette","direction","density","environment","emotion","arc",
        "flow","country_feel","progression","sounds","vocal_pocket","beat_vocals",
        "theme_id","theme_mode","director") and v is not None}
    options["beat_vocals"] = options.get("beat_vocals") is True
    options.setdefault("environment","off")
    options.setdefault("flow","auto")
    # A requested seed should be repeatable on a different device, even after ratings.
    options["brain"] = memory if "seed" not in options else None
    hits={}
    if req.get("study") is not None:
        from sib_studio.core.beatgen import study_book
        if req.get("source") or req.get("pads") or req.get("drumSource"):
            raise ValueError("Choose either a saved study or a recording.")
        study_book.pin(options, memory, req["study"], expected=req.get("studyExpected"),
                       players=req.get("studyPlayers", True) is True)
    elif req.get("source")=="reference":
        options["reference"],hits=follow_groove(req)
        options["use_ref_tempo"]=req.get("useRefTempo",True)
        if hits:
            options["sounds"]={**options.get("sounds",{}),"drums":"kit:ref"}
    elif req.get("source") or req.get("drumSource") or req.get("pads"):
        options["sketch"],_=sketch_for(req,options)
        options["bpm"]=options["sketch"].bpm
        if not options.get("idea","").strip() and not options.get("style"):
            options["style"] = "melodic_trap"
    elif (not options.get("idea","").strip() and not options.get("style")
          and not options.get("mood") and not options.get("theme_id")):
        options["idea"] = random.Random(options.get("seed")).choice(workstation.IDEAS)
    progress("Auto Producer · comparing 12 drafts" if req.get("takes") else "Writing the arrangement",.06)
    plans=workstation.compose(req.get("takes",False), **options)
    if hits:
        plans=[E.portable_kit.attach(p,hits,req["rate"]) for p in plans]
    changes = dict(req.get("edit") or {})
    if not options["beat_vocals"]:
        # Creation may still carry the last singer style or sound selection.
        # Editing an existing take through edit() remains independent.
        changes.pop("voice", None)
        changes.pop("beatVocals", None)
        if changes.get("sounds"):
            changes["sounds"] = {part:sid for part,sid in changes["sounds"].items()
                                 if sid not in voices.VOCAL_SOUNDS}
    return [edit(p,changes) for p in plans]


def edit(p,ops,memory=None):
    if "directionEdit" in ops:
        from sib_studio.core.beatgen import director_moves
        p=director_moves.apply(p,ops["directionEdit"])
    if ops.get("reroll") in E.PARTS:
        if workstation.has_written_part(p,ops["reroll"]) and ops.get("replaceWritten") is not True:
            raise ValueError("Confirm before replacing your own performance.")
        p=E.reroll(p,ops["reroll"],memory)
    if ops.get("form"):
        p=producer.expand(p,ops["form"])
    if ops.get("recast") in ("session","acoustic"):
        p=producer.change_instruments(p,ops["recast"])
    if ops.get("sounds"):
        p=workstation.change_sounds(p,ops["sounds"])
    if ops.get("octave"):
        key,step=ops["octave"]
        if step in (-1,1):
            p=E.shift_part_octave(p,key,step)
    p=workstation.apply_settings(p,ops.get("settings"))
    if ops.get("masks"):
        p=E.sends.change(p,**ops["masks"])
    if ops.get("follow"):
        p=E.follow_melody(p)
    scene=ops.get("scene")
    level=ops.get("sceneLevel")
    if scene in E.ambience.SCENES or level in E.ambience.LEVELS or ops.get("shuffleScene"):
        p=E.ambience.change(p,scene=scene,level=level,shuffle=bool(ops.get("shuffleScene")))
    if ops.get("voice") and ops["voice"]!=(p.get("vocal_hook") or {}).get("mode","off"):
        p=voices.change(p,ops["voice"])
    for k,v in ops.get("layers",{}).items():
        if k in refrain.available(p):
            p=refrain.toggle(p,k,v)
    for k in ("bass","fills"):
        if ops.get(k) and ops[k]!=(p.get("rhythm") or {}).get(k):
            p=E.set_rhythm(p,k,ops[k])
    if ops.get("gains"):
        levels={k:max(0,min(float(v),1.5)) for k,v in ops["gains"].items() if k in (*E.PARTS,"fx")}
        p=dict(p,gains={**p.get("gains",{}),**levels})
    if "muted" in ops or "solos" in ops:
        current=p.get("mixer") or {}
        p=dict(p,mixer=dict(muted=sorted(set(ops.get("muted",current.get("muted",()))) & {*E.PARTS,"fx"}),
                            solo=sorted(set(ops.get("solos",current.get("solo",()))) & set(E.PARTS))))
    if "beatVocals" in ops and voices.vocal_parts(p):
        p=dict(p,mixer=voices.vocal_mixer(p,ops["beatVocals"]))
    if "texture" in ops and p.get("treatment"):
        p=E.set_texture(p,ops["texture"])
    if "studio" in ops and E.production_mix.supported(p):
        p=E.production_mix.change(p,ops["studio"])
    if ops.get("grid"):
        p=E.apply_drum_grid_bars(p,ops["grid"],hooks_only=ops.get("hooksOnly"))
    if ops.get("solo"):
        p=E.vary_solo(p,restore=ops["solo"]=="restore")
    if ops.get("sections"):
        p=workstation.arrange(p,ops["sections"])
    if ops.get("notes"):
        p=E.apply_note_edits(p,ops["notes"])
    if ops.get("chord"):
        if "chords" in p.get("edited_parts",()) and ops.get("replaceWritten") is not True:
            raise ValueError("Confirm before replacing your written chord.")
        p=E.update_chord_bar(p,*ops["chord"])
    return check(p)


def data_for(p):
    from sib_studio.core.beatgen import director_moves, flow_coach
    pattern=E.pattern_for_editing(p)
    arranged=E.arrange(p)
    local=portable(p)
    # A singer can alternate with the original Counter instrument. Include
    # that player's substitution even when both plans show the same singer.
    saved,heard=workstation._players(p),workstation._players(local)
    passages=compare.passages(p)
    return dict(plan=E.serializable_plan(p), flow=flow_coach.snapshot(p,arranged=arranged),
                suggestions=director_moves.inspect(p,arranged=arranged),
                vocalParts=sorted(voices.vocal_parts(p)), passages=list(passages),
                passageBars={key:start//16 for key,(start,_) in passages.items()},
                exportRates=export_rates(p), credits=E.credits.for_plan(local),
                markers=E.section_markers(p), parts=E.serialize_sections(p),
                layers={k:refrain.LAYERS[k] for k in refrain.available(p)},
                studio=E.production_mix.supported(p) and E.balance.active(p), solo=bool(E.solo_part(p)),
                controls=workstation.settings(p,include_inactive=True), canFollow=E.can_follow_melody(p),
                written=[part for part in E.PARTS if workstation.has_written_part(p,part)],
                canHook=E.can_edit_hooks(p), chords=E.song_chords(p,bass_starts=pattern.get("_bass_starts")),
                effect=E.motion.effective(p),
                substitutions={k:v for k,v in heard.items() if v!=saved[k]},
                notes={k:pattern[k] for k in ("melody","chords","counter","bass")},
                grid=pattern.get("drum_grid_bars",[]))


def write_audio(file, audio, sr, p, subtype="PCM_16"):
    if audio is None or not len(audio) or not np.isfinite(audio).all():
        raise ValueError("The mix failed the audio check. Try another sound.")
    with sf.SoundFile(TMP/file,"w",samplerate=sr,channels=2 if audio.ndim==2 else 1,subtype=subtype) as dest:
        if p and (note := E.credits.for_plan(p)):
            dest.comment=note
        dest.write(audio)


def matched(plans, passage):
    local=[portable(p) for p in plans]
    common=compare.shared(local)
    if not common:
        raise ValueError("These takes have no common four-bar section. Play a single take instead.")
    passage=passage if passage in common else common[0]
    rate=24000
    moves=[]
    clips=compare.render(local,passage,rate,progress=lambda text,f:progress(text,.1+.86*f),moves=moves)
    meters=[E.finisher.metrics_dict(p,clip,rate,moves=rides)
            for p,clip,rides in zip(plans,clips,moves)]
    for mode in compare.MONITORS:
        for i,clip in enumerate(compare.monitor(clips,rate,mode)):
            write_audio(f"{mode}-{i}.wav",clip if mode=="stereo" else clip[:,0],rate,local[i])
    return dict(sr=rate, matched=list(compare.MONITORS), shared=common, part=passage, takeMeters=meters)


def render(p,part,sr=24000,stems=False,recording=False,master=False,*,report_out=None,match_lufs=None):
    original=p
    moves=[]
    p=portable(p)
    sps=15/p["bpm"]
    if sr not in PRINT_RATES:
        raise ValueError("Choose a supported WAV sample rate.")
    if part and part!="full" and compare.passages(p):
        choices=compare.passages(p)
        region=choices.get(part,choices.get("Hook",next(iter(choices.values()))))
        silent=voices.vocal_parts(p) & E.mix_mutes(p)
        raw,ev=E.render_raw(p,sr,progress,parts=[k for k in E.PARTS if k not in silent],region=region)
        segment=compare.excerpt_plan(p,region)
        units=E.process_stems(segment,raw,ev,sr,sps,False,progress=progress)
        del raw
        fx=mixing.transition_track(segment,[region[1]],sps,max(map(len,units.values())),sr)
        preview=dict(segment,loop_bars=4,custom_sections=None,
                     _audition=dict(segment["_audition"],role=region[1][0]))
        progress("Balancing the hook",.93)
        audio=E.master_from_processed(preview,units,fx,sr,sps,moves=moves)[:round(sr*64*sps)]
    else:
        duration=sum(s[1] for s in E.sections(p))*16*sps
        rates=export_rates(p)["stems" if stems else "mix"]
        if not rates:
            raise ValueError("This mix is too long for the phone. Send the editable beat to desktop for a full render.")
        if sr not in rates:
            if master or recording or stems:
                raise ValueError(f"Choose {rates[0]} Hz or lower, or send the editable beat to desktop.")
            sr=rates[0]
        if stems:
            silent=E.mix_mutes(p)
            frames=int((duration+2.5)*sr)
            zeros=np.broadcast_to(np.zeros((1,2),np.float32),(frames,2))
            units=E.render_units(p,sr,progress,reuse={k:zeros for k in silent})
            fx=mixing.transition_track(p,E.sections(p),sps,max(map(len,units.values())),sr)
            progress("Mastering the song",.94)
            audio=E.master_from_processed(p,units,fx,sr,sps)
            progress("Packing aligned stems",.97)
            with TemporaryDirectory() as tmp, _archive_output() as dest, ZipFile(dest,"w") as pack:
                def move(path):
                    f=Path(path)
                    pack.write(f,f.relative_to(tmp).as_posix())
                    f.unlink()

                written=E.export_stems_pack(p,None,audio,sr,tmp,processed=(units,fx),consume=True,after_audio=move)
                workstation.stem_metadata(p,original,written)
                for f in Path(tmp).rglob("*"):
                    if f.is_file():
                        move(f)
            return sr
        audio=E.render_mix(p,sr,progress,recording=recording,moves=moves)
    if isinstance(report_out, dict):
        progress("Checking loudness and peaks",.98)
        report_out.update(E.finisher.metrics_dict(original, audio, sr, moves=moves))
        if match_lufs is not None:
            E.finisher.match_before(audio,report_out,match_lufs)
    write_audio("output.wav",audio,sr,p,"PCM_24" if recording or master else "PCM_16")
    return sr


def handle(req):
    action=req["action"]
    if action=="guide" and req.get("source")=="reference":
        ref,hits=follow_groove(req)
        sr=req["rate"]
        step=15/ref["bpm"]
        events=[(t,k,round(58+55*v)) for k,grid in ref["grids"].items() for t,v in enumerate(grid) if v>=.15]
        if not events:
            events=[(t,"kick",92) for t in range(0,16,4)]
        stems=E.S.render_drums("ref" if hits else "sib",events,step,16*step,sr,ref["swing"],samples=hits)
        audio=sum(stems.values())
        write_audio("output.wav",audio/max(1.,np.max(np.abs(audio))/.9),sr,None)
        from sib_studio.core.beatgen import study_book
        return dict(reference=True,bpm=ref["bpm"],key=ref["key_name"],
                    study=study_book.one(ref) if ref.get("shape") else None,
                    truncated=bool(ref.get("truncated")),
                    style=E.D.STYLES.get(ref["style"],{}).get("name",ref["style"]),
                    kit=ref.get("kit",[]))
    if action=="guide":
        sketch,sung=sketch_for(req,req.get("options",{}))
        audio,sr=sketching.guide(sketch)
        write_audio("output.wav",audio,sr,None)
        return dict(bpm=sketch.bpm,notes=len(sketch.melody),hits=len(sketch.hits),
                    bars=sketch.phrase_bars,rhythmBars=sketch.rhythm_bars,
                    player=sketch.player,start=sketch.start,sourceBpm=sketch.source_bpm,
                    starts=workstation.clip_starts(sung) if isinstance(sung,instrument.Take) else [])
    if action=="inspect" and "checkLyrics" in req:
        from sib_studio.core.beatgen import word_room
        p=read_plan(req.get("plan"))
        local=portable(p)
        if workstation._players(p)!=workstation._players(local) or voices.vocal_parts(p)!=voices.vocal_parts(local):
            return dict(proposal=dict(detail="Choose the same instruments on this device before checking lyrics."))
        return dict(proposal=word_room.review(p,req["checkLyrics"],req.get("lyricTaps")))
    if action=="inspect" and "checkMix" in req:
        from sib_studio.core.beatgen import director_engineer
        p=portable(read_plan(req.get("plan")))
        return dict(proposal=director_engineer.review(p,req["checkMix"],progress=progress))
    if action=="inspect" and "checkDirection" in req:
        from sib_studio.core.beatgen import director_moves
        _,result=director_moves.propose(read_plan(req.get("plan")),req["checkDirection"])
        return dict(proposal=result)
    if action=="audition" and "listenMix" in req:
        from sib_studio.core.beatgen import director_engineer
        p=portable(read_plan(req.get("plan")))
        audio=director_engineer.listen(p,req["listenMix"],progress=progress)
        write_audio("output.wav",audio,24000,p)
        return {}
    if action=="audition" and "checkDirection" in req:
        from sib_studio.core.beatgen import director_moves
        p=portable(read_plan(req.get("plan")))
        audio=director_moves.audition(p,req["checkDirection"],progress=progress)
        write_audio("output.wav",audio,24000,p)
        return {}
    if action=="audition":
        sid=req["sound"]
        if sid=="kit:ref" and req.get("plan",{}).get("embedded_kit"):
            hits=E.portable_kit.unpack(req["plan"],24000)
            write_audio("output.wav",E.S.audition_sound(sid,24000,samples=hits),24000,None)
            return {}
        choices=workstation.catalog()
        if sid not in choices["sounds"] and sid not in choices["kits"]:
            raise ValueError("Choose an instrument or kit to audition.")
        write_audio("output.wav",E.S.audition_sound(sid,24000,req.get("root",0)),24000,None)
        return {}
    # The browser owns the single durable copy, including the undo receipt.
    memory=brain.BeatBrain(persist=False)
    memory.load_data(req.get("memory"))
    if action=="lesson":
        from sib_studio.core.beatgen import director_lessons
        takes = req.get("plans")
        if not isinstance(takes, list) or len(takes) != 3:
            raise ValueError("Compare the three Auto Producer takes.")
        plans = [read_plan(item) for item in takes]
        if req.get("op") == "preview":
            return dict(form=director_lessons.review(plans, memory))
        if req.get("op") not in ("learn", "undo"):
            raise ValueError("Choose a comparison action.")
        form = director_lessons.teach(plans, memory, req.get("picks"), req.get("expected"),
                                      undo=req["op"] == "undo")
        return dict(form=form, memory=memory.data, hints=memory.leanings(form["style"]))
    if action=="study":
        from sib_studio.core.beatgen import study_book
        op=req.get("op")
        if op=="export":
            return dict(text=study_book.export_text(memory))
        if op not in ("save","take","import","forget","remove","reset","preview"):
            raise ValueError("Choose a study action.")
        value=read_plan(req.get("value")) if op=="take" else req.get("value")
        count=0 if op=="preview" else study_book.change(memory,op,value)
        cards=[study_book.preview(row) for row in memory.data.get("guides",[])]
        if op=="preview":
            supplied=req.get("memory")
            if not isinstance(supplied,dict) or supplied.get("guides")!=memory.data.get("guides"):
                raise ValueError("The study list changed. Choose the study again.")
            return dict(studyCards=cards)
        return dict(memory=memory.data,added=count,studyCards=cards)
    if action=="compose":
        plans=compose(req,memory)
    elif action=="compare":
        if len(req["plans"]) != 3:
            raise ValueError("Choose the three Auto Producer takes.")
        plans=[read_plan(item) for item in req["plans"]]
    else:
        plans=[edit(read_plan(req.get("plan")),req.get("edit",{}),memory)]
    p=plans[0]
    if action=="midi":
        E.write_midi(p,TMP/"song.mid")
        return {}
    if action=="chart":
        chart=E.chord_chart(p)
        if not chart:
            raise ValueError("This piano roll has no automatic chord chart.")
        return dict(chart=chart+"\n")
    if action=="rate":
        hints=memory.rate(p,req.get("liked"),focus=req.get("focus","song"))
        return dict(memory=memory.data,hints=hints)
    if action=="listen":
        local=portable(p)
        if "grid" in req:
            source=E.pattern_for_editing(local)
            audio=E.audition_step(local,req["grid"],req["bar"],req["voice"],req["step"],24000,
                                  performed=source["drum_events"],prefix=source.get("_drum_prefix"))
        else:
            audio=E.audition_notes(local,req["track"],req["notes"],24000,
                                   start=req.get("start",0.),length=req.get("length"))
        if audio is None:
            raise ValueError("Choose a note or an active drum step.")
        write_audio("output.wav",audio,24000,local)
        return {}
    if action in ("stems","recording","master"):
        rates=export_rates(p)["stems" if action=="stems" else "mix"]
        sr=req.get("sr",rates[0] if rates else 24000)
        return dict(sr=render(p,"full",sr,stems=action=="stems",recording=action=="recording",master=action=="master"))
    if action=="finisher_ab":
        part=req.get("part","full")
        passages=compare.passages(p)
        if part!="full" and part not in passages:
            part="Hook" if "Hook" in passages else next(iter(passages),"full")
        raw_p=E.finisher.change(p,profile="off")
        metrics={}
        sr=render(raw_p,part,req.get("sr",24000),report_out=metrics,match_lufs=req.get("matchLufs"))
        return dict(sr=sr,part=part,finisher=metrics)
    result=dict(takes=[data_for(take) for take in plans])
    part=req.get("part","full")
    if action=="compare" or (len(plans)>1 and part!="full" and compare.shared(plans)):
        result.update(matched(plans,part))
    elif action!="inspect":
        passages=compare.passages(p)
        if part!="full" and part not in passages:
            part="Hook" if "Hook" in passages else next(iter(passages),"full")
        result["part"]=part
        metrics={}
        # Only an edited, level-matched excerpt may inherit the audition
        # trim. Full songs and all export actions always use the print gain.
        target=req.get("previewLufs")
        if action=="render" and part!="full" and isinstance(target,(int,float)) and -55<target<=-18:
            result["previewLufs"]=target
        result["sr"]=render(p,part,req.get("sr",24000),report_out=metrics,match_lufs=result.get("previewLufs"))
        if metrics:
            result["finisher"]=metrics
    if action=="compose":
        memory.remember_song(p)
        result["memory"]=memory.data
    return result


def run(payload):
    result=handle(json.loads(payload))
    return json.dumps(result,default=lambda o:o.item() if isinstance(o,np.generic) else list(o),allow_nan=False)
