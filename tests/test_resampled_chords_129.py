"""A chord print can answer a phrase without altering the players or clock."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, motion, producer, resampled_chords


@pytest.mark.parametrize("phrase,mode,sound", [
    ("half-speed Tape Keys", "halfspeed", "synth:tapekeys"),
    ("half speed Stage 73", "halfspeed", "live:stage73"),
    ("slowed down clean guitar", "halfspeed", "live:clean"),
    ("reversed Drift Pad", "backwards", "synth:drift"),
    ("reverse piano", "backwards", "live:grand"),
    ("backward keyboard", "backwards", "live:grand"),
    ("backwards nylon guitar", "backwards", "live:nylon"),
    ("reversed strings", "backwards", "live:strings"),
])
def test_name_the_chord_source_in_either_order(phrase, mode, sound):
    for band in (phrase, phrase + " and flute", "flute and " + phrase):
        idea = "full psychedelic trap beat with " + band
        p = E.make_plan(idea, seed=4310)
        for q in (p, producer.change_instruments(p, "session")):
            assert q["effect"]["mode"] == mode and q["sounds"]["chords"] == sound
            if "flute" in band:
                assert q["sounds"]["melody"] == "live:flute"
        pinned = E.make_plan(idea, seed=4310, sounds={"chords":"live:jazzgtr"})
        assert pinned["sounds"]["chords"] == "live:jazzgtr"


def test_negative_processing_instructions_do_not_create_a_new_player():
    text = "after hours, no reverse piano, without any half-speed guitar"
    assert not E.parse_idea(text)["roles"]
    assert resampled_chords.request("half time trap with a reverse pickup")[0] is None
    for i in range(26):
        assert E.make_plan(text, seed=i)["effect"]["mode"] not in ("octave","reverse","halfspeed","backwards")
        assert E.make_plan("after hours, no extra effects", seed=i)["effect"]["mode"] == "off"
        assert motion.PART[E.make_plan("after hours, dry chords", seed=i)["effect"]["mode"]] == "melody"
        q = E.make_plan("after hours", seed=i, palette="acoustic")
        assert q["effect"]["mode"] not in motion.CHORD_WINDOWS
    q = E.make_plan("hazy trap with reversed Tape Keys", seed=10, palette="classic")
    assert q["sounds"]["chords"] == "synth:tapekeys"


@pytest.mark.parametrize("mode", resampled_chords.MODES)
def test_three_producer_takes_keep_the_named_effect_with_their_singer(mode, tmp_path):
    idea = "after hours with a singer and "+motion.NAMES[mode]
    for p in producer.shortlist(idea=idea, seed=284, length="loop8", beat_vocals=True):
        assert p["effect"]["mode"] == mode and E.voices.active(p)
        assert E.reroll(p, "bass")["effect"] == p["effect"]
        off = motion.change(p, "off")
        assert E.arrange(p) == E.arrange(off)
        ev = E.arrange(p)[0]
        cache = {k: object() for k in E.PARTS}
        assert set(E.reusable_units(p, off, ev, ev, (), cache)) == set(E.PARTS)-{"chords"}
        E.write_midi(p, tmp_path/"effect.mid")
        E.write_midi(off, tmp_path/"off.mid")
        assert (tmp_path/"effect.mid").read_bytes() == (tmp_path/"off.mid").read_bytes()


def tone(sr, count, hz):
    mono = .3*np.sin(2*np.pi*hz*np.arange(count)/sr)
    return np.stack((mono, mono), axis=1).astype("f")


@pytest.mark.parametrize("sr,bpm", [(8000, 220), (12000, 137.25), (24000, 40), (44100, 95)])
@pytest.mark.parametrize("mode", resampled_chords.MODES)
def test_transposed_or_reversed_copy_is_local_and_fades_before_the_next_bar(sr, bpm, mode):
    p = E.make_plan("after hours, "+motion.NAMES[mode], seed=100, length="loop", bpm=bpm)
    n = round(sr*240/bpm)
    x = np.zeros((2*n, 2), np.float32)
    x[:n] = tone(sr, n, 640)
    original = deepcopy(p)
    y = motion.process(x, sr, p, "chords")
    diff = y-x
    assert p == original and np.isfinite(diff).all()
    assert not diff[:round(sr*.05)].any() and not diff[n-1:].any()
    assert .03 < np.max(abs(diff)) < .5
    spectrum = np.abs(np.fft.rfft(diff[:n].mean(1)))
    assert abs(spectrum.argmax()*sr/n - (320 if mode == "halfspeed" else 640)) < 2
    np.testing.assert_allclose(motion.process(x*.25, sr, p, "chords"), y*.25, atol=2e-6)
    assert np.std(diff[:,0]-diff[:,1]) < np.std(diff[:,0]+diff[:,1])*.35
    assert np.array_equal(x, motion.process(x, sr, p, "chords", score={"chords":[]}))
    assert np.array_equal(x, motion.process(x, sr, dict(p, effect=dict(p["effect"], depth=0)), "chords"))


def test_reverse_moves_the_second_attack_before_the_first_and_leaves_a_gap():
    p = E.make_plan("psychedelic trap, reversed guitar", seed=2, length="loop", bpm=120, swing=0)
    p["effect"].update(phase=0, depth=1.)
    sr = 16000
    step = sr//8
    x = np.zeros((16*step,2), np.float32)
    x[:step] = tone(sr,step,480)
    x[2*step:3*step] = tone(sr,step,820)
    wet = motion.process(x,sr,p,"chords")-x
    assert not wet[:5*step].any() and not wet[11*step:].any()
    for t, hz in ((8,820), (10,480)):
        piece = wet[t*step:(t+1)*step].mean(1)
        assert abs(np.argmax(abs(np.fft.rfft(piece)))*sr/step-hz) < 5
    # Reversing a filtered attack puts its short filter tail *before* the
    # note. It must decay within 10 ms and leave the rest of the gap clear.
    assert np.max(abs(wet[9*step:10*step-sr//100])) < .001


def test_half_speed_rejects_sub_bass_and_upsampling_images():
    p = E.make_plan("moody rap with half speed chords", seed=14, length="loop", bpm=120, swing=0)
    sr = 16000
    def copy(hz):
        x = tone(sr, sr*2, hz)
        return (motion.process(x, sr, p, "chords")-x)[sr:3*sr//2].mean(1)
    # The direct attack is dipped slightly under a reply. Isolate the new
    # layer by looking at the octave below the original fundamental.
    low, high = (abs(np.fft.rfft(copy(hz))) for hz in (80, 1040))
    assert low[20] < high[260]*.04
    assert high[sr//4-260] < high[260]*.001


@pytest.mark.parametrize("sound", ["synth:halo", "live:nylon", "live:grand", "synth:drift"])
@pytest.mark.parametrize("mode", resampled_chords.MODES)
def test_a_late_swell_uses_the_same_release_as_the_full_chord_recording(sound, mode):
    from sib_studio.core.beatgen import compare
    rate = 12000
    form = [["Verse", 3, .7, E.PARTS], ["Hook", 8, 1., E.PARTS],
            ["Bridge", 4, .55, ["bass", "drums"]]]
    p = E.make_plan("after hours instrumental", seed=4319, bpm=77., length="auto_song",
                    sounds={"chords":sound}, custom_sections=form, swing=.13,
                    transitions={"hook_drop_beats":0.})
    p = motion.change(p,mode)
    p["effect"].update(phase=7,depth=1.)
    whole, events = E.render_raw(p, rate, parts=["chords"])
    x = whole["chords"]
    full = motion.process(x, rate, p, "chords", score=events)-x
    step = 15./p["bpm"]
    for role in ("Hook", "Hook ending", "Bridge"):
        region = compare.passages(p)[role]
        clip, ev = E.render_raw(p,rate,parts=["chords"],region=region)
        y = clip["chords"]
        assert y.shape == (int((64*step+2.5)*rate),2)
        if role == "Bridge":
            assert not ev["chords"] and not y.any()
            continue
        assert min(t for t,*_ in ev["chords"]) >= 0
        view = compare.excerpt_plan(p,region)
        copy = motion.process(y, rate, view, "chords", score=ev)-y
        start = round(region[0]*step*rate)
        n = round(16*step*rate)
        assert np.std(copy[:n]) > .0005
        np.testing.assert_allclose(y[:n],x[start:start+n],atol=2.e-6)
        np.testing.assert_allclose(copy[:n], full[start:start+n], atol=2.e-6)
