"""Vocal chain presets by style, track-role defaults and user preset storage.

Starting settings come from common hip-hop mixing practice: HPF 80-120 Hz, 2-4 dB mud cut at
200-400 Hz, 4:1-6:1 compression with 5-15 ms attack, de-essing at 5-8 kHz (3-6 dB), presence
+2-4 dB at 2-5 kHz, air +2-3 dB at 10-16 kHz, plate reverb 0.8-1.5 s with 20-40 ms pre-delay,
tempo-synced delays, doubles 6-10 dB under the lead, ad-libs 8-12 dB under and panned wide.
"""
from __future__ import annotations

import json
import os
import tempfile
from .effects import new_instance as fx

ROLES = ["Lead", "Double", "Ad-lib", "Hook", "Harmony", "Melody", "Beat"]

ROLE_DEFAULTS = {
    "Lead": dict(volume_db=0.0, pan=0.0),
    "Double": dict(volume_db=-8.0, pan=-0.25),
    "Ad-lib": dict(volume_db=-10.0, pan=0.55),
    "Hook": dict(volume_db=-1.0, pan=0.0),
    "Harmony": dict(volume_db=-9.0, pan=0.4),
    "Melody": dict(volume_db=-2.0, pan=0.0),
    "Beat": dict(volume_db=0.0, pan=0.0),
}


def _clean(nr=8.0, breath_db=-12.0):
    return [
        fx("channel_tools"),
        fx("noise_reduction", reduction_db=nr, sensitivity=1.4),
        fx("declick"),
        fx("deplosive"),
        fx("breath_control", reduce_db=breath_db),
    ]


def chain_clean_rap():
    return _clean() + [
        fx("sib_tune", retune_ms=45.0, humanize=30.0, flex_cents=30.0, amount=70.0),
        fx("eq"),
        fx("vocal_rider", target_db=-18.0),
        fx("compressor", threshold_db=-20.0, ratio=4.0, attack_ms=10.0, release_ms=80.0),
        fx("deesser", max_reduction_db=5.0),
        fx("compressor", threshold_db=-30.0, ratio=10.0, attack_ms=2.0, release_ms=60.0, mix=35.0),
        fx("saturation", mode="tape", drive_db=5.0, mix=25.0),
        fx("delay", division="1/8", feedback=15.0, mix=7.0),
        fx("reverb", decay_s=1.0, predelay_ms=30.0, mix=8.0),
    ]


def chain_hard_tune():
    return _clean(breath_db=-15.0) + [
        fx("sib_tune", retune_ms=0.0, humanize=0.0, flex_cents=0.0, amount=100.0, hysteresis=10.0),
        fx("eq", mud_gain=-3.0, presence_gain=3.0, air_gain=3.5),
        fx("compressor", threshold_db=-22.0, ratio=5.0, attack_ms=8.0, release_ms=70.0),
        fx("deesser", max_reduction_db=6.0),
        fx("saturation", mode="tube", drive_db=6.0, mix=30.0),
        fx("delay", division="1/4", feedback=28.0, mix=14.0, ping_pong=True),
        fx("reverb", decay_s=1.4, predelay_ms=25.0, mix=13.0, width=1.2),
    ]


def chain_melodic():
    return _clean() + [
        fx("sib_tune", retune_ms=18.0, humanize=25.0, flex_cents=10.0),
        fx("eq", presence_gain=2.5, air_gain=3.0),
        fx("compressor", threshold_db=-20.0, ratio=4.0, attack_ms=12.0, release_ms=90.0),
        fx("deesser"),
        fx("saturation", mode="tape", drive_db=4.0, mix=25.0),
        fx("doubler", voices=2, detune_cents=7.0, mix=25.0),
        fx("delay", division="1/4D", feedback=25.0, mix=11.0),
        fx("reverb", decay_s=1.5, predelay_ms=35.0, mix=14.0),
    ]


def chain_drill():
    return _clean(breath_db=-14.0) + [
        fx("sib_tune", retune_ms=30.0, humanize=15.0, flex_cents=20.0, amount=60.0),
        fx("eq", hpf_freq=110.0, mud_gain=-3.5, presence_freq=3000.0, presence_gain=3.5, air_gain=2.0),
        fx("compressor", threshold_db=-22.0, ratio=6.0, attack_ms=5.0, release_ms=60.0),
        fx("deesser", max_reduction_db=6.0),
        fx("saturation", mode="tube", drive_db=9.0, mix=35.0),
        fx("exciter", amount=15.0),
        fx("delay", sync=False, time_ms=100.0, feedback=0.0, mix=10.0, ping_pong=False),
        fx("reverb", decay_s=0.7, predelay_ms=20.0, mix=6.0),
    ]


