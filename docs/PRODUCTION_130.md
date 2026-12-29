# How the 1.30 beats were evaluated

Start with **Palm shadows**. Jump to the last two bars of the first verse, around
0:44 at 98 BPM with seed 3203. Listen for the bass on its own downbeat, a picked
guitar string on beat two and the return of the band at 0:49. A player can leave
space for a line without making the listener lose the count.

## What changed after listening

The listening set included six original SIB arrangements, seven historical themes
and a controlled test vocal made with SIB's isolated singer. The first six were
rendered in stereo at 24 kHz before and after the phrasing pass. Full-song listening
was followed by spot checks across changed entrances, verses and endings. Auditions
used a mono fold-down. Stereo measurements were made on the original prints.

| Session | What stood out | Change to the writer or mix |
| --- | --- | --- |
| Cold iron · 146 BPM | Loud bells pulled attention from the drums. The half-time clap had nearly the same weight on every bar. | Soften high attacks, sustain a middle note during sparse verses and let a snare answer the clap at the same time on the grid. |
| Platform nine · 92 BPM | A long automatic low-end break felt like the song had stalled. | Bring back a kick and bass accent earlier. Honor a specifically requested bass break. |
| Palm shadows · 98 BPM | The picked bass dominated the guitar. Around 0:47 the whole middle of the band disappeared. | Reduce pick attack and let one string ring from a real chord grip. Preserve intentional cuts. |
| Open windows · 108 BPM | Three similar dropouts made the section changes predictable. | Use the arrangement to distinguish the hooks. Keep the piano break and let the first rhythm section play through. |
| Ink water · 130 BPM | A long gap after a short accompaniment gesture left the handpan exposed. | Answer with a quiet note from the harmony. Keep the stronger melody for the hook. |
| Shore · 142 BPM | The short hook worked. The same upper guitar pattern continued underneath it on almost every pass. | Preserve the opening and vary the fingers on the answering bars. |
| Candlelight · 126 BPM | A repeated eight-note roll competed with the high piano. | Keep the thumb on beats one and three. Let a high string ring across a rest and change the answer on the last hook. |
| Postcard · 86 BPM | Three steel strings landed alongside the snare at the refrain. Turning down the whole guitar also hid fingerpicked verse notes. | Keep the individual picks clear, gently ease the strums on strong backbeats and pull back the upright bass. |
| Second breath · 136 BPM | The band stopped under the voice around 0:07. Later instrumental hooks had the same eight-bar lead. | Keep playing under the voice and answer during breaths. Quote its first two bars, then change the ends of later lines. |

On **Cold iron** and **Ink water**, the same four bars were auditioned three ways.
The first used the written strokes, the second varied their strength, and the third
also handed a selected accent to the other drum. The third option gave a clearer
answer without adding another hit. A specific clap, rim or snare setting still wins.

The last guitar pass used the same seeds, chord shapes and lead lines on **Candlelight**
and **Shore**. Counting one-bar patterns by pitch and sixteenth-note position in the
exported MIDI, Candlelight went from 11 distinct bars to 18 with 36 fewer attacks.
Shore went from 31 to 42 with 32 fewer attacks. The two opening bars and the
written thumb pulse remain in place. A manually selected picking pattern keeps
its original rhythm.

**Second breath** uses an isolated eight-bar test vocal from SIB. Listen at 0:42,
1:25 and 2:00 for the instrumental returns. The earlier lead ended G4–E4 each
time. The revised middle response rises G4–A4–B4, then the last one holds G4
before returning to E4. Changing the response protects the singer's original
entrances. The generated song never loops the test vocal to fill the later verses.

### Reproduce the score checks

Use single-take generation, Session instruments, balanced density, auto song length,
vocal space on, automatic vocals off and environment off. The five preset seeds in
the table are 3200, 3201, 3203, 3202 and 3204 respectively. Shore uses melodic trap,
seed 5361 and “atmospheric dark melodic trap with heavy 808 and intimate night piano”.
Save the editable beats into a directory and run `python tools/audit_beat_flow.py DIRECTORY`.
The following are counts for those six fixed examples. The baseline was the first
1.30 instrument pass, before listening adjustments.

| Score check | Earlier | Revised |
| --- | ---: | ---: |
| Distinct two-bar lead phrases in Cold iron, out of 12 | 10 | 11 |
| Distinct two-bar lead phrases in Palm shadows, out of 12 | 11 | 12 |
| Different hook endings in each of those songs | 2 | 3 |
| Gaps of at least two beats in the pitched verse accompaniment in Palm shadows | 2 | 0 |
| Planned full-band rests in the six arrangements | 11 | 0 |
| Bass attacks on a kick in measured sections | 555 of 555 | 560 of 560 |

