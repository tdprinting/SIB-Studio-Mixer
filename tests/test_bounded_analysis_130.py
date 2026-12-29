"""A mobile reference may need many more windows than fit in a 32-bit view."""
import numpy as np
import pytest
from scipy import signal

from sib_studio.core import analysis


@pytest.mark.parametrize("n,hop,length", [(2048, 512, 240113), (4096, 1024, 196608), (1024, 256, 288701)])
def test_mobile_tiling_matches_scipy_spectrum_and_song_clock(n, hop, length):
    sr = 24000
    y = np.random.default_rng(517).normal(0, .24, length).astype(np.float32)
    assert y.nbytes*n > 1 << 30
    f, t, z = signal.stft(y, fs=sr, nperseg=n, noverlap=n-hop)
    f2, t2, z2 = analysis.beat_stft(y, sr, n, n-hop)
    np.testing.assert_array_equal(f2, f)
    np.testing.assert_allclose(t2, t, atol=1.e-12)
    np.testing.assert_allclose(z2, z, rtol=1.e-6, atol=1.e-8)
    f, p = signal.welch(y, fs=sr, nperseg=n)
    f2, db = analysis.average_spectrum(y, sr, n)
    np.testing.assert_array_equal(f2, f)
    np.testing.assert_allclose(db, 10*np.log10(p), atol=.00002)
    tiles = list(analysis._windows(y, n, hop))
    assert len(tiles) >= 2
    assert all((len(tile)-n+1)*n*tile.itemsize <= (1 << 30) for _, _, tile in tiles)
    assert sum(size for _,size,_ in tiles) == 1+(length-n)//hop
