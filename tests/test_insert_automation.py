import numpy as np

from sib_studio.core import realtime as rt, transport
from sib_studio.core.automation import InsertEnvelope
from sib_studio.core.effects import new_instance, process_chain
from sib_studio.core.fx_audition import render_preview
from sib_studio.core.project import Project, UndoStack
from sib_studio.gui.audio_engine import AudioEngine


def test_bypass_switches_are_click_smoothed_and_independent_of_chunk_size():
    envelope = InsertEnvelope.compile({"bypass": [(0, 0), (20, 1), (23, 0), (50, 1)]}, 1000)
    expected = np.ones(70, np.float32)
    expected[20:28] = [1, 2 / 3, 1 / 3, 0, 1 / 5, 2 / 5, 3 / 5, 4 / 5]
    expected[50:55] = [1, 4 / 5, 3 / 5, 2 / 5, 1 / 5]
    expected[55:] = 0
    chunks = [np.broadcast_to(envelope.gain(start, 7), (7, 1))[:, 0] for start in range(0, 70, 7)]
    np.testing.assert_allclose(np.concatenate(chunks), expected)
    np.testing.assert_allclose(envelope.gain(0, 70)[:, 0], expected)


def test_prepared_prefix_partial_mix_stems_and_saved_points_use_song_position(tmp_path):
    p = Project("Automated Song", sr=8000, folder=str(tmp_path))
    t = p.add_track("Lead")
    t.volume_db = t.pan = 0
    a = np.full((1600, 2), 0.1, np.float32)
    off = 400
    p.add_clip_from_array(t, a, off)
    slot = new_instance("gain", gain_db=6.0)
    slot["automation"] = {"wet": [(0, 0), (off, 0), (off + 640, 1)]}
    t.fx = [slot, new_instance("noise_reduction", reduction_db=0)]
    base = p.live_input(t)
    assert base[2] == 2
    assert base[1][500, 0] > base[1][0, 0]
    undo = UndoStack(p)
    undo.push("Edit insert automation")
    slot["automation"] = {"wet": [(0, 0), (off + 500, 0), (off + 1200, 1)]}
    assert p.live_input(t, compute=False) is None
    assert p.live_input(t)[1][500, 0] < base[1][500, 0]
    [(_name, wet)] = list(p.stems(start=off + 500, end=off + 750))
    before_master = p.mixdown(off + 500, off + 750, master=False)
    np.testing.assert_allclose(wet, before_master, atol=1e-6)

    master = new_instance("gain", gain_db=6.0)
    master["automation"] = {"bypass": [(0, 1), (off + 550, 0)]}
    p.master_fx = [master]
    rendered = p.mixdown(off + 500, off + 750)
    np.testing.assert_allclose(rendered[:50], before_master[:50])
    assert rendered[-1, 0] > before_master[-1, 0] * 1.9
    reopened = Project.open(p.save())
    assert reopened.track(t.id).fx[0]["automation"] == slot["automation"]
    np.testing.assert_allclose(rendered, reopened.mixdown(off + 500, off + 750))
    undo.do_undo()
    np.testing.assert_allclose(p.live_input(p.track(t.id))[1], base[1])


class _DelayedGain(rt.Proc):
    latency = 9

    def init_state(self):
        self.delay = rt.DelayLine(self.latency)

    def clear(self):
        self.delay.reset()

    def run(self, x):
        return self.delay(x) * np.float32(rt.dsp.db_to_lin(self.p["gain_db"]))


def test_worker_aligns_automated_stacked_lookahead_in_short_loop(monkeypatch):
    monkeypatch.setitem(rt.LIVE, "gain", _DelayedGain)
    sr = 8000
    begin, end = 713, 970
    x = np.random.default_rng(7).uniform(-0.13, 0.13, size=(2048, 2)).astype(np.float32)
    slow, quick = new_instance("gain", gain_db=6.0), new_instance("gain", gain_db=-4.0)
    slow["automation"] = {"wet": [(begin, 0.0), (end, 1.0)]}
    quick["automation"] = {"bypass": [(begin, 1), (end - 97, 0)]}
    chain = [slow, quick]
    engine = AudioEngine()
    engine.configure(sr=sr, blocksize=128)
    engine.runner.block = 512
    rack = rt.LiveRack(sr, chain)
    engine.set_tracks([dict(id="voice", off=0, data=x, rack=rack, volume_db=0, pan=0, audible=True)])
    loop = begin, end
    seek = end - 4  # downstream look-ahead reaches across the wrap before the output does
    engine.runner.reposition(seek, loop)
    q = engine.runner._queue
    for block in range(3):
        engine.runner._produce(q)
        pos = transport.advance(seek, block * engine.runner.block, loop)
        spans = transport.block(pos, engine.runner.block, loop).spans
        expected = np.concatenate([process_chain(x[a:a + n], sr, chain, start=a) for a, n, _ in spans])
        np.testing.assert_allclose(q.fifo[-1].wet["voice"], expected, atol=2e-7)
    assert engine.runner.effect_errors == 0


def test_shared_send_render_and_audition_follow_insert_wet_curve(tmp_path):
    p = Project("Send insert", sr=8000, folder=str(tmp_path))
    t = p.add_track("Hook")
    t.fx = []
    t.sends["delay"] = 0.0
    p.add_clip_from_array(t, np.full((p.sr, 2), 0.12, np.float32), p.sr)
    slot = new_instance("gain", gain_db=6.0)
    slot["automation"] = {"wet": [(p.sr, 0.0), (p.sr * 2, 1.0)]}
    p.sends["delay"]["fx"] = [slot]
    dry = p.render_send_input("delay")
    _, wet = p.render_send("delay")
    np.testing.assert_allclose(wet[p.sr], dry[p.sr])
    assert np.all(wet[p.sr * 2 - 1] > dry[p.sr * 2 - 1] * 1.9)
    before, after = render_preview(p, "send:delay", None, [slot], 0, (p.sr, p.sr * 2)).buffers
    assert after[-128, 0] / before[-128, 0] > after[128, 0] / before[128, 0] * 1.6
