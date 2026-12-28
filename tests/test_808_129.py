"""808 pitch, articulation, playback, recall and edit ownership."""
from copy import deepcopy
from itertools import pairwise
from unittest.mock import patch

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    compare, engine as E, producer, production_mix, songcraft, studio_depth, sub_bass, theory,
)


def take(text="atmospheric rap beat with a deep 808", **options):
    return E.make_plan(text, **dict(dict(length="loop8", seed=92113, root=2, scale="minor",
                                       progression=[0, 3, 4, 0, 0, 5, 6, 1], glide=.9), **options))


@pytest.mark.parametrize("text,voice,low", [
    ("psychedelic trap with a deep 808", "round", True),
    ("after hours with a deep sub-bass", "round", True),
    ("trap, warm clean 808s", "round", False),
    ("hard trap instrumental with short, punchy 808s", "punch", False),
    ("moody rap with a deep and dirty sliding 808", "driven", True),
    ("hazy trap with a classic 808", None, False),
    ("R&B with distorted 808 bass", "driven", False),
])
def test_requested_sound_survives_save_and_rerolls(text, voice, low):
    p = take(text, bpm=82 if "R&B" in text else None)
    assert p["sounds"]["bass"] == "synth:808" and sub_bass.supported(p)
    with patch("random.randrange", return_value=20284):
        for q in (p, E.reroll(p, "melody"), E.reroll(p, "bass"), E.reroll(p, "drums"),
                  E.deserialize_plan(E.serializable_plan(p))):
            assert sub_bass.voice(q) == voice and sub_bass.low(q) == low


def test_explicit_bass_and_glide_directions_leave_unrelated_players_alone():
    assert sub_bass.request("distorted guitar, clean keys and 808") == (None, False)
    assert sub_bass.request("808 and synth bass, punchy drums") == (None, False)
    assert sub_bass.request("no distorted 808, use a short 808") == ("punch", False)
    assert sub_bass.glide_amount("guitar slides and a deep 808") is None
    for text in ("hard trap with no 808 slides", "hazy trap with 808s but no glides",
                 "after hours with sub bass, no bass slides"):
        p = take(text, glide=None)
        assert p["sounds"]["bass"] == "synth:808" and p["glide"] == 0
        bass = E.arrange(p)[0]["bass"]
        assert bass and all(g is None for *_, g in bass)
    glide = "psychedelic trap with long, sliding 808s"
    assert take(glide, glide=None)["glide"] == .85
    assert take(glide, glide=.12)["glide"] == .12
    assert take("hazy trap without sub bass")["sounds"]["bass"] != "synth:808"
    assert take("after hours with sub bass", sounds={"bass": "live:upright"})["sounds"]["bass"] == "live:upright"


@pytest.mark.parametrize("idea", [
    "atmospheric rap with sliding 808, floating half time",
    "after hours song with a sliding deep 808", "psychedelic trap with gliding 808s",
    "hard trap beat with 808 slides",
])
def test_requested_slide_is_audible_in_four_bars_including_the_space_take(idea):
    for p in producer.shortlist(idea=idea, seed=6504, length="loop", swing=.45):
        assert p["design"]["slide_request"] == 1 and p["glide"] == .85
        old = deepcopy(p)
        old["design"].pop("slide_request")
        written, played = (E.arrange(q)[0] for q in (old,p))
        notes = played["bass"]
        assert any(g is not None for *_,g in notes)
        assert all(g is None or 0 < abs(m-g) <= 12 for t,d,m,v,g in notes)
        assert [(n[:2], n[3]) for n in notes] == [(n[:2], n[3]) for n in written["bass"]]
        assert all(played[k] == written[k] for k in E.PARTS if k != "bass")
        assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == played
        grid = E.pattern_for_editing(p)["drum_grid_bars"]
        assert E.arrange(E.apply_drum_grid_bars(p, grid))[0]["bass"] == notes


