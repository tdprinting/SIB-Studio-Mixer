"""Beat Maker engine: idea -> plan -> stems + mix (+ MIDI & .sibbeat JSON persistence).

A plan is a plain dict (easy to save, rate and re-render):
  title, idea, style, mood, bpm, root, scale, swing, seed, length
  progression (scale degrees), loop_bars, custom_sections (optional)
  drum_events, drum_events_verse, kick_by_bar, kick_by_bar_verse, bass, bass_verse, chords, melody, counter
  sounds {drums, bass, chords, melody, counter}, gains {drums, bass, chords, melody, counter, fx}
  reference (features dict or None)
"""
from __future__ import annotations

from functools import partial
import json
import os
import re
import struct
import tempfile

import numpy as np

from .. import dsp, render_dsp
from ..audio_io import portable_basename
from . import drums as D
from . import sounds as S
from . import reinterpret, country, country_lines, balance, ambience, flow as song_flow, songcraft, after_hours
from . import theory as T
from . import arrangement, phrases, variation, performance, production, rhythm, texture, motion, song_lead
from . import genres, guitar, guitar_solo, rap, voices, singing, refrain, interplay, continuity, production_mix
from . import beat_switch, country_player, recorded_tone, studio_depth, prompt, sub_bass, hi_hats, backbeat
from . import credits, ensemble, pocket_mix, portable_kit
from . import boom_pocket, cadences, chord_palette, country_trap, expression, harmonic_paths, pre_hook, sends, verse_theme
from . import auto_mix, cohesion, finisher, voicings

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]
FLAT = {"Db": 1, "Eb": 3, "Gb": 6, "Ab": 8, "Bb": 10}
PARTS = ["drums", "bass", "chords", "melody", "counter"]
PART_LABEL = {
    "drums": "Drums",
    "bass": "808 / Bass",
    "chords": "Chords",
    "melody": "Melody",
    "counter": "Counter / Arp",
}

SONG_FORM = [
    ("Intro", 4, 0.3, {"chords", "melody"}),
    ("Hook", 8, 1.0, {"drums", "bass", "chords", "melody"}),
    ("Verse", 16, 0.75, {"drums", "bass", "chords"}),
    ("Hook", 8, 1.0, {"drums", "bass", "chords", "melody", "counter"}),
    ("Verse", 16, 0.75, {"drums", "bass", "chords", "melody_soft"}),
    ("Hook", 8, 1.0, {"drums", "bass", "chords", "melody", "counter"}),
    ("Outro", 4, 0.3, {"chords", "melody", "counter"}),
]

SONG_FORMS = {
    "loop": ("4-bar loop", None),
    "loop8": ("8-bar loop (with lift)", [
        ("Loop A", 4, 0.95, {"drums", "bass", "chords", "melody"}),
        ("Loop B", 4, 1.0, {"drums", "bass", "chords", "melody", "counter"}),
    ]),
    "auto_song": ("Full song · Auto", None),
    "song": ("Hook first · 64 bars", SONG_FORM),
    "verse_first": ("Verse first · 72 bars", [
        ("Intro", 4, 0.3, {"chords", "melody"}),
        ("Verse", 16, 0.75, {"drums", "bass", "chords"}),
        ("Hook", 8, 1.0, {"drums", "bass", "chords", "melody", "counter"}),
        ("Verse", 16, 0.75, {"drums", "bass", "chords", "melody_soft"}),
        ("Hook", 8, 1.0, {"drums", "bass", "chords", "melody", "counter"}),
        ("Bridge", 8, 0.5, {"chords", "melody", "counter", "bass"}),
        ("Hook", 8, 1.0, {"drums", "bass", "chords", "melody", "counter"}),
        ("Outro", 4, 0.3, {"chords", "melody"}),
    ]),
    "bridge_switch": ("Pre-hook + bridge · 68 bars", [
        ("Intro", 4, 0.3, {"chords", "melody"}),
        ("Hook", 8, 1.0, {"drums", "bass", "chords", "melody"}),
        ("Verse", 12, 0.75, {"drums", "bass", "chords"}),
        ("Pre-Hook", 4, 0.6, {"chords", "melody_soft", "counter"}),
        ("Hook", 8, 1.0, {"drums", "bass", "chords", "melody", "counter"}),
        ("Verse", 12, 0.75, {"drums", "bass", "chords", "melody_soft"}),
        ("Bridge", 8, 0.45, {"chords", "counter", "bass"}),
        ("Hook", 8, 1.0, {"drums", "bass", "chords", "melody", "counter"}),
        ("Outro", 4, 0.3, {"chords", "melody", "counter"}),
    ]),
    "short": ("Short song · 36 bars", [
        ("Intro", 4, 0.3, {"chords", "melody"}),
        ("Hook", 8, 1.0, {"drums", "bass", "chords", "melody", "counter"}),
        ("Verse", 12, 0.75, {"drums", "bass", "chords"}),
        ("Hook", 8, 1.0, {"drums", "bass", "chords", "melody", "counter"}),
        ("Outro", 4, 0.3, {"chords", "melody"}),
    ]),
}

# One-click producer blueprints for Beat Maker
BEAT_PRESETS = [
    dict(name="Trap · Slow Flood", style="melodic_trap", mood="dark", bpm=132, humanize=32, glide=54,
         progression="auto", flow="float", chord_rhythm="sustain",
         idea="Full atmospheric melodic trap song with clean guitar, Stage 73, deep 808 and a sung refrain"),
    dict(name="Trap · Black Ice", style="trap", mood="dark", bpm=151, humanize=22, glide=62,
         progression="auto", flow="push", chord_rhythm="stabs",
         idea="Full dark hard trap song with grand piano, strings, deep 808, vocal runs, harmonies and chops"),
    dict(name="Rap · Rearview", style="boombap", mood="dark", bpm=88, humanize=39, swing=25,
         progression="auto", flow="swing", chord_rhythm="syncopated",
         idea="Full atmospheric boom bap song with jazz guitar, Stage 73, upright bass and a vocal duet"),
    dict(name="Trap · Dead Air", style="melodic_trap", mood="mysterious", bpm=143, humanize=27, glide=73,
         progression="auto", flow="late", chord_rhythm="broken",
         idea="Full dark melodic trap song with harp, strings, deep 808 and a sung refrain"),
    dict(name="Trap · Rain Check", style="melodic_trap", mood="dark", bpm=134, humanize=38, glide=51,
         progression="auto", flow="float", chord_rhythm="sustain",
         idea="Full atmospheric melodic trap song with clean guitar slides, Stage 73, deep 808 and a sung refrain"),
    dict(name="Trap · Low Ceiling", style="melodic_trap", mood="mysterious", bpm=146, humanize=31, glide=68,
         progression="auto", flow="late", chord_rhythm="broken",
         idea="Full dark melodic trap song with harp, strings, deep 808, vocal runs, harmonies and chops"),
    dict(name="Trap · Exit Signs", style="melodic_trap", mood="dark", bpm=126, humanize=39, glide=48,
         progression="auto", flow="swing", chord_rhythm="auto", swing=14,
         idea="Full dark melodic trap song with grand piano, fingerpicked nylon guitar, deep 808 and a vocal duet"),
    dict(name="Trap · Cross town", style="melodic_trap", mood="dark", bpm=142, humanize=28, glide=58,
         progression="auto", chord_rhythm="sustain",
         idea="Full dark melodic trap song with clean guitar, Stage 73, deep 808 and a vocal duet"),
    dict(name="Rap · Night shift", style="boombap", mood="emotional", bpm=94, humanize=36, swing=23,
         progression="auto", chord_rhythm="auto",
         idea="Full boom bap song with jazz guitar, grand piano, open trumpet and upright bass"),
    dict(name="R&B · Slow fade", style="rnb", mood="dark", bpm=82, humanize=29, glide=46,
         progression="auto", chord_rhythm="sustain",
         idea="Full dark R&B song with clean guitar, Stage 73, deep 808 and a vocal duet"),
    dict(name="Trap · Thin walls", style="melodic_trap", mood="dark", bpm=146, humanize=26, glide=43,
         progression="auto", chord_rhythm="sustain",
         idea="Full dark melodic trap song with grand piano, strings, deep 808 and a vocal duet"),
    dict(name="R&B · Tinted glass", style="rnb", mood="mysterious", bpm=88, humanize=26, glide=41,
         progression="auto", chord_rhythm="sustain",
         idea="Full dark R&B song with nylon guitar, Stage 73, deep 808 and a sung refrain"),
    dict(name="Trap · Last train", style="melodic_trap", mood="dark", bpm=138, humanize=27, glide=45,
         progression="auto", chord_rhythm="sustain",
         idea="Full dark melodic trap song with harp, Stage 73, 808 and a sung refrain"),
    dict(name="R&B · No reply", style="rnb", mood="dark", bpm=78, humanize=24,
         progression="auto", chord_rhythm="sustain",
         idea="Full dark R&B song with clean guitar, strings, deep 808, vocal runs, harmonies and chops"),
    dict(name="R&B · Window seat", style="rnb", mood="mysterious", bpm=82, humanize=23,
         progression="auto", chord_rhythm="sustain",
         idea="Full after hours song with clean guitar, Stage 73, sung answers and deep 808"),
    dict(name="Rap · Side street", style="boombap", mood="emotional", bpm=92, humanize=25,
         progression="auto", chord_rhythm="auto",
         idea="Full soul rap song with jazz guitar, piano and vocal chops"),
    dict(name="Country · Back porch", style="country", mood="happy", bpm=106, humanize=36,
         progression="auto",chord_rhythm="auto",
         idea="Full back porch country song with harmonica, acoustic guitar and fiddle"),
    dict(name="Country · Train beat", style="country", mood="happy", bpm=118, humanize=32,
         idea="Full country song, train beat with strumstick, acoustic guitar and piano"),
    dict(name="Country · Slow dance", style="country", mood="emotional", bpm=88, humanize=42,
         idea="Full country ballad with fiddle, fingerpicked steel-string guitar, piano and upright bass"),
    dict(name="Country · Highway", style="country", mood="happy", bpm=116, humanize=33,
         idea="Full country rock highway song with twang guitar, steel-string guitar, harmonica and electric bass"),
    dict(name="Rap · Chopped keys", style="boombap", mood="emotional", bpm=91, humanize=34,
         idea="Full rap song with open trumpet, FM keys and jazz guitar"),
    dict(name="Trap · Low brass", style="trap", mood="dark", bpm=146, glide=54, humanize=20,
         idea="Full trap song with nylon guitar, French horn, singing glass and 808"),
    dict(name="R&B · Slow sway", style="rnb", mood="romantic", bpm=76, humanize=35,
         idea="Full R&B song with jazz guitar, FM piano and clarinet"),
    dict(name="Guitar · Open road",style="country",mood="happy",bpm=104,humanize=43,
         idea="Full country song, electric guitar solo with bends over acoustic guitar strumming and piano"),
    dict(name="Guitar · Porch light",style="country",mood="happy",bpm=89,humanize=41,
         idea="Full country song with fiddle, fingerpicked nylon guitar and harmonica"),
    dict(name="Rap · Bay lights",style="westcoast",mood="chill",bpm=99,humanize=24,
         idea="Full West Coast rap song, Bay lights"),
    dict(name="Rap · Crate soul",style="boombap",mood="emotional",bpm=91,humanize=35,
         idea="Full boom bap song, crate soul with open trumpet and jazz guitar"),
    dict(name="Trap · Cut time",style="trap",mood="aggressive",bpm=152,humanize=18,glide=38,
         idea="Full technical rap song, cut time with piano and muted strings"),
    dict(name="Trap · Night orbit",style="melodic_trap",mood="mysterious",bpm=144,humanize=33,glide=58,
         idea="Full melodic trap song, night orbit with electric guitar solo, fingerpicked nylon guitar and glass, staged intro"),
    dict(name="Country · Back roads",style="country",mood="happy",bpm=102,humanize=38,
         idea="Full country song with banjo, steel-string guitar strumming and fiddle"),
    dict(name="Trap · After midnight",style="melodic_trap",mood="dark",bpm=136,humanize=27,glide=42,
         idea="Full melodic trap song, space trap with flute, Stage 73, bowed cellos and 808"),
    dict(name="R&B · Rain check",style="rnb",mood="romantic",bpm=78,humanize=32,
         idea="Full song after hours, R&B with harp, Stage 73 and acoustic guitar, 808"),
    dict(name="Trap · Low light",style="melodic_trap",mood="dark",bpm=138,humanize=34,glide=46,
         idea="Full melodic trap song, space trap with hollowbody guitar solo, Stage 73 and bowed cellos, 808"),
    dict(name="Country · County line",style="country",mood="happy",bpm=97,humanize=39,
         idea="Full country song with hollowbody guitar solo, steel-string guitar strumming and fiddle"),
    dict(name="Rap · Harbor lights", style="melodic_trap", mood="dark", bpm=128, humanize=37,
         chord_rhythm="sustain", flow="float", swing=10, glide=38, drive=28,
         idea="Full atmospheric rap instrumental with clean guitar, Stage 73, grand piano and deep 808"),
    dict(name="Trap · Event horizon", style="melodic_trap", mood="mysterious", bpm=146, humanize=31,
         chord_rhythm="broken", flow="late", swing=5, glide=67, drive=43,
         idea="Full psychedelic melodic trap song with glass, strings, deep 808 and a sung refrain"),
    dict(name="Trap · Blacktop", style="trap", mood="dark", bpm=150, humanize=27,
         chord_rhythm="sustain", flow="push", swing=6, glide=58, drive=56,
          idea="Full dark hard trap instrumental with grand piano, cello, glass, 808 bass and fast descending hi-hat rolls"),
    dict(name="Rap · Red eye", style="rnb", mood="dark", bpm=79, humanize=42,
         chord_rhythm="sustain", swing=16, glide=23, drive=24,
         idea="Full after hours instrumental with Stage 73, clean guitar, bowed strings and 808 bass"),
    dict(name="Trap · Parallax", style="melodic_trap", mood="dark", bpm=138, humanize=33,
          chord_rhythm="auto", flow="late", swing=7, glide=72, drive=46,
          idea="Full hazy trap instrumental with flute, fingerpicked nylon guitar, glass and 808 bass"),
    dict(name="Trap · Night glass", style="melodic_trap", mood="mysterious", bpm=144, humanize=34,
         chord_rhythm="sustain", flow="late", swing=4, glide=58, drive=41,
          idea="Full psychedelic trap instrumental with Prism Pluck, chopped Drift Pad, cello and deep 808"),
    dict(name="Trap · Crossfade", style="melodic_trap", mood="dark", bpm=148, humanize=29,
         chord_rhythm="sustain", swing=6, glide=62, drive=43,
          idea="Full psychedelic trap instrumental, eight-bar beat switch to Halo Pad with Silk Lead, Tape Keys, strings and deep 808"),
    dict(name="R&B · Low beams", style="rnb", mood="dark", bpm=82, humanize=38, swing=14,
         chord_rhythm="auto", glide=31, drive=32,
         idea="Full after hours instrumental with Tape Keys, fingerpicked nylon guitar, strings and 808"),
    dict(name="Country · Paper moon", style="country", mood="emotional", bpm=84, humanize=43,
         swing=5, idea="Full country ballad with fiddle, fingerpicked steel-string guitar, upright bass, sung verses and a sung refrain"),
    dict(name="Country · Open fields", style="country", mood="happy", bpm=96, humanize=42,
         swing=9, idea="Full back porch country instrumental with fiddle, acoustic guitar, harmonica and upright bass"),
    dict(name="Country · Red dirt", style="country", mood="happy", bpm=112, humanize=36,
         swing=6, idea="Full highway country rock instrumental with twang guitar, steel-string guitar, piano and electric bass"),
    dict(name="Country · Freight yard", style="country", mood="happy", bpm=118, humanize=39,
         swing=8, idea="Full country train beat with harmonica, steel-string guitar strumming, banjo and upright bass"),
    dict(name="Country · Long way home", style="country", mood="emotional", bpm=81, humanize=46,
         swing=7, idea="Full country ballad instrumental with pedal steel, fingerpicked steel-string guitar, piano and upright bass"),
    dict(name="Rap · Blue hour", style="melodic_trap", mood="dark", bpm=132, humanize=32,
         chord_rhythm="broken", flow="float", swing=11, glide=46, drive=33,
         idea="Full late-night rap with glass, Tape Keys, flute, a deep 808 and a sung hook"),
    dict(name="Country · Westbound", style="country", mood="emotional", bpm=89, humanize=43,
          swing=7, idea="Full country ballad with fiddle, steel-string guitar, pedal steel, upright bass, sung verses and a sung refrain"),
    dict(name="R&B · Still awake", style="rnb", mood="romantic", bpm=76, humanize=39, swing=13,
         chord_rhythm="sustain",
         idea="Full slow R&B song with jazz guitar, Stage 73, warm electric bass and a wordless duet"),
    dict(name="Rap · Side streets", style="melodic_trap", mood="dark", bpm=124, humanize=40,
         chord_rhythm="sustain", flow="swing", swing=23, glide=36, drive=34,
         idea="Full moody melodic rap backing beat with loose swing, chopped Tape Keys, clean guitar, cello and a punchy 808"),
    dict(name="Country · Tin roof", style="country", mood="happy", bpm=100, humanize=35,
         swing=9, idea="Full modern country backing beat with harmonica, fingerpicked steel-string guitar, piano and electric bass"),
    dict(name="Country · Two lanes", style="country", mood="happy", bpm=101, humanize=38,
          swing=4, idea="Full country pop instrumental with clean guitar, steel-string guitar, pedal steel and electric bass"),
    dict(name="Country · Closing time", style="country", mood="happy", bpm=106, humanize=41,
         idea="Full honky-tonk country shuffle instrumental with fiddle, steel-string guitar strumming, piano and upright bass"),
    dict(name="Rap · Violet sky", style="melodic_trap", mood="mysterious", bpm=134, humanize=36,
         chord_rhythm="sustain", flow="float", swing=9, glide=47, drive=33,
         idea="Full atmospheric rap instrumental with harp, Stage 73, Silk Lead, deep round 808, shimmer reverb, triplet hats and a layered hook backbeat"),
    dict(name="R&B · Glass elevator", style="rnb", mood="dark", bpm=77, humanize=41,
         chord_rhythm="sustain", swing=13, glide=35, drive=27,
         idea="Full after hours instrumental with felt piano melody, reversed Halo Pad chords, clean guitar replies and a round 808"),
    dict(name="Trap · High tide", style="melodic_trap", mood="dark", bpm=147, humanize=32,
         chord_rhythm="pulse", swing=5, glide=74, drive=49,
          idea="Full psychedelic trap instrumental, beat switch for the whole second verse to felt piano with Velvet Brass chords, Prism Pluck lead, cello replies, deep sliding 808 and descending hat rolls"),
    dict(name="Country · Gravel drive", style="country", mood="emotional", bpm=138, humanize=36,
         swing=7, drive=38, glide=55, chord_rhythm="auto",
         idea="Country rap instrumental with fiddle lead, steel-string guitar chords, banjo replies, sliding round 808 and triplet hats"),
    dict(name="Country · Daybreak", style="country", mood="emotional", bpm=86, humanize=45,
          swing=6, idea="Full country ballad instrumental with pedal steel melody, felt piano chords, acoustic guitar replies and upright bass"),
    dict(name="Trap · Afterimage", style="melodic_trap", mood="mysterious", bpm=136,
         chord_rhythm="sustain", flow="float", swing=7, humanize=33, drive=39, glide=57,
         idea="Full psychedelic trap instrumental with glass melody, granular Drift Pad chords only in the hooks, clean guitar replies, deep round 808 and descending hat rolls"),
    dict(name="Rap · Night ferry", style="melodic_trap", mood="dark", bpm=128, humanize=38,
         chord_rhythm="broken", flow="late", swing=11, drive=30, glide=41,
         idea="Full late-night rap instrumental with granular Tape Keys, nylon guitar melody, cello replies, deep round 808, leave the verses dry"),
    *[dict(name=p.name, style=p.style, mood=p.mood, bpm=0, idea="Full song, " + p.idea,
           energy=110 if key in ("pressure","switch") else 95, swing=-1, drive=-1,
           glide=-1, humanize=32 if key in ("story","night","coast") else 19)
      for key,p in production.DIRECTIONS.items()],
    dict(name="Metro Dark Trap", style="trap", mood="dark", bpm=142, progression="dark_trap",
         chord_rhythm="sustain", energy=105, swing=-1, drive=55, glide=35, humanize=18,
         idea="dark trap with bells, choir and hard 808s"),
    dict(name="Piano Pain", style="melodic_trap", mood="emotional", bpm=152, progression="pain_melodic",
         chord_rhythm="broken", energy=100, swing=-1, drive=40, glide=25, humanize=25,
         idea="emotional melodic piano trap, rainy night"),
    dict(name="Rage Anthem", style="rage", mood="hype", bpm=148, progression="rage_hype",
         chord_rhythm="pulse", energy=120, swing=0, drive=85, glide=40, humanize=10,
         idea="rage hypertrap supersaw banger with distorted 808s"),
    dict(name="UK Drill", style="drill", mood="dark", bpm=142, progression="drill_tension",
         chord_rhythm="pulse", energy=105, swing=0, drive=65, glide=85, humanize=15,
         idea="dark uk drill with sliding 808s and strings"),
    dict(name="Detroit 192", style="detroit", mood="aggressive", bpm=192, progression="phrygian_menace",
         chord_rhythm="syncopated", energy=115, swing=0, drive=75, glide=20, humanize=12,
         idea="fast detroit piano and organ street banger"),
    dict(name="90s Boom Bap", style="boombap", mood="emotional", bpm=90, progression="sad_piano",
         chord_rhythm="stabs", energy=95, swing=28, drive=20, glide=0, humanize=38,
         idea="90s boom bap with jazzy rhodes and upright bass"),
    dict(name="Late Night Lo-Fi", style="lofi", mood="chill", bpm=78, progression="lofi_jazz",
         chord_rhythm="sustain", energy=80, swing=33, drive=10, glide=0, humanize=45,
         idea="chill dusty lo-fi with rhodes guitar and vinyl"),
    dict(name="Smooth R&B", style="rnb", mood="romantic", bpm=72, progression="rnb_lush",
         chord_rhythm="broken", energy=85, swing=16, drive=25, glide=25, humanize=30,
         idea="romantic late night r&b slow jam with guitar and rhodes"),
    dict(name="Rap · Still here", style="melodic_trap", mood="sad", bpm=126, flow="float",
         emotion="heartbreak", arc="recover", swing=6, humanize=33,
         idea="Late-night rap instrumental, from heartbreak to hope, nylon guitar lead, felt piano chords, round 808"),
    dict(name="Trap · Pressure drop", style="trap", mood="dark", bpm=148, flow="late",
         emotion="tension", arc="release", glide=63, drive=41, humanize=26,
         idea="Atmospheric trap beat, Alloy Bell lead, Drift Pad chords, Vapor Lead replies and descending hat rolls"),
    dict(name="R&B · Let it ring", style="rnb", mood="romantic", bpm=80,
         emotion="longing", arc="build", swing=15, humanize=43,
         idea="Full after hours R&B instrumental with clean electric guitar, Stage 73 and soft vibraphone, open verses"),
    dict(name="Hip-hop · Old photos", style="boombap", mood="emotional", bpm=91,
         emotion="nostalgia", arc="fade", swing=22, humanize=36,
         idea="Full nostalgic boom bap instrumental with jazz guitar lead, upright piano chords and sax replies"),
    dict(name="Country · Dust settles", style="country", mood="emotional", bpm=94,
         emotion="tender", arc="rise", swing=6, humanize=38,
         idea="Country ballad instrumental, fiddle, steel-string acoustic guitar, clean electric guitar and upright bass"),
    dict(name="Trap · Drop Point", style="trap", mood="dark", bpm=157, humanize=24, glide=44,
         flow="late", chord_rhythm="stabs",
         idea="Sparse trap beat with low grand piano melody, bell chords, clean guitar replies, deep 808, double-time hi-hats and Wide Clap drums"),
    dict(name="Rap · Last Signal", style="trap", mood="dark", bpm=138, humanize=29, swing=19,
         flow="swing", chord_rhythm="broken",
         idea="Late-night rap with strings melody, low piano chords, nylon guitar replies, a round 808 and Cross stick drums"),
    dict(name="Country · Dirt road", style="country", mood="emotional", bpm=87, humanize=37, swing=8,
         idea="Slow country ballad with fiddle, fingerpicked acoustic guitar, banjo, upright bass and Brush room drums"),
    dict(name="Trap · Neon highway", style="melodic_trap", mood="emotional", bpm=124, humanize=30, glide=38,
         flow="float", chord_rhythm="sustain",
         idea="Full melodic guitar trap anthem with steel-string acoustic guitar, clean electric guitar, glass and deep 808"),
    dict(name="Pop · Golden hour", style="melodic_trap", mood="happy", bpm=120, humanize=34, swing=12, glide=28,
         flow="swing", chord_rhythm="sustain",
         idea="Full sunlit pop-trap instrumental with clean electric guitar, Stage 73, soft vibraphone and round 808"),
    dict(name="Country · Neon pickup", style="country", mood="happy", bpm=120, humanize=34, swing=6,
         idea="Full country pop song with clean guitar, steel-string guitar, pedal steel, live sticks drums and electric bass"),
    dict(name="Country · Neon two-step", style="country", mood="emotional", bpm=102, humanize=34, swing=6,
         idea="90s country neon moon slow two-step in A major at 102 bpm, chords: A | A | D | D | E | E | A | A, pedal steel lead, strummed steel-string guitar, twang guitar replies, picked bass and live sticks drums"),
    dict(name="Trap · Cold iron", style="trap", mood="dark", bpm=146, humanize=24, glide=35,
         flow="push", chord_rhythm="stabs",
         idea="Full dark trap beat, tubular bells lead, C5 grand chords, cello replies, deep 808 and Night Wire drums"),
    dict(name="Rap · Platform nine", style="boombap", mood="emotional", bpm=92, humanize=36, swing=19,
         flow="swing", chord_rhythm="syncopated",
         idea="Full melodic boom bap beat, bridge electric guitar lead, Wurlitzer chords, piano replies and Dust Cut drums"),
    dict(name="Pop · Open windows", style="pop", mood="happy", bpm=108, humanize=32,
         idea="Full pop song, C5 grand lead, bridge electric guitar chords, handpan replies, picked bass and Flash drums"),
    dict(name="Rap · Palm shadows", style="westcoast", mood="chill", bpm=98, humanize=31, swing=17,
         flow="swing", idea="Full West Coast rap beat with Pianet T, bridge electric guitar, brass, picked bass and Dust Cut drums"),
    dict(name="Trap · Ink water", style="melodic_trap", mood="dark", bpm=130, humanize=27,
         flow="late", idea="Full atmospheric melodic trap beat with handpan, C5 piano, nylon guitar, 808 and Night Wire drums"),
]

# Pre-compiled longest-first word-boundary patterns for instrument role matching
_ROLE_PATTERNS = [
    (re.compile(r"\b" + prompt.player_pattern(w) + (r"s?\b" if not w.endswith("s") else r"\b")), role)
    for w, role in sorted(S.WORD_ROLE.items(), key=lambda kv: -len(kv[0]))
]


def shift_part_octave(plan, part: str, octaves: int):
    """Transpose a melodic part ('melody', 'chords', 'counter', 'bass') by +/- octaves cleanly."""
    if part not in ("melody", "chords", "counter", "bass") or not octaves:
        return dict(plan)
    if (part not in plan.get("edited_parts", ())
            and plan.get("writing") == 1 and plan.get("rhythm")):
        shifts = dict(plan.get("octaves", {}))
        shifts[part] = shifts.get(part, 0) + int(octaves)
        return T.set_octaves(plan, shifts)
    semis = int(octaves) * 12
    p = dict(plan)

    def _shift_list(notes_list):
        shifted = []
        for nt in notes_list or []:
            lst = list(nt)
            lst[2] = T.in_register(int(lst[2]) + semis)
            if len(lst) > 4 and lst[4] is not None:
                lst[4] = T.in_register(int(lst[4]) + semis)
                if lst[4] == lst[2]:
                    lst[4] = None
            shifted.append(tuple(lst))
        return shifted

    p[part] = _shift_list(plan.get(part))
    if part == "bass" and plan.get("bass_verse"):
        p["bass_verse"] = _shift_list(plan.get("bass_verse"))
    return p


