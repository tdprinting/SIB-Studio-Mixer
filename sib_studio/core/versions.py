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
from uuid import uuid4


def versions_dir(project):
    return os.path.join(project.folder, "Versions")


def _belongs_to(project, data):
    """Several .sibproj files can share one folder, including Save As copies."""
    state = data.get("state")
    if not isinstance(state, dict) or not isinstance(state.get("tracks"), list):
        return False
    filename = os.path.basename(project.saved_path) if project.saved_path else ""
    if "project_file" in data:
        return bool(filename and os.path.normcase(data["project_file"]) == os.path.normcase(filename))
    # Earlier versions only stored the project name. Prefer the matching
    # filename when a different project in the folder has the same title.
    name = state.get("name")
    if not isinstance(name, str) or not name:
        return False
    if filename and os.path.normcase(name) == os.path.normcase(os.path.splitext(filename)[0]):
        return True
    return (name == project.name and
            not (filename and os.path.isfile(os.path.join(project.folder, name + ".sibproj"))))


def save_version(project, name, note="", auto=False):
    d = versions_dir(project)
    os.makedirs(d, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H%M%S")
    slug = re.sub(r"[^A-Za-z0-9 _-]+", "", name).strip().replace(" ", "_")[:40] or "version"
    # Repeated saves (including automatic pre-restore copies) can share a second.
    path = os.path.join(d, f"{ts}_{slug}_{uuid4().hex[:12]}.json")
    state = project.to_dict()
    clips = sum(len(t.clips) for t in project.tracks)
    data = dict(name=name, note=note, created=time.time(), auto=auto,
                summary=dict(tracks=len(project.tracks), clips=clips,
                             effects=sum(len(t.fx) for t in project.tracks)),
                state=state)
    if project.saved_path:
        data["project_file"] = os.path.basename(project.saved_path)
    project._write_snapshot(path, data)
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
            if not _belongs_to(project, data):
                continue
            out.append(dict(path=p, name=data.get("name", f), note=data.get("note", ""),
                            created=data.get("created", os.path.getmtime(p)), auto=data.get("auto", False),
                            summary=data.get("summary", {})))
        except Exception:
            continue
    return sorted(out, key=lambda v: v["created"], reverse=True)


def restore(project, path, *, before_restore=None):
    from .project import Project
    directory = os.path.normcase(os.path.realpath(versions_dir(project)))
    if os.path.dirname(os.path.normcase(os.path.realpath(path))) != directory:
        raise ValueError("Choose a version from this song’s Versions folder.")
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not _belongs_to(project, data):
        raise ValueError("This version does not belong to the current song.")
    state = data["state"].copy()
    if state.get("sr") != project.sr:
        raise ValueError(f"This version uses a different sample rate. Open its original song at {state.get('sr')} Hz.")
    state.pop("name", None)  # A snapshot cannot change the open project's identity.
    # Parse the whole snapshot before touching the working song or its history.
    candidate = Project(project.name, project.sr, folder=project.folder)
    candidate.load_state(state)
    for fid, info in candidate.pool.files.items():
        current = project.pool.files.get(fid)
        if current and os.path.normcase(current["path"]) != os.path.normcase(info["path"]):
            raise ValueError("This version refers to different audio for an existing clip.")
    for fid in {clip.file_id for track in candidate.tracks for clip in track.clips}:
        if fid not in candidate.pool.files or not os.path.isfile(candidate.pool.path(fid)):
            info = candidate.pool.files.get(fid, {})
            raise ValueError(f"Missing audio in this version: {info.get('path', fid)}")
    if before_restore is not None:
        before_restore()
    project.load_state(state)
    project.dirty = True
    project.invalidate()
    return data.get("name", "")


def delete(path):
    try:
        os.remove(path)
        return True
    except OSError:
        return False
