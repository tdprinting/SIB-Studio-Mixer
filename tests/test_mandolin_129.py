"""Country mandolin: written attacks, rests, playable grips and the shared clock."""
from copy import deepcopy
from dataclasses import replace
from itertools import groupby, pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import arrangement, drums, engine as E, guitar, mandolin, session


def plan(part, seed=7, bpm=100, swing=0.):
    return dict(style="country", sounds={part: "live:mando"}, playing=dict(country="train", comp=True),
                seed=seed, bpm=bpm, swing=swing, rhythm=dict(groove_version=2), humanize=0.)


def chart(size, **changes):
    return [(replace(arrangement.Bar("Hook", 0, i, size, False, False, 1., 16, root_pc=0), **changes),
             {0, 4, 7}, {"chords", "bass", "drums", "counter", "melody"}) for i in range(size)]


@pytest.mark.parametrize("part", ["melody", "counter"])
@pytest.mark.parametrize("seed,keys", [(7, [79, 79]), (8, [79]*4), (10, [79, 76, 79])])
def test_quiet_upstroke_tremolo_and_grace_inside_the_held_note(part, seed, keys):
    p = plan(part, seed)
    original = {"melody": [], "counter": []}
    original[part] = [(2, 7.5, 79, 91), (10, 1.8, 76, 74)]
    score = deepcopy(original)
    mandolin.arrange(p, score, chart(1))
    notes = score[part][:-1]
    assert score[part][-1] == original[part][-1] and notes[0][0] == 2
    assert [m for t, d, m, v in notes] == keys
    assert len(set(v for t, d, m, v in notes)) == len(notes)
    assert notes[0][-1] == 91 and all(0 < v < 91 for t, d, m, v in notes[1:])
    assert all(t+d < u for (t, d, *_), (u, *_) in pairwise(notes))
    assert sum(notes[-1][:2]) <= 9.5
    mandolin.arrange(p, original, chart(1))
    assert score == original


