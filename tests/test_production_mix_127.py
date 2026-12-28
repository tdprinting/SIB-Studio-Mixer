"""Exercise the actual mixer and the drum score used for audition and export."""
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, production_mix as mix, flow


def track(key="push", seed=62884606, **options):
    preset = next(p for p in E.BEAT_PRESETS if p.get("flow") == key)
    args = {k: preset[k] for k in ("idea", "style", "flow", "bpm", "chord_rhythm")}
    args.update(seed=seed, root=5, scale="minor", length="auto_song",
                custom_sections=[["Hook", 8, 1., E.PARTS], ["Verse", 8, .73, E.PARTS]])
    return E.make_plan(**dict(args, **options))


@pytest.mark.parametrize("mode", flow.MODES)
def test_drum_phrases_are_leaner_and_the_bass_still_locks(mode):
    before, after, patterns = 0, 0, set()
    for seed in range(10):
        p = E.set_rhythm(track(mode, seed), "bass", "lock")
        old = mix.change(p, False)
        assert mix.active(p) and not mix.active(old)
        a, b = E.arrange(old)[0], E.arrange(p)[0]
        drums = b["drums"]
        new = [(t, v) for t,v,_ in drums if v in ("hat", "openhat")]
        before += sum(v in ("hat", "openhat") for _,v,_ in a["drums"])
        after += len(new)
        patterns.add(tuple(new[:20]))
        assert all(t-s > .25 for (s,_), (t,_) in pairwise(new))
        assert [t for t,v,_ in drums if v=="kick"] == [n[0] for n in b["bass"]]
        # Removing an earlier kick changes the seeded velocity draw by a
        # few units. The backbeat instrument and its timing must stay fixed.
        def back(hits):
            return [h for h in hits if h[1] in ("rim", "snare", "clap") and h[2] >= 65]
        old_back, new_back = back(a["drums"]), back(drums)
        assert [n[:2] for n in old_back] == [n[:2] for n in new_back]
        assert all(abs(x[2]-y[2]) <= 4 for x,y in zip(old_back, new_back))
        assert mix.change(old, True) == p
    assert len(patterns) >= 4
    assert after <= .88 * before


def test_hand_written_parts_and_controls_are_respected(tmp_path):
    p = track()
    q = dict(p, edited_parts=["drums"], drum_events=[(2, "snare", 87)],
             drum_events_verse=[(5, "snare", 93)])
    assert mix.room_kit(p) == mix.room_kit(q) == "push"
    assert E.arrange(q)[0]["drums"] == E.arrange(mix.change(q, False))[0]["drums"]
    for q in (dict(p, density="original"), dict(p, density="full"), E.set_rhythm(p,"fills","more")):
        assert E.arrange(q) == E.arrange(mix.change(q, False))
    q = mix.change(p, False)
    assert "production_mix" not in q["design"]
    for value in (q,p):
        path = tmp_path / "plan.sibbeat.json"
        E.save_plan_json(value, path)
        assert E.arrange(E.load_plan_json(path)) == E.arrange(value)
    assert not mix.active(track(reference={"bpm":120}))


def test_kit_color_preserves_recorded_body_and_does_not_rewrite_sample():
    from sib_studio.core.beatgen import texture
    sr = 24000
    t = np.arange(sr//2,dtype=np.float32)/sr
    x = np.sin(t*2*np.pi*70)*np.exp(-t*8)
    original = x.copy()
    cache = {}
    settings = {"seed": 44,"tone": 0,"route":"pressure"}
    def difference(color):
        cfg = dict(settings, recorded_kit=color)
        y = texture.hit(x,"kick",sr,cfg,0,cache,False)
        z = texture.hit(-x,"kick",sr,cfg,0,{},False)
        return np.mean(abs(y-z))
    assert difference("push") > 2*difference(None)
    np.testing.assert_array_equal(original,x)


def test_meter_is_continuous_across_chunks_and_quiet_tails_remain_quiet():
    from scipy.signal import sosfilt
    from sib_studio.core.analysis import _k_weight_sos
    sr = 16000
    t = np.arange(sr*12)/sr
    x = np.stack([.1*np.sin(t*2*np.pi*f) for f in (66,241)], axis=1).astype(np.float32)
    power, step = mix._levels(x, sr)
    ref = sosfilt(_k_weight_sos(sr),x,axis=0).reshape(len(power),step*2)
    np.testing.assert_allclose(power, (ref**2).mean(axis=1), rtol=.001)
    p = track()
    for level in (0, 1.e-6):
        y = x*level
        mix.ride(y,sr,p,"chords",E.sections(p),15/p["bpm"])
        np.testing.assert_array_equal(y, x*level)
    y = np.ones((sr,2),np.float32)
    mix._ride(y,[(0,1.),(4000,.6),(8000,.8),(12000,.5)],800)
    np.testing.assert_allclose(y[::4000,0], [1.,.8,.7,.65], atol=.001)
    assert np.max(abs(np.diff(y[:,0]))) < .001


def test_fader_cache_and_offline_mix_agree():
    p = track(custom_sections=[["Hook", 2, 1., E.PARTS], ["Verse", 2, .7, E.PARTS]])
    sr, sps = 16000, 15/p["bpm"]
    raw, ev = E.render_raw(p, sr)
    dry = E.process_stems(p, raw, ev, sr, sps, False)
    assert E.reusable_units(mix.change(p, False), p, ev, ev, [], dry) == {}
    assert E.reusable_units(p, p, ev, ev, [], dry).keys() == dry.keys()
    q = dict(p,gains=dict(p["gains"],chords=.61,bass=0.,counter=.76))
    wet = E.process_stems(q, raw, ev, sr, sps)
    for k, y in dry.items():
        np.testing.assert_allclose(wet[k], y*q["gains"].get(k,1.), atol=2.e-6)
    from sib_studio.core.beatgen import mixing
    fx = mixing.transition_track(q, E.sections(q), sps, max(map(len,dry.values())), sr)
    y = E.master_from_processed(q, dry, fx, sr, sps)
    np.testing.assert_allclose(y, E.mixdown(q,raw,ev,sr,sps), atol=2.e-5)
