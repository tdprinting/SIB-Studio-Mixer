"""Compare a real mobile worker export with the native Windows engine."""
from __future__ import annotations

from base64 import b64decode
from io import BytesIO
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mobile import studio
from sib_studio.core.beatgen import engine as E, workstation


def equal(a, b, key="plan"):
    if isinstance(a, dict) and isinstance(b, dict):
        assert a.keys() == b.keys(), (key, a.keys() ^ b.keys())
        for name in a:
            equal(a[name], b[name], key+"."+name)
    elif isinstance(a, list) and isinstance(b, list):
        assert len(a) == len(b), (key, len(a), len(b))
        for i, (x, y) in enumerate(zip(a,b)):
            equal(x,y,f"{key}[{i}]")
    elif isinstance(a, (float,int)) and isinstance(b, (float,int)):
        assert math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-9), (key,a,b)
    else:
        assert a == b, (key,a,b)


def vocal_fixture(full_song=False):
    """A deterministic desktop composition. No recording or identifying data is exchanged."""
    from types import SimpleNamespace
    from sib_studio.core import vocal_analysis as a, vocal_fit
    take = SimpleNamespace(sr=44100, bpm=144., beat_offset_s=0., time_sig=4, key_root=9,
                           key_scale="Minor", markers=((0., "Verse", "section"), (10/3, "Hook", "section")))
    phr = tuple(a.Phrase(b*5/3+.16, b*5/3+1.25, .5+b/10) for b in range(6))
    profile = a.VocalAnalysis(10., 144., .93,
                              tuple(a.Onset(p.start,.8) for p in phr), phr, (),
                              tuple(a.Note(p.start,p.end,m,.9) for p,m in zip(phr,(57,60,64,62,60,57))),
                              9,"minor",.8,.86, (.57,)*70+(.88,)*130)
    return vocal_fit.compose(take, profile, vocal_fit.Options(style="trap",full_song=full_song), seed=7283).plan


def check_transfer(plan, request, path):
    """Check instrument IDs, section data and the actual MIDI stream."""
    mobile = E.deserialize_plan(request["plan"])
    local = workstation.playback_plan(mobile, desktop=True)
    assert not local.get("_fallbacks"), local.get("_fallbacks")
    equal(E.serializable_plan(plan), E.serializable_plan(local))
    midi = b64decode(request["midi"])
    for version in (plan, local):
        E.write_midi(version, path)
        assert path.read_bytes() == midi, "MIDI changes across platforms"
    with sf.SoundFile(BytesIO(b64decode(request["wav"]))) as file:
        rate = file.samplerate
        assert file.subtype == ("PCM_24" if request.get("master") else "PCM_16")
        assert rate == (44100 if request.get("master") else 24000)
        y = file.read(dtype="float32")
    return midi, y, rate


def check_audio(x, y, midi, *, master=False):
    assert x.shape == y.shape and np.isfinite(y).all(), (x.shape,y.shape)
    energy = float(np.mean(x*x))
    assert energy > 1e-6
    error = 10*math.log10(max(1e-16,float(np.mean((x-y)**2))/energy))
    # The full 24-bit prints get a tighter limit than the 16-bit previews.
    assert error < (-70 if master else -58), f"Audio changed on transfer ({error:.1f} dB relative)"
    return f"{len(midi)} MIDI bytes, {len(x)} stereo frames, relative error {error:.1f} dB"


def check_ranked(request):
    """Exercise the actual 12-draft search and all three matched stereo clips."""
    from sib_studio.core.beatgen import compare
    plans = workstation.compose(True, **request["options"])
    assert [p["take"] for p in plans] == ["Hook", "Space", "Bounce"]
    takes = request["ranked"]
    assert len(takes) == 3
    clips = compare.render(plans, request["part"], 24000)
    assert len(clips) == 3
    results = []
    for i, (plan, data) in enumerate(zip(plans, takes)):
        midi, y, rate = check_transfer(plan, data, studio.TMP/"ranked.mid")
        studio.write_audio("clip.wav", clips[i], rate, plan)
        x, _ = sf.read(studio.TMP/"clip.wav", dtype="float32")
        results.append(plan["take"]+" "+check_audio(x, y, midi))
    return " | ".join(results)


def verify(request):
    with TemporaryDirectory() as tmp:
        studio.TMP = Path(tmp)
        if "ranked" in request:
            return check_ranked(request)
        if request["options"].get("vocal_fixture"):
            plan = vocal_fixture(request["options"].get("full_song",False))
        else:
            options = dict(request["options"])
            recipe = request.get("recipe") or {}
            if "pin" in recipe:
                from sib_studio.core.beatgen import brain, study_book
                library = brain.BeatBrain(str(Path(tmp)/"brain.json"))
                study_book.change(library, "save", recipe["pin"])
                study_book.pin(options, library, 1)
            plan, = workstation.compose(False, **options)
            if "edit" in recipe:
                from sib_studio.core.beatgen import director_moves
                plan = director_moves.apply(plan, recipe["edit"])
        midi, y, rate = check_transfer(plan, request, Path(tmp)/"take.mid")
        if request["part"] == "full":
            # Exercise Windows rendering independently of the phone adapter.
            x = E.render_mix(plan, rate)
        else:
            studio.render(plan, request["part"], rate)
            x, _ = sf.read(Path(tmp)/"output.wav", dtype="float32")
        return check_audio(x, y, midi, master=request.get("master", False))


if __name__ == "__main__":
    if "--vocal-fixture" in sys.argv:
        print(json.dumps(E.serializable_plan(vocal_fixture("--extended" in sys.argv))))
    elif "--stream" in sys.argv:
        # One native interpreter for an entire preset sweep. Each check still
        # rebuilds the score independently and uses its own temporary files.
        for line in sys.stdin:
            query = json.loads(line)
            if "get_fixture" in query:
                result = E.serializable_plan(vocal_fixture(query["get_fixture"]))
            else:
                result = verify(query)
            print(json.dumps(result), flush=True)
    else:
        print(verify(json.load(sys.stdin)))
