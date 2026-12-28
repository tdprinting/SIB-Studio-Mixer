# Beat Maker 1.13 listening guide

[Play the Night orbit comparison](audio/Studio%201.13/Night%20orbit%20-%20original%20then%20revised.wav) to hear the first four bars of the hook from 1.11 and 1.13. The revision starts at 0:06.95. Both excerpts start at bar 25 of their full songs, use the same seed and 144 BPM, and are matched for loudness. The new part uses C♯ natural minor and nylon guitar. The original uses C♯ harmonic minor and acoustic archtop.

[Listen to the solo and return to verse two](audio/Studio%201.13/Night%20orbit%20-%20solo%20into%20verse%20two.wav). Tap on the clap. It stays on beat three of each bar while the kick and 808 come back together. The guitar holds the gaps between the claps. The 1.11 version changed the backbeat for four bars after the solo.

## Try the four songs

[Hear four bars of each hook](audio/Studio%201.13/Four%20hooks.wav) in the order below. Pick **Write → Beat Maker → Open…** to load the linked plan and edit that exact performance. A new **Auto Producer** run on the matching preset gives three fresh takes. Choose **Auto · from idea** for the full arrangement. The earlier [Night orbit](audio/Studio%201.11/Night%20orbit.wav) and its [plan](audio/Studio%201.11/Night%20orbit.sibbeat.json) are still available.

| Full song | Tempo and key | Listen for | Edit |
|---|---|---|---|
| [Night orbit](audio/Studio%201.13/Night%20orbit.wav) | 144 BPM · C♯ minor | The picking starts alone. Hats and clap enter at 0:06.67, the kick and 808 at 0:13.33. The electric solo starts at 0:53.33. Verse two lands at 1:00. | [Plan](audio/Studio%201.13/Night%20orbit.sibbeat.json) · [MIDI](audio/Studio%201.13/Night%20orbit.mid) |
| [After midnight](audio/Studio%201.13/After%20midnight.wav) | 136 BPM · F♯ minor | A short snare and a flute over Stage 73 seventh chords. The cello takes the bridge at 1:00. | [Plan](audio/Studio%201.13/After%20midnight.sibbeat.json) · [MIDI](audio/Studio%201.13/After%20midnight.mid) |
| [Rain check](audio/Studio%201.13/Rain%20check.wav) | 78 BPM · F major | Harp over rotating electric piano. The drums step aside for an acoustic guitar break at 1:38.46. | [Plan](audio/Studio%201.13/Rain%20check.sibbeat.json) · [MIDI](audio/Studio%201.13/Rain%20check.mid) |
| [Back roads](audio/Studio%201.13/Back%20roads.wav) | 102 BPM · G major | Six-string banjo rolls, steel-string downstrokes with lighter upstrokes and upright bass. A fiddle takes the bridge at 1:52.94. | [Plan](audio/Studio%201.13/Back%20roads.sibbeat.json) · [MIDI](audio/Studio%201.13/Back%20roads.mid) |

## Adjust a take

- In **Sounds → Guitar**, compare Fingerpick and Strum. Select As written to hear the underlying chord rhythm. Manual note edits take priority.
- In **Sounds → Instrument effect**, try **Dark ducked echo** for a lead with space between phrases. Try **Warm amp double** for width on rhythm guitar. [Effect guide](EFFECTS_113.md)
- Try “steel-string guitar”, “banjo” or “Stage 73” in the idea field. The [instrument guide](INSTRUMENTS_113.md) lists the recorded ranges, sample sources and licenses. MIDI carries note timing and pitch wheels. Use the WAV for the exact sampled sounds, processing and mix.
- Ask for a “bass break” to drop the low end for four bars. Request a “beat switch” when you want the change of feel. Saved 1.11 plans retain their original rhythm and guitar behavior.

## How the takes were checked

Auto Producer checks the opening four bars of the hook and verse together when ranking automatic full songs in trap, melodic trap, boom bap, West Coast, R&B and country. Long minor seconds in the same register, coincident unisons that hide the lead and crowded verses reduce a take's score. Matching kick and bass attacks and a clear downbeat help it. These checks use the written score. Use your ears when choosing the tone and how much space to leave for a vocal.

For a controlled test, Night orbit was generated with 96 seeds from 1000 through 1095, all at 144 BPM in C♯ minor. All 5,760 verse, hook and bridge bars retained their downbeat and half-time backbeat. There were 95 distinct combinations of opening guitar, kick pattern and lead motif. All 96 full scores differed after rounding attacks to sixteenths and ignoring velocities. The test produced two section orders. Individual motifs, drum patterns and section orders can recur.

The listening examples use stereo 24-bit WAV at 44.1 kHz. Run the following from the project folder to check the MIDI, backbeat placement and peak levels and compare each complete mix with a new render from its saved plan.

```powershell
.venv\Scripts\python.exe tools/audit_beat_generation.py --replay
```

Without `--replay`, the check skips audio generation. The checks do not assess taste or predict whether the beat suits a particular singer.
