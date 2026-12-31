# SIB Studio Mixer 1.31.2

[Studio for iPhone](https://tdprinting.github.io/SIB-Studio-Mixer/) · [Windows builds](https://github.com/tdprinting/SIB-Studio-Mixer/actions/workflows/build-windows.yml) · [Previous handoff](HANDOFF_130.md)

## Start with an instrumental

Open **Beat Maker** in the desktop studio or **Create** on iPhone. Try **Balanced** with
**Auto Producer** on Windows or **3 takes** on iPhone. Play the same verse and hook on
each, then render the song. The short preview doesn't cover the whole arrangement.

**Synthetic singing** starts off. The switch belongs to one idea and its retries.
Choosing another preset or opening another song resets it. A saved vocal arrangement
keeps its own singers, mix and mutes. Turning a singer off for playback is separate from
choosing whether to add a new singer. **Atmospheric FX** on Windows and **Ambience** on
iPhone are independent. Neither switch prevents recording, writing or bringing your own
take into the Windows backing generator.

To move a beat, export its editable `.sibbeat.json` and open it on the other device.
An audio file is useful for listening and sharing. Keep the beat file to edit the music.
The pocket, chosen players and mix travel with it. Custom desktop sounds can require the
original samples or a portable substitute. Back up phone projects in Files before clearing
site storage. Dropbox sync is outside this release.

## Listen for the shape of the song

| Try | What to listen for |
| --- | --- |
| Trap · Night orbit | A repeating low-end figure under the two guitar parts. The rhythm gives the high notes a reference point. |
| Trap · Slow Flood | Hear the hook, then the gaps between guitar phrases in the verse. |
| Rap · Rearview | Check the return to the kick pattern after a fill. |
| Country · Dirt road | The guitar follows the bass while the fiddle carries the longer line. |

The engine carries a short phrase between sections and varies its ending as the harmony
changes. The bass follows the kick on one swing clock. A later hook can accent the same
pattern differently. A fill can close the phrase without replacing the groove on the next
downbeat. In slower rap, the answering bar can borrow a late hit from the drummer's
fourth bar. The short guitar part can ring into beat three if the front line is empty.

**Spacious** leaves longer rests. **Full** gives the band room to play more notes.
**Original** bypasses the new automatic arrangement. Custom sections, imported material,
Songbook, a fitted vocal, and written grids or piano-roll edits have separate rules.
Keep an audio print when exact recall of an old mix matters. Replaying an editable file
uses the installed renderer and its current samples.

The musical references behind this work include [Berklee on connecting chords](https://online.berklee.edu/takenote/voice-leading-paradigms-for-harmony-in-music-composition/),
[Ableton on removing parts during arrangement](https://makingmusic.ableton.com/arranging-as-a-subtractive-process)
and [Witek and colleagues on syncopation and groove](https://journals.plos.org/plosone/article?id=10.1371/journal.pone.0094446).
The timing and mix choices here were evaluated on SIB performances. The references
informed the arrangements.

## Changes in 1.31.2

- In a quiet R&B, West Coast, lo-fi or boom bap verse a player can hold the top note
  through beat three, then pick it separately in the answering bar. The same hand plays
  the same notes. The change is for new Balanced arrangements with space in the lead.
- Lo-fi keeps the filter and tape motion. To add record noise, choose **Vinyl surface**
  in the ambience controls. New arrangements can turn it fully off. Earlier files retain
  the original noise until the user chooses a new scene.
- On the phone, **Restore instrumental reply** recovers the player and notes replaced by
  a synthetic hook, even after saving, reloading and muting the singer. Try the new
  phone layer test with capture blocked. It compares the actual WAV before and after.

## Changes in 1.31.1

- Synthetic singing stays off for each new idea. An explicit choice survives a retry of the same fixed seed or captured rhythm
  on the phone. A new blank idea starts fresh even if the genre is unchanged.
- A long final leap in a Space take can settle on a nearby tonic already in the chord.
  A held reply can take the place of a doubled string on the middle return. Both changes
  keep the lead rhythm intact. On the melodic trap kit, the closed hat sits about 1.5 dB lower.
- Steel-style guitar uses the electric guitar recordings. Some picked notes now come through
  the volume swell. A connected slide keeps one attack. The MIDI expression curve follows
  the same motion. [Steel Guitar Academy](https://steelguitaracademy.com/instruction/techniques/)
  and [Splice's player interviews](https://splice.com/blog/keeping-pedal-steel-guitar-alive/)
  describe the use of the volume pedal for sustain and phrasing.
- New arrangements store `phrase_dynamics` in their design. Existing plans retain their
  original timing, attacks and balance. A missing expansion kit can use a related recording
  while preserving the requested kit in the editable file. Restore the bank and reopen it.
- Auto balance on Windows reserves processing time for live send effects, monitored microphones
  and effects printed during recording. The selected track has priority. Preparing more tracks
  ahead of playback can take longer the first time. The de-esser discards old frequency
  measurements after an edit. Pre-delayed reverb reads its recent audio without copying it.

## What changed

- `beatgen/workstation.py` owns the shared creation policy. Call `compose` for user-facing
  generation. Only a boolean true opts into a singer. The lower-level `engine.make_plan`
  retains its legacy prompt handling. Preserve a loaded score when reopening a song.
- `song_lead.py`, `song_pocket.py` and `song_bed.py` shape the theme, drums and bass,
  and supporting player. The two guitars trade space. A held piano note can cross a gap
  while the low hand releases. Automatic jobs have a versioned flag in the design.
- Recorded pianos have steadier attacks. Low sustained string backing uses a cello when
  available. The country guitar follows alternating bass. Softer train-beat strokes sit
  behind the accented offbeats. See [drum kits and credits](STUDIO_KITS.md) for the new
  Cross stick and Brush room recordings, source manifest and rebuild instructions.
- Four-bar passages retain the full-song filter clock. MIDI note ends respect swing,
  slide timing, section stops and player mutes. Cut, revoice and reroll operations keep
  written performances and deliberate omissions.
- Windows updates cover recording rescue on disk errors, punch and retry, timeline
  selection, edit undo, project identity, saved versions, stereo repair, pitch edits,
  FX automation and live playback recovery. Worker completion releases its captured
  audio on the UI thread, including after cancellation. Recording and driver latency
  still depend on the audio hardware and workload.
- Phone updates cover interrupted playback, keeping unsaved edits, note and lyric timing,
  library recovery, large ZIP imports, export retries, offscreen worker cleanup and
  offline startup. The mobile site runs the shared Python engine on the device.

## Verification and limits

The listening comparison used nine existing instrumental briefs with the same seeds,
players, keys, tempos, lengths and take choices. Within each hook, count the distinct
entry times of the lead, reply and chord parts, grouping onsets to the nearest 32nd note.
For the drum comparison, compare kick positions with those two bars later in the same
section. These are averages across the nine songs, including rests.

| Listening check | Earlier | Revised |
| --- | ---: | ---: |
| Upper-part entrances per hook bar | 5.32 | 3.47 |
| Upper-part entrances per verse bar | 3.55 | 2.29 |
| Hook kick patterns matching two bars later | 10.4% | 78.7% |
| Hook bass attack patterns matching two bars later | 22.8% | 81.3% |

A recurring pattern can be dull, and a gap can be intentional. Listen to the transitions
as well as counting notes. The local listening room includes three same-seed comparisons
with playback gain matched to −16 LUFS. The eight 44.1 kHz stereo masters, example projects,
and phone pack are local listening material and do not ship in the app.

### Recheck a build

Use Python 3.12, Git LFS, the project dependencies and pytest. Use an isolated settings
file for offscreen GUI checks. The mobile scripts require Node, Playwright Core, Chrome
and Playwright WebKit. Run one browser sweep at a time on a low-memory computer.

```powershell
git lfs pull
$env:SIB_PYTHON = "$pwd\.venv\Scripts\python.exe"
$env:OPENBLAS_NUM_THREADS = "1"
$env:OMP_NUM_THREADS = "1"
$env:QT_QPA_PLATFORM = "offscreen"
$env:SIB_SETTINGS_INI = Join-Path $env:TEMP "sib-test-131.ini"
& $env:SIB_PYTHON -m pytest -q tests
& $env:SIB_PYTHON tools/build_mobile.py
& $env:SIB_PYTHON -m http.server 8766 --bind 127.0.0.1 --directory build/phone/site
```

In a second terminal with the same `SIB_PYTHON` setting, run the following checks.

```powershell
node tools/test_mobile_parity.cjs http://127.0.0.1:8766/ --all
node tools/test_mobile_parity.cjs http://127.0.0.1:8766/ --all --webkit
node tools/test_mobile_singing131.cjs
node tools/test_mobile_layers.cjs http://127.0.0.1:8766/
node tools/test_mobile_layers.cjs http://127.0.0.1:8766/ --webkit
node --expose-gc tools/test_mobile_zip131.cjs
```

The parity test compares the plan, exact MIDI bytes and 24 kHz stereo excerpt audio
against native Python. The relative error limit is −58 dB. A phone preview and a
44.1 kHz master have different sample rates. Browser tests do not cover a physical
iPhone, audio interruptions from calls, real share destinations, every Windows audio
driver, or third-party plugins.

`python tools/audit_beat_flow.py <directory>` reports per-song phrase counts, bass onsets,
upper-part attacks, actual overlap, rests and kick recurrence. Its kick ratio deliberately
skips pairs of empty bars. Use the flagged timestamps to check the rendered audio.
