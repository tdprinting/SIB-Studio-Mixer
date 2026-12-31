"""A named answer player can share the melody without taking away a sung part."""
from itertools import pairwise

import numpy as np
import pytest

from sib_studio.core.beatgen import compare, engine as E, performance, session, songcraft, voices


IDEA = "country song with a singer, fiddle, acoustic guitar and pedal steel"


@pytest.mark.parametrize("idea,guest", [
    (IDEA, "live:pedalsteel"),
    ("country ballad with pedal steel, acoustic guitar, harmonica and sung verses", "live:harmonica"),
    ("late-night rap with glass, keys, flute and a singer", "live:flute"),
    ("psychedelic trap with flute, Drift Pad, Tape Keys and vocal chops", "synth:tapekeys"),
])
def test_three_requested_players_and_singer_keep_all_written_notes(idea, guest, tmp_path):
    p = E.make_plan(idea, seed=6093, swing=.45)
    assert voices.active(p) and songcraft.active(p, "trade_leads")
    assert p["vocal_hook"]["sound"] == guest
    score = E.arrange(p)[0]["melody"]
    (a, first, one, *_), (b, second, two, *_) = performance.players(p, "melody", score)
    assert a["sounds"]["melody"] != b["sounds"]["melody"] == guest
    assert one and two and sorted(first+second) == sorted(score)
    assert not ({int(t//16) for t,*_ in second} & set(getattr(score, "solos", ())))
    assert not ({int(t//16) for t,*_ in second} & {int(t//16) for t,*_ in first})
    notes, swing, _ = performance.perform(p, "melody", score)
    assert swing == 0. and len(notes) == len(score)
    assert all(n[0]+n[1] <= m[0]+1.e-6 for n,m in pairwise(notes))
    quiet = songcraft.change(p, "trade_leads", False)
    assert E.arrange(p) == E.arrange(quiet)
    assert E.performance_changes(p, quiet) == {"melody"}
    path = tmp_path/"trades.sibbeat.json"
    E.save_plan_json(p, path)
    assert performance.perform(E.load_plan_json(path), "melody", score)[0] == notes
    assert songcraft.active(E.reroll(p, "bass"), "trade_leads")
    assert voices.change(p, "off")["sounds"]["counter"] == guest
    for lock in (dict(edited_parts=["melody"]), dict(edited_parts=["counter"]),
                 dict(instrument_clip={"enabled": True}), dict(sketch={"follow":True})):
        assert not songcraft.active(dict(p, **lock), "trade_leads")


def test_voice_cannot_displace_a_pinned_counter_or_change_an_existing_take():
    p = E.make_plan(IDEA, seed=6093, sounds={"counter": "live:banjo"})
    assert not voices.active(p) and p["sounds"]["counter"] == "live:banjo"
    original = E.make_plan("country song with vocals and fiddle", seed=6093)
    assert not songcraft.active(original, "trade_leads")
    assert len(performance.players(original, "melody", original["melody"])) == 1


def test_midi_guest_gets_its_own_channel_bends_and_swell(monkeypatch, tmp_path):
    p = E.make_plan(IDEA, seed=6093)
    written = {}
    original = E._track
    def capture(name, msgs, program, **kwargs):
        written[name] = (msgs, program)
        return original(name, msgs, program, **kwargs)
    monkeypatch.setattr(E, "_track", capture)
    E.write_midi(p, tmp_path/"trades.mid")
    extra, program = written["melody response"]
    assert program == bytes((0xc4, session.PATCHES["pedalsteel"][1]))
    assert any(m[0] == 0xe4 for _, _, m in extra)
    assert any(m[:2] == bytes((0xb4, 11)) for _, _, m in extra)
    # The fiddle now has its own bow pressure, isolated from steel swells.
    lead = written["melody"][0]
    pressure = [m[2] for _, _, m in lead if m[:2] == bytes((0xb2, 11))]
    assert min(pressure) < 127 and pressure[-1] == 127
    assert not any(m[:2] == bytes((0xb4, 11)) for _, _, m in lead)
    assert not any(m[:2] == bytes((0xb2, 11)) for _, _, m in extra)
    count = sum(m[0] in (0x92, 0x94) for row,_ in written.values() for _,_,m in row)
    assert count == len(E.arrange(p)[0]["melody"])
    p["design"].pop("country_touch")
    E.write_midi(p, tmp_path/"legacy-trades.mid")
    assert not any(m[:2] == bytes((0xb2, 11)) for _, _, m in written["melody"][0])
    assert written["melody response"] == (extra, program)


@pytest.mark.parametrize("seed,anticipated", [(6093,False), (6094,True)])
def test_preview_renders_each_musician_at_the_written_offsets(monkeypatch, seed, anticipated):
    # With per-bar expression the first bow lands just after the bar in
    # 6093 and anticipates the downbeat in 6094. Exercise both clocks.
    p = E.make_plan(IDEA, seed=seed)
    start, section = compare.passages(p)["Hook"]
    heard, origins = {}, {}
    original = E.S.render_notes
    def capture(sid, notes, *args, **kwargs):
        heard[sid] = list(notes)
        origins[sid] = kwargs.get("offset")
        return original(sid, notes, *args, **kwargs)
    monkeypatch.setattr(E.S, "render_notes", capture)
    raw, _ = E.render_raw(p, 16000, parts=["melody"], region=(start, section))
    for player, score, played, *_ in performance.players(p, "melody", E.arrange(p)[0]["melody"]):
        sid = player["sounds"]["melody"]
        # An anticipated downbeat is already in progress at frame zero. The
        # sampler needs the negative offset to skip into the attack correctly.
        assert origins[sid] == start
        assert heard[sid] == [(t-start, *rest) for n, (t, *rest) in zip(score,played)
                              if start <= n[0] < start+64]
        assert heard[sid]
    assert any(notes[0][0] < 0 for notes in heard.values()) == anticipated
    assert np.isfinite(raw["melody"]).all() and np.std(raw["melody"]) > .001