def chain_boom_bap():
    return _clean() + [
        fx("sib_tune", enabled=False),
        fx("eq", hpf_freq=80.0, mud_gain=-1.5, presence_gain=2.0, air_gain=1.0, lpf_on=True, lpf_freq=15000.0),
        fx("compressor", threshold_db=-18.0, ratio=4.0, attack_ms=15.0, release_ms=100.0),
        fx("deesser", max_reduction_db=4.0),
        fx("saturation", mode="tape", drive_db=8.0, mix=40.0),
        fx("reverb", decay_s=0.6, predelay_ms=15.0, size=0.3, mix=8.0),
    ]


def chain_lofi():
    return _clean() + [
        fx("sib_tune", retune_ms=40.0, amount=60.0),
        fx("eq", hpf_freq=150.0, lpf_on=True, lpf_freq=9000.0, air_gain=0.0),
        fx("compressor", threshold_db=-20.0, ratio=5.0),
        fx("telephone", low=300.0, high=5000.0, drive_db=4.0, mix=60.0),
        fx("lofi", bits=11, downsample=2, mix=35.0),
        fx("reverb", decay_s=1.2, mix=14.0),
    ]


def chain_adlib():
    return _clean(breath_db=-18.0) + [
        fx("sib_tune", retune_ms=10.0, humanize=0.0, flex_cents=0.0),
        fx("eq", hpf_freq=200.0, mud_gain=-4.0, presence_freq=4000.0, presence_gain=4.0, air_gain=3.0),
        fx("compressor", threshold_db=-24.0, ratio=8.0, attack_ms=3.0, release_ms=60.0),
        fx("deesser", max_reduction_db=8.0),
        fx("delay", division="1/4", feedback=35.0, mix=22.0),
        fx("reverb", decay_s=1.8, predelay_ms=20.0, mix=22.0),
    ]


def chain_double():
    return _clean(breath_db=-24.0) + [
        fx("sib_tune", retune_ms=20.0, humanize=10.0),
        fx("eq", hpf_freq=180.0, mud_gain=-4.0, presence_gain=1.5, air_gain=2.0),
        fx("compressor", threshold_db=-26.0, ratio=8.0, attack_ms=3.0, release_ms=70.0),
        fx("deesser", max_reduction_db=9.0),
        fx("reverb", decay_s=1.3, mix=10.0),
    ]


def chain_hook():
    return _clean() + [
        fx("sib_tune", retune_ms=12.0, humanize=15.0, flex_cents=5.0),
        fx("eq", presence_gain=3.0, air_gain=3.5),
        fx("compressor", threshold_db=-22.0, ratio=4.5, attack_ms=8.0, release_ms=80.0),
        fx("deesser"),
        fx("doubler", voices=4, detune_cents=10.0, delay_ms=20.0, mix=40.0),
        fx("harmonizer", enabled=False),
        fx("saturation", mode="tape", drive_db=4.0, mix=25.0),
        fx("delay", division="1/4", feedback=25.0, mix=12.0),
        fx("reverb", decay_s=1.6, predelay_ms=30.0, mix=16.0, width=1.3),
    ]


def chain_full_rich():
    """Thicker, warmer voice: low-mid weight, parallel tube compression, blended tape saturation and a subtle
    double. Mix knobs stay at 25-40% so the clean voice stays on top. The octave-down layer starts off."""
    return _clean() + [
        fx("eq", hpf_freq=80.0, low_shelf_freq=200.0, low_shelf_gain=2.0, mud_freq=400.0, mud_gain=-2.0,
           presence_gain=2.0, air_gain=2.0),
        fx("tube_comp", threshold_db=-30.0, ratio=6.0, attack_ms=10.0, release_ms=120.0, drive_db=4.0, mix=35.0),
        fx("saturation", mode="tape", drive_db=7.0, mix=30.0),
        fx("deesser"),
        fx("doubler", voices=2, detune_cents=8.0, delay_ms=18.0, mix=30.0),
        fx("harmonizer", enabled=False, voice1=-7, voice1_db=-20.0, voice1_pan=0.0),
        fx("reverb", decay_s=0.9, size=0.4, predelay_ms=20.0, mix=12.0),
    ]


