"""The steel-style patch uses the installed guitar takes and an expressive MIDI part."""
from copy import deepcopy
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import (
    engine as E, guitar, pedal_steel, performance, producer, session, songcraft, sounds, synth_palette,
)


def plan(**options):
    kwargs = dict(idea="country ballad instrumental with pedal steel, steel-string guitar and piano",
                  seed=477, scale="major", root=7, bpm=84, length="loop8", humanize=.41)
    return E.make_plan(**dict(kwargs, **options))


@pytest.mark.parametrize("words,roles", (
    ("pedal steel", ["pedalsteel"]),
    ("steel-string guitar", ["steelgtr"]),
    ("lead pedal-steel guitar and dreadnought", ["pedalsteel", "steelgtr"]),
    ("lap steel guitar, clean guitar and harmonica", ["pedalsteel", "electric", "harmonica"]),
    ("fingerpicked steel string acoustic guitar with steel guitar", ["steelgtr", "pedalsteel"]),
))
def test_steel_is_separate_from_the_acoustic_guitar(words, roles):
    assert E.parse_idea(words)["roles"] == roles


def test_auto_producer_casting_and_sound_menus():
    assert E.parse_idea("pedal steel instrumental")["style"] == "country"
    assert E.parse_idea("trap beat with pedal steel")["style"] == "trap"
    assert "pedalsteel" not in session.INSTRUMENTS
    groups = dict(sounds.catalog_grouped())
    for patch in ["live:pedalsteel", *["synth:"+sid for sid in synth_palette.PATCHES]]:
        assert sounds.available(patch)
        assert sounds.portable_sound(patch, "melody") == patch
        assert [item for group in groups.values() for item in group if item[0] == patch] == [
            (patch, dict(sounds.catalog())[patch])]
    idea = "country song with acoustic guitar, pedal steel guitar solo and fiddle"
    for p in producer.shortlist(idea=idea, seed=1731, length="auto_song"):
        assert [p["sounds"][name] for name in ("melody","chords","counter")] == [
            "live:pedalsteel","live:guitar","live:solo"]
        assert guitar.soloist(p) == "melody" and E.arrange(p)[0]["melody"].solos
        assert p["guitar"]["solo"] == "on"
        assert producer.change_instruments(p, "acoustic")["sounds"]["melody"] == "live:pedalsteel"


@pytest.mark.parametrize("part", ["melody", "counter"])
def test_slides_share_a_midi_wheel_and_expression_pedal(part, monkeypatch, tmp_path):
    p = plan()
    if part == "counter":
        p = plan(idea="country song with fiddle, steel-string guitar and pedal steel")
    assert p["sounds"][part] == "live:pedalsteel"
    score = [(0, 3.93, 64, 91), (4., 3.86, 67, 88), (8., 6., 69, 85)]
    notes, swing, expanded = performance.perform(p, part, score)
    assert not swing and expanded
    assert notes[0][4].start == -2. and notes[0][4].swell > .10
    assert notes[1][4].start == -3. and notes[1][4].mode == "gliss"
    assert all(a[0]+a[1] < b[0] for a,b in pairwise(notes))
    for key in ("bends", "slides"):
        p2 = guitar.change(p, key, False)
        take = performance.perform(p2, part, score)[0]
        assert ("pedal" if key=="bends" else "gliss") not in {row[4].mode for row in take}
    for q in (dict(p, edited_parts=[part]), songcraft.change(p, "studio_depth", False),
              dict(p, humanize=0), dict(p, reference={"bpm": 84})):
        assert performance.perform(q, part, score)[0] == score
    ev, count = E.arrange(p)
    ev[part] = score
    monkeypatch.setattr(E, "arrange", lambda _: (ev, count))
    original = E._track
    messages = {}
    def collect(label, events, program, **kwargs):
        messages[label] = list(events), program
        return original(label, events, program, **kwargs)
    monkeypatch.setattr(E, "_track", collect)
    E.write_midi(p, tmp_path/"slides.mid")
    msgs, program = messages[part]
    channel = 2 if part == "melody" else 3
    assert program == bytes([0xC0+channel, 27])
    cc = [(t,m[2]) for t,_,m in msgs if m[0] == 0xB0+channel and m[1] == 11]
    assert sum(value == 0 for t,value in cc) == len(score)
    assert cc[-1][1] == 127
    bend = [(t, (m[1]+128*m[2]-8192)*12/8191) for t,_,m in msgs if m[0] == 0xE0+channel]
    for t,d,key,v,touch in notes:
        begin = int(t*120)
        assert dict(bend)[begin] == pytest.approx(touch.start, abs=.001)
        assert min(at for at,value in cc if at>=begin and value==127) == pytest.approx(
            begin+touch.swell*p["bpm"]*8, abs=7)
    assert bend[-1][1] == 0


