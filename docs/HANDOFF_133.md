# SIB Studio Mixer 1.33.0 · Musical Cohesion, Instrument Voicings, Post Malone Inspiration & Nashville Country

## What Changed in 1.33.0

1.33.0 overhauls the shared beat/instrumental generator (`sib_studio/core/beatgen/`, used by both Windows desktop Beat Maker and the iPhone Pyodide web studio) around four pillars:

1. **Instrument-Specific Chord Voicings & Smooth Voice Leading** (`sib_studio/core/beatgen/voicings.py`)
2. **Motivic Melody Cohesion & Cadential Arcs** (`sib_studio/core/beatgen/cohesion.py`)
3. **Post Malone Inspiration** (melodic guitar-trap / pop-trap `anthem` color + *F-1 Trillion* Country-pop / Country-rap routing)
4. **Nashville Country Production Deep-Dive & *Neon Moon* Benchmark** (rolling `D – D U – U D U` acoustic guitar strumming, punchy Nashville studio drums, weeping pedal-steel vocal-arc melody, warm EQ/plate reverb, and studio stem balancing)

Every 1.33 behavior is gated behind explicit plan flags (`design.musical_cohesion`, `design.studio_mix`, `design.nashville_strum`, `design.nashville_lead`) so saved `.sibbeat.json` files from 1.32.4 and earlier remain bit-identical when reopened or re-rendered.

---

## 1. Instrument-Specific Chord Voicings (`voicings.py`)

Different instruments occupy different physical ranges and react differently to close low-register intervals. `voicings.py` classifies `live:*`, `synth:*`, `sf:*`, `dexed:*`, and `surge:*` sounds into six voicing families (`PROFILES`):

| Family | Examples | Register (`floor`–`ceiling`) | Voicing Rules |
| --- | --- | --- | --- |
| `piano` | `live:grand`, `live:felt`, `live:cp80` | C3–E5 (48–76) | Wide low intervals (`>= 5` st below E3), balanced 4-part shells |
| `epiano` | `live:stage73`, `live:wurli`, `synth:rhodes` | D3–E5 (50–76) | Clear low-mid floor, welcomes warm close 2nd/7th/9th color clusters above G#3 |
| `guitar` | `live:steelgtr`, `live:clean`, `live:nylon` | Bb2–D5 (46–74) | Playable Drop-2 / fretboard span (`<= 19` st), avoids muddy clusters below A3 |
| `strings` | `live:strings`, `live:cello`, `live:horn` | C3–A5 (48–81) | SATB spread rule (`>= 7` st between bottom two voices below A3) |
| `pad` | `synth:pad`, `live:organ`, `synth:drift` | E3–F#5 (52–78) | Sparse 3-voice transparent mid-high cushion |
| `plucked` | `live:vibes`, `live:harp`, `live:glass` | E3–A5 (52–81) | Shimmering open 5th/9th/10th voicings |

`voice_lead_for_instrument()` preserves every distinct chord pitch class (keeping beat-aligned melody notes consonant), minimizes voice movement across bar changes while retaining common tones, and lifts low-register mud automatically (`has_mud()`).

---

## 2. Musical Cohesion Engine (`cohesion.py`)

Previously, generated melodies could drift across bars without a unifying motif or clear cadential resolution. `cohesion.py` enforces real musical phrase grammar:

- **Period Structure (`unify_melody`)**: Shapes 4- and 8-bar hooks into a coherent **A – A' – A2 – B** musical period with bar-0 ↔ bar-2 rhythmic identity, folded leaps (`<= 7` semitones), strict non-overlap, beat-chord agreement (`s % 4 == 0 => m % 12 in chord_pcs`), 1-beat odd-bar breathing room (`s % 16 + d <= 12`), open half-cadence at bar 4, and authentic tonic/mediant resolution at bar 8.
- **Register Clarity (`separate_registers`)**: Keeps chord centers beneath melody lines and resolves unison/minor-2nd counter-melody collisions.
- **Cohesive Verse Groove (`verse_comp_mode`)**: Holds a steady 2-state verse bed on bars 0–2 with a bar-3 turnaround for Post Malone `anthem` and Nashville Country arrangements instead of shuffling four unrelated modes.
- **Singing Country Melody (`singing_country_melody`)**: Writes lyrical vocal-arc Country melodies for weeping pedal steel and 90s two-step tracks using pentatonic + sweet chord tones (3rds/5ths/6ths), sustained holds with breathing space, a bar-4 open question, bar-5 chorus lift, and bar-8 tonic resolution.

---

## 3. Post Malone Inspiration

Inspired by Post Malone's melodic guitar-trap/pop-trap catalog (*Circles*, *Sunflower*, *Rockstar*, *Better Now*, *Chemical*) and Country crossover (*F-1 Trillion*):

- **New `anthem` color in `production.COLORS`**:
  - Matches prompts like `"Post Malone type beat"`, `"Posty type beat"`, `"guitar trap beat"`, `"melodic guitar trap"`, and `"pop trap beat"` (negations like `"without Post Malone"` / `"avoid Posty"` work automatically via `reference_text`).
  - Tempo band **118–146 BPM**, `orbit` lane, flows `("float", "swing", "late")`, guitar-anchored live trios (`steelgtr`, `clean`, `nylon`, `bridgegtr` paired with `felt`, `stage73`, `cp80`, `glass`, `vibes`, `harp`, `strings`).
  - Dedicated `rap.anthem_progression()` (`I–V–vi–IV`, `I–V–IV–vi`, `ii–V–I–IV`, `i–VI–III–VII`, etc.) with lush `add9`/`7th`/`sus2` extensions and driving 2-hit chorus accompaniment in `rap.accompany()`.
  - Lush ambient plate reverb on `anthem` leads in `mixing.py`.