def chain_pro_rap():
    """Radio-ready rap lead, built the way mix engineers describe it: cut first, two compressors that each do a
    little (fast peak catcher into a slower leveller), de-ess after compression, boost last, a little saturation,
    a mono slap delay and a short plate."""
    return _clean() + [
        fx("eq", hpf_freq=90.0, low_shelf_gain=0.0, mud_freq=300.0, mud_gain=-3.0, nasal_gain=-1.5,
           presence_gain=0.0, air_gain=0.0),
        fx("compressor", threshold_db=-18.0, ratio=4.0, attack_ms=1.0, release_ms=40.0, detector="peak"),
        fx("tube_comp", threshold_db=-20.0, ratio=2.5, attack_ms=30.0, release_ms=120.0, drive_db=3.0),
        fx("deesser", max_reduction_db=6.0),
        fx("eq", hpf_on=False, mud_gain=0.0, nasal_gain=0.0, presence_freq=4000.0, presence_gain=2.5,
           air_gain=3.0),
        fx("saturation", mode="tape", drive_db=5.0, mix=15.0),
        fx("delay", sync=False, time_ms=100.0, feedback=8.0, mix=9.0, ping_pong=False, low_cut=150.0,
           high_cut=6000.0),
        fx("reverb", decay_s=1.2, size=0.45, predelay_ms=40.0, mix=10.0),
    ]


def chain_rnb_smooth():
    """Smooth R&B: gentle, slow compression (3-6 dB), a small dip at 3.5 kHz and more air for a silky top,
    de-essing at 5-8 kHz, a quarter-note delay and a lush plate with a short pre-delay."""
    return _clean() + [
        fx("eq", hpf_freq=85.0, low_shelf_freq=180.0, low_shelf_gain=1.0, mud_gain=-2.0,
           presence_freq=3500.0, presence_gain=-1.0, presence_q=1.2, air_gain=3.5),
        fx("tube_comp", threshold_db=-24.0, ratio=3.0, attack_ms=30.0, release_ms=250.0, drive_db=3.0),
        fx("vocal_rider", target_db=-18.0, max_boost_db=4.0, max_cut_db=4.0, speed_ms=250.0),
        fx("deesser", freq=6500.0, max_reduction_db=7.0),
        fx("saturation", mode="tube", drive_db=4.0, mix=15.0),
        fx("doubler", voices=2, detune_cents=6.0, delay_ms=22.0, mix=18.0),
        fx("delay", division="1/4", feedback=28.0, mix=12.0),
        fx("reverb", decay_s=1.8, size=0.7, predelay_ms=15.0, mix=18.0, width=1.2),
    ]


def chain_trap_upfront():
    """Hard, upfront trap lead that cuts through 808s: 5:1 fast compression into a gentle leveller, midrange
    grit (not just treble), a bit of exciter, a mono slap and a short plate pushed back with a long pre-delay."""
    return _clean() + [
        fx("eq", hpf_freq=110.0, mud_freq=280.0, mud_gain=-3.5, nasal_gain=-1.0,
           presence_freq=3000.0, presence_gain=3.0, air_gain=2.5),
        fx("compressor", threshold_db=-20.0, ratio=5.0, attack_ms=1.0, release_ms=35.0, detector="peak"),
        fx("tube_comp", threshold_db=-16.0, ratio=2.0, attack_ms=25.0, release_ms=150.0, drive_db=5.0),
        fx("deesser", max_reduction_db=7.0),
        fx("saturation", mode="tube", drive_db=8.0, mix=20.0, tone=1.0),
        fx("exciter", freq=3500.0, amount=15.0),
        fx("delay", sync=False, time_ms=90.0, feedback=10.0, mix=10.0, ping_pong=False, low_cut=150.0,
           high_cut=6000.0),
        fx("reverb", decay_s=1.2, size=0.45, predelay_ms=70.0, mix=12.0),
    ]


def chain_whisper():
    return _clean(nr=12.0, breath_db=-8.0) + [
        fx("eq", hpf_freq=100.0, presence_gain=1.5, air_gain=4.0),
        fx("vocal_rider", target_db=-16.0, max_boost_db=10.0),
        fx("compressor", threshold_db=-28.0, ratio=6.0, attack_ms=5.0),
        fx("deesser", max_reduction_db=7.0),
        fx("exciter", amount=25.0),
        fx("reverb", decay_s=0.9, mix=7.0),
    ]


