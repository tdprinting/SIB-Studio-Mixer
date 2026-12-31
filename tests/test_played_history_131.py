"""Heard instruments and recency, separate from the artist's ratings."""
from copy import deepcopy
from unittest.mock import patch

from sib_studio.core.beatgen import ensemble, engine as E, producer, variation
from sib_studio.core.beatgen.brain import BeatBrain


def song(seed):
    return E.make_plan("dark melodic trap", style="melodic_trap", seed=seed, length="auto_song",
                       beat_vocals=False, environment="off")


def test_replay_refreshes_one_slot_no_rating_or_extra_disk_write(tmp_path):
    path = str(tmp_path/"brain.json")
    memory = BeatBrain(path)
    a,b = song(118),song(4302)
    before = memory.summary()
    for p in (a,b,a):
        memory.remember_song(p)
    assert memory.summary() == before
    assert BeatBrain(path).recent_songs(a["style"]) == [variation.signature(b),variation.signature(a)]
    with patch.object(memory,"save") as save:
        memory.remember_song(a)
        save.assert_not_called()


def test_changing_just_the_reply_does_not_conceal_the_same_instruments():
    a = song(131)
    b = deepcopy(a)
    b["sounds"]["counter"] = "live:dantranh"
    played, _ = producer._preview(a)
    one = variation.signature(a,played=played)
    two = variation.signature(b,played=played)
    band = one["players"]
    assert "drums" in band and band == two["players"]
    assert one["colors"] != two["colors"]
    old = dict(one)
    old.pop("players")
    assert variation.familiarity(one,[old]) == variation.familiarity(one,[one])
    assert ensemble.repetition({},[band]) == ensemble.repetition(band,[None,{}]) == 0.
    assert ensemble.repetition(band,[band]) > ensemble.repetition(band,[{},band]) > 0.
    assert ensemble.repetition(band,[band]) < .8


def test_selected_drum_kit_is_never_charged_to_the_new_band(tmp_path):
    b = BeatBrain(str(tmp_path/"brain.json"))
    b.remember_song(song(5690))
    signatures = deepcopy(b.recent_songs("melodic_trap"))
    with patch.object(ensemble, "repetition", wraps=ensemble.repetition) as check:
        takes = producer.shortlist(idea="dark melodic trap", style="melodic_trap", length="auto_song",
                                   sounds={"drums":"kit:nightwire"}, seed=552, brain=b)
    assert check.call_count >= 12
    for call in check.call_args_list:
        sounds, recent = call.args
        assert "drums" not in sounds and recent == [signatures[-1]["players"]]
    assert all(t["sounds"]["drums"] == "kit:nightwire" for t in takes)
    assert signatures == b.recent_songs("melodic_trap")


def test_repeated_lead_chords_and_drum_color_with_a_new_counter_is_not_a_fresh_band():
    band = {"melody":"live:grand","chords":"live:guitar","drums":"kit:boombap"}
    same = ensemble.repetition(band,[band])
    similar = ensemble.repetition(dict(band,melody="live:felt"),[band])
    fresh = ensemble.repetition(dict(band,melody="live:pizz"),[band])
    assert same > similar > fresh > 0.
    assert ensemble.repetition({"drums":"kit:boombap"},[band]) > 0.
    assert ensemble.repetition({"drums":"kit:trap"},[band]) == 0.


def test_a_silent_lead_is_not_remembered_as_a_played_sound():
    p = song(345)
    played,_ = producer._preview(p)
    assert variation.remembers_comparison(p)
    played = dict(played, melody=[])
    row = variation.signature(p,played=played)
    assert "melody" not in row["players"]
    assert "drums" in row["players"]


def test_separate_player_and_drum_recency_with_a_soft_limit():
    band = {"melody": "live:grand", "chords": "live:guitar", "drums": "kit:boombap"}
    front = {"melody": band["melody"], "chords": band["chords"]}
    kit = {"drums": band["drums"]}
    assert ensemble.repetition(band, [kit, front]) > ensemble.repetition(band, [kit])
    assert ensemble.repetition(band, [kit, kit]) > ensemble.repetition(band, [kit, {}])
    assert ensemble.repetition(band, [band] * 4) < .8


def test_damaged_history_cannot_break_generation_or_discard_valid_ratings(tmp_path):
    b = BeatBrain(str(tmp_path / "memory.json"))
    p = song(451)
    sig = variation.signature(p)
    legacy = dict(sig)
    legacy.pop("players")
    b.load_data({"version": 1, "ratings": 13, "recent_songs": {
        p["style"]: [legacy, None, "bad", dict(sig, onsets=[[]]), dict(sig, contour=None)],
        "pop": None}})
    assert b.summary()["ratings"] == 13
    assert b.recent_songs(p["style"]) == [legacy]
    assert b.recent_songs("pop") == []
    assert variation.familiarity(sig, b.recent_songs(p["style"])) > 6
    b.remember_song(p)
    assert b.recent_songs(p["style"])[-1] == sig
    b.load_data(["bad"])
    assert not b.recent_songs(p["style"])
