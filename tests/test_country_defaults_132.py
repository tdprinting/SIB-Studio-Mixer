"""A blank Country request, its three takes, and the last strokes of a chorus."""
from collections import Counter
from dataclasses import replace

import pytest

from mobile import studio
from sib_studio.core.beatgen import (
    arrangement, country, country_lines, country_player, drums, engine as E,
    producer, workstation,
)


def new(**options):
    return workstation.compose(False, **{"style": "country", "seed": 10432, **options})[0]


def test_country_with_an_empty_description_writes_a_song_unless_a_length_was_given():
    p = new()
    assert p["idea"] == "" and p["length"] == "auto_song"
    assert {"Hook", "Verse", "Outro"} <= {s[0] for s in E.sections(p)}
    assert new(idea="4-bar loop")["length"] == "loop"
    assert new(idea="eight bars")["length"] == "loop8"
    assert new(length="loop", country_feel="shuffle")["length"] == "loop"
    assert new(idea="verse first")["length"] == "verse_first"
    assert new(country_feel="train")["length"] == "auto_song"
    assert E.suggested_length("") == "loop"
    assert E.make_plan(style="country", seed=6221)["length"] == "loop"


def test_plain_auto_country_offers_six_bands_with_their_own_tempos_and_no_singer():
    seen = set()
    for seed in range(32):
        p = new(seed=seed)
        feel = country.enabled(p)
        seen.add(feel)
        assert p["design"]["auto_country_band"] == 1
        lo, hi = country.TEMPOS[feel]
        assert lo <= p["bpm"] <= hi
        assert country.FEELS[feel] in E.describe(p)
        assert not E.voices.vocal_parts(p) and p["ambience"]["scene"] == "off"
        assert (p["playing"]["train"] is True) == (feel == "train")
    assert seen == set(country.TEMPOS) - {"trap"}


@pytest.mark.parametrize("bpm,feels", [
    (53, {"brushes"}), (89, {"brushes", "porch"}), (104, {"shuffle", "highway", "radio"}),
    (113.5, {"train", "shuffle", "highway"}), (148, {"train"}),
])
def test_manual_tempo_uses_all_matching_bands_without_moving_the_clock(bpm, feels):
    assert {country.automatic("", i, bpm, None, None) for i in range(52)} == feels
    p = new(idea=f"Country at {bpm} BPM")
    assert p["bpm"] == bpm and country.enabled(p) in feels
    assert E._reroll(p, "drums", None, 145)["playing"] == p["playing"]


def test_automatic_mood_and_swing_do_not_override_direct_requests():
    quiet = {country.automatic("", i, None, "sad", None) for i in range(80)}
    loud = {country.automatic("", i, None, "hype", None) for i in range(80)}
    assert quiet == {"brushes", "porch", "radio"}
    assert loud == {"train", "highway", "shuffle", "radio"}
    assert all(country.automatic("", i, 100, None, 0) != "shuffle" for i in range(30))
    assert country.enabled(new(idea="Country rap beat")) == "trap"
    assert country.enabled(new(idea="Honky-tonk country shuffle")) == "shuffle"
    assert country.enabled(new(idea="Country pop")) == "radio"
    assert country.enabled(new(idea="slow country ballad")) == "brushes"
    assert country.enabled(new(idea="railroad train rhythm")) == "train"
    assert country.enabled(new(idea="Country pop", country_feel="highway")) == "highway"
    assert country.enabled(new(idea="Fast country", bpm=80, swing=.13)) == "brushes"
    assert "auto_country_band" not in new(idea="country with harmonica and acoustic guitar")["design"]
    assert "auto_country_band" not in new(density="original")["design"]


def test_different_takes_get_distinct_filenames_when_titles_collide(monkeypatch):
    monkeypatch.setattr(E, "make_title", lambda plan, rng: "Same Town")
    plans = workstation.compose(True, style="country", seed=10432, bpm=104)
    assert [p["title"] for p in plans] == ["Same Town", "Same Town (Space)", "Same Town (Bounce)"]