The five additional attacks belong to Platform nine. The pulse was already shared.
The problem was how long the band stayed out and how quickly notes released. A
different seed can still make an intentional final stop. The rhythm check compares
the written grid in hooks, verses and loops. Swing, human timing, instrument attack,
timbre and masking all affect what a listener hears after the notes are rendered.

On the same eight-bar SIB vocal at 136 BPM, seeds 46221–46227 were tried separately
in trap, boom bap, melodic trap, R&B, pop and country. With the recent choices
available to **New beat**, the sum of distinct lead and chord instrument pairs per
genre rose from 24 to 38 out of 42. Identical back-to-back pairs within a genre fell
from five to zero. A player can still recur when it fits. This small comparison
measures instrumentation variety and says nothing about a universal success rate.

## What the other tools suggested

The comparison used the makers' published feature descriptions. It was a design
review, with no subscription required to generate or render music in SIB.

| Published approach | Decision for SIB |
| --- | --- |
| [Logic Pro Session Players](https://support.apple.com/en-ie/guide/logicpro/lgcpca8dca3d/mac) can follow the rhythm of a player or chord sequence by region. | Treat vocal accents, pitch and occupied time separately. A kick and its bass note can follow a stressed word while the backbeat holds its position. |
| [Splice Stacks](https://support.splice.com/en/articles/8652645-what-is-stacks-how-do-i-use-it) combines tempo- and key-matched layers. | Keep timing and key stable as the user tries new instrument combinations. Remember the most recent combinations within the take. |
| [SOUNDRAW](https://soundraw.io/) offers intensity, instrumentation and length controls. | Shape the energy of a section, change the band between verse and hook and vary how the final return is approached. |
| [BandLab SongStarter](https://help.bandlab.com/hc/en-us/articles/24226593087001-Generate-Ideas-with-SongStarter-AI) starts from several editable ideas. | Rank actual arranged passages. Let the artist return to an earlier score after asking for a different beat. |
| [Suno Studio](https://help.suno.com/en/articles/7940161) exposes multitrack editing and arrangement. | Keep the new backing and the original performance independently editable. Include a portable beat plan when saving the song. |
| [Ableton's groove controls](https://www.ableton.com/en/live-manual/12/using-grooves/) separate dynamics from timing. [Afriqua's discussion of call and response](https://www.ableton.com/en/blog/afriqua-presents-principles-of-black-music-call-response/) describes musical exchanges. | Fix note placement and gates first. Use dynamics, a pickup, a held answer or silence to develop the conversation. |

## Producer references

- [Noah “40” Shebib](https://www.soundonsound.com/techniques/noah-40-shebib-recording-drakes-headlines)
  describes reconsidering a drum dropout. [Tony Green](https://detroitbookfest.com/detroit-bass-legend-tony-green/)
  discusses trying bass ideas against the drums. These informed the checks on pulse
  through a transition and bass articulation across different styles.
- [OZ and NIK D](https://www.complex.com/music/a/j-mckinney/travis-scott-highest-in-the-room-producers-interview)
  discuss guitar, hook layers and an arranged ending. [Mike Strange Jr.](https://www.soundonsound.com/techniques/mike-strange-jr-eminem-recovery)
  describes building tracks around vocals and saving orchestration for particular sections.
  The design implication was to hold some instruments back for the singer's gaps or later hooks.
- [Kato](https://www.revolt.tv/article/2021-05-13/53623/studio-sessions-kato-on-the-track-on-joyner-lucas-jack-harlow-and-b-o-bs-unique-recording-processes)
  discusses the process of choosing beats with Joyner Lucas. [The Cardiff Brothers](https://www.elicitmagazine.com/cardiff-brothers/)
  describe the interplay of singing and rapping. The mobile and desktop choices include
  space for both a rapid delivery and a more melodic response.
- [Bangladesh](https://grantland.com/hollywood-prospectus/from-lil-wayne-to-justin-bieber-producer-bangladesh-explains-his-biggest-hits/)
  and [Charlie Handsome](https://djbooth.net/features/2017-06-27-beat-break-charlie-handsome/)
  discuss the impact of a sparse bass-led track and gaps between drum sounds.
  [Jee Juh's catalogue](https://www.jeejuh.com/) gives context for genre and tempo tags.
  The interviews and catalogue were read as references. The listening findings above
  refer to SIB renders. No commercial song or third-party beat was sampled for these checks.

The historical themes and their exact editions are documented in
[Classical themes](CLASSICAL_BOOK.md) and [Historical melody sources](OLD_SONGBOOK.md).
