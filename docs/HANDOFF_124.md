# SIB Studio Mixer 1.24 · Rap flow

December 27, 2026. [Previous handoff](HANDOFF_123.md). Run `dist/studio-1.24/SIB Studio Mixer/SIB Studio Mixer.exe` beside its `_internal` folder. Version 1.23 remains available. The project has untracked source files and sample banks. Keep them with the working tree.

## Hear the changes

The local folder `SIB Studio Projects/Night Signals 1.24` contains the listening page, four complete mixes, a 32-second sampler and their editable projects. Open `Listen.html` beside the MP3s to jump between sections. Each excerpt in `Four hooks.mp3` plays four bars of the first hook. The audio uses recorded, edited VocalSet vowels. The collection includes the attribution and license in `Vocal credit.txt`.

| Track | Tempo | Key | Rap flow | What to listen for |
| --- | --- | --- | --- | --- |
| Slow Flood | 132 | F minor | Floating half-time | The kick continues under a sustained bass note as the guitar answers the singer. |
| Black Ice | 151 | C♯ minor | Driving syncopation | The piano comes back in short bursts between the first verse lines. |
| Dead Air | 143 | B♭ minor | Late entry | A four-bar teaser leads into a verse with a rim. The full hook follows later. |
| Rearview | 88 | G minor | Loose pocket | Two singers trade lines over upright bass and jazz guitar. |

In **Write → Beat Maker**, choose **Open…** to load any of the four `.sibbeat.json` files. Use the named presets for new songs. The preset sets the direction and the generator chooses a new tune. The finished examples also use selected keys, environments and forms. Dead Air uses a drill kit.

## Write another take

Choose **Producer controls → Rap flow**. **Auto** favors different feels among the available Hook, Space and Bounce drafts. Choose a specific feel to keep it across the three drafts. **Classic** uses the previous writers. Try a full song with a sung refrain or vocal duet, then listen to the final hook and the second verse. The vocal layers can be muted separately. The live lead carries the short octave echoes and reverse swells.

The control applies to original trap, melodic trap, boom bap and West Coast plans. Clip, reference, directed and beat-switch arrangements keep their own timing. A manual drum grid or counter edit takes priority. A saved plan without `rap.flow` keeps its original playback.

## Engineering notes

- `flow.py` supplies the shared attack, eight-bar movement, verse answers, vocal contours, singer choices and short audio sends. The sends use a single phrase and belong to its audible lead layer. `mixing.py` varies the vocal space by feel.
- `rap_drums.py` varies kicks before the turnaround and collision checks. The bass writer works from the surviving kicks. `rap.py` and `arrangement.py` bring the instrument back into verse gaps. `producer.py` and `variation.py` compare the flow as well as the opening rhythm and contour.
- The 848-test regression run excluded `test_themes_ui.py`. After refining the verse replies, 242 focused tests passed, including 14 new tests in `test_flow_124.py`. The two totals overlap. The offscreen app launch and panel smoke tests passed. The packaged archive matched all 137 source modules and 11 assets. The packaged engine matched MIDI for the local 1.20 examples, Recording 29, After Hours 1.23 and Night Signals 1.24 and rendered all four new hooks.
- The final stereo 44.1 kHz, 24-bit WAV masters measured −1.4 dBTP each. Playback checks covered excerpts, section transitions and all 16 listening-page jumps. The private render and packaging scripts in `build/qa124` depend on the local projects. The editable plans are the durable sources for these songs.
