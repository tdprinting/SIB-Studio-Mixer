"""Role-specific vocal treatments built from ordinary, editable SIB inserts."""
from __future__ import annotations

from dataclasses import dataclass

from .effects import new_instance


@dataclass(frozen=True)
class LayerOption:
    id: str
    role: str
    title: str
    description: str
    _effects: tuple


# Each recipe describes the full-strength sound. Amount changes the blend,
# tone and dynamics without retiming the echoes or changing the song key.
def _eq(hp, mud, presence, air, trim=0.0):
    return "eq", dict(hpf_freq=hp, hpf_slope="12 dB/oct", mud_gain=mud, nasal_gain=0.0,
                      presence_gain=presence, air_gain=air, output_db=trim)


def _compress(ratio, attack, release, mix):
    return "compressor", dict(threshold_db=-18.0, ratio=ratio, attack_ms=attack,
                              release_ms=release, auto_makeup=False, mix=mix)


def _smooth(limit):
    return "deesser", dict(max_reduction_db=limit)


def _chorus(rate, depth, mix):
    return "chorus", dict(rate_hz=rate, depth_ms=depth, delay_ms=16, mix=mix)


def _space(decay, predelay, mix):
    return "reverb", dict(decay_s=decay, predelay_ms=predelay, low_cut=280,
                          high_cut=7600, width=1.15, duck=45, mix=mix)


def _echo(division, feedback, mix):
    return "delay", dict(division=division, feedback=feedback, ping_pong=True,
                         high_cut=5200, duck=55, mix=mix)


def _slap(ms, mix):
    return "delay", dict(sync=False, time_ms=ms, feedback=0, ping_pong=False,
                         high_cut=4400, mix=mix)


_OPTIONS = (
    LayerOption("lead.focus", "Lead", "Clear diction",
                "Bring words forward, soften sharp S sounds and keep fast verses dry.",
                (_eq(95, -2.5, 2.4, 1, -0.8), _compress(3.5, 12, 75, 65), _smooth(5))),
    LayerOption("lead.warm", "Lead", "Warm and close",
                "Round off a thin or edgy take with tape warmth and a short slap.",
                (_eq(75, -0.5, -0.8, 0), _compress(2.5, 16, 115, 50),
                 ("saturation", dict(mode="tape", drive_db=5, mix=28, output_db=-1.8)), _slap(92, 9))),
    LayerOption("lead.soft", "Lead", "Soft top",
                "Tame a bright mic and smooth hard consonants without adding echo.",
                (_eq(80, -1, -1.6, -1.5), _smooth(6), _compress(2, 8, 105, 45))),
    LayerOption("adlib.bounce", "Ad-lib", "Call and response",
                "Let quarter-note echoes bounce left and right in the gaps.",
                (_eq(190, -3, -1, -1), _smooth(4), _echo("1/4", 32, 32))),
    LayerOption("adlib.radio", "Ad-lib", "Radio shout",
                "Give a shout a narrow phone sound with one quick repeat.",
                (_eq(145, -1.5, 0, 0, -2), ("telephone", dict(low=350, high=3250, drive_db=2, mix=100)),
                 _slap(108, 18))),
    LayerOption("adlib.trail", "Ad-lib", "Distant trail",
                "Soften the edges and let a long, wide reverb trail off behind the lead.",
                (_eq(200, -2, -2, -2), _smooth(5), _space(2.15, 12, 32))),
    LayerOption("melody.silk", "Melody", "Smooth sustain",
                "Even out held notes and leave a short space around the singer.",
                (_eq(82, -1.5, 0.5, 1), _compress(2.5, 24, 165, 65), _smooth(4), _space(1.15, 36, 14))),
    LayerOption("melody.float", "Melody", "Floating chorus",
                "Give long vowels a slow stereo shimmer and an airy tail.",
                (_eq(105, -2, -0.5, 1.8), _smooth(5), _chorus(0.3, 2.5, 18), _space(1.9, 44, 21))),
    LayerOption("melody.echo", "Melody", "Dotted echo",
                "Weave dotted eighth-note repeats between sung phrases.",
                (_eq(95, -2, 1, 0), _compress(2, 20, 125, 55), _echo("1/8D", 25, 22))),
    LayerOption("double.tight", "Double", "Tight support",
                "Tuck a doubling take under the lead with less bass and softer consonants.",
                (_eq(155, -2, -2, -1), _smooth(6), _compress(4, 6, 65, 70))),
    LayerOption("double.spread", "Double", "Wide double",
                "Spread the second take across the speakers with short, shifting delays.",
                (_eq(165, -2.5, -1.5, -0.5), _smooth(5), _chorus(0.55, 3.5, 26))),
    LayerOption("hook.lift", "Hook", "Chorus lift",
                "Give the refrain extra sparkle and width while keeping the words clear.",
                (_eq(95, -2, 1.5, 2, -0.8), _compress(3, 14, 95, 60), _smooth(5), _chorus(0.4, 2, 15))),
    LayerOption("hook.chant", "Hook", "Crowd chant",
                "Thicken a repeated line with a short slap and a roomy tail.",
                (_eq(120, -1, 0.5, -0.5), _compress(4, 8, 80, 55), _slap(76, 18), _space(1.3, 22, 17))),
    LayerOption("harmony.blend", "Harmony", "Close blend",
                "Soften overlapping S sounds and leave the lead room in the midrange.",
                (_eq(135, -1.5, -2.5, -0.5), _smooth(6), _space(0.7, 16, 12))),
    LayerOption("harmony.pad", "Harmony", "Airy pad",
                "Turn held backing notes into a soft, wide bed behind the melody.",
                (_eq(180, -2, -3, 1), _smooth(5), _chorus(0.25, 3, 21), _space(2.35, 18, 28))),
)
_BY_ID = {option.id: option for option in _OPTIONS}


