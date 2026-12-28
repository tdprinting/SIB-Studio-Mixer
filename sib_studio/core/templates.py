"""Role-ready studio session templates for New Project and quick studio setup.

Each template builds a full multitrack vocal layout with calibrated faders, stereo panning,
vocal chains, BPM-synced shared Reverb & Delay buses (with vocal ducking on delay), and
optional starter lyrics + arrangement markers.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from . import presets
from .project import Marker, Project


@dataclass(frozen=True)
class TrackSpec:
    name: str
    kind: str
    role: str
    volume_db: float = 0.0
    pan: float = 0.0
    style: str = ""
    sends: dict = field(default_factory=dict)


@dataclass(frozen=True)
class SessionTemplate:
    id: str
    name: str
    subtitle: str
    default_bpm: float
    tracks: tuple[TrackSpec, ...]
    reverb_decay_s: float = 1.4
    reverb_predelay_ms: float = 30.0
    delay_division: str = "1/4"
    delay_duck: float = 45.0
    starter_lyrics: str = ""


TEMPLATES: tuple[SessionTemplate, ...] = (
    SessionTemplate(
        id="modern_rap",
        name="Modern Rap / Trap Studio",
        subtitle="Beat · Pro Lead · Hook · Double L/R · Ad-libs L/R · Ducked Delay & Plate sends",
        default_bpm=140.0,
        tracks=(
            TrackSpec("Beat", "beat", "Beat"),
            TrackSpec("Lead Vocal", "vocal", "Lead", 0.0, 0.0, "Pro Rap Lead (radio-ready)",
                      {"reverb": -16.0, "delay": -22.0}),
            TrackSpec("Hook", "vocal", "Hook", -0.5, 0.0, "Hook / Chorus",
                      {"reverb": -13.0, "delay": -16.0}),
            TrackSpec("Double L", "vocal", "Double", -7.5, -0.35, "Doubles / Stacks",
                      {"reverb": -12.0, "delay": -60.0}),
            TrackSpec("Double R", "vocal", "Double", -7.5, 0.35, "Doubles / Stacks",
                      {"reverb": -12.0, "delay": -60.0}),
            TrackSpec("Ad-libs L", "vocal", "Ad-lib", -9.5, -0.55, "Ad-libs",
                      {"reverb": -10.0, "delay": -8.0}),
            TrackSpec("Ad-libs R", "vocal", "Ad-lib", -9.5, 0.55, "Ad-libs",
                      {"reverb": -10.0, "delay": -8.0}),
        ),
        reverb_decay_s=1.35,
        reverb_predelay_ms=35.0,
        delay_division="1/4",
        delay_duck=45.0,
        starter_lyrics="[Intro]\n\n[Hook]\n\n[Verse 1]\n\n[Hook]\n\n[Verse 2]\n\n[Outro]\n",
    ),
    SessionTemplate(
        id="melodic_rnb",
        name="Melodic Rap / R&B Studio",
        subtitle="Beat · Melodic Lead · Hook · Harmony L/R · Wide Ad-libs · Lush Reverb & Dotted Delay",
        default_bpm=128.0,
        tracks=(
            TrackSpec("Beat", "beat", "Beat"),
            TrackSpec("Melodic Lead", "vocal", "Lead", 0.0, 0.0, "Melodic Rap",
                      {"reverb": -14.0, "delay": -18.0}),
            TrackSpec("Hook", "vocal", "Hook", -0.5, 0.0, "Hook / Chorus",
                      {"reverb": -11.0, "delay": -14.0}),
            TrackSpec("Harmony L", "vocal", "Harmony", -8.5, -0.45, "Smooth R&B",
                      {"reverb": -10.0, "delay": -18.0}),
            TrackSpec("Harmony R", "vocal", "Harmony", -8.5, 0.45, "Smooth R&B",
                      {"reverb": -10.0, "delay": -18.0}),
            TrackSpec("Ad-libs", "vocal", "Ad-lib", -9.5, 0.55, "Ad-libs",
                      {"reverb": -9.0, "delay": -8.0}),
        ),
        reverb_decay_s=1.9,
        reverb_predelay_ms=25.0,
        delay_division="1/4D",
        delay_duck=50.0,
        starter_lyrics="[Intro]\n\n[Hook]\n\n[Verse 1]\n\n[Pre-Hook]\n\n[Hook]\n\n[Verse 2]\n\n[Hook]\n",
    ),
    SessionTemplate(
        id="boom_bap",
        name="Boom Bap / Clean Rap",
        subtitle="Beat · Warm Tape Lead · Punchline Double · Ad-libs · Tight Room & Slap Delay",
        default_bpm=92.0,
        tracks=(
            TrackSpec("Beat", "beat", "Beat"),
            TrackSpec("Lead Vocal", "vocal", "Lead", 0.0, 0.0, "Boom Bap / Old School",
                      {"reverb": -18.0, "delay": -24.0}),
            TrackSpec("Punchlines", "vocal", "Double", -7.0, -0.28, "Doubles / Stacks",
                      {"reverb": -14.0, "delay": -60.0}),
            TrackSpec("Ad-libs", "vocal", "Ad-lib", -9.0, 0.48, "Ad-libs",
                      {"reverb": -12.0, "delay": -10.0}),
        ),
        reverb_decay_s=0.85,
        reverb_predelay_ms=20.0,
        delay_division="1/8",
        delay_duck=35.0,
        starter_lyrics="[Intro]\n\n[Verse 1]\n\n[Hook]\n\n[Verse 2]\n\n[Hook]\n\n[Outro]\n",
    ),
    SessionTemplate(
        id="duo_collab",
        name="Two-Artist Feature (Collab)",
        subtitle="Beat · Artist 1 Lead & Ad-libs · Artist 2 Lead & Ad-libs · Shared Hook & Sends",
        default_bpm=134.0,
        tracks=(
            TrackSpec("Beat", "beat", "Beat"),
            TrackSpec("Artist 1 Lead", "vocal", "Lead", 0.0, 0.0, "Pro Rap Lead (radio-ready)",
                      {"reverb": -16.0, "delay": -22.0}),
            TrackSpec("Artist 1 Ad-libs", "vocal", "Ad-lib", -9.5, -0.55, "Ad-libs",
                      {"reverb": -10.0, "delay": -8.0}),
            TrackSpec("Artist 2 Lead", "vocal", "Lead", 0.0, 0.0, "Clean Rap Lead",
                      {"reverb": -16.0, "delay": -22.0}),
            TrackSpec("Artist 2 Ad-libs", "vocal", "Ad-lib", -9.5, 0.55, "Ad-libs",
                      {"reverb": -10.0, "delay": -8.0}),
            TrackSpec("Hook", "vocal", "Hook", -0.5, 0.0, "Hook / Chorus",
                      {"reverb": -13.0, "delay": -16.0}),
        ),
        reverb_decay_s=1.4,
        reverb_predelay_ms=30.0,
        delay_division="1/4",
        delay_duck=45.0,
        starter_lyrics="[Intro]\n\n[Hook]\n\n[Verse 1 - Artist 1]\n\n[Hook]\n\n[Verse 2 - Artist 2]\n\n[Hook]\n",
    ),
    SessionTemplate(
        id="starter",
        name="Simple Starter (Beat + Lead + Double + Ad-libs)",
        subtitle="Clean 4-track layout ready for quick recording",
        default_bpm=120.0,
        tracks=(
            TrackSpec("Beat", "beat", "Beat"),
            TrackSpec("Lead Vocal", "vocal", "Lead", 0.0, 0.0, "Clean Rap Lead",
                      {"reverb": -18.0, "delay": -60.0}),
            TrackSpec("Double", "vocal", "Double", -8.0, -0.25, "Doubles / Stacks",
                      {"reverb": -14.0, "delay": -60.0}),
            TrackSpec("Ad-libs", "vocal", "Ad-lib", -10.0, 0.55, "Ad-libs",
                      {"reverb": -12.0, "delay": -10.0}),
        ),
        reverb_decay_s=1.2,
        reverb_predelay_ms=30.0,
        delay_division="1/4",
        delay_duck=35.0,
        starter_lyrics="",
    ),
)

TEMPLATES_BY_ID = {t.id: t for t in TEMPLATES}


def build_project_from_template(name: str, sr: int, folder: str, template_id: str = "modern_rap",
                                include_markers: bool = True) -> Project:
    """Create a fully wired studio Project from a SessionTemplate."""
    tmpl = TEMPLATES_BY_ID.get(template_id, TEMPLATES[0])
    p = Project(name, sr, folder=folder)
    p.bpm = tmpl.default_bpm

    # Configure shared Reverb & Delay buses
    rev_fx = p.sends["reverb"]["fx"]
    if rev_fx and rev_fx[0]["id"] == "reverb":
        rev_fx[0]["params"]["decay_s"] = tmpl.reverb_decay_s
        rev_fx[0]["params"]["predelay_ms"] = tmpl.reverb_predelay_ms
        rev_fx[0]["params"]["duck"] = 30.0
    dly_fx = p.sends["delay"]["fx"]
    if dly_fx and dly_fx[0]["id"] == "delay":
        dly_fx[0]["params"].update(sync=True, division=tmpl.delay_division, ping_pong=True,
                                   feedback=28.0, duck=tmpl.delay_duck)

    for spec in tmpl.tracks:
        t = p.add_track(spec.name, spec.kind, spec.role)
        t.volume_db = spec.volume_db
        t.pan = spec.pan
        if spec.style:
            t.fx = presets.style_chain(spec.style)
        if spec.sends:
            t.sends = dict(spec.sends)

    if tmpl.starter_lyrics:
        p.lyrics["text"] = tmpl.starter_lyrics

    if include_markers:
        bar_s = p.samples_per_beat() * p.time_sig
        for bar_idx, label in ((0, "Intro"), (4, "Hook"), (12, "Verse 1"), (28, "Hook 2"), (36, "Verse 2"), (52, "Outro")):
            p.markers.append(Marker(int(bar_idx * bar_s), label, "section"))

    p.dirty = False
    return p