def test_explicit_slide_does_not_override_the_slider_or_a_written_line():
    text = "melodic rap with floating half-time and a deep sliding 808"
    for opts in (dict(glide=.12), dict(glide=0), dict(palette="acoustic"),
                 dict(sounds={"bass":"live:bass"}), dict(density="original")):
        p = E.make_plan(text, seed=6504, length="loop", **opts)
        assert "slide_request" not in p["design"]
    p = E.make_plan(text, seed=6504, length="loop")
    line = [(0., 6., 33, 111, None), (6., 8., 38, 89, None)]
    assert E.arrange(E.apply_note_edits(p, {"bass": line}))[0]["bass"] == line
    for mode in ("lock", "space", "bounce"):
        q = E.set_rhythm(p, "bass", mode)
        old = dict(q, design=dict(q["design"], slide_request=0))
        assert E.arrange(q) == E.arrange(old)


@pytest.mark.parametrize("idea,seed,bpm,root,scale", [
    ("UK drill with a sliding 808", 959205745, 139, 3, "minor"),
    ("hard trap with a beat switch and a gliding 808", 400927144, 147, 9, "phrygian"),
])
def test_last_swung_kick_before_a_fill_can_play_without_a_tiny_sub_note(idea, seed, bpm, root, scale):
    # Use the original Space drafts. Changes to Auto Producer's ranking
    # should not remove the late pickup from this regression.
    p = producer._take(E.make_plan(idea, seed=seed, length="loop", swing=.45, flow="auto",
                                   bpm=bpm, root=root, scale=scale), "Space")
    assert p["take"] == "Space"
    old = deepcopy(p)
    del old["design"]["sub_gates"]
    before, after = (E.arrange(q)[0] for q in (old, p))
    assert all(before[k] == after[k] for k in E.PARTS if k != "bass")
    assert before["bass"][-1][0] == 61 and before["bass"][-1][1] < .4
    assert any(t == 61 and name == "kick" for t,name,_ in after["drums"])
    assert before["bass"][:-1] == after["bass"]
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == after
    for mode in ("lock", "space", "bounce"):
        assert E.arrange(E.set_rhythm(p, "bass", mode)) == E.arrange(E.set_rhythm(old, "bass", mode))


def test_fast_sub_pickups_fit_the_real_seconds_available_before_the_next_attack():
    p = take(bpm=220)
    assert sub_bass.pickup_gate(p, .3, .6) == 0.
    assert sub_bass.pickup_gate(p, .3, 1.) == pytest.approx(.065*220/15)
    assert sub_bass.pickup_gate(p, 1.5, 2.) == 1.5
    for q in (dict(p, edited_parts=["bass"]), dict(p, edited_parts=["drums"]),
              dict(p, density="original"), dict(p, instrument_clip={"bars": 4}),
              dict(p, reference={"bpm": 108}), dict(p, sounds=dict(p["sounds"], drums="kit:ref"))):
        assert sub_bass.pickup_gate(q, .3, .6) == .3


def test_advisory_controls_leave_source_material_alone():
    for p in (take(palette="acoustic"), take(reference={"bpm": 112}),
              take("country instrumental with a deep 808"), take("psychedelic trap, no bass"),
              take(sounds={"drums": "kit:ref"})):
        assert not sub_bass.supported(p)
        assert not sub_bass.voice(p) and not sub_bass.low(p)
        with pytest.raises(ValueError):
            sub_bass.change(p, tone="driven")
    for p in (take(density="original"), take(sounds={"bass": "synth:808"})):
        assert not {"low_808", "sub_voice"}.intersection(p["design"])
    p = take()
    for q in (E.set_texture(p, False), songcraft.change(p, "studio_depth", False)):
        assert sub_bass.voice(q) is None and sub_bass.low(q)
        assert [n[2:] for n in E.arrange(q)[0]["bass"]] == [n[2:] for n in E.arrange(p)[0]["bass"]]
    with pytest.raises(ValueError):
        sub_bass.change(p, tone="unknown")


