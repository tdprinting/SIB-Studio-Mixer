"""Audio, note expression, MIDI and reuse of printed stems."""
from copy import deepcopy

import numpy as np
import pytest
from scipy import signal

from sib_studio.core import dsp, render_dsp
from sib_studio.core.beatgen import (
    country_player, engine as E, guitar, mixing, performance, production_mix, recorded_tone, session, songcraft,
    sounds, studio_depth as space, synth_palette, texture,
)


def rap(key="late", **options):
    return E.make_plan("hazy trap with glass, strings, harp and 808", seed=1831, flow=key,
                       length="loop8", bpm=144, root=5, scale="minor", glide=1., **options)


def band(**kwargs):
    return E.make_plan("country instrumental with fiddle, steel-string guitar and harmonica",
                       bpm=95, humanize=.42, seed=2462, length="loop8", **kwargs)


def test_light_and_long_glides_reach_the_written_pitch_without_an_attack_click():
    for sec in (.038, .22, 1.48):
        start, end = space.glide_window(sec)
        assert 0 < start < end < sec
    sr = 24000
    p = rap()
    cfg = dict(p["treatment"], sub_profile=space.sub_profile(p))
    x = texture.sub(33, 1.2, 96, sr, None, .38, cfg)[:, 0]
    y = texture.sub(33, 1.2, 96, sr, 45, .38, cfg)[:, 0]
    start, end = space.glide_window(1.2)
    assert np.array_equal(x[:int(start*sr)], y[:int(start*sr)])
    assert not np.array_equal(x[int(start*sr):], y[int(start*sr):])
    assert y[0] == 0 and abs(y[-1]) < .001
    assert np.isfinite(y).all() and np.max(np.abs(np.diff(y))) < .1
    # The high octave resolves over the last part of the slide.
    crossings = np.flatnonzero((y[:-1] <= 0) & (y[1:] > 0))
    assert sr/np.median(np.diff(crossings[-3:])) == pytest.approx(110., abs=2.)


@pytest.mark.parametrize("key", ["float", "push", "late", "swing"])
def test_written_slides_survive_the_texture_switch(key, monkeypatch, tmp_path):
    p = rap(key)
    dry = E.set_texture(p, False)
    assert space.sub_profile(p) == space.sub_profile(dry) == key
    assert space.sub_profile(dict(p, edited_parts=["bass"])) is None
    assert space.sub_profile(dict(p, reference={"bpm": 90})) is None
    events, bars = E.arrange(p)
    # Force one long slide regardless of whether the given seed had a pickup.
    events["bass"] = [(0, 8., 33, 96, 45)]
    monkeypatch.setattr(E, "arrange", lambda _: (events, bars))
    original = E._track
    written = {}
    def record(name, msgs, *a, **kw):
        written[name] = list(msgs)
        return original(name, msgs, *a, **kw)
    monkeypatch.setattr(E, "_track", record)
    for take in (p, dry):
        E.write_midi(take, tmp_path/"take.mid")
        bends = [(t, msg[1]+128*msg[2]-8192) for t, _, msg in written["bass"] if msg[0] == 0xe0]
        pitch = [(t, value) for t, value in bends if value]
        rate = p["bpm"]*120/15
        start, end = space.glide_window(8*15/p["bpm"])
        assert start*rate-1 <= pitch[0][0] <= start*rate+10
        assert abs(pitch[-1][0]-end*rate) <= 1.5
        assert len(pitch) >= 16 and pitch[-1][1] == 8191 and bends[-1][1] == 0
    a = E.render_raw(p, 12000, parts=["bass"])[0]["bass"]
    b = E.render_raw(dry, 12000, parts=["bass"])[0]["bass"]
    assert np.isfinite(a).all() and np.isfinite(b).all() and not np.array_equal(a, b)