def chain_modern_ducked_trap():
    """Modern melodic trap lead with ducked delay & ducked plate so space blooms cleanly between bars."""
    return _clean(breath_db=-14.0) + [
        fx("sib_tune", retune_ms=10.0, humanize=12.0, flex_cents=8.0, amount=90.0),
        fx("eq", hpf_freq=100.0, mud_freq=280.0, mud_gain=-3.0, presence_freq=3500.0,
           presence_gain=3.0, air_gain=3.5),
        fx("compressor", threshold_db=-20.0, ratio=4.5, attack_ms=4.0, release_ms=65.0),
        fx("tube_comp", threshold_db=-18.0, ratio=2.5, attack_ms=25.0, release_ms=120.0, drive_db=4.0),
        fx("deesser", max_reduction_db=6.5),
        fx("saturation", mode="tube", drive_db=6.0, mix=22.0),
        fx("delay", division="1/4", feedback=32.0, mix=18.0, ping_pong=True, low_cut=350.0,
           high_cut=5500.0, duck=70.0),
        fx("reverb", decay_s=1.8, predelay_ms=35.0, size=0.65, mix=18.0, width=1.25,
           low_cut=320.0, high_cut=7500.0, duck=65.0),
    ]


def chain_atmospheric_tune():
    """Travis / atmospheric auto-tune lead: fast tune, warm tube grit, lush ducked cavern & dotted ping-pong."""
    return _clean(breath_db=-16.0) + [
        fx("sib_tune", retune_ms=0.0, humanize=5.0, flex_cents=0.0, amount=100.0),
        fx("eq", hpf_freq=95.0, mud_freq=260.0, mud_gain=-3.5, presence_freq=3200.0,
           presence_gain=2.5, air_gain=3.5),
        fx("compressor", threshold_db=-22.0, ratio=5.0, attack_ms=3.0, release_ms=60.0),
        fx("deesser", max_reduction_db=7.0),
        fx("saturation", mode="tube", drive_db=7.5, mix=28.0),
        fx("doubler", voices=2, detune_cents=9.0, delay_ms=18.0, mix=24.0),
        fx("delay", division="1/8D", feedback=36.0, mix=20.0, ping_pong=True, low_cut=350.0,
           high_cut=5000.0, duck=75.0),
        fx("reverb", decay_s=2.4, predelay_ms=40.0, size=0.8, mix=22.0, width=1.35,
           low_cut=300.0, high_cut=7000.0, duck=72.0),
    ]


def chain_detroit_punch():
    """Fast-flow Detroit / Flint punch: high HPF, razor-tight compression, dry crisp slap so rapid bars pop."""
    return _clean(breath_db=-16.0) + [
        fx("sib_tune", enabled=False),
        fx("eq", hpf_freq=115.0, mud_freq=290.0, mud_gain=-4.0, nasal_gain=-1.5,
           presence_freq=3600.0, presence_gain=3.5, air_gain=2.5),
        fx("compressor", threshold_db=-21.0, ratio=6.0, attack_ms=2.0, release_ms=45.0, detector="peak"),
        fx("deesser", max_reduction_db=6.5),
        fx("saturation", mode="tape", drive_db=7.0, mix=25.0),
        fx("delay", sync=False, time_ms=75.0, feedback=5.0, mix=8.0, ping_pong=False,
           low_cut=250.0, high_cut=5000.0, duck=50.0),
        fx("reverb", decay_s=0.6, predelay_ms=20.0, size=0.35, mix=6.0, duck=50.0),
    ]


def chain_west_coast_clear():
    """Crisp West Coast clear vocal: warm chest, open presence, controlled sheen and tight stereo slap."""
    return _clean() + [
        fx("eq", hpf_freq=85.0, low_shelf_freq=190.0, low_shelf_gain=1.0, mud_freq=320.0,
           mud_gain=-2.5, presence_freq=3200.0, presence_gain=3.0, air_gain=2.5),
        fx("compressor", threshold_db=-19.0, ratio=4.5, attack_ms=6.0, release_ms=70.0),
        fx("deesser", max_reduction_db=5.5),
        fx("saturation", mode="tape", drive_db=5.0, mix=22.0),
        fx("delay", sync=False, time_ms=110.0, feedback=12.0, mix=10.0, ping_pong=True,
           low_cut=250.0, high_cut=6000.0, duck=55.0),
        fx("reverb", decay_s=1.0, predelay_ms=30.0, size=0.45, mix=9.0, duck=50.0),
    ]