def options_for_role(role: str) -> tuple[LayerOption, ...]:
    return tuple(option for option in _OPTIONS if option.role == role)


def layer_chain(option_id: str, intensity: int = 65) -> list[dict]:
    """Build fresh inserts. Zero is fully dry, including the high-pass filter."""
    option = _BY_ID[option_id]
    amount = min(100, max(0, round(intensity)))
    if not amount:
        return []
    scale = amount / 100.0
    result = []
    for effect, settings in option._effects:
        params = settings.copy()
        for key in ("mix", "mud_gain", "presence_gain", "air_gain", "output_db", "max_reduction_db"):
            if key in params:
                params[key] = round(params[key] * scale, 3)
        if effect == "eq":
            params["hpf_freq"] = round(20 + (params["hpf_freq"] - 20) * scale)
        inst = new_instance(effect, **params)
        inst["vocal_layer"] = dict(id=option_id, intensity=amount)
        result.append(inst)
    return result


def _tag(inst):
    tag = inst.get("vocal_layer")
    if (isinstance(tag, dict) and isinstance(tag.get("id"), str) and tag["id"] in _BY_ID
            and isinstance(tag.get("intensity"), int) and 0 < tag["intensity"] <= 100):
        return tag["id"], tag["intensity"]
    return None


def current_layer(fx: list) -> tuple[str, int] | None:
    """Report a saved treatment even after project reload or changing roles."""
    return next((tag for inst in fx if (tag := _tag(inst))), None)


def apply_layer(fx: list, option_id: str | None, intensity: int = 65) -> list[dict]:
    """Return an updated rack. Keep other inserts, UIDs and automation in order."""
    layer = layer_chain(option_id, intensity) if option_id is not None else []
    rack = [inst for inst in fx if not _tag(inst)]
    # Respect output controls. An input gain at the beginning stays upstream.
    index = next((i for i, inst in enumerate(rack)
                  if inst.get("id") in ("limiter", "soft_clipper", "normalize", "mastering")), len(rack))
    while index > 1 and rack[index - 1].get("id") == "gain":
        index -= 1
    return rack[:index] + layer + rack[index:]