def test_auto_producer_leaves_an_explicit_808_intact_and_casts_the_other_takes():
    for text, expected in (("hazy trap instrumental", ("round", "punch")),
                           ("atmospheric rap beat with a dirty 808", ("driven", "driven"))):
        _, space, bounce = producer.shortlist(idea=text, length="loop8", seed=5)
        assert (sub_bass.voice(space), sub_bass.voice(bounce)) == expected


def test_low_root_uses_a_short_approach_and_preserves_the_downward_slide():
    p = take()
    bass = [(0, 7., 39, 106, None), (8, 7., 39, 81, 34), (16, 4., 34, 98, None),
            (20, 3., 46, 91, 39), (24, 5., 39, 87, None), (32, 7., 40, 101, None),
            (40, 4., 52, 91, 40), (48, 8., 40, 99, None)]
    placed = sub_bass.place(p, bass)
    assert [(m,g) for _,_,m,_,g in placed] == [
        (27,None), (39,34), (34,None), (34,27), (27,None), (28,None), (40,28), (28,None)]
    assert [n[:2]+(n[3],) for n in placed] == [n[:2]+(n[3],) for n in bass]
    assert sub_bass.place(sub_bass.change(p, lower=False), bass) is bass


@pytest.mark.parametrize("root", range(12))
def test_anchors_and_octaves_follow_the_sounding_score_across_keys(root):
    p = take(root=root, swing=.45, humanize=1., glide=1.)
    base = E.arrange(sub_bass.change(p, lower=False))[0]
    new = E.arrange(p)[0]
    assert new["bass"] == E.pattern_for_editing(p)["bass"]
    assert all(new[k] == base[k] for k in E.PARTS if k != "bass")
    assert len(base["bass"]) == len(new["bass"])
    for old, played in zip(base["bass"], new["bass"]):
        assert old[:2] == played[:2] and old[3] == played[3]
        assert old[2] % 12 == played[2] % 12 and played[2] >= 26
        if played[0] % 16 == 0:
            assert 26 <= played[2] <= 37
        if old[-1] is not None:
            assert played[-1] % 12 == old[-1] % 12 and 0 < abs(played[2]-played[-1]) <= 12
    for (a,b), (x,y) in zip(pairwise(base["bass"]), pairwise(new["bass"])):
        if a[-1] == b[2]:
            assert x[-1] == y[2]
    for shift in (-1, 1, 3):
        shifted = E.shift_part_octave(p, "bass", shift)
        expected = theory.transpose_bass(new["bass"], shift)
        assert E.arrange(shifted)[0]["bass"] == expected
        assert E.pattern_for_editing(shifted)["bass"] == expected


def test_tone_survives_piano_roll_and_low_register_is_only_applied_once():
    p = take()
    for q in (p, E.shift_part_octave(p, "bass", 1)):
        editor = E.pattern_for_editing(q)
        assert editor["bass"] == E.arrange(q)[0]["bass"]
        grid = deepcopy(editor["drum_grid_bars"])
        grid[0]["hat"][5]["on"] = not grid[0]["hat"][5]["on"]
        updated = E.apply_drum_grid_bars(q, grid)
        assert E.arrange(updated)[0]["bass"] == E.pattern_for_editing(updated)["bass"] == editor["bass"]
        written = [(0., 9., 40, 90, 34), (12., 2., 28, 83, None)]
        manual = E.apply_note_edits(updated, {"bass": written})
        assert sub_bass.voice(manual) == "round" and not sub_bass.low(manual)
        assert E.arrange(manual)[0]["bass"] == written
        assert E.arrange(sub_bass.change(manual, tone="punch"))[0]["bass"] == written
        with pytest.raises(ValueError):
            sub_bass.change(manual, lower=True)


