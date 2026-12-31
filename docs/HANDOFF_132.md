# SIB Studio Mixer 1.32.4 · Country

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

## Acoustic set in 1.32.4

Start with **Country**, an empty idea and the default **Balanced** setting.
Set the seed in the producer controls. With three takes, listen to the first one.

| Song | Feel | Take selection | Session settings |
| --- | --- | --- | --- |
| June Hill | Back porch | One take | Happy, 88 BPM, D major, seed 465298576 |
| Cedar Bridge | Train beat | Three takes | Automatic tempo and key, seed 1323 |
| Maple Falls | Brush ballad | Three takes | Automatic tempo and key, seed 1323 |
| Maple Motel | Honky-tonk shuffle | Three takes | Automatic tempo and key, seed 1323 |

New automatic performances save their bass selection with the song. **Plucked
double bass** alternates two or three recordings per pitch and strength, with
separate soft, medium and strong plucks. A passage preview counts earlier plucks
so that it opens on the same take. Grid edits keep the instrument. The automatic
mix leaves room for the kick and brings up a featured banjo. Country rap keeps
its own bass and drum treatment.

On Back porch, the last string of a downstroke can ring over the bass change on
beat three. A quick return stroke or a nearby lead shortens the ring. The archtop
guitar can use a brighter pick on its middle strings. An isolated Brush ballad
fiddle note can keep its written length instead of bouncing off the string. Short
shuffle pickups keep the bouncing bow.

## Live sticks and guitar phrasing in 1.32.3

Choose **Honky-tonk shuffle** at **104 BPM** with seed **10432**, a blank idea
and three takes. Listen for **June Tavern** with piano, upright bass and a fiddle
bridge and **Cedar Hall** with harmonica and a light guitar backbeat. For a faster
guitar feature, use **Highway rock** at **116 BPM** with seed **1125**.

- Select **Country · Live sticks** or write *live sticks drums* in the idea. A
  quiet verse can use the cross-stick before the snare comes forward. New
  shuffles, pop and rock arrangements can pick this kit automatically. A saved
  arrangement keeps its own kit, as does a new beat with a kit selected by hand.
- A sparse shuffle keeps the late hi-hat before beat three. When the bass can
  carry the downbeat, the guitar can answer on two and split a pair of strings
  across the swung eighth. A lone fiddle or harmonica reply needs time to sound.
- The Highway rock wrist moves farther across the acoustic strings. The lead
  guitarist can slide from the last pitch or bend to a chord tone. The score,
  audio and MIDI retain the same targets. Written notes, player edits and old
  files without the new performance flag keep their earlier interpretation.
- A deliberate change of Country feel starts a fresh take even with a fixed
  seed. Both apps respect the current **Synthetic singing** setting.

## Starting with a blank idea in 1.32.2

Choose **Country** with an empty idea to get a complete song. Start from default
settings with **104 BPM** and seed **10432** to compare highway rock, a honky-tonk
shuffle and country pop in D major. On Windows, set **Seed** in **Producer controls**
and leave **Auto Producer** on. On iPhone, set **Seed** in **Fine-tune** and turn on
**3 takes**. Leave **Country feel** on **From idea**. Choose **Render full song**
on the phone after comparing the four-bar previews. Clear the seed for fresh songs.

For a plain request the generator picks a rhythm section that suits the mood and
tempo before it writes the chords. All six acoustic and electric Country feels are
available. Country rap needs an explicit selection or a crossover idea. A fixed BPM
outside the usual ranges uses the nearest feel and keeps your exact tempo. When two
or more takes differ, the selection buttons identify each band. All three takes
have distinct filenames. A loop request still makes a loop.

Across the same 192 seeds, the previous generator picked four feels for an empty
Country description and kept 123 within the displayed tempo ranges. This version
used six feels and all 192 were within range. With a fixed tempo of 104 BPM, 48
ideas split between country pop (18), highway rock (17) and shuffle (13). These
figures check the tempo selection. They do not measure the quality of the music.

