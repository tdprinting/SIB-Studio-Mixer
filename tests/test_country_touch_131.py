"""A real brush kit and long country notes survive passage, MIDI and project recall."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    compare, country_player as player, engine as E, mixing, performance, production_mix, songcraft,
)


def ballad(sound):
    return E.make_plan("country ballad", seed=804, bpm=87, length="loop8", palette="acoustic",
                       humanize=.35, sounds={"melody":"live:"+sound, "drums":"kit:country"})


def prior(plan):
    return dict(plan, design={k:v for k,v in plan["design"].items() if k != "country_touch"})


@pytest.mark.parametrize("name", ["solo", "harmonica"])
def test_bowed_notes_and_long_draws_carry_pressure_to_the_next_note(name, tmp_path):
    p = ballad(name)
    assert p["design"]["country_touch"] == 1
    original = deepcopy(p)
    written = [(0,6,69,86), (6,5,72,93), (15,1,71,76)]
    current = player.inflect(p, "melody", written, .7)
    old = player.inflect(prior(p), "melody", written, .7)
    assert [n[:4] for n in current] == [n[:4] for n in old]
    first, second, passing = [n[4] for n in current]
    assert not passing.pressure and not any(n[4].pressure for n in old)
    assert first.pressure[2] == second.pressure[1] == 1.
    assert second.mode == "slur" and second.pressure[-1] < first.pressure[-1] < 1.
    messages = []
    player.midi_pressure(messages, 2, 295, 430, second.pressure, 730)
    assert messages[0][0] == 295 and messages[-1] == (725, 1, bytes([0xB2,11,127]))
    assert all(m[:2] == bytes([0xB2,11]) for _, _, m in messages)
    for t, _, m in messages[:-1]:
        assert abs(m[2]/127-player.envelope(second.pressure,(t-295)/430)) < .004
    # Continuous gain on a fixed recording without changing the cached sample.
    def render(take):
        sr = 12000
        events = [(t*15/p["bpm"], m, v, d*15/p["bpm"], g) for t,d,m,v,g in take]
        from unittest.mock import patch
        wave = np.full((2*sr,2), .125, np.float32)
        wave.setflags(write=False)
        with patch.object(player.recorded_tone, "prepare", return_value=(0, 1., 1.)), \
             patch.object(player.recorded_tone, "shift", return_value=0):
            return player.play(name, events, sr, 3*sr, {name:{69:[]}}, lambda *a:"wave",
                               lambda *a:wave)
    a,b = render(current), render(old)
    assert np.all(a<=b+1.e-6) and np.mean(a[19600:21500]) < .81*np.mean(b[19600:21500])
    assert p == original and {"melody","drums"} <= E.performance_changes(p,prior(p))
    assert E.arrange(p) == E.arrange(prior(p))
    E.save_plan_json(p,tmp_path/"ballad.sibbeat.json")
    again = E.load_plan_json(tmp_path/"ballad.sibbeat.json")
    E.write_midi(p,tmp_path/"live.mid")
    E.write_midi(again,tmp_path/"recall.mid")
    assert (tmp_path/"live.mid").read_bytes() == (tmp_path/"recall.mid").read_bytes()
    if any(n[4].pressure for n in performance.perform(p,"melody",E.arrange(p)[0]["melody"])[0]):
        assert b"\xb2\x0b" in (tmp_path/"live.mid").read_bytes()


def test_generated_brush_mix_works_in_a_four_bar_preview_and_respects_edits():
    p = ballad("solo")
    excerpt = compare.excerpt_plan(p, compare.passages(p)["Loop B"])
    assert player.phrasing(p,"drums") and player.phrasing(excerpt,"drums")
    for q in (prior(p), dict(p,humanize=0), dict(p,edited_parts=["melody","drums"]),
              dict(p,custom_sections=E.serialize_sections(p)), songcraft.change(p,"studio_depth",False)):
        assert not player.phrasing(q,"drums") and not player.phrasing(q,"melody")
    assert not player.phrasing(dict(p,rhythm=dict(p["rhythm"],hook_edits=[{}])), "drums")
    assert not player.phrasing(dict(p,playing=dict(p["playing"],country="highway")), "drums")
    assert not player.phrasing(dict(p,sounds=dict(p["sounds"],drums="kit:trap")), "drums")
    sr = 12000
    t = np.arange(sr)/sr
    tuning = p["design"].get("kit_setup") or [0.,0.]
    y = (.1*np.sin(2*np.pi*419*2**(tuning[1]/12.)*t)*np.exp(-t*14)).astype(np.float32)
    def room(q):
        return mixing.drums_bus({"snare":np.column_stack([y,y])},sr,q)
    assert np.linalg.norm(room(excerpt)) < .85*np.linalg.norm(room(prior(excerpt)))


def test_rap_preview_keeps_the_selected_piano_margin():
    p = E.make_plan("moody trap", length="auto_song", seed=31, sounds={"chords":"live:grand"})
    preview = compare.excerpt_plan(p, compare.passages(p)["Hook"])
    assert production_mix.player_margin(preview,"chords") == production_mix.player_margin(p,"chords") == 4.25
    custom = dict(p,custom_sections=E.serialize_sections(p))
    assert production_mix.player_margin(compare.excerpt_plan(custom,compare.passages(custom)["Hook"]),"chords") is None
