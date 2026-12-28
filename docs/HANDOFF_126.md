# SIB Studio Mixer 1.26 · Connected phrases

December 27, 2026. [Previous handoff](HANDOFF_125.md). Run `dist/studio-1.26/SIB Studio Mixer/SIB Studio Mixer.exe` with its adjacent `_internal` folder. The 1.25 build and originals are still available.

## Compare the same take

Open `SIB Studio Projects/After Midnight 1.26/Listen.html` with the MP3s beside it. Choose **Before** or **After** to switch versions at the same playback position. **Play all comparisons** plays one bar leading into each verse and the next three bars, first the previous version and then the revision. These excerpts are loudness matched. Each pair shares the same tempo, harmony, hook, vocal notes, kick and bass events.

| Track | First verse | What to listen for |
| --- | --- | --- |
| Rain Check | 0:21 | Clean guitar carries the last pickup into the verse. Electric piano answers the kick with the upper keys. |
| Low Ceiling | 0:13 | The high string line moves above a held voice. The harp answers in the first gap. |
| Exit Signs | 0:04 | Soft swung hi-hats play between the quarter notes. The piano answers over the original nylon picking. |

**Cold Front** is a separate, new example in `SIB Studio Projects/Cold Front 1.26`. It uses the driving flow, F minor and 142 BPM. The first verse starts at 0:03. Listen to the drum break around 0:09 and to the voice carrying over the start of the second bar of the hook at 0:32. The bridge starts at 1:04 and the last hook at 1:38. Open its saved plan to hear the same performance in Beat Maker.

In **Write → Beat Maker → Open…**, load a `.sibbeat.json`, then switch **Sounds → Connect phrases**. New recorded rap flows use it by default. The 1.25 flows can opt in. Classic, reference and clip-based beats stay on their earlier paths. **Backing band → Instrument replies** controls the new melodic answers. **Fills** set to **Off** or **Less** keeps the original hat pattern. Manual parts, written guitar picking, solo bars and section masks take priority.

## Implementation

- `design.continuity = 1` selects the new performance. Missing settings preserve earlier sessions. The score pass in `continuity.py` runs after hook edits and backing arrangements and before octave shifts. Audio and MIDI use the same performance. Instrument answers come from the actual opening interval or the previous pickup. The quarter-note backbeat stays in place.
- The strings player picks nearby inversions above the sub register. Staggered bow entries keep movement in broken chords. The electric and acoustic pianos let the left hand sustain while the right hand answers. Drum processing softens bright cymbals and rim hits. Short blends on the ends of filter sweeps avoid abrupt filter resets at section boundaries.
- For driving rap flows, the first verse break keeps a quieter backbeat if the kit would otherwise fall silent. Generated ensemble, refrain and harmony lines can connect into the next bar and change vowel within a single singer's bank. The sung line is derived during arrangement, leaving the original editor notes available on bypass. Hook-only drum edits keep the verse unchanged.
- The comparison set reuses the exact 1.25 songs with the setting enabled. The voices are still edited, wordless VocalSet samples. The credit and CC BY 4.0 link are in the audio metadata and `Vocal credit.txt`. Keep local sample banks and untracked source files. Private helpers in `build/qa126` use the local example library.

## Checks

- The Windows executable launched with isolated settings. Its 139 SIB modules and 11 assets matched the local source and sample files. The bundled engine reproduced the MIDI for the saved examples through 1.26, reanalyzed Recording 29 and rendered the four current hooks. The offscreen panel check compared the switch in both directions against fresh renders, including the changed singer and verse break on Cold Front.
- The three-track comparison player passed playback, cue and version-switch tests at desktop size and a layout check at 375 pixels wide. All four stereo masters are 24-bit WAVs at 44.1 kHz and measured −1.4 dBTP. The Cold Front folder includes a separate hook comparison of the first trial and the revised take. Each excerpt was normalized to −16 LUFS before the shared output gain.
- The final focused run passed 44 tests across continuity, flow, performance and themes. The UI and audio tests ran without a physical microphone or live monitor chain.
