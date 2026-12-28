# SIB Studio Mixer 1.25 · Live phrasing

December 27, 2026. [Previous handoff](HANDOFF_124.md). Run `dist/studio-1.25/SIB Studio Mixer/SIB Studio Mixer.exe` with its adjacent `_internal` directory. The earlier 1.24 app remains available. The local project includes untracked source files and sample banks. Keep the working tree intact.

## Listen to After Midnight

Open `SIB Studio Projects/After Midnight 1.25/Listen.html` beside the MP3s. The player jumps to the verse, bridge and each of the three hooks. The 22-second sampler plays four bars of each song. The lead and backing voices are original wordless melodies performed with edited VocalSet recordings. Attribution and the CC BY 4.0 license link are in the audio metadata and `Vocal credit.txt`.

| Track | Tempo | Key | Listen for |
| --- | --- | --- | --- |
| Rain Check | 134 | F♯ minor | The floating lead and guitar slide in the first hook. The bridge at 0:50 brings the guitarist forward. |
| Low Ceiling | 146 | E♭ minor | A late vocal entrance, plucked harp, bowed strings and a drill kit. The full second hook starts at 0:39. |
| Exit Signs | 126 | C minor | A swung beat with fingerpicked nylon guitar and grand piano. The two voices start trading lines at 0:27. |

Choose **Write → Beat Maker → Open…** and select a `.sibbeat.json` to recall the exact take. Each named preset generates a new variation. The examples use specific keys, selected forms and subtle environments. Low Ceiling and Exit Signs also use selected drum kits. Compare **Live phrasing** in the vocal hook menu. Leave **Humanize** above zero for instrument articulation. The existing vocal layer controls still isolate the lead, replies, harmonies and chops where available.

## Implementation

- New recorded rap flow and R&B plans store `design.performance = 2`. Previously saved projects retain their performance path. References, sketches and manual edits keep their timing. The marker participates in the processed stem cache check.
- `vocal_takes.py` uses the recorded pitch track to overlap adjacent pitch cycles on the new note clock. A singer keeps the same vocal source through each line. Quiet intervals in the original exercise are excluded from sustained vowels. With **Live phrasing** off, the melody stays in place and the earlier sampler plays it. `flow.py` connects selected floating and late phrases across a bar boundary. The editor still stores each half in its own bar.
- `performance.py`, `guitar.py`, `interplay.py` and `session.py` control chord rolls, finger changes, selective slides, resonance and bow pressure. `texture.py` keeps the voice and instrumental attacks clear while filtering the reflections.
- The regression run passed 862 tests, excluding `test_themes_ui.py`. After the mid-vowel breath fix, 191 focused tests passed, including 13 new checks in `tests/test_performance_125.py`. The totals overlap. The packaged app launched offscreen. Its 138 modules matched the source and 11 assets matched the local files. The packaged engine reproduced MIDI for the 1.20 examples, Recording 29, After Hours, Night Signals and After Midnight. It rendered each new hook.
- All three 24-bit stereo WAVs measured −1.4 dBTP at 44.1 kHz. Listening checks covered individual voices, the hooks, transitions and the sampler. The private render and packaging helpers in `build/qa125` depend on local projects. Keep the editable plans and masters in the project folder.
