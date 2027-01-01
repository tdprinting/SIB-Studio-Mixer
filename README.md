<p align="center"><img src="assets/logo.png" width="640" alt="SIB Studio Mixer"></p>

# SIB Studio Mixer
### Shadows in the Booth Studio Mixer

**Created by Red Eyes (Tevin Dahl) and Blue Eyes (Erik Lewis).**

> To my best friend Lewie, thank you for inspiring me to build this app and giving music a whole new vibe.
>
> — Tevin

SIB Studio Mixer is a Windows and macOS recording and mixing studio. Write a beat, record vocals and harmonies,
and fit them together with editable effects. Auto-Match adapts vocal EQ to the beat while leaving the beat untouched.

## SIB Studio on iPhone

[Open SIB Studio Mixer in Safari](https://tdprinting.github.io/SIB-Studio-Mixer/).
Tap **Share → Add to Home Screen** to install. Choose **Generate beat** to preview four bars, then
**Render full song** in Session. **Save** keeps an editable copy in the current device library.
**Share** exports a WAV, MIDI, beat plan or stem pack. Export important work to Files for backup.

Choose **Lyrics** for a blank notebook or **Write lyrics** from Session. Tap a suggested
rhyme to insert it at the cursor. **Ideas** uses the song concept and **Flow** checks the
bar lengths and suggests rewrites. **Rehearse** follows the beat or a standalone timer.
Tap **Sync** at the start of each line. Share plain text or timed LRC from Lyrics.
Drafts autosave locally. Saving a beat links the current draft, including later edits.
Open Lyrics online once to cache its dictionary before working offline.

### Moving lyrics between Windows and iPhone

- In Windows, use **Lyrics → Export lyrics for iPhone**. Open that file on the phone with **Lyrics → Open SIB lyrics**. A regular Windows .sibproj also works without its Audio folder.
- Use **Lyrics → Send to Windows** to save or share a native .sibproj. Open it as a new project, or use **Lyrics → Import lyrics from iPhone or SIB project** to bring the words into a current mix. Explicit cues keep their positions in seconds. Untapped lines follow the receiving project's bar grid.
- For a rendered beat, choose **Beat and lyrics · ZIP**, extract the archive on Windows and open **Song.sibproj**. The package contains the stereo beat, a lead vocal track, the lyric sheet and a separate editable beat plan.
- Transfers are file-based. Drafts and edits do not sync automatically.

Mobile runs the 1.36 beat engine locally. For travel, open **Offline** and download the instruments
over Wi-Fi. Desktop users should clone this repository with Git LFS enabled to get the recorded bank.

## New in 1.36

[Beat Director guide](docs/BEAT_DIRECTOR.md) · [Production and verification notes](docs/HANDOFF_136.md)

In **Beat Maker** on Windows or **Create** on iPhone, describe a song and add musical cues.
Try *Dark trap at 140 BPM in F minor. Clean guitar lead. Sparse verses. Falling pickup into the hook.*
Compare three takes, teach the Director which parts you prefer, and save a study from a track you like.
The Director runs locally. Its studies contain playing and arrangement measurements without the source audio.

Use the section map to hear a phrase. **Check mix** and **Check lyrics** suggest edits you can audition.
**Resample** can turn a note from the current instrumental into a short chop, pitch drop or scratch.
In **Lyrics → Director**, try a line of your own, get an answering bar and rehearse the pair against the beat.
Compatible projects can keep the editable instrumental with the lyric sheet for the other device.
Synthetic singing and atmospheric sounds start off.

## New in 1.35

Use **Spacious** or **Balanced** for the new arrangements. Start with **Night orbit** to hear the bass and kick pick up a repeated guitar accent, or **Daybreak** for a quieter country arrangement. Each take can choose a different way to support the tune.

- The lead can approach a chord by step. A reply listens for the last lead note and leaves a path back. Held guitar and keyboard parts can release a note that crowds the tune.
- The kick and bass can catch a repeated accent together. Hi-hats can open and close around a phrase. Country shuffles leave room for the guitar and brushes.
- Pianos respond to touch and keep more of their level in mono. A steel-style bend can hold a second note from the current chord, including in a MIDI export.
- Studio Finisher still mixes new beats automatically. Older beat files retain their original arrangements. Singing and ambience remain opt-in.

[Listening examples, musical decisions and reproducible checks](docs/HANDOFF_135.md)

## New in 1.34

Generate a beat in **Beat Maker** or on [iPhone](https://tdprinting.github.io/SIB-Studio-Mixer/). **Studio Finisher → Auto** listens to the instruments as they play and mixes the beat by default. The **Original** density option keeps its earlier sound.

- A new hook can return with a different pickup, a longer note, or an answer that leads back into the opening. Guitar strings, piano attacks and hi-hats respond to the player’s touch. Try **Slow Flood** for a sparse minor-key groove or **Long way home** for fingerpicked acoustic guitar under a pedal-steel-style lead.
- Open **Studio Finisher** to see which instrument levels changed. **Hear before** compares the basic mix with the finish at a similar listening level. **Hear finished** switches back. Save and Share keep the selected mix during the comparison.
- Turn off **Auto mix** to keep your own instrument balance and the selected mastering profile. **Bypass** turns off both steps. **Vocal-Ready** leaves room for a singer. Synthetic singing and ambience stay off until you choose them.
- On a phone, the three matched four-bar previews use a common listening level. Choose **Share → Render full mix** to hear the final section changes and loudness. Share the 24-bit master or open a saved `.sibbeat.json` in the Windows app.

[How the new writing and mixing passes work, sources and verification](docs/HANDOFF_134.md)

## New in 1.33

**Musical cohesion, instrument-specific chord voicings, Post Malone inspiration, and Nashville studio Country.**

- **Instrument-Specific Voicings & Smooth Voice Leading**: Piano, electric piano (Stage 73 / Wurli / Rhodes), guitar, strings (SATB spread), pads, and plucked/mallet instruments now follow family-specific register bounds and mud-free voice leading while preserving chord tones and smooth movement across bar changes.
- **Cohesive Phrases & Cadences**: New beats shape melodies into connected **A – A' – A2 – B** musical periods with smooth intervals, beat-chord agreement, breathing room at bar turns, half-cadence questions, and authentic tonic landings.
- **Post Malone Inspiration**: Type *"Post Malone type beat"*, *"guitar trap beat"*, or *"pop trap beat"* for the new **anthem** guitar-trap lane (118–138 BPM, lush `add9`/`7th`/`sus2` progressions, double-tracked rhythmic fingerpicked/strummed stereo guitar chords, syncopated vocal-style lead hooks, active stereo call-and-response counter melodies, and ambient chorus/plate reverb). Type *"Post Malone country pop"* or *"Post Malone country rap"* for Country crossover arrangements. Try **Trap · Neon highway**, **Pop · Golden hour**, and **Country · Neon pickup**.
- **90s Nashville Country & *Neon Moon* Realism (1.33.1)**: Prompts for *"90s country"*, *"two-step"*, *"neon moon"*, or Country pop feature **two-string Paul Franklin E9 chordal pedal steel** (stationary harmonic partner string + A/B pedal bend through natural electric guitar resonance & Fender Twin amp tone), **Brent Mason Telecaster double-stop 3rds/6ths** with 1/16 stereo slapback echo, continuous double-tracked L/R acoustic guitar strumming, driving walking P-bass (with beat-2.5 bounce & beat-4 diatonic walk-ins), creamy 90s studio snare plate + chorus tambourine shimmer, and spacious vocal verses that bloom into huge choruses. Try **Country · Neon two-step** at 102 BPM in A major.
- **Rhythmic Studio Accompaniment Across Genres (1.33.1)**: Eliminates static 1-hit-per-bar block chords and silent counter tracks across Post Malone `anthem`, Pop, and Emotional Melodic Piano Trap — adding rhythmic guitar strumming/fingerpicking, vibrant pop piano comping, flowing rolling 8th-note emotional trap piano arpeggios, and active stereo call-and-response counter melodies in Hook 1 & Hook 2.
- **Visual Studio Finisher Mastering Panel (1.33.2)**: Dedicated mastering console built directly into both Desktop Beat Maker ([finisher_panel.py](sib_studio/gui/finisher_panel.py)) and Mobile Studio (`mobile/app.js`) with **instant real-time Before/After A/B comparison** (swaps finished vs. raw pre-finisher mix live without losing playhead position), 6 interactive profile cards (**Auto**, **Nashville Warm**, **Radio Gloss**, **Modern Punch**, **Analog Tape**, **Vocal-Ready** + **Bypass**), live 4-metric telemetry (**Loudness LUFS**, **True Peak dBTP**, **Punch Crest**, **Stereo Width & Correlation**), a live **5-band Spectral Balance analyzer** with studio target curve ticks, **Export Mastered WAV**, and **Master External WAV File…**.
- **Post-Generation Studio Finisher Pipeline (1.33.1)**: Every newly generated beat now flows automatically through a dedicated 5-stage mixing & mastering finisher (`sib_studio/core/beatgen/finisher.py`) — inter-stem lead & kick unmasking, dynamic Chorus Bloom (smooth section level + upper stereo width lift), pink-noise-calibrated 5-band adaptive spectral balance EQ, 3-band multiband console/tape glue, and commercial loudness normalization (`-1.4 dBTP` true-peak ceiling). Also runs standalone via `python -m sib_studio.core.beatgen.finisher song.wav`.
- Saved `.sibbeat.json` files from 1.32.4 and earlier retain their exact original notes and mix. See [docs/HANDOFF_133.md](docs/HANDOFF_133.md) for technical details.

## New in 1.32

For an instrumental, open **Beat Maker** on Windows or **Create** on iPhone.
Select **Country**, then **Country feel**. Choose **From idea** to let the generator
pick the band, or choose how you want the song to move. Leave the tempo and swing
on Auto for the band's timing. A BPM or swing value you enter yourself takes priority.

Choose **Country** with an empty idea to get a complete song. Start from default
settings with **104 BPM** and seed **10432** to compare highway rock, a honky-tonk
shuffle and country pop in D major. On Windows, set **Seed** in **Producer controls**
and leave **Auto Producer** on. On iPhone, set **Seed** in **Fine-tune** and turn on
**3 takes**. Leave **Country feel** on **From idea**. Choose **Render full song**
on the phone after comparing the four-bar previews. Clear the seed for fresh songs.

| Country feel | Auto BPM | Try it for |
| --- | ---: | --- |
| Brush ballad | 74–90 | Fingerpicked guitar, soft brush sweeps and sustained notes |
| Back porch | 88–102 | Low guitar strokes and light strums on two and four |
| Honky-tonk shuffle | 96–116 | A swung pulse with a walking bass and short fiddle strokes |
| Train beat | 112–128 | Rolling snare, a steady bass and quick instrumental replies |
| Country pop | 92–108 | Clear guitar hooks with a lighter tambourine on the backbeat |
| Highway rock | 102–119 | A stronger kick, electric bass and wider strums |
| Country rap | 124–148 | Picked acoustic phrases over a half-time clap and an 808 |

For a starting point, try **Country · Long way home**, **Closing time**, **Freight yard**
or **Gravel drive**. Use **Balanced** or choose **Spacious** to leave more room.
Type *acoustic only* to have the generator choose acoustic players. Explicit instrument
choices still take priority. **Synthetic singing** and ambience start off.
The band has separate mix and room controls.

In **1.32.4**, try **Back porch** with a blank idea, **Happy**, **88 BPM**, **D major**
and seed **465298576**. Use a single take to get **June Hill**. Listen for the top
guitar string ringing across the bass change and the banjo over the chorus.
New Country performances with **Plucked double bass** draw from 105 recorded plucks.
**Brush ballad** gives slower fiddle pickups a softer bow. Saved beats keep the sounds
and releases they were written with.

For the **Live sticks** drums, choose **Country · Live sticks**
as the drum kit or include *live sticks drums* in your idea. Try **Honky-tonk
shuffle** at **104 BPM** with seed **10432** for a piano-led take and a quieter
harmonica take. The quieter guitar answers the upright bass on beat two.
**Highway rock** adds wider acoustic strums and electric guitar bends that
resolve to notes in the chord. Your saved beats retain their original kit.

Use **Auto Producer** on Windows or **3 takes** on iPhone to compare alternatives.
On the phone, tap **Render full song** to hear how the players change their replies
between choruses. Share an **Editable SIB beat** to continue on the other device.
See the [Country listening guide and build checks](docs/HANDOFF_132.md).

## New in 1.31.2

**New beats start instrumental.** On Windows, open **Beat Maker**. On iPhone, choose **Create**.
Turn on **Synthetic singing** if you want a generated voice for this idea and its retries. It starts
off again for a new idea or preset. Opening an existing song keeps its saved performance.
**Atmospheric FX** on Windows and **Ambience** on iPhone control a separate background layer.
You can still record, import or write over the beat with both switches off.

The **Restore instrumental reply** button on iPhone brings back the part a singer replaced.
The singing switch still mutes and unmutes a saved performance. For lo-fi, turn on **Ambience**
and choose **Vinyl surface** for record noise. The warm tone stays when ambience is off.
Listen for the top note of a chord answering the bass in slower R&B and West Coast verses.

In **1.31.1**, a sparse hook can settle on a softer final note. Listen for quieter closed
hats in melodic trap and a clearer pick before the steel-style guitar swells. On Windows,
automatic effects balancing also allows for monitored vocals and shared effects.

For a first listen, leave **Auto Producer** on in Windows or **3 takes** on iPhone.
**Hook** favors a clearer tune, **Space** leaves room for lines, and **Bounce** puts more weight
on the rhythm section. Compare the same passage on each take, then render the full song to hear
the verse and hook returns. Save the editable beat as `.sibbeat.json` to continue on the other device.

| Try this preset | Listen for |
| --- | --- |
| Rap · Last Signal | The low piano supporting the string phrase and the nylon guitar taking its turn |
| Trap · Drop Point | The space between the low piano, bell chords and double-time hats |
| Country · Dirt road | The guitar holding through the bar under the fiddle, with a softer brush snare |

The automatic arrangement in **Balanced** and **Spacious** starts with a two-bar melodic phrase.
The band can repeat it, shorten the answer or change the landing note as the harmony moves.
Rap and trap use a recurring kick and bass pattern with room for a fill at the turnaround.
The piano roll and drum grid open on the performed parts. Use **Full** for denser playing
or **Original** to bypass the new arrangement. Imported melodies, vocal takes, written sections
and Songbook material keep their own timing rules.

[Changes and verification](docs/HANDOFF_131.md) · [Recorded drum kits](docs/STUDIO_KITS.md)

## New in 1.30

Start in **Beat Maker** on Windows or **Create** on iPhone. Both use the same 85 presets,
229 melody choices, 19 bass choices and 29 drum kits. Try the five newest presets.

| Preset | Starting tempo | What to listen for |
| --- | ---: | --- |
| Trap · Cold iron | 146 | Tubular bells, grand piano and Night wire drums |
| Rap · Platform nine | 92 | Bridge electric guitar, Wurlitzer and a loose Dust cut groove |
| Pop · Open windows | 108 | C5 grand, picked bass and handpan responses over Flash |
| Rap · Palm shadows | 98 | Pianet T and clipped electric guitar over a West Coast rhythm |
| Trap · Ink water | 130 | Handpan, piano and nylon guitar with late bass entries |

### Build a new beat for a vocal take

On Windows choose **Beat Maker → Build around a vocal…** or **Vocal → Build a beat around a vocal…**.
Use a track or a single clip from the current song, open another **.sibproj** with its Audio folder,
or choose an isolated vocal file. **Analyze take** reads the dry performance locally. For a track
recorded to a click, start with **Project grid**. For a free performance, listen to **Vocal pulse**
and check the half and double tempo buttons. You can also set the key, tempo, style and mood by hand.

You can choose an iPhone **.m4a** voice memo directly. If the FFmpeg command is unavailable,
the desktop app tries its built-in Qt decoder. This also works for instrument clips,
hum and tap recordings, reference beats and direct track imports. The original stays in place.
The vocal builder accepts ten minutes, instrument analysis uses up to two minutes and
the hum and drum tools use up to 36 seconds. For unsupported codecs, use a WAV export.

1. Choose **Fit take** to follow the recording or **Full song** to finish a short idea with
   instrumental verses and hooks. **Generate beat** auditions three new scores against the vocal.
2. Use **New beat** to try another band. The version picker recalls earlier scores for this take.
   **Original** preserves the vocal timing. **Gentle** and **Tight** move phrases at quiet boundaries.
   Use **A/B** (Alt+A) to switch between **Original + beat** and **Vocal + beat** at the
   current playback position. You can also listen to the voice or beat alone.
3. **Save new song…** writes a separate project with a beat track, an editable vocal track and
   an editable beat plan. Use **Add both to song** to insert the pair in your open project instead.
   That updates its grid and section markers and mutes previous beat tracks and the source track
   if it belongs to that project. Undo restores the previous session.

The backing follows 4/4 time. Work with up to ten minutes and 256 bars, including the lead-in
and ending. A beat plan made here carries the arrangement, chord and vocal timing cues.
Share the rendered mix or the complete project folder when the listener needs the actual voice.

### Play an old melody with a new band

Use **Songbook** in Beat Maker or **Songbook · Classical & old school** in Create on iPhone.
Choose one of seven [classical](docs/CLASSICAL_BOOK.md) and [early American](docs/OLD_SONGBOOK.md)
themes. **Play the theme** opens the first hook with the transcribed melody. **Chop & flip**
reorders fragments against the beat. Try Beethoven over melodic trap, Joplin with boom bap,
or Foster with a country rhythm section. Choose **Original melody** to return to fresh compositions.

### Move the same beat between phone and desktop

Use the same **Seed** and controls on both devices to repeat a take. Share the
**Editable SIB beat** to keep edits, the actual song arrangement and any recorded phrases.
On iPhone, opening a **Beat and lyrics** ZIP lets you select the editable beat with its lyrics.
You can still open the rendered audio as a project preview.

In **Record & sample**, choose **Replay my melody** to use a new instrument, **Keep my recording**
to play your cleaned phrase, or **Follow my groove** to pick up tempo, key, chords and drum feel
from your own beat. **Keep drum hits and 808** includes short samples in the file you share.
Windows also offers this choice when saving an extracted kit. Keep this off to share analysis only.
Use **Sample credits** on the iPhone share sheet for a printable copy of the relevant credits.

[1.30 handoff and verification](docs/HANDOFF_130.md) · [Piano and guitar](docs/SESSION_COLORS.md) ·
[Drum kits](docs/STUDIO_KITS.md) · [Bass and percussion](docs/ACCENT_PLAYERS.md) ·
[Producer research and listening notes](docs/PRODUCTION_130.md)

## New in 1.29.1

Choose **Emotion** and **Song arc** in Beat Maker on Windows or in the iPhone generator.
Try **Rap · Still here** for a move from hurt to hope, **Trap · Pressure drop** for tension
and release, or **Country · Dust settles** for a quiet start and a stronger finish. Change
the interpretation of an existing take to keep its instruments, tempo and chord chart.

Try
`country shuffle with mandolin lead and acoustic guitar chords` or
`nostalgic R&B instrumental with Wurlitzer chords and clean guitar replies`.

[1.29.1 handoff and verification](docs/HANDOFF_129.md) · [Studio player credits](docs/STUDIO_PLAYERS.md)

## New in 1.28

In **Write → Beat Maker**, use **Rap flow** with **Balanced** or **Spacious** density.
Floating half-time sustains the bass through the vocal answer. Driving syncopation uses
short doubles, Loose pocket swings the pickups, and Late entry leaves space on beat one.
The four styles share a steady backbeat. Earlier saved performances keep their timing.

[Hear the four grooves and open Second Wind](docs/HANDOFF_128.md)

## New in 1.27

**Write → Beat Maker → Sounds → Studio balance** adjusts the rhythm section and brings
the instruments into balance as the song changes. New generated takes start with it on.
Try **Balanced** or **Spacious** for lighter rap drums. **Full** keeps the busy pattern.
Your track faders still have the final say. The setting is saved with the beat.

[Listen to Still Water and compare four remixes](docs/HANDOFF_127.md)

## New in 1.26

In **Write → Beat Maker**, try **Low Ceiling** and listen for the change from the hook to
the first verse. **Sounds → Connect phrases** lets the strings sustain, the lead answer in
the gaps and the drummer carry a little of the hook into the verse. Toggle it to compare
the same take. New recorded rap flows start with it on. Saved takes keep their settings.

[After Midnight comparisons and Windows build](docs/HANDOFF_126.md)

## New in 1.25

Try **Rain Check**, **Low Ceiling** or **Exit Signs** in **Write → Beat Maker**.
The new vocal performances use recorded female singers, carry phrases across bar lines and
leave space for instrumental answers. Use **Sounds → Vocal hook → Live phrasing** to hear the difference.

[1.25 listening guide and Windows build](docs/HANDOFF_125.md)

## New in 1.24

In **Write → Beat Maker → Producer controls → Rap flow**, leave **Auto** on for contrasting
takes or choose a feel. Try **Slow Flood** for a floating vocal, **Black Ice** for a driving kick,
**Rearview** for a swung duet or **Dead Air** for a delayed answer. Each preset writes a fresh song.
Use **Open…** with a saved `.sibbeat.json` to recall the exact notes and arrangement.

[Beat Maker 1.24 guide and Windows build](docs/HANDOFF_124.md)

## New in 1.23

In **Write → Beat Maker → Producer controls**, choose a density and an environment.
**Spacious** leaves gaps for a vocal. **Balanced** gives the lead priority over the backing parts.
**Full** keeps more of the percussion. Use **Sounds → Ambience** to change the setting
while keeping the notes, or try **New variation** for a different sound in the same environment.

[Density and ambience guide](docs/STUDIO_123.md) · [1.23 handoff](docs/HANDOFF_123.md)

## Instrument clips

In **Write → Beat Maker → Hum / Tap / Clip → Instrument clip…**, select **Use my recording**
to play a cleaned, tempo-aligned passage or **Rebuild my melody** to write the hook for
another instrument. Auto length now produces a song for clip imports.
Try **Country · Slow dance** or **Country · Highway** for different picking, bass and drum parts.

[Clip guide](docs/STUDIO_122.md) · [Recording and melody modes](docs/HANDOFF_122.md)

## New in 1.21

Start a beat with your own guitar, keys or other instrument. Choose a style, then open
**Write → Beat Maker → Hum / Tap / Clip → Instrument clip…**. Preview an automatic phrase
or choose the starting strum and length. Use the detected notes with a new instrument,
or select **Keep recorded sound** to bring your playing into the mix.
[Instrument clip guide](docs/STUDIO_121.md) · [Windows build and handoff](docs/HANDOFF_121.md)

## New in 1.20

[Hear the guitar make room for the duet](docs/audio/Studio%201.20/Slow%20Fade%20-%20Before%20and%20after.mp3)
or [compare the rhythm section and trumpet](docs/audio/Studio%201.20/Night%20Shift%20-%20Before%20and%20after.mp3).
Each clip plays the same passage twice at matched loudness, with the new backing second.

In **Write → Beat Maker**, try **Trap · Cross town** or **Rap · Night shift**.
Auto Producer compares how the parts play together through the hook and into the verse.
Listen for the hi-hat picking up the kick rhythm, then leaving room for the next line.
Under **Sounds → Backing band**, change the instrument replies, chord voicings or kick
and bass endings individually. Earlier saved beats keep their original arrangement.

[Compare Hook, Space and Bounce](docs/audio/Studio%201.20/Takes/Night%20Shift%20-%20Three%20takes.mp3) ·
[Cross Town](docs/audio/Studio%201.20/Cross%20Town.mp3) ·
[Night Shift](docs/audio/Studio%201.20/Night%20Shift.mp3) ·
[Editable beats, instrumental, MIDI and recording cues](docs/STUDIO_120.md)

## New in 1.19

[Listen to Slow Fade](docs/audio/Studio%201.19/Slow%20Fade.mp3) or
[hear the same voices with Live phrasing off and on](docs/audio/Studio%201.19/Live%20phrasing%20-%20off%20then%20on.wav).
Under **Write → Beat Maker → Sounds → Vocal hook**, switch on **Live phrasing**
to vary the singers' pitch slides, swells and vibrato. Enable **Sung syllables**
alongside it to include the new recorded transitions.

[Editable beat](docs/audio/Studio%201.19/Slow%20Fade.sibbeat.json) ·
[Vocal tracks, recording cues and credit](docs/STUDIO_119.md)

## New in 1.18

[Listen to Thin Walls](docs/audio/Studio%201.18/Thin%20Walls.mp3) or
[hear the singers join in](docs/audio/Studio%201.18/Building%20the%20duet.wav).
Choose **Write → Beat Maker → Sounds → Vocal hook → Call & response** to
trade short melodic phrases between two singers. Mute **Answer singer** to
leave a space for your own response. The stems pack includes the individual voices.

[Editable beat](docs/audio/Studio%201.18/Thin%20Walls.sibbeat.json) ·
[Vocal stems, instrumental and recording cues](docs/STUDIO_118.md)

## New in 1.17

[Play Tinted Glass](docs/audio/Studio%201.17/Tinted%20Glass.mp3) or
[compare its three hook endings](docs/audio/Studio%201.17/Three%20hook%20endings.wav).
The singer can open a phrase with a consonant, close a vowel into a hum and vary the
last notes each time the hook returns. You can change those choices independently
in **Write → Beat Maker → Sounds → Vocal hook**.

[Open the beat plan](docs/audio/Studio%201.17/Tinted%20Glass.sibbeat.json) ·
[Recording guide, separate vocal tracks and credit](docs/STUDIO_117.md)

## New in 1.16

Listen to [Last Train](docs/audio/Studio%201.16/Last%20Train.mp3) or open the
[editable beat](docs/audio/Studio%201.16/Last%20Train.sibbeat.json) in **Write → Beat Maker → Open…**.
Choose **Trap · Last train** for a fresh take. Under **Sounds → Vocal hook**, try **Sung refrain**
and switch the lead, harmonies or chops on and off without rewriting the notes.

[Recording guide, separate vocal tracks and release credits](docs/STUDIO_116.md)

## New in 1.15

Listen to [No Reply](docs/audio/Studio%201.15/No%20Reply.mp3), a dark 78 BPM instrumental with a sung hook,
or [open its editable beat plan](docs/audio/Studio%201.15/No%20Reply.sibbeat.json) in **Write → Beat Maker → Open…**.
For a fresh take choose **R&B · No reply**. Try **Sounds → Vocal hook** to compare solo runs,
backing harmonies and chopped syllables on the same beat.

[Recording guide, alternate mix and credits](docs/STUDIO_115.md)

## New in 1.14

Play [Blue Hour](docs/audio/Studio%201.14/Blue%20Hour.wav) or [the mix without the singer](docs/audio/Studio%201.14/Blue%20Hour%20-%20no%20vocal.wav).
In **Write → Beat Maker → Open…**, load [the editable beat](docs/audio/Studio%201.14/Blue%20Hour.sibbeat.json).
Try **Sounds → Vocal hook** to change the wordless melody, or **Hum / Tap** to start a beat from your own singing, beatboxing or taps.
If you release the sung version, include [the vocal credit](docs/audio/Studio%201.14/Blue%20Hour%20credits.txt).

[Listen to the Night orbit comparison](docs/audio/Studio%201.14/Night%20orbit%20-%201.13%20then%201.14.wav)
and [explore the new songs, controls and listening notes](docs/STUDIO_114.md).

## New in 1.13

Try [the original and revised Night orbit hook](docs/audio/Studio%201.13/Night%20orbit%20-%20original%20then%20revised.wav)
or [hear all four new hooks](docs/audio/Studio%201.13/Four%20hooks.wav). In **Write → Beat Maker**, choose
**Open…** and load a [saved beat plan](docs/STUDIO_113.md) to edit the exact take.
Choose a preset and run **Auto Producer** for fresh versions.

Night orbit keeps a half-time clap through the electric solo and second verse.
The guitar player uses the recorded attack, pitch and sustain of each sample to even out the performance.
The [new instruments](docs/INSTRUMENTS_113.md) include steel-string acoustic guitar, six-string banjo and Stage 73 electric piano.
Under **Sounds → Instrument effect**, try [Dark ducked echo or Warm amp double](docs/EFFECTS_113.md).

## New in 1.12

On a vocal track choose **Lead**, **Melody**, **Ad-lib**, **Double**, **Hook** or **Harmony**.
Click **Enhance** to pick a treatment. Use **Vocal FX** to adjust the strength and compare it
with your existing sound. Open **FX Rack → Add effect** to search individual effects.

Press **Ctrl+K** to find a tool or beat preset. **Mix → Balance heavy mixes** keeps the
foreground track live while other busy tracks play from prepared audio.

[See the controls](docs/screenshots/Studio-1.12-Mix.png) · [Vocal guide and playback measurements](docs/STUDIO_112.md) · [Effect audit](docs/EFFECT_AUDIT.md) · [Edit audit](docs/EDIT_AUDIT.md)

## New in 1.11

[Compare the guitars](docs/audio/Studio%201.11/Guitar%20comparison.wav) · [Hear four rap and trap hooks](docs/audio/Studio%201.11/Rap%20and%20trap.wav) · [Play Night orbit](docs/audio/Studio%201.11/Night%20orbit.wav) · [Open the six editable songs](docs/STUDIO_111.md)

In **Write → Beat Maker → Start from a preset…**, try **Trap · Night orbit**. The intro adds a clap
before the 808 comes in. A fingerpicked part stays under the electric guitar solo, then the backbeat
changes in verse two. Use **Sounds → Guitar** to change how the part is played.

## New in 1.10

[Hear five grooves](docs/audio/Studio%201.10/Five%20grooves.wav) · [Three takes in the same key and tempo](docs/audio/Studio%201.10/Three%20takes.wav) · [Editable songs, instruments and research](docs/TAKES.md)

Open **Write → Beat Maker → Start from a preset…**. Try **Country · Back porch** or **Country · Train beat**,
**Rap · Chopped keys**, **Trap · Low brass** and **R&B · Slow sway**. Use **Auto Producer** to compare
three takes and **Sounds → Instrument effect** to change the processing on the melody or chords.
The library adds 341 individual recordings across 15 instruments, available offline.

## New in 1.9

[Hear 1.8 and 1.9 side by side](docs/audio/Studio%201.9/Before%20and%20after.wav) · [Six full songs, beat plans, MIDI and listening notes](docs/LISTENING.md)

Open **Write → Beat Maker** and try **Beat switch**, **After hours** or **Story verse**.
The new arrangements carry a short musical idea through more of the song and leave space for the vocal.
In **Sounds**, switch **Studio texture** off and back on to compare the same take. The setting changes
the drum tails, bass sound and instrument processing while leaving the notes and timeline alone.

## New in 1.8

Open **Write → Beat Maker** and try **After hours**, **Island bounce**, **Slow burn**, **Beat switch**,
**Story verse** or **Rapid fire**. Each gives the instruments, drums and song a different shape.
Use **Solo pair** to hear the kick and bass together. Change the bass phrasing and fill frequency
without rewriting the hook. The offline bank adds 148 recorded sounds, including kalimba, balafon,
muted trumpet, pizzicato strings and different tom and ride sounds.

[Compare six beats](docs/audio/Studio%201.8/Six%20directions.wav) · [Hear drums and bass, then the whole band](docs/audio/Studio%201.8/Drums%20then%20mix.wav) · [Full songs, editable plans, MIDI and production notes](docs/GROOVE.md)

## New in 1.7

Try **Write → Beat Maker → Auto Producer** with the same idea a few times. The last eight takes in
each genre help the producer favor fresh melodies, chord rhythms, drum patterns and arrangements.
Change the performance with **Laid back**, **Flowing**, **Driving** or **As written** next to **Sounds**.
The player uses 141 additional recordings, and a faster offline mixer keeps the original sample rate
and oversampling. Existing beat plans retain their original playback.

[Hear three hooks from one prompt](docs/audio/Studio%201.7/Same%20prompt.wav) · [Open the full songs, MIDI, performance guide and timing results](docs/PLAYERS.md)

## New in 1.6

Type “full song” in **Write → Beat Maker** or click **Full song** on a take you like. Auto Producer
writes a recurring hook, leaves space for vocals, changes the backing parts in verse two and builds
to a final hook and ending. Click the section names above the waveform to compare them.

[Play Afterglow](docs/audio/Studio%201.6/Afterglow.wav) · [Play Sundown](docs/audio/Studio%201.6/Sundown.wav) · [Open the song guide and editable plans](docs/SONGWRITING.md)

## New in 1.5

Beat Maker now includes 467 recorded performances, 13 instruments and 15 genre drum kits. Try **Write → Beat Maker → All sampled → Generate beat** for a band sound with a real bass player. The default **Studio band** keeps 808s in styles such as trap and drill. Use **Sounds** to try different instruments on an existing beat without rewriting its notes.

[Listen to the same two bars before and after](docs/audio/Studio%201.5/Amber%20-%20Before%20and%20After.wav) · [Compare the kits](docs/audio/Studio%201.5/Kit%20comparison.wav) · [Open the guide and editable demos](docs/SESSION_BAND.md)

## New in 1.4

- **Make a beat** opens a compact generator. Auto Producer compares 12 musical drafts and offers Hook, Space and
  Bounce at one tempo and key. Click **Build song** to arrange your favorite loop without starting over.
- **Beat view** follows the audio with a waveform and an animated two-bar score. Click the waveform to seek
  or a part name to mute it. Use **Timeline** to return, or **Use beat** to add the stereo render.
- **Record → Auto-Match** offers seven new vocal racks and optional enhancement after recording.
  **Auto by role** chooses racks for the performance. **Enhance vocals** uses your current rack selection.
  Both keep the captured audio and give enhancement its own undo step.
- Read the [production notes, listening guide and research](docs/PRODUCTION_NOTES.md). The
  [demo folder](docs/audio/Studio%201.4) includes editable Beat Maker plans and audio rendered by the app.

It covers everything you'd normally open Adobe Audition for on a rap session, and it can still
**export a native Audition session (.sesx)** whenever you want to finish something in Audition.

---

## New in 1.3
- **7 Free Beat Sources + Direct Beat Library Hub (`Beat > Find free beats`):** search 7 zero-API-key free beat catalogs in parallel (**Openverse**, **ccMixter**, **Free Music Archive**, **Internet Archive**, **Audius**, **Incompetech**, **Wikimedia Commons**), filter by licence (*Free for profit* vs *Include non-profit*), click quick genre chips (*Trap*, *Boom Bap*, *Lo-Fi*, *Drill*, *R&B*, *West Coast*, *Afrobeats*, *Dark Piano*, *Chill Guitar*, *Hip-Hop*), stream-preview, load more pages, and either **Download & use in song** or **Add to Beat Library** with automatic `.license.json` credit sidecars.
- **Beat Maker Pro (15 Styles, 6 Built-In Synths, Counter-Melody & 16-Step Sequencer):**
  - Expanded to **15 beat styles** (*Trap*, *Drill*, *Boom Bap*, *Lo-Fi*, *R&B*, *West Coast*, *Afrobeats*, *Rage*, *Detroit*, *Pluggnb*, *Phonk*, *Jersey Club*, *Dark Piano*, *Reggaeton*, *Synthwave*) with **6 new studio synths** (*Grand Piano*, *Rhodes E-Piano*, *Ambient Bell*, *Pluck Arp*, *Rage Supersaw*, *Dark Choir*), a **5th Counter-Melody stem**, **6 song forms** (*Loop*, *Short*, *Full*, *Extended*, *Beat Switch*, *Double Hook*), and **8 one-click Producer Blueprints**.
  - Added **Producer Controls** (*Swing*, *Humanize*, *Drum Punch*, *808 Dirt*, *Space*), per-part mix sliders, **`-8v` / `+8v` octave shift**, an interactive **16-step Drum Sequencer**, **Save to Beat Library**, and automatic timeline section markers (*Intro / Verse / Hook / Bridge / Outro*).
- **Beat Chop & Arrangement Tools (`Beat > Arrange & chop`):** one-click **Vinyl Tape Stop**, **4× Beat Stutter**, **Underwater Filter Sweep**, **Extend / Loop Beat Section**, and **Auto Hook Drops** (automatic 2-beat dropouts before every Hook marker).
- **21 Vocal Presets & Teleprompter Ad-Lib Cues:** 6 new modern ducked-space vocal presets (*Travis/Utopia Dark Space*, *Drake Warm Tape*, *Drill Aggressive Punch*, *Melodic Auto-Tune Sheen*, *Boom Bap Analog Grit*, *R&B Velvet Air*) and inline `(ad-lib)` highlighting + Key/BPM header in the Teleprompter.
- **3 Live Studio Themes & Visual Facelift (`View > Theme` or header Theme button):** switch live between **Glass** (frosted translucent dark studio), **Simplistic** (clean minimal flat UI), and **Detailed** (console bezel depth, hardware screws, and meter grids) with 32 custom retina vector icons, button hover sheen & click ripple animations, animated `StudioMark` logo, animated Studio Coach `ScoreRing`, and a theme-matched animated splash screen.

## New in 1.2
- **Comprehensive Studio Coach (`Ctrl+Shift+C`):** 5-pillar full-song coach (**Writing · Production · Recording · Vocal/Ad-lib/Beat Mixing · Mastering**) with live score deltas, one-click fixes (**Studio Polish**, **Build vocal stack**, **Blend doubles & ad-libs around lead**, **Wire studio sends**), a **Song Builder** blueprint & ad-lib cue generator, and an offline **Ask the Coach** assistant tuned to your song's BPM, key, and beat pocket.
- **Role-Ready Studio Session Templates:** start new songs with pre-wired vocal layouts (*Modern Rap / Trap*, *Melodic Rap / R&B*, *Boom Bap*, *Two-Artist Feature Collab*) including chains, L/R pans, ducked Reverb/Delay buses, and section markers.
- **Ducked Vocal Delay & Reverb (offline + real-time):** echoes and reverb automatically tuck under active words so lyrics stay upfront, then bloom into pauses between bars.
- **Smart Ad-lib & Comping Workflows:** place ad-libs automatically **in lead vocal gaps (call-and-response)** with **Alternate L/R pan**, **Auto-Comp best phrases** across loop takes in Take Coach, **Auto-add delay throws on phrase endings**, and **Make L/R stereo double stack**.
- **Pro Mixer & Delivery Polish:** live per-track stereo meters, group trim buttons (**All Vocals**, **Doubles & Ad-libs**, **Beat**), **Copy/Paste FX chains**, one-click Export delivery presets, and **Performance / Show Mix (no lead vocal)** export.
- **Animated start screen:** the SIB logo assembles itself while the app loads (it opens about 3x faster than before).
- **Four guided stages:** Write · Record · Edit · Mix, each showing only the tools for that step.
- **Beat Maker:** describe a beat in words and get a finished, mixed beat with real instruments (10 styles, loops or
  full songs, 808 glides, a vocal pocket). You can also feed it a beat you love and it makes a new one with the same
  sounds and feel. The offline **Beat Brain** learns your taste from 👍 / 👎.
- **Writing help:** live rhymes while typing, a **Flow checker** with rewrites, and a self-ticking **song checklist**.
- **Vocal Check** with role-aware checks, a score and one-click fixes, a **note-level pitch editor**, and a **De-Clipper**.
- **Song versions**, **VST3 plugins**, **Beat Library** and **Project Manager**.
- Sends are post-fader, and stem exports add up to the mix.

## New in 1.1
- **Lyrics studio:** write in the app. Rhymes light up in colour as you type (end rhymes, internal rhymes, or
  strict perfect rhymes). Every line shows its bar number and syllable count, with flow-density warnings.
  Song templates, `{2}` for 2-bar lines, LRC/TXT import and export, and section markers on the timeline
- **Rhyme finder:** 126,000-word offline dictionary with perfect rhymes, multis and slant rhymes, ranked by how
  common the word is. Click any word in your lyrics to see its rhymes
- **Teleprompter (Ctrl+L):** big-text lyrics that move with the beat while you record. The current line fills like
  karaoke, upcoming lines are shown, it counts you in during the count-in, and it supports full screen on a
  second monitor or tablet plus a mirror mode. **Tap-sync (T)** times each line exactly
- **Ad-lib Creator and Library:**
  - Save any selection as an ad-lib, optionally styled: ad-lib chain, phone, chipmunk, demon, octave stack,
    reverse, stutter, delay throw or big reverb.
  - Search, favourite, preview and insert ad-libs on any track, once or every 1/2/4 bars across a selection.
  - Share packs between artists as zip files. The library starts with generated producer FX: riser, downlifter,
    808 sub drop, impact, reverse swell and laser.
- **Punch in/out:** record only over the selected range, with a 1-bar pre-roll
- **Take Coach:** scores every take out of 100 (level, clipping, noise, timing on the beat, pitch drift, pops,
  esses, breaths), says how to improve the next one, and uses the best take with one click
- **Vocal editing:** strip silence into phrases; align doubles and stacks to the lead (VocAlign-style, phrase by
  phrase); quantize phrases to the grid while keeping some human feel; spectral view with box-select repair
  for coughs, squeaks and buzz
- **Throws and creative edits:**
  - Delay throws, reverb throws and reverse-reverb swells on chosen words (non-destructive).
  - Stutter edits, tape stop and tape start, filter sweeps, and beat drops.
- **Volume automation:** an envelope on every track (the **A** button), drawn right on the timeline
- **Send buses:** a shared Reverb bus and Delay bus with per-track send levels and bus faders, so every vocal sits in the same space
- **Reference track:** load a finished song and A/B it, loudness-matched, with the **REF** button. **Match EQ**
  moves a vocal's tone, or the whole master, toward the reference
- **Analyzer:** live spectrum with peak hold; momentary, short-term and integrated LUFS; peak and phase
  correlation; and a **masking finder** that shows exactly where the beat buries the vocal and how to fix it
- **Beat tools:** transpose the beat to fit your voice, change the beat's tempo without changing its key, and remove vocals from a beat (centre cancel)
- **15 new effects** (46 total, 247 settings): graphic EQ, Match EQ, dynamic EQ (harshness tamer), transient
  shaper, tube compressor, soft clipper, phaser, flanger, tremolo/gate-stutter/auto-pan, vocal enhancer,
  bass & treble, notch, 808/bass enhancer, vocal remover, and wet-only modes for send buses
- **Import Adobe Audition sessions (.sesx):**
  - Brings in tracks, clips, fades, clip gain, volume, pan, mute and solo, plus tempo and markers.
  - Effect racks, the track EQ, the master rack, and sends to reverb/delay buses come across too.
  - Each Audition effect becomes its SIB equivalent with its settings mapped by name.
  - Popular plug-ins (Auto-Tune, FabFilter, Waves, Valhalla, Soothe…) become the matching SIB effect.
  - Effects with no SIB equivalent are kept as bypassed placeholders, and clip effects get their own track.
  - A full import report lists every decision

## What it does

### Record over the beat
- Multitrack timeline: beat track plus as many vocal tracks as you want (Lead, Double, Ad-lib, Hook, Harmony roles)
- One-click recording on the armed track, with a **count-in**, **metronome** locked to the beat's BPM, **input monitoring** and a live input meter
- **Loop recording.** Every pass round the loop becomes a new take stacked on the same track. Right-click > *Use this take* to comp
- Automatic latency compensation plus a manual offset, so takes land on the beat
- Clipping/quiet warnings after each take

### Edit like Audition
- Move, trim and fade clips; snap to the beat grid (Alt = free); drag clips between tracks
- Range select across tracks: cut, copy, paste, delete, **ripple delete**, split, trim to selection, duplicate, nudge
- Unlimited-style undo/redo (60 steps). Edits never overwrite your original recordings
- Markers (Intro/Verse/Hook/Bridge/Outro buttons), loop region, zoom, follow-playhead
- **Process menu** (destructive, like Audition's Waveform editor): amplify, normalize (peak or LUFS), fade in/out,
  silence, reverse, invert, noise print + noise reduction, de-click, de-plosive, de-hum, pitch shift, time stretch,
  and *Apply any FX-rack effect to the selection*
- Bounce track (print effects), instant doubles, duplicate tracks, mixer with faders/pan/mute/solo

### Make vocals sound like the studio
- **SIB Tune** auto-tune: key + scale (12 scales), retune speed, humanize, Flex-Tune, note stickiness, transpose,
  formant/throat, and a **beat-tuning lock** (many beats aren't at A440; SIB measures the real A4 and tunes to it).
  It resynthesises with PSOLA, which keeps the voice's formants natural
- **Breath control:** detects every breath, shows each one on the timeline for review, then reduces, targets or mutes
  them with fades. Timing never changes, so you stay in the pocket
- Noise reduction, hum removal, de-click (mouth noise), de-plosive (P/B pops), noise gate/expander
- Parametric vocal EQ with a live curve, compressor (incl. parallel), de-esser, **Vocal Rider** auto-level, multiband,
  saturation (tape/tube/warm/hard), exciter, lo-fi, telephone, doubler, harmonizer (in-key harmonies), chorus,
  tempo-synced delay (ping-pong, dotted/triplet), reverb (BPM-synced pre-delay), stereo width, limiter
- **11 style chains:** Clean Rap Lead, Hard Auto-Tune (Trap), Melodic Rap, Drill/Aggressive, Boom Bap, Lo-Fi/Phone,
  Ad-libs, Doubles/Stacks, Hook/Chorus, Whisper, Raw. Save your own chains as presets
- A/B button to compare dry against processed instantly, plus a per-track FX bypass

### Auto-Match: SIB listens to the beat
1. **Beat analysis:** key and scale with confidence (plus the next most likely keys), BPM with half/double alternatives,
   beat grid start, real tuning (A4 Hz), loudness (LUFS), how crowded the vocal frequency range is
2. **Vocal analysis:** pitch range, rapped vs sung, sibilance frequency, noise floor, tone balance, level, timing vs the grid
3. **Settings written for you:** SIB Tune key/scale/tuning and style (natural for rap, tighter for melodic, or hard),
   HPF from your lowest note, EQ moves compared with a reference rap-vocal tone and adjusted for how busy the beat is,
   de-esser on *your* sibilance frequency, noise reduction from your noise floor, compressor threshold from your level,
   reverb decay/pre-delay and delay times from the BPM, track volume so the vocal sits at a chosen loudness above
   the beat, **Beat Carve** (sidechain dynamic EQ that dips the beat's 2–4 kHz only while you rap), and an optional
   timing nudge onto the grid
- **Pitch / Key tab:** graph of the notes you rapped/sang against the notes in key, before and after tuning,
  with a key guess from your melody alone ("Use the vocal's key")

### Finish
- Export mixdown to WAV (16/24/32-float), MP3 320, FLAC, for the whole song, the selection or the loop
- Mastering chain: glue compression, tone, width, and limiting to a **LUFS target** (-14 streaming / -9 to -11 loud) with a true-peak ceiling
- Stems, with or without effects
- **Export to Adobe Audition:** writes a `.sesx` multitrack session with every track, clip position, fade, clip gain,
  volume, mute, tempo and marker (plus optional breath markers), and opens it in Audition. Choose processed tracks,
  dry editable clips, or both

---

## Install (Windows 10/11)

**Option A: one click (recommended)**
1. Install **Python 3.11+** from [python.org](https://www.python.org/downloads/) and tick **"Add python.exe to PATH"**.
2. Download this repo (green **Code** button > *Download ZIP*) and unzip it.
3. Double-click **`Install SIB Studio.bat`**. It sets everything up and puts a **SIB Studio Mixer** shortcut on your desktop.
4. Optional, for MP3/M4A beats and MP3 export: run `winget install ffmpeg` in a terminal.

**Option B: standalone .exe (no Python needed)**
- Every push to GitHub builds the app automatically (*Actions* tab > latest run > download **SIB-Studio-Mixer-Windows**),
  and tagging a version (e.g. `v1.0.0`) attaches the zip to a GitHub Release.
- Or build it yourself: double-click `build_exe.bat`. You get `dist\SIB Studio Mixer\SIB Studio Mixer.exe`.
  Zip that folder to share it.

**Option C: from source**
```
pip install -r requirements.txt
python -m sib_studio
```

## Install (macOS 11 Big Sur or newer)

The Mac app has to be built on a Mac: the build packs in that Mac's own Python and Qt.
1. Install **Python 3.10+** from [python.org](https://www.python.org/downloads/macos/) (or `brew install python@3.12`).
2. Copy this project folder to the Mac, open **Terminal** in it, and run `bash build_mac.sh`
   (or `bash build_mac.sh --test` to run the tests first). It takes 5-15 minutes.
3. You get `dist/SIB Studio Mixer.app` and a drag-to-Applications `dist/SIB-Studio-Mixer-<version>-mac-<chip>.dmg`.
4. First launch: click **Allow** when macOS asks for the microphone.
5. Optional, for M4A/AAC beats: `brew install ffmpeg`.

The app is built for the chip of the Mac that builds it (Apple Silicon or Intel). It's signed "ad-hoc", not
by an Apple developer account. On a different Mac, open it the first time with right-click > **Open** > **Open**.

---

## Your first song in 2 minutes
1. **Ctrl+B** to import the beat. SIB analyses it (key, BPM, tuning appear in the toolbar).
2. In **File > Studio settings > Audio**, choose your input and headphones. Use **Check device settings** to verify channel and sample-rate support.
3. Click **●** on *Lead Vocal*, put on headphones, press **R**. You get a 1-bar count-in, then you're recording. **Space** stops.
4. Record doubles and ad-libs on their tracks the same way, or **Track > Make instant double**.
5. Press **Ctrl+M** (Auto-Match), then **Space** to listen. Tweak anything in the **FX Rack**.
6. **Breaths** tab > *Detect* > review > *Apply* (if Auto-Match's automatic breath control isn't enough).
7. **Ctrl+E** to export, or **Ctrl+Shift+A** to export to Audition.

**Writing a new song?** Open the **Lyrics** tab, press *Loop 8* and write while the beat loops. Then
**Ctrl+L** opens the teleprompter, and **R** records with the lyrics scrolling in front of you.

**Coming from Audition?** Use **File > Import Adobe Audition session** (or drag a `.sesx` onto the window).

Full guide: [docs/USER_GUIDE.md](docs/USER_GUIDE.md) · Project handoff: [docs/HANDOFF.md](docs/HANDOFF.md) · Every effect and setting: [docs/EFFECTS_REFERENCE.md](docs/EFFECTS_REFERENCE.md) · **SIB vs Adobe Audition:** [docs/SIB_vs_Adobe_Audition.md](docs/SIB_vs_Adobe_Audition.md)

### Keyboard
`Space` play/stop · `R` record · `L` loop · `S` split · `M` marker · `Del`/`Shift+Del` delete/ripple ·
`Ctrl+X/C/V` · `Ctrl+D` duplicate · `Alt+←/→` nudge · `Ctrl+Z/Y` · `=`/`-`/`F` zoom · `Ctrl+M` Auto-Match ·
`Ctrl+wheel` zoom · `Shift+wheel` scroll · `Shift+drag` on the ruler sets the loop ·
`Ctrl+L` teleprompter · `T` tap-sync lyric line · `Ctrl+Shift+I` import Audition session

---

## Command line (batch processing)
```
python -m sib_studio cli analyze beat.mp3
python -m sib_studio cli mix --beat beat.mp3 --vocal verse1.wav verse2.wav --adlib adlibs.wav ^
       --style "Hard Auto-Tune (Trap)" --out song.wav --stems --audition
python -m sib_studio cli styles
```

## Project files
A project is a folder: `Song.sibproj` (settings) + `Audio\` (every recording and edit as WAV) + `Exports\` + `Audition\`.
Originals are never modified; each edit writes a new file, which is what makes undo safe.

## Code layout
```
sib_studio/
  core/            audio engine (no GUI): dsp, analysis, pitch (YIN + PSOLA tune), breath, effects registry,
                   presets, project model + undo + editing, automatch, audition (.sesx export),
                   audition_import (.sesx import), lyrics (rhymes/syllables/LRC), adlibs, vocal_edit, coach, cli
  data/            CMU pronouncing dictionary + word frequency list (offline rhymes)
  gui/             PySide6 interface: main_window + features, timeline, fx_panel, panels, lyrics_panel,
                   teleprompter, tool_panels (coach, ad-libs, analyzer, spectral), dialogs, audio_engine
tests/             engine tests on synthetic audio (python -m pytest -q tests)
```

## Credits
- **Red Eyes (Tevin Dahl)** and **Blue Eyes (Erik Lewis)**: creators
- Built with numpy, SciPy, PySide6 (Qt), sounddevice (PortAudio) and soundfile (libsndfile)
- Rhymes and syllables: the CMU Pronouncing Dictionary (Carnegie Mellon University, BSD-style licence, see
  `sib_studio/data/CMUDICT_LICENSE.txt`). Word commonness: FrequencyWords by Hermit Dave (OpenSubtitles 2018),
  CC BY-SA 4.0, see `sib_studio/data/WORD_FREQ_LICENSE.txt`
- `.sesx` layout modelled on Audition CC sessions as documented by the open-source
  [audition-ses-to-sesx-converter](https://github.com/outhud/audition-ses-to-sesx-converter) (MIT)
- Starting settings are based on published hip-hop mixing practice (iZotope, Sage Audio, MusicRadar, Antares, Sound On Sound guides on
  rap vocal chains, de-essing, breath control and pitch correction)
