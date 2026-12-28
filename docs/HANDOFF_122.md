# SIB Studio Mixer 1.22.0 · Recording and melody modes

December 27, 2026. Resumed from [1.21](HANDOFF_121.md). Preserve the local working tree, including its untracked app source and audio banks. A clean checkout lacks earlier local work.

## Open and listen

- Windows app in `dist/studio-1.22/SIB Studio Mixer/SIB Studio Mixer.exe`. Keep the adjacent `_internal` directory.
- [User guide](STUDIO_122.md). In **Write → Beat Maker → Hum / Tap / Clip → Instrument clip…**, **Rebuild my melody** is the default. **Use my recording** retains the selected passage, with reversible cleanup. Auto length generates a song.
- The private, Git-ignored folder `SIB Studio Projects/Recording 29` contains `Listen.html`, the 39-second comparison, four pairs of full tracks, plans, MIDI and download archives. The page switches A and B at the current position. Keep local recordings and plans that embed them out of app assets and public examples.
- The actual source has 37 attacks from about 2.08 seconds. Stronger partials alternate between different voices of parallel thirds. The detected lower notes are F5 and G5 and the upper notes are A5 and B5. Both parts remain in the replayed hooks. The original audio stays separate from the application.

| Song | Style | BPM | Rebuilt sound | Seed |
| --- | --- | ---: | --- | ---: |
| Tail Lights | Trap | 140 | Grand piano | 29741 |
| Porch Swing | Country | 110 | Twang guitar | 20621 |
| Night Window | R&B | 79 | Stage 73 | 7292 |
| Pocket Change | Boom bap | 94 | Vibraphone | 4520 |

The first two pairs move down one octave. Each pair shares a tempo, seed, section map and melody anchors. The production settings vary between songs. Use the saved plans for exact arrangements. A contains the recording. B contains no imported audio. Saving a recording plan with playback disabled still retains its source passage.

## Code and maintenance

- `instrument.py` handles the two-minute cap, rejection of release transients and quiet handling noise, paired pitches, suggestions, phrase grid and reversible cleanup. `sketching.py` passes the results to the plan. The instrument guess is a heuristic. Dense polyphony is outside the scope of this detector.
- `reinterpret.py` controls performance dynamics, strum accents, kick placement, compatible reharmonization and section variations. New plan flags are under `sketch`. Earlier recordings without the cleanup flag retain their treatment. Edited drum patterns bypass automatic accents.
- `country.py` contains country-specific phrasing, kits, walk-ups and answers. The key `playing.country` selects the new behavior. `rhythm.py` supplies quiet kicks under bass walks. `mixing.py` leaves the playing drier and softens country transients. Country · Slow dance and Country · Highway join the earlier presets.
- `beat_sketch.py` and `beatmaker_panel.py` expose the two modes, player choice and cleanup. The recorded sound can be compared with its untreated version in Sounds.
- Use generated tones for tests. Next useful cases include more varied simultaneous intervals and irregularly timed picked notes. Playback of extreme transpositions and inferred key choices still benefits from listening.

## Verification

- The full run passed 832 tests and found two country regressions. Both were fixed. A subsequent 142-test run including both failure cases passed. The complete suite was not rerun after those fixes. The finished country mixes and archives were refreshed.
- Windows packaging used a cached dependency analysis with a fresh Python archive. The versioned app opened and closed in an isolated smoke test. The bundle has 134 app modules and 11 matching data assets. The bundled detector reproduced the stored recording and the MIDI exports of all eight plans.
- All eight MP3s decoded to the frame counts of the 44.1 kHz stereo 24-bit WAVs. All eight WAVs measured −1.40 dBTP. The listening page switched to the second version while playing, with audio muted during the page check. The offscreen dialog and Auto Producer check used the actual file. Cleanup changed the audible mix and toggling it twice restored the original result.
- 57 reference MIDI files under docs/audio and 4 local 1.21 MIDI files matched. Twelve older examples have no reference MIDI. Logs and local packaging helpers are under build. No commit or push was made.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests --tb=short
.\.venv\Scripts\python.exe tools/audit_beat_generation.py --midi-only docs/audio
.\.venv\Scripts\python.exe tools/audit_beat_generation.py --replay "SIB Studio Projects/Recording 29"
.\.venv\Scripts\python.exe -m PyInstaller --workpath build/studio-1.22-clean --distpath dist/studio-1.22-clean "SIB Studio Mixer.spec"
```