- **Country Crossover Routing**:
  - `"Post Malone country"` / `"Post Malone country pop"` routes to Country `radio` (live sticks + Nashville strumming).
  - `"Post Malone country rap"` routes to `country_trap` (`playing.country == "trap"`).

---

## 4. Nashville Country Deep-Dive & *Neon Moon* Benchmark

To ensure the generator produces genuinely usable, studio-balanced Country instrumentals — benchmarked against the classic 90s Brooks & Dunn *"Neon Moon"* aesthetic (A major, ~100–102 BPM, I–IV–V, walking root-5th bass, kick on 1 & 3, cracking snare/cross-stick on 2 & 4, steady 8th-note hats, rolling Nashville acoustic strumming, weeping pedal steel):

- **90s Two-Step Feel & Tempo (`country.py`)**: Prompts naming `"90s country"`, `"neon moon"`, `"two-step"`, or `"classic country"` select **96–106 BPM** and the `"porch"` stick groove (preserving `"brushes"` for `"country ballad"` / `"slow country ballad"`).
- **Rolling Nashville Acoustic Strumming (`country_player.py`)**: `backbeat()` writes an authentic `D – D U – U D U` hook strum (`0` root bass, `4` backbeat downstroke, `6` treble upstroke, `8` alternating 5th bass, `10` syncopated treble upstroke, `12` backbeat downstroke, `14` light pickup upstroke) and palm-guided boom-chick verses when `design.nashville_strum == 1` on `porch`/`radio` feels, leaving `highway` untouched.
- **Studio EQ, Plate Reverb & Volume Balancing (`mixing.py`, `balance.py`)**:
  - Punchy Nashville kick EQ (`+2.0 dB @ 68 Hz`, `-2.4 dB @ 285 Hz`, `+2.2 dB @ 2.9 kHz`), cracking snare EQ (`+1.9 dB @ 205 Hz`, `+2.4 dB @ 4.6 kHz` + short studio room send while preserving all 4 recorded velocity layers `clubSnare/0..3`), crisp 8th-note hats (`+1.3 dB @ 8.5 kHz`).
  - Acoustic guitar boxiness carve (`105 Hz` HPF, `-2.6 dB @ 280 Hz`, `+1.4 dB @ 7.5 kHz`, `0.68x` headroom trim).
  - Pedal steel warmth & air (`+1.2 dB @ 440 Hz`, `-2.2 dB @ 3.1 kHz`, `+1.0 dB @ 8.5 kHz`) + lush Nashville plate reverb (`decay_s=2.15, predelay_ms=28, mix=0.27` when `send.room == "auto"`).
  - Calibrated Nashville studio RMS stem targets in `balance.calibrate()` (`drums: -17.2 dB`, `bass: -18.5 dB`, `chords: -22.8 dB`, `melody: -19.5 dB`, `counter: -25.0 dB`).

---

## 5. New Presets & Ideas

Four original presets were added to `engine.BEAT_PRESETS` (inserted before the five 1.30 reference presets to preserve preset indexing invariants), alongside matching prompts in `workstation.IDEAS`:

| Preset | Style / Feel | BPM | Inspiration |
| --- | --- | ---: | --- |
| **Trap · Neon highway** | Melodic trap (`anthem`) | 124 | Post Malone melodic guitar-trap anthem |
| **Pop · Golden hour** | Melodic trap (`anthem`) | 120 | Sunlit pop-trap with clean guitar, Stage 73 & vibes |
| **Country · Neon pickup** | Country pop (`radio`) | 120 | Modern Nashville / *F-1 Trillion*-style country pop |
| **Country · Neon two-step** | 90s Country (`porch`) | 101 | Classic 90s *Neon Moon*-style slow two-step with weeping pedal steel |

---

## 6. Verification Summary

- **New test suite**: `tests/test_voicings_cohesion_133.py` — **45 passed** (instrument voicing profiles, mud guard, pitch-class preservation, cohesion period grammar & legacy gating, Post Malone `anthem` & country crossover routing, negation & override handling, Nashville strumming & 90s two-step feel, and balanced stereo audio renders of all 4 new presets).
- **Regression suites**: All 4,176 previously passing repository tests plus all 46 initially affected regression cases (across `test_backing_band_120`, `test_beat_switch_129`, `test_country_kit_129`, `test_lead_register_129`, `test_modal_ensemble_129`, `test_phrasing_and_harmony_129`, `test_line_spacing_129`, `test_genre_playing`, `test_structure_114`, `test_coherence_131`, `test_phrase_returns_131`, `test_phrase_variety_129`, `test_song_lead`, `test_hook_harmony_129`, `test_rnb_bassist_129`) verified green.
- **Audio listening audit**: Rendered and listened directly to 7 multi-genre WAV previews (`Country · Neon two-step` full intro→verse→chorus, *Neon Moon* prompt vs. editor benchmark, `Post Malone type beat`, `Post Malone country pop`, `Country · Neon pickup`, `guitar trap beat`, melodic piano trap, and smooth R&B Rhodes).
- **Mobile bundle**: Rebuilt `build/phone/site` via `tools/build_mobile.py` (3,838 recorded samples; verified `cohesion.py` and `voicings.py` inside `engine.zip`).
