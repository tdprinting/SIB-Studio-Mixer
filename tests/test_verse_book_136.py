"""Keep the local lyric coach's choices singable, complete and on topic."""
import pytest

from sib_studio.core import lyrics, writing
from sib_studio.core.beatgen import verse_book as book


def test_every_writing_topic_has_distinct_complete_choices_for_each_voice():
    assert set(writing.THEMES) <= set(book.THEMES)
    styles = ("rap", "melodic_trap", "R&B", "country")
    heard = set()
    for theme in book.THEMES:
        assert book.topic(theme.lower()) == book.topic("A song about " + theme) == theme
        for section in ("Verse", "Hook"):
            choices = [book.pairs(theme, style, section) for style in styles]
            assert len({p[0] for p in choices}) == len(styles)
            for rows in choices:
                assert len(rows) >= 5 and len(set(rows)) == len(rows)
            for first, second in choices[0]:
                for line in (first, second):
                    assert line == line.strip() and "\n" not in line
                    assert line[-1].isalpha() and line[0].isupper()
                    assert line not in heard
                    heard.add(line)


def test_hook_and_verse_stay_in_the_same_scene_when_the_section_changes():
    a = book.pairs("Love", "rnb", "Verse 2")[0]
    b = book.pairs("Love", "R&B", "Final Chorus")[0]
    assert "harmonies" in a[1] and "voices" in b[1]
    assert book.pairs("Love", "R and B", "Pre-Hook")[0] == b
    c = book.pairs("Love", "country", "verse")[0]
    d = book.pairs("Love", "Country ballad", "refrain")[0]
    assert "pine" in c[1] and "wood" in d[0]


@pytest.mark.parametrize("part,low,high", [("Hook", 4, 8), ("Verse", 8, 12)])
def test_lengths_and_rhyme_use_the_same_offline_dictionary_as_the_editor(part, low, high):
    pairs = [p for name in book.THEMES for p in book.pairs(name, "rap", part)]
    rhymes = 0
    for a, b in pairs:
        one, two = lyrics.line_syllables(a), lyrics.line_syllables(b)
        assert low <= one <= high and low <= two <= high and abs(one-two) <= 3, (a, b)
        end_a, end_b = writing.last_word(a), writing.last_word(b)
        assert end_a != end_b
        rhymes += bool(lyrics.perfect_key(end_a) and lyrics.perfect_key(end_a) == lyrics.perfect_key(end_b))
    # Leave room for slant rhymes and conversational answers.
    assert rhymes >= .4*len(pairs)


@pytest.mark.parametrize("concept,theme", [
    ("a sad melodic trap song about my sister", "Family"),
    ("a country song about coming up", "Come-up"),
    ("an R&B slow jam for my wife", "Love"),
    ("my ex and the breakup", "Heartbreak"),
    ("fake friends", "Betrayal"),
    ("small town life", "Hometown"),
    ("getting paid", "Money"),
    ("fresh start", "Hope"),
    ("late night drive", "Road"),
    ("dark", "Night"),
    ("aggressive", "Flex"),
    ("nostalgic", "Hometown"),
    ("celebration", "Party"),
])
def test_common_requests_and_moods_select_a_relevant_scene(concept, theme):
    assert book.topic(concept) == theme
    assert book.pairs(concept, "melodic trap", "hook") == book.pairs(theme, "melodic_trap", "chorus")


def test_an_unknown_subject_is_not_inserted_into_the_lyrics():
    assert book.topic("chartreuse umbrellas") is None
    assert book.pairs("chartreuse umbrellas", "trap", "verse") == book.pairs("", "rap", "Verse")
