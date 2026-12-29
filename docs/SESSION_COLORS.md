# C5 grand and bridge electric guitar

`session-colors.zip` contains adapted individual piano and guitar notes.
Keep these credits and license links with the bank and its mobile packs.

## C5 grand

Alexander Holm recorded **Salamander Grand Piano v3** on a Yamaha C5 with
two AKG C414 microphones. Kinwie remapped the library to SFZ v2 and FLAC.
SIB uses the [pinned SFZ Instruments edition](https://github.com/sfzinstruments/SalamanderGrandPiano/tree/3382bf9496bba2486f5ab0de55a264d1dfc38404).
The source and adapted piano recordings are under
[Creative Commons Attribution 3.0 Unported](https://creativecommons.org/licenses/by/3.0/).
The bank includes the original `piano/README.md` and `piano/LICENSE`.

`c5grand` has 24 keys from F♯1 to D♯7 in minor thirds. At each key SIB
keeps strikes 3, 9 and 14 from the 16 original dynamics. The player uses
MIDI velocities 1–63, 64–93 and 94–127 for these layers. Sustain lasts
up to 5.2 seconds, including a 230 ms tail fade. Release noise and pedal
resonance recordings are omitted.

## Bridge electric guitar

[FreePats](https://freepats.zenvoid.org/ElectricGuitar/clean-electric-guitar.html)
recorded **Electric Guitar FSBS (clean)** on a Fender guitar through an
instrument input and processed the direct recordings through an amplifier
and effects rack. The [7 August 2026 clean bridge edition](https://github.com/freepats/electric-guitar-FSBS-clean/tree/192cf0d9bf2c4ba6ead8e3524ba3f78818e4fe91)
uses the [Creative Commons CC0 1.0 public domain dedication](https://creativecommons.org/publicdomain/zero/1.0/).
The bank includes the original `guitar/README.txt` and `guitar/LICENSE.txt`.

`bridgegtr` covers 19 recorded pitches from C2 to C♯6. The 11 sampled
pitches up to E4 have separate soft and hard attacks. The eight higher
pitches each have a single dynamic. The player cycles four takes per
dynamic in place of random playback. D5 uses the original SFZ’s softer fourth take. The recordings sustain for
up to 3.2 seconds, including a 140 ms tail fade.

## Preparation

SIB averages the stereo audio to mono for placement in the mix, removes
rumble below 18 Hz and trims silence before the hammer or pick touches the
strings. For the processed electric guitar, SIB limits the quiet lead-in
before a strong attack to about 3 ms. Tuning uses the sustained portion of each note, weighting the
fundamental more than its upper partials. SIB corrects pitch toward
equal temperament at A440 while converting to 24 kHz. Each note gets a
short onset fade and a tail fade. SIB matches the first 450 ms to 0.19
RMS with a 0.89 peak ceiling, then writes 16-bit FLAC. The player sets
the final dynamics, note durations, releases, articulation and pan.
No endorsement by contributors or manufacturers is implied.

## Rebuild

From the repository root, run `python tools/build_session_colors.py --fetch`
to fetch the selected files from the pinned commits into
`build/qa130/colors/` and prepare the bank. Omit `--fetch` for offline
builds with an existing cache. Use `--inputs DIRECTORY` for another cache.
Run `python tools/build_session_colors.py --check` to compare every member
of the bank in memory. Byte comparison needs matching NumPy, SciPy,
SoundFile and libsndfile versions.

`sources.json` maps every zone to its input, start frame and pitch
correction in cents. Each revision digest covers all selected inputs in
the builder's order. For every input, hash the UTF-8 relative filename,
a zero byte and the raw SHA-256 digest of that file into a running SHA-256.
