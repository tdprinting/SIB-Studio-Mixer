from sib_studio.core.beatgen import engine as E, voices
import numpy as np


def test_vocal_switch_is_a_reversible_bus_mute():
    p = E.make_plan("dark melodic trap with a sung refrain", length="loop", seed=83)
    assert voices.vocal_parts(p) == {"counter"}
    p["mixer"] = dict(muted=["fx"], solo=[])
    before = E.serializable_plan(p)
    off = dict(p, mixer=voices.vocal_mixer(p, False))
    assert E.mix_mutes(off) == {"counter", "fx"}
    assert E.serializable_plan(dict(off, mixer=voices.vocal_mixer(off, True))) == before
    assert E.serializable_plan(p) == before
    units = {k: np.full((8000, 2), .1, dtype=np.float32) for k in E.PARTS}
    mix = E.master_from_processed(off, units, None, 8000, 15/p['bpm'])
    units["counter"] *= 0
    np.testing.assert_array_equal(mix, E.master_from_processed(p, units, None, 8000, 15/p['bpm']))


def test_voice_switch_leaves_other_solos_and_instrumental_replies():
    p = dict(sounds=dict(counter="live:flute", melody="live:voxair", chords="synth:choir"),
             mixer=dict(solo=["drums", "melody"], muted=["bass"]))
    assert voices.vocal_parts(p) == {"chords", "melody"}
    assert voices.vocal_mixer(p, False) == dict(muted=["bass", "chords", "melody"], solo=["drums"])


def test_optional_layers_override_preset_independently():
    for vocals in (False, True):
        for scene in ("off", "rain"):
            p = E.make_plan("atmospheric dark trap with choir, rain and a sung refrain",
                            beat_vocals=vocals, environment=scene, seed=83)
            assert bool(voices.vocal_parts(p)) == vocals
            assert bool(p.get("vocal_hook")) == vocals
            assert p["ambience"]["scene"] == scene


def test_opt_in_adds_singer_to_instrumental_idea():
    p = E.make_plan("piano and drums", beat_vocals=True, environment="off", seed=12)
    assert voices.vocal_parts(p) == {"counter"}
    assert p["ambience"]["scene"] == "off"
