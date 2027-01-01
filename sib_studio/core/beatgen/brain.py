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

from contextlib import contextmanager
from copy import deepcopy
import json
import os
from pathlib import Path
import random
import tempfile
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
                melody_rhythms_by_tempo={}, melody_steps={}, sounds={}, history=[], mix_preferences={})


def _tempo_bucket(bpm):
    if bpm is None:
        return None
    b = float(bpm)
    return "slow" if b < 105.0 else ("mid" if b < 135.0 else "fast")


def _positive(table):
    # Old files can contain zeroes from a thumbs down. The phrase writer
    # gives even a zero-weight entry a minimum chance if it reaches its pool.
    return {k: w for k, w in table.items() if w > 0}


@contextmanager
def _publishing(path):
    """Serialize the snapshot check and replace without a persistent lock file."""
    if os.name == "nt":
        # The OS removes this even if SIB closes during the replace.
        handle = os.open(str(path)+".writing", os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_TEMPORARY)
    else:
        import fcntl
        handle = os.open(path.parent, os.O_RDONLY)
    try:
        if os.name != "nt":
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        os.close(handle)


class BeatBrain:
    def __init__(self, path=None, *, persist=True):
        self.path = (path or brain_path()) if persist else None
        self.data = _empty()
        self._snapshot = None
        if not persist:
            return
        try:
            source = Path(self.path).read_bytes()
            d = json.loads(source)
            if not isinstance(d, dict) or d.get("version") != VERSION:
                raise ValueError
            self.load_data(d)
            self._snapshot = source
        except FileNotFoundError:
            pass
        except (OSError, ValueError, RecursionError):
            # A startup read failure must not authorize replacing a library
            # with the empty defaults on the next automatic history update.
            self._snapshot = False

    def load_data(self, data):
        """Restore ratings and history independently on desktop and phone."""
        self.data = _empty()
        if not isinstance(data, dict) or data.get("version") != VERSION:
            return
        for key, default in self.data.items():
            if isinstance(data.get(key), type(default)):
                self.data[key] = data[key]
        if data.get("guides"):
            from . import director_memory
            self.data["guides"] = director_memory.library(data["guides"])
        if isinstance(data.get("recent_songs"), dict):
            self.data["recent_songs"] = data["recent_songs"]

    def save(self):
        if self.path is None:
            return  # The browser accepts or rejects the full update in one operation.
        if self._snapshot is False:
            raise OSError("Could not read the saved Beat memory. The original file was left unchanged.")
        path = Path(self.path)
        encoded = json.dumps(self.data).encode("utf-8")
        tmp = tempfile.NamedTemporaryFile(dir=path.parent, prefix=".beat-memory-", delete=False)
        try:
            with tmp:
                tmp.write(encoded)
                if os.name == "nt":
                    tmp.flush()
                    os.fsync(tmp.fileno())
            # Another window can add studies while a long song is rendering.
            # Check the exact bytes again immediately before publication.
            with _publishing(path):
                try:
                    current = path.read_bytes()
                except FileNotFoundError:
                    current = None
                if current != self._snapshot:
                    raise OSError("Beat memory changed. Reopen SIB to load the latest studies.")
                os.replace(tmp.name, path)
                self._snapshot = encoded
        finally:
            Path(tmp.name).unlink(missing_ok=True)

    def forget(self):
        before = self.data
        self.data = _empty()
        try:
            self.save()
        except OSError:
            self.data = before
            raise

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
        top = ", ".join(f"{D.STYLES[s]['name']} ({v.get('weight', 0):.0f})"
                        for s, v in styles[:3] if s in D.STYLES and v.get("weight"))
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
        before = deepcopy(self.data)
        try:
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
            if feats.get("shape"):
                from . import director_memory
                director_memory.merge(self.data, [feats])
            self.data["examples"] += 1
            self._log("learned", name or "a beat", style)
            self.save()
        except (OSError, TypeError, ValueError, KeyError):
            self.data = before
            raise

    def rate(self, plan, liked, *, focus="song"):
        """Whole-take feedback or a vote for just one aspect of the performance."""
        from . import director_memory, director_taste as taste, engine
        if not isinstance(focus, str) or focus not in taste.FOCUS or type(liked) is not bool:
            raise ValueError("Choose an aspect of the beat to rate.")
        if focus == "mix":
            from . import director_balance
            return director_balance.teach(self, plan, liked)
        # Rate what the listener could hear. A muted fader is a monitor
        # choice, so it must not teach a silent pattern or a hidden player.
        muted = engine.mix_mutes(plan)
        gains = plan.get("gains") or {}
        hidden = {part for part in engine.PARTS if part in muted or not gains.get(part, 1.)}
        if len(hidden) == len(engine.PARTS):
            raise ValueError("Unmute a part before rating this beat.")
        style = plan["style"]
        whole = focus == "song"
        directed = isinstance(plan.get("director"), dict)
        traits = {}
        if directed or not whole:
            score, width = taste.played(plan)
            if hidden:
                from copy import copy
                score = copy(score)  # Keep the verse boundary on comparison scores.
                for part in hidden:
                    score[part] = ()
            traits = taste.describe(plan, score, width)
            if {"melody", "counter"} <= hidden:
                traits.pop("verse", None)
                traits.pop("lift", None)
            if not whole and not any(name in traits for name in taste._FAMILIES[focus]):
                raise ValueError("There is no matching performance to rate here. Try the whole beat.")
        before = deepcopy(self.data)
        try:
            if whole:
                w = 1.5 if liked else -1.0
                grids = {} if "drums" in hidden else (
                    taste.drum_grids(score, width) if directed else plan_grids(plan))
                self._update_style(style, grids, w, plan.get("swing"), plan.get("bpm"))
                written = plan
                if directed:
                    notes = [n for n in score["melody"] if n[0] < width]
                    rhythms, steps = melody_features(notes, plan["root"], plan["scale"])
                    written = dict(plan, melody_rhythms=rhythms, melody_steps=steps)
                if hidden:
                    sounds = {part: sid for part, sid in plan.get("sounds", {}).items() if part not in hidden}
                    written = dict(written, sounds=sounds)
                    if "chords" in hidden:
                        written["progression"] = []
                    if "melody" in hidden:
                        written.update(melody_rhythms=[], melody_steps=[])
                for tables in self._feedback_tables(style):
                    self._rate_parts(tables, written, w)
            tables = self.data["styles"].setdefault(style, {}).setdefault("taste", {})
            if whole:
                director_memory.vote(tables, plan, liked)
            if traits:
                taste.record(tables, traits, liked, focus)
            self.data["ratings"] += 1
            self._log("liked" if liked else "disliked", plan.get("title", "beat"), style)
            self.save()
        except (OSError, TypeError, ValueError):
            self.data = before
            raise
        return self.leanings(style)

    def leanings(self, style):
        from . import director_taste as taste
        from . import director_balance
        phrases = taste.summary(taste.preferences(self, style))
        levels = director_balance.summary(director_balance.preferences(self, style))
        from . import director_lessons
        instruments = director_lessons.favourites(self, style)
        return " · ".join(s for s in (phrases, instruments, levels) if s)

    @staticmethod
    def _rate_parts(tables, plan, w):
        if plan.get("progression"):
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