# ---------------------------------------------------------------- reading the idea
def parse_idea(text, *, infer_mode=False):
    """Pull style, mood, tempo, key, instruments and energy out of plain words."""
    text, _ = prompt.section_lengths(text)
    text, _ = prompt.hook_breaks(text)
    text, incoming = beat_switch.split_keys(text)
    text, local = prompt.section_requests(text)
    t = " " + text.lower().replace("♯", "#").replace("♭", "b") + " "
    t = motion.keyboard_fx.instrument_text(t)
    t = sends.player_text(motion.granular.instrument_text(motion.resampled_chords.instrument_text(t)))
    out = dict(style=None, mood=None, bpm=None, root=None, scale=None, roles=[], energy=None)
    if incoming:
        out["switch_keys"] = incoming
    if local:
        out["section_parts"] = local
    t, keyboards = prompt.keyboard_text(t)
    t, blocked, omissions = prompt.omissions(t, out)
    for start, (name, shift) in keyboards.items():
        if t.startswith(name, start):
            jobs, _ = prompt.named_players(t, [(start, start+len(name), "piano")])
            out.setdefault("keyboard_ranges", []).append((name, next(iter(jobs), None), shift))
    t = backbeat.style_text(t)
    if blocked:
        out["excluded_sounds"] = sorted(blocked)
    if omissions:
        out["omit_parts"] = sorted(omissions)
    # “Drift Pad” is an instrument. Bare “drift” remains a phonk cue.
    genre_text = re.sub(r"\b(?:drift pad|classic (?:rap )?flow)\b", " ", sub_bass.style_text(hi_hats.style_text(t)))
    for sid, words in D.STYLE_WORDS.items():
        if any(re.search(r"\b" + re.escape(w.strip()) + r"\b", genre_text) for w in words):
            out["style"] = sid
            break
    if out["style"] is None and rap.atmosphere(t):
        out["style"] = "melodic_trap"
    if out["style"] in (None, "trap") and production.color_hint(production.reference_text(t)) == "anthem":
        out["style"] = "melodic_trap"
    if out["style"] is None:
        lane=rap.reference_lane(t)
        if lane and not production.select(t,0):
            out["style"]={"bay":"westcoast","bars":"trap","soul":"boombap","orbit":"melodic_trap"}[lane]
    if out["style"] is None and re.search(r"\b(?:rap|hip[ -]?hop)\b", t):
        route = production.select(t, 0)
        if route in ("night", "haze") or not route and re.search(r"\b(?:808s?|sub[ -]?bass)\b", t):
            out["style"] = "melodic_trap"
        elif not route:
            out["style"] = "boombap"
    best = 0
    for mood, words in T.MOOD_WORDS.items():
        n = sum(1 for w in words if re.search(r"\b" + re.escape(w) + r"\b", t))
        if n > best:
            out["mood"], best = mood, n
    # Explicit BPM wins even if the idea starts with “90s”, “808” or a bar count.
    tempo_text = re.sub(r"\bstage\s+73\b", "stage73", t)
    tempo_text = re.sub(r"\bcp[ -]80\b", "cp80", tempo_text)
    for pattern in (r"\b(\d{2,3}(?:\.\d+)?)\s*(?:bpm|tempo)\b",
                    r"\b(?:bpm|tempo)\s*[:=]?\s*(\d{2,3}(?:\.\d+)?)\b",
                    r"\b(\d{2,3})\b(?!\s*(?:bars?|hz|steps?)\b)"):
        values = [float(x) for x in re.findall(pattern, tempo_text) if 40 <= float(x) <= 220]
        if values:
            out["bpm"] = values[0]
            break

    out["root"], out["scale"] = prompt.key(t, default_mode=None if infer_mode else "minor")

    # Match longest multi-word / compound instrument tokens first (e.g. "cowbell" before "bell",
    # "electric piano" before "piano") and mask consumed spans so substrings don't double-match.
    hits = []
    # "Lead" describes the performer here. Only a standalone lead request
    # (or an explicit synth lead) should spend a slot on a synthesizer.
    masked = re.sub(r"\b(?:no|without(?: a)?) lead\b|\blead(?= (?:female |male |electric |acoustic |clean )*"
                    r"(?:vocals?|voices?|singers?|guitars?|fiddle|banjo|piano|harmonica|"
                    r"(?:pedal|lap)[ -]steel|in the verses?)\b)",
                    lambda match: " " * len(match[0]), t)
    for rx, role in _ROLE_PATTERNS:
        # A second mention can explicitly assign the same player another
        # part. Keep three jobs and mask every compound before its noun.
        found = False
        for i, match in enumerate(rx.finditer(masked)):
            if i == 3:
                break
            hits.append((*match.span(), role))
            found = True
        if found:
            masked = rx.sub(lambda m: " " * len(m[0]), masked)
    hits.sort(key=lambda h: h[0])
    jobs, descriptors = prompt.named_players(t, hits)
    if jobs:
        out["players"] = jobs
    for start, _, role in hits:
        if start in descriptors and role == "synth":
            continue
        if role != "bass_only" and role not in out["roles"]:
            out["roles"].append(role)
    if "choir" in out["roles"] and voices.omit_choir(t):
        out["roles"].remove("choir")
    if "pedalsteel" in out["roles"] and not out["style"] and not production.select(t, 0):
        out["style"] = "country"

    # A direction like "low-energy beat with hard drums" describes the
    # performance first. A bare mention of energy says nothing about its level.
    if re.search(r"\b(?:low(?:er)?|little|less|no|soft|calm|relaxed|mellow|gentle)[ -]+energy\b", genre_text):
        out["energy"] = "low"
    elif re.search(r"\b(?:(?:high(?:er)?|more|full|big|intense)[ -]+energy|energetic|"
                   r"hard(?:[ -]hitting)?|aggressive|banger|hype|bouncy|crazy)\b", genre_text):
        out["energy"] = "high"
    elif re.search(r"\b(?:soft|chill|mellow|calm|slow|laid[ -]back|relaxed|smooth)\b", genre_text):
        out["energy"] = "low"
    return out


def describe(plan, *, show_band=True):
    form_name = SONG_FORMS.get(plan.get("length", "loop"), ("Loop",))[0].split(" (")[0]
    if plan.get("custom_sections"):
        form_name = "Custom arrangement"
    genre = D.STYLES[plan["style"]]["name"]
    if show_band:
        feel = country.enabled(plan)
        if feel in country.TEMPOS and (plan.get("design") or {}).get("country_performance") == 1:
            label = country.FEELS[feel]
            genre = label if label.startswith("Country") else "Country · " + label
        elif feel == "shuffle":
            genre = "Country shuffle"
        elif country_trap.active(plan):
            genre = "Country trap"
    emotion, _ = expression.settings(plan)
    feeling = expression.EMOTIONS[emotion] if emotion != "plain" else plan["mood"]
    return (f"{genre} · {feeling} · {plan['bpm']:g} BPM · "
            f"{T.key_name(plan['root'], plan['scale'])} · {form_name}")


# ---------------------------------------------------------------- planning
def suggested_length(idea, *, style=None):
    text, counts = prompt.section_lengths(prompt.length_text(hi_hats.timing_text(idea)))
    if re.search(r"\b(?:8|eight)[ -]bar(?:s)?\b", text):
        return "loop8"
    if re.search(r"\b(?:loop|(?:4|four)[ -]bar(?:s)?)\b", text):
        return "loop"
    if counts or prompt.verse_count(text) or prompt.section_requests(text)[1]:
        return "auto_song"
    for phrase, form in (("verse first", "verse_first"), ("hook first", "song"),
                         ("short song", "short"), ("pre hook", "bridge_switch")):
        if phrase in text.replace("-", " "):
            return form
    if style == "country" or verse_theme.explicit(text) or prompt.hook_breaks(text)[1]:
        return "auto_song"
    if rap.full_beat(text) or (re.search(r"\b(?:r&b|rnb|r and b|rhythm and blues|neo[ -]soul)\b", text)
                               and re.search(r"\b(?:instrumentals?|beats?(?![ -]switch))\b", text)):
        return "auto_song"
    return "auto_song" if (re.search(r"\b(song|full arrangement|full (?:[\w-]+ ){0,4}(?:beat|instrumental)|intro|bridge|country|nashville|americana|bluegrass|honky[ -]tonk|western swing|texas shuffle|guitar solo|(?:pedal|lap)[ -]steel)\b", text)
                             or production.select(text,0) or rap.reference_lane(text) or voices.backing(text)
                            or rap.atmosphere(text)) else "loop"


