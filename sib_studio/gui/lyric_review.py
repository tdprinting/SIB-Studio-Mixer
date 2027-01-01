"""Read a one-use timing confirmation on the GUI thread. No project writes."""
from __future__ import annotations

from dataclasses import dataclass

from ..core.beatgen import compare, engine, flow_coach, word_room


@dataclass(frozen=True)
class Check:
    draft: dict  # Only this field and the passage go to the score worker.
    prompt: str
    revision: tuple


def _clock(samples, rate):
    minutes, tenths = divmod(round(10*samples/rate), 600)
    return f"{minutes}:{tenths/10:04.1f}"


def _name(value, fallback):
    return " ".join(str(value or "").split())[:72] or fallback


def _pending_form(host, sections):
    """The section strip can hold edits that have not reached the rendered take."""
    if len(host._sec_widgets) != len(sections):
        return True
    for (_, bars, _, parts), (_, _, count, checks) in zip(sections, host._sec_widgets):
        if count.currentData() != bars or any(
                box.isChecked() != (part in parts or part == "melody" and "melody_soft" in parts)
                for part, box in checks.items()):
            return True
    fx = host.plan.get("transitions") or {}
    return (host.drop_combo.currentData() != fx.get("hook_drop_beats", .5)
            or host.final_drop_combo.currentData() != fx.get("final_hook_drop_beats")
            or host.tape_stop_chk.isChecked() != bool(fx.get("bridge_tape_stop"))
            or host.intro_sweep_chk.isChecked() != bool(fx.get("intro_sweep", True)))


def capture(host, passage):
    """A chart can follow a preview while old taps survive. Always ask about their origin."""
    plan = host.plan
    project = getattr(host.state, "project", None)
    panel = getattr(host.win, "lyrics", None)
    if not plan or not project or not panel or panel.state.project is not project:
        raise ValueError("Open the song and its editable beat to check lyric timing.")
    if host.sequencer.has_pending() or any(host.pianoroll.has_pending(p) for p in engine.PARTS if p != "drums"):
        raise ValueError("Finish your drum or Piano Roll edits before checking lyrics.")
    if plan.get("_fallbacks"):
        raise ValueError("Reopen this beat with its original instruments before checking lyrics.")
    if host._mixer().get("solo") or any(t.solo for t in project.mix_tracks()):
        raise ValueError("Turn off Solo in the project and Beat Maker before checking lyrics.")
    sheet = project.lyrics
    if not sheet.get("timings"):
        raise ValueError("In Lyrics, use Tap-sync or Timing → Cue line at playhead. Grid positions alone don’t count.")
    if (project.time_sig != 4 or project.beat_offset_s != 0 or project.bpm != plan["bpm"]
            or not 4000 <= project.sr <= 768000):
        raise ValueError(f"Use this take’s full-song timing at {plan['bpm']:g} BPM in 4/4 with bar 1 at 0:00.")
    if sheet.get("timings_need_sync"):
        raise ValueError("These cues came from a different or unverified clock. In Lyrics choose Timing → Clear all timing, then Tap-sync on this beat.")
    chart = flow_coach.project_map(project)
    if not chart or chart != flow_coach.clean_snapshot(getattr(host._unit_proc_stems, "flow", None)):
        raise ValueError("Open the matching beat and timed sheet. Check the backing and its start position.")
    sections = engine.sections(plan)
    if _pending_form(host, sections):
        raise ValueError("Finish your arrangement and transition edits before checking lyrics.")
    total = sum(n for _, n, *_ in sections)
    group = compare.runs(sections).get(passage) or compare.passages(plan).get(passage)
    if not group or total != len(chart["bars"]):
        raise ValueError("Choose a phrase on the complete take.")
    # project_map checks the active backing file IDs and both start offsets.
    frames = int(total*240*project.sr/project.bpm)
    if any(c.length < frames-1 for t in project.beat_tracks() if not t.mute
           for c in t.clips if not c.muted):
        raise ValueError("Use the full backing from bar 1 through the end of this take.")
    try:
        rows = [[ln.index, ln.time, ln.bars] for ln in panel.sheet().lines
                if ln.time is not None and ln.text.strip()]
    except (ValueError, TypeError, OverflowError, AttributeError):
        raise ValueError("Check the line cues in Lyrics.") from None
    draft = dict(map=chart, rate=project.sr, bpm=project.bpm, meter=project.time_sig,
                 offset=project.beat_offset_s, rows=rows)
    windows = word_room._windows(chart, draft)
    if not windows or len(rows) != len(sheet["timings"]):
        raise ValueError("Check the line cues in Lyrics. Each start must be in order and inside this take.")
    start, count = group[0]//16, group[1][1]
    selected = {i for bar in range(start, start+count) for i, _, _ in windows.get(bar, ())}
    if not selected:
        nearest = min(windows, key=lambda b: abs(b-start))
        raise ValueError(f"No timed line starts here. Choose the phrase containing bar {nearest+1}.")
    times = [_clock(t, project.sr) for i, t, _ in rows if i in selected]
    span = f"bar {start+1}" if count == 1 else f"bars {start+1}–{start+count}"
    cue = f"1 start at {times[0]}" if len(times) == 1 else f"{len(times)} starts · {times[0]}–{times[-1]}"
    take = _name(plan.get("title"), "Current beat")
    if host.take_index >= 0:
        take += f" · Take {host.take_index+1}"
    title = _name(sheet.get("title") or project.name, "Current sheet")
    prompt = (f"Were these lines timed from the beginning of this take?\n\n"
              f"{take} · {total} bars\n{project.bpm:g} BPM · 4/4 · bar 1 at 0:00\n"
              f"{passage} · {span}\nLyrics “{title}” · {cue}\n\n"
              "Check the score for a whole-bar level change. You can hear it before applying it to the beat.")
    # Keep the text revision local. Never attach the editor, words or project to a worker.
    revision = (id(project), id(plan), host._render_gen, host.take_index, plan.get("seed"), passage,
                host._gains(), host._mixer(), panel._backing_key(), panel.edit.document().revision(),
                sheet.get("text"), sheet.get("start_bar"), repr(sheet.get("section_bars")))
    return Check(draft, prompt, revision)
