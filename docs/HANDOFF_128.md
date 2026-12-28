# SIB Studio Mixer 1.28 · Rap flow

The Windows app is in `dist/studio-1.28/SIB Studio Mixer`. Keep the executable alongside its `_internal` folder. Unchanged runtime files and samples use hard links to conserve space. Replace files when packaging updates. Avoid editing shared runtime files in place.

## Listen

[Second Wind](../SIB%20Studio%20Projects/Second%20Wind%201.28/Second%20Wind.mp3) is a new melodic trap track in G-sharp minor at 140 BPM. The first hook starts at 0:14, the verse at 0:27, the bridge at 1:09 and the final hook at 1:36. The song uses Late entry. The guitar chord fader is at 86% and Vocal chops is muted. These choices are saved with this take. The vocals use edited, wordless VocalSet recordings. See `Vocal credit.txt` for attribution and the CC BY 4.0 license.

[Four grooves](../SIB%20Studio%20Projects/Second%20Wind%201.28/Four%20grooves.mp3) plays four bars from each hook at matched loudness. The four numbered eight-bar takes in the same folder include the original vocal chops. Each uses seed 892741, the same instruments, tempo and key. The melody and harmony follow each groove.

| Start | Rap flow | What to listen for |
| --- | --- | --- |
| 0:00 | Floating half-time | A long bass note under the sung reply. |
| 0:07 | Driving syncopation | Short doubles on either side of the snare, with a longer note after the pickup. |
| 0:14 | Loose pocket | The bass releases quickly after the swung offbeat. |
| 0:21 | Late entry | The second bar opens on a rest. The kick and bass re-enter together. |

Open the `.sibbeat.json` files with **Write → Beat Maker → Open**. To generate a take, choose **Rap flow** and **Balanced** or **Spacious** density. **Sounds → Studio balance** controls the mix and extra rhythmic phrasing. **Full** density and **More** fills keep the denser patterns. See the [previous release](HANDOFF_127.md) for the matched comparison player and five full mixes.

## Implementation

The generator records `design.rhythm_phrasing = 1` for new rap flows. Earlier songs have no marker and continue using the saved performance. In `production_mix.py`, the kick retains the opening accent, answers it in the middle two bars and leaves the last bar to the turnaround writer. The bass in `rap_drums.py` follows those kicks. Automatic bass length responds to the distance to the next kick or the end of the phrase. Close driving doubles keep the root pitch. Explicit bass modes still control the articulation. A user-edited drum or bass part, a clip or a reference bypasses the new phrase writer.

## Verification

258 focused tests passed, including the four flows, rhythm controls, singer, saved arrangements, clip generation, swing, phrase timing, mixing and partial edits. Across 96 generated takes and 4,884 verse and hook bars per setting, the earlier version with Studio balance disabled had 12,674 kicks and 33,503 hi-hats. With Studio balance enabled, the counts were 10,093 and 22,393. There were no empty drum bars or bass starts without a kick in those sections. The four flows produced 34, 33, 29 and 41 different first-four-bar kick patterns across the verse visits in the test.

The Windows build opened using isolated settings. All 140 packaged modules matched the current source and 11 assets matched the local banks. The bundled engine reproduced MIDI from the earlier examples, rendered each new hook and recalled the new files. The panel test checked cached playback against a fresh render. No physical recording or speaker calibration was involved.

The full 24-bit stereo WAV measured −13.44 integrated LUFS and −1.4 dBTP. The mono fold-down lost 0.27 dB. There were no interior 50 ms windows below −60 dB, excluding the first two and last four seconds. The local ZIP passed integrity checks on all 19 files. Scripts and logs in `build/qa128` use private project audio and the installed banks.