def chain_rnb_harmony_stack():
    """Silky R&B harmony / backing layer: clean HPF, wide detune, airy top & ducked lush plate."""
    return _clean(breath_db=-22.0) + [
        fx("sib_tune", retune_ms=15.0, humanize=18.0, flex_cents=10.0),
        fx("eq", hpf_freq=200.0, mud_gain=-4.0, presence_freq=3200.0, presence_gain=1.0, air_gain=3.5),
        fx("compressor", threshold_db=-24.0, ratio=5.0, attack_ms=6.0, release_ms=90.0),
        fx("deesser", max_reduction_db=8.0),
        fx("doubler", voices=4, detune_cents=11.0, delay_ms=24.0, mix=45.0),
        fx("reverb", decay_s=2.1, predelay_ms=25.0, size=0.75, mix=24.0, width=1.35,
           low_cut=350.0, high_cut=8500.0, duck=45.0),
    ]


def chain_radio_adlib_throw():
    """Telephone / radio ad-lib layer that slices cleanly around a dense beat with stereo throws."""
    return _clean(breath_db=-20.0) + [
        fx("sib_tune", retune_ms=8.0, humanize=0.0, flex_cents=0.0),
        fx("eq", hpf_freq=240.0, mud_gain=-4.0, presence_freq=3000.0, presence_gain=3.0),
        fx("telephone", low=420.0, high=3800.0, drive_db=6.0, mix=65.0),
        fx("compressor", threshold_db=-24.0, ratio=8.0, attack_ms=3.0, release_ms=60.0),
        fx("delay", division="1/4", feedback=38.0, mix=26.0, ping_pong=True,
           low_cut=400.0, high_cut=4500.0, duck=55.0),
        fx("reverb", decay_s=1.9, predelay_ms=20.0, size=0.7, mix=22.0, width=1.3, duck=45.0),
    ]


def chain_beat():
    # Beat Carve is in the chain but off: SIB fits the vocals to the beat, it doesn't dip the beat for them
    return [fx("beat_carve", enabled=False), fx("eq", enabled=False, hpf_on=False, mud_gain=0.0, nasal_gain=0.0,
                                  presence_gain=0.0, air_gain=0.0)]


def chain_master():
    return [fx("mastering")]


def _studio_chain(color):
    """A level-controlled foundation, with different depth and width for each placement."""
    backing = color in ("cloud", "shadow", "answer", "double")
    sung = color in ("silk", "cloud", "chorus")
    intimate = color == "silk"
    dry = color in ("focus", "double")
    chain = _clean(nr=6., breath_db=-18. if backing else -10.) + [
        fx("sib_tune", enabled=sung, retune_ms=27. if intimate else 16.,
           humanize=38. if intimate else 22., amount=78. if intimate else 90., flex_cents=14.),
        fx("eq", hpf_freq=155. if backing else 85., mud_gain=-2.5,
           presence_gain=.5 if backing else 2., air_gain=2.5 if sung else 1.),
        fx("vocal_rider", target_db=-19., max_boost_db=5., max_cut_db=7., speed_ms=150.),
        fx("compressor", threshold_db=-22., ratio=3. if intimate else 4.5,
           attack_ms=14. if dry else 8., release_ms=78. if dry else 115., auto_makeup=False, makeup_db=3.),
        fx("deesser", max_reduction_db=7. if backing else 5.5),
        fx("saturation", mode="tape" if sung else "tube",
           drive_db=3. if sung else 6., mix=11. if sung else 19.),
    ]
    if color == "shadow":
        chain.append(fx("pitch_shift", semitones=-12., formant=-2.))
    if color == "answer":
        chain.append(fx("telephone", low=480., high=3600., drive_db=5., mix=72.))
    if color in ("chorus", "cloud", "double"):
        chain.append(fx("doubler", voices=4 if color == "cloud" else 2,
                        detune_cents=7. if dry else 11., delay_ms=15. if dry else 24.,
                        mix={"chorus": 25., "double": 37., "cloud": 50.}[color]))
    if color in ("silk", "chorus", "answer", "shadow"):
        chain.append(fx("delay", division="1/8D" if color != "answer" else "1/4",
                        mix=25. if color == "answer" else 10., feedback=32. if backing else 19.,
                        low_cut=330., high_cut=4800., ping_pong=True, duck=72.))
    chain.extend([
        fx("reverb", predelay_ms=30., decay_s=.65 if dry else 1.8,
           low_cut=300., high_cut=7100., duck=58., mix=5. if dry else 25. if color == "cloud" else 12.),
        fx("limiter", ceiling_db=-2., release_ms=75.),
    ])
    return chain


