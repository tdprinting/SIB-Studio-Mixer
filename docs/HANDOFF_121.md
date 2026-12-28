# SIB Studio Mixer 1.21.0 · Instrument clips

December 27, 2026. Resumed from the [1.20 handoff](HANDOFF_120.md). The studio source, banks and many earlier changes are local to this working tree. Preserve them. The versioned Windows bundle runs from `dist/studio-1.21/SIB Studio Mixer/SIB Studio Mixer.exe` with its adjacent `_internal` directory. Use this folder for the new feature. A separate earlier 1.20 packaging process was still running during 1.21 development.

## Try it

Follow the [instrument clip guide](STUDIO_121.md). **Write → Beat Maker → Hum / Tap / Clip → Instrument clip…** reads the first 120 seconds. The Melody import button keeps its original hum behavior. The new importer runs in the existing analysis worker. The phrase picker, preview, manual BPM and optional drum take work together.

A local guitar session lives in the ignored folder `SIB Studio Projects/Recording 35`. Open `Listen.html` or the four-beat comparison MP3. The four full tracks include stereo 24-bit WAV, 320 kbps MP3, MIDI and editable plans. All plans include a selected recording. Keep them and any local QA copies private. The input remains separate. No audio was added to the app bundle or public examples.

## Implementation

- `sib_studio/core/beatgen/instrument.py` detects spectral attacks, estimates tuning and follows a changing voice against sustained strings. It fits a local musical grid and estimates harmonic support. The source grid stays independent of playback tempo. Automatic selection favors consistent, populated phrases. Alternate starts snap to actual attacks.
- `sketching.py` stores the notes as an edited melody. The optional `instrument_clip` dictionary stores mono FLAC, slice positions and tuning data. The original path and the rest of the take stay out of the plan. Audio is omitted by default.
- `arrangement.py` leaves room in verses, carries held notes across bars and lets the ending ring. `engine.py` maps played attacks to the arranged sections, preserves clips on unrelated rerolls and invalidates the melody cache when switching sound. Melody rerolls replace the clip. The main sound toggle is under **Sounds → Play recorded instrument**.
- `gui/beat_sketch.py` and `gui/beatmaker_panel.py` expose the controls. Tests are in `tests/test_instrument_clip_121.py` and `tests/test_beat_sketch_ui.py`. Use generated fixtures for regressions.
- Limitations include a single tracked melody, chord estimates, quantization to sixteenths, mono clip playback at a 22.05 kHz source rate and reliance on an available FFmpeg for M4A. Big transpositions can color the guitar sound. A useful next test would be manually annotated fingerpicking with bends, missed onsets and tempo drift.

## Verification

- 827 tests passed on the complete source, including the earlier sequencer work. All 57 existing examples with reference MIDI reproduced byte for byte. Twelve older plans lack a reference MIDI.
- 71 seconds of phone audio produced 124 pitched attacks. The selected passage starts at 17.79 seconds and has 30 attacks in eight bars at about 119 BPM. The actual file passed the offscreen dialog and Auto Producer check. Switching to generated playback and back restored the mix. No physical device was required.
- The four reopened plans matched their MIDI files. All four WAV replays matched within 1.2 × 10⁻⁷ peak sample difference and measured −1.40 dBTP. The full MP3 decodes and ZIP contents were checked separately.
- Windows packaging reused the prior PyInstaller dependency analysis and compiled the current source with the new module. The executable started and exited with isolated settings. Checks found all 132 SIB modules, matched 11 data assets and reproduced the exact embedded guitar from the M4A with the bundled analysis code. This is an incremental build. For a clean build use the checked-in spec with a fresh destination.
- Local verification logs are under `build/qa-v121-tests`. The Windows checks are in `build/smoke121.py` and `build/verify_packed121.py`. These helpers and the versioned app are ignored by Git.

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests --tb=short
.\.venv\Scripts\python.exe tools/audit_beat_generation.py --midi-only docs/audio
.\.venv\Scripts\python.exe tools/audit_beat_generation.py --replay "SIB Studio Projects/Recording 35"
.\.venv\Scripts\python.exe -m PyInstaller --workpath build/studio-1.21-clean --distpath dist/studio-1.21-clean "SIB Studio Mixer.spec"
```
