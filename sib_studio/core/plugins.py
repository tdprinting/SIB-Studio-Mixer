"""Third-party VST3 plugins (EQs, auto-tune, reverbs…) inside SIB Studio, via Spotify's pedalboard.

A plugin lives in an effect slot ("vst3") like any built-in effect: the slot stores the plugin's
path and its full state (base64), so the song re-opens with the same settings. Rendering uses a
cached plugin instance per path; the GUI opens the plugin's own window on a separate instance and
copies the state back when the window closes.

Plugin folders scanned: the standard VST3 folders (system and per-user) plus any folders added in
the app. SIB installs downloaded plugins to the per-user folder, which needs no admin rights.
"""
from __future__ import annotations

import base64
import json
import os
import threading

import numpy as np

try:
    import pedalboard as _pb
except Exception:       # pragma: no cover - optional dependency
    _pb = None

_lock = threading.RLock()
_render_cache = {}        # path -> (plugin, applied_state)


def available():
    return _pb is not None


def user_vst3_dir():
    from .paths import user_vst3_dir as _u
    return _u()


def _cfg_path():
    from .paths import app_dir
    return os.path.join(app_dir(), "plugins.json")


def load_cfg():
    try:
        with open(_cfg_path(), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {"dirs": [], "plugins": [], "failed": {}}


def save_cfg(cfg):
    try:
        with open(_cfg_path(), "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=1)
    except Exception:
        pass


def plugin_dirs(cfg=None):
    cfg = cfg or load_cfg()
    from .paths import system_vst3_dirs
    dirs = system_vst3_dirs() + [user_vst3_dir()] + list(cfg.get("dirs", []))
    seen, out = set(), []
    for d in dirs:
        k = os.path.normcase(os.path.abspath(d))
        if k not in seen:
            seen.add(k)
            out.append(d)
    return out


def find_vst3(dirs):
    """All *.vst3 bundles/files under the folders (a bundle is a folder ending in .vst3)."""
    found = []
    for root in dirs:
        if not os.path.isdir(root):
            continue
        for cur, subdirs, files in os.walk(root):
            for s in list(subdirs):
                if s.lower().endswith(".vst3"):
                    bundle = os.path.join(cur, s)
                    inner = os.path.join(bundle, "Contents", "x86_64-win", s)   # load the 64-bit binary inside
                    found.append(inner if os.path.isfile(inner) else bundle)
                    subdirs.remove(s)            # don't walk inside the bundle
            for f in files:
                if f.lower().endswith(".vst3"):
                    found.append(os.path.join(cur, f))
    return sorted(set(found), key=lambda p: os.path.basename(p).lower())


def plugin_names(path):
    """Some .vst3 files contain several plugins (e.g. Airwindows); -> list of names."""
    if not available():
        return []
    try:
        return list(_pb.VST3Plugin.get_plugin_names_for_file(path))
    except Exception:
        return []


def scan(progress=None):
    """Find plugins and check each one loads. -> list of dict(path, name, label, category)."""
    cfg = load_cfg()
    paths = find_vst3(plugin_dirs(cfg))
    out, failed = [], {}
    for i, p in enumerate(paths):
        if progress:
            progress(f"Checking {os.path.basename(p)}…", i / max(1, len(paths)))
        names = plugin_names(p)
        if not names:
            try:
                pl = _pb.load_plugin(p)
                names = [pl.name]
            except Exception as e:
                failed[p] = str(e)[:200]
                continue
        for n in names:
            out.append(dict(path=p, name=n, label=n if len(names) == 1 else f"{n}",
                            vendor=os.path.basename(p).rsplit(".", 1)[0], category=guess_category(n, p)))
    cfg["plugins"], cfg["failed"] = out, failed
    save_cfg(cfg)
    return out


def known():
    return load_cfg().get("plugins", [])


CATEGORY_WORDS = [
    ("Pitch", ("tune", "pitch", "graillon", "melod", "voice", "vox", "harmon")),
    ("EQ & Filter", ("eq", "equal", "filter", "nova", "pultec", "tilt")),
    ("Dynamics", ("kotelnikov", "comp", "limit", "gate", "ott", "dynamic", "squash", "leveler", "clipper")),
    ("Space", ("verb", "delay", "echo", "room", "hall", "space", "plate", "dragonfly")),
    ("Color", ("tape", "satur", "tube", "drive", "dist", "warm", "chow", "console")),
    ("Mix", ("analy", "meter", "span", "scope")),
]


def guess_category(name, path=""):
    s = (name + " " + os.path.basename(path)).lower()
    for cat, words in CATEGORY_WORDS:
        if any(w in s for w in words):
            return cat
    return "Plugins"


# ------------------------------------------------------------------ instances
def load(path, name="", state_b64=""):
    """A fresh plugin instance (for the editor window)."""
    if not available():
        raise RuntimeError("Plugin support (pedalboard) isn't installed")
    pl = _pb.load_plugin(path, plugin_name=name or None) if name else _pb.load_plugin(path)
    if state_b64:
        set_state(pl, state_b64)
    return pl


def get_state(pl):
    try:
        return base64.b64encode(pl.raw_state).decode("ascii")
    except Exception:
        return ""


def set_state(pl, state_b64):
    try:
        pl.raw_state = base64.b64decode(state_b64)
    except Exception:
        pass


def param_summary(pl, limit=8):
    out = []
    try:
        for k, prm in list(pl.parameters.items())[:limit]:
            out.append(f"{k}: {prm}")
    except Exception:
        pass
    return out


def process(x, sr, path, name="", state_b64=""):
    """Run audio (samples, channels) through the plugin; cached instance per path+name."""
    key = (path, name)
    with _lock:
        hit = _render_cache.get(key)
        if hit is None:
            pl = load(path, name)
            hit = [pl, None]
            _render_cache[key] = hit
        pl = hit[0]
        if state_b64 != hit[1]:
            if state_b64:
                set_state(pl, state_b64)
            hit[1] = state_b64
        a = np.ascontiguousarray(np.asarray(x, np.float32).T)
        try:
            y = pl.process(a, float(sr), reset=True)
        except Exception:
            if a.shape[0] == 1:             # some plugins only accept stereo
                y = pl.process(np.repeat(a, 2, axis=0), float(sr), reset=True)
            else:
                raise
        return np.asarray(y, np.float32).T


def forget(path=None):
    with _lock:
        if path is None:
            _render_cache.clear()
        else:
            for k in [k for k in _render_cache if k[0] == path]:
                _render_cache.pop(k, None)
