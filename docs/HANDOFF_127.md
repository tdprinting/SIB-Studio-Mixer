# SIB Studio Mixer 1.27 · Studio balance

December 27, 2026. [Previous release](HANDOFF_126.md). Keep the Windows app in `dist/studio-1.27/SIB Studio Mixer` beside its `_internal` directory. Earlier versions and projects are still available.

## Listen

Open `SIB Studio Projects/In Balance 1.27/Listen.html` with the MP3s alongside it. The first four songs use the saved 1.26 performances, with the new setting applied. **Before** and **After** switch between them at the same position. The player matches whole-song loudness. For a quicker comparison play **Before and after.mp3**, where each four-bar excerpt is matched separately.

| Take | Listen for |
| --- | --- |
| Cold Front | At 0:30, the kick follows the piano and leaves gaps for the sung response. |
| Low Ceiling | At 0:13, follow the string line as the harp enters. The drums leave the center open. |
| Rain Check | At 0:21, the guitar lands over a quieter kit and sustained electric piano. |
| Exit Signs | At 0:04, listen to the rhythm of the nylon guitar between the piano and hat strokes. |
| Still Water | A new song at 136 BPM in D minor. The opening hook comes back after the verse. The bridge at 0:58 brings the guitar forward before the second verse. |

Open a `.sibbeat.json` in **Write → Beat Maker → Open…** to recall a take. The sung parts use wordless VocalSet recordings. Attribution and the CC BY 4.0 link are in the audio metadata and `Vocal credit.txt`.

## Controls

- **Sounds → Studio balance** applies automatic level changes before the track faders. New generated plans store the setting. Earlier projects can opt in. Original density and reference-based plans keep their own path.
- On generated rap flows, **Balanced** and **Spacious** leave gaps in the hat line and thin some kick doubles. The drummer listens to the melody before the bass is written. **Full** density or **More** fills keeps the more active pattern. Manual drum grids and uploaded performances retain their timing.
- The default master measures several sections including the last hook. Its target is −11.5 LUFS for the selected active passage, with a −1.4 dBTP ceiling. A whole-song reading includes quiet intros, breaks and tails.

## Implementation

`production_mix.py` uses the saved `design.production_mix` flag. It measures K-weighted 200 ms energy in chunks after each instrument's effects and ducking. A gated percentile sets a bounded gain for the performance. The verse and hook can each move a little from that level. Smooth transitions preserve the attack of the next downbeat. Lead notes make room for the singer in the center while stereo reflections continue. All adjustments precede manual faders, cached remixing and stem export.

`rap_drums.py` resolves the kick response before the bass player locks to it. `arrangement.py` shapes the hats before manual hook edits. `texture.py` retains more of the recorded kick body, reduces added snare noise and omits synthetic grit on closed hats for the supported electric kits. Cached drum audio is refreshed when the treatment changes.

Local comparison and measurement scripts are in `build/qa127`. They depend on the installed sample banks and private projects. Preserve untracked source and audio assets.

## Verification

- 201 focused tests passed. The packaged Windows build opened with isolated settings, recalled the saved plans and rendered the new hooks. The balance switch produced the same result for a cached edit and a fresh render.
- Across 96 arrangements and 4,884 verse and hook bars per version, kicks went from 12,674 to 10,012 and hi-hats from 33,503 to 22,375. There were no empty drum bars or unpaired bass starts in the measured sections. Sparse breaks outside those sections are intentional.
- All five 24-bit, 44.1 kHz stereo WAVs measured −1.4 dBTP at 4× oversampling and −13.23 to −12.44 integrated LUFS. Mono fold-down lost 0.10 to 0.72 dB. No interior 50 ms window fell below −60 dB, excluding the first two and last four seconds. Eight extra 24 kHz loop renders covered trap, boom bap, West Coast, R&B, drill, country, lo-fi and melodic trap.
- The comparison player retained the playhead when switching takes. The three ZIP files passed integrity checks. Listening checks used digital playback. Fast vocal chops and some slides still sound sampled.
