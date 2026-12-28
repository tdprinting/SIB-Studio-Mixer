# Recorded instruments in SIB Studio Mixer 1.13

The three new instruments add 96 recordings to the offline bank. Choose one in **Recorded instruments** for melody, chords or counter. The choices stay with the saved beat.

| Instrument | Try it on | Recorded range | Sound ID | MIDI program, zero-based |
| --- | --- | --- | --- | --- |
| Six-string banjo | Short country answers, repeated picking or a sparse country-rap hook | D♯2–B4, 27 roots, 51 takes | `live:banjo` | 105 |
| Steel-string acoustic | Country rhythm chords or a single picked line against a sub bass | E2–B5, 15 roots | `live:steelgtr` | 25 |
| Stage 73 electric piano | Low-velocity seventh chords under rap vocals, accented notes in a hook | F1–C7, 15 roots, two dynamics | `live:stage73` | 4 |

Play the banjo around G3–B3 for several pick attacks at each pitch. Its six strings give it guitar tuning. The steel-string is an acoustic dreadnought with one recorded attack per root. The electric piano uses the softer recording through MIDI velocity 95 and a brighter strike at 96 and above. Existing TX81Z FM piano parts retain their sound.

Ranges use C4 for middle C. Between recorded notes and beyond the endpoints, SIB transposes the nearest recording. Extreme notes can sound less natural. Tails are finite, up to 4.6 seconds at original pitch. MIDI exports select the nearest General MIDI timbre. Audio exports carry the recordings.

## Sources and permissions

- **Six-string banjo** uses [Ganjo by itsclipping](https://github.com/sfzinstruments/ganjo/tree/ccff5cd5cd3b513873a48994c07724d9d3c39e1c), an SX six-string banjo, released under [CC0](https://creativecommons.org/publicdomain/zero/1.0/).
- **Steel-string acoustic** uses Jeff Learman's 2017 Martin HD-28 Vintage Series recordings. The [program 026 mapping in Discord SFZ GM](https://github.com/sfzinstruments/Discord-SFZ-GM-Bank/blob/7a9c478fe331f94f246d33332f0adedb25bbbe27/Discord%20GM/Melodic/026-Acoustic%20Guitar%20%28steel%29.sfz) identifies these recordings as CC0.
- **Stage 73 electric piano** is based on [jRhodes3d by Jeffrey Learman](https://github.com/sfzinstruments/jlearman.jRhodes3d/tree/4508215a0ec6613a2af19d6f4dc7b329e0e7bba0), recorded from a 1977 Rhodes Mark I Stage 73. The [author's license](https://github.com/sfzinstruments/jlearman.jRhodes3d/blob/4508215a0ec6613a2af19d6f4dc7b329e0e7bba0/LICENSE) specifies [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) for distributing the samples and CC0 for musicians making music. SIB selected mono layers 4 and 2, trimmed, filtered, tuned, leveled, faded and re-encoded the recordings.

The app ships [recording credits](../sib_studio/data/Session-credits.txt). Inside `sib_studio/data/session-v1.zip`, `sources.json` gives original filenames and pinned revisions. The archive includes `CC0.txt` and `jRhodes3d-LICENSE.txt`.

## Rebuild and verify

From the project root, with the project dependencies installed and an existing base bank, run

```powershell
$env:OPENBLAS_NUM_THREADS = "1"
.venv/Scripts/python.exe tools/import_instruments_113.py
.venv/Scripts/python.exe -m pytest -q tests/test_extra_instruments.py tests/test_session_bank.py::test_bank_contents_and_credits
```

If starting from scratch, run `tools/build_session_bank.py` before the import. That original builder produces the pre-1.13 bank. The separate player bank stays unchanged.

The [importer](../tools/import_instruments_113.py) verifies the source recordings against pinned SHA-256 digests, with a local cache under `build/samples/extras`. It fits the first five harmonics to the intended pitch while preserving natural movement within each note. It writes 44.1 kHz, 16-bit FLAC and replaces the archive only after all three imports succeed. Repeating the import replaces only these three instrument groups and their metadata. All 956 original recordings retain their encoded bytes.
