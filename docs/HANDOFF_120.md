# SIB Studio Mixer 1.20.0 · Beat Maker handoff

**December 27, 2026** · Main goal: make generated beats feel more musical, give the parts room to answer each other, and preserve that performance through editing and export.

## Start here

- **Windows:** Open `dist\studio-1.21\SIB Studio Mixer\SIB Studio Mixer.exe` from the project folder. Keep the adjacent `_internal` folder with the executable. This is the verified build containing these Beat Maker improvements and the [subsequent instrument clip work](HANDOFF_121.md).
- **Skip the `studio-1.20` bundle.** The source advanced to 1.21 while it was packaging. That executable launches but displays 1.20.0 alongside newer modules. It should not be distributed as a 1.20 release.
- **Listen:** [Night Shift · Hook, Space and Bounce](audio/Studio%201.20/Takes/Night%20Shift%20-%20Three%20takes.mp3) starts each take at **0:00**, **0:10.71** and **0:21.43**. Listen for the trumpet’s entry, the pauses between guitar phrases and the length of the bass notes.
- **Compare:** [Slow Fade](audio/Studio%201.20/Slow%20Fade%20-%20Before%20and%20after.mp3) switches to the new backing at **0:12.21**. [Night Shift](audio/Studio%201.20/Night%20Shift%20-%20Before%20and%20after.mp3) switches at **0:20.93**. Both comparisons use matched loudness.
- **Edit:** In **Write → Beat Maker → Open…**, load a `.sibbeat.json` from `docs\audio\Studio 1.20`. [Listening guide](STUDIO_120.md) includes six editable beats, MIDI, full songs, the Cross Town instrumental, verse timings and [recording credits](audio/Studio%201.20/Recording%20credits.txt). Keep the VocalSet attribution with releases that use those voices.

## What changed

1. **Generate beat** with **Trap · Cross town** or **Rap · Night shift**. Auto Producer ranks the actual Hook, Space and Bounce performances, including the second half of long hooks and the opening verse. Singers trade lines; instruments answer in the gaps. Space leaves an opening for recording.
2. **Sounds → Backing band** switches instrument replies, open chord voicings and kick/bass turns independently. Compatible new beats start with the options on. Earlier plans retain their saved performance. Reference beats, sketches, beat switches, solo parts and manual notes have separate protections.
3. A two-bar hi-hat figure follows the kick, varies by section and leaves fills alone. Swing shortens pickups when needed. Four- and eight-bar MIDI loops include the trailing rests on every track.
4. **Drum sequencer and rolls** shows all eight bars on compatible long patterns. **Hooks only** changes steps across the hooks while preserving the verses and bridge. Moving kicks writes that bar’s kick rhythm and re-locks generated bass; a velocity edit keeps the existing timing. Turn **Hooks only** off to repeat the entire pattern throughout the song. Save a copy before replacing a whole pattern or rerolling drums.

## Verification

- Across **540 arrangements** from **30 presets**, the share of the lead instrument’s written note time overlapping a singer fell from **61.57% to 12.25%** with the backing options enabled. The sample covered 3,304 vocal and 8,892 instrumental hook bars. These are score measurements; use the clips to judge the sound.
- **1,392** eligible loops checked for hi-hat timing. The opening rhythm changed in **1,179** of them. A one-cell percussion edit preserved the other parts in 360 four-bar loops, 360 eight-bar loops and 360 songs.
- **57** saved MIDI files reproduced byte for byte, including 51 older examples. Another 12 old plans had no matching MIDI. All three full-song WAV replays matched within `4.2e-7` peak sample error and measured **−1.4 dBTP**. The three short takes matched their saved MIDI and audio. The complete example folder has 27 files.
- The subsequent 1.21 full run passed **827 tests**, including the final hi-hat, MIDI and sequencer changes (`build\qa-v121-tests\suite.log`). The five focused kick and velocity checks passed after fixing a missing kick on a returning Cross Town hook.
- All **132** bundled SIB modules in `studio-1.21` matched the workspace source. The Windows launch check passed with 11 matching data assets. The bundled Beat Maker reproduced all six 1.20 MIDI files, regenerated the three Night Shift takes, preserved the three hook edits and rendered audible changes with the backing options switched on and off.
- The offscreen Beat Maker panel check passed: bar six was editable, the two percussion strokes returned in all three Night Shift hooks, and the bass stayed unchanged after save/reopen. Switching to a full manual pattern also worked. This check exercised the controls and score without using an audio device.

## Continue development

Branch `sib-studio-mixer`, base commit `c1bfcf9`. The 1.20 work and a substantial amount of earlier work are local and uncommitted. Many source files, sample banks and examples are untracked. Preserve the working folder; a fresh checkout of that commit lacks these changes. No commit or push was made.

- `sib_studio/core/beatgen/engine.py` handles plans, presets, rerolls, edits, rendering and MIDI. `arrangement.py` produces the shared score. `interplay.py`, `phrases.py`, `singing.py`, `voices.py`, `rhythm.py` and `rap_drums.py` handle the performances. `producer.py` ranks the takes; `mixing.py` shapes the audible replies.
- `design.version == 2` gates the new score behavior. Missing backing settings preserve legacy playback. `rhythm.hat_phrase` and `rhythm.hook_edits` travel with the saved take. Apply octave shifts after arranging so inversions, glides and singer roles survive a round trip.
- `sib_studio/gui/beatmaker_panel.py`, `beat_pianoroll.py` and `beat_stage.py` expose the controls. Regression cases live in `tests/test_backing_band_120.py` and `tests/test_groove_120.py`.
- **Reproduce the demos:** Cross Town seed `722857006`, Night Shift `734293677`, Slow Fade `467` from the 1.19 plan. The three Night Shift loops use Auto Producer seed `120`, D minor, 94 BPM. Use the saved plans for the exact performances. Generating from the presets alone creates fresh takes.

From PowerShell in the project folder, run heavy jobs one at a time:

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/test_groove_120.py tests/test_backing_band_120.py --tb=short
.\.venv\Scripts\python.exe -m pytest -q tests --tb=short
.\.venv\Scripts\python.exe tools/audit_beat_generation.py --midi-only docs/audio
.\.venv\Scripts\python.exe build/verify120.py packed121
```

The [listening guide](STUDIO_120.md#check-the-examples-from-source) has the score and audio checks. The last command checks the existing 1.21 bundle against the 1.20 examples. Its log is `build\qa-v120-tests\packed121-release.log`. The local helpers, logs and Windows bundles under `build` and `dist` are ignored by Git. See the [1.21 handoff](HANDOFF_121.md) for the current build command. The local recording recipe `build\showcase120.py` overwrites demo files; use it only when deliberately refreshing them.
