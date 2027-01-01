"""Keep the automatic detail lift off noise, peaks and vocal/manual jobs."""
import numpy as np
import pytest

from sib_studio.core.beatgen import finisher as F, session_finish as S, voices


def _plan(**changes):
    p = dict(style="trap", length="auto_song",
             design=dict(mix_pass=1, session_mix=1, studio_finisher=1, print_dynamics=1),
             director=dict(version=1, mode="auto", band=True))
    return dict(p, **changes)


def _music(sr, *, bright=False):
    t = np.arange(4*sr)/sr
    x = .15*np.sin(2*np.pi*420*t)
    for hz, amp in ((3000, .011), (5900, .007), (8600, .004)):
        x += (.08 if bright else amp)*np.sin(2*np.pi*hz*t)
    return np.stack((x, x), axis=1).astype(np.float32)


def _process(x, sr, p=None):
    p = _plan() if p is None else p
    return S.upper_detail(x, sr, S.targets(p, F.resolve_profile(p)), p)


def _tone(x, sr, hz):
    s = x[sr:2*sr, 0]
    return abs(s @ np.exp(2j*np.pi*hz*np.arange(len(s))/sr))


@pytest.mark.parametrize("sr", (22050, 24000, 44100, 48000))
def test_upper_harmonics_stereo_phase_and_boundaries(sr):
    raw = _music(sr)
    y = raw.copy()
    hz, gain = _process(y, sr)
    assert 1800 <= hz < .45*sr and .5 < gain <= 5.
    assert np.array_equal(y[:, 0], y[:, 1])
    assert np.isfinite(y).all() and y.dtype == np.float32
    assert _tone(y, sr, 5900) > 1.2*_tone(raw, sr, 5900)
    assert .99 < _tone(y, sr, 420)/_tone(raw, sr, 420) < 1.01
    j = 65536
    np.testing.assert_allclose(y[j-240:j+100], y[j-sr-240:j-sr+100], atol=3.e-6)
    side = raw.copy()
    side[:, 1] *= -1
    _process(side, sr)
    np.testing.assert_array_equal(y[:, 0], side[:, 0])
    np.testing.assert_array_equal(y[:, 0], -side[:, 1])


def test_reject_hiss_only_missing_and_already_bright_bands():
    sr = 24000
    t = np.arange(4*sr)/sr
    bed = np.repeat((.15*np.sin(2*np.pi*420*t))[:, None], 2, axis=1).astype(np.float32)
    noise = np.random.default_rng(77).normal(0., .004, bed.shape).astype(np.float32)
    for raw in (_music(sr, bright=True), bed, bed+noise, noise, bed*0., _music(sr)[:sr]):
        y = raw.copy()
        assert _process(y, sr) is None
        np.testing.assert_array_equal(y, raw)


def test_single_click_loud_attacks_and_stops():
    sr = 24000
    raw = _music(sr)
    raw[:sr//2] = 0.
    raw[-sr//2:] = 0.
    raw[sr, 0] += .85
    rng = np.random.default_rng(7)
    hit = slice(2*sr, 2*sr+int(.028*sr))
    raw[hit] += rng.normal(0., .18, raw[hit].shape)
    y = raw.copy()
    assert _process(y, sr)
    assert not y[:sr//2].any() and not y[-sr//2:].any()
    assert abs(y[sr, 0]-raw[sr, 0]) < .009
    assert np.linalg.norm(y[hit]-raw[hit]) < .018*np.linalg.norm(raw[hit])
    assert not np.array_equal(y[3*sr:3*sr+1000], raw[3*sr:3*sr+1000])


def test_director_guards_and_invalid_guide():
    sr = 24000
    raw = _music(sr)
    for change in (dict(director=None), dict(director=dict(version=1, mode="classic", band=True)),
                   dict(director=dict(version=1, mode="auto")), dict(treatment=dict(enabled=False)),
                   dict(kit_source=dict(kit_id="local")), dict(embedded_kit=dict(kit_id="user")),
                   dict(lofi=True), dict(vocal_hook=True), dict(idea="dark trap"),
                   dict(idea="less treble"), dict(idea="dusty lo-fi drums")):
        y = raw.copy()
        assert _process(y, sr, _plan(**change)) is None
        assert np.array_equal(y, raw)
    default = raw.copy()
    assert _process(default, sr)
    for malformed in ([1, 2], "bad", [float("nan")]*6, [True]*6, [-10]*6):
        p = _plan()
        p["director"]["balance"] = malformed
        y = raw.copy()
        _process(y, sr, p)
        np.testing.assert_array_equal(y, default)


def test_only_automatic_nonvocal_finisher_uses_the_pass(monkeypatch):
    sr = 24000
    raw = _music(sr)
    saved = raw.copy()
    seen = []
    real = S.upper_detail
    def record(*args):
        seen.append(1)
        return real(*args)
    monkeypatch.setattr(S, "upper_detail", record)
    y, report = F.finish_master(raw, sr, _plan(), return_report=True)
    assert seen and np.isfinite(y).all() and report.after.true_peak_db <= -1.38
    assert any(name == "Upper detail up to" for name, _, _ in report.eq_moves)
    seen.clear()
    older = dict(_plan()["design"], session_mix=0)
    for plan, args in ((_plan(), dict(spectral_balance=False)), (_plan(), dict(profile_override="vocal_ready")),
                       (_plan(finisher=dict(profile="modern_punch")), {}), (_plan(finisher=dict(unmask=False)), {}),
                       (_plan(vocal_fit=True), {}), (_plan(sounds=dict(melody=next(iter(voices.VOCAL_SOUNDS)))), {}),
                       (_plan(design=older), {}), (_plan(length="loop"), {})):
        F.finish_master(raw, sr, plan, **args)
        assert not seen
    np.testing.assert_array_equal(raw, saved)
