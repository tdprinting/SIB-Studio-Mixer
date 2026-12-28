from types import SimpleNamespace

from sib_studio.core import lyrics


def _utf16(text):
    return len(text.encode("utf-16-le")) // 2


def test_pasted_identical_lyrics_shift_only_the_following_cues():
    preceding = "[Hook]\nPocket\U0001f4a8\n"
    before = preceding + "Again\nAgain\n[Verse]\nLast line"
    position = _utf16(preceding + "Again\n")
    after = preceding + "Again\nAgain\nAgain\n[Verse]\nLast line"
    assert lyrics.remap_edited_lines(before, after, position, 0, 6) == {0: 0, 1: 1, 2: 2, 3: 4, 4: 5, 5: 6}


def test_timing_follows_line_rewrites_and_deleting_one_duplicate():
    before = "First\nSame line\nSame line\nLast"
    after = "First\nSame line\nLast"
    assert lyrics.remap_edited_lines(before, after, 6, 10, 0) == {0: 0, 2: 1, 3: 2}
    assert lyrics.remap_edited_lines(after, "First\nNew words\nLast", 6, 9, 9) == {0: 0, 1: 1, 2: 2}
    assert lyrics.remap_edited_lines(after, "First\nIntro\nword Same line\nLast", 6, 0, 11) == {0: 0, 1: 2, 2: 3}


def test_out_of_order_entrances_have_consistent_active_lines_and_gaps():
    project = SimpleNamespace(sr=100, beat_offset_s=0, time_sig=4, samples_per_beat=lambda: 100)
    sheet = lyrics.parse("[Hook]\nFirst lyric\nSecond lyric\nThird lyric", timings={1: 600, 2: 100, 3: 1600})
    times = lyrics.line_times(sheet, project)
    assert [(start, end, line.index) for start, end, line in times] == [(100, 500, 2), (600, 1000, 1), (1600, 2000, 3)]
    assert lyrics.cue_position(times, 0) == (-1, 0)
    assert lyrics.cue_position(times, 100) == (0, 1)
    assert lyrics.cue_position(times, 500) == (-1, 1)
    assert lyrics.cue_position(times, 600) == (1, 2)
    assert lyrics.cue_position(times, 2000) == (-1, 3)


def test_synced_lyric_files_keep_repeats_and_literal_lyric_brackets():
    text = "[ti:Song]\n[00:02.30][01:00.01]Said it [yeah]\n[00:05.00]Verse line\n"
    lines, timings = lyrics.from_lrc(text, 8000)
    assert lines == "Said it [yeah]\nVerse line\nSaid it [yeah]"
    assert timings == {0: 18400, 1: 40000, 2: 480080}
    assert lyrics._lrc_time(59.999) == "[01:00.00]"
