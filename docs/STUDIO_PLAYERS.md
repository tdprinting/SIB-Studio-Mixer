# Studio players: credits and build notes

The five instruments in `studio-players.zip` are adapted from the following
recordings. Keep these credits, source links and licenses with redistributed
samples, including the separate phone packs.

## Greg Sullivan's E-Pianos — CC BY 3.0

Recordings by **[Greg Sullivan](http://www.sullivang.net/)**, converted and
mapped to SFZ by **kinwie**:

- Yamaha CP80 Electric Grand Piano v1.3 (29 September 2004), `cp80`
- Hohner Pianet T (type 2) v1.3 (24 September 2004), `pianet`
- Wurlitzer EP200 Electric Piano v1.1 (16 May 1999), `wurli`

Source: [sfzinstruments/GregSullivan.E-Pianos, revision 8c3e581acda3594b553948ff0222d4f84a698376](https://github.com/sfzinstruments/GregSullivan.E-Pianos/tree/8c3e581acda3594b553948ff0222d4f84a698376).
The source and these adapted piano samples are licensed under
[Creative Commons Attribution 3.0 Unported](https://creativecommons.org/licenses/by/3.0/).
The bank includes `CC-BY-3.0.txt` and the original `electric/README.md`.
No endorsement by the contributors or instrument manufacturers is implied.

SIB converted the samples as described below, retaining each instrument's
velocity boundaries. The player selects the closest sampled pitch within
the chosen dynamic, replacing the SFZ key ranges. CP80 tuning was measured
per strike to reduce the piano's stretch against equal-tempered tracks.
Pianet and Wurlitzer use the supplied SFZ tuning corrections. SIB uses its
own level, velocity and release envelopes. The Pianet includes 16 recorded
key returns with the source's individual attenuation, no pitch tracking,
a peak limit and 6 dB of decay per second the key was held.

## Mandolin — CC0

`mando` uses the [ferrosintesis-samples-mandolin 0.2.1](https://crates.io/crates/ferrosintesis-samples-mandolin/0.2.1)
recordings by the [ferrosintesis repository owner](https://github.com/0x4D44/ferrosintesis),
recorded 24 July 2026 and dedicated under
[CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/).
SIB used the 40 packaged plucks and corrected each take from its measured
root in `mandolin/PROVENANCE.md`. Four alternating picks cycle in their
original order at each of ten positions from G3 through E6. The source is
one dynamic; velocity controls playback gain. Plucks keep their recorded
decay of up to about 0.9 seconds.

## Drawbar organ — CC0

`drawbar` uses **Roberto**'s [Drawbar organ emulation](https://freepats.zenvoid.org/Organ/electric-organ.html#DrawbarOrganEmulation)
for **FreePats**, version 12 July 2019, recorded from the
[setBfree](http://setbfree.org/) software synthesizer and dedicated under
[CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/).
SIB retained all 16 SFZ key centers, adjusted tuning using the drawbar
harmonics and prepared each recording for sustained playback. Long notes
can extend a matched section of the same take. The original notice is in
`drawbar/readme.txt`. The bank includes the CC0 text in `CC0.txt`.

## Conversion and verification

SIB removed subsonic rumble and excess lead-in, resampled to 24 kHz mono,
and added short fades at the sample boundaries. Strikes are calibrated
against the existing session bank's 0.19 RMS target over the first 450 ms,
with a peak ceiling of 0.89. Piano samples retain up to 5.2 seconds of
decay and organ samples up to 6 seconds. Audio is stored as lossless
16-bit FLAC. `sources.json` links every zone to the original file, start
frame, pitch adjustment and input archive digest.

For an offline rebuild, save the three archives at the URLs pinned in
`tools/build_studio_players.py` as `mandolin.crate`, `organ.tar.xz` and
`electric.zip` under `build/qa129/`, or pass `--inputs DIRECTORY`.
Run `python tools/build_studio_players.py` with NumPy, SciPy and SoundFile.
The builder checks all three SHA-256 digests before decoding. Pass `--check`
to re-encode and compare each member to the installed bank without writing
another archive. Byte comparison requires matching library versions.
