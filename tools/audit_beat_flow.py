"""Find passages worth hearing in a set of SIB plans. No audio leaves the device.

python tools/audit_beat_flow.py path/to/beat-plans [--json]
The event measurements identify listening candidates, not a quality rating.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
import os
from pathlib import Path
import sys

os.environ.setdefault("OPENBLAS_NUM_THREADS", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sib_studio.core.beatgen import drums, engine as E, studio_depth


def _gaps(score, start, end, swing):
    """Written gaps on the swung clock, not a measurement of room decay."""
    spans = sorted((drums.apply_swing(t,swing),d) for k in ("bass","melody","counter","chords")
                   for t,d,*_ in score[k] if start<=t<end)
    last=start
    for t,d in spans:
        if t>last:
            yield last,t-last
        last=max(last,t+d)
    if last<end:
        yield last,end-last


def inspect(plan):
    score,bars=E.arrange(plan)
    form=E.sections(plan)
    breaks=studio_depth.breaks(plan,form)
    swing=drums.swing_for(plan)
    seconds=15./plan["bpm"]
    cursor=0
    cells, attacks, hats, holes=[],[],[],[]
    hit=total=0
    pitches=set()
    hooks=[]
    verse_bars=0
    entry=[]
    rests=[]
    for (role,count,_,parts), gap in zip(form,breaks):
        start,stop=cursor,cursor+16*count
        cursor=stop
        if gap:
            rests.append([round((stop-gap)*seconds,3),round(gap*seconds,3)])
        if role not in ("Verse","Hook","Loop","Loop A","Loop B"):
            continue
        kit=[(t,k) for t,k,_ in score["drums"] if start-.12<=t<stop-.12]
        kicks={round(t) for t,k in kit if k=="kick"}
        if "bass" in parts and "drums" in parts:
            low=[round(t) for t,*_ in score["bass"] if start<=t<stop]
            total+=len(low)
            hit+=sum(t in kicks for t in low)
        if role=="Verse":
            if "drums" in parts and parts & {"chords","melody","counter","bass"}:
                verse_bars+=count
                holes.extend((t,d) for t,d in _gaps(score,start,stop-gap,swing) if d>=8)
            continue
        opening=[]
        if "melody" in parts:
            hooks.append(round(start*seconds,3))
        for base in range(start,stop-31,32):
            cell=tuple((round((t-base)*2),m) for t,d,m,v in score["melody"] if base<=t<base+32)
            if cell:
                cells.append(cell)
                pitches.update(m for _,m in cell)
                opening.append(cell)
            if "drums" in parts:
                attacks.append(tuple(sorted(k-base for k in kicks if base<=k<base+32)))
                hats.append(tuple(round((t-base)*2) for t,k in kit if k in ("hat","shaker","openhat")
                                  and base-.12<=t<base+31.88))
        if opening:
            entry.append(opening)
    return dict(bars=bars, bpm=plan["bpm"], hook_starts=hooks,
                hook_phrases=len(cells), different_phrases=len(set(cells)),
                most_repeated=max(Counter(cells).values(),default=0),
                hook_pitches=len(pitches), different_openings=len({v[0] for v in entry}),
                different_endings=len({v[-1] for v in entry}),
                kick_phrases=len(set(attacks)), hat_phrases=len(set(hats)),
                bass_on_kick=hit, bass_attacks=total, verse_bars=verse_bars,
                long_verse_gaps=[[round(t*seconds,3),round(d*seconds,3)] for t,d in holes],
                planned_breaks=rests)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--json",action="store_true")
    args=parser.parse_args()
    paths=sorted(args.directory.glob("*.sibbeat.json")) if args.directory.is_dir() else [args.directory]
    if not paths:
        parser.error("No editable .sibbeat.json files found.")
    result={}
    for path in paths:
        name=path.name.removesuffix(".sibbeat.json")
        result[name]=r=inspect(E.load_plan_json(path))
        if not args.json:
            print(f"{name} | {r['different_phrases']}/{r['hook_phrases']} distinct two-bar lead phrases | "
                  f"{r['different_endings']} endings | {r['kick_phrases']} kick / {r['hat_phrases']} hat phrases | "
                  f"{r['bass_on_kick']}/{r['bass_attacks']} bass attacks on kicks | "
                  f"{len(r['long_verse_gaps'])} pitched rests >= two beats in verses")
            if r["long_verse_gaps"]:
                print("  Check at", ", ".join(f"{t:g}s ({dur:g}s)" for t,dur in r["long_verse_gaps"]))
    if args.json:
        print(json.dumps(result,indent=2))


if __name__=="__main__":
    main()