def test_throws_are_filtered_stereo_and_end_before_the_next_line():
    p = rap("float")
    sr = 12000
    step = round(15*sr/p["bpm"])
    audio = np.zeros((step*32, 2), np.float32)
    audio[:step] = np.sin(np.arange(step)*2*np.pi*650/sr)[:, None]*.25
    source = audio.copy()
    score = {"melody": [(0, 1., 70, 100), (15., 1., 68, 80)]}
    out = space.print_space(audio, sr, p, "melody", score, E.sections(p))
    assert np.array_equal(audio, source) and out.dtype == np.float32
    assert np.array_equal(out[:step*6], source[:step*6])
    first = np.std(out[step*6:step*8], axis=0)
    second = np.std(out[step*12:step*14], axis=0)
    assert first.max() > second.max() > .002 and first.argmax() != second.argmax()
    assert not out[step*15:].any()
    busy = dict(melody=[score["melody"][0], (3., 10., 68, 80)])
    assert np.array_equal(space.print_space(audio, sr, p, "melody", busy, E.sections(p)), source)
    assert space.print_space(audio, sr, dict(p, edited_parts=["melody"]), "melody", score, ()) is audio


def test_reverse_swell_does_not_cross_the_drop_or_an_empty_section():
    p = rap("late", transitions={"hook_drop_beats": 1.})
    sr = 12000
    step = 15*sr/p["bpm"]
    start = round(32*step)
    x = np.zeros((2*start, 2), np.float32)
    x[start:] = np.sin(np.arange(start)*2*np.pi*370/sr)[:, None]
    sections = [("Verse", 2, .71, {"chords"}), ("Hook", 2, 1., {"chords"})]
    y = x.copy()
    space._swell(y, sr, p, sections, step)
    assert np.max(abs(y[:start])) > .15
    assert not np.any(y[start-round(4*step):start]) and np.array_equal(y[start:], x[start:])
    dry = x.copy()
    space._swell(dry, sr, p, [("Verse", 2, .71, set()), sections[1]], step)
    np.testing.assert_array_equal(dry, x)
    out = space.print_space(x, sr, p, "chords", {"chords": [(32, 15, 67, 90)]}, sections)
    assert out.dtype == np.float32 and np.isfinite(out).all()
    assert np.std(out[start:, 0]-out[start:, 1]) > .1
    assert not x[:start].any()


def test_the_echo_stays_in_its_own_section_and_respects_the_singer():
    p = rap("float", transitions={"hook_drop_beats": 1.0})
    sr = 12000
    step = int(15*sr/p["bpm"])
    x = np.zeros((step*32, 2), np.float32)
    x[8*step:9*step] = np.sin(2*np.pi*730*np.arange(step)/sr)[:, None]
    parts = [("Verse", 1, .7, E.PARTS), ("Hook", 1, 1., E.PARTS)]
    score = {"melody": [(8., 1., 66, 90)], "counter": [(13.25, 3., 72, 86)]}
    print_fx = lambda plan: space.print_space(x, sr, plan, "melody", score, parts)
    np.testing.assert_array_equal(print_fx(p), x)
    open_plan = dict(p, transitions={"hook_drop_beats": 0.})
    assert np.std(print_fx(open_plan)-x) > .001
    voice = E.voices.change(open_plan, "refrain")
    np.testing.assert_array_equal(print_fx(voice), x)
    assert not print_fx(open_plan)[step*16:].any()
    cached = {part: object() for part in E.PARTS}
    a = E.arrange(p)[0]
    assert "melody" not in E.reusable_units(p, open_plan, a, a, (), cached)