def make_plan(idea="", style=None, mood=None, bpm=None, root=None, scale=None, length=None, seed=None,
              reference=None, use_ref_tempo=True, brain=None, sounds=None, keep=None, vocal_pocket=True,
              progression=None, swing=None, energy=None, humanize=0.2, glide=None, bass_drive=None,
              chord_rhythm=None, part_gains=None, chord_qualities=None, transitions=None, custom_sections=None,
              palette="session", direction=None, sketch=None, density="balanced", environment="auto", flow=None,
              beat_vocals=None, emotion=None, arc=None, theme_id=None, theme_mode="replay",
              focused=False, preset_comp=False, country_feel=None, mix_pass=False, director_session=None):
    """Plan a new beat. reference: features from reference.analyse (keeps its feel).
    keep: an old plan whose parts not being re-rolled are kept (see reroll()).
    Use workstation.compose for the current desktop and mobile creation defaults.
    The low-level score builder preserves its traditional bus balance unless
    mix_pass is requested. Both creation screens request it for new takes.
    """
    import random
    theme = None
    if theme_id:
        from . import songbook
        if reference or sketch:
            raise ValueError("Choose the Songbook or your recording as the source for this beat.")
        theme = songbook.get(theme_id)
        if not progression or progression == "auto":
            progression = list(theme["degrees"])
            chord_qualities = chord_qualities or ["triad"] * len(progression)
        if not length and not re.search(r"\b(?:loop|bars?)\b", idea or "", re.I):
            length = "auto_song"
    rebuild = bool(sketch and sketch.player and not sketch.recording)
    explore = progression == "explore"
    if explore:
        progression = None
    # Country's two writers generate editable chords. Unlike a named
    # sequence they leave the verse and bridge free to change harmony.
    changes = None
    if isinstance(progression, str) and progression in country.CHANGES:
        changes, progression = progression, None
        if not (reference or sketch or keep):
            style = style or "country"
            if style != "country":
                raise ValueError("Choose Country or Auto style to use country chord changes.")
    infer = not progression or progression=="auto"
    use_chart = infer and not (reference or sketch or keep)
    written_idea = idea
    idea, incoming = beat_switch.split_keys(idea)
    length_idea = idea
    idea, section_lengths = prompt.section_lengths(idea)
    verses = prompt.verse_count(idea)
    idea, requested_breaks = prompt.hook_breaks(idea)
    direction_text, chart = chord_palette.split(idea, validate=use_chart)
    if not use_chart:
        chart = ()
    if not length:
        # An empty idea with Country selected is still a song request.
        # Written loop lengths and imported performances keep their form.
        auto_style = style if focused and not (keep or reference or sketch or theme) else None
        length = suggested_length(length_idea, style=auto_style)
        if chart and len(chart) > 4 and length == "loop":
            length = "loop8"
        if (sketch and sketch.support and length=="loop" and
                not re.search(r"\b(?:loop|(?:4|four)[ -]bars?)\b",idea or "",re.I)):
            length = "auto_song"
    seed = seed if seed is not None else random.randrange(1, 10 ** 9)
    rng = T.new_rng(seed)
    if (director_session and length == "auto_song" and not (reference or sketch or keep or theme)
            and density != "original"):
        direction_text = director_session.casting_text(direction_text)
    p = parse_idea(direction_text, infer_mode=bool(chart))
    if theme:
        if length == "loop" and len(theme["degrees"]) > 4:
            length = "loop8"
        root = root if root is not None else p["root"] if p["root"] is not None else theme["key"]
        scale = scale or p["scale"] or songbook.source_scale(theme)
        default_style, sounds = songbook.defaults(
            theme, theme_mode, seed, p, sounds, palette in ("session", "acoustic") and S.session.installed(),
            root=root, scale=scale, style=style or p["style"])
        style = style or p["style"] or default_style
        bpm = bpm if bpm is not None else p["bpm"] or theme["bpm"]
        if theme_id == "elise" and swing is None:
            swing = 0.  # the printed 3/8 has already been mapped to triplets
    if p.get("section_parts"):
        idea, _ = prompt.section_requests(idea)
        direction_text, _ = prompt.section_requests(direction_text)
    auto_keys = not p["roles"] and "chords" not in (sounds or {})
    expressive = None
    if not (reference or sketch or keep) and density != "original" and (sounds or {}).get("drums") != "kit:ref":
        expressive = expression.request(direction_text, emotion, arc)
    vocal = voices.request(idea) if not (reference or keep or p.get("no_voice")) else None
    # None keeps prompt-driven casting for older callers. A UI choice wins over presets.
    if beat_vocals is False:
        vocal = None
    elif beat_vocals is True and not vocal:
        vocal = "refrain"
    if vocal or beat_vocals is False:
        p["roles"] = [name for name in p["roles"] if name!="choir"]
    if sketch:
        from . import sketching
        bpm = sketch.bpm
        if sketch.bars>4 and length=="loop":
            length = "loop8"
        if sketch.melody:
            root,scale = sketching.key_for(sketch,root if root is not None else p["root"],scale or p["scale"])
            if not progression or progression=="auto":
                progression = sketching.harmonize(sketch,root,scale)
    ref = reference or {}
    if not (keep or ref or sketch) and palette == "session" and S.session.installed():
        if kit := ensemble.kit_request(idea):
            sounds = {"drums": "kit:"+kit, **(sounds or {})}
        if S.session.PICKED_BASS.search(idea or "") and "live:pickbass" not in p.get("excluded_sounds", ()):
            sounds = {"bass": "live:pickbass", **(sounds or {})}
    locked_sounds = set(sounds or ())
    blocked = () if keep or ref or sketch else p.get("excluded_sounds", ())
    by_part = None if keep or ref or sketch else p.get("excluded_players")
    acoustic = palette == "acoustic" or ((style or p["style"]) == "country" and not (keep or ref or sketch)
                                         and bool(re.search(r"\bacoustic[ -]only\b", idea or "", re.I)))
    if ("synth:808" in blocked and "bass" not in locked_sounds
            and not re.search(r"\b(?:upright|acoustic|double|electric|fingered|live) bass\b", idea or "", re.I)):
        live = palette in ("session", "acoustic") and S.session.installed()
        upright = acoustic and (style or p["style"]) == "country"
        sounds = dict(sounds or {}, bass=("live:upright" if upright else "live:bass") if live else "synth:round")
    # A band choice changes the writing and the tempo, without adding
    # words to the artist's idea. Imported performances keep their clock.
    chosen_band = None
    if (country_feel not in (None, "", "auto") and (style or p["style"]) == "country"
            and not (keep or theme or sketch or ref) and density != "original"
            and (sounds or {}).get("drums") != "kit:ref"):
        if country_feel not in country.TEMPOS:
            raise ValueError("Choose a country feel from the list.")
        chosen_band = country_feel
        direction, flow = None, "auto"
    direction = direction or (None if (style or p["style"]) == "country" else production.select(idea, seed))
    profile = production.DIRECTIONS.get(direction)
    style = style or p["style"] or ref.get("style") or (profile.style if profile else _style_from_mood(mood or p["mood"], rng))
    if style not in D.STYLES:
        style = "trap"
    if sketch and sketch.doubles and infer and not ref:
        progression = reinterpret.reharmonize(sketch,root,scale,progression,style)
    st = D.STYLES[style]
    auto_country = (style == "country" and not (sketch or ref) and (sounds or {}).get("drums") != "kit:ref"
                    and density != "original")
    if chosen_band:
        shuffle = chosen_band == "shuffle"
        crossover = chosen_band == "trap"
        radio = chosen_band == "radio"
    else:
        shuffle = auto_country and (country.enabled(keep) == "shuffle" if keep else country.shuffle_request(idea))
        crossover = (auto_country and not shuffle and not direction
                     and (country_trap.active(keep) if keep else country_trap.request(direction_text)))
        radio = (auto_country and not crossover
                 and (country.enabled(keep) == "radio" if keep else country.radio_request(idea)))
    free_band = (focused and auto_country and flow in (None, "", "auto") and not (
        chosen_band or shuffle or crossover or radio or p["roles"] or keep or theme or direction or custom_sections))
    if free_band:
        mood_hint = mood or p["mood"] or (expressive and expression.COLORS[expressive["emotion"]].mood)
        chosen_band = country.automatic(idea, seed, bpm if bpm is not None else p["bpm"], mood_hint, swing)
        shuffle, radio = chosen_band == "shuffle", chosen_band == "radio"
    if auto_country:
        changes = ((keep.get("design") or {}).get("country_changes") if keep else
                   changes or country.changes_request(direction_text))
    else:
        changes = None
    rap_plan = None if ref else rap.design(idea,style,direction,seed)
    atmosphere = (rap.atmosphere(idea or "") if not (keep or ref or sketch or direction)
                  and style in ("trap", "melodic_trap") else None)
    directed_rap = direction in ("night", "haze") and rap_plan and style in ("trap", "melodic_trap")
    if flow in (None, "auto") and not (ref or sketch or keep):
        flow = prompt.groove(idea) or flow
    if keep:
        flow = song_flow.mode(keep)
    elif directed_rap and flow in (None, "auto"):
        flow = "late" if direction == "haze" and seed % 4 else "float"
    elif atmosphere and flow in (None, "auto"):
        # A few alternate pockets keep Auto Producer's auditions distinct
        # without giving both moods the same generic groove at the same seed.
        alternate = {"float": "swing", "late": "float"}[atmosphere]
        if re.search(r"\batmospheric (?:melodic )?trap\b", idea or "", re.I):
            alternate = "swing"
        flow = alternate if flow == "auto" and seed % 4 == 0 else atmosphere
    elif (rap_plan or {}).get("color") and flow in (None, "auto") and not (keep or ref or sketch or direction):
        flow = production.color_flow(rap_plan)
    elif flow is None and (re.search(r"\b(atmospheric|dark rap|dark trap)\b", idea or "", re.I)
                            or not (ref or sketch) and (voices.backing(idea) or verse_theme.explicit(idea)
                                or rap.full_beat(idea) or section_lengths or verses
                                or re.search(r"\b(?:808s?|sub[ -]?bass)\b", idea or "", re.I)
                                 and (any(sub_bass.request(idea)) or sub_bass.glide_amount(idea) is not None
                                      or sub_bass.pickup_request(idea) is not None))):
        flow = "auto"
    feel = None if sketch or (direction and not directed_rap) else song_flow.choose(rap_plan, flow, style, seed)
    if feel:
        rap_plan["flow"] = feel
        if (rap_plan["lane"] == "orbit" and density != "original" and not (keep or ref or sketch)
                and (sounds or {}).get("drums") != "kit:ref" and (scene := rap.scene(idea, direction))):
            rap_plan["scene"] = scene
    guitarist = None if ref else guitar.settings(idea,seed,chord_rhythm)
    if guitarist and p.get("no_solo") and not (keep or sketch):
        guitarist["solo"] = "off"
    color = expression.COLORS[expressive["emotion"]] if expressive else None
    is_anthem = (rap_plan or {}).get("color") == "anthem"
    mood_explicit = bool(mood or p["mood"] or color)
    mood = mood or p["mood"] or (color and color.mood) or (
        "emotional" if is_anthem else "dark" if direction == "night" else profile.mood if profile else
        "emotional" if crossover and seed % 3 else st["mood"])
    suggestions = brain.suggestions(style, mood, seed) if brain else {}
    if bpm is None:
        bpm = p["bpm"]
    if bpm is None and ref and use_ref_tempo:
        # A captured kit may have no reliable tempo. Use the style range
        # unless a tempo was actually supplied by the analysis.
        bpm = ref.get("bpm")
    if bpm is None:
        lo, hi = profile.tempos if profile and profile.style == style else st["bpm"]
        country_tempo = country.tempos(idea or "", radio=radio) if style == "country" and not (ref or sketch) else None
        if chosen_band or crossover:
            country_tempo = country.TEMPOS[chosen_band or "trap"]
        if country_tempo:
            lo, hi = country_tempo
        elif atmosphere:
            lo, hi = (120, 136) if atmosphere == "float" else (136, 154)
        elif directed_rap and direction == "night":
            lo, hi = 120, 136
        elif (rap_plan or {}).get("color") and not (keep or ref or sketch or direction):
            lo, hi = production.COLORS[rap_plan["color"]].tempos
        bpm = expression.tempo(rng.randint(lo, hi), lo, hi, expressive)
        learned = suggestions.get("bpm")
        if learned and not profile and lo <= learned <= hi:
            bpm = float(learned)
    mood_scale = T.MOODS.get(mood, T.MOODS["dark"])[0]
    steady = rap.steady({"rap":rap_plan})
    if (steady or feel) and mood_scale=="harmonic minor":
        mood_scale="minor"
    if chart:
        if len(chart) > 4 and length == "loop":
            raise ValueError("Choose an eight-bar loop or a song to play all eight chords.")
        # A bare 'in G' gives the root. Let the chart settle the mode.
        root, scale, progression, colors = chord_palette.resolve(
            chart, p["root"] if root is None else root, (scale or p["scale"] or "").lower(), preferred=mood_scale)
        chord_qualities = chord_qualities or colors
        infer = False
    if root is None:
        root = p["root"] if p["root"] is not None else (ref.get("root") if ref and use_ref_tempo else None)
    automatic_key = root is None
    if automatic_key:
        root = rng.choice([0, 2, 4, 7, 9] if style=="country" else [0, 1, 2, 3, 5, 6, 7, 8, 9, 10, 11])
    scale = (scale or p["scale"] or (ref.get("scale") if ref and use_ref_tempo else None) or (
        ("major" if seed % 2 == 0 else "minor") if is_anthem and (not mood_explicit or mood == "emotional")
        else mood_scale)).lower()
    if scale not in T.SCALES:
        raise ValueError(f"Beat Maker does not support the {scale} scale. Choose a major or minor key.")
    if not 40 <= float(bpm) <= 220:
        raise ValueError("Choose a tempo between 40 and 220 BPM or leave tempo on auto.")
    if (director_session and infer and not (ref or sketch or changes or explore or is_anthem or
            direction == "switch" or keep or chord_qualities)):
        if change := director_session.harmony(style, bpm, scale, seed, length, suggestions):
            progression, chord_qualities = change
            infer = False
    if swing is None:
        swing = ref.get("swing", st["swing"]) if ref else st["swing"]
        if radio:
            swing = .04
        if feel == "swing":
            swing = max(.14, swing)
        if not (ref or sketch or keep) and prompt.straight(idea):
            swing = 0.
        elif shuffle:
            swing = 1/3
        elif brain and not ref:
            s2 = brain.style_stats(style).get("swing")
            if s2 is not None:
                c = brain.confidence(style)
                swing = (1 - c) * swing + c * s2
    swing = float(max(0.0, min(0.45, swing)))
    # grids: template + reference + learned
    kit_style = "melodic_trap" if crossover else style
    grids = D.STYLES[kit_style]["grids"]
    if ref.get("grids"):
        grids = D.blend_grids(grids, ref["grids"], 0.6)
    if brain:
        grids = D.blend_grids(grids, brain.grids(style), brain.confidence(style))
    design = variation.design(seed, style, scale, mood)
    if free_band and chosen_band:
        design["auto_country_band"] = 1
    if expressive:
        design["expression"] = expressive
    if shuffle:
        design["swing_division"] = 8
    switching = (direction == "switch" and style in ("trap", "melodic_trap")
                 and (not rap_plan or rap_plan["lane"] == "orbit")
                 and not (ref or sketch) and (sounds or {}).get("drums") != "kit:ref"
                 and (not keep or beat_switch.supported(keep)))
    if switching:
        design["switch_phrasing"] = 1
    # A slow R&B take can have a live bass and its own form. Give the
    # players the same space as After hours without imposing that casting.
    night = (style == "rnb" and (direction == "night" or not direction and bpm <= 96)
             and not (ref or sketch) and (sounds or {}).get("drums") != "kit:ref"
             and (not keep or (keep.get("design") or {}).get("night_pocket") == 1))
    if night:
        design["night_pocket"] = 1
        if density != "original" and not (keep or custom_sections):
            design["night_resolution"] = 1
        if (not direction and length == "auto_song" and not (keep or custom_sections or rap_plan)
                and density != "original"):
            arrangement.rnb_opening(design, bpm)
    if ((feel or night or switching) and density != "original" and not (ref or sketch or custom_sections)
            and (sounds or {}).get("drums") != "kit:ref" and not keep):
        design["line_spacing"] = 1
    if not (keep or ref or sketch or switching) and density != "original" and (sounds or {}).get("drums") != "kit:ref":
        design["musical_cohesion"] = 1
        design["studio_mix"] = 1
        design["studio_finisher"] = 1
    elif keep and (keep.get("design") or {}).get("musical_cohesion") == 1 and density != "original" and not switching:
        design["musical_cohesion"] = 1
        if (keep.get("design") or {}).get("studio_mix") == 1:
            design["studio_mix"] = 1
        if (keep.get("design") or {}).get("studio_finisher") == 1:
            design["studio_finisher"] = 1
    # The new mix reads the performed tracks, independently of who wrote
    # their notes. A hummed line, a reference kit and a beat switch can all
    # use it without enabling a different composition or rewriting a take.
    if density != "original" and (auto_mix.supported(keep) if keep else mix_pass):
        design["studio_finisher"] = 1
        design["mix_pass"] = 1
        if not keep or (keep.get("design") or {}).get("session_mix") == 1:
            design["session_mix"] = 1
    if not (keep or ref or sketch) and p.get("omit_parts"):
        design["omit_parts"] = p["omit_parts"]
        design["reduced_band"] = 1
    if not (keep or ref or sketch) and p.get("section_parts"):
        design["section_parts"] = p["section_parts"]
        # An explicit kit reduction cannot restore an excluded drum. Some
        # global exclusions become Sounds menu choices later in this pass.
        omitted_hits = set(p.get("omit_hits", ()))
        if p.get("no_hats"):
            omitted_hits.update(("hat", "openhat", "pedal"))
        if p.get("no_backbeat"):
            omitted_hits.update(balance.BACK)
        if omitted_hits:
            design["section_parts"] = [
                dict(rule, omit_hits=sorted(omitted_hits.intersection(rule["only_hits"])))
                if omitted_hits.intersection(rule.get("only_hits", ())) else rule
                for rule in design["section_parts"]]
    if not (keep or ref or sketch) and p.get("omit_hits"):
        design["omit_hits"] = p["omit_hits"]
    treatment = production.treatment(kit_style, direction, seed)
    if profile:
        design["feel"] = profile.feel
        design["chord_rhythm"] = rng.choice(profile.rhythms.split())
    # progression: explicit list, named preset key, or mood/brain pick
    prog = learned_prog = None
    country_band = chosen_band
    if isinstance(progression, (list, tuple)) and len(progression) >= 2:
        prog = [int(d) for d in progression[:8]]
    elif isinstance(progression, str) and progression in T.NAMED_PROGRESSIONS and T.NAMED_PROGRESSIONS[progression][1]:
        prog = list(T.NAMED_PROGRESSIONS[progression][1])
    if prog is None:
        prog = T.pick_progression(mood, rng)
        learned_prog = suggestions.get("progression") if not (changes or ref or sketch or explore) else None
        if learned_prog:
            prog = learned_prog
        else:
            prog = variation.harmony(prog, scale, seed)
        if ref.get("progression") and rng.random() < 0.25:
            prog = list(ref["progression"])
        elif feel and not learned_prog and scale == "minor" and length != "loop":
            prog = song_flow.harmony(feel, seed)
        elif is_anthem and infer and not ref and not learned_prog and not chart:
            prog = rap.anthem_progression(scale, seed, bars=8 if length != "loop" else 4)
        elif steady and not learned_prog:
            prog = rap.vamp(scale,seed)
        elif direction and not ref and not learned_prog:
            prog = production.vamp(prog,direction,seed)
        elif style=="country" and not ref and not learned_prog:
            wants_90s_prog = bool(re.search(r"\b(?:90s country|neon moon|two[ -]step|classic country)\b", idea or "", re.I))
            if wants_90s_prog and scale == "major" and not custom_sections and length != "loop":
                # Classic 90s Brooks & Dunn / Alan Jackson slow two-step progression
                prog = list(([0, 0, 3, 3, 4, 4, 0, 0], [0, 0, 4, 4, 3, 4, 3, 0])[seed % 2])
            else:
                prog = list(rng.choice(((0,3,0,4), (0,4,5,3), (0,0,3,4), (0,5,3,4), (3,0,4,0))
                                        if scale=="major" else ((0,5,2,6), (0,6,5,6), (0,3,5,4))))
                modal_country = scale in chord_palette.MODAL_TURNS and not custom_sections
                if changes and not chord_qualities and (scale in ("major", "minor") or modal_country):
                    design["country_changes"] = changes
                if (auto_country and changes != "country_classic" and not chord_qualities
                        and (scale in ("major", "minor") or modal_country)
                        and (not keep or (keep.get("design") or {}).get("country_harmony") == 1)):
                    # Use the same band for the chart and the performance. A
                    # reroll keeps the band's feel even if the new seed would
                    # ordinarily select a different drummer.
                    band_plan = dict(idea=idea, seed=seed, style=style, bpm=bpm)
                    country_band = country_band or (country.enabled(keep) if keep else "trap" if crossover else
                                    "shuffle" if shuffle else "radio" if radio else
                                    country.feel(band_plan, genres.choose(band_plan, chord_rhythm)["train"]))
                    design["country_harmony"] = 1
                    if modal_country:
                        design["modal_turns"] = 1
                    bars = (keep or {}).get("loop_bars", 4 if length == "loop" else 8)
                    prog = country.chorus(prog, scale, seed, idea or "", radio=radio, band=country_band, bars=bars,
                                          turnaround=changes == "country_turn")
                elif not sketch and length != "loop" and density != "original" and (not keep or songcraft.active(keep)):
                    prog = country.chorus(prog, scale, seed, idea or "", radio=radio)
        if (night and not (learned_prog or chord_qualities) and density != "original"
                and length != "loop" and (not keep or keep["loop_bars"] == 8)):
            prog = after_hours.harmony(prog, scale, seed)
        if (scale in chord_palette.MODAL_TURNS and (feel or night or switching) and infer
                and style in ("trap", "melodic_trap", "rnb") and density != "original"
                and not (learned_prog or chord_qualities or ref or sketch)
                and (sounds or {}).get("drums") != "kit:ref"
                and (not keep or (keep.get("design") or {}).get("modal_turns") == 1)):
            prog = chord_palette.modal_vamp(scale, prog, seed)
            design["modal_turns"] = 1
        if (switching and infer and density != "original" and not (learned_prog or chord_qualities)
                and (not keep or (keep.get("design") or {}).get("switch_vamp") == 1)):
            prog = beat_switch.vamp(scale, prog, seed)
            design["switch_vamp"] = 1
    # An expanded four-bar take still has four source bars. A reroll must
    # not silently change the cycle length of all the parts being kept.
    loop_bars = (keep or {}).get("loop_bars", 4 if length == "loop" else 8)
    if ((explore or expressive) and use_chart and infer
            and not (learned_prog or chord_qualities or custom_sections)
            and density != "original" and direction != "switch" and flow != "classic"
            and (rap_plan or {}).get("phrasing") != 1 and (sounds or {}).get("drums") != "kit:ref"):
        choices = [harmonic_paths.write(style, scale, seed+i*7919, bars=loop_bars, mood=mood,
                                        feel=feel, lane=(rap_plan or {}).get("lane"))
                   for i in range(5 if expressive else 1)]
        if choices[0]:
            prog = min(choices, key=lambda path: expression.harmony_cost(path, scale, expressive))
            design["harmonic_paths"] = 1
    # A new automatic take can share one written phrase across the band.
    # Preserve a literal chart, a named progression, an imported performance
    # and the special writer for a deliberate mid-song beat switch.
    focused = (focused and density in ("open", "balanced") and style in song_lead.STYLES
               and not (ref or keep or theme or sketch or custom_sections or switching)
               and flow != "classic" and (sounds or {}).get("drums") != "kit:ref"
               and (rap_plan or {}).get("phrasing") != 1)
    reroll_harmony = (keep and "chords" not in keep.get("_keep_parts", ())
                      and song_lead.active(keep))
    free_harmony = ((focused or reroll_harmony) and infer and not (
        learned_prog or chart or chord_qualities or explore or design.get("harmonic_paths")
        or design.get("modal_turns") or is_anthem))
    period = free_harmony and (focused or (keep.get("design") or {}).get("period") == 1)
    if free_harmony:
        prog = song_lead.harmony(prog, style, scale, mood, seed, loop_bars, feel)
        if period:
            prog = harmonic_paths.period(prog, style, scale, mood, seed, loop_bars, feel)
    if energy is None:
        energy_val = {"low": 0.8, "high": 1.16}.get(p["energy"], 1.0)
    else:
        energy_val = float(max(0.4, min(1.3, energy)))
    hum_val = float(max(0.0, min(1.0, humanize if humanize is not None else 0.2)))
    asked_slide = False
    if (glide is None and not (keep or ref or sketch) and kit_style in ("trap", "melodic_trap", "rnb", "drill")
            and "synth:808" not in blocked and palette != "acoustic"):
        glide = sub_bass.glide_amount(idea)
        asked_slide = bool(glide)
    glide_val = float(D.STYLES[kit_style].get("glide", 0.3) if glide is None else max(0.0, min(1.0, glide)))
    drive_val = (0.75 if st.get("distort808") else 0.35) if bass_drive is None else float(max(0.0, min(1.0, bass_drive)))
    crhythm = chord_rhythm if chord_rhythm and chord_rhythm != "auto" else design["chord_rhythm"]
    if theme and (not chord_rhythm or chord_rhythm == "auto"):
        # Set the written grid without disabling the guitarist's automatic
        # fretting. A named rhythm, in contrast, belongs to the user.
        crhythm = "sustain" if len(theme["notes"]) > 30 else "syncopated"
        design["theme_accompaniment"] = 1
    chord_sound = (sounds or {}).get("chords")
    written_player = p.get("players", {}).get("chords")
    tine = chord_sound=="live:stage73" or (not chord_sound and
           (written_player == "stage73" if written_player else p["roles"][1:2]==["stage73"]))
    quality = "7th" if steady and tine else "triad" if steady else "auto"
    c_quals = list(chord_qualities) if chord_qualities else [quality] * len(prog)
    if feel and not chord_qualities and infer and scale == "minor":
        c_quals = song_flow.colors(feel, prog)
    if (not chord_qualities and infer and not (ref or sketch or learned_prog)
            and (feel or night or direction == "night" or switching or design.get("harmonic_paths"))
            and density != "original"):
        c_quals = songcraft.chord_colors(style, scale, prog, c_quals)
    if (not chord_qualities and not (ref or sketch) and density != "original"
            and (sounds or {}).get("drums") != "kit:ref"
            and (not keep or (keep.get("design") or {}).get("palette_harmony") == 1)):
        wanted, blocked_colors = chord_palette.requests(direction_text)
        western = country_band == "shuffle"
        automatic = infer and not learned_prog and (
            night or radio or country_band == "brushes"
            or feel in ("late", "swing", "float") and style in ("trap", "melodic_trap"))
        if wanted or blocked_colors or automatic or western:
            design["palette_harmony"] = 1
            if wanted:
                design["chord_request"] = wanted
            if blocked_colors:
                design["omit_colors"] = sorted(blocked_colors)
            c_quals = chord_palette.arrange(style, scale, prog, c_quals, seed, wanted, blocked_colors,
                                            automatic=automatic)
            if western and not wanted and scale in ("major", "minor"):
                c_quals = country.shuffle_colors(prog, c_quals, blocked_colors, minor=scale == "minor")

    if free_harmony and not (design.get("chord_request") or design.get("omit_colors")):
        c_quals = song_lead.colors(prog, c_quals, style, mood, seed, scale)
        if period and mood not in ("aggressive", "hype"):
            c_quals = harmonic_paths.resolve_colors(prog, c_quals, style, scale, seed)
    if (is_anthem and infer and not (learned_prog or chart or chord_qualities)
            and density != "original" and not (ref or sketch)):
        anthem_palette = ("add9", "7th", "sus2", "triad")
        c_quals = [anthem_palette[(seed + idx) % len(anthem_palette)] for idx in range(len(prog))]

    # Apply this after every automatic writer, including a named sequence
    # with no chord colors specified. Never rewrite the user's extensions.
    if focused:
        design["voice_leading"] = 1
        # Keep the short Classic loops on the bow and damper they
        # were written for. The new band is available in Director loops.
        if (length == "auto_song" or director_session is not None) and (
                not keep or (keep.get("design") or {}).get("session_touch") == 1):
            design["session_touch"] = 1
        if style in ("trap", "melodic_trap", "boombap", "westcoast", "drill") and length == "auto_song":
            design["session_phrasing"] = 1
        if style in ("trap", "melodic_trap"):
            design["session_groove"] = 1
        if style == "country" and infer and not (learned_prog or chart or chord_qualities or changes):
            design["country_walk"] = 1
    if (design.get("voice_leading") == 1 or reroll_harmony and keep["design"].get("voice_leading") == 1):
        if not (learned_prog or chart or chord_qualities or design.get("chord_request")
                or design.get("omit_colors")):
            if focused and scale == "harmonic minor":
                design["minor_resolution"] = 2 if seed % 5 == 2 else 1
            choice = (keep or {}).get("design", design).get("minor_resolution", 0)
            c_quals = [chord_palette.available_color(style, scale, prog[i % len(prog)], q,
                                                     minor_resolution=choice)
                       for i, q in enumerate(c_quals)]

    drum_ev, kick_by_bar = D.make_pattern(kit_style, rng, loop_bars, grids, energy_val, fills=False, humanize=hum_val)
    drum_ev_v, kick_by_bar_v = D.make_pattern(kit_style, rng, loop_bars, grids, max(0.55, energy_val * 0.75),
                                              fills=False, humanize=hum_val)
    recorded = palette in ("session", "acoustic") and S.session.installed()
    if recorded and not ref and not sketch and (feel or style == "rnb" or switching):
        design["performance"] = 2
        if feel and (not keep or continuity.active(keep)):
            design["continuity"] = 1
    if rebuild and recorded:
        sounds = reinterpret.band(sketch,style,p["roles"],sounds)
    if (recorded and expressive and not p["roles"] and not (p.get("players") or switching)
            and not (guitarist and guitarist["solo"] == "on")):
        sounds = dict(sounds or {})
        for part, sid in expression.band(style, expressive, seed, acoustic).items():
            if sid not in sounds.values() and sid not in blocked:
                sounds.setdefault(part, sid)
    # An explicitly named third player can share the instrumental replies
    # with the lead. Keep a pinned Counter, reference and recorded sketch.
    featured = style == "country" or feel or night or direction in ("night", "haze") or switching
    share_lead = ((len(p["roles"]) >= 3 or "counter" in p.get("players", {})) and not (ref or sketch or keep)
                  and density != "original" and featured)
    allow_voice = (vocal and recorded and "counter" not in (sounds or {})
                   and (len(p["roles"]) < 3 or share_lead))
    if (allow_voice and vocal in ("refrain", "duet", "harmony") and not (ref or sketch or keep)
            and len(p["roles"]) == 1 and not p.get("players")
            and "chords" not in locked_sounds and "chords" not in design.get("omit_parts", ())
            and p["roles"][0] in S.session.KEYBOARDS):
        # A singer uses the instrumental lead's space. Let the named
        # keyboard play throughout the line unless a particular job was asked for.
        p["players"] = {"chords": p["roles"][0]}
    if crossover and not keep:
        sounds = dict(sounds or {})
        if recorded:
            # Let the recorded upright play the same half-time figure when
            # the whole band is acoustic. A named bass still takes priority.
            sounds.setdefault("bass", S.session.bass_sound(style if acoustic else kit_style, idea or "", acoustic))
        elif not acoustic:
            sounds.setdefault("bass", "synth:808")
    if recorded and guitarist:
        sounds = dict(sounds or {})
        if style == "country" and not sketch and not keep and not {"chords", "melody"} & sounds.keys():
            p["roles"] = country.roles(p["roles"], guitarist)
        if (not sketch and not keep and not {"chords", "melody", "counter"} & sounds.keys()
                and featured):
            p["roles"] = S.session.arrange_roles(p["roles"], vocal=bool(allow_voice),
                                                 solo=guitarist["solo"] == "on")
        if not (sketch or keep):
            p["roles"] = S.session.assign_parts(p["roles"], p.get("players", {}), sounds, p.get("omit_parts", ()))
        if p.get("players", {}).get("melody") not in guitar.ROLES:
            p["roles"] = guitar.roles_for_band(p["roles"],guitarist,sounds)
        if not (sketch or keep or "chords" in sounds):
            p["roles"] = motion.assign(idea, p["roles"])
        if style == "country" and not sketch and not keep:
            if ((radio or chosen_band == "highway") and not acoustic and not re.search(
                    r"\b(?:(?:upright|double|acoustic) bass|808s?|sub[ -]?bass)\b", idea or "", re.I)):
                sounds.setdefault("bass", "live:bass")
            if crossover and guitarist["solo"] != "on":
                country_trap.band(p["roles"], sounds, seed, acoustic=acoustic)
            elif guitarist["solo"] != "on":
                country.band(idea or "", seed, p["roles"], sounds, radio=radio, acoustic=acoustic,
                             feel=chosen_band)
    elif not (ref or sketch or keep):
        # Use the same source on a machine without the session bank.
        cast = S.session.assign_parts(p["roles"], p.get("players", {}), sounds or {}, p.get("omit_parts", ()))
        if "chords" not in locked_sounds:
            cast = motion.assign(idea, cast)
        p["roles"] = [S.portable_role(role) for role in cast]
    if (switching and incoming and not keep and not custom_sections and density != "original"
            and length in ("auto_song", "song", "verse_first", "bridge_switch")
            and not {"chords", "drums"}.intersection(design.get("omit_parts", ()))
            and "chords" not in locked_sounds and not any(p["roles"][1:2])):
        # Reserve the incoming patch only when the opening player is free.
        # A named lead or reply still leaves that seat available.
        by_part = dict(by_part or {})
        by_part["chords"] = [*by_part.get("chords", ()), incoming]
    if profile and recorded:
        sounds = dict(sounds or {})
        production.arrange_band(direction, p["roles"], sounds, T.new_rng(seed+29), idea or "", palette=="acoustic",
                                hybrid=not (ref or keep or sketch))
        if direction=="pressure" and not ref.get("kit"):
            sounds.setdefault("drums", "kit:drill")
    bass_id = (sounds or {}).get("bass")
    if recorded and not bass_id:
        bass_id = S.session.bass_sound(style, idea or "", palette == "acoustic")
    use_808 = bass_id == "synth:808" if bass_id else st["has808"]
    if (focused and automatic_key and use_808 and style in ("trap", "melodic_trap", "rnb")
            and "bass" not in locked_sounds and "bass" not in design.get("omit_parts", ())
            and sub_bass.request(idea)[1] and not learned_prog):
        from . import bass_register
        root = bass_register.low_key(root, scale, prog, seed)
    bass_kind = "808" if use_808 else "bass"
    bass = T.bass_line(root, scale, prog, loop_bars, kick_by_bar, rng, glide=glide_val,
                       style=bass_kind, beat_style=style)
    bass_verse = T.bass_line(root, scale, prog, loop_bars, kick_by_bar_v, T.new_rng(seed + 17),
                             glide=glide_val * 0.85, style=bass_kind, beat_style=style)
    chord_size = 4 if style in ("rnb", "lofi", "boombap", "pluggnb") else 3
    chords = T.chord_track(root, scale, prog, loop_bars, rng, crhythm, size=chord_size, octave=4,
                           style=style, qualities=c_quals, humanize=hum_val, has808=st["has808"])
    mel_rhythms_learned = brain.melody_rhythms(bpm, style=style) if suggestions.get("melody") else None
    mel_steps_learned = brain.melody_steps(style=style) if suggestions.get("melody") else None
    note_density = st.get("density", .45) * min(1.2, max(.7, energy_val))
    mel = phrases.write(root, scale, chords, loop_bars, rng, style, note_density, mood, vocal_pocket,
                        mel_rhythms_learned, mel_steps_learned, design["motif"])
    modern_hook = switching or (style in interplay.STYLES and direction != "switch" and not ref and not sketch
                                and (rap_plan or {}).get("phrasing") != 1)
    if rap_plan:
        writer = rap_plan
        if keep and "melody" not in keep.get("_keep_parts", ()) and keep.get("rap") and keep.get("rhythm"):
            writer = dict(keep["rap"], seed=seed, kick_seed=keep["rhythm"]["seed"])
        if scale not in ("major", "minor") and writer.get("scene"):
            writer = dict(writer, scene=None)  # keep the modal pickup in its resolving register
        develop = modern_hook and density != "original" and (not keep or songcraft.active(keep))
        mel = rap.hook(writer,mel,chords,loop_bars,T.scale_notes(root,scale), develop=develop)
    else:
        mel = production.shape_hook(mel, direction, loop_bars)
        if treatment and not ref and not crossover:
            mel = production.focus_hook(mel, chords, loop_bars, treatment)
        if modern_hook:
            mel = phrases.develop(mel, chords, loop_bars, root, scale, style, seed, kick_by_bar)
    if modern_hook:
        if (not (ref or sketch or keep or allow_voice or custom_sections) and density != "original"
                and (sounds or {}).get("drums") != "kit:ref"
                and (switching or night and loop_bars == 8 or feel in ("late", "push", "float") and style in ("melodic_trap", "trap")
                     and scale in ("major", "minor") and loop_bars == 8)
                and not voices.backing(idea)):
            mel = cadences.write(mel, chords, loop_bars, seed, slow=night)
            design["lead_cadence"] = 1
        mel = phrases.swing_releases(mel, swing)
        mode_settings = (keep or {}).get("design") or design
        if (scale == "phrygian" and mode_settings.get("modal_turns") == 1
                and not (keep and (keep.get("fixed_harmony") or "chords" in keep.get("edited_parts", ())))):
            harmony = phrases.harmony(chords, loop_bars)
            mel = [note for i, chord in enumerate(harmony)
                   for note in songcraft.phrygian_turn([n for n in mel if n[0]//16 == i], root, chord, bpm)]
        elif ((feel and mode_settings.get("line_spacing") == 1
               or night and mode_settings.get("night_resolution") == 1)
              and (infer or keep and not keep.get("fixed_harmony"))
              and not (keep and "chords" in keep.get("edited_parts", ()))):
            # A third or fifth scale degree can also put the next scale
            # note a semitone above the bass. Write the lighter touch into
            # the source so the editor and repeated calls share the gate.
            sw = D.swing_for(dict(swing=swing, rhythm={"groove_version": 2}))
            mel = [note for i, chord in enumerate(phrases.harmony(chords, loop_bars))
                   for note in songcraft.passing_turn(
                       [n for n in mel if n[0]//16 == i],
                       T.degree_pitch(root, scale, prog[i % len(prog)]) % 12, chord, sw, bpm)]
        elif (night and scale in ("major", "minor") and density != "original"
              and (infer or keep and not keep.get("fixed_harmony"))
              and not (keep and "chords" in keep.get("edited_parts", ()))):
            # Keep the same opening turn in the piano roll and repeated hooks.
            # The bass under iii in major or v in minor sits a half step
            # below the next scale tone. A slow pickup can last half a second.
            harmony = phrases.harmony(chords, loop_bars)
            sw = D.swing_for(dict(swing=swing, rhythm={"groove_version": 2}))
            mel = [note for i, chord in enumerate(harmony)
                   for note in phrases.resolve_neighbor(
                       [n for n in mel if n[0]//16 == i], chord, sw, bpm,
                       root=T.degree_pitch(root, scale, prog[i % len(prog)]) % 12)]
        if (switching and density != "original" and not allow_voice
                and beat_vocals is not True and (not keep or beat_switch.reprise(keep))):
            # Write the compact opening into the source as well: the editor
            # and the first two bars of every return share the same figure.
            if not (ref or sketch or keep or custom_sections or theme or chart or learned_prog):
                # A filtered lead can leave a whole beat of space after its
                # pickup. Land inside the vamp before switching instruments.
                cohesion.connect_upbeats(design, mel, phrases.harmony(chords, loop_bars),
                                         set(T.scale_notes(root, scale)), 55, 81)
            beat_switch.join_calls(mel, D.swing_for(dict(swing=swing, rhythm={"groove_version": 2})), bpm)
    if (design.get("musical_cohesion") == 1 and not (ref or sketch or theme or keep or switching)
            and density != "original" and not (style == "country" and not crossover)
            and (is_anthem or (style != "rnb" and scale in ("major", "minor")))):
        mel = cohesion.unify_melody(mel, chords, loop_bars, int(root), scale, kick_by_bar, style, seed,
                                    anthem=is_anthem)
    counter = phrases.answers(mel, chords, loop_bars, rng, style)

    # sounds
    snd = dict(sounds or {})
    pure_synth_hint = bool(snd) and all(v.startswith(("synth:", "kit:sib")) for v in snd.values())
    roles = p["roles"]
    favorites = suggestions.get("sounds", {})
    if voices.vocal_parts({"sounds": favorites}):
        favorites = {}
    if recorded:
        if ref.get("kit"):
            snd.setdefault("drums", "kit:ref")
        if favorites:
            for idx, part in enumerate(("melody", "chords", "counter")):
                if part not in snd and idx >= len(roles):
                    learned = favorites.get(part)
                    if learned and learned not in snd.values() and learned.startswith("live:") and S.available(learned):
                        snd[part] = learned
        pinned_players = set(snd)
        if (style == "country" and not acoustic and not (ref or sketch or keep)
                and re.search(r"\b(?:90s country|neon moon|two[ -]step|classic country)\b", idea or "", re.I)):
            # Cast the authentic 90s Nashville studio dream band unless explicitly overridden:
            # Live sticks, picked P-bass, steel-string acoustic, weeping E9 pedal steel & Telecaster!
            if "drums" not in snd and S.session.kit_installed("livesticks"):
                snd["drums"] = "kit:livesticks"
            if "bass" not in snd and not re.search(r"\b(?:upright|808)\b", idea or "", re.I):
                snd["bass"] = "live:pickbass"
            if not roles:
                snd.setdefault("melody", "live:pedalsteel")
                snd.setdefault("chords", "live:steelgtr")
                snd.setdefault("counter", "live:twang")
        if rap_plan:
            used = {"live:"+S.session.ROLE.get(role,role) for role in roles}
            trio = rap.band(rap_plan, atmosphere, hybrid=palette == "session" and not roles)
            for i,(part,sid) in enumerate(trio.items()):
                if i>=len(roles) and sid not in used and sid not in snd.values():
                    snd.setdefault(part,sid)
        snd = S.session.choose(style, roles, idea or "", rng, snd, acoustic=acoustic)
        if (palette == "session" and not (ref or sketch or keep or direction or expressive)
                and not (guitarist and guitarist["solo"] == "on")
                and density != "original" and flow != "classic" and not custom_sections):
            ensemble.cast(snd, style, feel, seed, pinned_players, roles, blocked,
                          color=bool((rap_plan or {}).get("color")))
            if (style in ("pop", "westcoast") and snd["bass"] == "live:bass"
                    and "bass" not in pinned_players and seed % 3 == 0
                    and not re.search(r"\bbass\b", idea or "", re.I)):
                snd["bass"] = "live:pickbass"
        prompt.recast(snd, blocked, locked_sounds, recorded=True, by_part=by_part)
        if snd["drums"].removeprefix("kit:") in S.session.KITS:
            drum_ev = D.session_dynamics(drum_ev, kit_style, hum_val)
            drum_ev_v = D.session_dynamics(drum_ev_v, kit_style, hum_val)
        if (design.get("musical_cohesion") == 1 and not switching
                and not (style == "country" and not crossover)
                and (is_anthem or (style != "rnb" and scale in ("major", "minor")
                                   and voicings.has_mud(chords, snd["chords"])))):
            chords = voicings.revoice_chords(
                chords, prog, int(root), scale, c_quals, snd["chords"], style, has808=use_808)
        chords = T.play_chords(chords, snd["chords"], hum_val, bpm)
    if "drums" not in snd:
        snd["drums"] = "kit:ref" if ref.get("kit") else ("kit:sib" if rng.random() < 0.6 or not S.available("kit:808")
                                                         else "kit:808" if st["has808"] else "kit:standard")
    if "bass" not in snd:
        snd["bass"] = "synth:808" if st["has808"] else S.bass_sound(st.get("bass", "soft"))
    if "melody" not in snd:
        role = roles[0] if roles and roles[0] else (favorites.get("melody") or rng.choice(st["melody"]))
        snd["melody"] = S.resolve(role, rng)
    if "chords" not in snd:
        role = roles[1] if len(roles) > 1 and roles[1] else (favorites.get("chords") or rng.choice(st["chords"]))
        snd["chords"] = S.resolve(role, rng, avoid=(snd["melody"],))
    if "counter" not in snd:
        if pure_synth_hint and "counter" not in p.get("players", {}):
            snd["counter"] = "synth:arp"
        else:
            c_roles = st.get("counter", ("bells", "arp", "flute"))
            role = roles[2] if len(roles) > 2 else (favorites.get("counter") or rng.choice(c_roles))
            snd["counter"] = S.resolve(role, rng, avoid=(snd["melody"], snd["chords"]))

    if not recorded:
        prompt.recast(snd, blocked, locked_sounds, recorded=False, by_part=by_part)
        if design.get("musical_cohesion") == 1 and not switching and not (style == "country" and not crossover):
            chords = voicings.revoice_chords(
                chords, prog, int(root), scale, c_quals, snd["chords"], style, has808=use_808)
    if (design.get("musical_cohesion") == 1 and not (ref or sketch or theme or keep or switching)
            and density != "original" and not (style == "country" and not crossover)
            and (is_anthem or not recorded)):
        mel, chords, counter = cohesion.separate_registers(
            mel, chords, counter, snd["melody"], snd["chords"], snd["counter"])
    if (modern_hook and not keep and (rap_plan or {}).get("scene") == "space"
            and snd["melody"] in ("live:glass", "live:ocarina")):
        # The sampled instrument starts high. Write the opening call in
        # that register so the piano roll and first chorus agree.
        from . import registers
        low, high = registers.bounds(snd["melody"])
        end = next((i for i, n in enumerate(mel) if n[0] >= 16), len(mel))
        if end:
            registers._place(mel, 0, end, low, high, player=snd["melody"])
    roll = (style == "country" and snd["melody"] == "live:banjo" and not (ref or sketch)
            and snd["drums"] != "kit:ref" and density != "original"
            and (not keep or (keep.get("design") or {}).get("country_roll") == 1))
    if roll:
        design["country_roll"] = 1
    elif snd["melody"]=="live:banjo" and style=="country" and not ref:
        mel = genres.banjo_roll(mel,chords,loop_bars,seed)
        counter = phrases.answers(mel,chords,loop_bars,rng,style)
    if beat_vocals is False:
        # A sound palette can also assign a choir independently of the vocal hook.
        snd = voices.instrumental(snd, excluded=blocked, recorded=recorded)
    gains = {k: 1.0 for k in PARTS}
    if part_gains:
        for k, v in part_gains.items():
            if k in gains or k == "fx":
                gains[k] = float(max(0.0, min(1.5, v)))

    trans_cfg = dict(hook_drop_beats=0.5, bridge_tape_stop=direction=="switch", intro_sweep=True)
    if style == "country" and not crossover:
        trans_cfg.update(hook_drop_beats=0, intro_sweep=False)
    if not (ref or sketch or keep):
        trans_cfg.update(requested_breaks)
    if transitions:
        trans_cfg.update(transitions)

    plan = dict(
        idea=idea, style=style, mood=mood, bpm=float(bpm), root=int(root), scale=scale,
        swing=swing, seed=seed, length=length, progression=prog, chord_qualities=c_quals, loop_bars=loop_bars,
        drum_events=drum_ev, drum_events_verse=drum_ev_v,
        kick_by_bar=kick_by_bar, kick_by_bar_verse=kick_by_bar_v,
        drum_grid_bars=D.events_to_grid_bars(drum_ev, bars=min(4, loop_bars)),
        bass=bass, bass_verse=bass_verse, chords=chords, melody=mel, counter=counter,
        sounds=snd, gains=gains, reference=ref or None, palette=palette,
        lofi=bool(st.get("lofi")), distort808=bool(st.get("distort808")),
        vocal_pocket=bool(vocal_pocket), energy=energy_val, humanize=hum_val,
        glide=glide_val, bass_drive=drive_val, chord_rhythm=crhythm,
        transitions=trans_cfg, custom_sections=custom_sections,
        writing=1, arrangement_seed=seed, design=design,
        density=density if density in balance.DENSITY else "balanced",
        fixed_harmony=bool(progression and progression != "auto"),
        kit_variant=(seed % 2) * 2 + int(not st["has808"] or style == "rnb"),
    )
    plan["rhythm"] = rhythm.design(plan)
    if production_mix.supported(plan) and (not keep or (keep.get("design") or {}).get("production_mix") == 1):
        design["production_mix"] = 1
        if feel and (not keep or keep["design"].get("rhythm_phrasing") == 1):
            design["rhythm_phrasing"] = 1
    if treatment and not ref:
        plan["treatment"] = treatment
    if profile:
        plan["direction"] = direction
    if not ref:
        # Choose the touch after casting. A fingerstyle instruction before
        # casting would always lock the same guitar in the harmony slot.
        if chosen_band == "brushes" and guitarist["mode"] == "auto" and guitarist["comp"]:
            guitarist["mode"] = "pick"
        if focused and preset_comp and snd["chords"] in guitar.SOUNDS:
            # A preset can suggest a feel and still let a guitarist use
            # a real fingering. An explicitly written rhythm stays locked.
            guitarist["comp"] = True
        plan["guitar"] = guitarist
        if rap_plan:
            plan["rap"] = rap_plan
        if ((rap_plan and rap_plan.get("phrasing")==2) or
                (not rap_plan and style in ("country", *interplay.STYLES) and direction!="switch")):
            design["phrasing"] = 2
        structure = arrangement.choose_structure(plan)
        if structure:
            design["structure"] = structure
            design["short_reply"] = bool((seed//7)%2)
        if style in genres.STYLES or rap_plan:
            plan["playing"] = genres.choose(plan, chord_rhythm)
            if style=="country":
                feel = country_band or (country.enabled(keep) if keep else None) or (
                    "trap" if crossover else "shuffle" if shuffle else "radio" if radio
                    else country.feel(plan, plan["playing"]["train"]))
                plan["playing"].update(country=feel,train=feel=="train")
                wants_90s = bool(re.search(r"\b(?:90s country|neon moon|two[ -]step|classic country)\b", idea or "", re.I))
                wants_steel_lead = (snd["melody"] == "live:pedalsteel"
                                    and bool(re.search(r"\b(?:pedal|lap)[ -]?steel\b", idea or "", re.I)))
                wants_nashville = (
                    design.get("studio_mix") == 1 and not (keep or sketch or ref)
                    and feel in ("porch", "radio") and not custom_sections
                    and (feel == "radio" or guitarist["mode"] == "strum" or wants_90s)
                )
                if wants_nashville:
                    plan["design"]["nashville_strum"] = 1
                if wants_nashville and wants_90s:
                    plan["design"]["nashville_90s"] = 1
                wants_singing_lead = (
                    design.get("musical_cohesion") == 1 and not (keep or theme or ref)
                    and (wants_steel_lead or (wants_nashville and wants_90s))
                )
                if wants_singing_lead:
                    plan["design"]["nashville_lead"] = 1
                if roll:
                    plan["melody"] = country.banjo_roll(plan)
                    _fit_lines(plan, refit=False)
                elif (not sketch or not sketch.melody) and snd["melody"]!="live:banjo":
                    if wants_singing_lead:
                        plan["melody"] = cohesion.singing_country_melody(plan)
                        if plan["design"].get("nashville_90s") == 1:
                            plan["counter"] = cohesion.nashville_telecaster_counter(plan)
                    else:
                        plan["melody"] = country.theme(plan)
                    _fit_lines(plan, refit=False)
        if focused and plan.get("rhythm"):
            song_lead.configure(plan, auto_emotion=emotion in (None, "", "auto") and arc in (None, "", "auto"),
                                manual_comp=not preset_comp and chord_rhythm not in (None, "", "auto"))
            if share_lead or "counter" in locked_sounds:
                plan["design"]["manual_answer"] = 1
            from . import song_pocket
            accents = song_pocket.cues(plan)
            if any(accents):
                plan["design"]["hook_accents"] = accents
        if not (keep or sketch):
            settings = sends.configure(direction_text, players=snd,
                                       duck=density != "original" and songcraft.supported(plan))
            if settings:
                design["sends"] = settings
        plan["effect"] = motion.choose(plan, sketch=bool(sketch))
    plan["ambience"] = ambience.configure(plan, environment)
    if sketch:
        plan = sketching.apply(plan, sketch)
        if (rebuild or sketch.recording) and infer and not ref:
            plan["fixed_harmony"] = False
    if (not (keep or ref or sketch) and density != "original" and scale in ("major", "minor")
            and (style == "country" or night) and songcraft.supported(plan)):
        # Set this before casting the singer: the source and returning
        # choruses should share the same sung pickup and its resolution.
        design["vocal_pickups"] = 1
    if allow_voice or (beat_vocals is True and not voices.vocal_parts(plan)):
        plan = voices.change(plan,vocal)
        if voices.no_cuts(idea) and "cut" in singing.refrain.available(plan):
            plan = singing.refrain.toggle(plan, "cut", False)
        if prompt.declined_layer(idea, "harmony") and "harmony" in singing.refrain.available(plan):
            plan = singing.refrain.toggle(plan, "harmony", False)
    if interplay.supported(plan):
        plan = interplay.switch(plan, "all", True)
    if not keep:
        plan["design"]["studio_bank"] = 1
        if boom_pocket.supported(plan):
            plan["design"]["boom_pocket"] = 1
        if density != "original" and not (ref or sketch) and plan["sounds"]["drums"] != "kit:ref":
            if not theme and p.get("keyboard_ranges") and plan.get("rhythm"):
                if ranges := prompt.keyboard_parts(p["keyboard_ranges"], plan["sounds"]):
                    plan["design"]["keyboard_ranges"] = ranges
            if not custom_sections and flow != "classic" and plan.get("guitar"):
                plan["guitar"]["fret_touch"] = 1
            if not custom_sections and flow != "classic" and rap.steady(plan) and plan["rhythm"]["soft_snare"]:
                plan["rhythm"]["backbeat_anchor"] = 1
            if not custom_sections and flow != "classic" and style in (
                    "trap", "melodic_trap", "drill", "boombap", "westcoast", "rnb", "pop"):
                plan["design"]["studio_pocket"] = 1
                plan["design"]["print_dynamics"] = 1
                plan["design"]["sung_answers"] = 1
                plan["design"]["hat_pressure"] = 1
                plan["design"]["stick_motion"] = 1
                if style == "drill" and density != "full" and not theme:
                    plan["design"]["drill_hands"] = 1
                plan["design"]["player_replies"] = 1
                plan["design"]["player_dynamics"] = 1
                if (density == "balanced" and direction not in ("switch", "coast")
                        and style in ("trap", "melodic_trap", "boombap", "westcoast")):
                    plan["design"]["groove_phrasing"] = 1
                if density in ("balanced", "full") and direction != "switch":
                    plan["design"]["phrase_development"] = 1
                    if style in ("trap", "melodic_trap", "boombap", "westcoast") and song_flow.mode(plan):
                        plan["design"]["hook_returns"] = 1
            if (style in ("trap", "melodic_trap") and flow != "classic"
                    and (rap_plan or {}).get("phrasing") == 2
                    and density == "balanced" and not custom_sections):
                plan["design"]["rap_pocket"] = 1
            if style == "country" and not custom_sections:
                plan["design"]["country_phrasing"] = 1
                if flow != "classic" and not country_trap.active(plan):
                    plan["design"]["country_touch"] = 1
                    if length == "auto_song":
                        plan["design"]["country_lines"] = 1
            plan["design"]["harmony_performance"] = 1
            intro = prompt.intro(written_idea)
            if intro is not None:
                plan["design"]["intro_length"] = intro
            local = plan["design"].get("section_parts", ())
            if (section_lengths or verses or local) and length == "auto_song" and not custom_sections:
                if section_lengths:
                    plan["design"]["section_lengths"] = section_lengths
                if verses:
                    plan["design"]["verse_count"] = verses
                if needed := arrangement.requested_visits((*section_lengths, *local)):
                    plan["design"]["requested_visits"] = needed
                order = re.search(r"\b(verse|hook|chorus)[ -]first\b", idea, re.I)
                if order:
                    verse_first = order[1].lower() == "verse"
                    if "structure" in plan["design"] or night:
                        plan["design"]["structure"] = "late" if verse_first else "head"
                    else:
                        later = verse_first
                        if not plan.get("rap") and direction in ("haze", "night"):
                            later = not later
                        plan["design"]["form"] = "turn" if later else "drop"
                        if not verse_first and direction == "story":
                            plan["design"]["opening_hook"] = 1
        if (plan["rhythm"]["sub"] and plan["density"] != "original"
                and kit_style in ("trap", "melodic_trap", "rnb", "drill") and (crossover or interplay.supported(plan))
                and plan["sounds"]["drums"] != "kit:ref" and "bass" not in locked_sounds
                and "bass" not in plan["design"].get("omit_parts", ())):
            plan["design"]["sub_gates"] = 1
            if style in ("trap", "melodic_trap"):
                plan["design"]["bass_pocket"] = 1
        if (asked_slide and plan["rhythm"]["sub"] and plan["density"] != "original"
                and plan["sounds"]["drums"] != "kit:ref" and "bass" not in plan["design"].get("omit_parts", ())):
            plan["design"]["slide_request"] = 1
        auto_hands = False
        if hi_hats.available(plan) and plan["density"] != "original":
            plan["design"]["hat_phrases"] = 1
            hats = "off" if p.get("no_hats") else hi_hats.request(idea)
            if hats or songcraft.supported(plan):
                plan["design"]["hat_style"] = hats or "auto"
            if timing := hi_hats.timing_request(idea):
                plan["design"]["hat_timing"] = timing
            elif songcraft.supported(plan):
                plan["design"]["hat_timing"] = "auto"
            if pitch := hi_hats.pitch_request(idea):
                plan["design"]["hat_pitch"] = pitch
            hit = ("off" if p.get("no_backbeat") else
                   backbeat.request(idea, excluded=p.get("omit_hits", ())))
            if hit or songcraft.supported(plan):
                plan["design"]["backbeat"] = hit or "written"
                auto_hands = focused and not hit and style in ("trap", "melodic_trap", "rnb")
            if hit and hit not in ("hooks", "written") and "omit_hits" in plan["design"]:
                # The backbeat selector already replaces excluded hand strokes.
                # A later change from the Sounds menu can bring them back.
                keep_hits = sorted(set(plan["design"]["omit_hits"]).difference(balance.BACK))
                if keep_hits:
                    plan["design"]["omit_hits"] = keep_hits
                else:
                    del plan["design"]["omit_hits"]
        elif not (ref or sketch) and (p.get("no_hats") or p.get("no_backbeat")):
            off = set(plan["design"].get("omit_hits", ()))
            if p.get("no_hats"):
                off.update(("hat", "openhat", "pedal"))
            if p.get("no_backbeat"):
                off.update(balance.BACK)
            plan["design"]["omit_hits"] = sorted(off)
        if (recorded and palette == "session" and density != "original" and not (ref or sketch)
                and style in ("trap", "melodic_trap", "rnb", "boombap", "westcoast", "drill")
                and plan["sounds"]["drums"] != "kit:ref"):
            plan["design"]["kit_attack"] = 1
        if (plan["design"].get("studio_pocket") == 1 and not songcraft.supported(plan)
                and recorded and palette == "session" and "drums" not in locked_sounds
                and plan["sounds"]["drums"] == "kit:"+style):
            choices = ensemble.allowed_kits(S.session.kit_choices(style, feel), blocked)
            plan["sounds"]["drums"] = "kit:" + random.Random(seed ^ 0xD401).choice(choices)
        if songcraft.supported(plan):
            if (recorded and palette == "session" and plan["density"] != "original" and "drums" not in locked_sounds
                    and plan["sounds"]["drums"] == "kit:"+style):
                # Persist the actual kit ID. A reroll, grid edit or reload
                # can then replay the microphones without recasting the band.
                profile = songcraft.profile(plan)
                options = S.session.kit_choices(style, profile, focused=song_lead.active(plan))
                choices = ensemble.allowed_kits(options, blocked)
                if (plan["design"].get("country_performance") == 1 and profile in ("brushes", "train")
                        and "brushroom" in choices):
                    # The older country shell rings at a fixed pitch on a fast
                    # roll. Choose a brush player unless the user chose a kit.
                    choices = ("brushroom",)
                plan["sounds"]["drums"] = "kit:" + random.Random(seed ^ 0xD401).choice(choices)
                if plan["sounds"]["bass"] == "synth:808" and kit_style in ("melodic_trap", "rnb"):
                    # Keep the mic choice through edits to the sub, the grid
                    # or the effects, just like the drum tuning.
                    plan["design"]["inside_kick"] = 1
            # A piano roll edit owns its pitches and ties, independently of
            # the production switches. Older projects keep their arrangement.
            plan["design"]["piano_roll"] = 1
            plan["design"]["theme_reprise"] = 1
            plan["design"]["phrase_rhythm"] = 1
            plan["design"]["ring_clearance"] = 1
            plan["design"]["loop_edges"] = 1
            if density != "original":
                if (infer and changes != "country_classic" and not (learned_prog or chord_qualities or custom_sections)
                        and (plan.get("playing") or {}).get("comp")):
                    plan["design"]["comp_phrasing"] = 1
                if (infer and (scale in ("major", "minor") or plan["design"].get("modal_turns") == 1)
                        and changes != "country_classic"
                        and not (learned_prog or chord_qualities or custom_sections)):
                    plan["design"]["cadence_palette"] = 1
                plan["design"]["reply_register"] = 1
                plan["design"]["theme_register"] = 1
                plan["design"]["lead_register"] = 1
                plan["design"]["recorded_attack"] = 1
                if (not custom_sections and not re.search(
                        r"\b(?:staccato|spiccato|detached|short (?:strings|bows|violins))\b", idea or "", re.I)):
                    plan["design"]["bow_lines"] = 1
                plan["design"]["inner_releases"] = 1
                plan["design"]["accent_phrasing"] = 1
                plan["design"]["bar_expression"] = 1
                plan["design"]["backing_windows"] = 1
                plan["design"]["section_balance"] = 1
                plan["design"]["bridge_balance"] = 1
                plan["design"]["tone_balance"] = 1
                plan["design"]["smooth_sweeps"] = 1
                if style != "country":
                    plan["design"]["echo_pocket"] = 1
                if switching:
                    plan["design"]["switch_return"] = 1
                    if not rap_plan:
                        plan["design"]["switch_answer"] = 1
                # Keep the guitar's entrance tied to the sung bridge on
                # R&B and rap takes. A new solo can still answer the singer.
                sung = style != "country" and voices.active(plan)
                plan["design"]["solo_phrasing"] = 2 if sung else 1
            if night and not plan["rhythm"]["sub"]:
                plan["design"]["finger_bass"] = 1
                plan["design"]["bass_cues"] = after_hours.suspension_cues(plan)
            if recorded and palette == "session" and style in ("country", "melodic_trap", "rnb"):
                plan["design"]["kit_presence"] = 1
            # A chord's fingering is part of the take. Switching between
            # hook variations should never change the guitarist's grip.
            if style != "country":
                plan["design"]["chord_spacing"] = 1
            else:
                plan["design"]["country_turns"] = 1
                plan["design"]["country_cadence"] = 1
                if not crossover:
                    plan["design"]["country_suspensions"] = 1
            if song_flow.mode(plan):
                plan["design"]["flow_turns"] = 1
            if density != "original" and (song_flow.mode(plan) == "swing"
                                          or night and direction == "night"):
                plan["design"]["kick_answers"] = 1
            if density != "original" and song_flow.mode(plan) == "float" and plan["rhythm"]["sub"]:
                plan["design"]["float_bass"] = 1
        if auto_hands:
            # Audition the actual pad before trading a hard snare for a
            # clap. Freeze that choice so swapping kits keeps the score.
            kit = S.session.KITS.get(plan["sounds"]["drums"].removeprefix("kit:"))
            if style != "trap" or not kit or kit.clap != "stick":
                plan["design"]["auto_hands"] = 1
        for option in songcraft.defaults(plan):
            plan = songcraft.change(plan, option, True)
        if not requested_breaks and not transitions:
            plan["transitions"].update(studio_depth.break_contrast(plan))
        if beat_switch.available(plan) and (span := beat_switch.request(direction_text)):
            plan = beat_switch.change(plan, span)
        if switching:
            if beat_vocals is False and incoming in voices.VOCAL_SOUNDS:
                incoming = "synth:drift"
            sid = beat_switch.choose_keys(plan, incoming, p, automatic=auto_keys)
            if sid and not (beat_vocals is False and sid in voices.VOCAL_SOUNDS):
                plan = beat_switch.change_keys(plan, sid)
        if ("bass" not in locked_sounds and studio_depth.sub_profile(plan) and sub_bass.supported(plan)):
            plan["design"].update(sub_bass.defaults(plan))
        if share_lead and songcraft.available(plan, "trade_leads"):
            plan = songcraft.change(plan, "trade_leads", True)
    if keep:
        for k in keep.get("_keep_parts", []):
            for key in _PART_KEYS[k]:
                if key in keep:
                    plan[key] = keep[key]
    from .brain import melody_features
    plan["idea"] = written_idea
    if theme:
        songbook.write(plan, theme, theme_mode)
    plan["melody_rhythms"], plan["melody_steps"] = melody_features(plan["melody"], plan["root"], plan["scale"])
    plan["title"] = make_title(plan, rng)
    return plan


_PART_KEYS = {
    "drums": ["drum_events", "drum_events_verse", "kick_by_bar", "kick_by_bar_verse", "drum_grid_bars", "kit_variant"],
    "bass": ["bass", "bass_verse"],
    "chords": ["chords", "progression", "chord_qualities"],
    "melody": ["melody"],
    "counter": ["counter"],
}


def reroll(plan, part, brain=None):
    """New version of one part; dependent parts stay musically locked."""
    new = _reroll(plan, part, brain)
    if part == "counter" and song_lead.active(plan) and not voices.active(plan):
        # Compare the response that actually plays, including a traded bar.
        def played(p):
            return [row[:3] for row in arrange(p)[0]["counter"]]
        old = played(plan)
        if old:
            for delta in (1, 3, 7):
                if played(new) != old:
                    break
                new = _reroll(plan, part, brain, new["seed"]+delta)
        return new
    if not songcraft.active(plan) or part not in ("chords", "melody", "bass", "drums"):
        return new
    # A different seed can choose the same chart or the same picking
    # pattern. Try a few nearby takes before returning a duplicate. Ignore
    # velocity-only changes and preserve any intentionally silent part.
    def material(p):
        if part == "chords":
            return p["progression"], p["chord_qualities"]
        if part == "drums":
            return [row[:2] for row in arrange(p)[0][part]]
        notes = arrange(p)[0]["bass"] if part == "bass" else p[part]
        return [row[:3] for row in notes]
    old = material(plan)
    seed = new["seed"]
    for delta in (1, 7, 19):
        if not old or material(new) != old:
            break
        new = _reroll(plan, part, brain, seed+delta)
    return new


def _reroll(plan, part, brain, seed=None):
    shifts = plan.get("octaves")
    if shifts:
        plan = T.set_octaves(plan, {})
    keep = dict(plan)
    keep["_keep_parts"] = [p for p in PARTS if p != part]
    new = make_plan(
        plan["idea"], plan["style"], plan["mood"], plan["bpm"], plan["root"], plan["scale"],
        plan["length"], seed, plan.get("reference"), True, brain, dict(plan["sounds"]), keep,
        plan.get("vocal_pocket", True),
        progression=None if part == "chords" else plan.get("progression"),
        swing=plan.get("swing"), energy=plan.get("energy"), humanize=plan.get("humanize", 0.2),
        glide=plan.get("glide"), bass_drive=plan.get("bass_drive"),
        chord_rhythm=plan.get("chord_rhythm"), part_gains=plan.get("gains"),
        chord_qualities=None if part == "chords" else plan.get("chord_qualities"),
        transitions=plan.get("transitions"), custom_sections=plan.get("custom_sections"),
        palette=plan.get("palette", "classic"), direction=plan.get("direction"),
    )
    bass_kind = "808" if new["sounds"]["bass"] == "synth:808" else "bass"
    if part == "chords":
        rng = T.new_rng(new["seed"])
        new["bass"] = T.bass_line(new["root"], new["scale"], new["progression"], new["loop_bars"],
                                  new["kick_by_bar"], rng, glide=new.get("glide", 0.3),
                                  style=bass_kind, beat_style=new["style"])
        new["bass_verse"] = T.bass_line(new["root"], new["scale"], new["progression"], new["loop_bars"],
                                        new.get("kick_by_bar_verse") or new["kick_by_bar"],
                                        T.new_rng(new["seed"] + 17), glide=new.get("glide", 0.3) * 0.85,
                                        style=bass_kind, beat_style=new["style"])
        new["counter"] = T.counter_melody(new["root"], new["scale"], new["progression"], new["loop_bars"],
                                          new["melody"], rng, octave=5, style=new["style"])
    elif part == "melody":
        # Re-lock counter-melody so its call-and-response fits the new melody's gaps
        new["counter"] = T.counter_melody(new["root"], new["scale"], new["progression"], new["loop_bars"],
                                          new["melody"], T.new_rng(new["seed"] + 31), octave=5, style=new["style"])
    elif part == "drums":
        new["bass"] = T.bass_line(new["root"], new["scale"], new["progression"], new["loop_bars"],
                                  new["kick_by_bar"], T.new_rng(new["seed"]),
                                  glide=new.get("glide", 0.3), style=bass_kind, beat_style=new["style"])
        new["bass_verse"] = T.bass_line(new["root"], new["scale"], new["progression"], new["loop_bars"],
                                        new.get("kick_by_bar_verse") or new["kick_by_bar"],
                                        T.new_rng(new["seed"] + 17),
                                        glide=new.get("glide", 0.3) * 0.85, style=bass_kind, beat_style=new["style"])
    elif part == "bass":
        # Use the actual sequencer kicks, not the discarded random pattern from make_plan.
        for suffix in ("", "_verse"):
            new["bass" + suffix] = T.bass_line(
                new["root"], new["scale"], new["progression"], new["loop_bars"],
                new["kick_by_bar" + suffix], T.new_rng(new["seed"] + (17 if suffix else 0)),
                glide=new["glide"], style=bass_kind, beat_style=new["style"])
    elif part == "counter":
        new["counter"] = T.counter_melody(new["root"], new["scale"], new["progression"], new["loop_bars"],
                                           new["melody"], T.new_rng(new["seed"]), style=new["style"])
    new["title"] = plan["title"]
    for key in ("writing", "fixed_harmony", "arrangement_seed", "take", "design", "player_feel",
                "direction", "rhythm", "treatment", "effect", "playing","guitar","rap","sketch",
                "interplay", "density", "ambience", "kit_source", "embedded_kit", "mixer", "vocal_fit", "finisher",
                "director", "directions"):
        if key in plan:
            new[key] = dict(plan[key]) if key == "director" else plan[key]
        else:
            new.pop(key, None)
    if "director" in new:
        new["director"].pop("revisions", None)
        if part in ("chords", "melody"):
            new["director"].pop("theme", None)
            new["director"].pop("opening", None)
            new["director"].pop("riff", None)
            new["director"].pop("cadence", None)
    new["edited_parts"] = [k for k in plan.get("edited_parts", ()) if k != part]
    if part != "melody" and plan.get("songbook"):
        new["songbook"] = plan["songbook"]
    if part=="melody" and (plan.get("sketch") or {}).get("follow"):
        new["sketch"] = dict(plan["sketch"],rebuild=0,instrument=False,melody_bars=0,follow=0,doubles=[])
    if part != "melody" and plan.get("instrument_clip"):
        new["instrument_clip"] = plan["instrument_clip"]
    if part == "drums" and "rhythm" in plan:
        if (plan.get("design") or {}).get("hand_mic"):
            new["design"] = {k: v for k, v in new["design"].items() if k != "hand_mic"}
        new["rhythm"] = dict(rhythm.design(new), fills=plan["rhythm"]["fills"], bass=plan["rhythm"]["bass"])
        if plan["rhythm"].get("backbeat_anchor") == 1:
            new["rhythm"]["backbeat_anchor"] = 1
        if "bass_seed" in plan["rhythm"]:
            # Keep a separately requested bass take. Its accents will still
            # follow the new kick pattern where the two instruments interact.
            new["rhythm"]["bass_seed"] = plan["rhythm"]["bass_seed"]
        if "groove_version" in plan["rhythm"]:
            new["rhythm"]["groove_version"] = plan["rhythm"]["groove_version"]
        else:
            new["rhythm"].pop("groove_version",None)
    elif part=="bass" and "rhythm" in plan:
        new["rhythm"] = dict(plan["rhythm"], bass_seed=new["seed"])
    if part == "chords":
        new["fixed_harmony"] = False
        if new.get("vocal_fit"):
            new["vocal_fit"] = dict(new["vocal_fit"], follow_chords=False)
    if "bass" in new["edited_parts"]:
        new["bass"],new["bass_verse"] = plan["bass"],plan["bass_verse"]
    elif new.get("rhythm") and "drums" in new["edited_parts"] and part in ("bass", "chords"):
        _relock_grid(new, new)
    if song_lead.active(new) and part == "melody":
        new["melody"] = song_lead.write(new)
    if new.get("writing") and part in ("chords", "melody", "counter"):
        if "counter" in new["edited_parts"]:
            new["counter"] = plan["counter"]
        if part == "melody" and not voices.active(plan) and not song_lead.active(new) and interplay.space_take(new):
            new["melody"] = interplay.space_melody(new)
        _fit_lines(new, refit=part == "chords")
    if voices.active(plan):
        # Keep the singer's timing and recorded syllables stable when only
        # the accompaniment changes. A Counter reroll requests a new singer take.
        hook = dict(plan["vocal_hook"])
        hook["seed"] = new["seed"] if part == "counter" else hook.get("seed", plan["seed"])
        new["vocal_hook"] = hook
        if part in ("chords","melody","counter") and "counter" not in new["edited_parts"]:
            hook["notes"] = new["counter"]
            if part == "melody" and hook["mode"] in singing.MELODIC:
                new["counter"] = plan["counter"]
            else:
                new["counter"] = voices.write(new)
                if part == "counter" and "counter" not in plan.get("edited_parts", ()):
                    # A different performance of the same syllables is a poor
                    # reroll. Compare the written phrase before adding harmonies.
                    phrase = [n[:3] for n in plan["counter"]]
                    for delta in (1, 2, 3, 5):
                        if [n[:3] for n in new["counter"]] != phrase:
                            break
                        hook["seed"] = new["seed"] + delta
                        new["counter"] = voices.write(new)
    elif part == "counter" and song_lead.active(new):
        new["design"] = dict(new["design"], manual_answer=1, reply_seed=new["seed"])
    elif part == "counter" and new.get("design") and (interplay.active(new, "replies")
            or country.enabled(new) and songcraft.active(new)):
        # Short rests can turn different source patterns into the same answer.
        # Compare played rhythm and pitch, ignoring changes in velocity alone.
        def phrasing(p):
            return [n[:3] for n in arrange(p)[0]["counter"]]

        old = phrasing(plan)
        new["design"] = dict(new["design"], reply_seed=new["seed"])
        if old and phrasing(new) == old:
            for delta in (1, 2, 3, 5):
                new["design"]["reply_seed"] = new["seed"] + delta
                if phrasing(new) != old:
                    break
    if part in ("chords", "bass") and "bass_cues" in (new.get("design") or {}) and "bass" not in new["edited_parts"]:
        new["design"] = dict(new["design"], bass_cues=after_hours.suspension_cues(new))
    if part == "melody":
        _keep_kick_accents(plan, new)
    return T.set_octaves(new, shifts) if shifts else new


def _fit_lines(plan, refit=True):
    """Keep generated accents on the new harmony. Leave hand-written pitches alone."""
    edited = plan.get("edited_parts", ())
    if refit and "melody" not in edited and not reinterpret.active(plan) and not plan.get("songbook"):
        plan["melody"] = T.fit_hook(plan["melody"], plan["chords"], plan["loop_bars"], plan["vocal_pocket"])
    if "counter" not in edited:
        if song_lead.active(plan):
            plan["counter"] = song_lead.answers(plan)
        else:
            plan["counter"] = phrases.answers(plan["melody"], plan["chords"], plan["loop_bars"],
                                              T.new_rng(plan["seed"]+31), plan["style"])
        if (not plan["counter"] and (plan.get("sketch") or {}).get("instrument")
                and ("melody" in edited or reinterpret.active(plan)) and not voices.active(plan)):
            from .instrument import replies
            plan["counter"] = replies(plan)
        if voices.active(plan):
            plan["vocal_hook"] = dict(plan["vocal_hook"], notes=plan["counter"])
            plan["counter"] = voices.write(plan)
    from .brain import melody_features
    plan["melody_rhythms"], plan["melody_steps"] = melody_features(plan["melody"], plan["root"], plan["scale"])


def _relock_grid(plan, p):
    if "bass" in plan.get("edited_parts", ()):
        p["bass"],p["bass_verse"] = plan["bass"],plan["bass_verse"]
    elif p.get("rhythm"):
        # An empty sequencer bar is a deliberate rest, including on bass.
        onsets = {s for s,v,_ in p["drum_events"] if v=="kick"}
        onsets.update(p["rhythm"].get("silent_kicks", ()))
        p["bass"] = [n for n in p["bass"] if n[0] in onsets]
        if _performed_grid(p):
            p["bass"] = phrases.swing_releases(p["bass"], D.swing_for(p))
        p["bass_verse"] = list(p["bass"])
    return p


def grid_kit(plan):
    """Return resting rows and the instruments on shared rows of the edited hook."""
    if plan.get("custom_sections") or not (plan.get("design") or {}).get("section_parts"):
        return set(), {}
    from . import compare
    hook = compare.passages(plan).get("Hook")
    if hook:
        form = sections(plan)
        first = 0
        for (_, bars, _, _), (_, _, rests, play) in zip(form, arrangement._section_rules(plan, form)):
            if first == hook[0]:
                players = D.grid_players(rests, play)
                return rests.intersection(D.VOICES).difference(players), players
            first += 16*bars
    return set(), {}


def _grid_base(plan):
    # Freeze generated bass in its writing register. Low 808 and the
    # octave control each transpose the performance once, on playback.
    base = T.set_octaves(plan, {}) if plan.get("octaves") else plan
    return sub_bass.change(base, lower=False) if sub_bass.low(base) else base


def _keep_silent_kicks(plan, p, source=None):
    """Editing a hat on a kickless take must not delete the bass player's cues."""
    if not p.get("rhythm") or "bass" in plan.get("edited_parts", ()):
        return
    existing = plan["rhythm"].get("silent_kicks", ())
    if not existing and ("drums" in plan.get("edited_parts", ()) or plan.get("custom_sections")
            or "kick" not in (plan.get("design") or {}).get("omit_hits", ()) and "kick" not in grid_kit(plan)[0]):
        return
    if source is None:
        source = pattern_for_editing(_grid_base(plan))
    # A new kick rhythm takes over its bar. Clearing every row is still a
    # deliberate rest, and removing an added kick should leave that bar clear.
    ringing = {D._slot(t, k)[0] for t,k,_ in p["drum_events"] if k in D.VOICES or k in D.GRID_ROWS}
    for events in (p["drum_events"], source["drum_events"]):
        ringing.difference_update(int(t//16) for t,k,_ in events if k == "kick")
    quiet = [n for n in source["bass"] if n[0]//16 in ringing]
    rhythm_plan = dict(p["rhythm"])
    rhythm_plan.pop("silent_kicks", None)
    if quiet:
        rhythm_plan["silent_kicks"] = [n[0] for n in quiet]
        p["bass"] = sorted([n for n in p["bass"] if n[0]//16 not in ringing] + quiet)
        for bar in ringing:
            if bar < p["loop_bars"]:
                p["kick_by_bar"][bar] = [t%16 for t,*_ in quiet if t//16 == bar]
    p["rhythm"] = rhythm_plan


def _manual_kit(plan):
    p = dict(plan)
    mic = backbeat.recording(plan)
    if mic != "written":
        p["design"] = dict(plan["design"], hand_mic=mic)
    if "hat_pitch" in (plan.get("design") or {}):
        p["design"] = dict(p["design"], hat_pitch=hi_hats.tuning(plan))
    p["edited_parts"] = sorted(set(plan.get("edited_parts", ())) | {"drums"})
    if p.get("rhythm"):
        p["rhythm"] = dict(p["rhythm"], grid_timing=2)
        p["rhythm"].pop("hook_edits", None)
        p["rhythm"].pop("hook_touch", None)
    return p


def apply_drum_grid(plan, grid):
    """Apply a user-edited 1-bar 16-step sequencer grid to `plan` and re-lock the 808/bass."""
    if _drumless_grid(plan, [grid]):
        return plan
    p = _manual_kit(plan)
    ev, kick_by_bar = D.apply_grid_to_events(plan["drum_events"], grid, bars=plan["loop_bars"],
                                            players=grid_kit(plan)[1])
    p["drum_events"] = ev
    p["drum_events_verse"] = ev
    p["kick_by_bar"] = kick_by_bar
    p["kick_by_bar_verse"] = kick_by_bar
    p["drum_grid_bars"] = D.events_to_grid_bars(ev, bars=min(4, plan["loop_bars"]))
    bass_kind = "808" if p["sounds"]["bass"] == "synth:808" else "bass"
    p["bass"] = T.bass_line(p["root"], p["scale"], p["progression"], p["loop_bars"],
                            kick_by_bar, T.new_rng(p["seed"]), glide=p.get("glide", 0.3),
                            style=bass_kind, beat_style=p["style"])
    _keep_silent_kicks(plan, p)
    p["bass_verse"] = list(p["bass"])
    return _relock_grid(plan,p)


def _performed_grid(plan):
    return ((plan.get("design") or {}).get("version") == 2 and
            (song_lead.active(plan) or interplay.supported(plan) or country.enabled(plan) and
             (songcraft.active(plan) or bool((plan.get("rhythm") or {}).get("hook_edits")))))


def _drumless_grid(plan, bars):
    """An empty editor grid on a drumless take must not erase the bass."""
    if plan.get("custom_sections"):
        return False
    design = plan.get("design") or {}
    if "drums" not in design.get("omit_parts", ()):
        if not (design.get("section_parts") or design.get("player_edits")):
            return False
        from . import compare
        region = compare.passages(plan).get("Hook")
        if not region or "drums" in region[1][3]:
            return False
    if any(cell.get("on") if isinstance(cell, dict) else cell
           for bar in bars for cells in bar.values() for cell in cells):
        raise ValueError("Add Drums in Arrangement and transitions before editing this drumless beat.")
    return True


def can_edit_hooks(plan):
    """A generated song with a real hook can keep its other sections independent."""
    if (not _performed_grid(plan)
            or "drums" in plan.get("edited_parts", ()) or plan["length"] in ("loop", "loop8")):
        return False
    measured = bool((plan.get("director") or {}).get("form") and song_lead.active(plan))
    if not plan.get("custom_sections") and (plan["design"].get("section_parts") or measured
                                              or plan["design"].get("player_edits")
                                              or plan["design"].get("section_lengths")):
        from . import compare
        windows = compare.passages(plan)
        return ("Hook" in windows and "drums" in windows["Hook"][1][3]
                and (plan["loop_bars"] == 4 or "Hook ending" in windows
                     or measured or bool(plan["design"].get("section_lengths"))))
    required = {"melody", "counter"}
    if not plan.get("custom_sections") and plan["design"].get("reduced_band"):
        required.difference_update(plan["design"].get("omit_parts", ()))
    for role, bars, _, parts in sections(plan):
        if role == "Hook" and bars >= plan["loop_bars"] and required <= parts:
            return "drums" in parts
    return False


def _hook_grid(plan, grid, performed, prefix):
    """Compare pending cells with the original players, including on a second edit."""
    previous = plan["rhythm"].get("hook_edits", ())
    start, kit = prefix
    original = kit.phrase(start, len(grid)) if previous else performed
    events, _ = D.apply_grid_bars_to_events(grid, style=plan["style"], performed=performed,
                                           original=original if previous else (), players=grid_kit(plan)[1])
    changes = D.hook_changes(original, events, len(grid), local_kit=bool(kit.rests),
                             link_backbeat="backbeat" in plan["design"], previous=previous)
    # Shortening the chorus hides later bars. Keep those handwritten cells
    # available if the user subsequently extends the hook again.
    if len(grid) < plan["loop_bars"]:
        changes.extend(previous[len(grid):])
        changes.extend({} for _ in range(plan["loop_bars"] - len(changes)))
    return events, changes


def apply_drum_grid_bars(plan, grid_bars, *, hooks_only=None):
    """Commit a drum pattern, or just the changed steps in each hook of a song."""
    loop_bars = int(plan["loop_bars"])
    n_src = len(grid_bars)
    if not n_src:
        raise ValueError("The drum sequencer needs at least one bar.")
    if _drumless_grid(plan, grid_bars):
        return plan
    tiled_bars = [grid_bars[b % n_src] for b in range(loop_bars)]
    source = None
    if _performed_grid(plan):
        base = _grid_base(plan)
        source = pattern_for_editing(base)
    performed = source["drum_events"] if source else ()
    rests, players = grid_kit(plan)
    if hooks_only is None:
        hooks_only = bool(source and n_src == len(source["drum_grid_bars"]) and can_edit_hooks(plan))
    if hooks_only:
        if not source or "_drum_prefix" not in source:
            raise ValueError("This beat has no editable generated drum hook.")
        visible = len(source["drum_grid_bars"])
        if tiled_bars[:visible] == source["drum_grid_bars"]:
            return plan
        r = dict(plan["rhythm"])
        r.pop("hook_edits", None)
        ev, changes = _hook_grid(plan, tiled_bars[:visible], performed, source["_drum_prefix"])
        if rests:
            additions = D._grid_hits(ev, visible).keys() - D._grid_hits(performed, visible).keys()
            if any(k in rests for b,k,s in additions):
                raise ValueError("This drum rests in the hook. Edit the section in Arrangement and transitions first.")
        if any(changes):
            r["hook_edits"] = changes
            # Earlier edits froze an entire drum row's dynamics. A new
            # hook grid overrides only the cells the musician programmed.
            if not plan["rhythm"].get("hook_edits"):
                r["hook_touch"] = 1
        else:
            r.pop("hook_touch", None)
        return dict(plan, rhythm=r)
    ev, kick_by_bar = D.apply_grid_bars_to_events(tiled_bars, style=plan["style"], performed=performed,
                                                 players=players)
    p = _manual_kit(plan)
    keep_bars = set()
    from . import song_pocket
    if (source is not None and (plan["length"] in ("loop", "loop8") or song_pocket.active(plan)
                                or country.rhythm_section(plan, grid=True))
            and not plan.get("custom_sections")):
        # One new kick should change the bass for its bar, leaving the lift,
        # octaves and slides in the rest of the performance as written.
        old = {t for t, v, _ in performed if v == "kick"}
        new = {t for t, v, _ in ev if v == "kick"}
        keep_bars = set(range(loop_bars)) - {int(t//16) for t in old ^ new}
    if source is not None:
        # A train beat can have a snare roll and pedal with no visible hat
        # cells at all. Only a deliberate clear should remove the drummer's
        # unlisted strokes, including on another edit of the same pattern.
        def tops(hits):
            return {int((t+.08)//16) for t, v, _ in hits if v in ("hat", "shaker", "openhat", "rim", "perc")}
        cleared = tops(performed) - tops(ev)
        sounding = {int((t+.08)//16) for t, _, _ in ev}
        ev.extend((t, v, w) for t, v, w in performed
                  if v in D.EXTRA_VOICES and v not in D.GRID_ROWS and int(t//16) in sounding
                  and (v == "crash" or int(t//16) not in cleared))
        ev = [(t if int(t//16) in sounding else 16*int((t+.08)//16), v, w) for t, v, w in ev]
        ev.sort()
    p["drum_events"] = ev
    p["drum_events_verse"] = ev
    p["kick_by_bar"] = kick_by_bar
    p["kick_by_bar_verse"] = kick_by_bar
    p["drum_grid_bars"] = [
        {v: [dict(c) for c in bar_d[v]] for v in D.VOICES}
        for bar_d in grid_bars[:loop_bars]
    ]
    if len(keep_bars) == loop_bars:
        # Moving one hat should not rewrite all the bass pickups and slides.
        p["bass"] = source["bass"]
    else:
        bass_kind = "808" if p["sounds"]["bass"] == "synth:808" else "bass"
        p["bass"] = T.bass_line(p["root"], p["scale"], p["progression"], loop_bars,
                                kick_by_bar, T.new_rng(p["seed"]), glide=p.get("glide", 0.3),
                                style=bass_kind, beat_style=p["style"])
        if keep_bars:
            p["bass"] = sorted([n for n in p["bass"] if n[0]//16 not in keep_bars]
                               + [n for n in source["bass"] if n[0]//16 in keep_bars])
    _keep_silent_kicks(plan, p, source)
    p["bass_verse"] = list(p["bass"])
    return _relock_grid(plan,p)


def update_chord_bar(plan, bar_index: int, degree: int | None = None, quality: str | None = None):
    """Update a single bar's chord degree or voicing quality and re-voice chords, bass & counter."""
    shifts = plan.get("octaves")
    if shifts:
        plan = T.set_octaves(plan, {})
    p = dict(plan)
    prog = list(p["progression"])
    quals = list(p.get("chord_qualities") or ["auto"] * len(prog))
    manual = "chords" in p.get("edited_parts", ())
    # The chord editor addresses bars, even when a shorter progression or
    # voicing pattern repeats. Editing bar six must leave bar two intact.
    count = max(len(prog), len(quals), p["loop_bars"])
    prog = [prog[i % len(prog)] for i in range(count)]
    quals = [quals[i % len(quals)] for i in range(count)]
    idx = int(bar_index) % p["loop_bars"]
    old_degree = prog[idx]
    if degree is not None:
        prog[idx] = int(degree) % 7
    if quality is not None and quality in T.CHORD_QUALITIES:
        quals[idx] = quality
    p["progression"] = prog
    p["chord_qualities"] = quals
    st = D.STYLES[p["style"]]
    chord_size = 4 if p["style"] in ("rnb", "lofi", "boombap", "pluggnb") else 3
    rng = T.new_rng(p["seed"] + 5)
    p["chords"] = T.chord_track(p["root"], p["scale"], prog, p["loop_bars"], rng,
                                p.get("chord_rhythm", "sustain"), size=chord_size, octave=4,
                                style=p["style"], qualities=quals,
                                humanize=p.get("humanize", 0.2), has808=st["has808"])
    p["chords"] = T.play_chords(p["chords"], p["sounds"]["chords"], p.get("humanize", .2), p["bpm"])
    local = (plan.get("design") or {}).get("piano_roll") == 1

    def replace_bar(before, after):
        # Preserve the original order within each bar, including a broken
        # chord's left-hand pedal and the direction of a picked stroke.
        return ([n for n in before if n[0]//16 < idx]
                + [n for n in after if n[0]//16 == idx]
                + [n for n in before if n[0]//16 > idx])

    if manual or local:
        p["chords"] = replace_bar(plan["chords"], p["chords"])
    bass_kind = "808" if p["sounds"]["bass"] == "synth:808" else "bass"
    edits = set(plan.get("edited_parts", ()))
    if "bass" not in edits and (not local or prog[idx] != old_degree):
        seed = (plan.get("rhythm") or {}).get("bass_seed", p["seed"]) if local else p["seed"]
        for suffix, delta, amount in (("", 0, 1.), ("_verse", 17, .85)):
            line = T.bass_line(p["root"], p["scale"], prog, p["loop_bars"],
                               p.get("kick_by_bar"+suffix) or p["kick_by_bar"],
                               T.new_rng(seed+delta), glide=p.get("glide", .3)*amount,
                               style=bass_kind, beat_style=p["style"])
            part = "bass"+suffix
            p[part] = replace_bar(plan[part], line) if local else line
    p["fixed_harmony"] = True
    if "cadence" in (plan.get("director") or {}):
        p["director"] = dict(plan["director"])
        p["director"].pop("cadence")
    if p.get("vocal_fit") and p["vocal_fit"].get("follow_chords", True) and not manual:
        # The editor addresses a source slot. Update that slot in each
        # section without discarding the other vocal-led substitutions.
        rows = [list(row) for row in p["vocal_fit"]["bars"]]
        cursor = 0
        for role, size, *_ in sections(p):
            for i in range(min(size, len(rows)-cursor)):
                if (i+(4 if role == "Loop B" else 0)) % p["loop_bars"] == idx:
                    rows[cursor+i][4] = prog[idx]
            cursor += size
        p["vocal_fit"] = dict(p["vocal_fit"], bars=rows)
        p["fixed_harmony"] = False
    if "drums" in edits and (not local or prog[idx] != old_degree):
        _relock_grid(plan, p)
    if local:
        # Do not regenerate a seven-bar performance when the eighth bar
        # changes. Keep the singer's syllables and the parked instrumental
        # reply in sync, so turning vocals off remains reversible.
        chord = {m % 12 for t, _, m, _ in p["chords"] if t//16 == idx}
        for part in ("melody", "counter"):
            if part not in edits and not (part == "melody" and p.get("songbook")):
                p[part] = phrases.refit_bar(p[part], idx, chord)
        if voices.active(p) and "counter" not in edits:
            hook = p["vocal_hook"]
            p["vocal_hook"] = dict(hook, notes=phrases.refit_bar(hook["notes"], idx, chord))
        from .brain import melody_features
        p["melody_rhythms"], p["melody_steps"] = melody_features(p["melody"], p["root"], p["scale"])
    elif p.get("writing"):
        _fit_lines(p)
    else:
        p["counter"] = T.counter_melody(p["root"], p["scale"], prog, p["loop_bars"], p["melody"],
                                        T.new_rng(p["seed"] + 31), octave=5, style=p["style"])
    if "bass_cues" in (p.get("design") or {}) and "bass" not in edits:
        p["design"] = dict(p["design"], bass_cues=after_hours.suspension_cues(p, bar=idx))
    return T.set_octaves(p, shifts) if shifts else p


def _style_from_mood(mood, rng):
    return {"chill": rng.choice(["lofi", "pluggnb"]), "romantic": rng.choice(["rnb", "latin_trap"]),
            "happy": rng.choice(["pop", "afro"]), "hype": rng.choice(["trap", "rage"]),
            "aggressive": rng.choice(["drill", "phonk", "detroit"]),
            "emotional": rng.choice(["melodic_trap", "boombap"]),
            "sad": rng.choice(["melodic_trap", "trap"]), "epic": "trap",
            "mysterious": "drill"}.get(mood, "trap")


TITLE_A = {"dark": ["Midnight", "Shadow", "Cold", "Black", "Smoke"], "sad": ["Rain", "Faded", "Lonely", "Blue"],
           "emotional": ["Scars", "Memories", "Real", "Pages"], "hype": ["Turnt", "Lit", "Wave", "Rush"],
           "aggressive": ["War", "Venom", "Riot", "Savage"], "chill": ["Sunday", "Haze", "Drift", "Velvet"],
           "romantic": ["Silk", "Late", "Honey", "Rose"], "happy": ["Sunny", "Gold", "Bright", "Summer"],
           "epic": ["Crown", "Throne", "Empire", "Titan"], "mysterious": ["Mirage", "Phantom", "Oracle", "Nile"]}
TITLE_B = ["Nights", "Season", "Mode", "Dreams", "Talk", "Flow", "Motion", "City", "Hours", "Up", "Moves"]


def make_title(plan, rng):
    if ((plan.get("design") or {}).get("country_performance") == 1
            and country.enabled(plan) in country.TEMPOS):
        return country.title(plan, rng)
    return f"{rng.choice(TITLE_A.get(plan['mood'], ['New']))} {rng.choice(TITLE_B)}"


# ---------------------------------------------------------------- rendering
def sections(plan):
    form = _sections(plan)
    if plan.get("custom_sections"):
        return form
    design = plan.get("design") or {}
    if masks := design.get("player_edits"):
        visits = {}
        adjusted = []
        for role, n, energy, parts in form:
            visit = visits.get(role, 0)
            add, remove = masks.get(f"{role}/{visit}", ((), ()))
            adjusted.append((role, n, energy, (parts | set(add)) - set(remove)))
            visits[role] = visit+1
        form = adjusted
    omit = design.get("omit_parts", ())
    if design.get("section_parts"):
        form = arrangement.section_parts(plan, form)
    if not omit:
        return form
    # Apply these to automatic forms only. A section edited by hand always
    # owns its masks, including when the user brings a player back.
    masked = [(name, bars, level, parts.difference(omit)) for name, bars, level, parts in form]
    if plan["design"].get("reduced_band") != 1:
        return masked
    # A drums-and-808 arrangement has no chord-only intro to play. Drop
    # empty automatic sections; a hand-written silent section is intentional.
    result = []
    counted = {r["role"] for r in design.get("section_lengths", ())} if plan["length"] == "auto_song" else set()
    for name, bars, level, parts in masked:
        if name in ("Intro", "Outro") and "chords" in omit and not any(
                rule["role"] == name for rule in design.get("section_parts", ())):
            # Without the harmony bed a staged entrance can leave several
            # bars of silence. Honor an explicit opening or ending with
            # the remaining players, even if the original mask is empty.
            if name not in counted and not (name == "Intro" and design.get("intro_length")):
                continue
            parts |= {"drums", "bass"}.difference(omit)
        if not parts and name in counted:
            # E.g. an eight-bar break on a drums-only beat would otherwise
            # disappear when the regular bridge consists of keys and replies.
            parts = set(PARTS).difference(omit)
        if parts:
            result.append((name, bars, level, parts))
    return result


def _sections(plan):
    if plan.get("reference") and plan.get("rap"):
        plan = dict(plan,rap=None)
    custom = plan.get("custom_sections")
    if custom:
        return [(str(nm), int(bars), float(en), set(pts)) for nm, bars, en, pts in custom]
    length = plan.get("length", "loop")
    if length == "auto_song":
        from . import director_score
        form = director_score.form(plan, arrangement.auto_form(plan))
        form = arrangement.with_intro(plan, form)
        if plan.get("songbook"):
            from . import songbook
            form = songbook.form(plan, form)
        form = arrangement.with_lengths(plan, form)
        if songcraft.active(plan, "verse_theme"):
            form = [(role,n,e,parts | {"melody_soft"} if role == "Verse" else parts)
                    for role,n,e,parts in form]
        return voices.sections(plan,guitar.sections(plan,form))
    form = SONG_FORMS.get(length)
    if form and form[1] is not None:
        items = form[1]
        if songcraft.active(plan, "verse_lead") or songcraft.active(plan, "verse_theme"):
            items = [(role,n,e,parts | {"melody_soft"} if role == "Verse" else parts)
                     for role,n,e,parts in items]
        return voices.sections(plan,guitar.sections(plan,items))
    return [("Loop", plan["loop_bars"], 1.0, {"drums", "bass", "chords", "melody", "counter"})]


def serialize_sections(plan):
    """JSON-friendly list [[name, bars, energy, sorted_parts], ...] for custom arrangement editing."""
    return [[nm, int(bars), float(en), sorted(pts)] for nm, bars, en, pts in sections(plan)]


def solo_passage(plan):
    """Locate a replaceable solo by player, section and time on the song clock."""
    if not guitar_solo.enabled(plan):
        return None
    player = guitar.soloist(plan)
    if not player:
        return None
    form = sections(plan)
    bridge = any(role == "Bridge" for role, *_ in form)
    hooks = [i for i, (role, *_) in enumerate(form) if role == "Hook"]
    cursor = 0
    for index, (role, size, energy, parts) in enumerate(form):
        first = cursor
        cursor += size
        if player not in parts or not size:
            continue
        # With no bridge, an explicit solo can enter partway into the
        # final hook. A click must cue the break, not the start of that hook.
        final = len(hooks) > 1 and index == hooks[-1]
        for i in range(size):
            bar = arrangement.Bar(role, 0, i, size, final, False, energy, 16)
            if guitar.feature_bar(plan, bar, player, bridge):
                return player, index, (first+i)*240./plan["bpm"]


def solo_part(plan):
    passage = solo_passage(plan)
    return passage[0] if passage else None


def vary_solo(plan, *, restore=False):
    """Try another guitar break without rerolling the hook or the backing band."""
    part = solo_part(plan)
    if not part:
        raise ValueError("Choose an arrangement with a generated guitar solo.")
    design = dict(plan["design"])
    if restore:
        design.pop("solo_seed", None)
        return dict(plan, design=design)
    import random
    def phrase(p):
        track = arrange(p)[0][part]
        return [n[:3] for n in track if int(n[0]//16) in track.solos]
    original = phrase(plan)
    seed = random.randrange(1, 10**9)
    for offset in (0, 1, 2, 3, 5, 8):
        draft = dict(plan, design=dict(design, solo_seed=seed+offset))
        if phrase(draft) != original:
            return draft
    raise ValueError("The solo needs more space. Try a longer section.")


def section_markers(plan):
    """Return [(time_s, section_label)] for placing timeline markers when adding a full song."""
    sps = 60.0 / plan["bpm"] / 4
    bar = 0
    counts = {}
    out = []
    for name, bars, _energy, _parts in sections(plan):
        counts[name] = counts.get(name, 0) + 1
        label = name if name in ("Intro", "Outro", "Bridge", "Pre-Hook", "Loop", "Loop A", "Loop B") else f"{name} {counts[name]}"
        if name=="Pre-Hook" and counts[name]>1 and any((plan.get("design") or {}).get(key)
                for key in ("structure", "section_lengths", "section_parts")):
            label += f" {counts[name]}"
        # The destination project can run at a different sample rate. Round
        # once, on that clock, and reserve milliseconds for the text chart.
        out.append((bar * 16 * sps, label))
        bar += bars
    return out


def song_chords(plan, *, bass_starts=None):
    """The complete harmony guide on the same bar clock as playback and MIDI."""
    form = sections(plan)
    return arrangement.chord_names(plan, form, 0, sum(bars for _, bars, *_ in form), bass_starts=bass_starts)


def chord_chart(plan):
    """Plain text for collaborators. Never infer labels for piano roll edits."""
    names = song_chords(plan)
    if not names:
        return ""
    lines = [f"{plan.get('title') or 'Beat'} · {T.key_name(plan['root'], plan['scale'])} · "
             f"{plan['bpm']:g} BPM · 4/4", "One chord per bar. Bar numbers start at 1."]
    cursor = 0
    for (time, label), (_, bars, _, _) in zip(section_markers(plan), sections(plan)):
        minutes, seconds = divmod(round(time*1000), 60000)
        lines.append(f"\n{minutes}:{seconds/1000:06.3f}  {label}")
        for start in range(cursor, cursor+bars, 4):
            group = names[start:min(cursor+bars, start+4)]
            lines.append(f"{start+1:>3}  | " + " | ".join(group) + " |")
        cursor += bars
    return "\n".join(lines)


def _tile(notes, loop_bars, start_bar, bars, vel_scale=1.0, max_local_step=None):
    out = []
    L = loop_bars * 16
    limit = bars * 16 if max_local_step is None else min(bars * 16, max_local_step)
    for rep in range((bars + loop_bars - 1) // loop_bars):
        for nt in notes:
            st = nt[0] + rep * L
            if st < limit:
                n = list(nt)
                if st + n[1] > limit:
                    n[1] = limit - st
                n[0] = st + start_bar * 16
                n[3] = int(max(1, min(127, round(n[3] * vel_scale))))
                out.append(tuple(n))
    return out


def arrange(plan, *, capture_kit=None):
    if not plan.get("directions"):
        return _perform(plan, capture_kit=capture_kit)
    from . import director_moves
    form = sections(plan)
    chart = ()
    capture = capture_kit
    if any(m["action"] in ("turn", "trade") for m in director_moves.active(plan, form)):
        # The performed chart knows about substitutions and borrowed chords.
        def capture(kit):
            nonlocal chart
            chart = kit.chart
            if capture_kit:
                capture_kit(kit)
    output, length = _perform(plan, capture_kit=capture)
    director_moves.perform(plan, output, form, chart=chart)
    return output, length


def _perform(plan, *, capture_kit=None):
    """Lay the loop out over the song form with Verse kick/808 lock, pre-Hook drops & Hook crashes."""
    if plan.get("reference") and plan.get("rap"):
        plan = dict(plan,rap=None)
    ev = {k: [] for k in PARTS}
    secs = sections(plan)
    if plan.get("writing") == 1 and (plan.get("rhythm") or plan.get("length") != "loop" or plan.get("custom_sections")
                                    or singing.modern(plan)):
        if (plan.get("design") or {}).get("player_edits") and not plan.get("custom_sections"):
            return arrangement.masked_score(plan, secs, capture_kit=capture_kit)
        return arrangement.score(plan, secs, capture_kit=capture_kit)
    breaks = studio_depth.breaks(plan, secs)
    bar = 0
    for idx, (name, bars, energy, parts) in enumerate(secs):
        drop_steps = breaks[idx]
        next_is_hook = (idx + 1 < len(secs) and secs[idx + 1][0] == "Hook")
        has_drop = next_is_hook and name in ("Verse", "Pre-Hook") and drop_steps > 0
        drop_cutoff = (bars * 16 - drop_steps) if has_drop else (bars * 16)
        use_verse_groove = (energy < 0.9 and "drums" in parts)
        evolve = not plan.get("custom_sections") and plan.get("take") and bars >= 8

        if "drums" in parts:
            src = plan["drum_events"] if energy >= 0.9 else plan["drum_events_verse"]
            for rep in range((bars + plan["loop_bars"] - 1) // plan["loop_bars"]):
                for st, v, vel in src:
                    s = st + rep * plan["loop_bars"] * 16
                    if s < bars * 16:
                        # Pre-Hook silence drop: mute non-hat drums across the drop window
                        if has_drop and s >= drop_cutoff and v not in ("hat", "shaker"):
                            continue
                        # 16-bar Verse pacing: thin open-hats in bars 1-4 so bar 5 opens up
                        if name == "Verse" and bars >= 16 and s < 4 * 16 and v == "openhat":
                            continue
                        # Pull the tops back at the start of a verse. Answer with a lift
                        # in its second half, without moving kick/bass anchors.
                        if name == "Verse" and s < 64 and v in ("hat", "shaker"):
                            if abs(s - round(s)) > .12:
                                continue
                            vel = round(vel * .82)
                        if name == "Verse" and s >= 128 and v in ("hat", "shaker", "perc"):
                            vel = min(127, round(vel * 1.1))
                        if evolve and name == "Hook" and 60 <= s < 64 and v in ("hat", "shaker", "openhat"):
                            continue
                        ev["drums"].append((s + bar * 16, v, vel))
            # Downbeat crash cymbal on full-song Hook arrivals
            if name == "Hook" and plan.get("length", "loop") not in ("loop", "loop8"):
                ev["drums"].append((float(bar * 16), "crash", 88))
                if evolve:
                    # Hand the second half of the hook to a rising pickup.
                    triplets = D.STYLES[plan["style"]]["hats"] in ("drill", "trap")
                    for h in range(6 if triplets else 4):
                        st = bar * 16 + 60 + h * (2 / 3 if triplets else 1)
                        ev["drums"].append((st, "hat" if triplets else "shaker", 48 + h * 9))

        if "bass" in parts:
            bass_src = (plan.get("bass_verse") or plan["bass"]) if use_verse_groove else plan["bass"]
            ev["bass"] += _tile(bass_src, plan["loop_bars"], bar, bars,
                                max_local_step=drop_cutoff if has_drop else None)
        if "chords" in parts:
            ev["chords"] += _tile(plan["chords"], plan["loop_bars"], bar, bars,
                                  vel_scale=0.8 if energy < 0.5 else 1.0)
        if "melody" in parts or "melody_soft" in parts:
            phrase = _tile(plan["melody"], plan["loop_bars"], bar, bars,
                           vel_scale=0.7 if "melody_soft" in parts or energy < 0.5 else 1.0)
            if "melody_soft" in parts and "melody" not in parts:
                phrase = [nt for nt in phrase if (int(nt[0] // 16) - bar) % 4 >= 2]
            if evolve and name == "Hook":
                # Echo the hook an octave down for bar seven, then leave the final
                # beat open for a vocal pickup. Keep manual patterns intact.
                phrase = [(s, d, m - 12 if (s // 16 - bar) == 6 and m >= 65 else m, v)
                          for s, d, m, v in phrase if s < (bar + bars) * 16 - 4]
            ev["melody"] += phrase
        if "counter" in parts and plan.get("counter"):
            ev["counter"] += _tile(plan["counter"], plan["loop_bars"], bar, bars,
                                   vel_scale=0.85 if energy < 0.8 else 1.0)
        bar += bars
    return ev, bar


def set_rhythm(plan, field, value):
    choices = {"bass": rhythm.BASS_MODES, "fills": rhythm.FILL_MODES}
    if field not in choices or value not in choices[field]:
        raise ValueError("Unknown groove setting")
    if {"bass","drums"}.intersection(plan.get("edited_parts", ())):
        raise ValueError("The sequencer or piano roll owns this rhythm.")
    return dict(plan, writing=1, rhythm={**(plan.get("rhythm") or rhythm.design(plan)), field:value})


def set_texture(plan, enabled):
    """Allow a dry comparison without changing composition, sound IDs or manual edits."""
    if not plan.get("treatment"):
        raise ValueError("This take has no studio texture.")
    return dict(plan, treatment=dict(plan["treatment"],enabled=bool(enabled)))


def _keep_kick_accents(old, new):
    """The drummer keeps the cue heard on the original take through lead edits."""
    if ((old.get("design") or {}).get("piano_roll") != 1 or not interplay.supported(old)
            or not songcraft.supported(old) or old.get("density") == "original"
            or {"drums", "bass"}.intersection(new.get("edited_parts", ()))
            or "kick_guide" in old["rhythm"]
            or {"melody", "drums"}.intersection(old["design"].get("omit_parts", ()))):
        return
    # Only timing and dynamic accents matter; octave and pitch edits don't
    # require any extra data. Rerolling Drums builds a fresh rhythm and guide.
    before = list(interplay.kick_accents(old))
    if before != list(interplay.kick_accents(new)):
        new["rhythm"] = dict(new["rhythm"], kick_guide=[list(row) for row in before])


def can_follow_melody(plan):
    return ("kick_guide" in (plan.get("rhythm") or {}) and interplay.supported(plan)
            and songcraft.supported(plan) and plan.get("density") != "original"
            and not {"bass", "drums"}.intersection(plan.get("edited_parts", ())))


def follow_melody(plan):
    """Let the same drummer and bassist take their cues from the new lead."""
    if not can_follow_melody(plan):
        raise ValueError("Edit the melody on a generated drum and bass groove first.")
    groove = dict(plan["rhythm"])
    del groove["kick_guide"]
    return dict(plan, rhythm=groove)


def apply_note_edits(plan, updates):
    """Commit absolute piano roll notes without changing another player's input."""
    edited = sorted(set(plan.get("edited_parts", ())) | set(updates))
    result = dict(plan, edited_parts=edited)
    if result.get("octaves"):
        result = T.set_octaves(result, result["octaves"])
    if "counter" in updates and result.get("design"):
        result["design"] = dict(result["design"], version=2)
    for part, notes in updates.items():
        if part not in ("chords", "bass", "melody", "counter"):
            raise ValueError("Choose an instrument in the piano roll.")
        result[part] = [tuple(n) for n in notes]
        if part == "bass":
            result["bass_verse"] = list(result["bass"])
    if "melody" in updates:
        _keep_kick_accents(plan, result)
    return result


def _source_bass(plan):
    """Piano roll register when the writing pattern supplies the notes."""
    notes = sub_bass.place(plan, plan["bass"])
    shift = plan.get("octaves", {}).get("bass")
    return T.transpose_bass(notes, shift) if shift else notes


def pattern_for_editing(plan):
    """Open the performed hook while keeping hand-edited tracks intact."""
    # Directions are a separate layer. Never bake edits or rides into
    # every visit to the underlying pattern when a musician changes a cell.
    if plan.get("directions"):
        plan = plan.copy()
        plan.pop("directions")
    edits = set(plan.get("edited_parts", ()))
    comp = ((plan.get("playing") or {}).get("comp") and "chords" not in edits) or guitar.accompany(plan)
    auto_drums = plan.get("rhythm") and "drums" not in edits
    pattern = dict(plan)
    full_grid = _performed_grid(plan)
    grid_size = plan["loop_bars"] if full_grid else min(4, plan["loop_bars"])
    if not auto_drums and full_grid and len(plan.get("drum_grid_bars", ())) != grid_size:
        pattern["drum_grid_bars"] = D.events_to_grid_bars(plan["drum_events"], bars=grid_size)
    # With a manual grid the bass is already locked to its kicks. Show
    # the same folded octave as playback without arranging the grid again.
    if not auto_drums and "bass" not in edits:
        pattern["bass"] = _source_bass(plan)
    solo_loop = (plan.get("guitar") or {}).get("solo")=="on" and plan["length"] in ("loop","loop8")
    replies = interplay.active(plan, "replies")
    comp = comp or interplay.active(plan, "voicing") or (continuity.active(plan) and "chords" not in edits)
    keyboard = (plan.get("design") or {}).get("keyboard_ranges", {})
    if ("chords" in keyboard or song_lead.active(plan)) and "chords" not in edits:
        comp = True
    shaped = song_lead.active(plan) or songcraft.active(plan) and not edits.intersection(("melody", "counter"))
    if expression.settings(plan) != ("plain", "steady"):
        shaped = True
        comp = "chords" not in edits
    from . import mandolin
    picked = {part for part in ("melody", "counter") if mandolin.active(plan, part)}
    backing = songcraft.active(plan, "open_hook")
    picked.update(k for k in ("melody", "counter") if k in keyboard and k not in edits
                  and (k != "counter" or not voices.active(plan)))
    if not picked and not auto_drums and not comp and not solo_loop and not replies and not shaped and not backing:
        return pattern
    size = plan["loop_bars"]
    # An eight-bar Loop A deliberately omits Counter. In a full song the
    # responding player can enter earlier, so open the actual complete hook.
    start = arrangement.hook_start(sections(plan), size, True) if full_grid or interplay.supported(plan) else None
    counted = (plan.get("design") or {}).get("section_lengths")
    if (not plan.get("custom_sections") and (plan.get("design", {}).get("reduced_band")
            or song_lead.active(plan) or plan.get("design", {}).get("section_parts")
            or plan.get("design", {}).get("player_edits") or counted)
            and plan["length"] not in ("loop", "loop8")):
        from . import compare
        choices = compare.passages(plan)
        if "Hook" in choices and (size == 4 or "Hook ending" in choices or counted or song_lead.active(plan)):
            start = choices["Hook"][0]
            if (counted or song_lead.active(plan)) and "Hook ending" not in choices:
                size = grid_size = 4
    if start is None:
        loop = dict(plan, custom_sections=None, length="loop8" if size==8 else "loop")
        score, _ = arrange(loop)
    else:
        def capture(kit):
            pattern["_drum_prefix"] = start, kit
        full, _ = arrange(plan, capture_kit=capture if auto_drums and can_edit_hooks(plan) else None)
        from . import bass_register
        if bass_register.walking(plan):
            pattern["_bass_starts"] = bass_register.downbeats(full["bass"])
        score = arrangement.excerpt(full, [(start, 16*size)])
    if comp:
        pattern["chords"] = list(score["chords"])
    if replies:
        part = "melody" if voices.active(plan) else "counter"
        pattern[part] = list(score[part])
    if shaped or backing:
        for part in ("melody", "counter"):
            if part not in edits and (part == "melody" or not voices.active(plan)):
                pattern[part] = list(score[part])
    for part in picked:
        pattern[part] = list(score[part])
    if solo_loop:
        for part in ("melody","counter"):
            if getattr(score[part],"solos",None):
                pattern[part] = list(score[part])
    if auto_drums:
        pattern.update(drum_events=score["drums"], drum_grid_bars=D.events_to_grid_bars(score["drums"], bars=grid_size))
        if "bass" not in edits:
            pattern["bass"] = score["bass"]
    if size < plan["loop_bars"]:
        # Keep the rest of the source in the piano roll. Never borrow events
        # from the verse that happens to follow a short chorus.
        for part in ("bass", "chords", "melody", "counter"):
            if pattern[part] is not plan[part] and part not in edits and (part != "bass" or auto_drums):
                source = _source_bass(plan) if part == "bass" else plan[part]
                pattern[part] = [*pattern[part], *(n for n in source if n[0] >= 16*size)]
    return pattern


def _inside_kick(plan):
    return (plan.get("palette") == "session" and (plan.get("design") or {}).get("inside_kick") == 1
            and plan["sounds"].get("drums") in ("kit:melodic_trap", "kit:rnb"))


def _drum_options(plan):
    """Use the same tuning, drumheads and production settings on pads and in the song."""
    kit = plan["sounds"]["drums"].partition(":")[2]
    from . import director_depth, director_hands, director_hats
    treatment = texture.active(plan)
    close = production_mix.studio_kit(plan)
    color = close or production_mix.room_kit(plan)
    if treatment and color and kit in S.session.KITS and S.session.installed():
        treatment = dict(treatment, recorded_kit=color, close_mics=bool(close))
        if close and hi_hats.pressure(plan):
            treatment["hat_pressure"] = True
    if treatment and song_lead.active(plan):
        treatment = dict(treatment, hand_kit=kit)
    return dict(variant=plan.get("kit_variant", plan["seed"] % 4),
                studio_bank=(plan.get("design") or {}).get("studio_bank") == 1,
                setup=S.session.kit_setup(plan), treatment=treatment,
                brush_touch=(plan.get("design") or {}).get("country_performance") == 1,
                acoustic=plan.get("palette") == "acoustic", country_feel=country_player.kit(plan),
                inside_kick=_inside_kick(plan), hand_mic=backbeat.recording(plan), hat_pitch=hi_hats.tuning(plan),
                hat_touch=hi_hats.touch(plan), director_kit=director_depth.kit(plan),
                director_hand=director_hands.player(plan), director_stick=director_hats.player(plan))


@S.session.read_banks()
def audition_step(plan, grid, bar, voice, step, sr, *, performed=(), samples=None, prefix=None):
    """Play one sequencer cell, including the roll, on the selected kit.

    Swing the complete figure first. Retain earlier cells for sample selection,
    then move the first played stroke to time zero to keep the pad responsive.
    """
    if prefix and isinstance(prefix[1], arrangement.HookKit):
        # A four-bar opening hook can precede the eight-bar editor. Pending
        # cells also change that hook and thus the sample rotation here.
        start, kit = prefix
        _, edits = _hook_grid(plan, grid, performed, prefix)
        events = kit.play(edits)
        bar += start//16
    else:
        events, _ = D.apply_grid_bars_to_events(grid, plan["style"], performed=performed,
                                               players=grid_kit(plan)[1])
        if prefix:
            start, history = prefix
            bar += start//16
            events = [*history, *((t+start, v, w) for t, v, w in events)]
    samples = portable_kit.playback(plan, sr, samples)
    raw = S.render_drums(plan["sounds"]["drums"].partition(":")[2], events, 15./plan["bpm"],
                         .55, sr, D.swing_for(plan), samples=samples, pad=(bar, voice, step),
                         **_drum_options(plan))
    if not raw:
        return None
    audio = np.zeros_like(next(iter(raw.values())))
    for sound in raw.values():
        audio += sound*.65
    fade = min(len(audio), round(sr*.015))
    audio[-fade:] *= np.linspace(1., 0., fade, dtype=np.float32)[:, None]
    return audio/max(1., float(np.max(abs(audio)))/.85)


@S.session.read_banks()
def audition_notes(plan, part, notes, sr, *, start=0., length=None, samples=None):
    """Play the piano roll's written notes through their actual instrument.

    A single key uses a short gate. A scrolled window includes the attacks
    before it, so a held string or 808 slide continues at the right pitch.
    Keep these edits and any captured samples local to the preview.
    """
    if part not in ("melody", "chords", "counter", "bass"):
        raise ValueError("Choose a piano roll part.")
    if not notes:
        return None
    sps = 15./plan["bpm"]
    single = length is None
    if single:
        start = 0.
        length = (.48 if part == "bass" else .34)/sps
        notes = [(0., length, *notes[0][2:])]
    stop = start+length
    if start < 0 or length <= 0 or stop > 16*plan["loop_bars"]:
        raise ValueError("Choose a passage inside the pattern.")
    notes = sorted((tuple(n) for n in notes if n[0] < stop), key=lambda n: (n[0], n[2]))
    if not notes:
        return None
    local = dict(plan, custom_sections=None, length="loop8" if plan["loop_bars"] == 8 else "loop",
                 edited_parts=sorted({part, *plan.get("edited_parts", ())}))
    if part == "counter" and singing.modern(local):
        local["vocal_hook"] = dict(local["vocal_hook"], muted=[])
        role = "cut" if local["vocal_hook"]["mode"] == "chop" else "lead"
        voice = singing.Score()
        voice.place([(*n, role) for n in notes], 0, 16*plan["loop_bars"])
        notes = voice
    bars = max(1, int(np.ceil(stop/16)))
    raw, _ = _play_score(local, sr, None, samples, (part,), ({part: notes}, bars))
    first = round(start*sps*sr)
    end = round((stop*sps+(.25 if single else .4))*sr)
    audio = raw[part][first:end].copy()
    peak = float(np.max(np.abs(audio))) if len(audio) else 0.
    if peak < 1.e-7:
        return None
    audio *= min(1.15 if single else 5., .8/peak)
    if first:
        attack = min(len(audio), round(.002*sr))
        audio[:attack] *= np.linspace(0., 1., attack, dtype="f")[:, None]
    fade = min(len(audio), round(.023*sr))
    audio[-fade:] *= np.linspace(1., 0., fade, dtype="f")[:, None]
    return audio


@S.session.read_banks()
def render_raw(plan, sr=44100, progress=None, samples=None, parts=None, *, region=None):
    """Shared synthesis path for the workstation, partial edits and offline exports."""
    return _play_score(plan, sr, progress, samples, parts, arrange(plan), region)


def _play_score(plan, sr, progress, samples, parts, arranged, region=None):
    samples = portable_kit.playback(plan, sr, samples)
    rep = progress or (lambda *a: None)
    score, bars = arranged
    ev = score
    if region is not None:
        start, section = region
        if start < 0 or start % 16 or section[1] <= 0 or start+section[1]*16 > bars*16:
            raise ValueError("Choose complete bars inside this arrangement.")
        bars = section[1]
        ev = arrangement.excerpt(score, [(start, bars*16)])
    sps = 60.0 / plan["bpm"] / 4
    total_s = bars * 16 * sps
    sw = D.swing_for(plan)
    stems = {}
    todo = parts or PARTS
    # A note still ringing at the bar line is part of the first chord's
    # recorded sound. A reverse swell can put that release several beats
    # into the audition. Play one preceding bar, without adding it to the
    # excerpt's score, clock, echoes or length. Never open a muted chair.
    chord_start = (max(0, start-16) if region is not None and start and "chords" in section[3]
                   and ev.get("chords") else None)

    def record(part, player, written, notes, swing, expressive, *, skip=(), clip=None):
        vocal = part == "counter" and singing.modern(plan)
        if vocal and singing.BANK.is_file():
            # The singer's identity, vowel changes and chopped replies use
            # absolute phrase positions, even in a four-bar comparison.
            return singing.render(plan, notes, sps, total_s, sr,
                                  window=(start, start+bars*16) if region is not None else None)
        if part == "melody" and (plan.get("instrument_clip") or {}).get("enabled"):
            from .instrument import render
            # The recorded slice depends on the bar within the real
            # section, including when auditioning just a hook ending.
            return render(plan["instrument_clip"], notes, sps, total_s, sr, swing, sections(plan),
                          window=(start, start+bars*16) if region is not None else None)
        history = ()
        played = notes
        crop = 0
        origin, duration = 0, total_s
        if clip is not None:
            origin, end = clip
            duration = (end-origin)*sps
            notes = [(t-origin, *row) for t, *row in notes]
        elif region is not None:
            # Apply timing, articulation and pitch once on the full score.
            # Count written attacks: the first bow can lead the downbeat.
            origin = start
            if part == "chords" and chord_start is not None:
                origin = chord_start
                crop = round(start*sps*sr)-round(origin*sps*sr)
                duration += (crop+1)/sr
            first = sum(t < origin for t, *_ in written)
            count = sum(origin <= t < start+bars*16 for t, *_ in written)
            ordered = sorted(notes, key=lambda n: n[0])
            history = ordered[:first]
            notes = [(t-origin, *row) for t, *row in ordered[first:first+count]]
        if vocal:
            notes = [n[:4] for n in notes]
        treatment = texture.active(plan) if part == "bass" else None
        if part == "bass" and (bass_profile := studio_depth.sub_profile(plan)):
            treatment = dict(plan["treatment"], sub_profile=bass_profile)
        if part == "bass" and (tone := sub_bass.voice(plan)):
            treatment = dict(treatment, sub_voice=tone, sub_harmonics=sub_bass.harmonics(plan))
            if treatment["sub_harmonics"] and plan.get("director"):
                from . import director_depth
                if director_depth.stage(plan, "bass"):
                    treatment["director_weight"] = True
        if part == "bass" and plan.get("director"):
            from . import director_low
            if touch := director_low.player(plan):
                treatment = dict(treatment or {}, bass_touch=touch)
        audio = S.render_notes(player["sounds"].get(part, "synth:arp"), notes, sps, duration, sr,
                               swing, drive=plan.get("bass_drive") if part == "bass" else None,
                               expressive=expressive, treatment=treatment,
                               natural=expressive and (plan.get("design") or {}).get("performance") == 2,
                               align=recorded_tone.alignment(player, part),
                               studio_bank=(plan.get("design") or {}).get("studio_bank") == 1,
                               section=performance.section(player, part), history=history,
                               offset=origin, skip=skip, focused=song_lead.active(plan))
        if crop:
            audio = audio[crop:crop+int((total_s+2.5)*sr)]
        if part == "chords" and country_player.doubles(plan):
            country_player.double(audio, played, plan, sections(plan), sr,
                                  window=(start, start+bars*16) if region is not None else None)
        return audio

    def play(part):
        if part == "chords":
            first, second, skip = performance.chord_players(plan, score[part])
            main = record(part, *first, skip=skip)
            if second is None:
                return main
            _, lo, hi = beat_switch.key_window(plan)
            if region is not None and ((chord_start if chord_start is not None else start) >= hi
                                       or start+bars*16 <= lo):
                return main
            # Only allocate a second stereo buffer for the actual switch.
            # Include early bow attacks and the patch's own release tail.
            clip = (max(0, lo-2), hi) if region is None else None
            at = round(clip[0]*sps*sr) if clip else 0
            guest = record(part, *second, clip=clip)
            levels = production_mix.trade_levels((first, second), sr, part)
            production_mix.trade(main[at:at+len(guest)], guest[:len(main)-at], sr, levels, relative=1.)
            return main
        takes = performance.players(plan, part, score.get(part) or [])
        levels = production_mix.trade_levels(takes, sr) if len(takes) > 1 else None
        main = record(part, *takes[0])
        if len(takes) > 1:
            production_mix.trade(main, record(part, *takes[1]), sr, levels)
        return main

    if "drums" in todo:
        rep("Drums…", 0.1)
        kit = plan["sounds"]["drums"].split(":", 1)[1]
        stems["drums"] = S.render_drums(kit, score["drums"], sps, total_s, sr, sw, samples,
                                        **_drum_options(plan),
                                        window=(start, start+bars*16) if region is not None else None)
    if "bass" in todo:
        rep("808 / bass…", 0.25)
        sid = plan["sounds"]["bass"]
        if sid == "synth:808" and samples and samples.get("808") is not None and plan["sounds"]["drums"] == "kit:ref":
            stems["bass"] = _render_808_sample(score["bass"], sps, total_s, sr, samples["808"],
                                               samples.get("808_midi", 36), swing=sw,
                                               window=(start, start+bars*16) if region is not None else None)
        else:
            stems["bass"] = play("bass")
    if "chords" in todo:
        rep("Chords…", 0.4)
        stems["chords"] = play("chords")
    if "melody" in todo:
        rep("Melody…", 0.55)
        stems["melody"] = play("melody")
    if "counter" in todo:
        rep("Counter-melody…", 0.65)
        stems["counter"] = play("counter")
    return stems, ev


@S.session.read_banks()
def render_units(plan, sr=44100, progress=None, samples=None, *, reuse=None, arranged=None):
    """Play and mix one part at a time. Only keep fader-ready buses for a long song.

    All instruments see the same performed score, including the other parts'
    kicks and lead lines. Retain summing order even if only one bus changed.
    """
    arranged = arranged if arranged is not None else arrange(plan)
    return dict(_iter_units(plan, sr, progress, samples, arranged, reuse=reuse))


def _iter_units(plan, sr, progress, samples, arranged, *, reuse=None, skip=(), order=PARTS):
    """A workstation caches these buses. A single stereo export can consume each immediately."""
    score, bars = arranged
    sps = 15. / plan["bpm"]
    frames = int((bars * 16 * sps + 2.5) * sr)
    for i, part in enumerate(order):
        if part in skip:
            continue
        if reuse and part in reuse and len(reuse[part]) == frames:
            yield part, reuse[part]
            continue
        if progress:
            progress(f"Playing {PART_LABEL[part].lower()}…", .07 + .84*i/len(PARTS))
        raw, _ = _play_score(plan, sr, None, samples, (part,), arranged)
        if part == "drums" and not raw[part]:
            del raw
            continue
        if progress:
            progress(f"Mixing {PART_LABEL[part].lower()}…", .07 + .84*(i+.4)/len(PARTS))
        unit = process_stems(plan, raw, score, sr, sps, apply_user_gains=False)[part]
        del raw
        yield part, unit
        del unit


def render(plan, sr=44100, progress=None, samples=None, parts=None):
    stems, ev = render_raw(plan, sr, progress, samples, parts)
    sps = 60.0 / plan["bpm"] / 4
    if progress:
        progress("Mixing and mastering…", 0.78)
    mix = mixdown(plan, stems, ev, sr, sps)
    return stems, mix


def _render_808_sample(notes, sps, total_s, sr, smp, smp_midi, swing=0.0, *, window=None):
    n_out = int((total_s + 2.5) * sr)
    mono = np.zeros(n_out, np.float32)
    prev_end = 0
    origin = round(window[0]*sps*sr) if window else 0
    for nt in sorted(notes, key=lambda x: x[0]):
        st, ln, m, v = nt[:4]
        if window and not window[0] <= st < window[1]:
            continue
        g = nt[4] if len(nt) > 4 else None
        t = D.apply_swing(st, swing) * sps
        y = D.synth_808(m, ln * sps, sr, glide_to=g, sample=smp, sample_midi=smp_midi) * (v / 127.0)
        i = int(max(0.0, t) * sr) - origin
        if i < 0:
            y, i = y[-i:], 0
        if i < n_out:
            S._choke_monophonic(mono, i, prev_end, sr)
            j = min(n_out, i + len(y))
            mono[i:j] += y[: j - i]
            prev_end = max(prev_end, j)
    return np.stack([mono, mono], 1)


GAINS = {"drums": 0.95, "bass": 0.75, "chords": 0.30, "melody": 0.38, "counter": 0.24}
STEM_RMS_TARGET = {"chords": 0.20, "melody": 0.22, "counter": 0.16}


def _rms_level(a, target_rms=0.20, max_peak=0.85):
    """Calibrate musical stems by active-region RMS so sparse counter-chimes aren't boosted like dense pads."""
    a = np.asarray(a, np.float32)
    if not len(a):
        return a
    mag = dsp._detector(a)
    pk = float(mag.max())
    if pk < 1e-6:
        return a
    active = mag[mag > max(1e-4, pk * 0.06)]
    rms = float(np.sqrt(np.mean(active ** 2))) if len(active) else pk * 0.5
    scale = min(target_rms / max(rms, 1e-6), max_peak / pk)
    return a * scale


def performance_changes(old, new):
    """Parts whose recorded performance can change without any new score events."""
    if (old.get("swing") != new.get("swing") or
            (old.get("design") or {}).get("swing_division") != (new.get("design") or {}).get("swing_division")):
        return set(PARTS)
    dirty = set(old.get("edited_parts", ())) ^ set(new.get("edited_parts", ()))
    if old.get("director") or new.get("director"):
        from . import director_depth, director_hands, director_hats
        if (director_depth.kit(old) != director_depth.kit(new)
                or director_hands.player(old) != director_hands.player(new)
                or director_hats.player(old) != director_hats.player(new)):
            dirty.add("drums")
        from . import director_low
        if (director_depth.stage(old, "bass") != director_depth.stage(new, "bass")
                or director_low.player(old) != director_low.player(new)):
            dirty.add("bass")
    if old.get("director") != new.get("director"):
        from . import director_color
        if (old.get("director") or {}).get("handoffs") != (new.get("director") or {}).get("handoffs"):
            dirty.update(("melody", "chords"))
        if (old.get("director") or {}).get("string_touch") != (new.get("director") or {}).get("string_touch"):
            dirty.add("melody")
        dirty.update(k for k in ("melody", "chords")
                     if director_color.player(old, k) != director_color.player(new, k))
    if old.get("embedded_kit") != new.get("embedded_kit") and new["sounds"].get("drums") == "kit:ref":
        dirty.add("drums")
    dirty.update(k for k in PARTS if old["sounds"].get(k) != new["sounds"].get(k))
    if ("drums" in dirty and new["sounds"].get("bass") == "synth:808"
            and "kit:ref" in (old["sounds"].get("drums"), new["sounds"].get("drums"))):
        # The imported 808 lives with the drum samples. Switching into or
        # out of this kit changes the dry bass, even at identical pitches.
        dirty.add("bass")
    if old.get("vocal_hook") != new.get("vocal_hook") or singing.throw_slots(old) != singing.throw_slots(new):
        dirty.add("counter")
    def guest(p):
        return p["vocal_hook"]["sound"] if songcraft.active(p, "trade_leads") else None
    if guest(old) != guest(new) or guest(new) and sections(old) != sections(new):
        dirty.add("melody")
    elif guest(new) and (recorded_tone.alignment(old, "melody", guest(old)) !=
                         recorded_tone.alignment(new, "melody", guest(new))):
        dirty.add("melody")
    if beat_switch.key_window(old) != beat_switch.key_window(new):
        dirty.add("chords")
    if old.get("player_feel") != new.get("player_feel"):
        dirty.update(k for k, sound in new["sounds"].items()
                     if sound.startswith("live:") and k not in new.get("edited_parts", ()))
        if (guest(new) or "").startswith("live:"):
            dirty.add("melody")
    if (old.get("design") or {}).get("bar_expression") != (new.get("design") or {}).get("bar_expression"):
        dirty.update(("melody", "counter"))
    if (old.get("design") or {}).get("voice_leading") != (new.get("design") or {}).get("voice_leading"):
        dirty.update(k for k in ("chords", "melody", "counter") if guitar.active(new, k))
    if (old.get("guitar") or {}).get("fret_touch") != (new.get("guitar") or {}).get("fret_touch"):
        dirty.update(k for k in ("melody", "counter") if guitar.active(new, k))
        if guest(new) in guitar.SOUNDS:
            dirty.add("melody")
    if (old.get("design") or {}).get("comp_phrasing") != (new.get("design") or {}).get("comp_phrasing"):
        dirty.add("chords")
    if pre_hook.follows_voice(old) != pre_hook.follows_voice(new):
        dirty.add("melody")
    if (studio_depth.active(old) != studio_depth.active(new)
            or studio_depth.active(new) and (sections(old) != sections(new)
                or studio_depth.breaks(old, sections(old)) != studio_depth.breaks(new, sections(new)))):
        dirty.update(("chords", "melody", "counter"))
    elif studio_depth.active(new) and (studio_depth.arrivals(old, sections(old))
                                      != studio_depth.arrivals(new, sections(new))):
        dirty.add("chords")
    old_band, new_band = country_player.band_performance(old), country_player.band_performance(new)
    if old_band != new_band:
        if "highway" in (old_band, new_band):
            dirty.update(("chords", "drums", "melody"))
        elif old["sounds"].get("melody") in guitar.SOUNDS:
            dirty.add("melody")
    if (country_player.kit(old) != country_player.kit(new)
            or country_player.phrasing(old, "drums") != country_player.phrasing(new, "drums")
            or backbeat.recording(old) != backbeat.recording(new)
            or hi_hats.tuning(old) != hi_hats.tuning(new)
            or hi_hats.pressure(old) != hi_hats.pressure(new)
            or hi_hats.touch(old) != hi_hats.touch(new)
            or _inside_kick(old) != _inside_kick(new)
            or S.session.kit_setup(old) != S.session.kit_setup(new)
            or production_mix.room_kit(old) != production_mix.room_kit(new)
            or production_mix.studio_kit(old) != production_mix.studio_kit(new)):
        dirty.add("drums")
    if (studio_depth.sub_profile(old) != studio_depth.sub_profile(new)
            or sub_bass.voice(old) != sub_bass.voice(new)
            or sub_bass.harmonics(old) != sub_bass.harmonics(new)
            or sub_bass.low(old) != sub_bass.low(new)
            or sub_bass.melodic(old) != sub_bass.melodic(new)):
        dirty.add("bass")
    if ((old.get("design") or {}).get("country_performance") !=
            (new.get("design") or {}).get("country_performance")
            or (old.get("design") or {}).get("country_motion") != (new.get("design") or {}).get("country_motion")
            or country_lines.enabled(old) != country_lines.enabled(new)):
        # The same written key can use a different steel pickup or draw
        # pressure. The brush mic and verse level also follow this player.
        dirty.update(("melody", "chords", "counter", "drums"))
    if (old.get("design") or {}).get("period") != (new.get("design") or {}).get("period"):
        dirty.update(("melody", "chords", "counter", "bass", "drums"))
    if auto_mix.supported(old) != auto_mix.supported(new):
        # Guitar pitch analysis travels with the performance version.
        dirty.update(("melody", "chords", "counter"))
    if song_lead.active(old) != song_lead.active(new):
        # A piano may also appear as a guest on a switch or handover.
        # Stacked backbeats have a separate palm attack in the new takes.
        dirty.update(("melody", "chords", "counter", "drums"))
    if performance.section(old, "chords") != performance.section(new, "chords"):
        dirty.add("chords")
    if (guitar.country_acoustic(old) != guitar.country_acoustic(new)
            or (old.get("design") or {}).get("country_pick") != (new.get("design") or {}).get("country_pick")):
        dirty.add("chords")
    if country_player.doubles(old) != country_player.doubles(new) or (
            country_player.doubles(new) and sections(old) != sections(new)):
        dirty.add("chords")
    if ((old.get("design") or {}).get("country_plucks") != (new.get("design") or {}).get("country_plucks")
            and new["sounds"].get("melody") == "live:banjo"):
        dirty.add("melody")
    if (old.get("design") or {}).get("country_release") != (new.get("design") or {}).get("country_release"):
        if new["sounds"].get("chords") == "live:guitar":
            dirty.add("chords")
        if (new.get("playing") or {}).get("country") == "brushes":
            dirty.update(part for part in ("melody", "counter") if new["sounds"].get(part) == "live:solo")
    for part in ("melody", "counter", "chords", "bass"):
        if recorded_tone.alignment(old, part) != recorded_tone.alignment(new, part):
            dirty.add(part)
        if new["sounds"].get(part) in ("live:solo", "live:harmonica") and (
                country_player.active(old, part) != country_player.active(new, part)
                or country_player.phrasing(old, part) != country_player.phrasing(new, part)):
            dirty.add(part)
    if (singing.modern(new) and singing.vocal_takes.active(old) != singing.vocal_takes.active(new)):
        dirty.add("counter")
    return dirty


def score_changes(before, after):
    """Tuple equality alone misses changes to a singer, string or solo marker."""
    return {part for part in PARTS if before[part] != after[part] or any(
        getattr(before[part], key, None) != getattr(after[part], key, None)
        for key in ("roles", "fingers", "solos", "landings", "steel_chords"))}


def reusable_units(old, new, before, after, changed, cached):
    """Retain only unaffected unit-gain buses for a same-length, same-rate edit."""
    if any((p.get("design") or {}).get("section_parts") for p in (old, new)):
        # The notes can be identical while the previous release now stops
        # at a requested rest, including after a change of player.
        masks = [[list(arrangement.section_rests(p, sections(p), part)) for part in PARTS] for p in (old, new)]
        if masks[0] != masks[1]:
            return {}
    if production_mix.active(old) != production_mix.active(new):
        return {}
    if production_mix.active(new) and sections(old) != sections(new):
        return {}
    if continuity.active(old) != continuity.active(new):
        return {}
    if studio_depth.active(old) != studio_depth.active(new):
        return {}
    if studio_depth.active(new) and sections(old) != sections(new):
        return {}
    if (old.get("design") or {}).get("performance") != (new.get("design") or {}).get("performance"):
        return {}
    if (old.get("rhythm") or {}).get("groove_version") != (new.get("rhythm") or {}).get("groove_version"):
        return {}
    if not cached or any(old.get(k) != new.get(k) for k in
                         ("bpm", "swing", "lofi", "vocal_pocket", "humanize", "arrangement_seed",
                          "treatment", "palette", "rap", "guitar", "density")):
        return {}
    notes_changed = score_changes(before, after)
    dirty = set(changed) | performance_changes(old, new) | notes_changed
    if production_mix.active(new):
        dirty.update(part for part in ("melody", "bass", "chords", "counter")
                     if production_mix.player_margin(old, part) != production_mix.player_margin(new, part))
    if pocket_mix.enabled(old) != pocket_mix.enabled(new):
        return {}
    if (pocket_mix.balance_strums(old) != pocket_mix.balance_strums(new)
            or "drums" in notes_changed and pocket_mix.balance_strums(new)):
        dirty.add("chords")
    if old.get("vocal_fit") != new.get("vocal_fit"):
        # The envelope and breath map can change without moving a MIDI note.
        dirty.update(("chords", "melody", "counter", "bass"))
    if (old.get("songbook") != new.get("songbook") or
            any((old.get("design") or {}).get(k) != (new.get("design") or {}).get(k)
                for k in ("phrase_development", "theme_accompaniment"))):
        dirty.update(("chords", "melody", "counter", "bass"))
    if pocket_mix.enabled(new) and (
            old.get("chord_rhythm") != new.get("chord_rhythm") or
            ({"drums", "bass"}.intersection(notes_changed) and
             pocket_mix.bed_bars(before) != pocket_mix.bed_bars(after))):
        dirty.update(("chords", "melody"))
    if (old.get("design") or {}).get("studio_bank") != (new.get("design") or {}).get("studio_bank"):
        dirty.update(part for part, sid in new["sounds"].items()
                     if sid.startswith(("sf:", "dexed:", "surge:")) or sid[4:] in S.KIT_PRESET)
    if (old.get("design") or {}).get("echo_pocket") != (new.get("design") or {}).get("echo_pocket"):
        dirty.add("melody")
    if studio_depth.active(new) and production_mix.active(new):
        if any(old["design"].get(k) != new["design"].get(k)
               for k in ("section_balance", "verse_lead", "verse_theme")):
            dirty.update(("chords", "melody", "counter"))
        if production_mix.bridge_lead(old) != production_mix.bridge_lead(new):
            dirty.add("counter")
        for part in ("bass", "melody", "counter"):
            if production_mix.tone(old, part) != production_mix.tone(new, part):
                dirty.add(part)
    if sends.controls(old) != sends.controls(new):
        dirty.update(part for part in sends.PARTS if sends.route(old, part) != sends.route(new, part))
    if (production_mix.kit_presence(old) != production_mix.kit_presence(new)
            or production_mix.balance_hats(old) != production_mix.balance_hats(new)):
        dirty.add("drums")
    if studio_depth.active(new):
        if old.get("transitions") != new.get("transitions"):
            dirty.update(("chords", "melody"))
        if (old.get("vocal_hook") != new.get("vocal_hook") or
                new.get("vocal_hook") and "counter" in notes_changed):
            dirty.update(("melody", "chords"))
    if old.get("instrument_clip") != new.get("instrument_clip"):
        dirty.add("melody")
    old_reply, new_reply = interplay.reply_part(old), interplay.reply_part(new)
    if old_reply != new_reply:
        dirty.update((old_reply, new_reply))
    if old.get("effect")!=new.get("effect"):
        dirty.update(motion.PART.get((p.get("effect") or {}).get("mode")) for p in (old,new))
    elif (new.get("effect") or {}).get("placement") and sections(old) != sections(new):
        dirty.add(motion.PART.get(new["effect"]["mode"]))
    if ((new.get("effect") or {}).get("mode") in motion.CHORD_WINDOWS
            and (sections(old) != sections(new) or old.get("transitions") != new.get("transitions"))):
        dirty.add("chords")
    if balance.active(new):
        if production_mix.active(new) and (before["counter"] != after["counter"]
                or old.get("vocal_hook") != new.get("vocal_hook")):
            dirty.add("melody")
        if before["melody"] != after["melody"]:
            dirty.update(("chords", "counter"))
        if before["counter"] != after["counter"]:
            dirty.add("chords")
        if old.get("edited_parts") != new.get("edited_parts"):
            dirty.update(("chords", "counter"))
    if "drums" in dirty:
        # Kick timing controls sidechain envelopes on the other buses.
        kicks = lambda ev: [s for s, v, _ in ev["drums"] if v == "kick"]
        if kicks(before) != kicks(after):
            return {}
    if any(old.get(k) != new.get(k) for k in ("bass_drive", "distort808")) or (
            old["sounds"]["drums"] != new["sounds"]["drums"]):
        dirty.add("bass")
    # Older takes baked a fixed EQ into the cached unit buses. Never
    # carry that EQ over a bypass, an unmask change or a format change.
    def legacy_eq(plan):
        return (not auto_mix.supported(plan) and finisher.active(plan)
                and finisher.config(plan)["unmask"])
    if legacy_eq(old) != legacy_eq(new):
        dirty.update(("bass", "chords", "counter"))
    return {part: a for part, a in cached.items() if part not in dirty}


@render_dsp.rendering()
def process_stems(plan, stems, ev, sr, sps, apply_user_gains=True, progress=None, reuse=None):
    """Raw stems -> mixed (not mastered) unit-calibrated stems: cleanup, EQ, dynamics, space."""
    from . import mixing as M
    swing = D.swing_for(plan)
    kicks_s = [D.apply_swing(st, swing) * sps for st, v, _ in ev["drums"] if v == "kick"]
    n = max(len(a) if not isinstance(a, dict) else max(len(x) for x in a.values())
            for a in stems.values() if a is not None and (not isinstance(a, dict) or a))
    duck = None
    user_gains = (plan.get("gains") or {}) if apply_user_gains else {}
    reply = interplay.reply_part(plan)
    local = not plan.get("custom_sections") and any((plan.get("design") or {}).get(k)
                                                   for k in ("section_parts", "player_edits"))
    mix_sections = sections(plan) if local or production_mix.active(plan) or studio_depth.active(plan) else ()
    out = {}
    omit = () if plan.get("custom_sections") else (plan.get("design") or {}).get("omit_parts", ())
    for index, (part, a) in enumerate(stems.items()):
        if a is None or (isinstance(a, dict) and not a):
            continue
        if part in omit:
            # An absent instrument must not produce hiss or effect tails.
            # Keep the silent buffer so an all-rest edit still has a clock.
            out[part] = np.broadcast_to(np.zeros((1, 2), np.float32), (n, 2))
            continue
        if not apply_user_gains and reuse and part in reuse and len(reuse[part]) == n:
            out[part] = reuse[part]
            continue
        if progress:
            progress(f"Mixing {PART_LABEL[part].lower()}…", .71 + .2 * index / len(stems))
        if part == "drums":
            y = _peak(M.drums_bus(a, sr, plan, ev["drums"]), 0.82)
        elif part == "bass":
            y = _peak(M.bass_bus(_peak(M._fit(a, n)), sr, plan, kicks_s), 0.82)
        else:
            if duck is None:
                depth = .22 if country_trap.active(plan) else .09 if plan["style"]=="country" else .35
                duck = M._duck(kicks_s, n, sr, depth=depth,
                               release=min(.21, 1.5 * sps), attack_ms=3.5)
            source = studio_depth.print_space(_peak(M._fit(a, n)), sr, plan, part, ev, mix_sections)
            y_bus = M.music_bus(source, sr, plan, part, duck, score=ev)
            del source
            y = _rms_level(y_bus, target_rms=STEM_RMS_TARGET.get(part, 0.20), max_peak=0.85)
            del y_bus
        fader = float(user_gains.get(part, 1.0))
        post_fader = part == reply or balance.active(plan)
        g_mult = 1.0 if post_fader else fader
        if part == "bass" and plan["sounds"]["drums"][4:] in S.session.KITS:
            g_mult *= .83 if plan["sounds"]["bass"] == "synth:808" else .86
        if part == "melody" and plan["sounds"]["melody"].startswith("live:"):
            g_mult *= 1.13
            if (plan.get("rap") or {}).get("lane")=="bay" and plan["sounds"][part]=="live:clavi":
                g_mult *= .76
        if plan.get("rhythm"):
            if part=="bass":
                g_mult *= 1.23 if plan["sounds"]["bass"]=="synth:808" else 1.09
            elif part=="counter":
                g_mult *= .66 if plan["sounds"][part]=="live:trumpet" else .86
            elif part=="melody" and plan["sounds"][part] in ("live:trumpet","live:pizz"):
                g_mult *= .84
        if texture.active(plan) and (part in ("bass", "drums") or not country_trap.active(plan)):
            if part=="melody":
                g_mult *= .81
            elif part=="counter":
                g_mult *= .72
            elif part=="chords":
                g_mult *= 1.24
            elif part=="bass" and plan["sounds"]["bass"]=="synth:808":
                g_mult *= .93
        if rap.steady(plan):
            if part=="bass" and plan["sounds"][part]=="synth:808":
                g_mult *= .84
            elif part=="chords" and guitar.accompany(plan):
                g_mult *= 1.15
            elif part=="melody" and guitar.active(plan,part):
                g_mult *= 1.15 if plan["sounds"][part] in ("live:clean","live:jazzgtr") else .87
            elif part=="chords" and plan["sounds"][part]=="live:stage73":
                g_mult *= 1.25
        if part=="counter" and voices.active(plan):
            g_mult *= 2.15
            if plan["vocal_hook"]["mode"] == "duet":
                g_mult *= 1.23
        if plan["style"]=="country" and not country_trap.rhythm_bus(plan, part):
            g_mult *= {"chords":1.63, "melody":.77, "drums":.54, "bass":.69, "counter":.72}[part]
            if part=="chords" and plan["sounds"][part]=="live:steelgtr":
                g_mult *= .68
            if part=="melody" and plan["sounds"][part]=="live:banjo":
                g_mult *= 1.37
        if plan["sounds"].get(part) in ("live:harmonica", "live:brass"):
            g_mult *= .76
        if part=="chords" and plan["style"]=="boombap" and (plan.get("playing") or {}).get("comp"):
            g_mult *= 1.27
        out[part] = M._fit(y, n) * GAINS.get(part, 0.5) * g_mult
        # Reused stems already have this adjustment. Never attenuate cached audio in place.
        if part == "melody" and plan.get("vocal_pocket"):
            out[part] *= .80 if plan["sounds"].get("melody") in ("synth:bell", "synth:cowbell") else .92
        if part == reply:
            M.lift_replies(out[part], sr, plan, part, ev.get(part, ()), sections(plan))
        balance.calibrate(out[part], sr, plan, part)
        balance.make_room(out[part], sr, plan, part, ev, sps)
        if mix_sections:
            production_mix.ride(out[part], sr, plan, part, mix_sections, sps, score=ev)
        pocket_mix.shape(out[part], sr, plan, part, ev)
        if part == "drums" and plan.get("director"):
            from . import director_hands
            director_hands.ease_exposed(out[part], sr, plan, ev["drums"])
        if plan.get("vocal_fit"):
            from . import vocal_backing
            vocal_backing.ride(out[part], sr, plan, part)
        if finisher.active(plan) and not auto_mix.supported(plan):
            out[part] = finisher.polish_stem(part, out[part], sr, plan, score=ev)
        if local:
            studio_depth.close_tails(out[part], sr, arrangement.section_rests(plan, mix_sections, part), sps*sr)
        if post_fader:
            out[part] *= fader
        if apply_user_gains and auto_mix.has_rides(plan):
            from . import director_moves
            out[part] = director_moves.ride(plan, sr, part, out[part], consume=True)
    return out


def mix_mutes(plan, mutes=None):
    """Resolve the saved mixer unless the caller supplied an explicit monitor mix."""
    if mutes is not None:
        return set(mutes)
    mixer = plan.get("mixer") or {}
    solo = set(PARTS).intersection(mixer.get("solo", ()))
    buses = {*PARTS, "fx"}
    return buses-solo if solo else buses.intersection(mixer.get("muted", ()))


def _fx_level(plan, audio, muted):
    """Keep the cached transitions at unity for later fader moves."""
    if audio is None or "fx" in muted:
        return None
    level = float((plan.get("gains") or {}).get("fx", 1.))
    return audio if level == 1. else audio*level


def _add_bus(mix, audio, gain):
    if gain == 1.:
        mix += audio
    elif gain:
        for start in range(0, len(mix), 131072):
            mix[start:start+131072] += audio[start:start+131072] * gain


@S.session.read_banks()
def render_mix(plan, sr=44100, progress=None, samples=None, *, mutes=None, recording=False,
               moves=None, return_report=False):
    """Print stereo in score order, releasing each player after its fader.

    Muted parts still inform the other players' phrasing and sidechains.
    The output uses the workstation's master or tracking chain unchanged.
    """
    from . import mixing as M
    arranged = arrange(plan)
    sps = 15. / plan["bpm"]
    frames = int((arranged[1]*16*sps + 2.5)*sr)
    secs = sections(plan)
    skip = mix_mutes(plan, mutes)
    levels = plan.get("gains") or {}
    skip.update(k for k in (*PARTS, "fx") if float(levels.get(k, 1.)) == 0.)
    if not plan.get("custom_sections"):
        skip.update((plan.get("design") or {}).get("omit_parts", ()))
    mix = np.zeros((frames, 2), np.float32)
    # Tracking and aligned stems get exactly the same pre-master rides.
    # Only the finished song goes through the final EQ and dynamics.
    order = auto_mix.ORDER if auto_mix.enabled(plan) else PARTS
    units = _iter_units(plan, sr, progress, samples, arranged, skip=skip, order=order)
    if return_report and moves is None:
        moves = []
    units = auto_mix.refine(plan, sr, units, moves=moves, consume=True)
    for part, audio in units:
        _add_bus(mix, audio, float(levels.get(part, 1.)))
        del audio
    if "fx" not in skip:
        fx = M.transition_track(plan, secs, sps, frames, sr)
        if fx is not None:
            _add_bus(mix, M._fit(fx, frames), float(levels.get("fx", 1.)))
        del fx
    if progress:
        msg = ("Leaving 6 dB for recording" if recording
               else "Studio Finisher · mixing & mastering…" if finisher.active(plan)
               else "Mastering the song")
        progress(msg, .94)
    with render_dsp.rendering():
        swept = M.apply_section_sweeps(mix, sr, plan, secs, sps, inplace=True)
        del mix
        if recording:
            return _finish_recording(swept, sr, plan, secs, sps)
        if return_report:
            if not finisher.active(plan):
                raise ValueError("A finishing report requires an active mastering profile.")
            audio, report = finisher.finish_master(swept, sr, plan, secs, sps, sweeps_applied=True,
                                                    return_report=True)
            report.stem_moves = list(moves)
            return audio, report
        return M.master(swept, sr, plan, secs, sps, sweeps_applied=True)


def _sum_buses(plan, unit_proc, fx_stem, sr, sps, mutes, *, moves=None, capture=None, consume=False):
    """The same faders, transitions and arranged stops feed both stereo prints."""
    from . import mixing as M
    n = max(len(a) for a in unit_proc.values())
    user_gains = plan.get("gains") or {}
    muted = mix_mutes(plan, mutes)
    mix = np.zeros((n, 2), np.float32)
    def playable():
        order = (tuple(k for k in auto_mix.ORDER if k in unit_proc) if auto_mix.enabled(plan)
                 else tuple(unit_proc))
        for key in order:
            a = unit_proc.pop(key) if consume else unit_proc[key]
            if key in muted:
                continue
            if not float(user_gains.get(key, 1.)):
                if capture is not None:
                    capture[key] = np.broadcast_to(np.zeros((1, 2), np.float32), a.shape)
                continue
            yield key, a

    units = auto_mix.refine(plan, sr, playable(), moves=moves, consume=consume,
                            meters=getattr(unit_proc, "mix_meters", None))
    for part, a in units:
        gain = float(user_gains.get(part, 1.))
        if capture is not None:
            if gain != 1.:
                if consume and a.flags.writeable:
                    a *= gain
                else:
                    a = a * gain
            capture[part] = a
            gain = 1.
        _add_bus(mix, a, gain)
        del a
    fx_stem = _fx_level(plan, fx_stem, muted)
    if fx_stem is not None:
        mix += M._fit(fx_stem, n)
    secs = sections(plan)
    return M.apply_section_sweeps(mix, sr, plan, secs, sps, inplace=True), secs


@render_dsp.rendering()
def master_from_processed(plan, unit_proc, fx_stem, sr, sps, mutes=None, *, moves=None):
    """Fast remix path from the cached unit-gain buses."""
    from . import mixing as M
    swept, secs = _sum_buses(plan, unit_proc, fx_stem, sr, sps, mutes, moves=moves)
    return M.master(swept, sr, plan, secs, sps, sweeps_applied=True)


@render_dsp.rendering()
def recording_mix(plan, unit_proc, fx_stem, sr, *, mutes=None, output_sr=None):
    """Stereo backing for tracking vocals. Keep the bus sound and reserve 6 dB.

    Print before the master EQ, compression, saturation and limiter. Apply
    one trim after any rate conversion; leave a quieter mix at its own gain.
    """
    sps = 15. / plan["bpm"]
    audio, secs = _sum_buses(plan, unit_proc, fx_stem, sr, sps, mutes)
    return _finish_recording(audio, sr, plan, secs, sps, output_sr)


def _finish_recording(audio, sr, plan, secs, sps, output_sr=None):
    from .. import analysis
    from . import mixing
    convert = bool(output_sr and output_sr != sr)
    audio = mixing.finish_length(audio, sr, plan, secs, sps, final=not convert)
    if convert:
        audio = S._resample(audio, sr, output_sr)
        sr = output_sr
        if plan["length"] in ("loop", "loop8") and not plan.get("custom_sections"):
            audio = mixing._fit(audio, round(sum(bars for _, bars, *_ in secs)*16*sps*sr))
            if mixing.smooth_print(plan):
                mixing.smooth_loop(audio, sr)
    peak = analysis.true_peak_db(audio, sr)
    if peak > -6.:
        audio *= 10.**((-6.01-peak)/20.)
    return audio


@render_dsp.rendering()
def mixdown(plan, stems, ev, sr, sps, return_stems=False, mutes=None):
    """Process parts and transitions. Return the master and optionally aligned pre-master parts."""
    from . import mixing as M
    if auto_mix.supported(plan):
        units = process_stems(plan, stems, ev, sr, sps, apply_user_gains=False)
        n = max(len(a) for a in units.values())
        fx = M.transition_track(plan, sections(plan), sps, n, sr)
        captured = {} if return_stems else None
        swept, secs = _sum_buses(plan, units, fx, sr, sps, mutes, capture=captured, consume=True)
        master = M.master(swept, sr, plan, secs, sps, sweeps_applied=True)
        if not return_stems:
            return master
        muted = mix_mutes(plan, mutes)
        return master, _align(plan, sr, sps, captured, _fx_level(plan, fx, muted), muted, swept, secs)
    proc = process_stems(plan, stems, ev, sr, sps, apply_user_gains=True)
    muted = mix_mutes(plan, mutes)
    n = max(len(a) for a in proc.values())
    secs = sections(plan)
    fx_audio = _fx_level(plan, M.transition_track(plan, secs, sps, n, sr), muted)

    mix = np.zeros((n, 2), np.float32)
    for part, a in proc.items():
        if part not in muted:
            mix += a
    if fx_audio is not None:
        mix += fx_audio

    swept_mix = M.apply_section_sweeps(mix, sr, plan, secs, sps)
    out, gain_db = M.master(swept_mix, sr, plan, secs, sps, sweeps_applied=True, return_gain=True)
    if not return_stems:
        return out

    return out, _align(plan, sr, sps, proc, fx_audio, muted, swept_mix, secs)


@render_dsp.rendering()
def aligned_stems(plan, unit_proc, fx_audio, sr, mutes=None, *, consume=False):
    """Align cached audio. Only a one-shot export may surrender its private buses."""
    from . import mixing as M
    secs, sps = sections(plan), 15. / plan["bpm"]
    muted = mix_mutes(plan, mutes)
    proc = {}
    swept, _ = _sum_buses(plan, unit_proc, fx_audio, sr, sps, mutes, capture=proc, consume=consume)
    fx_audio = _fx_level(plan, fx_audio, muted)
    return _align(plan, sr, sps, proc, fx_audio, muted, swept, secs, consume=consume)


def _align(plan, sr, sps, proc, fx_audio, muted, swept_mix, secs, *, consume=False):
    from . import mixing as M
    # Keep the stems linear, at a common gain with headroom. The full mix also has
    # bus dynamics. Applying a separate limiter per stem would change their balance.
    stem_out = {}
    omit = () if plan.get("custom_sections") else (plan.get("design") or {}).get("omit_parts", ())
    def finish(a):
        swept = M.apply_section_sweeps(a, sr, plan, secs, sps, inplace=consume and a.flags.writeable)
        return M.finish_length(swept, sr, plan, secs, sps)

    def maximum(a):
        return max((float(np.abs(a[i:i+131072]).max()) for i in range(0, len(a), 131072)), default=0.)

    for part in tuple(proc):
        a = proc.pop(part) if consume else proc[part]
        if part in muted or part in omit:
            continue
        stem_out[part] = finish(a)
    if fx_audio is not None and "fx" not in muted and maximum(fx_audio) > 1e-4:
        stem_out["fx"] = finish(fx_audio)
    peak = max([maximum(a) for a in stem_out.values()] +
               [maximum(M.finish_length(swept_mix, sr, plan, secs, sps)), 1e-7])
    trim = min(1., .79 / peak)
    for part in stem_out:
        if consume and stem_out[part].flags.writeable:
            stem_out[part] *= trim
        else:
            stem_out[part] = stem_out[part] * trim
    return stem_out


def _peak(a, target=0.8):
    m = float(np.abs(a).max()) if len(a) else 0
    return a * (target / m) if m > 1e-6 else a


# ---------------------------------------------------------------- JSON plan persistence & Beat Library
def serializable_plan(plan):
    """Return a clean JSON-serializable copy of `plan` (converting tuples/sets/numpy scalars)."""
    def _clean(obj):
        if isinstance(obj, dict):
            return {str(k): _clean(v) for k, v in obj.items() if not str(k).startswith("_")}
        if isinstance(obj, (list, tuple, set)):
            return [_clean(v) for v in obj]
        if isinstance(obj, np.ndarray):
            return obj.tolist()
        if isinstance(obj, (np.integer,)):
            return int(obj)
        if isinstance(obj, (np.floating,)):
            return float(obj)
        if isinstance(obj, (np.bool_,)):
            return bool(obj)
        return obj

    # Don't convert imported hits into large Python lists even temporarily.
    data = dict(plan)
    for key in ("reference", "kit_source"):
        if isinstance(data.get(key), dict):
            data[key] = {k: v for k, v in data[key].items() if k != "samples"}
    return _clean(data)


def deserialize_plan(data):
    """Restore tuple shapes expected by BeatPlan consumers from a JSON dict."""
    p = dict(data)
    if "director" in p:
        from . import director_score
        director_score.check(p["director"])
    if "directions" in p:
        from . import director_moves
        director_moves.check(p["directions"])
    if "songbook" in p:
        from . import songbook
        songbook.validate(p)
    if "vocal_fit" in p:
        from . import vocal_backing
        vocal_backing.validate(p)
    if p.get("embedded_kit") is not None:
        portable_kit.unpack(p)
    for k in ("melody", "counter", "chords"):
        if k in p and p[k] is not None:
            p[k] = [tuple(nt[:4]) for nt in p[k]]
    for k in ("bass", "bass_verse"):
        if k in p and p[k] is not None:
            p[k] = [tuple(nt[:5]) if len(nt) >= 5 else (*nt[:4], None) for nt in p[k]]
    for k in ("drum_events", "drum_events_verse"):
        if k in p and p[k] is not None:
            p[k] = [(float(e[0]), str(e[1]), int(e[2])) for e in p[k]]
    return p


def save_plan_json(plan, path):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(serializable_plan(plan), fh, indent=2)
    return path


def load_plan_json(path):
    with open(path, encoding="utf-8") as fh:
        return deserialize_plan(json.load(fh))


def save_plan_to_library(plan, mix, sr=44100, analyse=True):
    """Save a rendered beat straight into SIB's Beat Library with full style/key/BPM metadata + beat_plan."""
    import soundfile as sf
    from .. import beats as lib
    safe = portable_basename(plan.get("title"), "Generated Beat", 112)
    tmp_dir = tempfile.mkdtemp(prefix="sib_bm_")
    wav_path = os.path.join(tmp_dir, f"{safe}.wav")
    try:
        voices.save_mix(wav_path, mix, sr, plan)
        style_name = D.STYLES.get(plan["style"], {}).get("name", plan["style"])
        credit = credits.for_plan(plan)
        clip = bool((plan.get("sketch") or {}).get("instrument") or plan["sounds"].get("drums") == "kit:ref")
        tags = ", ".join(filter(None, [style_name, plan.get("mood", ""), "SIB Beat Maker",
                                        "Instrument clip" if clip else "",
                                        "VocalSet CC BY" if voices.used(plan) else
                                        "Sample credits" if credit else ("" if clip else "royalty-free")]))
        meta = lib.add_beat(wav_path, name=plan.get("title") or safe, producer="SIB Beat Maker",
                            tags=tags, analyse=analyse)
        updates = dict(
            bpm=round(float(plan["bpm"]), 1),
            key=T.key_name(plan["root"], plan["scale"]),
            key_root=int(plan["root"]),
            key_scale="Major" if plan["scale"] == "major" else "Minor",
            license=("User-supplied instrument. " + credit if clip else
                     credit or "Original (SIB Beat Maker — 100% royalty-free)"),
            source_name="SIB Beat Maker",
            beat_plan=serializable_plan(plan),
        )
        return lib.update_meta(meta["id"], **updates)
    finally:
        try:
            if os.path.exists(wav_path):
                os.remove(wav_path)
            os.rmdir(tmp_dir)
        except OSError:
            pass


def export_vocal_layers(plan, sr, folder, safe, *, after_audio=None):
    """Additional dry, aligned tracks for comping. Keep the processed Counter intact."""
    from . import mixing
    keys = refrain.available(plan)
    if len(keys) < 2 or not singing.BANK.is_file():
        return []
    score, bars = arrange(plan)
    notes = singing.perform(plan, score["counter"])[0]
    step = 15. / plan["bpm"]
    dry = sends.change(plan, dry=["counter"])
    written = []
    for key in keys:
        if key in plan["vocal_hook"].get("muted", ()):
            continue
        audio = singing.render(dry, notes, step, 16*bars*step, sr, only=key)
        studio_depth.close_tails(audio, sr, arrangement.section_rests(plan, sections(plan), "counter"), step*sr)
        if np.max(np.abs(audio)) > 1e-6:
            audio = mixing.finish_length(audio, sr, plan, sections(plan), step)
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, f"{safe} - {refrain.LAYERS[key]}.wav")
            voices.save_mix(path, audio, sr, plan, part="singer")
            written.append(path)
            if after_audio:
                after_audio(path)
        del audio
    return written


def export_stems_pack(plan, stems, mix, sr, folder, mutes=None, processed=None, *, consume=False, after_audio=None):
    """Write the aligned 24-bit WAVs, MIDI, beat plan and notes.

    A phone can relinquish private buses with consume=True and move each
    completed WAV into an archive immediately. Desktop caches stay intact.
    """
    import soundfile as sf
    muted = mix_mutes(plan, mutes)
    if muted != mix_mutes(plan):
        # A caller can request a mix different from the saved solo buttons.
        # The plan in that folder should reopen the take heard on track 00.
        plan = dict(plan, mixer={"muted": sorted(muted), "solo": []})
    os.makedirs(folder, exist_ok=True)
    safe = portable_basename(plan.get("title"), "Beat", 112)
    if processed and processed[0] and mix is not None:
        full_mix = mix
        proc_stems = aligned_stems(plan, *processed, sr, mutes=mutes, consume=consume)
    else:
        ev, _ = arrange(plan)
        sps = 60.0 / plan["bpm"] / 4
        full_mix, proc_stems = mixdown(plan, stems, ev, sr, sps, return_stems=True, mutes=mutes)
    written = []
    mix_path = os.path.join(folder, f"00 - {safe} (Full Mix).wav")
    voices.save_mix(mix_path, mix if mix is not None else full_mix, sr, plan)
    written.append(mix_path)
    if after_audio:
        after_audio(mix_path)
    del full_mix, mix
    labels = {**PART_LABEL, "fx": "FX & Transitions"}
    for idx, part in enumerate(proc_stems, start=1):
        audio = proc_stems[part]
        lbl = re.sub(r'[<>:"/\\|?*]', "-", labels.get(part, part.title()))
        p_wav = os.path.join(folder, f"{idx:02d} - {safe} - {lbl}.wav")
        voices.save_mix(p_wav, audio, sr, plan, part=part)
        written.append(p_wav)
        proc_stems[part] = None
        del audio
        if after_audio:
            after_audio(p_wav)
    layers = []
    if "counter" in proc_stems:
        layers = export_vocal_layers(plan, sr, os.path.join(folder, "Vocal layers"), safe, after_audio=after_audio)
        written.extend(layers)
    mid_path = os.path.join(folder, f"{safe}.mid")
    write_midi(plan, mid_path)
    written.append(mid_path)
    plan_path = os.path.join(folder, f"{safe}.sibbeat.json")
    save_plan_json(plan, plan_path)
    written.append(plan_path)
    notes_path = os.path.join(folder, "Stem notes.txt")
    with open(notes_path, "w", encoding="utf-8") as fh:
        fh.write(
            f"Title: {plan.get('title', safe)}\n"
            f"Style: {D.STYLES.get(plan['style'], {}).get('name', plan['style'])}\n"
            f"BPM:   {plan['bpm']:.1f}\n"
            f"Key:   {T.key_name(plan['root'], plan['scale'])}\n"
            f"Sample Rate: {sr} Hz (24-bit PCM WAV, bar-aligned from 0:00.000)\n"
            "Numbered parts share a pre-master trim. Track 00 is the mastered reference.\n"
            "Play the parts together OR track 00 alone. MIDI contains the full arrangement.\n"
        )
        emotion, arc = expression.settings(plan)
        if (emotion, arc) != ("plain", "steady"):
            fh.write(f"\nEmotion: {expression.EMOTIONS[emotion]}. Song arc: {expression.ARCS[arc]}.\n")
        fh.write("\nInstruments:\n")
        for part in PARTS:
            sid = plan["sounds"][part]
            fh.write(f"{labels[part]}: {S.label(sid)} ({sid})\n")
        if set(plan["sounds"].values()).intersection(("live:wurli", "live:pianet", "live:cp80")):
            fh.write("\nElectric piano recordings by Greg Sullivan, SFZ by kinwie, edited and retuned by SIB. "
                     "https://github.com/sfzinstruments/GregSullivan.E-Pianos · CC BY 3.0 "
                     "https://creativecommons.org/licenses/by/3.0/\n")
        if any(s.startswith("surge:") for s in plan["sounds"].values()):
            fh.write("\nSIB recipes performed with Surge XT by the Surge Synth Team.\n")
        if layers:
            fh.write("\nVocal layers contains the dry vocal takes. Mute Counter before using them.\n")
        if muted:
            silent = [labels[part] for part in labels if part in muted]
            fh.write("\nMuted in this mix: " + ", ".join(silent) + ". Reopen the plan to change the mixer.\n")
        if "bass" in proc_stems and sub_bass.supported(plan):
            fh.write("\nBass: " + sub_bass.label(plan) + ". The MIDI track uses a ±12-semitone bend range for slides.\n")
        hat_style = hi_hats.style(plan)
        if "drums" in proc_stems and hat_style != "written":
            fh.write("\nHi-hats: " + hi_hats.STYLES[hat_style][0] + ".\n")
        timing = hi_hats.timing(plan)
        if "drums" in proc_stems and timing != "written":
            fh.write("\nHi-hat offbeats: " + hi_hats.TIMINGS[timing][0] + ".\n")
        pitch = hi_hats.tuning(plan)
        if "drums" in proc_stems and pitch != "flat":
            fh.write("\nRoll pitch: " + hi_hats.PITCHES[pitch][0] + ". MIDI sends drum tuning for closed "
                     "hi-hats (NRPN 24, note 42). Use the drum WAV if your instrument ignores it.\n")
        if "drums" in proc_stems and backbeat.style(plan) != "written":
            fh.write("\nBackbeat: " + backbeat.STYLES[backbeat.style(plan)][0] + ".\n")
        if plan.get("design", {}).get("swing_division") == 8:
            fh.write(f"\nCountry shuffle: {plan['swing']:.0%} swing on eighth notes. "
                     "MIDI already includes the swing; keep playback unquantized.\n")
        effect = motion.effective(plan)
        if (effect in motion.PART and (not plan.get("treatment") or texture.active(plan))
                and motion.PART[effect] in proc_stems):
            fh.write(f"\nInstrument effect: {motion.NAMES[effect]} on {labels[motion.PART[effect]]}. "
                     "The audio contains the effect; MIDI contains the played notes.\n")
            fx = plan["effect"]
            if "amount" in fx or "placement" in fx:
                fh.write(f"Effect amount: {fx.get('amount', 100)}%. "
                         f"Sections: {motion.PLACEMENTS[fx.get('placement', 'all')]}.\n")
        if settings := sends.controls(plan):
            fh.write("\nReverb: " + sends.ROOMS[settings.get("room", "auto")] + ".\n")
            for key, label in sends.MASKS.items():
                if parts := [labels[part] for part in settings.get(key, ()) if part in proc_stems]:
                    fh.write(label + ": " + ", ".join(parts) + ".\n")
            for key, label in sends.SWITCHES.items():
                if key in settings:
                    fh.write(label + (": On.\n" if settings[key] else ": Off.\n"))
        if songcraft.active(plan, "open_hook"):
            fh.write("\nTo bring back the full guide melody, turn off Sounds → Leave room for a vocal hook.\n")
        if songcraft.active(plan, "trade_leads"):
            fh.write("\nMelody shares its phrases with " + S.label(plan["vocal_hook"]["sound"])
                     + ". The MIDI file gives each player a separate track.\n")
        if "chords" in proc_stems and (window := beat_switch.key_window(plan)):
            sid, start, end = window
            fh.write(f"\nChords switch to {beat_switch.KEYS[sid]} for bars {start//16+1}–{end//16}."
                     " See the switch chords track in the MIDI file.\n")
        if passage := solo_passage(plan):
            part, _, seconds = passage
            minutes, ms = divmod(round(seconds*1000), 60000)
            fh.write(f"\nSolo: {S.label(plan['sounds'][part])} on {labels[part]} at "
                     f"{minutes}:{ms/1000:06.3f}. Use Sounds → Guitar → Play from solo to hear it.\n")
        if note := credits.for_plan(plan):
            fh.write("\nPlease include these sample credits on release\n"+note+"\n")
        chart = chord_chart(plan)
        if chart:
            fh.write("\nChord chart\n" + chart + "\n")
    written.append(notes_path)
    return written


# ---------------------------------------------------------------- MIDI export
def _vlq(n):
    out = [n & 0x7F]
    n >>= 7
    while n:
        out.insert(0, (n & 0x7F) | 0x80)
        n >>= 7
    return bytes(out)


def _midi_gate(start, duration, rests):
    """Close held keys and drum tails at the same written stops as the mix."""
    for stop, resume in rests:
        if start < stop:
            return min(duration, stop - start)
        if start < resume:
            return 0
    return duration


def _midi_restrikes(notes, swing, tps, mono):
    """Piano roll durations stay written even when swing delays the attack."""
    attacks = sorted({(0 if mono else n[2], int(D.apply_swing(n[0], swing) * tps)) for n in notes})
    return {(key, t): u for (key, t), (other, u) in zip(attacks, attacks[1:]) if key == other}


def write_midi(plan, path):
    """One track per player, with drums on channel 10 and ±12 st pitch-bend glides."""
    ev, bar_count = arrange(plan)
    tpq = 480
    tps = tpq // 4                                    # ticks per 16th
    depth = studio_depth.active(plan)
    local = not plan.get("custom_sections") and any((plan.get("design") or {}).get(k)
                                                   for k in ("section_parts", "player_edits"))
    form = sections(plan) if local or depth else ()
    stops = list(studio_depth.hook_rests(plan, form)) if depth else []

    def rests_for(part):
        gaps = stops + list(arrangement.section_rests(plan, form, part)) if local else stops
        return sorted((a*tps, b*tps) for a, b, _ in gaps)

    # Keep the written rest after the last hit. A DAW may loop the entire
    # file or import just one part, including a part that is silent.
    loop_end = 0
    if (plan.get("length", "loop") in ("loop", "loop8") and not plan.get("custom_sections")
            and (plan.get("design") or {}).get("version") == 2):
        loop_end = bar_count * 16 * tps
    track = partial(_track, end_tick=loop_end) if loop_end else _track
    tracks = []
    tempo = int(60_000_000 / plan["bpm"])
    meta = b"\x00\xff\x51\x03" + tempo.to_bytes(3, "big") + b"\x00\xff\x58\x04\x04\x02\x18\x08"
    if plan.get("writing") and plan["length"] != "loop":
        previous = 0
        for (_, label), (_, bars, _, _) in zip(section_markers(plan), sections(plan)):
            data = label.encode("utf-8")
            meta += _vlq(previous) + b"\xff\x06" + _vlq(len(data)) + data
            previous = bars*16*tps
        meta += _vlq(previous) + b"\xff\x2f\x00"
    else:
        meta += _vlq(loop_end) + b"\xff\x2f\x00"
    tracks.append(meta)
    prog = {"bass": 38, "chords": 89, "melody": 0, "counter": 14}
    instruments = []
    for ch, part in enumerate(("bass", "chords", "melody", "counter")):
        for j, (player, _, notes, swing, _) in enumerate(performance.players(plan, part, ev.get(part, []))):
            channel = (5 if part == "chords" else 4) if j else ch
            sid = player["sounds"].get(part, "")
            instruments.append((channel, part, sid, notes, swing))
            if (sid == "live:pedalsteel" and part in ("melody", "counter")
                    and (plan.get("design") or {}).get("voice_leading") == 1):
                from . import pedal_steel
                harmony = pedal_steel.partner_notes(notes, plan["bpm"])
                if harmony:
                    instruments.append((channel+4, part, sid, harmony, 0.))
    silent_voices = voices.vocal_parts(plan) & mix_mutes(plan)
    for ch, part, sid, notes, swing in instruments:
        rests = rests_for(part)
        if part in silent_voices:
            notes = []
        program = prog[part]
        if sid.startswith("sf:0:"):
            program = int(sid.split(":")[2])
        elif sid in S.SYNTH_PROGRAMS and (plan.get("design") or {}).get("studio_bank") == 1:
            program = S.SYNTH_PROGRAMS[sid]
        elif sid.startswith("live:") and sid[5:] in S.session.PATCHES:
            program = S.session.PATCHES[sid[5:]][1]
        elif sid.startswith("synth:") and sid[6:] in S.synth_palette.PATCHES:
            program = S.synth_palette.PATCHES[sid[6:]][1]
        msgs = []
        has_glides = part == "bass" and not sid.startswith("live:") and any(
            len(nt) > 4 and nt[4] is not None for nt in ev.get(part, []))
        if part == "counter" and refrain.available(plan):
            silent = refrain.muted_layers(plan)
            notes = [n for n in notes if refrain.layer(n[4]) not in silent]
        player_bends = part in ("melody","counter") and any(
            len(nt)>4 and isinstance(nt[4], guitar.Touch) and (nt[4].speed or nt[4].depth)
            for nt in notes)
        # Written notes bypass the generated player's release pass. End
        # a repeated MIDI key before it is struck again. An 808 chokes the
        # whole voice, including the old pitch wheel, on *any* next key.
        mono = has_glides or sid in ("synth:808", "synth:sub", "synth:finger", "synth:round")
        restrikes = {}
        if part in plan.get("edited_parts", ()) and (plan.get("design") or {}).get("version") == 2:
            restrikes = _midi_restrikes(notes, swing, tps, mono)
        if has_glides or player_bends:
            # RPN 0,0 Pitch Bend Sensitivity = ±12 semitones on this part only.
            for order_i, (cc, val) in enumerate(((101, 0), (100, 0), (6, 12), (38, 0), (101, 127), (100, 127))):
                msgs.append((0, order_i - (10 if player_bends else 0), bytes([0xB0 | ch, cc, val])))
        # A bent treble must not bend a sustained bass string on the same
        # guitar. Keep one named MIDI track, give those plucks a free channel.
        fingered = (part == "melody" and ch == 2 and
                    (plan.get("director") or {}).get("string_touch") == "finger")
        low_program = False
        for nt in notes:
            st, ln, m, v = nt[:4]
            g = nt[4] if len(nt) > 4 else None
            t0 = int(D.apply_swing(st, swing) * tps)
            written_ticks = max(1, int(ln * tps) - 5)
            dur_ticks = _midi_gate(t0, written_ticks, rests)
            if not dur_ticks:
                continue
            next_tick = restrikes.get((0 if mono else m, t0))
            if next_tick is not None:
                dur_ticks = min(dur_ticks, max(1, next_tick - t0 - 1))
            if isinstance(g, guitar.Touch) and g.swell:
                from . import pedal_steel
                pedal_steel.midi_swell(msgs, ch, t0, dur_ticks, g, plan["bpm"]*tps/15.)
            if isinstance(g, guitar.Touch) and g.pressure:
                country_player.midi_pressure(msgs, ch, t0, dur_ticks, g.pressure, plan["bpm"]*tps/15.)
            if player_bends and isinstance(g, guitar.Touch) and (g.speed or g.depth):
                stride=max(1,round(.009*plan["bpm"]*tps/15))
                ticks=np.arange(0,dur_ticks,stride)
                curve=guitar.pitch(g,ticks*(15./plan["bpm"]/tps))
                last_value=None
                for tick,semitones in zip(ticks,curve):
                    value=int(round(8192+semitones*8191/12))
                    if value!=last_value:
                        msgs.append((t0+int(tick),0,bytes([0xE0|ch,value&127,value>>7])))
                        last_value=value
                msgs.append((t0+dur_ticks,1,bytes([0xE0|ch,0,64])))
            if part == "bass" and has_glides:
                msgs.append((t0, 0, bytes([0xE0 | ch, 0x00, 0x40])))    # reset bend center (8192)
            note_channel = ch
            if fingered and isinstance(g, guitar.Touch) and g.string >= 0:
                note_channel = 10
                if not low_program:
                    msgs.append((0, -20, bytes([0xC0 | note_channel, program & 0x7F])))
                    low_program = True
            msgs.append((t0, 1, bytes([0x90 | note_channel, m & 0x7F, max(1, min(127, v))])))
            if has_glides and g is not None and g != m and dur_ticks >= 16:
                semi = float(np.clip(g - m, -12.0, 12.0))
                # Truncate the slide where the sampler damps it. Do not
                # accelerate it to fit before an early restrike.
                g_start = t0 + int(written_ticks * 0.45)
                g_span = max(8, int(written_ticks * 0.45))
                steps_pb = 8
                if studio_depth.sub_profile(plan) or sub_bass.voice(plan):
                    rate = plan["bpm"] * tps / 15
                    start, end = studio_depth.glide_window(ln * tps / rate)
                    g_start = t0 + round(start*rate)
                    g_span = max(1, round((end-start)*rate))
                    steps_pb = max(2, min(24, g_span))
                for k in range(1, steps_pb + 1):
                    frac = 0.5 - 0.5 * np.cos(np.pi * k / steps_pb)
                    bend = int(round(8192 + (semi / 12.0) * 8191 * frac))
                    bend = max(0, min(16383, bend))
                    tk = min(t0 + written_ticks - 2, g_start + (g_span * k) // steps_pb)
                    if tk >= t0 + dur_ticks:
                        break
                    msgs.append((tk, 1, bytes([0xE0 | ch, bend & 0x7F, (bend >> 7) & 0x7F])))
                reset = t0 + dur_ticks
                if dur_ticks == written_ticks:
                    reset += 1  # retain the original delay on an uncut slide
                msgs.append((reset, 2, bytes([0xE0 | ch, 0x00, 0x40])))
            msgs.append((t0 + dur_ticks, 0, bytes([0x80 | note_channel, m & 0x7F, 0])))
        name = "steel harmony" if ch in (6, 7, 8) else {4: "melody response", 5: "switch chords"}.get(ch, part)
        tracks.append(track(name, msgs, bytes([0xC0 | ch, program & 0x7F])))
    msgs = []
    rests = rests_for("drums")
    drum_hits = D.swing_hits(ev["drums"], D.swing_for(plan))
    shifts = hi_hats.roll_pitches(ev["drums"], D.swing_for(plan), hi_hats.tuning(plan))
    # Dense rolls need each MIDI note-off to precede the next hit of the
    # same drum. Retain legacy durations and ordering for earlier projects.
    fast_rolls = (plan.get("rhythm") or {}).get("groove_version") == 2
    following = {}
    if fast_rolls:
        drum_hits.sort(key=lambda hit: hit[0], reverse=True)
    for st, v, vel in drum_hits:
        t0 = int(st * tps)
        note = S.GM_DRUM_NOTE.get(v, 38)
        end = t0 + _midi_gate(t0, tps // 2, rests)
        if end <= t0:
            continue
        if fast_rolls:
            if note in following:
                end = min(end, max(t0 + 1, following[note] - 1))
            following[note] = t0
        msgs.append((t0, 1, bytes([0x99, note, max(1, min(127, vel))])))
        msgs.append((end, 0, bytes([0x89, note, 0])))
        if shifts and v == "hat" and st in shifts:
            # GS/XG drum coarse tuning addresses a single key. A channel
            # pitch wheel would also bend a ringing snare or cymbal. Restore
            # tuning at note-off and deselect the parameter after each write.
            for tick, value in ((t0, 64 + shifts[st]), (end, 64)):
                for cc, data in ((99, 24), (98, note), (6, value), (99, 127), (98, 127)):
                    msgs.append((tick, 0, bytes([0xB9, cc, data])))
    tracks.append(track("drums", msgs, b""))
    with open(path, "wb") as fh:
        fh.write(b"MThd" + struct.pack(">IHHH", 6, 1, len(tracks), tpq))
        for tr in tracks:
            fh.write(b"MTrk" + struct.pack(">I", len(tr)) + tr)
    return path


def _track(name, msgs, program, *, end_tick=0):
    data = b"\x00\xff\x03" + _vlq(len(name)) + name.encode()
    if program:
        data += b"\x00" + program
    msgs.sort(key=lambda m: (m[0], m[1]))
    last = 0
    for t, _, b in msgs:
        if end_tick:
            # A humanized release, drum gate or bend reset can cross the seam.
            t = min(t, end_tick)
        data += _vlq(max(0, t - last)) + b
        last = max(last, t)
    return data + _vlq(max(0, end_tick-last)) + b"\xff\x2f\x00"
