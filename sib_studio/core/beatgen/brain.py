"""The Beat Brain: an offline memory that learns your taste.

It is statistical learning, not a giant neural network: every beat you feed it (or rate) updates
running averages and counts:
  - drum grids per style: how often each drum hits on each of the 16 steps
  - swing and tempo per style
  - chord progressions (as scale degrees) and how much you liked them
  - melody rhythms and the size of melody steps
  - which instruments you keep for each part
The generator mixes these with its built-in rules. The more it hears, the more weight it gives
what it learned (up to 70 %), so beats drift toward what you like. Everything stays on this PC.
"""
from __future__ import annotations

from copy import deepcopy
import json
import os
import random
import time

from . import drums as D
from . import theory as T

VERSION = 1
MAX_CONFIDENCE = .7


def brain_path():
    from ..paths import app_dir
    return os.path.join(app_dir(), "beat_brain.json")


def _empty():
    return dict(version=VERSION, examples=0, ratings=0, styles={}, progressions={}, melody_rhythms={},
                melody_rhythms_by_tempo={}, melody_steps={}, sounds={}, history=[])


def _tempo_bucket(bpm):
    if bpm is None:
        return None
    b = float(bpm)
    return "slow" if b < 105.0 else ("mid" if b < 135.0 else "fast")


def _positive(table):
    # Old files can contain zeroes from a thumbs down. The phrase writer
    # gives even a zero-weight entry a minimum chance if it reaches its pool.
    return {k: w for k, w in table.items() if w > 0}


