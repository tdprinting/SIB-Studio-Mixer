# Country, rap, trap and R&B in Beat Maker 1.10

[Hear all five grooves](audio/Studio%201.10/Five%20grooves.wav) · [Compare three takes of one idea](audio/Studio%201.10/Three%20takes.wav)

In **Write → Beat Maker**, choose **Start from a preset…** and pick a title below. Leave the instrument mode on **Studio band**, the chord rhythm and length on automatic, and **Kit by genre** on. Choose **Auto Producer** to compare Hook, Space and Bounce. To hear an exact example open its **Full song** file in Beat Maker. Generating again gives you a new performance.

| Preset | BPM | Hear eight bars | Full song | MIDI |
|---|---:|---|---|---|
| Country · Back porch | 106 | [Play](audio/Studio%201.10/Back%20porch%20-%20hook.wav) | [Open beat plan](audio/Studio%201.10/Back%20porch.sibbeat.json) | [Download](audio/Studio%201.10/Back%20porch.mid) |
| Country · Train beat | 118 | [Play](audio/Studio%201.10/Train%20beat%20-%20hook.wav) | [Open beat plan](audio/Studio%201.10/Train%20beat.sibbeat.json) | [Download](audio/Studio%201.10/Train%20beat.mid) |
| Rap · Chopped keys | 91 | [Play](audio/Studio%201.10/Chopped%20keys%20-%20hook.wav) | [Open beat plan](audio/Studio%201.10/Chopped%20keys.sibbeat.json) | [Download](audio/Studio%201.10/Chopped%20keys.mid) |
| Trap · Low brass | 146 | [Play](audio/Studio%201.10/Low%20brass%20-%20hook.wav) | [Open beat plan](audio/Studio%201.10/Low%20brass.sibbeat.json) | [Download](audio/Studio%201.10/Low%20brass.mid) |
| R&B · Slow sway | 76 | [Play](audio/Studio%201.10/Slow%20sway%20-%20hook.wav) | [Open beat plan](audio/Studio%201.10/Slow%20sway.sibbeat.json) | [Download](audio/Studio%201.10/Slow%20sway.mid) |

The five-groove comparison uses the first four bars of each preview in table order. Each excerpt has short edge fades and matched loudness. The previews use all five parts so you can hear the answering instrument even if it enters later in the full arrangement. The MIDI files carry the written parts. Use the beat plans for the recordings, mix and effects.

## What to listen for

- **Back porch** alternates low guitar notes with higher downstrokes on beats two and four. The upright bass moves from the root to the fifth. The guitar adds short upstrokes in the chorus, leaving the harmonica and fiddle room to answer each other. This follows [Acoustic Guitar’s explanation of the alternating-bass pattern](https://acousticguitar.com/want-to-play-like-johnny-cash-learn-the-boom-chuck-rhythm-in-3-easy-steps/).
- **Train beat** puts a kick on each quarter and leans into the offbeats on the snare. Listen for the brush hits between accents, the strumstick and the change from the quieter verse to the chorus. A drum fill carries the transition. See [Drumeo’s country lesson](https://www.drumeo.com/beat/5-styles-beginner-drummers/).
- **Chopped keys** uses the shorter ends of FM piano chords like a producer cutting up a record. The last slice can land just before the next bar. The slightly delayed hats play against the kick and snare. [Native Instruments’ boom bap walkthrough](https://www.native-instruments.com/blogs/blog/what-is-boom-bap) informed the timing. Plain “rap” or “hip hop” defaults to boom bap. Naming a more specific style such as drill or trap takes priority.
- **Low brass** leaves space around the nylon guitar, low horn and 808. A brief group of three hats plays in the time of two sixteenths. The slow backbeat holds its position underneath. See [How to make a trap beat](https://www.native-instruments.com/blogs/blog/how-to-make-a-trap-beat) and [Splice’s article on Atlanta trap](https://splice.com/blog/the-sound-atl-trap/).
- **Slow sway** lets a low chord tone ring while the higher voices return off the beat. The electric archtop phrases over the FM piano. Listen for the bass and kick picking up the chord accent. See [Native Instruments’ R&B voicing guide](https://www.native-instruments.com/blogs/blog/rhythm-and-blues-chord-progressions).

For the previous listening comparison, including 23 short music previews and the corresponding SIB changes, see [Listening notes](LISTENING.md).

## Three performances from one prompt

The [three-take demo](audio/Studio%201.10/Three%20takes.wav) uses the same idea each time, “after hours, 4 bar loop in F minor 82 bpm”. Each take plays for four bars.

| Take | Lead | Chord part | Effect |
|---|---|---|---|
| [Hook](audio/Studio%201.10/Hook.sibbeat.json) | FM piano | Grand piano | Dub echo |
| [Space](audio/Studio%201.10/Space.sibbeat.json) | Clean guitar | Strings | Half-speed echo |
| [Bounce](audio/Studio%201.10/Bounce.sibbeat.json) | Vibraphone | Organ | Tape drift |

**Sounds → Instrument effect** changes one part at a time. Slapback plays one short repeat. Dub echo alternates darker repeats across the stereo field. Reverse pickup swells toward an attack. Half-speed echo plays a lower, longer response. These four effects work on the lead. Tape drift, Rotary speaker, Amp tremolo and Rhythmic gate move the chord part. Choose **No extra effect** to bypass just this layer. Turn **Studio texture** back on if the menu is disabled. Older plans and reference-based takes retain their original routing.

The generator scores twelve drafts and favors a different combination of lead and chords for each take. It chooses three different effects and remembers recent choices when local history is available. You can still pin instruments. The same saved plan is repeatable, and the generator can revisit a familiar sound.

## Recorded instruments

Try naming the instruments in your idea, in order of melody, chords and answer. “Country with harmonica, acoustic guitar and fiddle” puts the harmonica on top. “R&B with jazz guitar, FM piano and clarinet” puts the guitar on top. A fiddle uses the solo violin recordings.

- [Versilian Community Sample Library](https://github.com/sgossner/VCSL) provided Hohner harmonica, fingerpicked strumstick, TX81Z FM piano and Clavisynth, Renaissance organ, Vietnamese đàn tranh, singing glasses and ocarina.
- [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE) provided solo violin, bowed cellos, clarinet, open trumpet and French horn.
- [FreePats](https://freepats.zenvoid.org/Guitar/acoustic-guitar.html) provided the nylon-string guitar. [Shinyguitar](https://github.com/sfzinstruments/karoryfer.shinyguitar) provided the electric archtop pickup, alongside the microphone recordings already in the library.

These 341 new individual CC0 recordings bring the two bundled banks to 1,097 recordings. The app plays them offline. [Credits](../sib_studio/data/Session-credits.txt) and the source manifests inside each bank identify the recordings. No commercial song recordings were added.

## Reproducing the examples

The five presets use Auto Producer's first choice with empty history and seeds 12, 48, 22, 8 and 34 in table order. The three-take demo uses seed 23. The individual previews are stereo 24-bit WAV files at 44.1 kHz.