def test_midi_and_playback_have_identical_register_pitch_and_timing(tmp_path, monkeypatch):
    p = take(humanize=0, glide=1.)
    original = E._track
    recorded = {}

    def note_track(name, msgs, *args, **kwargs):
        recorded[name] = msgs
        return original(name, msgs, *args, **kwargs)

    monkeypatch.setattr(E, "_track", note_track)
    E.write_midi(p, tmp_path/"bass.mid")
    played = E.arrange(p)[0]["bass"]
    ons = [(t,b[1]) for t,_,b in recorded["bass"] if b[0] == 0x90]
    assert ons == [(int(120*E.D.apply_swing(t, E.D.swing_for(p))),m) for t,_,m,*_ in played]
    assert any(m < 29 for _,m in ons) and any(n[-1] is not None for n in played)
    assert any(b[0] == 0xe0 and b[2] != 64 for _,_,b in recorded["bass"])
    q = sub_bass.change(p, tone="driven")
    E.write_midi(q, tmp_path/"drive.mid")
    assert (tmp_path/"drive.mid").read_bytes() == (tmp_path/"bass.mid").read_bytes()
    assert E.performance_changes(p, q) == {"bass"}
    assert E.performance_changes(p, sub_bass.change(p, lower=False)) == {"bass"}


def test_round_sub_headroom_uses_the_sustained_level_after_riding():
    sr = 24000
    # A lone short octave answer or a long silent verse must not decide
    # the gain of the sustained bass in a chorus.
    block = sr//5
    wave = np.sin(2*np.pi*45*np.arange(10*block)/sr).astype("f")
    def trim(db, ride, sparse):
        x = np.zeros((30*block,2), "f")
        x[:len(wave)] = (wave*np.sqrt(2.)*10**(db/20.))[:,None]
        x[14*block:15*block] = .32
        return production_mix._sub_trim(x,block,ride,sparse)
    assert trim(-18., -2., True) == pytest.approx(-.45, abs=.001)
    assert trim(-18., -2., False) == 0.
    assert trim(-18., 0., True) == -1.5
    assert trim(-24., .5, True) == 0.
    p = take()
    x = np.repeat(wave[:,None], 2, axis=1)*.18
    with patch.object(production_mix, "_sub_trim", wraps=production_mix._sub_trim) as measure:
        for q in (sub_bass.change(p, tone="punch"), dict(p,edited_parts=["bass"]),
                  songcraft.change(p,"studio_depth",False), E.set_texture(p,False)):
            production_mix.ride(x.copy(),sr,q,"bass",E.sections(q),15/q["bpm"])
        measure.assert_not_called()
        production_mix.ride(x.copy(),sr,p,"bass",E.sections(p),15/p["bpm"])
        measure.assert_called_once()


@pytest.mark.parametrize("sr", (8000, 24000, 44100, 96000))
def test_patch_is_mono_pitch_stable_click_free_and_preserves_written_velocity(sr):
    config = take()["treatment"]
    outcomes = {}
    for voice in ("round", "punch", "driven"):
        cfg = dict(config, sub_voice=voice)

        def render(velocity=94, glide=None):
            return sub_bass.render(26, 1.45, velocity, sr, glide, .4, cfg)

        audio = render()
        quiet = render(velocity=50)
        start, _ = studio_depth.glide_window(1.45)
        np.testing.assert_array_equal(audio, render())
        np.testing.assert_array_equal(audio[:int(sr*start)], render(glide=38)[:int(sr*start)])
        assert audio.dtype == np.float32 and np.isfinite(audio).all()
        assert np.array_equal(audio[:, 0], audio[:, 1])
        assert not audio[0].any() and not audio[-1].any()
        assert 0 < np.std(quiet) < np.std(audio)*.65
        body = audio[round(.13*sr):round(1.29*sr), 0]
        hz = np.argmax(abs(np.fft.rfft(body*np.hanning(len(body)), n=sr*5))) / 5.
        assert hz == pytest.approx(36.71, abs=.12)
        phone = compare.monitor([audio], sr, "speaker")[0]
        assert np.std(phone) > np.std(audio)*.05
        outcomes[voice] = (np.std(audio[sr:])/np.std(audio[:sr//4]), np.std(phone)/np.std(audio))
    assert outcomes["round"][0] > outcomes["driven"][0] > outcomes["punch"][0]
    assert outcomes["driven"][1] > outcomes["round"][1]
