# SIB Studio Mixer 1.23.0 · Balance and ambience

December 27, 2026. See the [guide](STUDIO_123.md) and [1.22 handoff](HANDOFF_122.md). The local project contains untracked source, assets and audio banks. Keep the working tree intact. The Windows app lives at `dist/studio-1.23/SIB Studio Mixer/SIB Studio Mixer.exe` with its adjacent `_internal` folder.

## Listen

The private `SIB Studio Projects/After Hours 1.23` folder contains `Listen.html`, a level-matched before/after MP3 and nine WAV/MP3 pairs with MIDI and editable plans. Keep the sibling `Recording 29` folder for the earlier audio. The first four songs use the saved 1.22 takes with Balanced density and matched arrangements. The player's **Hook** and **Bridge** buttons seek to the actual arranged sections. Compare both lead modes and both production versions. The comparison MP3 plays two bars of each rebuilt hook before and after the upgrade.

| Track | Style | Ambience | Rebuilt lead |
| --- | --- | --- | --- |
| Night Window | R&B, 79 BPM | Shoreline | Electric piano |
| Tail Lights | Dark trap, 140 BPM | Window rain | Grand piano |
| Porch Swing | Country, 110 BPM | Night insects | Twang guitar |
| Pocket Change | Boom bap, 94 BPM | Passing traffic | Vibraphone |
| Off the Map | Melodic trap, 138 BPM | Hill wind | Original, Spacious, clean guitar and sung refrain |

The recording plans embed the selected audio. Keep them private. The rebuilt plans have no imported audio. The separate original track uses the installed VocalSet samples, credited on the listening page, in the audio collection and in the editable archive.

## Implementation

- The absence of `density` selects the original arrangement and signal path. `balance.py` resolves generated kick conflicts after the clip and turnaround writers and before bass, then chooses one cymbal per stroke and protects the steady pulse. Hook grid edits are applied afterwards. Reference grids and hand-written kits bypass those passes. In `rhythm.py`, the Jersey closing figure replaces its pickup. Keep the triplet intact. `rap_drums.py` reduces repeated rolls on long verses.
- `reinterpret.py` and `fretboard.py` choose supporting guitar strokes and derive a short answer from a clip interval and its timing. `producer.py` evaluates the arranged hook and verse, counting a strum as one gesture and bass plus kick as one accent. `engine.py` distinguishes melody note density from the user setting.
- `mixing.py` preserves headroom on the drum bus, removes the percussion echo and redundant synthetic impact, and controls hook arrivals. `balance.calibrate` measures the 85th percentile of active 100 ms blocks, using a bounded trim per part. `balance.make_room` follows the played notes on a 100 Hz control clock. The cached buses are pre-fader. Changes to foreground notes must invalidate their backing envelopes.
- `ambience.py` creates stereo environments from seeded noise, resonances, envelopes and moving sources. Stored scene, level and seed make recall deterministic. The environment shares the FX stem with transitions. A change of scene reuses the instrument buses. The generator runs offline during beat rendering. Recorded audio and notes stay in the user's project.
- `beatmaker_panel.py` exposes defaults under Producer controls and current-take changes in Sounds. `tests/test_balance_123.py` covers overlapping strokes, bass lock, clip anchors, control smoothing, cache invalidation, level matching, scene changes, recall, empty sections and density selection.

## Verification

Local reproducibility scripts and logs are in `build/qa123`, `build/smoke123.py` and `build/verify_packed123.py`. Windows packaging used the repository PyInstaller spec for a fresh dependency analysis and a refreshed Python archive for the last edits. The source application is also available through `SIB Studio Mixer.bat`.

The full suite passed 852 tests before the final density argument and Jersey pickup corrections. The listening room was tested in headless Chrome with audio muted and separate listening checks on rendered excerpts. The offscreen Qt WebEngine harness timed out during initialization. The page is self-contained apart from its local files and needs a browser that plays MP3.

After the last corrections, 276 targeted tests passed. The packaged executable opened and closed with isolated settings. All 136 bundled SIB modules matched the source and all 11 data files matched. Programmatic tests reproduced the 37 recorded attacks, MIDI for the earlier eight mixes and the nine new exports, and a rendered hook from each new plan. Offscreen Beat Maker checks covered selection before generation, changing scenes and levels, shuffling without synthesizing the band again, restoring a saved plan and exporting the FX stem.

`build/qa123/finalstyles.log` compares the same 192 full arrangements with original and balanced treatment, 12 seeds in each of 16 styles. Same-family cymbal strokes less than 25 ms apart went from 7,202 to zero. The remaining close backbeat pairs were deliberate rim flams, and the remaining short kick intervals were Jersey Club triplets. For the four rebuilt Recording 29 songs, the written lead lines were unchanged. Drum events went from 2,052 to 1,801. These checks measure arrangement differences, not perceived quality. No commit or push was made.
