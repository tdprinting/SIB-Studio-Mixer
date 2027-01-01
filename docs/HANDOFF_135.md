# SIB Studio Mixer 1.35.0

## Listen for a conversation between the parts

Start a new **Balanced** beat with the default recorded instruments and **Studio Finisher** set to **Auto**. Leave singing and ambience off. Turn off **Auto Producer** (**3 takes** on iPhone) to hear one arrangement, or turn it on to hear its three choices. The same Python generator runs on [iPhone](https://tdprinting.github.io/SIB-Studio-Mixer/) and Windows. A full song on the phone goes through **Share → Render full mix**.

These examples use the numbered seeds in the [preset audit](../tools/audit_band_phrasing.py). Each number identifies a particular performance. Other takes can make different choices.

- **Night orbit, 570445.** Listen to the clean guitar over Am–G–F–Em. In bars 1 and 3, the kick and 808 catch the second guitar attack. The bass finishes the four bars on E1 instead of jumping from F1 to E2. On the opening A, the nylon guitar gives the ear a C, the note that makes it minor.
- **Slow sway, 570139.** Gm9–C9–Fmaj9–Dm9 lets the band settle into F major. A light rim on beat two leads to a wider clap on four. An existing kick and bass note move a sixteenth earlier to meet the guitar.
- **Late Night Lo-Fi, 570090.** In bar 4, the piano used to lean on D♭ over a C bass. It now plays C then B♭. The chart drops two automatic flat ninths and keeps two other ninths. Check the notes as well as the labels. A player can leave a chord member out.
- **Daybreak, 570075.** Follow the high note at the end of the first figure. The lead picks that note directly and saves a whole-step bend for the next bar. **Neon two-step, 570103** holds A under the opening bend. These steel-style parts use electric guitar recordings. The second string has an independent MIDI channel so it can stay put under a moving pitch.
- **Slow Flood, 780317 with Auto Producer on.** Compare the Hook take across versions. Both stay in G minor at 132 BPM. The new choice starts on B♭, moves to A and returns to B♭ over Gm(add9). The 808 reinforces the A’s timing while holding G. The underlying take can change because the producer listens for shared gestures when ranking candidates.

**Hear before** in Studio Finisher compares two mixes of one arrangement. To compare two versions of the generator, use the same preset and starting seed, then match the playback levels. Save both beat files to keep each performance. The automatic mix follows the writing, playing and arrangement passes described in [the Studio Finisher guide](HANDOFF_134.md).

## Why these changes

**Keep a rhythm people can remember.** [Berklee’s hook writing examples](https://online.berklee.edu/takenote/how-to-write-songs-with-killer-hooks/) and [research on rhythm contour and memory](https://pubmed.ncbi.nlm.nih.gov/36991289/) informed the decision to keep the shape of the opening. A short lead-in can use an existing weak note to step into the next chord. If a verse drops that destination, the arranger checks the actual next note. A second player chooses a reply with both sides of the gap in mind. [Passing and neighboring tones](https://musictheory.pugetsound.edu/mt21c/NonChordTonesIntroduction.html) provide motion without having to add attacks.

**Listen to the chord under each note.** A diatonic ninth can sit just a semitone above a root in another octave. The automatic writer can use a simpler chord in that spot. A keyboard or guitar can also release just the conflicting tone or wait for a gap. Passing dissonance, suspended notes and explicit chord colors remain available. This is a voicing choice in the spirit of [Berklee’s piano voicing lesson](https://online.berklee.edu/takenote/basic-piano-voicing-techniques/). The bass checks the last played note, slide destination and approach to the next bar across four-bar phrases. A specifically requested deep 808 with an automatic key can choose a nearby key to stay in its low octave. A supplied key takes priority.

**Give the rhythm section distinct jobs.** [Open Music Theory’s drum layers](https://viva.pressbooks.pub/openmusictheory/chapter/drumbeats/), [a study of 248 drum patterns](https://pmc.ncbi.nlm.nih.gov/articles/PMC6025871/) and [listening experiments with swing and funk timing](https://www.frontiersin.org/journals/psychology/articles/10.3389/fpsyg.2016.01487/full) informed the design. Groove depends on the pattern, style and listener. The new writer keeps the backbeat, lets one nearby secondary kick follow a repeated offbeat, and moves its bass note with it. Hats can answer or briefly open before an existing closing hit. The drummer protects rolls, steady quarter notes and written fills. An acoustic country shuffle can keep the kick with the alternating bass while a guitar or brush supplies the upbeat. A preference for shared offbeat kicks would work against that feel.

**Shape the touch.** [Guitar excitation and plucking position](https://acoustics.org/pressroom/httpdocs/160th/carral.html) informed the blend of a recorded bridge attack with a softer pickup. Picked electric leads can damp a repeated note early or let a playable string crossing ring briefly. Hammer-ons, slides and long rests retain their own timing. [Pedal steel technique](https://www.premierguitar.com/lessons/country/pedal-steel-guitar-bends-lesson) informed the held string. Piano attacks respond to velocity and a nearby next key can shorten the release. The sampler also checks the mono balance of individual piano recordings and trims excess silence ahead of soft double bass notes.

New performances record these choices in the beat plan. Existing projects retain their earlier performance settings. Imported phrases, edited tracks, written charts and specialized arrangements have their own protections. A new automatic take can sound different from a saved beat with the same seed. No microphone, external audio service or uploaded recording is required.

## What changed in the preset audit

We compared version 1.34.1 at `16cd047` with 1.35 using the same 92 presets and eight seeds per preset. All 736 single takes were complete arrangements, totaling 46,577 bars in each version. The audit counts events in the score and in the performed parts. It identifies passages worth listening to. It cannot measure artistic quality.

| Listening cue | 1.34.1 | 1.35 |
| --- | ---: | ---: |
| Ten or eleven semitones between successive bass notes, including slide endpoints | 1,413 / 73,161 | 449 / 73,161 |
| Large bass register changes when adjacent chord roots are a step apart | 1,497 / 9,287 | 748 / 9,287 |
| Quick switches between the lead and reply spanning at least ten semitones | 507 / 2,561 | 127 / 2,408 |
| Held semitone or compound semitone over a chord voice | 183 / 102,842 | 80 / 100,854 |
| Held semitone or compound semitone over a bass voice | 125 / 40,465 | 35 / 40,387 |
| Repeating offbeat hook openings with a matching kick | 352 / 665 | 423 / 665 |
| Opening bars with a backbeat | 2,944 / 2,944 | 2,944 / 2,944 |
| Lead attacks in those four-bar openings | 6,304 | 6,305 |

The held-interval counts require 180 ms of overlap and a velocity of at least 40 on both notes. They include passing dissonance. All 35 remaining flagged bass overlaps in 1.35 were followed by a nearby step away. The offbeat test looks for a recurring substantial attack two bars apart and a kick within 0.22 sixteenths. The first and final four-bar hook openings shared about 94% of lead attack positions and 98% of backbeat positions in both versions, measured by twice the intersection divided by total occupied sixteenths. Note lengths, accents and endings can still change.

Separately, Auto Producer selected three takes per preset from another 92 starting seeds. These 276 results per version can differ in form, instrumentation and key. Wide lead-to-reply jumps fell from 137 of 715 handoffs to 44 of 642. The kick shared a repeating offbeat in 172 of 254 qualifying openings, up from 144 of 252. This is a check on the selector as well as the writing.

## Reproduce the checks

Use a checkout with the recorded instruments available. For a baseline, run the same versions of the two audit scripts in a separate 1.34.1 checkout. The installed bank, preset order and options matter.

```text
python -m pytest -q tests
python tools/audit_band_phrasing.py --seeds 8
python tools/audit_band_phrasing.py --auto --start 780317
python tools/audit_melodic_phrases.py --presets --seeds 8 --start 84020
python tools/build_mobile.py
python -m http.server 8768 --bind 127.0.0.1 --directory build/phone/site
```

Run the browser checks with Playwright Core and a native Python verifier. Repeat each with `--webkit`. Use `--phrasing` in place of `--all` to check the twelve listening examples and two additional 24-bit masters.

```text
node tools/test_mobile_parity.cjs http://127.0.0.1:8768/ --all
node tools/test_mobile_finisher.cjs http://127.0.0.1:8768/
```

Compare the saved notes, MIDI and rendered waveforms. A browser engine on a PC cannot confirm iPhone speaker playback, the iOS share sheet or memory pressure on a particular phone. Listen on the intended device before committing to a mix.
