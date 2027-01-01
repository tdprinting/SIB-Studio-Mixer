# SIB Studio Mixer 1.34.1

## Hear the change

Start a new beat in Beat Maker with **Auto Producer** or leave it off to generate a single take. Try **Dead Air** for sparse trap, **Rearview** for a swing feel, **Low beams** for R&B and **Long way home** for country. Leave **Studio Finisher** on **Auto**.

1. Compare the same passage across takes. Listen for one recognizable idea, space for a lyric, and a reason for the second half to sound different.
2. Play the complete song. On iPhone use **Share → Render full mix**. A matched four-bar preview has its own listening level and cannot measure the shape of the full song.
3. Open **Studio Finisher**. The peak gain changes are the largest moves made on each instrument, in dB. They happen at different moments. The track faders stay where you set them.
4. **Hear before** and **Hear finished** switch the monitor. The Before comparison uses the basic mix, level matched within available peak headroom. Saving, sharing and adding the beat to a project still use the selected finish. Pick **Bypass** if you actually want the basic mix.
5. Turn off **Auto mix** to keep the mastering profile with your own instrument balance. **Chorus bloom** controls the extra section lift. For overdubs, choose the recording mix to keep the instrument rides and at least 6 dB of headroom before mastering.

When you make a new beat from a vocal take on Windows, the backing mix reads the timing map. It can lift a quiet answer during a break and protects the singer’s phrase from that lift. The backing opens with **Vocal-Ready** for instrumental export. Monitoring the singer still uses the recording mix. Only the timing and musical analysis travel with the editable beat.

The automatic path uses the generated audio. It requires no microphone, uploaded song or external analysis service. Synthesized singing and environmental effects require separate choices. The first mobile load can download the program and sample packs.

On the phone, a renamed take keeps its new title during a comparison. Saving from **Hear before** stores the finished stereo audio with its measured levels. On older previews, **Refresh mix** lets you remeasure an unmetered take. A preview with no known passage can still play. Compare a newly rendered section in that case.

## How the band plays

