"""Offline guide, section dynamics and print safety on new automatic mixes."""
import numpy as np
import pytest

from sib_studio.core import analysis
from sib_studio.core.beatgen import finisher as F, session_finish as G


def _plan(**values):
    return dict(style="trap", design=dict(studio_finisher=1, mix_pass=1, session_mix=1, print_dynamics=1),
                **values)


def _tone(sr, seconds):
    t = np.arange(sr*seconds)/sr
    return sum(a*np.sin(2*np.pi*hz*t) for hz, a in
               [(62, .12), (130, .045), (515, .17), (3000, .018), (5550, .015)]).astype(np.float32)


def test_reference_tone_matches_studio_and_span_ignores_overall_level():
    sr = 22050
    x = _tone(sr, 14)
    x[:sr*6] *= .5
    expected = F._band_profile(x, sr, spread=True)
    target = G.reference(x, sr)
    assert target[:5] == pytest.approx(tuple(expected.values()), abs=.006)
    assert target[-1] == pytest.approx(6.02, abs=.01)
    quieter = G.reference(x[:, None]*.5, sr)
    assert quieter[-1] == target[-1]
    assert np.allclose(np.subtract(target[:5], quieter[:5]), 6.02, atol=.02)
    assert G.reference(x[:sr], sr) is None
    assert G.reference(np.zeros_like(x), sr) is None


def test_target_is_bounded_profile_aware_and_rejects_unsafe_guides():
    p = _plan()
    profile = F.resolve_profile(p)
    target = G.targets(p, profile)
    assert target is not None
    assert G.targets(p, F.PROFILES["analog_tape"]) != target
    assert G.targets(p, F.PROFILES["nashville_warm"]) is None
    assert G.targets(F.change(p, profile="off"), profile) is None
    assert G.targets(dict(p, design={"studio_finisher": 1, "mix_pass": 1}), profile) is None
    for bad in (None, [1]*5, [float("nan")]*6, [True]*6, "forged", [1]*5+[41], [0]*5+[-1]):
        assert G.targets(dict(p, director={"balance": bad}), profile) == target
    guide = [-17., -23., -27., -30., -30., 8.]
    guided = G.targets(dict(p, director={"balance": guide}), profile)
    assert guided[-1] > target[-1] and guided[3] > target[3]
    assert np.max(np.abs(np.subtract(guided[:5], target[:5]))) < 3.6
    shifted = [x-5. for x in guide[:5]]+[guide[-1]]
    assert G.targets(dict(p, director=dict(balance=shifted)), profile) == guided
    data = F.metrics_dict(dict(p, director=dict(balance=guide)), None, 24000)
    assert data["bands"][3]["targetNorm"] == round((guided[3]+22.)/33., 3)


def test_section_change_preserves_quiet_approach_and_never_pushes_a_hook():
    sr = 12000
    signal = _tone(sr, 24)
    x = np.column_stack((signal, signal))
    p = _plan()
    profile = F.resolve_profile(p)
    target = G.targets(p, profile)
    sections = [("Intro", 3), ("Verse", 3), ("Hook", 3), ("Outro", 3)]
    def compare():
        meter = G.sections(x, sr, target)
        first = F._section_moves(x, sr, sections, .125, profile)
        adjusted = F._section_moves(x, sr, sections, .125, profile, meter=meter)
        assert first[0] == adjusted[0] and first[2] == adjusted[2]
        return np.subtract(adjusted[1], first[1])
    delta = compare()
    assert delta[4] == delta[5] == 0. and -1.8 <= delta[0] < delta[2] < 0.
    x[:sr*6] *= .44
    assert compare()[0] == pytest.approx(0., abs=.001)
    assert G.sections(x[:sr*5], sr, target) is None


@pytest.mark.parametrize("sr", [12000, 24000, 44100])
def test_stereo_link_phase_block_boundaries_and_print_ceiling(sr):
    p = _plan()
    profile = F.resolve_profile(p)
    target = G.targets(p, profile)
    tone = _tone(sr, 6)
    x = np.column_stack((tone, tone))
    y, moves = G.equalize(x.copy(), sr, target)
    assert moves and all(-2. <= move[2] <= 2.1 for move in moves)
    assert np.array_equal(y[:, 0], y[:, 1])
    # An internal filter reset would disturb this steady periodic tone.
    j = 65536
    np.testing.assert_allclose(y[j:j+100], y[j-sr:j-sr+100], atol=1.e-5)
    z = np.column_stack((tone, -tone))
    opposite, _ = G.equalize(z, sr, target)
    np.testing.assert_array_equal(opposite[:, 0], -opposite[:, 1])
    source = x[:sr*2].copy()
    original = source.copy()
    master, report = F.finish_master(source, sr, p, return_report=True)
    np.testing.assert_array_equal(source, original)
    assert master.dtype == np.float32 and np.all(np.isfinite(master))
    assert report.after.true_peak_db <= -1.38
    assert analysis.true_peak_db(master, sr) <= -1.38
    assert report.eq_moves
    disabled, report = F.finish_master(source, sr, p, return_report=True, spectral_balance=False)
    assert not report.eq_moves and not np.array_equal(disabled, master)
