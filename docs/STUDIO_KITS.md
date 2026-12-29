# Studio drum kits

This bank adds 21 playable pads to SIB. Each pad has two dynamics and three
alternating takes per dynamic. Velocity selects timbre as well as playback
level. The source recordings are single strikes; all rhythms are arranged by SIB.

| Kit | Main sound | Auxiliary percussion | How it sits in a beat |
| --- | --- | --- | --- |
| Flash (pop) | Pitched-up 22-inch kick, top and wire mics on the snare, tight and open hats | Hand layers, side stick, muted tambourine with wood attack | Clear backbeat over a bass guitar or keys |
| Dust cut (rap) | Lower-pitched kick, second snare with darker wires, looser hats and mild saturation | Dry palm doubles, dark rim, cajón | Room for a spoken or sung part in the upper mids |
| Night wire (trap) | Short electronic body with a live beater edge, snare and palm, tight metallic ticks | Offset hands, castanet and electronic clave, darbuka | A higher, shorter kick leaves sub sustain to the 808 |

Drums outside the seven core pads, including toms and crash, use the existing session bank.

## Sources and attribution

See [the kit credits](../sib_studio/data/Studio-Kits-credits.txt) and the
notices inside `studio-kits.zip`. The [Wilkinson Audio Naked Drums SFZ
edition](https://sfzinstruments.github.io/drums/naked_drums/) is licensed
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The
[FreePats percussion](https://github.com/freepats/world-percussion) and
[electronic drum](https://github.com/freepats/synthesizer-percussion)
sources use [CC0](https://creativecommons.org/publicdomain/zero/1.0/).
Keep attribution with adapted samples. The archive maps every FLAC to its
input one-shots in `sources.json`.

## Rebuild

Run `python -X utf8 tools/build_studio_kits.py` from the repository root.
The script uses NumPy, SciPy and SoundFile. Pass `--cache` to place the
originals on another volume and `--dest` to build a separate test bank.
Each original is pinned to a revision and SHA-256. Only the needed individual
files are downloaded. The renderer aligns onsets, separates microphones by
frequency, adjusts pitch and decay and checks power during the first 80 ms.
Controls in the app still apply tuning, velocity, damping and room color.

To credit these drums in a release, a concise starting point is

> Includes adapted Naked Drums samples by Wilkinson Audio, SFZ/FLAC edition
> by kinwie (https://sfzinstruments.github.io/drums/naked_drums/), licensed
> under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). Sample
> selection, tuning, layering and processing by SIB Studio Mixer.
