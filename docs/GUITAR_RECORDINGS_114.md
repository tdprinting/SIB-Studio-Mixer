# Hollowbody twang in SIB Studio Mixer 1.14

Choose **Hollowbody twang** from **Recorded instruments** for a clean electric guitar part. Try a repeated note in a country lead, a clipped offbeat chord, or a quiet response between rap lines. For a quick comparison with the steel-string acoustic, keep the same notes and change the instrument.

## Playing the part

Hold E4 (MIDI 64) for a quarter note at 100 BPM. Start at velocity 68, then try 82 and 98. The pick attack changes with each dynamic. Repeat the last note several times at the same velocity to hear the different performances.

For notes without guitar gestures, SIB uses the following rules. Short notes take precedence.

| Notes | Recording | Takes per sampled pitch | Clips |
| --- | --- | --- | --- |
| Under 160 ms | Staccato | 4 | 64 |
| Velocity 1–75 | Soft pick | 2 | 32 |
| Velocity 76–87 | Medium pick | 4 through E5, then 2 | 58 |
| Velocity 88–127 | Strong pick | 4 through E5, then 2 | 58 |

The bank also includes 32 hammer-ons and 32 string releases, with two takes of each per sampled pitch. The guitar player uses recorded hammer-ons for rising legato notes, staccatos for muted strokes and soft picks for quieter touches. Release noises follow the pitch of the preceding string.

The 276 clips cover 16 pitches at minor-third intervals from E2 through C♯6 (MIDI 40–85). In this range the sampler shifts a recording by at most one semitone before bends or slides. Repeated strikes cycle through takes for that pitch and dynamic. The sequence starts over on each render.

This is a mono electric guitar recording. Long notes use the original decay with a fade, up to 4.2 seconds at the recorded pitch. The sampler transposes beyond the recorded range. Repetitions can eventually reveal the cycle. The source does not identify upstrokes or downstrokes.

Saved beats use `live:twang`. MIDI exports request General MIDI clean electric guitar (program 27, zero-based). Export audio to preserve the recorded tone. If the installed bank predates 1.14, SIB falls back to its earlier clean guitar. Existing guitar IDs and recordings are unchanged.

## Source and preparation

Brian Wood recorded the Gretsch Anniversary in [Black And Green Guitars](https://github.com/sfzinstruments/karoryfer.black-and-green-guitars/blob/b3b3249d37dc977a1a297bd2dc053e6d9b6b805c/readme.txt) for Karoryfer Samples. The [source license](https://github.com/sfzinstruments/karoryfer.black-and-green-guitars/blob/b3b3249d37dc977a1a297bd2dc053e6d9b6b805c/LICENSE) is CC0 1.0 Universal. See the [packaged credits](../sib_studio/data/Session-credits.txt) and `sources.json` inside `session-v1.zip` for the exact paths and revision.

SIB trims the pre-attack silence, filters low-frequency rumble, levels the initial strokes and fades the tails. The importer estimates tuning from five harmonics, measuring staccatos early before the strings stop ringing. It leaves string releases at their natural pitch. The bank stores 44.1 kHz, 16-bit FLAC files for offline use.

## Rebuild and verify

Start with a 1.13 or newer base bank. For a clean rebuild follow the [1.13 import instructions](INSTRUMENTS_113.md) first. Run these commands from the project root.

```powershell
$env:OPENBLAS_NUM_THREADS = "1"
.venv/Scripts/python.exe tools/import_guitar_114.py
.venv/Scripts/python.exe -m pytest -q tests/test_recordings_114.py tests/test_extra_instruments.py tests/test_session_bank.py::test_bank_contents_and_credits
```

The [importer](../tools/import_guitar_114.py) fetches the pinned WAV files into `build/samples/extras` and verifies their aggregate SHA-256 before decoding. It replaces only its five sample groups and the bank metadata. It writes a temporary archive and replaces the base bank after processing succeeds. The separate player bank remains unchanged.