## Guitar and lead parts in 1.32.2

- The first string keeps the pulse. A downstroke crosses the grip at a different
  speed from a return stroke. Both respond to where the chord falls in the phrase.
  An occasional answer splits one strum into separately picked strings, leaving room
  for the lead, bass pickup or drum fill. The written notes stay on the same strings.
  See [rhythm accents](https://www.premierguitar.com/lessons/acoustic-lessons/guitar-strumming-patterns)
  and [crosspicking](https://acousticguitar.com/crosspicking-101-a-private-bluegrass-lesson-with-molly-tuttle-video/).
- A high fiddle, steel or electric guitar hook can move down an octave as a unit.
  The original intervals, rhythm and expressive high notes are preserved. Explicit
  register choices and edited lines take priority.
- New automatic acoustic parts carry `design.country_strings`. The steel-string
  player uses the sounding string and attack strength to choose a recording.
  The fingerboard covers frets 0 through 15 within a semitone of the recorded note.
  The compact bank contains 108 individual notes from
  [Meta Steel Guitar 1.0.1](https://github.com/facebookincubator/Meta-open-sound/releases/tag/meta-steel-guitar-v1.0.1)
  under [CC0](https://github.com/facebookincubator/Meta-open-sound#license).
  Its license, source digest and note mapping are bundled inside
  `sib_studio/data/country-strings.zip`. Run `tools/build_country_strings.py` with
  the official WAV ZIP as the input to rebuild it. The phone loads all six strings
  together on demand. Scores saved before this change keep their previous player.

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

The new upright uses individual recordings from [Karoryfer Meatbass](https://shop.karoryfer.com/pages/free-meatbass).
Drogomir Smolken played the 1958 Otto Rubner bass, recorded by Ludwik Zamenhof.
The [CC0 source](https://github.com/sfzinstruments/karoryfer.meatbass/tree/ac9e859564bda286ab5ec672d00ff1aa2fef2895)
and [manifest](../tools/country-upright-sources.json) pin the recordings and
pitch corrections. Rebuild with `python tools/build_country_upright.py`.
The desktop archive and mobile instrument pack both include the source mapping,
license and credits. The phone downloads the samples when a song uses the new bass.

The short bow bank uses 44 isolated notes from [VSCO 2 Community Edition](https://versilian-studios.com/vsco-community/),
covering 11 pitches, two strengths and two takes. The source manifest is
[`tools/country-bow-sources.json`](../tools/country-bow-sources.json).
The 12 added brush samples combine individual microphones from
[Karoryfer Swirly Drums](https://shop.karoryfer.com/pages/free-swirly-drums)
under its [CC0 dedication](https://github.com/sfzinstruments/karoryfer.swirly-drums/blob/c40dafe0011cb2e54c0c220ff0fa308a11fc60f5/license).
**Live sticks** adds 30 hits from [Virtuosity Drums](https://github.com/sfzinstruments/virtuosity_drums)
under CC0. Each kick, snare, cross-stick and closed or open hi-hat has two strengths
and three performances per strength. The close, overhead and room microphones for
a strike all come from the same take. Rebuild with `python tools/build_studio_kits.py --room`
using the [room-kit manifest](../tools/room-kit-sources.json). The instrument archives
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

The local **Country Sessions 1.32** listening set has 19 full instrumentals.
**Acoustic set** covers tracks 16–19. All four have a level-matched earlier
performance. Switch during the verse to hear the bass or try the opening of
**Maple Falls** for the difference in bow length.
Select **Live sticks** for tracks 12–15. Switch between Roadhouse and Live sticks
on **June Turnpike**, hear the fiddle leave room for a fill on **June Tavern**,
or follow the quieter shuffle on **Cedar Hall**. **Guitar takes** compares three
1.32.2 guitar performances at 104 BPM. Five other pairs compare arrangement changes.
The 15 pairs are matched to −16 LUFS for switching. Downloads use the full-level
revised mix. The listening files are separate from the app and repository.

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
