"""SIB Silk Lead: articulation belongs to the player, not a separate MIDI arrangement."""
import numpy as np
import pytest

from sib_studio.core.beatgen import drums, engine as E, guitar, performance, producer, songcraft, sounds


def lead(**options):
    return E.make_plan("psychedelic trap with Silk Lead, Tape Keys and strings",
                       **dict(dict(seed=4343, bpm=144, swing=.16, humanize=.4, length="loop8"), **options))


LINE = [(0., 3.95, 69, 91), (4., 4., 74, 95), (8., 2.1, 72, 87),
        (12., 3.95, 70, 85), (16., 4., 72, 90)]


@pytest.mark.parametrize("words", ["Silk Lead", "analogue lead", "soft synth lead", "analog synth lead"])
def test_named_solo_is_optional_and_recastable(words):
    text = "dark rap instrumental with "+words+", Tape Keys and cello"
    assert E.parse_idea(text)["roles"] == ["silk","tapekeys","cello"]
    p = E.make_plan(text, seed=87)
    assert p["sounds"]["melody"] == "synth:silk"
    q = producer.change_instruments(p, "acoustic")
    assert all(q["sounds"][k].startswith("live:") for k in E.PARTS if k!="drums")
    assert producer.change_instruments(q, "restore")["sounds"] == p["sounds"]
    for phrase in ("late night rap", "hazy trap", "after hours", "Travis Scott type beat"):
        assert any("synth:silk" in E.make_plan(phrase,seed=i)["sounds"].values() for i in range(40))


def test_generated_pitch_curve_is_shared_by_the_player_and_midi(tmp_path, monkeypatch):
    p = lead()
    interpreted, swing, played = performance.perform(p, "melody", LINE)
    # The shared player leaves a six-millisecond gap before the next strike.
    assert played and [(t, m, v) for t, d, m, v, _ in interpreted] == [(t, m, v) for t, d, m, v in LINE]
    gap = .006*p["bpm"]/15.
    assert [n[1] for n in interpreted] == pytest.approx([4-gap, 4-gap, 2.1, 4-gap, 4])
    assert [n[4].start for n in interpreted] == [0, -5, 0, 0, 0]
    assert 0 < interpreted[1][4].depth < .10
    assert interpreted[2][4].depth == 0.
    ev, bars = E.arrange(p)
    ev["melody"] = LINE
    monkeypatch.setattr(E, "arrange", lambda plan: (ev,bars))
    track = E._track
    messages = {}
    def record(name, events, program, **kwargs):
        messages[name] = (list(events), program)
        return track(name, events, program, **kwargs)
    monkeypatch.setattr(E, "_track", record)
    E.write_midi(p, tmp_path/"silk.mid")
    events, program = messages["melody"]
    assert program == bytes([0xC2,80])
    assert (0xB2,6,12) in [tuple(msg) for _,_,msg in events]
    begins = [int(drums.apply_swing(t,swing)*120) for t,*_ in interpreted]
    assert [t for t,_,msg in events if msg[0]==0x92] == begins
    bends = [(t,(msg[1]+128*msg[2]-8192)*12/8191) for t,_,msg in events if msg[0]==0xE2]
    assert dict(bends)[begins[1]] == pytest.approx(-5, abs=.001) and bends[-1][1]==0.
    slur = [(t,v) for t,v in bends if begins[1]<=t<begins[1]+100]
    seconds = (np.asarray([t for t,v in slur])-begins[1])*15/p["bpm"]/120
    np.testing.assert_allclose([v for t,v in slur], guitar.pitch(interpreted[1][4],seconds), atol=.001)


@pytest.mark.parametrize("rate", [12000, 44100, 48000])
def test_close_notes_glide_then_settle_on_the_written_pitch(rate):
    p = lead()
    notes, swing, expressive = performance.perform(p, "melody", LINE)
    audio = sounds.render_notes("synth:silk", notes, 15/p["bpm"], 3., rate, swing, expressive=expressive)
    t = int(4*rate*15/p["bpm"])
    def pitch(start, end):
        x = audio[t+round(start*rate):t+round(end*rate)].mean(axis=1)
        return np.argmax(abs(np.fft.rfft(x*np.hanning(len(x)),n=rate*2)))*.5
    assert 443 < pitch(.007, .032) < 505
    assert pitch(.105, .26) == pytest.approx(587.33, abs=1.4)
    assert np.isfinite(audio).all() and np.max(abs(audio)) < 1.
    assert abs(audio[t]-audio[t-1]).max() < 1900/rate


def test_written_notes_chords_and_bypassed_synth_stay_free_of_pitch_bends():
    p = lead()
    for q in (dict(p, edited_parts=["melody"]), songcraft.change(p,"studio_depth",False),
              dict(p, humanize=0), dict(p, reference={"bpm":119})):
        played, swing, expressive = performance.perform(q, "melody", LINE)
        assert not expressive and played == LINE
    chord = [(0., 4., m, 84) for m in (60,64,67)]
    q = dict(p,sounds=dict(p["sounds"],chords="synth:silk"))
    played, swing, expressive = performance.perform(q, "chords", chord)
    assert not expressive and all(len(n)==4 for n in played)
    audio = sounds.render_notes("synth:silk", played, .1, 1., 12000, swing, expressive=True)
    spectrum = abs(np.fft.rfft(audio[500:4650].mean(1),n=12000))
    assert all(spectrum[hz] > .36*spectrum.max() for hz in (262,330,392))


def test_generated_and_reloaded_lead_use_the_same_portamento_in_a_four_bar_audition():
    p = lead(bpm=137.5)
    q = E.deserialize_plan(E.serializable_plan(p))
    expected = E.render_raw(p,12000,parts=["melody"])[0]["melody"]
    start = round(64*15*12000/p["bpm"])
    region = (64, ("Loop B", 4, 1., E.PARTS))
    clip = E.render_raw(q,12000,parts=["melody"],region=region)[0]["melody"]
    np.testing.assert_allclose(clip[2400:start],expected[start+2400:start*2],atol=2.e-6)