**Harmony.** [Berklee’s songwriting lesson](https://online.berklee.edu/takenote/harmonic-progressions-for-songwriters/) and [Open Music Theory on common pop progressions](https://viva.pressbooks.pub/openmusictheory/chapter/intro-to-pop-schemas/) informed the choice of harmonic rhythm and bass motion. The generator can keep the genre writer's original progression or choose from related four-bar families. Trap can sit on a pedal or descend, R&B can turn around a circle progression, and pop can move to a broader chorus progression. Examples in minor include Am–Am–F–F and Am–G–F–Em. An eight-bar answer can retain the opening and change the last two chords. Common tones, the return bass note and scale membership inform the choice.

**Phrasing.** [Open Music Theory on phrases](https://viva.pressbooks.pub/openmusictheory/chapter/phrase-archetypes-unique-forms/) describes how related phrases can have different endings. The new writer can move part of the opening by an eighth or a quarter, extend a held note, leave a rest or change the direction of a reply. The note search follows the chord at each onset in the instrument's playable range. A weak [passing tone](https://openmusictheory.github.io/embellishingTones.html) should lead by a step to a nearby chord tone. Country has its own pentatonic approach. A requested chart, a saved performance, a voice recording or a specifically written part has priority.

**Piano.** [Berklee’s guide to piano voicing](https://online.berklee.edu/takenote/basic-piano-voicing-techniques/) and [Piano With Jonny’s neo-soul lesson](https://pianowithjonny.com/piano-lessons/4-steps-to-play-neo-soul-chords-on-piano/) informed the use of guide tones, suspended chords and extensions. On a repeated root the player can resolve a suspension to the third or soften a ninth to a seventh. Automatic voicings check for a semitone rub with the root. An extra piano tone needs space around the lead and bass.

**Rhythm.** [Native Instruments on hip-hop drums](https://www.native-instruments.com/blogs/blog/hip-hop-drums-101) and [Attack Magazine on live hi-hats](https://www.attackmagazine.com/technique/beat-dissected/live-hi-hats/) informed the separation of timing, accents and tone. New trap and drill verses can recognize three repetitions of a two-kick call and delay the second kick by one beat on the fourth pass. The 808 follows the accent or releases a sustained root before it. This leaves the backbeat, final turnaround and number of kicks intact. The stick attack can vary independently of the written hat grid.

**Strings.** [Acoustic Guitar on alternating-thumb picking](https://acousticguitar.com/what-is-travis-picking/) and [the steel guitar beginner guide](https://www.steelguitar.com/beginners.html) informed the acoustic thumb pattern and pedal swell. On a picked ballad the thumb can outline the root and fifth before the bassist enters. The higher fingers can take an adjacent eighth to avoid the lead. String position, pick strength and the preceding stroke affect the recorded attack. The pedal-steel-style player uses clean electric guitar recordings with timed glides and volume changes. [Greg Koch’s pedal-steel technique](https://www.premierguitar.com/lessons/pedal-steel-effect) is a useful listening reference. The performance and MIDI use the same bend and expression curves.

**Playing together.** [Open Music Theory on spacing and doubling](https://pressbooks.nebraska.edu/openmusictheory/chapter/jazz-voicings/) and [Andrew Green on guitar voice leading](https://verdantsongs.com/jazzguitarcomping/jgc-voice/) informed the treatment of inner voices. If the guitar’s major seventh would ring a half step below the melody in the same register, the player can save that finger for the next free eighth. A short passing note can still rub against the accompaniment. The melody, chord membership and string remain the same. The cello can carry a pop hook in its middle register.

**Tuning.** New guitar takes measure the pitch of a 210 ms excerpt of each recording at double precision. The rest of the recording stays in its existing format. This prevents small differences between desktop and mobile correlation estimates from accumulating through a long bend or sustain. Turning the finisher off keeps the same underlying tuning.

## What happens after generation

The shared entry point is `workstation.compose`. The score stores the performance decisions and the mix version. Rendering then runs the following passes.

| Pass | What happens |
| --- | --- |
| Arrange and play | Compose the section map, select parts, perform each take and process the individual player effects. The Auto Producer search still ranks 12 drafts before rendering the selected takes. |
| Measure the instruments | `auto_mix.measure` reads short, overlapping windows of the stereo centre in ten bands from 26 Hz to 5.2 kHz. It works in small blocks. The desktop keeps these readings with the processed take so moving a fader does not repeat the analysis. |
| Balance the parts | Compare the kick range with the bass, the lead with the drums, and the chord and reply instruments with the lead. Smooth gain curves affect only competing passages. The largest permitted bass reduction is 2.65 dB. Lead changes stay between −1.8 and +1.2 dB. Chords and replies can dip by up to 2.35 and 1.9 dB. A written part keeps its levels. User faders follow this step. |
| Shape the song | Compare intro, verse, hook and outro loudness. A strong hook needs less lift. A loud opening can come down by at most 1.8 dB. Width changes concentrate on upper frequencies and transition gradually. |
| Finish and check | The chosen profile applies dynamics and tone. The EQ measurement samples up to 128 windows spread across the print and includes both channels. The final pass checks true peak against a −1.4 dBTP ceiling. Loudness targets are aims for the active material. The whole song can read quieter because of the dynamics, rests and peak limit. |

The overlap check draws on [iZotope’s discussion of masking](https://izotope.com/community/blog/unmasking-your-mix-with-neutron). The different spectral targets reflect the genre variation discussed in [Pestana and colleagues’ AES analysis](https://joshreiss.github.io/documents/2013/Pestana%20Ma%20Reiss%20-%20AES135.pdf). All numerical settings are SIB production choices. They are adjustable listening starting points.

Windows, the mobile worker and offline export use the same Python score and mixer. The recording mix and aligned stems have the pre-master moves. Only the stereo master gets the full bus processing. In an export the mixer reads one instrument at a time and retains compact measurements between instruments. A saved plan without the new version flags retains the earlier playback paths. The low-level `engine.make_plan` API accepts `mix_pass=True` for a new project. Use `workstation.compose` to follow the app defaults.

## Verification

Run with the recorded instrument bank installed, from the repository root.

```text
python -m pytest -q tests
python tools/audit_melodic_phrases.py --seeds 80
python tools/audit_melodic_phrases.py --presets --seeds 8 --start 84020
python tools/build_mobile.py
python -m http.server 8768 --bind 127.0.0.1 --directory build/phone/site
```

Run the browser checks in another terminal with Playwright Core, Chrome and the Playwright WebKit runtime available. Use the same Python environment for the native verifier. Repeat with `--webkit`.

```text
node tools/test_mobile_parity.cjs http://127.0.0.1:8768/ --all
node tools/test_mobile_finisher.cjs http://127.0.0.1:8768/
node tools/test_mobile_studio.cjs http://127.0.0.1:8768/
node tools/test_mobile_studio.cjs http://127.0.0.1:8768/ --exports
```

The phrase survey uses seeds 52950–53029, one eight-bar take per seed and style. An exact return means the lead has the same onset positions and MIDI pitches in bars 1–2 and 5–6, ignoring velocity and duration. These are diagnostics for finding songs to listen to. A literal repeat can be a good musical choice.

| Style | Exact returns in 1.33.2 | Exact returns in 1.34.0 | Distinct degree sequences in 1.34.0 |
| --- | ---: | ---: | ---: |
| Trap | 54 | 0 | 59 |
| Melodic trap | 54 | 0 | 63 |
| Drill | 57 | 0 | 59 |
| Boom bap | 34 | 0 | 62 |
| R&B | 34 | 0 | 57 |
| West Coast | 54 | 0 | 64 |
| Lo-fi | 48 | 0 | 55 |
| Pop | 47 | 0 | 65 |
| Country | 16 | 1 | 63 |

In those 720 new takes, the lead notes stayed within the checked instrument and scale bounds. There were no overlapping melody gates. Each non-chord melody note resolved by one or two semitones to a chord tone within a beat. These checks cover the source melody. They do not rate the emotional effect of a full arrangement, timbre, mobile speaker playback or the sound of a real vocal over the result.

A separate full-song survey starting at seed 84020 checked eight seeds for each of 92 presets. The source hooks contained 11,943 notes. All stayed in their tested scale and instrument range, with no overlapping gates. All 499 non-chord approaches resolved by step within a beat. The arranged melody, chord and response parts had no simultaneous pitches a semitone apart that overlapped for at least 1.5 sixteenths. This last test uses the written events, before swing, bends and sample releases. It does not examine octaves or every possible dissonance.

The browser parity check compares portable plans and MIDI exactly. It compares rendered stereo previews against Windows with a relative error limit of −58 dB to allow for rounding. The **--masters** subset, also included in **--all**, prints two 24-bit 44.1 kHz examples with a tighter −70 dB limit. Browser tests simulate file sharing. Physical iPhone listening, reopening after a Home Screen update and the native share sheet still need a device check.
