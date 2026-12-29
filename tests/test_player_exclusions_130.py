"""Named exclusions follow new instruments through generation and recasting."""
import random

import pytest

from sib_studio.core.beatgen import engine as E, ensemble, guitar, producer, prompt, session, studio_players


def test_new_players_belong_to_their_instrument_families():
    assert set(guitar.SOUNDS) <= prompt.player_sounds("guitar")
    assert "live:bridgegtr" in prompt.player_sounds("electric guitars")
    assert "live:bridgegtr" not in prompt.player_sounds("acoustic guitar")
    for family in ("piano", "pianos", "keys", "grand piano"):
        assert "live:c5grand" in prompt.player_sounds(family)
    assert "live:c5grand" not in prompt.player_sounds("electric piano")
    assert "live:chimes" in prompt.player_sounds("bells")
    for label, name in studio_players.WORDS.items():
        assert "live:"+name in E.parse_idea("without "+label)["excluded_sounds"], label


def test_per_part_exclusions_do_not_remove_the_same_player_from_other_jobs():
    p = E.parse_idea("no lead electric guitar, piano chords or bell replies")
    assert "live:bridgegtr" in p["excluded_players"]["melody"]
    assert "live:c5grand" in p["excluded_players"]["chords"]
    assert "live:chimes" in p["excluded_players"]["counter"]
    assert not p.get("excluded_sounds")
    band = dict(melody="live:bridgegtr", chords="live:c5grand", counter="live:chimes")
    original = dict(band)
    prompt.recast(band, (), (), recorded=True, by_part=p["excluded_players"])
    assert all(band[k] != original[k] for k in original)
    other = dict(melody="live:chimes", chords="live:bridgegtr", counter="live:c5grand")
    kept = dict(other)
    prompt.recast(other, (), (), recorded=True, by_part=p["excluded_players"])
    assert other == kept


def test_negative_list_reaches_the_session_band_and_recast():
    text = "pop instrumental without pianos, guitars, bells or handpans"
    excluded = set(E.parse_idea(text)["excluded_sounds"])
    assert {"live:c5grand", "live:chimes", "live:bridgegtr", "live:handpan"} <= excluded
    for seed in (3, 7, 11):
        p = E.make_plan(text, seed=seed)
        for band in (p, producer.change_instruments(p, "session"), producer.change_instruments(p, "acoustic")):
            assert excluded.isdisjoint(band["sounds"].values())


@pytest.mark.parametrize("request_name", ["picked bass", "pick-bass", "plectrum electric bass"])
def test_picked_bass_is_available_but_negating_it_preserves_other_bass_choices(request_name):
    positive = E.make_plan("pop instrumental with "+request_name, seed=3)
    negative = E.make_plan("trap beat with 808s, without "+request_name, seed=3)
    assert positive["sounds"]["bass"] == "live:pickbass"
    assert producer.change_instruments(positive, "session")["sounds"]["bass"] == "live:pickbass"
    assert negative["sounds"]["bass"] == "synth:808"
    assert producer.change_instruments(negative, "session")["sounds"]["bass"] == "synth:808"
    assert producer.change_instruments(negative, "acoustic")["sounds"]["bass"] == "live:bass"


def test_both_requested_bass_exclusions_are_respected():
    p = E.make_plan("trap instrumental without 808s or picked electric bass", seed=3)
    assert p["sounds"]["bass"] == "live:bass" and not p["rhythm"]["sub"]
    assert producer.change_instruments(p, "session")["sounds"]["bass"] == "live:bass"


@pytest.mark.parametrize("name,kit,style", [
    ("Flash drums", "flashpop", "pop"),
    ("Dust Cut kit", "dustcut", "boombap"),
    ("Night Wire drum kit", "nightwire", "trap"),
])
def test_declined_kit_stays_out_even_when_auto_would_choose_it(name, kit, style):
    choices = session.kit_choices(style, "push")
    seed = next(i for i in range(100) if random.Random(i ^ 0xD401).choice(choices) == kit)
    options = dict(style=style, seed=seed, length="auto_song", flow="push")
    control = E.make_plan("", **options)
    assert control["sounds"]["drums"] == "kit:"+kit
    banned = E.make_plan("without the "+name, **options)
    assert banned["sounds"]["drums"] != control["sounds"]["drums"]
    assert E.arrange(banned)[0]["drums"]
    positive = E.make_plan("use the "+name, style=style, seed=417)
    assert positive["sounds"]["drums"] == "kit:"+kit


def test_kit_exclusions_share_lists_with_instruments_and_respect_alternatives():
    text = "no Flash, Dust Cut or Night Wire drums, guitar or piano"
    excluded = E.parse_idea(text)["excluded_sounds"]
    assert {"kit:flashpop", "kit:dustcut", "kit:nightwire", "live:bridgegtr", "live:c5grand"} <= set(excluded)
    assert ensemble.kit_request(text) is None
    assert ensemble.kit_request("skip the Night Wire drums, use Dust Cut kit") == "dustcut"
    choices = session.kit_choices("trap", "float")
    assert ensemble.allowed_kits(choices, ()) == choices
    assert ensemble.allowed_kits(choices, excluded) == ("trap", "dryroom", "trap", "softroom")