def test_audible_swell_pitch_and_release_at_multiple_rates(monkeypatch):
    for sr in (12000, 44100, 48000):
        x = sounds.audition_sound("live:pedalsteel", sr, root=69)
        assert x.dtype == np.float32 and np.isfinite(x).all()
        assert np.std(x[:sr//48]) < .13*np.std(x[sr//8:sr//3])
        assert abs(x[0]).max() == 0 and abs(x[-1]).max() < .001
        assert .045 < np.std(x) < .4 and abs(x).max() == pytest.approx(.8)
        # A fretted pickup should have reached A4 before the next slide.
        hold = x[round(sr*.23):round(sr*.45)].mean(1)
        bins = abs(np.fft.rfft(hold*np.hanning(len(hold)), n=sr))
        assert 436 <= 400+np.argmax(bins[400:480]) <= 444
    # An older sample bank with only clean electrics still produces sound.
    monkeypatch.setattr(session, "_players", lambda: {"clean": session._zones()["clean"]})
    assert np.std(sounds.audition_sound("live:pedalsteel", 12000)) > .02
    monkeypatch.setattr(session, "installed", lambda: False)
    assert sounds.portable_sound("live:pedalsteel", "melody") == "synth:nylon"
    assert np.std(sounds.audition_sound("live:pedalsteel", 12000)) > .02


def test_new_steel_attacks_retain_the_pick_and_use_the_same_pedal_in_midi():
    p = plan(focused=True, density="balanced")
    assert p["design"]["phrase_dynamics"] == 1
    prior = deepcopy(p)
    prior["design"].pop("phrase_dynamics")
    notes = [(0, 3.93, 64, 85), (4., 3.86, 67, 81), (8., 6., 69, 78)]
    current = performance.perform(p, "melody", notes)[0]
    old = performance.perform(prior, "melody", notes)[0]
    assert [r[:4] for r in current] == [r[:4] for r in old]
    touch, slide = current[0][-1], current[1][-1]
    assert 0 < touch.contact < 1 and not touch.soft
    assert slide.mode == "gliss" and slide.contact == 0
    assert all(not r[-1].contact for r in old)
    age = np.arange(0, 40, 8)/1000.
    pedal = pedal_steel._volume(age, touch.swell, touch.contact)
    assert pedal[0] == 0 and pedal[1] > .20
    assert pedal[2] > pedal_steel._swell(age[2], touch.swell)
    msgs = []
    pedal_steel.midi_swell(msgs, 1, 0, 800, touch, 1000)
    assert [msg[2][-1] for msg in msgs[:5]] == list(np.rint(pedal*127))
    assert msgs[-1][2][-1] == 127


def test_chords_ring_independently_and_saved_take_recalls_the_same_performance(tmp_path):
    sr = 12000
    chord = [(0., m, 83, .75, None) for m in (62, 66, 69)]
    y = session.play("pedalsteel", chord, sr, sr)
    np.testing.assert_allclose(y, sum(session.play("pedalsteel", [e], sr, sr) for e in chord), atol=2.e-6)
    p = plan(length="loop")
    stored = deepcopy(p)
    E.save_plan_json(p, tmp_path/"home.sibbeat.json")
    def play(q):
        return E.render_raw(q, sr, parts=["melody"])[0]["melody"]
    first = play(p)
    assert np.std(first) > .02 and np.isfinite(first).all() and p == stored
    np.testing.assert_array_equal(first, play(E.load_plan_json(tmp_path/"home.sibbeat.json")))
    assert np.std(first-play(songcraft.change(p, "studio_depth", False))) > .025
