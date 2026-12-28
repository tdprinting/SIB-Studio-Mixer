"""Regressions for rehearsal, Studio settings, and stem delivery."""
from types import SimpleNamespace

from sib_studio.core import delivery, dsp, lyrics, transport
from sib_studio.core.project import Marker
from sib_studio.gui.audio_engine import AudioEngine
from sib_studio.gui.dialogs import audio_device_index, settings
from sib_studio.gui.rehearsal_panel import rehearsal_ranges


def test_rehearsal_keeps_repeated_hooks_and_clamps_ranges_to_audio():
    project = SimpleNamespace(
        length=1100, sr=100, time_sig=4, beat_offset_s=0,
        samples_per_beat=lambda: 100, loop=(800, 1200),
        markers=[Marker(750, "Hook", "section"), Marker(210, "Cue"), Marker(0, "Intro", "section")],
    )
    sheet = lyrics.parse("[Hook]\nFirst hook\n[Verse]\nVerse line\n[Hook]\nLast hook")
    assert rehearsal_ranges(project, sheet, (-100, 100)) == [
        ("Timeline selection", 0, 100),
        ("Song loop", 800, 1100),
        ("Marker · Intro", 0, 750),
        ("Marker · Hook", 750, 1100),
        ("Lyrics · Hook", 0, 400),
        ("Lyrics · Verse", 400, 800),
        ("Lyrics · Hook", 800, 1100),
        ("Entire song", 0, 1100),
    ]


def test_rehearsal_count_in_ends_at_loop_entry_and_does_not_repeat(monkeypatch):
    engine = AudioEngine()
    monkeypatch.setattr(engine, "_open", lambda need_input: None)
    clicks = []
    monkeypatch.setattr(engine, "_add_clicks", lambda out, pos, n: clicks.append((pos, n)))
    engine.set_loop((4, 9), True)
    engine.play(-4, click_until=4)
    engine._mix_block(22, transport.block(-4, 22, engine.active_loop))
    assert clicks == [(-4, 8)]
    assert engine.preview_count_in_until is None


def test_device_preferences_follow_saved_endpoint_across_portaudio_reordering(tmp_path, monkeypatch):
    monkeypatch.setenv("SIB_SETTINGS_INI", str(tmp_path / "studio.ini"))
    prefs = settings()
    wasapi = "Interface  [Windows WASAPI]"
    devices = [(3, "Built-in  [Windows WASAPI]", 2, 48000), (8, wasapi, 4, 48000)]
    prefs.setValue("audio/in", 3)
    assert audio_device_index(prefs, "in", devices) == 3
    prefs.setValue("audio/in_label", wasapi)
    assert audio_device_index(settings(), "in", devices) == 8
    assert audio_device_index(settings(), "in", devices[:1]) == -1


def test_stem_filenames_are_portable_and_keep_wet_and_dry_tracks_distinct():
    used = set()
    names = ["Lead", "lead", "Lead (dry)", "Lead (dry)", "AUX", "A:B", "A?B", "  "]
    assert [delivery.stem_filename(name, used) for name in names] == [
        "Lead.wav", "lead (2).wav", "Lead (dry).wav", "Lead (dry) (2).wav", "_AUX.wav",
        "A_B.wav", "A_B (2).wav", "Track.wav",
    ]


def test_dsp_compiles_when_disk_cache_is_unavailable(monkeypatch):
    options = []

    def compiler(*, cache, nogil):
        options.append((cache, nogil))
        if cache:
            raise RuntimeError("No cache locator")
        return lambda loop: ("compiled", loop)

    monkeypatch.setattr(dsp, "njit", compiler)
    compiled, loop = dsp.jit_loop(abs, nogil=True)
    assert (compiled, loop) == ("compiled", abs)
    assert options == [(True, True), (False, True)]
