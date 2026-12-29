"""Device-free scheduling checks. No sleeps or machine speed assumptions."""
import threading

import numpy as np
import pytest

from sib_studio.gui.audio_engine import AudioEngine, _PreparedBlock


def _one_pass(runner):
    """Observe the producer at its next block boundary, without a racing clock."""
    stop = threading.Event()
    observed = []

    def produce(queue):
        observed.append((queue.produced, queue.recovering, dict(queue.inputs)))
        stop.set()

    runner._produce = produce
    runner._run(stop)
    return observed[0]


def test_low_water_expands_reserve_before_an_underrun():
    r = AudioEngine().runner
    q = r._queue
    q.consumed = 512
    q.produced = q.consumed + r.lead // 4
    _one_pass(r)
    assert r.misses == 0 and r.LEAD_S < r.lead_s <= r.MAX_LEAD_S


@pytest.mark.parametrize("lag", [1, 128, 512, 1024])
def test_short_slip_runs_through_reverb_without_wiping_state(lag):
    r = AudioEngine().runner
    q = r._queue
    q.produced = 512
    q.consumed = q.produced + lag
    previous = {"lead": (object(), 512, 0)}
    q.inputs = dict(previous)
    assert _one_pass(r) == (512, False, previous)


def test_long_stall_resumes_on_a_device_boundary_and_restarts_the_rack():
    e = AudioEngine()
    e.blocksize = 128
    r = e.runner
    q = r._queue
    q.produced = 512
    q.consumed = 16 * 512
    q.inputs["lead"] = (object(), 512, 0)
    pos, recovering, inputs = _one_pass(r)
    assert recovering and not inputs
    assert (pos - q.consumed) % e.blocksize == 0
    assert q.consumed + 3*r.block <= pos < q.consumed + r.lead


def test_wakeups_coalesce_and_follow_transport_boundaries():
    r = AudioEngine().runner
    q = r._queue
    q.produced = r.lead + 256
    r._consumed(q, 128)
    assert r._wake.empty()
    for end in range(256, 1281, 128):
        r._consumed(q, end)
    assert q.consumed == 1280
    assert r._wake.qsize() == 1
    r._wake.get_nowait()
    r.reposition(6500, None)
    assert r._queue is not q and r._queue.position == 6500
    assert r._queue.consumed == 0 and r._wake.qsize() == 1


def test_partial_reads_and_cross_block_reads_never_repeat_a_frame():
    r = AudioEngine().runner
    q, routes = r._queue, ()
    song = np.arange(r.block * 6, dtype=np.float32).reshape(-1, 2)
    for i in range(0, len(song), r.block):
        q.fifo.append(_PreparedBlock(i, routes, song[i:i+r.block], {}))
        q.produced += r.block
    for frames in (128, 256, 257, 512, 383):
        start = q.consumed
        buf = np.zeros((frames, 2), np.float32)
        assert r.take(buf, routes) == (True, None)
        np.testing.assert_array_equal(buf, song[start:start+frames])
        assert q.consumed == start + frames
    assert q.consumed == q.produced and r.misses == 0
    assert r.take(buf, routes) == (False, None)
    assert q.consumed == len(song) + len(buf) and r.misses == 1
