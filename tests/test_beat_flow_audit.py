from tools.audit_beat_flow import _gaps, section_flow


def test_strum_is_one_attack_and_tied_upper_voices_are_not_retriggered():
    score = {"drums": [(0, "kick", 102), (6, "kick", 90), (32, "kick", 94), (38, "kick", 72)],
             "bass": [], "counter": [], "melody": [(48, 5, 71, 80)],
             "chords": [(46, 6, 60, 74), (46.2, 3, 67, 82), (46.4, 2, 72, 86)]}
    parts = set(score)
    summary = section_flow(score, [("Hook", 3, 1., parts), ("Verse", 1, .8, parts)], 0.)
    assert summary["hook"]["upper_attacks_per_bar"] == .3333
    assert summary["hook"]["overlap_fraction"] == 0.
    assert summary["hook"]["kick_repeats"] == summary["hook"]["kick_pairs"] == 1
    assert summary["verse"]["upper_attacks_per_bar"] == 1.
    assert summary["verse"]["overlap_fraction"] == .25
    assert summary["verse"]["rest_fraction"] == 11/16
    assert list(_gaps(score, 49, 57, 0.)) == [(53, 4)]


def test_do_not_count_unplayed_kicks_or_compare_across_sections():
    score = {"drums": [(0, "kick", 96), (32, "kick", 99)], "bass": [],
             "chords": [], "melody": [], "counter": []}
    parts = set(score)
    rows = section_flow(score, [("Loop A", 2, 1., parts), ("Loop B", 2, 1., parts),
                                ("Verse", 8, .8, parts)], 0.)
    assert rows["hook"]["kick_pairs"] == rows["verse"]["kick_pairs"] == 0
    assert rows["hook"]["rest_fraction"] == 1
