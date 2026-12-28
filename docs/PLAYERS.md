# Beat Maker 1.7 • Three takes from the same idea

[Listen to the 34-second comparison](audio/Studio%201.7/Same%20prompt.wav). Each clip starts at the second hook and runs for four bars. The only edits are fades and short gaps between tracks.

All three songs started with **“soulful R&B with piano in D minor 86 BPM”**. They share grand piano on lead, fingered bass and the After Hours drum kit. Each is the first Auto Producer choice from its own generation. Open a plan with **Write → Beat Maker → Open…** to change instruments, notes or sections.

| At | Song | What to listen for | Editable files |
|---|---|---|---|
| 0:00 | [Late Dreams · 2:50](audio/Studio%201.7/Late%20Dreams.wav) | Flowing guitar strokes between piano phrases. The bridge arrives right after the first hook. | [Plan](audio/Studio%201.7/Late%20Dreams.sibbeat.json) · [MIDI](audio/Studio%201.7/Late%20Dreams.mid) |
| 0:11 | [Late Motion · 2:39](audio/Studio%201.7/Late%20Motion.wav) | Held strings and flute. The band builds through a pre-hook before the first full refrain. | [Plan](audio/Studio%201.7/Late%20Motion.sibbeat.json) · [MIDI](audio/Studio%201.7/Late%20Motion.mid) |
| 0:23 | [Late Mode · 2:39](audio/Studio%201.7/Late%20Mode.wav) | The hook comes first. A laid-back upright piano breaks the chords into single notes behind the grand. | [Plan](audio/Studio%201.7/Late%20Mode.sibbeat.json) · [MIDI](audio/Studio%201.7/Late%20Mode.mid) |

## Find a take

1. In **Write → Beat Maker**, leave **Auto Producer** on. Set your tempo and key if the vocal is already recorded. Leave the chord rhythm and progression on automatic for the most variety.
2. Choose **Generate beat**. Compare **Hook**, **Space** and **Bounce**. Auto Producer weighs 12 drafts, including how closely their opening rhythm, pitch movement, harmony, instruments, kick pattern and form resemble recent choices.
3. Try the menu next to **Sounds**. It shows the current feel. **Laid back** lets notes sit slightly behind the beat. **Flowing** connects the notes for longer. **Driving** gives the offbeats more separation. **As written** plays the original score, including swing and any strums written into it. You can switch back at any time.
4. Choose **Full song** on a loop you like. The hook returns, while verses, transitions, the bridge and the ending develop from it. To keep the complete take, save the beat plan or export a stems pack.

The feel menu appears for eligible sampled parts with **Humanize** above zero. It leaves piano-roll edits alone and keeps bass starts attached to the drum groove. The feel changes note timing, length and touch in both audio and MIDI. Your MIDI player supplies its own sounds. A saved 1.6 plan uses the old playback until you opt into a new performance.

Auto Producer keeps the most recent eight distinct take descriptions per genre in the local Beat Brain. They contain musical features only. Listening to a take does not count as a rating. A saved plan plays independently of this history. Similarities can still occur, especially with a fixed progression or several instruments pinned.

## How the players work

A two-bar rise and release shapes the phrase. Piano chords give the upper voice more weight. Guitar stroke direction follows the subdivision. Bass notes damp before another pluck. Wind players leave gaps at line endings. The timing offsets use milliseconds so a fast tempo does not double the size of a gesture. These choices draw on [research on expressive timing, articulation and dynamics](https://www.frontiersin.org/journals/digital-humanities/articles/10.3389/fdigh.2018.00025/full) and [Goebl’s work on piano melody and touch](https://www.epos.uni-osnabrueck.de/books/k/klww003/pdfs/201_Goebl_Proc.pdf). The settings are SIB's own musical choices.

The two offline banks contain 608 recordings in total. The 141 added performances include more recorded piano keys, short violin bow strokes, flute attacks, sustained wind vibrato, softer strings and stronger harp and marimba attacks. The recordings come from [VCSL](https://github.com/sgossner/VCSL) and [VSCO 2 Community Edition](https://github.com/sgossner/VSCO-2-CE). See [credits](../sib_studio/data/Session-credits.txt) and [the new take list](../tools/performances.json). Each archive includes the original paths, revision pins and CC0 text. The base bank works independently.

## Checks and timing

A fixed-brief check used 32 Auto Producer runs per genre, seeds 0–31, D minor, piano lead, no rating history and the first take from each run. The figures count distinct musical patterns. Song forms include section lengths. The opening melody is the first two bars of the written hook, compared by note position and pitch.

| Genre | First-bar rhythms, 1.6 → 1.7 | Chord sequences | Song forms | Two-bar melodies |
|---|---|---|---|---|
| Trap · 142 BPM | 3 → 19 | 5 → 23 | 1 → 9 | 27 → 32 |
| R&B · 86 BPM | 3 → 22 | 4 → 16 | 1 → 8 | 31 → 32 |
| Boom bap · 92 BPM | 3 → 22 | 4 → 19 | 1 → 13 | 30 → 32 |

The paired render used the same saved [72-bar Afterglow plan](audio/Studio%201.6/Afterglow.sibbeat.json), 44.1 kHz stereo, on this Windows x64 PC. Each run started in a fresh Python process and timed synthesis through mastering, excluding file export and subsequent analysis. The 1.6 code came from the installed release archive. The comparison used the same local Python environment for both versions.

| Renderer | Elapsed | CPU time |
|---|---:|---:|
| 1.6 | 76.02 s | 51.52 s |
| 1.7 with native processing | 34.45 s | 22.44 s |

The maximum absolute difference across 5,476,785 stereo frames was zero in this test. CPU load, song length, sample rate, instruments and plugins all affect timing. New performances intentionally sound different. The three R&B songs above are 24-bit stereo, measured at −1.4 dB true peak.

The offline renderer runs stereo filters together and processes oversampled effects in small blocks using the same 2× saturation and 4× clipping filters. The normal effect path is available if the accelerator is absent. A one-part edit reuses unaffected processed tracks. A changed kick pattern invalidates dependent tracks. Stem export reuses the preview processing and retains common headroom and section transitions.

For source builds, run `python tools/build_render_kernels.py` with the platform compiler installed. The Windows release includes the x64 library. To rebuild the extra sample archive, run `python tools/build_performance_bank.py` from the repository root. Only rebuilding the samples needs network access. To reproduce the three songs, use `producer.shortlist(idea=prompt, seed=seed, length="auto_song")[0]` with the prompt above and seeds 6, 9 and 14 respectively.
