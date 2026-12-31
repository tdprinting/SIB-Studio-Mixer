# SIB Studio Mixer 1.32.1 · Country

## Make a beat

Open **Beat Maker** on Windows or [**Create** on iPhone](https://tdprinting.github.io/SIB-Studio-Mixer/).
Choose **Country** and a **Country feel**. **From idea** uses the description and preset.
Choose a specific band to set its pulse and automatic tempo. Your BPM, swing, instrument
choices, key and chord chart still take priority. Switch back to **From idea** to recover
an inherited preset tempo or swing. A value you typed stays put.

Start with **Balanced** or **Spacious**. Use **Auto Producer** on Windows or **3 takes**
on iPhone to audition three ideas. On the phone, choose **Render full song** to hear the
returning choruses and ending. Save an editable beat before changing the idea. Keep a WAV
for the exact sound of a print. To move the score between devices, share the
`.sibbeat.json` file and open it with SIB on the other device.

| Feel | Auto BPM | Starting preset | Listen for |
| --- | ---: | --- | --- |
| Brush ballad | 74–90 | Long way home | Alternating thumb, ringing strings and steel-style swells |
| Back porch | 88–102 | Back porch | Low guitar strokes with an upper-string reply |
| Honky-tonk shuffle | 96–116 | Closing time | Long and short eighths with an upright bass walking into a change |
| Train beat | 112–128 | Freight yard | A rolling snare with accents between the beats |
| Country pop | 92–108 | Two lanes | Clean electric hook, bass guitar and a restrained tambourine |
| Highway rock | 102–119 | Back roads | Stronger kick and a wide rhythm guitar |
| Country rap | 124–148 | Gravel drive | A half-time clap with a picked acoustic answer to the 808 |

- **Room for vocals** leaves space for a recording. **Synthetic singing** and the separate
  atmospheric effects start off. A saved performance retains its choices.
- **Acoustic only** in the idea gives the automatic band an acoustic lineup. Try it with
  Highway rock or Country rap. A specifically selected player still has the seat.
- The feel control is for a new arrangement. Imported sources, Songbook timing, manual
  parts and the **Original** arrangement keep their own controls. **Full** remains
  available for requests with more layers and fills.

## Acoustic kit fix in 1.32.1

**Country rap** now plays with the sampled **Country · Back porch** kit, including when
**All sampled** selects it. The kit uses a short snare for pickups and a stronger
center strike on the backbeat. Scores made in 1.32.0 work without conversion.

## What changed in the band

The new score stores `design.country_performance = 1`. The generator uses arrangement
position, the written chord and available space in the bar when choosing a response.
It keeps the opening two bars of the refrain, simplifies the middle return, then
turns or holds part of the melody on the last chorus. The outro can slow the idea
down over its final chords. The verse uses the opening interval in a lower register
and regularly leaves a complete bar to the rhythm section.

- The guitar uses its mapped strings for the thumb and return strokes. Strumming
  travels across the actual grip. The country rap player can split a chord around
  beat three when the fiddle or singer leaves room. See the discussion of bass
  strokes and brush strokes in [Acoustic Guitar](https://acousticguitar.com/learn-to-play-rock-solid-rhythm-guitar/).
- Short fiddle notes can use detached bow strokes. Sustained notes have less added
  vibrato. The steel-style player uses sampled electric guitar, a volume envelope,
  smaller pedal bends and linked slides. Wide glides are reserved for longer notes.
  The arranging references cover [fiddle backup](https://playbluegrass.com/how-to-play-fiddle-backup-in-a-bluegrass-jam/),
  [sharing fills with a singer](https://pedalsteelmusic.com/?p=798) and
  [steel guitar technique](https://steelguitaracademy.com/instruction/techniques/).
- The brush kit uses edge taps, sweeps and wires at different strengths. The train
  roll can continue across an internal four-bar line. The shuffle can save a tom
  pair for a lift into a chorus. A slow bass can sustain through a redundant pickup.
  Hats and snare edits preserve the bass until a kick changes. A written bass
  can rest without reprogramming the drummer.
- The acoustic band shares early room reflections. The mix eases back on high
  harmonica notes, the brush microphone, rock hats and the pop tambourine. User
  mix controls, deliberate rests and explicitly selected rooms take precedence.

## Instrument sources

The short bow bank uses 44 isolated notes from [VSCO 2 Community Edition](https://versilian-studios.com/vsco-community/),
covering 11 pitches, two strengths and two takes. The source manifest is
[`tools/country-bow-sources.json`](../tools/country-bow-sources.json).
The 12 added brush samples combine individual microphones from
[Karoryfer Swirly Drums](https://shop.karoryfer.com/pages/free-swirly-drums)
under its [CC0 dedication](https://github.com/sfzinstruments/karoryfer.swirly-drums/blob/c40dafe0011cb2e54c0c220ff0fa308a11fc60f5/license).
The room-kit manifest is [here](../tools/room-kit-sources.json). The two archives
include notices and source mappings. The mobile build splits the same recordings
into packs. Refresh **Offline** on an existing installation before traveling.

## Listening and verification

With one matched take for each of 21 Country presets, the table compares the same
seed, key, players, form and chord changes before and after the writing changes.
For each song, line up each verse bar with its position in the first eight hook bars,
cycling through the hook. Combine melody and reply starts, rounding to the nearest
32nd note. A match requires at least one note. The table averages each song's rate,
so longer verses have equal weight. These measures describe repetition and space.
They do not score artistic quality.

| Check | Earlier | 1.32 |
| --- | ---: | ---: |
| Verse bars repeating the hook's attack pattern | 64.2% | 11.4% |
| Verse bars also repeating its pitches | 30.1% | 3.0% |
| Verse bars with no melody or reply entrances | 8.4% | 31.0% |
| Melody and reply notes per verse bar | 1.84 | 1.15 |
| Melody and reply notes per hook bar | 1.93 | 1.91 |

The local **Country Sessions 1.32** listening set has eight complete instrumental
arrangements. Five have earlier and revised renders matched to −16 LUFS for switching
during playback. Downloads use the unattenuated revised mix. These listening files
are separate from the app and repository.

For a development checkout, pull Git LFS, install the project dependencies and pytest,
and run these checks with Python 3.12. The recorded session bank must be present.

```powershell
git lfs pull
$env:SIB_PYTHON = "$pwd\.venv\Scripts\python.exe"
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
$env:QT_QPA_PLATFORM = "offscreen"
$env:SIB_SETTINGS_INI = Join-Path $env:TEMP "sib-test-132.ini"
& $env:SIB_PYTHON -m pytest -q tests
& $env:SIB_PYTHON tools/build_mobile.py
& $env:SIB_PYTHON -m http.server 8766 --bind 127.0.0.1 --directory build/phone/site
```

In another shell with the same Python path, Playwright Core, Chrome and Playwright
WebKit, check the Country controls, saved audio and score transfer. Replace
`--country` with `--all` for the full catalog.

```powershell
$site = "http://127.0.0.1:8766/"
node tools/test_mobile_country.cjs $site
node tools/test_mobile_country.cjs $site --webkit
node tools/test_mobile_parity.cjs $site --country
node tools/test_mobile_parity.cjs $site --country --webkit
```

The parity check compares editable plans, exact MIDI bytes and rendered previews.
Floating-point audio can round differently between native and browser DSP. Windows
WebKit checks the actual WAV and error handling when Web Audio is unavailable.
Physical iPhone playback, audio routing and the native share sheet need a device check.