@pytest.mark.parametrize("bpm,division", [(40, 16), (88, 8), (127, 16), (220, 8)])
def test_swung_fast_and_slow_passages_leave_room_for_the_next_pick(bpm, division):
    p = dict(plan("melody", bpm=bpm, swing=.45), design=dict(swing_division=division))
    sw = drums.swing_for(p)
    line = [(16*i+1, 10., 72, 90) for i in range(12)]
    score = dict(melody=line, counter=[])
    mandolin.arrange(p, score, chart(12))
    assert 12 < len(line) <= 12+6*3
    decorated = []
    for i, rows in groupby(line, key=lambda n: int(n[0]//16)):
        played = [(drums.apply_swing(t, sw), d) for t, d, *_ in rows]
        assert played[0][0] == drums.apply_swing(16*i+1, sw)
        if len(played) > 1:
            decorated.append(i)
            assert len(played) <= 4
            for (t, d), (u, _) in pairwise(played):
                assert 0 < d < u-t and .072 <= (u-t)*15/bpm <= .18
            assert sum(played[-1]) <= played[0][0]+10.00001
    assert all(j-i >= 2 for i, j in pairwise(decorated))


def test_tied_vowel_instrumental_break_solos_and_outro_keep_their_space():
    p = plan("melody")
    lead, voice = guitar.Notes(), guitar.Notes()
    lead.extend([(16, 7., 79, 94), (48, 6., 72, 80), (64, 9., 72, 82),
                 (96, 8., 79, 88), (112, 4.5, 72, 80)])
    voice.append((11, 10., 67, 85))
    lead.solos.add(3)
    voice.solos.add(4)
    form = chart(8)
    form[6] = chart(1, cut=6.)[0]
    form[7] = chart(1, role="Outro")[0]
    original = list(lead)
    mandolin.arrange(p, dict(melody=lead, counter=voice), form)
    assert lead[:3] == original[:3] and lead[-1] == original[-1]
    assert lead.solos == {3} and voice.solos == {4}
    assert voice == [(11, 10., 67, 85)]
    assert {int(n[0]//16) for n in lead} == {1, 3, 4, 6, 7}
    assert len(lead) > len(original)
    assert sum(lead[-2][:2]) + .24*p["bpm"]/15 <= 102


def test_only_generated_mandolin_moves_register_and_explicit_rhythm_wins():
    form = chart(1)
    for part in ("melody", "counter", "chords"):
        p = plan(part)
        before = dict(melody=[], counter=[], chords=[])
        before[part] = [(0, 1., 48, 75), (3, .9, 100, 78)]
        for change in (dict(edited_parts=[part]), dict(sounds={part: "live:banjo"}),
                       dict(style="rnb"), dict(density="original"), dict(reference={"bpm": 98}),
                       dict(sketch={"follow": True}), dict(instrument_clip={"enabled": True})):
            score = deepcopy(before)
            mandolin.arrange(dict(p, **change), score, form)
            assert score == before
        score = deepcopy(before)
        if part == "chords":
            p["playing"]["comp"] = False
        mandolin.arrange(p, score, form)
        if part == "chords":
            assert score == before
        else:
            assert [m % 12 for t, d, m, v in score[part]] == [0, 4]
            assert all(55 <= m <= 88 for _, _, m, _ in score[part])


def test_backbeats_follow_chart_guides_and_use_a_releasable_hand_shape():
    p = plan("chords", seed=2)
    form = chart(12, role="Verse")
    for root, (bar, _, parts) in enumerate(form):
        pcs = [(root+k) % 12 for k in (0, 4, 7, 10)]
        form[root] = (replace(bar, root_pc=root, guides=(pcs[1], pcs[3])), set(pcs), parts)
    backing = [(i*16, 15.5, 48, 83) for i in range(12)]
    mandolin.arrange(p, {"chords": backing}, form)
    grips = {t: list(rows) for t, rows in groupby(backing, key=lambda n: n[0])}
    assert list(grips) == list(range(4, 12*16, 8))
    for t, rows in grips.items():
        bar, chord, _ = form[int(t//16)]
        keys = [m for _, _, m, _ in rows]
        assert len(set(keys)) == len(keys) == 3
        assert set(bar.guides) <= {m % 12 for m in keys} <= chord
        assert all(.04 < d*15/p["bpm"] < .08 for _, d, *_ in rows)
        shapes = [[m-s for m, s in zip(keys, courses)] for courses in ((55, 62, 69), (62, 69, 76))]
        assert any(1 <= min(f) <= max(f) <= 10 and max(f)-min(f) <= 4 for f in shapes)


def test_short_chops_cannot_fill_a_missing_backbeat_or_repeat_the_ending():
    p = dict(plan("chords", seed=2, swing=.33), design=dict(swing_division=8), humanize=.65)
    form = chart(5)
    form[3] = chart(1, cut=5)[0]
    form[4] = chart(1, role="Outro")[0]
    notes = [(0, 15., 43, 91), (16, 6., 48, 78), (48, 5., 52, 80), (64, 10., 55, 81)]
    mandolin.arrange(p, dict(chords=notes), form)
    sw = drums.swing_for(p)
    groups = {k: list(g) for k, g in groupby(notes, key=lambda n: round(n[0]))}
    assert list(groups) == [4, 6, 12, 20, 48, 64]
    assert len(groups[6]) == len(groups[48]) == 1 and len(groups[64]) == 3
    assert drums.apply_swing(groups[6][0][0], sw) > 6.6
    assert all(drums.apply_swing(t, sw)+d+.24*p["bpm"]/15 <= 16*(t//16)+form[int(t//16)][0].cut
               for t, d, *_ in notes)
    assert len({round(t+d, 6) for t, d, *_ in groups[4]}) == 1


def test_score_survives_piano_roll_midi_and_one_bar_sample_preview(tmp_path, monkeypatch):
    p = E.make_plan("country shuffle", style="country", seed=8, bpm=120, length="loop",
                    sounds={"melody": "live:mando"}, humanize=.6)
    score = {k: [] for k in E.PARTS}
    score["melody"] = [(2., 8., 79, 87), (12., 1.9, 76, 77)]
    mandolin.arrange(p, score, chart(4))
    line = score["melody"]
    assert len(line) > 2
    monkeypatch.setattr(E, "arrange", lambda plan, **kw: (score, 4))
    assert E.pattern_for_editing(p)["melody"] == line
    midi, events = [], []
    write, play = E._track, session.play

    def capture(name, messages, *args, **kw):
        if name == "melody":
            midi.extend(messages)
        return write(name, messages, *args, **kw)

    def preview(name, notes, *args, **kw):
        assert name == "mando"
        events.extend(notes)
        return play(name, notes, *args, **kw)

    monkeypatch.setattr(E, "_track", capture)
    monkeypatch.setattr(session, "play", preview)
    E.write_midi(p, tmp_path/"picks.mid")
    audio, _ = E.render_raw(p, sr=24000, parts=("melody",), region=(0, ("Loop", 1, 1., {"melody"})))
    assert np.isfinite(audio["melody"]).all() and np.std(audio["melody"]) > .005
    assert len(events) == len(line)
    ticks = 120*p["bpm"]/15
    assert [(t, msg[1], msg[2]) for t, _, msg in midi if msg[0] == 0x92] == [
        (int(t*ticks), m, v) for t, m, v, d, _ in events]
    assert [t for t, _, msg in midi if msg[0] == 0x82] == [
        int(t*ticks)+int(d*ticks)-5 for t, _, _, d, _ in events]
    assert all(t+d < u for (t, _, _, d, _), (u, *_) in pairwise(events))
