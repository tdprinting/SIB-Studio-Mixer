"""Bass-to-kick contrast at the automatic pre-fader meter."""
import copy

import numpy as np

from sib_studio.core.beatgen import auto_mix, director_weight


def _plan():
    return dict(director=dict(version=1, mode="pulse", pocket=2, staging=dict(version=1)),
                design=dict(session_mix=1, mix_pass=1, studio_finisher=1, studio_mix=1),
                sounds=dict(drums="kit:rage", bass="synth:808"), seed=400,
                style="trap", bpm=110, palette="session", density="balanced",
                rhythm=dict(bass="auto"))


def _meters(sr=24000):
    step = 1 << round(np.log2(sr*.09)-1)
    n = round(18*sr/step)
    t = np.arange(1,n+1)*step/sr
    kit = np.zeros((n,10), np.float32)
    kit[:,1] = .025*(np.remainder(t,.60)<.06)*(t>4.)*(t<14.)
    sub = np.zeros_like(kit)
    sub[:,0] = .012
    return auto_mix.Meter(step,kit), auto_mix.Meter(step,sub)


def test_weight_respects_automatic_performance_and_user_choices():
    p = _plan()
    assert director_weight._eligible(p)
    for changes in (dict(director=None), dict(design={}), dict(humanize=0.),
                    dict(director=dict(p["director"], mode="classic")),
                    dict(director=dict(p["director"], staging={})),
                    dict(rhythm=dict(bass="manual")),
                    dict(rhythm=dict(bass="auto",hook_edits=[dict(kick=[0])])),
                    dict(kit_source="custom"),dict(embedded_kit=True),
                    dict(sounds=dict(p["sounds"],bass="live:bass")),
                    dict(edited_parts=["drums"]),dict(edited_parts=["bass"]),
                    dict(vocal_fit=True),dict(reference=True),dict(custom_sections=[1])):
        assert not director_weight._eligible(dict(p,**changes))


def test_weight_slow_bounded_ride_leaves_solos_and_original_meters_alone():
    p = _plan()
    for sr in (12000,24000,44100,48000):
        kit,bass = _meters(sr)
        t = np.arange(1,len(kit.spectrum)+1)*kit.step/sr
        old = copy.deepcopy((kit,bass,p))
        curves = []
        for _ in range(2):
            c = np.full(len(t),-.5,np.float32)
            director_weight.release(p,sr,kit,bass,c)
            curves.append(c)
        np.testing.assert_array_equal(*curves)
        assert np.max(c) == -.5 and -3.51 < np.min(c) < -1.6
        assert np.max(np.abs(np.diff(c))) < .18
        assert np.all(c[(t<.5)|(t>17.5)] == -.5)
        np.testing.assert_array_equal(old[0].spectrum,kit.spectrum)
        np.testing.assert_array_equal(old[1].spectrum,bass.spectrum)
        assert old[2] == p


def test_weight_skips_bleed_short_notes_quiet_bass_and_missing_kicks():
    p = _plan()
    for which in ("quiet","short","silent","dry","high","few","covered"):
        kit,bass = _meters()
        if which=="quiet": bass.spectrum *= .04
        if which=="short": bass.spectrum[1:] = 0.
        if which=="silent": kit.spectrum[:] = 0.
        if which=="dry": bass.spectrum[:] = 0.
        if which=="high": bass.spectrum[:] = np.roll(bass.spectrum,4,axis=1)
        if which=="few": kit.spectrum[113:] = 0.
        if which=="covered": kit.spectrum[:,8] = .16
        c = np.zeros(len(kit.spectrum))
        director_weight.release(p,24000,kit,bass,c)
        assert not np.any(c)


def test_weight_actual_auto_mix_preserves_cache_fader_and_bypass():
    sr=24000
    t=np.arange(5*sr)/sr
    dry=.14*np.sin(2*np.pi*48*t)
    foot=.16*np.sin(2*np.pi*76*t)*np.exp(-16.*(t%.5))
    def stereo(x):
        return np.column_stack((x,x)).astype(np.float32)
    p=_plan()
    units=dict(drums=stereo(foot), bass=stereo(dry))
    before=copy.deepcopy(units)
    meters={}
    def render(plan):
        return dict(auto_mix.refine(plan,sr,units.items(),meters=meters))
    y=render(p)
    old=render(dict(p,director={}))
    assert abs(y["bass"]).max() < abs(old["bass"]).max()
    np.testing.assert_array_equal(y["drums"],old["drums"])
    np.testing.assert_array_equal(y["bass"],render(dict(p,gains={"bass":.3}))["bass"])
    np.testing.assert_array_equal(y["bass"],render(p)["bass"])
    disabled=render(dict(p,design=dict(p['design'],mix_pass=0)))
    np.testing.assert_array_equal(disabled['bass'],before['bass'])
    for name in units:
        np.testing.assert_array_equal(units[name],before[name])