def test_blank_three_take_request_matches_the_phone_and_keeps_every_hook_editable(tmp_path):
    opts = {"style": "country", "bpm": 104, "seed": 10432}
    takes = workstation.compose(True, **opts)
    mobile = studio.compose({"options": opts, "takes": True})
    assert len({(p["bpm"], p["root"], p["scale"]) for p in takes}) == 1
    assert len({p["title"] for p in takes}) == 3
    assert [p["title"] for p in mobile] == [p["title"] for p in takes]
    names = country.take_labels(takes)
    assert set(names.values()) == {"Rock", "Shuffle", "Pop"}
    assert not country.take_labels([takes[0]]*3) and not country.take_labels([])
    assert workstation.catalog()["countryTakeLabels"] == country.TAKE_LABELS
    picked = 0
    for p, phone in zip(takes, mobile):
        score, bars = E.arrange(p)
        assert p["length"] == "auto_song" and bars > 32
        assert (score, bars) == E.arrange(phone)
        assert producer._preview(p, ranking=True) == producer._preview(p)
        file = tmp_path/(p["take"]+".sibbeat.json")
        E.save_plan_json(p, file)
        restored = studio.portable(E.load_plan_json(file))
        assert E.arrange(restored) == (score, bars)
        prior = dict(p, design={k: v for k, v in p["design"].items() if k != "country_pick"})
        earlier, _ = E.arrange(prior)
        assert all(earlier[k] == score[k] for k in score if k != "chords")
        if earlier["chords"] == score["chords"]:
            continue
        picked += 1

        def strings(track):
            return Counter((int(t//16), m, track.fingers[t, m]) for t, _, m, _ in track)

        assert strings(earlier["chords"]) == strings(score["chords"])
        assert score["chords"].fingers == E.arrange(restored)[0]["chords"].fingers
        assert all(0 < d <= 16 and 0 < v <= 127 for t, d, m, v in score["chords"])
    assert picked >= 1


def test_picked_reply_follows_swing_and_yields_to_cuts_the_lead_and_the_bass():
    p = new(country_feel="shuffle")
    sw = drums.swing_for(p)
    bar = arrangement.Bar("Hook", 0, 5, 8, False, False, .94, 16)
    strokes = [((55, 59, 64), 12, 15.05, -7, False)]
    bass = [(0, 6, 36), (8, 15, 43)]
    play = country_player.crosspick
    notes = play(bar, strokes, bass, [(2, 9, 67)], sw)
    assert [n[:2] for n in notes] == [((55, 59), 12), ((64,), 14)]
    assert drums.apply_swing(14, sw)+.9 < notes[-1][2] < 16
    assert play(bar, strokes, bass+[(14, 15, 42)], [], sw) == strokes
    assert play(bar, strokes, bass, [(10, 13, 67)], sw) == strokes
    assert play(replace(bar, cut=13), strokes, bass, [], sw) == strokes
    assert play(replace(bar, i=1), strokes, bass, [], sw) == strokes
    up = [((55, 59), 8, 14.8, -8, True)]
    assert [s[0] for s in play(bar, up, bass, [], sw)] == [(59,), (55,)]
    roll = [((55, 59, 64), 4, 9.65, -4, False)]
    assert [s[1] for s in play(bar, roll, bass, [], sw)] == [4, 6, 8]


@pytest.mark.parametrize("player", ["solo", "twang", "pedalsteel", "clean"])
def test_long_high_leads_move_as_a_whole_without_losing_an_expressive_reach(player):
    p = dict(sounds={"melody": "live:"+player}, idea="")
    line = [(0, 6., 79, 80), (8, 1.4, 74, 66), (10, 4., 83, 74)]
    assert country_lines.place_hook(p, line) == [(t, d, m-12, v) for t, d, m, v in line]
    for change in (dict(idea="soaring lead"), dict(octaves={"melody": 1}),
                   dict(edited_parts=["melody"]), dict(sounds={"melody": "live:grand"})):
        assert country_lines.place_hook(dict(p, **change), line) == line
    for other in ([(0, 6., 71, 74), *line[1:]], [(0, 1., 67, 80), *line]):
        assert country_lines.place_hook(p, other) == other
