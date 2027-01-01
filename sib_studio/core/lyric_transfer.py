"""Transfer the native lyrics sheet without carrying tracks or changing a mix."""
import math


def lyric_project(project):
    from .beatgen.flow_coach import project_map
    sheet = project.lyrics.copy()
    sheet.pop("flow", None)
    if chart := project_map(project):
        sheet["flow"] = chart
    return dict(app="SIB Studio Mixer", version=1, name=project.name, sr=project.sr,
                time_sig=project.time_sig, beat_offset_s=project.beat_offset_s,
                bpm=project.bpm, lyrics=sheet, tracks=[], files={})


def import_sheet(document, target_sr):
    """Keep explicit cues at the same seconds and leave untapped bars musical."""
    if not isinstance(document, dict) or document.get("app") != "SIB Studio Mixer":
        raise ValueError("Choose a SIB Studio project.")
    source = document.get("lyrics")
    if not isinstance(source, dict) or not isinstance(source.get("text"), str) or not source["text"].strip():
        raise ValueError("This project has no lyrics to import.")

    def number(value, low, high):
        value = float(value)
        if not math.isfinite(value) or not low <= value <= high:
            raise ValueError("Invalid lyric timing.")
        return value

    sr = number(document.get("sr", 44100), 4000, 768000)
    sheet = {k: source[k] for k in ("text", "concept", "title", "artist", "rhyme_scheme", "rhyme_mode")
             if isinstance(source.get(k), str)}
    sheet["start_bar"] = number(source.get("start_bar", 1), 1, 999)
    sheet["bars_per_line"] = number(source.get("bars_per_line", 1), .25, 8)
    size = len(sheet["text"].split("\n"))
    for field in ("timings", "section_bars"):
        values = source.get(field, {})
        if not isinstance(values, dict):
            raise ValueError("Invalid line timing data.")
        sheet[field] = {}
        for key, value in values.items():
            i = int(key)
            if 0 <= i < size:
                sheet[field][str(i)] = (round(number(value, 0, sr*86400)*target_sr/sr)
                                        if field == "timings" else number(value, 1, 100000))
    from .beatgen.flow_coach import clean_snapshot
    if chart := clean_snapshot(document.get("beat_flow")) or clean_snapshot(source.get("flow")):
        sheet["flow"] = chart
    return sheet