STUDIO_RACKS = {
    "Lead / Rap focus": ("focus", "Lead"),
    "Lead / Silky singing": ("silk", "Lead"),
    "Hook / Wide chorus": ("chorus", "Hook"),
    "Backing / Tight double": ("double", "Double"),
    "Backing / Airy harmony": ("cloud", "Harmony"),
    "Backing / Low octave": ("shadow", "Harmony"),
    "Ad-lib / Radio echo": ("answer", "Ad-lib"),
}


def studio_style(role, sung):
    if (role == "Lead" and sung) or role == "Melody":
        return "Lead / Silky singing"
    return next((name for name, (_, target) in STUDIO_RACKS.items() if target == role), "Lead / Rap focus")


STYLES = {
    "Clean Rap Lead": chain_clean_rap,
    **{name: (lambda c=color: _studio_chain(c)) for name, (color, _) in STUDIO_RACKS.items()},
    "Modern Melodic Trap (Ducked Space)": chain_modern_ducked_trap,
    "Atmospheric Auto-Tune (Ducked)": chain_atmospheric_tune,
    "Hard Auto-Tune (Trap)": chain_hard_tune,
    "Melodic Rap": chain_melodic,
    "Drill / Aggressive": chain_drill,
    "Detroit / Fast Flow Punch": chain_detroit_punch,
    "West Coast / Crisp Clear": chain_west_coast_clear,
    "Boom Bap / Old School": chain_boom_bap,
    "Lo-Fi / Phone": chain_lofi,
    "Ad-libs": chain_adlib,
    "Radio / Phone Ad-lib Throw": chain_radio_adlib_throw,
    "Doubles / Stacks": chain_double,
    "R&B Harmony / Lush Stack": chain_rnb_harmony_stack,
    "Hook / Chorus": chain_hook,
    "Whisper / Intimate": chain_whisper,
    "Full & Rich Vocal": chain_full_rich,
    "Pro Rap Lead (radio-ready)": chain_pro_rap,
    "Smooth R&B": chain_rnb_smooth,
    "Trap Upfront": chain_trap_upfront,
    "Raw (no effects)": lambda: [],
}

ROLE_STYLE = {
    "Lead": "Clean Rap Lead", "Double": "Doubles / Stacks", "Ad-lib": "Ad-libs",
    "Hook": "Hook / Chorus", "Harmony": "Doubles / Stacks", "Melody": "Lead / Silky singing",
}


def style_chain(name):
    return STYLES.get(name, chain_clean_rap)()


# ------------------------------------------------------------- user presets on disk
def user_preset_dir():
    from .paths import app_dir
    return app_dir("presets")


def save_user_preset(name, chain):
    folder = user_preset_dir()
    path = os.path.join(folder, f"{_safe(name)}.json")
    if os.path.exists(path):
        with open(path, encoding="utf-8") as fh:
            previous = json.load(fh)
        if not isinstance(previous, dict) or previous.get("name") != name:
            raise FileExistsError("Another preset uses this filename. Choose a different preset name.")
    entries = [{k: v for k, v in inst.items() if k != "automation"} for inst in chain]
    with tempfile.TemporaryDirectory(dir=folder, prefix=".sib-preset-") as staging:
        staged = os.path.join(staging, "chain.json")
        with open(staged, "w", encoding="utf-8") as fh:
            json.dump({"name": name, "chain": entries}, fh, indent=2)
        os.replace(staged, path)
    return path


def list_user_presets():
    out = {}
    d = user_preset_dir()
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json"):
            try:
                with open(os.path.join(d, fn), encoding="utf-8") as fh:
                    data = json.load(fh)
                out[data.get("name", fn[:-5])] = data["chain"]
            except Exception:
                pass
    return out


def delete_user_preset(name):
    p = os.path.join(user_preset_dir(), f"{_safe(name)}.json")
    if os.path.exists(p):
        os.remove(p)


def _safe(name):
    return "".join(c if c.isalnum() or c in " -_" else "_" for c in name).strip() or "preset"
