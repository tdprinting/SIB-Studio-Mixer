# Picked bass, handpan and tubular bells

The recordings in `accent-players.zip` come from three FreePats releases,
all dedicated under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/).

* [Bass Guitar YR](https://freepats.zenvoid.org/ElectricGuitar/clean-electric-bass.html)
  was recorded by Andrea Biasior on a Yamaha RBX bass. Use the
  [picked variation](https://github.com/freepats/electric-bass-YR/releases/download/2019-09-30/PickedBassYR-SFZ+FLAC-20190930.7z)
  as `picked.7z`.
* [Hang in D minor](https://freepats.zenvoid.org/ChromaticPercussion/hang.html)
  was played by Mar, recorded by Gonzalo and Roberto at Medialab-Prado,
  and edited by Roberto. Use the [2022 release](https://github.com/freepats/hang-D-minor/releases/download/2022-03-30/Hang-D-minor-SFZ+FLAC-20220330.7z)
  as `hang.7z`.
* [Tubular bells](https://freepats.zenvoid.org/ChromaticPercussion/tubular-bells.html)
  use Versilian Studios' VCSL recordings prepared by Roberto. Use the
  [full 2024 release](https://github.com/freepats/tubular-bells1/releases/download/2024-11-30/TubularBells-SFZ+FLAC-20241130.7z)
  as `tubular-bells.7z`.

Extract each archive preserving paths in the same directory as the archives.
Run `python tools/build_accent_players.py DIRECTORY` at the repository root.
SIB selects up to three alternates per note, trims lead-ins and tails,
filters rumble, corrects tuning on bass and handpan, adjusts level and
encodes 24 kHz mono FLAC. The native centres, take order and measured
pitch offsets are stored with the bank. Playback uses the nearest recorded
note, with a release and velocity response for each instrument.
