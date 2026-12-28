# Beat Maker 1.5

For longer arrangements using these sounds, see [Writing full songs in 1.6](SONGWRITING.md).

[Hear Amber before and after](audio/Studio%201.5/Amber%20-%20Before%20and%20After.wav). The first two bars are from [1.4](audio/Studio%201.4/Amber.wav). After a short pause, the same notes and groove play on recorded drums, double bass and pianos. Both excerpts measure about −16 LUFS. Listen for the snare, the attack of the bass and the way the piano decays.

## Make a beat

1. Open **Write → Beat Maker**. Try **90s boom bap with piano and double bass in D minor 92 BPM**. For brighter percussion, try **Afrobeats with guitar and marimba in A major 108 BPM**.
2. Choose a sound mode. **Studio band** is the default. It pairs recordings with a sliding 808 in trap and drill and can use a synth when the style or prompt calls for one. **All sampled** chooses recordings for all five parts, including a bass player. **Classic** uses the previous sound selection.
3. Leave **Kit by genre** on for the style’s kit. You can also choose a specific kit here. For example, pair an R&B melody with **Lo-fi · Brushes**. A kit you select takes priority over automatic selection. When using a reference beat, automatic selection can use its extracted drums.
4. Press **Generate beat**. With **Auto Producer** on, compare the three takes. Pick one and open **Edit chords and mix** to audition individual sounds or mute a part. Try dropping the counter melody while recording your verse.
5. Use **Save .sibbeat** to keep the editable take. **Use beat** adds the mastered stereo mix. **Add to song → As stems** lets you move or mix five tracks separately. See the [recording and vocal guide](PRODUCTION_NOTES.md#make-a-beat-and-record) to add your voice.

[See the controls](screenshots/Studio-1.5-Compose.png) · [See an active take](screenshots/Studio-1.5-Beat.png)

### Change the instruments on a beat you like

Use **Beat Maker → Open** on a `.sibbeat.json` file, then **Sounds → All sampled**. The notes, groove, section edits and faders stay in place. This replaces the instrument choices across the take, keeping reference drums if used. A sampled bass plays the notes without the 808 pitch slides. You can make individual choices again in **Edit chords and mix**.

**Sounds → Restore original sounds** goes back to the instruments from before the first swap on this take. That history lasts only in the open take. Save a separate copy to keep both versions. Rendered WAV files and clips already on the timeline have fixed audio.

## Listen and edit

Open a plan from the right column to experiment. The full renders here are 24-bit, 44.1 kHz stereo. Amber lasts eight bars and the other examples last four.

| Listen | Style | Key and BPM | Listen for | Plan |
| --- | --- | --- | --- | --- |
| [Amber](audio/Studio%201.5/Amber%20-%20Live.wav) | Boom bap | D minor · 92 | Upright piano against grand, plucked bass | [Open](audio/Studio%201.5/Amber%20-%20Live.sibbeat.json) |
| [Brownstone](audio/Studio%201.5/Brownstone.wav) | Boom bap | D minor · 92 | Grand over clean guitar and double bass | [Open](audio/Studio%201.5/Brownstone.sibbeat.json) |
| [Honey](audio/Studio%201.5/Honey.wav) | R&B | E♭ major · 78 | Clean guitar with fingered electric bass | [Open](audio/Studio%201.5/Honey.sibbeat.json) |
| [Courtyard](audio/Studio%201.5/Courtyard.wav) | Afrobeats | A major · 108 | Archtop, marimba and hand percussion | [Open](audio/Studio%201.5/Courtyard.sibbeat.json) |
| [Porch](audio/Studio%201.5/Porch.wav) | Lo-fi | E minor · 83 | Brushes, vibraphone and soft double bass | [Open](audio/Studio%201.5/Porch.sibbeat.json) |
| [Footwork](audio/Studio%201.5/Footwork.wav) | Drill | G minor · 142 | Piano and strings over a sliding 808 | [Open](audio/Studio%201.5/Footwork.sibbeat.json) |
| [Midnight](audio/Studio%201.5/Midnight.wav) | Trap | F♯ minor · 142 | Vibraphone and flute with 808 | [Open](audio/Studio%201.5/Midnight.sibbeat.json) |

## Compare the kits

The [45-second kit reel](audio/Studio%201.5/Kit%20comparison.wav) repeats one bar at 96 BPM. Each kit has the same hits, velocities, mix settings and playback loudness. A new kit starts every three seconds. Generated beats also change the patterns and groove with the style.

| Time | Kit | What changes |
| --- | --- | --- |
| 0:00 | Trap · Knock | Low kick, bright snare, tight hats |
| 0:03 | Piano trap · Velvet | Deep kick, shorter snare, tip of the stick on hats |
| 0:06 | Rage · Drive | Rougher kick, sharp snare and cowbell |
| 0:09 | Drill · Cut | Low, short kick and higher hats |
| 0:12 | Detroit · Skates | Higher kick and snare with clave |
| 0:15 | Pluggnb · Silk | Felt kick, edge hits and tambourine |
| 0:18 | Boom bap · Dust | Deeper snare and looser hats |
| 0:21 | Lo-fi · Brushes | Brushed snare and softer cymbals |
| 0:24 | R&B · After hours | Short snare over a rounded kick |
| 0:27 | West Coast · Cruise | Loose hats, rim and cowbell |
| 0:30 | Phonk · Rust | Lowered snare and cymbals |
| 0:33 | Afrobeats · Highlife | Marching kick, clave and conga |
| 0:36 | Latin · Dembow | Bright snare and bongo |
| 0:39 | Jersey · Steps | Tight hats and the shortest decays |
| 0:42 | Pop · Daylight | Natural tuning and the longest tails |

## Research and sound sources

**Drums.** The 15 kits are combinations of four drum libraries and additional hand percussion. [Virtuosity Drums](https://versilian-studios.com/virtuosity-drums/) supplies articulations from a jazz kit. [Big Rusty Drums](https://shop.karoryfer.com/pages/free-big-rusty-drums), [Swirly Drums](https://shop.karoryfer.com/pages/free-swirly-drums) and [Unruly Drums](https://github.com/sfzinstruments/karoryfer.unruly-drums) add distinctive kicks, brushwork and snares. Each preset selects the individual drums, their tuning and how long they ring.

**Performance.** [Sound On Sound on programming drums](https://www.soundonsound.com/techniques/programming-realistic-drum-parts) and [Native Instruments on boom bap](https://www.native-instruments.com/blogs/blog/what-is-boom-bap) informed the use of accents, swing and space between hits. A closed hat cuts off an open one. A shaker can keep playing. Recorded kits use a reversed cymbal swell at section changes.

**Pitched instruments.** [Ableton’s sampler reference](https://www.ableton.com/en/live-manual/12/live-instrument-reference/) describes how samples can be mapped to pitch and velocity. SIB chooses the nearest recorded note, selects a softer or harder performance where available and cycles alternate takes for repeated hits. The generator can stagger picked notes in a chord. The performance is sequenced, so long holds and very high or low notes can still reveal the limits of the recordings.

The 13 instrument choices draw on [VCSL](https://versilian-studios.com/vcsl/), [VSCO 2 Community Edition](https://versilian-studios.com/vsco-community/), [Shinyguitar](https://shop.karoryfer.com/pages/free-shinyguitar), [Emilyguitar](https://github.com/sfzinstruments/karoryfer.emilyguitar), [Pastabass](https://github.com/sfzinstruments/karoryfer.pastabass), [Rubner double bass](https://github.com/sfzinstruments/dsmolken.double-bass) and [Sneakybass](https://shop.karoryfer.com/pages/free-sneakybass). Try the two pianos, acoustic and clean electric guitars, vibraphone, harp, marimba, violin section, sax, flute and three bass choices.

## Offline library

Version 1.10 reads 956 FLAC recordings from `sib_studio/data/session-v1.zip` and 141 from `session-players.zip`. Both banks work offline and include CC0 terms, an instrument index and a source manifest. See [new instruments and examples](TAKES.md), [recording credits](../sib_studio/data/Session-credits.txt) and the [CC0 dedication](https://creativecommons.org/publicdomain/zero/1.0/). Use only reference audio you have permission to sample.

For developers, the [recording list](../tools/recordings.json) pins the source revisions and individual files. Run `python tools/build_session_bank.py` in the project environment at the project root to rebuild the bank. This developer step downloads uncached source files to `build/samples` and regenerates the ZIP.
