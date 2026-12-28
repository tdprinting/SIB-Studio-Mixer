"""Song versions: named snapshots of the whole song ("before mixing", "mix v2", "radio edit").

A version is the song's settings (tracks, clips, effects, lyrics…) saved as JSON in the song's
Versions folder. The audio itself is shared with the song (SIB never deletes recorded audio),
so versions are tiny and restoring one is instant (and undoable).
"""
from __future__ import annotations

import json
import os
import re
import time


def versions_dir(project):
    return os.path.join(project.folder, "Versions")


def save_version(project, name, note="", auto=False):
    from .project import _json_default
    d = versions_dir(project)
    os.makedirs(d, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H%M%S")
    slug = re.sub(r"[^A-Za-z0-9 _-]+", "", name).strip().replace(" ", "_")[:40] or "version"
    path = os.path.join(d, f"{ts}_{slug}.json")
    state = project.to_dict()
    clips = sum(len(t.clips) for t in project.tracks)
    data = dict(name=name, note=note, created=time.time(), auto=auto,
                summary=dict(tracks=len(project.tracks), clips=clips,
                             effects=sum(len(t.fx) for t in project.tracks)),
                state=state)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, default=_json_default)
    return path


def list_versions(project):
    d = versions_dir(project)
    out = []
    if not os.path.isdir(d):
        return out
    for f in os.listdir(d):
        if not f.endswith(".json"):
            continue
        p = os.path.join(d, f)
        try:
            with open(p, encoding="utf-8") as fh:
                data = json.load(fh)
            out.append(dict(path=p, name=data.get("name", f), note=data.get("note", ""),
                            created=data.get("created", os.path.getmtime(p)), auto=data.get("auto", False),
                            summary=data.get("summary", {})))
        except Exception:
            continue
    return sorted(out, key=lambda v: v["created"], reverse=True)


def restore(project, path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    project.load_state(data["state"])
    project.dirty = True
    for t in project.tracks:
        try:
            project.invalidate(t)
        except Exception:
            pass
    return data.get("name", "")


def delete(path):
    try:
        os.remove(path)
        return True
    except OSError:
        return False
