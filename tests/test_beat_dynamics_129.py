"""Long Beat Maker prints must keep the same meter, envelope and peak ceiling."""
import numpy as np
import pytest
from scipy import signal

from sib_studio.core import analysis, dsp, render_dsp


def take(frames, channels):
    rng = np.random.default_rng(3518)
    audio = rng.standard_normal((frames, channels), dtype=np.float32) * .116
    # Put both the attack and the release across buffer boundaries.
    for frame in (0, 131072, 262144, 524288, frames-1):
        if frame < frames:
            audio[max(0, frame-4096):frame] *= .001
            audio[frame, -1] = -1.69
            audio[frame+3:frame+24, 0] = .944
    audio.setflags(write=False)
    return audio


@pytest.mark.parametrize("sr,frames,channels", [
    (44100, 104, 1), (24000, 262144, 2), (48000, 530117, 1),
    (22050, 547910, 2), (11025, 571233, 2), (44100, 874379, 2),
])
def test_meter_keeps_weight_and_gates_across_chunks(sr, frames, channels):
    x = take(frames, channels)
    window = int(.4*sr)
    padded = np.pad(x, ((0, max(0, window+1-frames)), (0, 0)))
    y = signal.sosfilt(analysis._k_weight_sos(sr), padded, axis=0)
    sums = np.cumsum(np.vstack((np.zeros((1, channels)), y*y)), axis=0)
    pos = np.arange(0, len(y)-window+1, int(.1*sr))
    energy = ((sums[pos+window]-sums[pos])/window).sum(1)
    absolute = energy[-.691+10*np.log10(np.maximum(energy, 1.e-12)) > -70.]
    expected = -.691+10*np.log10(absolute[absolute > .1*absolute.mean()].mean())
    assert analysis.integrated_lufs(x, sr) == pytest.approx(expected, abs=1.e-12)
    assert analysis.integrated_lufs(np.zeros_like(x), sr) == -70.


@pytest.mark.parametrize("channels,frames", [(1, 262145), (2, 524288), (2, 534613)])
@pytest.mark.parametrize("mode,mix,sidechain", [("peak", 1., False), ("rms", .77, True)])
def test_print_compressor_returns_the_same_audio_and_gain_reduction(channels, frames, mode, mix, sidechain):
    x = take(frames, channels)
    key = x[::-1, :1] if sidechain else None
    options = dict(threshold_db=-16., ratio=2.4, knee_db=4., attack_ms=22., release_ms=174.,
                   mix=mix, detector=mode, auto_makeup=True, sidechain=key, return_gr=True)
    direct = dsp.compressor(x, 44100, **options)
    with render_dsp.rendering():
        printout = dsp.compressor(x, 44100, **options)
    for saved, reference in zip(printout, direct):
        np.testing.assert_array_equal(saved, reference)


@pytest.mark.parametrize("sr,channels,frames,lookahead,drive", [
    (44100, 1, 262145, 3., 4.521), (48000, 2, 524288, 4.75, -2.),
    (22050, 2, 555333, .0, .0), (96000, 2, 551055, 11., 7.25),
])
def test_print_limiter_anticipates_adjacent_peaks_and_releases_continuously(sr, channels, frames,
                                                                          lookahead, drive):
    x = take(frames, channels)
    options = dict(ceiling_db=-1.4, lookahead_ms=lookahead, input_gain_db=drive)
    direct = dsp.limiter(x, sr, **options)
    with render_dsp.rendering():
        printout = dsp.limiter(x, sr, **options)
    np.testing.assert_array_equal(printout, direct)
    assert np.max(abs(printout)) <= np.float32(dsp.db_to_lin(-1.4))


@pytest.mark.parametrize("channels", [1,2])
def test_portable_filters_and_parallel_returns_match_whole_track_processing(monkeypatch, channels):
    monkeypatch.setattr(render_dsp, "library", lambda: None)
    x = take(dsp._PRINT_FRAMES*2+37, channels)[::-1]
    sr = 24000
    for op in (lambda: dsp.highpass(x,sr,260,order=4),
               lambda: dsp.transient_shaper(x,sr,attack_db=1.8,sustain_db=-.7),
               lambda: dsp.soft_clipper(x,sr,drive_db=4.1,mix=.65),
               lambda: dsp.saturation(x,sr,drive_db=3.4,mode="tube",output_db=-1.),
               lambda: dsp.stereo_width(x,1.4),
               lambda: dsp.delay(x,sr,bpm=136,division="1/8D",mix=.07),
               lambda: dsp.reverb(x,sr,mix=.21,partitioned=True,wet_only=True)):
        expected = op()
        with render_dsp.rendering():
            actual = op()
        np.testing.assert_array_equal(actual,expected)
        assert actual.dtype == np.float32
