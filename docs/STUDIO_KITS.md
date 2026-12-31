# Studio drum kits

Two sample banks add 29 playable pads to SIB. Each pad has two dynamics and
three alternating takes per dynamic. Velocity selects timbre as well as playback
level. SIB arranges the rhythms from recorded single strikes.

| Kit | Main sound | Auxiliary percussion | How it sits in a beat |
| --- | --- | --- | --- |
| Flash (pop) | Pitched-up 22-inch kick, top and wire mics on the snare, tight and open hats | Hand layers, side stick, muted tambourine with wood attack | Clear backbeat over a bass guitar or keys |
| Dust cut (rap) | Lower-pitched kick, second snare with darker wires, looser hats and mild saturation | Dry palm doubles, dark rim, cajón | Room for a spoken or sung part in the upper mids |
| Night wire (trap) | Short electronic body with a live beater edge, snare and palm, tight metallic ticks | Offset hands, castanet and electronic clave, darbuka | A higher, shorter kick leaves sub sustain to the 808 |
| Brush room (country) | Soft beater, brushed snare with a short flutter, closed and quarter-open brushed hats | Session stick, rim and tambourine | A short kick leaves the lower notes to the upright bass |
| Cross stick (rap and R&B) | Trimmed kick, side stick over a muted shell, closed and half-open hats | Session clap, rim and clave | A tight backbeat leaves room for a vocal and a sustained 808 |

Choose a kit in Sounds, or name it in the beat prompt. Try “slow country
ballad with Brush room drums” or “late trap with Cross stick drums and low
piano chords”. Auto can pick Brush room on brushed and porch arrangements.
Cross stick is in rotation for R&B, boom bap, West Coast, and some late or
swung trap pockets. A saved beat keeps its kit through edits and reloading.

The first three kits have seven dedicated pads each. The two room kits have
four each, with percussion from the session library. Toms and crash also use
the session bank. On mobile each new kit downloads independently.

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

[Room kit credits](../sib_studio/data/Room-Kits-credits.txt) list the recordings
from [Karoryfer Swirly Drums](https://github.com/sfzinstruments/karoryfer.swirly-drums)
and [Virtuosity Drums](https://github.com/sfzinstruments/virtuosity_drums).
The 81 source microphone recordings are published under
[CC0](https://creativecommons.org/publicdomain/zero/1.0/). The bank contains
48 processed FLACs, both notices and a source map for every strike.

## Rebuild

Run `python -X utf8 tools/build_studio_kits.py` from the repository root
for Flash, Dust cut and Night wire. Add `--room` to build Brush room and
Cross stick from [the room manifest](../tools/room-kit-sources.json).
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