class BeatBrain:
    def __init__(self, path=None):
        self.path = path or brain_path()
        self.data = _empty()
        try:
            with open(self.path, encoding="utf-8") as fh:
                d = json.load(fh)
            self.load_data(d)
        except (OSError, ValueError):
            pass

    def load_data(self, data):
        """Restore ratings and history independently on desktop and phone."""
        self.data = _empty()
        if not isinstance(data, dict) or data.get("version") != VERSION:
            return
        for key, default in self.data.items():
            if isinstance(data.get(key), type(default)):
                self.data[key] = data[key]
        if isinstance(data.get("recent_songs"), dict):
            self.data["recent_songs"] = data["recent_songs"]

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh)
        os.replace(tmp, self.path)

    def forget(self):
        self.data = _empty()
        self.save()

    def recent_songs(self, style):
        rows = self.data.get("recent_songs", {}).get(style)
        if not isinstance(rows, list):
            return []
        # Legacy entries may omit player identities, but rhythm and
        # contour must still be numeric to compare them to a new song.
        return [row for row in rows[-8:] if isinstance(row, dict)
                and all(isinstance(row.get(key), list)
                        and all(isinstance(n, (int, float)) for n in row[key])
                        for key in ("onsets", "contour"))]

    def remember_song(self, plan):
        """Anti-repetition memory is separate from the user's musical ratings."""
        from .variation import signature
        style = plan["style"]
        item = signature(plan)
        recent = self.recent_songs(style)
        if item and (not recent or recent[-1] != item):
            # A, B, A makes A the last heard song. Do not let replays
            # consume two of the eight slots or change the user's ratings.
            fresh = [old for old in recent if old != item]
            self.data.setdefault("recent_songs", {})[style] = (fresh + [item])[-8:]
            try:
                self.save()
            except OSError:
                pass  # A read-only directory should never prevent playback.

    # ------------------------------------------------------------ what it knows
    def summary(self):
        d = self.data
        styles = sorted(d["styles"].items(), key=lambda kv: -kv[1].get("weight", 0))
        top = ", ".join(f"{D.STYLES[s]['name']} ({v['weight']:.0f})" for s, v in styles[:3] if s in D.STYLES)
        return dict(examples=d["examples"], ratings=d["ratings"], top_styles=top,
                    progressions=len(d["progressions"]))

    def confidence(self, style):
        w = self.data["styles"].get(style, {}).get("weight", 0.0)
        return min(MAX_CONFIDENCE, w / (w + 4.0))

    def grids(self, style):
        return self.data["styles"].get(style, {}).get("grids")

    def style_stats(self, style):
        return self.data["styles"].get(style, {})

    def _tables(self, style):
        # Keep the original aggregate for the inspector and for v1 memories
        # that predate per-style feedback. A new style starts with empty tables.
        if not style:
            return self.data
        stats = self.style_stats(style)
        return stats.get("taste", self.data) if stats else {}

    def progressions(self, mood=None, *, style=None):
        p = self._tables(style).get("progressions", {})
        if mood:
            out = dict(p.get(mood) or {})
            # Also blend in reference-learned progressions stored by scale ("major" / "minor")
            scale_bucket = "major" if mood in ("romantic", "happy") else "minor"
            for k, w in (p.get(scale_bucket) or {}).items():
                out[k] = round(out.get(k, 0.0) + 0.75 * w, 3)
            if out or style:
                return _positive(out)
        merged = {}
        for tab in p.values():
            for k, w in tab.items():
                merged[k] = merged.get(k, 0) + w
        return _positive(merged)

    def melody_rhythms(self, bpm=None, *, style=None):
        tables = self._tables(style)
        bucket = _tempo_bucket(bpm)
        by_t = tables.get("melody_rhythms_by_tempo") or {}
        merged = dict(tables.get("melody_rhythms") or {})
        if bucket and isinstance(by_t, dict) and by_t.get(bucket):
            for k, w in by_t[bucket].items():
                merged[k] = round(merged.get(k, 0.0) + 1.5 * w, 3)
        return _positive(merged)

    def melody_steps(self, *, style=None):
        return _positive(self._tables(style).get("melody_steps", {}))

    def favourite_sound(self, part, rng=None, *, style=None):
        tab = self._tables(style).get("sounds", {}).get(part)
        if not tab:
            return None
        good = {k: w for k, w in tab.items() if w > 0.5}
        if not good:
            return None
        if rng is not None:
            ks = list(good)
            return rng.choices(ks, [good[k] for k in ks])[0]
        return max(good, key=good.get)

    def suggestions(self, style, mood, seed):
        """Sample optional influences once, without advancing the composer's RNG."""
        confidence = self.confidence(style)
        if not confidence:
            return {}
        stats = self.style_stats(style)
        rng = random.Random(seed ^ 0xB34A)
        # Draw the gates first. Adding a favourite shouldn't change whether
        # this take follows a chart. Keep most tempos and charts home-grown.
        tempo, harmony, melody, sound = (rng.random() for _ in range(4))
        result = {}
        if tempo < .5 * confidence and stats.get("bpm"):
            result["bpm"] = rng.choice(stats["bpm"])
        if melody < confidence:
            result["melody"] = True
        charts = self.progressions(mood, style=style)
        if (charts and style == "country" and "taste" not in stats
                and confidence == MAX_CONFIDENCE):
            # Established v1 country charts used a separate writer from
            # band turnarounds. Keep that chart mix until new feedback.
            result["progression"] = T.pick_progression(mood, rng, charts, confidence)
        elif charts and harmony < .5 * confidence:
            key = rng.choices(list(charts), weights=list(charts.values()))[0]
            try:
                degrees = [int(d) for d in key.split("-")]
            except ValueError:
                degrees = []
            if 2 <= len(degrees) <= 8 and all(0 <= d < 7 for d in degrees):
                result["progression"] = degrees
        if sound < confidence:
            # Leave two seats for the current band, even after many likes.
            parts = [part for part in ("melody", "chords", "counter")
                     if self.favourite_sound(part, style=style)]
            if parts:
                part = rng.choice(parts)
                result["sounds"] = {part: self.favourite_sound(part, rng, style=style)}
        return result

    # ------------------------------------------------------------ learning
    def _feedback_tables(self, style):
        return self.data, self.data["styles"][style]["taste"]

    def _update_style(self, style, grids, weight, swing=None, bpm=None):
        st = self.data["styles"].setdefault(style, {})
        st.setdefault("grids", {})
        w0 = st.get("weight", 0.)
        if "taste" not in st:
            # Only a single-style v1 file has unambiguous provenance. Never
            # attribute a whole mixed library to the next band being rated.
            st["taste"] = {}
            if w0 > 0 and len(self.data["styles"]) == 1:
                for key in ("progressions", "sounds", "melody_steps", "melody_rhythms",
                            "melody_rhythms_by_tempo"):
                    st["taste"][key] = deepcopy(self.data[key])
        w1 = max(0.0, w0 + weight)
        if weight > 0:
            for v, g in grids.items():
                old = st["grids"].get(v, D.STYLES.get(style, D.STYLES["trap"])["grids"].get(v, [0.0] * 16))
                st["grids"][v] = [round((o * w0 + n * weight) / max(w1, 1e-9), 4) for o, n in zip(old, g)]
            if swing is not None:
                st["swing"] = round((st.get("swing", swing) * w0 + swing * weight) / max(w1, 1e-9), 4)
            if bpm:
                st["bpm"] = (st.get("bpm", []) + [round(bpm, 1)])[-40:]
        else:                                   # disliked: push the learned grid away from this pattern
            tmpl = D.STYLES.get(style, D.STYLES["trap"])["grids"]
            for v, g in grids.items():
                old = st["grids"].get(v) or list(tmpl.get(v, [0.0] * 16))
                st["grids"][v] = [round(max(0.0, min(1.0, o - 0.15 * (n - o))), 4) for o, n in zip(old, g)]
        st["weight"] = w1

    def learn_reference(self, feats, name="", weight=1.0):
        """Learn from a beat SIB listened to (Beat Maker reference, or your Beat Library)."""
        style = feats.get("style", "trap")
        self._update_style(style, feats["grids"], weight, feats.get("swing"), feats.get("bpm"))
        scale_bucket = "major" if feats.get("scale") == "major" else "minor"
        style_mood = D.STYLES.get(style, {}).get("mood", "dark")
        key = "-".join(str(int(d)) for d in feats.get("progression", [])[:4])
        if key:
            for tables in self._feedback_tables(style):
                for bucket in {scale_bucket, style_mood}:
                    tab = tables.setdefault("progressions", {}).setdefault(bucket, {})
                    tab[key] = round(tab.get(key, 0) + weight, 3)
        self.data["examples"] += 1
        self._log("learned", name or "a beat", style)
        self.save()

    def rate(self, plan, liked):
        """Thumbs up / down on a generated beat."""
        w = 1.5 if liked else -1.0
        grids = plan_grids(plan)
        self._update_style(plan["style"], grids, w, plan.get("swing"), plan.get("bpm"))
        for tables in self._feedback_tables(plan["style"]):
            self._rate_parts(tables, plan, w)
        self.data["ratings"] += 1
        self._log("liked" if liked else "disliked", plan.get("title", "beat"), plan["style"])
        self.save()

    @staticmethod
    def _rate_parts(tables, plan, w):
        mood_tab = tables.setdefault("progressions", {}).setdefault(plan.get("mood", "dark"), {})
        key = "-".join(str(d) for d in plan["progression"])
        mood_tab[key] = round(max(0.0, mood_tab.get(key, 0) + w), 3)
        tb = _tempo_bucket(plan.get("bpm"))
        by_t = tables.setdefault("melody_rhythms_by_tempo", {})
        tb_tab = by_t.setdefault(tb, {}) if tb else None
        for pat in plan.get("melody_rhythms", []):
            t = tables.setdefault("melody_rhythms", {})
            t[pat] = round(max(0.0, t.get(pat, 0) + w), 3)
            if tb_tab is not None:
                tb_tab[pat] = round(max(0.0, tb_tab.get(pat, 0) + w), 3)
        for step in plan.get("melody_steps", []):
            t = tables.setdefault("melody_steps", {})
            k = str(max(-5, min(5, step)))
            t[k] = round(max(0.0, t.get(k, 0) + 0.2 * w), 3)
        for part, sid in plan.get("sounds", {}).items():
            t = tables.setdefault("sounds", {}).setdefault(part, {})
            t[sid] = round(t.get(sid, 0) + w, 3)

    def _log(self, what, name, style):
        self.data["history"] = (self.data["history"] + [dict(t=time.time(), what=what, name=name, style=style)])[-200:]


def plan_grids(plan):
    """Turn a plan's drum events back into 16-step hit probabilities."""
    bars = max(1, plan.get("loop_bars", 4))
    counts = {v: [0.0] * 16 for v in D.VOICES}
    for st, v, _ in plan.get("drum_events", []):
        if v in counts and abs(st - round(st)) < 1e-6:
            counts[v][int(round(st)) % 16] += 1
    return {v: [min(1.0, c / bars) for c in g] for v, g in counts.items()}


def melody_features(notes, root, scale):
    """Melody rhythms (one 'x...' string per bar) and scale-step sizes, for learning."""
    bars = {}
    for st, *_ in notes:
        bars.setdefault(int(st) // 16, set()).add(int(st) % 16)
    rhythms = ["".join("x" if i in s else "." for i in range(16)) for s in bars.values()]
    degs = T.melody_degrees(notes, root, scale)
    steps = [b - a for a, b in zip(degs, degs[1:])]
    return rhythms[:8], steps[:64]
