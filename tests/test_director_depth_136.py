"""Deterministic, generated inputs. These tests need no recordings."""
import numpy as np
import pytest

from sib_studio.core.beatgen import (director_depth as depth, director_kit, director_rhythm,
                                     sends, sub_bass)


def _plan():
    return dict(director=dict(version=1, mode="auto", band=1), seed=123, density="balanced",
                style="trap", sounds=dict(drums="kit:trap", bass="synth:808"),
                design=dict(session_mix=1, backbeat="written"), treatment=dict(enabled=True))


@pytest.mark.parametrize("changes", [
    dict(director=None), dict(director={"version": 1}), dict(humanize=0.),
    dict(design={}), dict(director={"version": 1, "mode": "classic", "band": 1}),
    dict(sounds={"drums": "kit:ref"}), dict(style="boombap"), dict(edited_parts=["drums"]),
    dict(custom_sections=[("Verse", 4)]), dict(treatment={"enabled": False}),
])
def test_manual_and_legacy_kit_unchanged(changes):
    plan = dict(_plan(), **changes)
    assert depth.kit(plan) == director_rhythm.color(plan)


def test_temporary_preview_inherits_stage():
    plan = _plan()
    preview = dict(plan, custom_sections=[("Verse", 4)], _audition={"generated_form": True})
    assert depth.kit(plan) == depth.kit(preview)
    assert depth.stage(preview, "bass") == "punch"
    assert depth.stage(dict(preview, edited_parts=["bass"]), "bass") is None


@pytest.mark.parametrize("rate", [12000, 24000, 44100])
def test_round_robin_fallback_and_release(monkeypatch, rate):
    monkeypatch.setattr(depth.session, "installed", lambda: False)
    t = np.arange(round(rate*.15), dtype=np.float32)/rate
    raw = np.cos(t*14000)*np.exp(-t*262)
    source = raw.copy()
    tone = depth.kit(_plan())
    cache = {}
    for name in ("rim", "kick", "hat", "clap", "snare", "snap"):
        x = director_kit.strike(raw, name, rate, 0, cache, tone)
        assert x is director_kit.strike(raw, name, rate, 0, cache, tone)
        assert np.array_equal(x, director_kit.strike(raw, name, rate, 0, {}, tone))
        assert np.array_equal(raw, source)
        assert x.shape == raw.shape and x.dtype == np.float32
        assert np.isfinite(x).all() and abs(x[-1]) < 1.e-6
        if name == "rim":
            assert np.mean(x[t > .026]**2) > 100*np.mean(raw[t > .026]**2)
            assert not np.array_equal(x, director_kit.strike(raw, name, rate, 1, cache, tone))


def test_hand_and_hat_requests_survive():
    plan = _plan()
    plan["design"].update(hat_style="eighths", backbeat="rim")
    tone = depth.kit(plan)
    assert tone[2:4] == (False, False)
    raw = np.linspace(-.4, .4, 320, dtype=np.float32)
    for name in ("rim", "clap", "hat", "snare"):
        assert director_kit.strike(raw, name, 24000, 0, {}, tone) is raw


def test_only_default_room_receives_diffuse_strokes():
    plan = _plan()
    tone = depth.kit(plan)
    source = np.ones((120, 1), dtype=np.float32)
    room = np.zeros((120, 2), dtype=np.float32)
    for name in ("off", "close", "hall", "auto"):
        depth.direct(tone, "kick", 1., source, sends.Route(name, True, False, False), room)
        assert not room.any()
    for name in ("off", "close", "hall"):
        depth.direct(tone, "rim", 1., source, sends.Route(name, True, False, False), room)
        assert not room.any()
    depth.direct(tone, "rim", 1., source, sends.route(plan, "drums"), room)
    assert room.any()
    ir = depth.room(24000, "punch")
    assert not ir.flags.writeable and not ir[:200].any()
    assert not np.array_equal(ir[:, 0], ir[:, 1])


def test_round_octave_follows_note_and_respects_disabled_harmonics():
    def render(**options):
        config = dict(sub_voice="round", tone=1, **options)
        return sub_bass.render(33, .78, 111, 24000, None, .35, config)
    assert np.array_equal(render(), render(director_weight=True))
    x = render(sub_harmonics=True)
    y = render(sub_harmonics=True, director_weight=True)
    assert np.array_equal(y[:, 0], y[:, 1])
    assert y[0, 0] == y[-1, 0] == 0.
    def octave(a):
        b = a[2400:14400, 0]
        peak = np.abs(np.fft.rfft(b*np.hanning(len(b)), n=24000))
        return peak[110]/peak[55]
    assert octave(y) > 1.6*octave(x)

def test_tiny_silent_and_stereo_sources_do_not_create_hits(monkeypatch):
    monkeypatch.setattr(depth.session, "installed", lambda: False)
    tone = depth.kit(_plan())
    for raw in (np.zeros(94, np.float32), np.ones(7, np.float32), np.ones((70, 2), np.float32)):
        for voice in ("kick", "rim", "clap"):
            assert director_kit.strike(raw, voice, 24000, 1, {}, tone) is raw


def test_tine_blend_preserves_basis_and_ends_with_gate():
    from sib_studio.core.beatgen import director_color
    sr = 24000
    x = np.zeros((8200, 2), dtype=np.float32)
    x[:7200] = np.sin(2*np.pi*470*np.arange(7200)[:, None]/sr)*.09
    player = np.full_like(x, .19)
    bank = {"stage73": {54: {1: ("key",)}}}
    y = director_color.electric(x, 54, sr, .3, 0, bank, lambda *args: player)
    assert np.isfinite(y).all() and y.shape == x.shape
    assert np.all(player == .19) and np.all(y[-1] == 0)
    assert director_color.electric(x, 54, sr, .3, 0, {}, None) is x


def test_bounded_stereo_return_crosses_blocks():
    room = np.zeros((65540, 2), np.float32)
    source = np.full((len(room), 1), .5, np.float32)
    depth._send(room, source, .5)
    assert np.all(room == .25)
