"""Director creation and edit language must agree about players."""
import pytest

from sib_studio.core.beatgen import director, director_commands as cmd, director_register as reg

FORM = [("Intro",4), ("Hook",8), ("Verse",16), ("Hook",8), ("Verse",16), ("Hook",8)]
BAND = dict(sounds=dict(melody="live:vibes", chords="live:pizz", counter="live:glass"))


def test_named_bells_follow_the_actual_player():
    for name in ("bell", "bells", "vibraphone", "vibes"):
        assert cmd.parse(BAND, FORM, "mute the "+name+" in the second chorus") == dict(
            action="mute", lane="melody", amount=0, windows=[[28,36]])
    assert cmd.parse(BAND, FORM, "mute the glass in the second hook")["lane"] == "counter"
    assert cmd.parse(BAND, FORM, "lower the pizzicato strings in bar 8 by 2 dB")["lane"] == "chords"
    assert cmd.parse(BAND, FORM, "add a cowbell on 2 in bar 8")["lane"] == "cowbell"


def test_no_bell_guessing_across_ambiguous_or_ineligible_lanes():
    for sounds in (dict(melody="live:vibes", chords="live:chimes"), dict(counter="live:glass"),
                   dict(melody="synth:cowbell"), dict(melody="live:grand", chords="live:fmkeys")):
        term = "piano" if sounds.get("melody")=="live:grand" else "bell"
        try:
            cmd.parse({"sounds":sounds}, FORM, "mute "+term+" in the last verse")
        except ValueError:
            continue
        raise AssertionError(sounds)
    for snd in ("live:chimes","synth:bell","synth:alloy","synth:prism"):
        song = {"sounds":{"chords":snd}}
        assert cmd.parse(song, FORM, "lower bells by 2 dB in verse two")["lane"] == "chords"


def test_natural_bell_idea_gets_the_existing_register_cue():
    for text in ("high bell idea", "high bells", "please give me some high bells over a bass groove",
                 "a high pitched vibraphone", "higher chimes", "high bell melody"):
        assert director.brief(text)["register"]=="high"
    assert director.brief("low chime idea")["register"]=="low"
    for text in ("high hats","a high bell reply","high bell chords","low bass and high hats",
                 "a piano lead with high bells","high bells with a guitar lead","no high bells",
                 "lower bells 2 dB","high energy hook","high piano chords"):
        assert "register" not in director.brief(text),text
    assert director.brief("avoid a high bell lead")["register"]=="native"


def test_register_stays_on_the_lead_and_preserves_performance():
    p = dict(BAND,idea="high bell idea")
    line = [(0,3.5,62,77),(4,3,64,76),(8,3,67,66)]
    cue = director.brief(p["idea"])
    assert reg.place(p,line,cue)==[(t,d,m+12,v) for t,d,m,v in line]
    for override in [dict(edited_parts=["melody"]),dict(design=dict(keyboard_ranges=True)),
                     dict(sounds=dict(melody="live:piano",counter="live:vibes")),
                     dict(sounds=dict(melody="live:harp",counter="live:vibes"))]:
        assert reg.place(dict(p,**override),line,cue)==line


@pytest.mark.parametrize("request_text,bounds", [
    ("no hats from bar 8", [7, 60]),
    ("From bar 9 onward, mute the hats", [8, 60]),
    ("lower the melody by 1 dB in bars 8 through 11", [7, 11]),
    ("lower bass 2 dB from bar 10 to bar 14", [9, 14]),
    ("mute the kick from bar 8 to the end", [7, 60]),
    ("mute the hats from bar 8 only", [7, 8]),
    ("mute the hats in bar 8", [7, 8]),
])
def test_bar_qualifiers_are_not_lost(request_text, bounds):
    assert cmd.parse(BAND, FORM, request_text)["windows"] == [bounds]


def test_open_range_survives_grouping_and_rejects_missing_bars():
    parts = cmd.clauses(cmd._normalize("From bar 8, lower bass 2 dB and mute the hats"))
    assert len(parts) == 2
    assert all(cmd.parse(BAND, FORM, part)["windows"] == [[7, 60]] for part in parts)
    for question in ("no hats from bar 61", "mute snare from bar 0", "no hats from bar 4 through bar 1"):
        with pytest.raises(ValueError):
            cmd.parse(BAND, FORM, question)