def test_acoustic_room_and_phase_coherent_bass():
    sr = 24000
    x = np.zeros((3*sr, 2), np.float32)
    x[2*sr-25] = 1.
    wet = space.acoustic_room(x, sr)
    assert np.array_equal(wet[:2*sr], x[:2*sr])
    assert wet[2*sr:2*sr+round(.085*sr),0].any() and not wet[2*sr:2*sr+round(.085*sr),1].any()
    assert wet[2*sr+round(.10*sr):,1].any()
    assert not x[2*sr:].any() and np.isfinite(wet).all()
    for hz, low, high in ((48,0.,.04), (123,.48,.52), (300,.96,1.01), (1000,.99,1.01)):
        src = np.sin(2*np.pi*hz*np.arange(sr)/sr).astype("f")
        center = slice(sr//8,-sr//8)
        filtered = space.center_bass(src, sr)[center]
        gain = np.std(filtered)/np.std(src[center])
        assert low <= gain <= high and filtered.dtype == np.float32
        assert np.corrcoef(src[center], filtered)[0,1] > .9999


@pytest.mark.parametrize("part", ["melody", "counter"])
def test_bow_and_draw_use_the_same_midi_gesture_as_audio(part, tmp_path):
    p = band()
    notes = [(0, 4., 65, 91), (4, 5., 67, 83), (12, 3., 62, 79)]
    take, swing, expressive = performance.perform(p, part, notes)
    assert expressive and not swing
    assert take[0][4].start < 0 and take[0][4].depth > 0
    assert take[1][4].mode == "slur"
    assert all(a[0]+a[1] < b[0] for a,b in zip(take, take[1:]))
    assert all(isinstance(n[4], guitar.Touch) for n in take)
    assert country_player.inflect(dict(p, edited_parts=[part]), part, notes, .65) is notes
    E.write_midi(p, tmp_path/"band.mid")
    data = (tmp_path/"band.mid").read_bytes()
    channel = 2 if part == "melody" else 3
    assert bytes([0xb0+channel, 6, 12]) in data
    assert bytes([0xe0+channel, 0, 64]) in data


def test_recorded_takes_are_repeatable_and_do_not_modify_the_sample_bank():
    p = band()
    assert session.installed() and country_player.doubles(p)
    dry = songcraft.change(p, "studio_depth", False)
    assert not country_player.doubles(dry)
    parts = ["chords", "melody", "counter"]
    # Disabling Studio depth also removes the country drummer's touch.
    assert country_player.kit(p) == "porch" and country_player.kit(dry) is None
    assert E.performance_changes(p, dry) == {*parts, "drums"}
    sr = 12000
    raw, notes = E.render_raw(p, sr, parts=parts)
    saved = deepcopy(raw)
    clean, score = E.render_raw(dry, sr, parts=parts)
    assert notes == score
    again, _ = E.render_raw(p, sr, parts=parts)
    for part in parts:
        np.testing.assert_array_equal(raw[part], saved[part])
        np.testing.assert_array_equal(raw[part], again[part])
        assert np.isfinite(raw[part]).all() and np.std(raw[part]-clean[part]) > 1.e-5
    rendered = {key: object() for key in E.PARTS}
    assert not E.reusable_units(p, dry, notes, score, [], rendered)
    assert set(E.reusable_units(p, p, notes, notes, [], rendered)) == set(E.PARTS)
    finger = deepcopy(notes)
    finger["chords"].fingers.clear()
    assert E.score_changes(notes, finger) == {"chords"}


@pytest.mark.parametrize("name", synth_palette.PATCHES)
def test_atmospheric_patches_keep_pitch_attacks_and_mono_body(name):
    sid = "synth:" + name
    assert dict(sounds.catalog())[sid] == synth_palette.PATCHES[name][0]
    assert sounds.portable_sound(sid, "melody") == sid
    for sr in (12000, 44100, 48000):
        x = sounds.synth_note_stereo(name, 69, .78, 115, sr)
        assert x.dtype == np.float32 and x.shape[1] == 2 and np.isfinite(x).all()
        assert not x[0].any() and not x[-1].any() and np.max(abs(x)) < 1.
        mono = x.mean(axis=1)
        assert np.argmax(abs(np.fft.rfft(mono, n=sr))) == 440
        assert np.std(mono) > .87*np.std(x) and np.std(x[:,0]-x[:,1]) > .012
        assert np.std(x) > 2*np.std(sounds.synth_note_stereo(name, 69, .78, 52, sr))
        assert np.max(abs(sounds.synth_note_stereo(name, 65, .058, 90, sr)[:int(.058*sr)])) > .1
        for midi, take in ((32, 0), (79, 1), (95, 2), (101, 0)):
            hard = sounds.synth_note_stereo(name, midi, .28, 127, sr, seed=take)
            assert .15 < np.max(abs(hard)) < 1.
        # Oscillators beyond the guard band are omitted, never folded down.
        if sr == 12000:
            assert not sounds.synth_note_stereo(name, 120, .2, 127, sr).any()
    phrase = [(16*i, 3., 69, 95) for i in range(4)]
    a = sounds.render_notes(sid, phrase, .1, 6.4, 12000)
    b = sounds.render_notes(sid, phrase, .1, 6.4, 12000)
    np.testing.assert_array_equal(a, b)
    window = 16*1200
    assert not np.array_equal(a[:window], a[window:2*window])
    np.testing.assert_array_equal(a[:window], a[window*3:window*4])


def test_atmospheric_palette_is_selectable_exportable_and_optional(tmp_path):
    idea = "hazy trap, prism pluck with analog pad and tape keys"
    p = E.make_plan(idea, seed=35, length="loop")
    assert [p["sounds"][k] for k in ("melody","chords","counter")] == [
        "synth:prism", "synth:drift", "synth:tapekeys"]
    path = tmp_path/"Atmosphere.mid"
    E.write_midi(p, path)
    data = path.read_bytes()
    for channel, key in enumerate(("drift", "prism", "tapekeys"), 1):
        assert bytes((0xc0+channel, synth_palette.PATCHES[key][1])) in data
    for prompt in (idea, "after hours", "Travis Scott type beat"):
        for seed in range(6):
            dry = E.make_plan(prompt, seed=seed, palette="acoustic")
            assert all(dry["sounds"][k].startswith("live:") for k in ("bass","melody","chords","counter"))


def test_one_mic_gain_keeps_ghost_notes_and_ignores_fast_rolls():
    p = rap()
    hits = [(0., "kick", 111), (1., "hat", 61), (3., "hat", 92), (8., "clap", 102)]
    sr = 24000
    mics = production_mix.kit_attacks(p, hits, sr)
    assert set(mics) == {"hat", "clap"}
    assert mics["hat"][0] == (int((1+p["swing"])*15/p["bpm"]*sr), 61)
    for q in (songcraft.change(p, "studio_depth", False), production_mix.change(p, False),
              E.set_texture(p, False), dict(p, palette="acoustic"), band()):
        assert not production_mix.kit_attacks(q, hits, sr)
    x = np.zeros((sr, 2), np.float32)
    gain = lambda hits: production_mix.strike_gain(p, "clap", x, sr, hits, .4)
    assert gain([(0, 100)]) == .4
    for at, v in ((0, 76), (5000, 114)):
        x[at:at+960] = .27*(v/127.)**1.15
    saved = x.copy()
    assert gain([(0, 76)]) == pytest.approx(gain([(5000, 114)]), rel=1.e-4)
    assert .4 < gain([(0, 76), (5000, 114)]) < .8
    assert gain([(0, 76), (120, 114)]) == gain([(0, 33)]) == .4
    np.testing.assert_array_equal(x, saved)


@pytest.mark.parametrize("part, limit", (("melody", .62), ("chords", .82), ("counter", .85)))
def test_side_limit_is_one_constant_gain_for_the_whole_take(part, limit):
    t = np.arange(287000)/44100
    mid = np.sin(500*t)*.12
    side = np.sin(870*t)*np.linspace(.08, .48, len(t))
    x = np.stack((mid+side, mid-side),axis=1).astype("f")
    space.focus(x,part)
    np.testing.assert_allclose(x.mean(axis=1), mid, atol=1.e-7)
    after = (x[:,0]-x[:,1])*.5
    np.testing.assert_allclose(after, side*(limit*np.std(mid)/np.std(side)), atol=5.e-6)
    dry = np.stack((mid, mid*.91),axis=1).astype("f")
    original = dry.copy()
    space.focus(dry,part)
    np.testing.assert_array_equal(original,dry)
    opposed = np.stack((mid,-mid),axis=1).astype("f")
    space.focus(opposed,part)
    assert np.max(abs(opposed)) > .1


def test_close_mics_are_part_of_the_performance_and_legacy_audio_bypasses_them():
    p = rap("push")
    q = songcraft.change(p, "studio_depth", False)
    assert production_mix.studio_kit(p) == "push"
    assert not production_mix.studio_kit(q)
    assert "drums" in E.performance_changes(q,p)
    assert "drums" in E.performance_changes(E.set_texture(p,False),p)
    raw = E.render_raw(p, 12000, parts=["drums"])[0]["drums"]
    dry = E.render_raw(q, 12000, parts=["drums"])[0]["drums"]
    assert np.isfinite(raw["hat"]).all() and not np.array_equal(raw["hat"],dry["hat"])
    np.testing.assert_array_equal(raw["kick"],dry["kick"])
    assert not production_mix.studio_kit(dict(p,reference={"bpm":79}))
    assert not production_mix.studio_kit(dict(p,sounds=dict(p["sounds"],drums="kit:sib")))


def test_kick_presence_preserves_mic_dynamics_and_the_tail():
    p = rap("late")
    sr = 24000
    # A quiet pickup and a downbeat with the same beater and tuning.
    t = np.arange(sr//6)/sr
    head = (np.sin(2*np.pi*65*t)*.34 + .006*np.sin(2*np.pi*2400*t))*np.exp(-t*19)
    x = np.zeros((sr, 2), np.float32)
    x[:len(t)] = head[:,None]
    x[sr//2:sr//2+len(t)] = .4*head[:,None]
    kicks = [(0., "kick", 110), (4., "kick", 51)]
    p = dict(p, bpm=120)
    y = x.copy()
    production_mix.kick_attack(p, y, kicks, sr)
    assert .002 < np.max(np.abs(y-x)) <= .161
    np.testing.assert_allclose(y[sr//2:], y[:sr//2]*.4, atol=2.e-6)
    np.testing.assert_array_equal(y[sr//32:sr//2], x[sr//32:sr//2])
    assert not np.any(y[0]) and np.array_equal(y[:,0], y[:,1])
    for q in (songcraft.change(p, "studio_depth", False), band(), dict(p, palette="acoustic")):
        y = x.copy()
        production_mix.kick_attack(q, y, kicks, sr)
        np.testing.assert_array_equal(y, x)


def test_bass_recovers_between_kicks_and_bypasses_manual_parts(monkeypatch):
    sr = 24000
    g = mixing._duck([0., .21, .223, .999], sr, sr, depth=.68, release=.1, hold=.027)[:,0]
    assert .319 < g.min() and g.max() == 1.
    np.testing.assert_allclose(g[100:640], .32, atol=1.e-6)
    assert g[round(.085*sr)] > .95 and g[round(.15*sr)] == 1.
    assert np.max(abs(np.diff(g))) < .014
    p = rap("push")
    calls = []
    orig = mixing._duck
    def check(*a, **kw):
        calls.append(kw["hold"])
        return orig(*a, **kw)
    monkeypatch.setattr(mixing, "_duck", check)
    src = np.sin(np.arange(sr)*2*np.pi*58/sr).astype("f")[:,None]
    for take in (p, dict(p, edited_parts=["bass"]), songcraft.change(p, "studio_depth", False),
                 dict(p, reference={"bpm":90}), band()):
        mixing.bass_bus(src, sr, take, [.12])
    assert calls == [.033, 0., 0., 0., 0.]


@pytest.mark.parametrize("midi", [29, 32, 33, 37, 39])
def test_low_808_has_audible_upper_partials_and_a_dominant_fundamental(midi):
    sr = 24000
    cfg = dict(route="night", tone=0, sub_profile="float")
    x = texture.sub(midi, 1.2, 112, sr, None, .27, cfg)[:,0]
    y = x[sr//6:sr]
    power = abs(np.fft.rfft(y*np.hanning(len(y)), n=sr))**2
    hz = round(440*2**((midi-69)/12.))
    assert power[hz-3:hz+4].sum() > .90*power.sum()
    assert .0026 < power[235:1200].sum()/power.sum() < .012
    assert power[1200:].sum() < .00001*power.sum()


def test_new_instruments_are_in_the_automatic_pool_and_explicit_choices_win():
    for prompt, patch in (("late night rap", "tapekeys"), ("psychedelic trap", "prism"),
                          ("after hours", "tapekeys"), ("Travis Scott type beat", "prism")):
        chosen = [E.make_plan(prompt, seed=k, length="loop")["sounds"] for k in range(32)]
        assert any(q["melody"] == "synth:"+patch for q in chosen)
        assert any(q["chords"] == "synth:drift" for q in chosen)
        assert any(all(q[p].startswith("live:") for p in ("melody","chords","counter")) for q in chosen)
        for seed in (40,47):
            p = E.make_plan(prompt, seed=seed, sounds={"chords":"live:nylon","melody":"live:vibes"})
            assert p["sounds"]["chords"] == "live:nylon" and p["sounds"]["melody"] == "live:vibes"


def test_render_bank_scope_closes_on_cancel_and_nested_audition(monkeypatch, tmp_path):
    import zipfile
    bank = tmp_path/"samples.zip"
    with zipfile.ZipFile(bank,"w") as store:
        store.writestr("close", b"one")
        store.writestr("room", b"two")
    monkeypatch.setattr(session,"BANK",bank)
    archives = []
    def opened(path):
        archives.append(zipfile.ZipFile(path))
        return archives[-1]
    monkeypatch.setattr(session,"ZipFile",opened)
    assert session._sample_bytes("room") == b"two" and archives[0].fp is None
    with pytest.raises(InterruptedError), session.read_banks():
        assert session._sample_bytes("close") == b"one"
        with session.read_banks():
            assert session._sample_bytes("room") == b"two"
        assert archives[2].fp is None and session._sample_bytes("room") == b"two"
        assert len(archives) == 3 and archives[1].fp is not None
        raise InterruptedError
    assert all(a.fp is None for a in archives) and session._open_banks.get() is None


def test_slow_recorded_attacks_speak_on_short_notes_without_amplifying_silence():
    sr = 24000
    t = np.arange(sr)/sr
    wave = np.sin(2*np.pi*350*t)*.2*np.clip((t-.22)/.07, 0., 1.)
    src = np.repeat(wave[:,None], 2, axis=1).astype("f")
    src.setflags(write=False)
    trim, gain, support = recorded_tone.prepare(src, sr, "strings")
    assert .15*sr < trim < .21*sr
    played = src[trim:trim+sr//6].copy()
    recorded_tone.shape(played, sr, trim, gain, support)
    assert not played[0].any() and np.std(played) > .045
    assert recorded_tone.prepare(src[:120],sr,"strings") == (0, 1., 1.)
    assert recorded_tone.prepare(src*0.,sr,"strings") == (0, 1., 1.)
    assert recorded_tone.prepare(src,sr,"grand") == (0, 1., 1.)
    assert recorded_tone.shift("unknown.flac", -3) == -3


@pytest.mark.parametrize("name, midi", [("solo", 60), ("solo", 76), ("flute", 60),
                                        ("strings", 66), ("cello", 57)])
def test_real_zone_entrances_and_intonation(name, midi):
    sr = 24000
    note = [(0.,midi,76,.92,None)]
    render = lambda aligned: session.play(name,note,sr,sr,expressive=True,natural=True,align=aligned)
    before = render(False)
    after = render(True)
    np.testing.assert_array_equal(render(False), before)
    assert np.isfinite(after).all() and not np.array_equal(before,after)
    energy = np.mean(after.reshape(100,-1)**2,axis=1)
    assert np.argmax(energy > .12*energy.max()) <= 12
    if midi == 60:
        def pitch_error(x):
            # Bowed notes can have a stronger second harmonic and several
            # vibrato sidebands. Measure alignment across the first 8 partials.
            hz = 440*2**((midi-69)/12.)
            y = x[sr//4:int(.62*sr)].mean(axis=1)
            spectrum = abs(np.fft.rfft(y*np.hanning(len(y)), n=sr*4))
            cents = np.arange(-50, 51)
            bins = 4*hz*2**(cents[:,None]/1200.) * np.arange(1,9)
            strength = np.interp(bins, np.arange(len(spectrum)), spectrum).sum(1)
            return abs(cents[np.argmax(strength)])
        assert pitch_error(after) <= 10 and pitch_error(before) >= 18


def test_recording_alignment_follows_depth_and_manual_part_ownership():
    p = rap()
    q = songcraft.change(p, "studio_depth", False)
    assert {"melody", "chords", "counter"} <= E.performance_changes(p,q)
    assert not recorded_tone.enabled(dict(p, reference={"bpm":90}), "chords")
    assert not recorded_tone.enabled(dict(p, edited_parts=["chords"]), "chords")
    assert not recorded_tone.enabled(q, "chords")
    assert not recorded_tone.enabled(p, "bass")
    for part in ("melody", "chords", "counter"):
        assert recorded_tone.enabled(p, part)
        assert part in E.performance_changes(p, dict(p, edited_parts=[part]))


def test_short_violin_answers_keep_both_bow_directions_in_balance():
    sr = 24000
    peaks = []
    with session.read_banks():
        for key in (42, 49, 51, 52, 55, 57, 59, 60, 62, 66, 69, 76, 83, 86):
            notes = [(0., key, 76, .18, None), (.5, key, 76, .18, None)]
            audio = session.play("strings", notes, sr, sr, expressive=True, natural=True, align=True)
            a, b = np.split(audio, 2)
            assert not np.array_equal(a, b)
            for y in (a,b):
                energy = np.mean(y.reshape(50, -1)**2, axis=1)
                peaks.append(10*np.log10(energy.max()))
                assert np.argmax(energy > .35*energy.max()) <= 14
                if key in (59, 60):
                    # Both alternates in this zone had a flat sustained bow.
                    sample = y[round(sr*.02):round(sr*.27)].mean(axis=1)
                    spectrum = abs(np.fft.rfft(sample*np.hanning(len(sample)), n=sr*4))
                    cents = np.arange(-50, 51)
                    hz = 440*2**((key-69)/12.)
                    bins = 4*hz*2**(cents[:,None]/1200.) * np.arange(1,9)
                    energy = np.interp(bins, np.arange(len(spectrum)), spectrum).sum(1)
                    assert abs(cents[np.argmax(energy)]) < 9
    assert np.ptp(peaks) < 5.


def test_wind_chords_keep_independent_releases_and_midi_gates():
    p = rap()
    p = dict(p, sounds=dict(p["sounds"], chords="live:clarinet"))
    score = [(0, 4., 60, 92), (0, 4., 64, 90), (0, 4., 67, 89)]
    assert performance.section(p, "chords")
    assert not performance.section(p, "melody")
    played,_,_ = performance.perform(p, "chords", score)
    assert len(played) == 3 and min(row[1] for row in played) > 2.
    sr = 16000
    events = [(0., m, v, .55, None) for t,d,m,v in score]
    def clarinet(notes, ensemble):
        return session.play("clarinet", notes, sr, sr, expressive=True, align=True, section=ensemble)
    together = clarinet(events, True)
    np.testing.assert_allclose(together, sum(clarinet([e],False) for e in events), atol=1.e-6)
    np.testing.assert_array_equal(clarinet(events,False), clarinet(events[-1:],False))
    for take in (songcraft.change(p, "studio_depth", False), dict(p, edited_parts=["chords"])):
        assert not performance.section(take, "chords")
        assert "chords" in E.performance_changes(p, take)


@pytest.mark.parametrize("channels", (1,2))
def test_overlap_add_keeps_silent_blocks_seams_and_last_partial_tail(channels):
    rng = np.random.default_rng(713)
    x = rng.normal(0,.09,(354681,channels)).astype("f")
    x[57000:278294] = 0
    ir = rng.normal(0,.015,(47521,2)).astype("f")
    ref = signal.fftconvolve(x,ir,axes=0)[:len(x)]
    out = render_dsp.room(x,ir)
    assert out.dtype == np.float32
    np.testing.assert_allclose(out,ref,rtol=0.,atol=1.5e-6)
    ref = dsp.reverb(x,44100,ir=ir)
    np.testing.assert_allclose(dsp.reverb(x,44100,ir=ir,partitioned=True),ref,atol=2.e-6,rtol=0.)
    envelope = rng.normal(-1., 1., int(np.ceil(len(x)/32)))
    ctrl = dsp.expand_ctrl(envelope,len(x))
    with render_dsp.rendering():
        np.testing.assert_array_equal(dsp.expand_ctrl(envelope,len(x)),ctrl)
