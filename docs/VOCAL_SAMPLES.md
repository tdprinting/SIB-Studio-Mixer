# Airy female vocal

## Live phrasing in Studio 1.19

[Slow Fade](STUDIO_119.md) demonstrates a separate pitch and volume curve for each
entrance. A small anticipatory dip, a brief movement past a target pitch and
delayed vibrato shape the performance. The implementation draws on
[Saitou et al. on pitch movement in singing](https://www.isca-archive.org/interspeech_2004/saitou04_interspeech.pdf).
The settings here were chosen by ear. Each entrance uses the song seed, part,
start and pitch to keep repeated renders and solo exports consistent.

Fourteen short clips from the [VocalSet](https://zenodo.org/records/1442513)
straight-tone exercises by f3, f5 and f8 supply singer-specific sounds.
The importer lists the source file, SHA-256 digest and exact time range for
each clip. Run `python tools/import_vocal_phrases.py --reuse` to extend a
previous bank. Playback uses only the local recordings.

## Call & response in Studio 1.18

[Thin Walls](STUDIO_118.md) uses separate recordings from the existing phrase bank.
The lead draws on f5. The answer uses a breathy open vowel from f3 or a rounded
vowel from f8, chosen once per song. The remaining voice and f2 provide harmonies.
The lower part has its own note lengths, pickups, dynamics and pitch movement.
Both soloists can supply audio for the vocal chops. The notes for all audible
layers are included on the Counter MIDI track. Export a stems pack to work with
the four audio layers individually.

## Attacks and releases in Studio 1.17

The [Tinted Glass comparisons](STUDIO_117.md) demonstrate **Sung syllables** and
**Vary hook endings**. Seven additional regions from f5 use the same verified
VocalSet recordings as the earlier phrase bank. The clips include a singer closing
to an m or n sound and changing vowel shape within a note. They are joined to
selected solo phrases by aligning nearby cycles and crossfading inside the note.
The pitched attacks and releases use the existing VocalSet attribution below.

To add these regions to an existing 1.15 or 1.16 bank, run
`python tools/import_vocal_phrases.py --reuse` from the repository root. Running
the command without `--reuse` rebuilds the whole phrase bank. The packaged app
already includes the recordings.

## Phrase performances in Studio 1.15

New **Vocal hook** choices use [recorded phrases](STUDIO_115.md) and place harmonies and
chops on the Counter track. The phrase player selects takes by musical role and matches
their pitch motion to the score. Velocity shapes dynamics. The table below applies to
the single-note instrument and earlier plans.

## Single-note instrument

The recorded instrument `live:voxair` uses one solo mezzo-soprano singing
wordless vowels. Select **Airy female vocal** or request role `voxair`.
For an intimate sound, start with a single melody between C4 and C5,
leave room to breathe and give each note about 0.3–1.8 seconds.

| MIDI velocity | Vowel | How it sounds |
| --- | --- | --- |
| 1–72 | u | Rounded “ooh” |
| 73–92 | o | More open “oh” |
| 93–127 | a | An accented “ah” |

Each vowel has separate sung takes at C4, C5 and F5 (MIDI 60, 72 and 77).
Playback repitches the closest take. The timbre changes most halfway
between roots and beyond the recorded range. The natural pitch movement
remains audible. Long notes end with the breath in the recording. There is
no sustain loop. The release lasts up to 180 ms and repeated notes in
expressive mode can overlap for 55 ms as the next vowel rises.

## Credit for shared tracks

Include the following credit when releasing audio containing this voice.
Mention any further changes you made to the samples.

> Vocal samples from [VocalSet](https://zenodo.org/records/1442513)
> (Julia Wilkins, Prem Seetharaman, Alison Wahl and Bryan Pardo, 2018),
> [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), edited and repitched.

The same information ships in [Session-credits.txt](../sib_studio/data/Session-credits.txt).

## Recording and import

[VocalSet 1.2](https://zenodo.org/records/1442513) contains individual
professional singers recorded at Northwestern University. The
[singer notes](https://github.com/mblackman/vocalset-vowel-voicebanks/blob/c48ab544e94e9788fec11be52b365026bb4a017c/source/vocalset/README-vocalset.txt)
identify f5 as a mezzo-soprano. The importer fetches just her three
original long straight WAVs from a
[pinned mirror](https://github.com/mblackman/vocalset-vowel-voicebanks/tree/c48ab544e94e9788fec11be52b365026bb4a017c/source/vocalset).
The [recordings' license](https://github.com/mblackman/vocalset-vowel-voicebanks/blob/c48ab544e94e9788fec11be52b365026bb4a017c/source/vocalset/LICENSE-vocalset.txt)
applies to those WAVs. No dialogue clips or code from the mirror are bundled.

Run `python tools/import_vocal_samples.py` from the repository root after
`tools/import_guitar_114.py`. It verifies the source hashes, cuts the three
tones from each WAV, filters low rumble, corrects the pitch center of each
take, matches levels, fades the boundaries and writes mono 44.1 kHz FLACs.
The bank's `sources.json` records the original file paths, hashes, edit
windows, tuning offsets in cents, revision and credit. The importer preserves
the existing instrument and drum recordings and replaces only its own groups.
Playback runs offline.
