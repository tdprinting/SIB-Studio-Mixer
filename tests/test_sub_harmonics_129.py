"""Pitch cues on small speakers, slides, playback, recall and mixer ownership."""
import numpy as np
import pytest

from sib_studio.core.beatgen import compare, engine as E, producer, studio_depth, sub_bass


def song(extra="", **options):
    return E.make_plan("atmospheric rap instrumental, deep round 808"+extra, seed=92113,
                       root=2, scale="minor", length="loop8", **options)


@pytest.mark.parametrize("words", ["no bass harmonics", "without 808 harmonics",
                                   "skip extra low-note harmonics", "no extra sub-bass harmonics"])
def test_declining_pitch_cue_keeps_the_bass_part_and_the_sound(words):
    p, q = song(), song(", "+words)
    assert sub_bass.harmonics(p) and not sub_bass.harmonics(q)
    assert sub_bass.voice(q) == "round" and sub_bass.low(q)
    assert E.arrange(q) == E.arrange(p) and E.arrange(q)[0]["bass"]
    assert sub_bass.harmonics(song(", no vocal harmony"))
    assert not E.arrange(song(", no bass"))[0]["bass"]


def test_low_note_harmonics_are_part_of_the_instrument_and_follow_the_voice():
    p = song()
    assert p["design"]["sub_harmonics"] == 1
    written = [(0.,7.,26,94,38), (8.,6.,42,90,30)]
    q = E.apply_note_edits(p, {"bass": written})
    assert sub_bass.harmonics(q)
    old = sub_bass.change(q, presence=False)
    assert "sub_harmonics" not in old["design"]
    assert E.arrange(old) == E.arrange(q)
    assert E.arrange(q)[0]["bass"] == written
    assert E.performance_changes(old,q) == {"bass"}
    assert "low-note harmonics" in sub_bass.label(q) and "harmonics" not in sub_bass.label(old)
    for patch in ("classic", "driven"):
        dry = sub_bass.change(q, tone=patch)
        assert not sub_bass.harmonics(dry) and sub_bass.harmonics(sub_bass.change(dry, tone="punch"))
        with pytest.raises(ValueError):
            sub_bass.change(dry, presence=True)
    for take in (E.set_texture(p,False), E.songcraft.change(p,"studio_depth",False),
                 song(sounds={"bass":"synth:808"}), song(reference={"bpm":135}),
                 song(palette="acoustic"), song(density="original")):
        assert not sub_bass.harmonics(take)
    assert all(sub_bass.harmonics(t) for t in producer.shortlist(idea=p["idea"],length="loop",seed=843))


def test_bass_only_render_piano_roll_and_midi_ownership(tmp_path):
    p = song()
    earlier = sub_bass.change(p, presence=False)
    for q in (p, earlier):
        recall=E.deserialize_plan(E.serializable_plan(q))
        assert sub_bass.harmonics(q) == sub_bass.harmonics(recall)
        sound = E.render_raw(q, 12000, parts=["bass"])[0]["bass"]
        np.testing.assert_array_equal(sound,E.render_raw(recall,12000,parts=["bass"])[0]["bass"])
    a,b = [E.audition_notes(q, "bass", [(0.,4.,27,112,None)], 12000) for q in (p,earlier)]
    assert np.std(a-b) > .005
    assert np.std(E.render_raw(p,12000,parts=["bass"])[0]["bass"]-sound) > .002
    E.write_midi(p,tmp_path/"current.mid")
    E.write_midi(earlier,tmp_path/"older.mid")
    assert (tmp_path/"current.mid").read_bytes() == (tmp_path/"older.mid").read_bytes()


@pytest.mark.parametrize("rate", [8000, 24000, 44100, 96000])
@pytest.mark.parametrize("patch", ["round","punch"])
def test_low_harmonics_strengthen_small_speaker_pitch_and_keep_the_original_root(rate,patch):
    def wave(m, enabled, glide=None):
        return sub_bass.render(m, .95, 102, rate, glide, .32,
                               dict(tone=0, sub_voice=patch, sub_harmonics=enabled))
    def stats(m,enabled):
        x = wave(m, enabled)
        cut = slice(round(rate*.15), round(rate*.79))
        phone = compare.monitor([x], rate, "speaker")[0][cut,0]
        y = x[cut,0]
        hz = 440*2**((m-69)/12)
        tone = abs(np.dot(y, np.exp(2j*np.pi*hz*np.arange(len(y))/rate)))
        return np.std(phone), np.std(y), tone
    for m in (26,29,32):
        earlier, current = np.array(stats(m,False)), np.array(stats(m,True))
        lift,level,f0 = 20*np.log10(current/earlier)
        assert 1.15 < lift < 6. and 0 < level < .5 and abs(f0) < .04
    start, end = studio_depth.glide_window(.95)
    for m,target in ((32,44),(44,32)):
        enhanced = wave(m,True,target)
        np.testing.assert_array_equal(enhanced[:int(rate*start)],wave(m,True)[:int(rate*start)])
        assert np.array_equal(enhanced[:,0],enhanced[:,1])
        delta = enhanced-wave(m,False,target)
        assert np.isfinite(delta).all()
        quiet, louder = delta[:int(rate*start)],delta[round(rate*end):]
        if m==32:
            quiet, louder = louder, quiet
        assert np.max(abs(quiet)) < 1.e-6 and np.max(abs(louder)) > .001
    np.testing.assert_array_equal(wave(45,True), wave(45,False))
