# SIB Studio Mixer 1.4 · Production notes

For the recorded instruments, genre kits and 1.5 listening examples, see [Beat Maker 1.5](SESSION_BAND.md).

## Listen and try an edit

These examples came from Auto Producer with the built-in instruments. Each link in the last column opens the matching note and mix settings. To change the music, use **Beat Maker → Open** and select the `.sibbeat.json` file in [the demo folder](audio/Studio%201.4). The audio files are 24-bit stereo at 44.1 kHz.

| Listen | Style | Key and tempo | Try this | Plan |
| --- | --- | --- | --- | --- |
| [Nightshift](audio/Studio%201.4/Nightshift.wav) | Trap | F♯ minor, 142 BPM | Mute the bell melody and rap over the gaps | [8 bars](audio/Studio%201.4/Nightshift.sibbeat.json) |
| [Amber](audio/Studio%201.4/Amber.wav) | Boom bap | D minor, 92 BPM | Solo the finger bass and drums together | [8 bars](audio/Studio%201.4/Amber.sibbeat.json) |
| [Haze](audio/Studio%201.4/Haze.wav) | R&B | E♭ major, 78 BPM | Sing a harmony against the nylon pluck | [8 bars](audio/Studio%201.4/Haze.sibbeat.json) |
| [Rebound](audio/Studio%201.4/Rebound.wav) | Drill | G minor, 142 BPM | Edit the hat rolls in the last bar | [8 bars](audio/Studio%201.4/Rebound.sibbeat.json) |
| [Nightshift · full song](audio/Studio%201.4/Nightshift%20-%20Full.flac) | Trap | F♯ minor, 142 BPM | Compare the drum pattern and melody in the verse and hook | [64 bars](audio/Studio%201.4/Nightshift%20-%20Full.sibbeat.json) |

The full mix runs 1 minute 51 seconds. SIB measured approximately −11.3 LUFS integrated and −1.4 dBTP on the rendered master. The four loops measured between −12.4 and −10.7 LUFS. The measurements describe the renders and do not rate the music.

## Make a beat and record

1. Pick **Make a beat** on the start card, or open **Write → Beat Maker**. Try “dark trap with bells, 808s, 142 BPM in F# minor”. Presets fill the form. Explicit controls take priority over words in the prompt. **Surprise** resets the preset choices.
2. Leave **Auto Producer** checked to compare three takes. It writes 12 note plans locally and renders the first choice. **Hook** favors a recognizable phrase, **Space** makes shorter replies to leave room for a voice, and **Bounce** accents pickups over a shorter bass. The takes share the style, key and tempo. A new take renders the first time you select it. Start with the four-bar loop for the quickest comparison.
3. **Spacebar** plays or pauses the open Beat view. Click the waveform to seek, a part name to mute it, or a section to hear it. **Loop** repeats the selected section. **Timeline** returns to the song without inserting the preview. Choose **Beat view** to bring the preview back.
4. Expand **Edit chords and mix** for part levels, solo, octave, sounds, and rerolls. Use **Drum sequencer and rolls** to edit kicks, hats, velocity and rolls across the phrase. On compatible songs, **Hooks only** keeps the verses intact. The piano roll edits pitches and durations. The song arrangement lets you change the lengths and parts of sections.
5. **Build song** uses the chosen pattern and sound choices for a short arrangement or a full song. A verse uses its lighter groove. The second half of a hook has a percussion pickup and a lower melody answer. Use **Save → Save .sibbeat** to keep an editable copy before trying a new prompt. A plan stores the selected take. Other candidates live only in the window.
6. **Use beat** adds the stereo render. **Add to song → As stems** separates the parts with a common trim. They leave mixing headroom. Only the stereo render contains the final master compression, clipping and limiting. In exported packs, play the numbered parts together or the full mix by itself. MIDI carries the notes of the full arrangement including muted parts.
7. In **Record → Auto-Match**, choose a vocal lane and arm it. Check **Enhance after recording** to process the recorded lane after stopping. Wear headphones. Press **R** to start recording and again to stop. The option starts off each time you open the app. It also covers punches and multiple recorded lanes. If the input clips, lower the mic gain and redo the take.
8. For existing tracks, choose **Auto by role** to select fresh racks from the performance and track roles. Or pick a particular rack and click **Enhance vocals**. Selecting a studio rack checks **Selected track only**. A rack replaces that track’s insert chain. **Keep existing effects** adapts settings in the current chain. **Ctrl+Z** undoes the enhancement separately from the recording. Use **FX Rack** to adjust individual effects.

[See the Beat view](screenshots/Studio-1.4-Beat.png) · [See the recording controls](screenshots/Studio-1.4-Recording.png)

## Pick a vocal sound

| Rack | Best starting point | What to listen for |
| --- | --- | --- |
| Lead / Rap focus | Verses and fast bars | Forward consonants, minimal room, no automatic pitch correction |
| Lead / Silky singing | Sung verses and melodic rap | Gentler compression and tuning with a ducked dotted echo |
| Hook / Wide chorus | Main hook | Doubled width with a defined center |
| Backing / Tight double | A second performance of the lead | Less bass and presence, short ambience and a stereo double |
| Backing / Airy harmony | Sung harmony, sustained pads | Four detuned voices and a longer reverb that recedes during words |
| Backing / Low octave | Low reinforcing layer | Octave and formant shift, with echo behind the lead |
| Ad-lib / Radio echo | Call and response | Filtered, saturated voice with quarter-note repeats |

For a deliberate effect, select hard pitch correction under **Tuning, level and timing**. In automatic mode the studio racks wait for a beat or manual key before pitching unaccompanied takes. Manually set the key if the imported instrumental has ambiguous harmony or the tempo detector finds half-time. Generated keys are carried into the session and linked to the underlying beat files.

## Why these changes

The review found a first-number tempo parser that missed BPM after “808”, bass falling back to a pad on machines without optional instruments, repeated motifs clashing with chord changes, and loop renders with an extra 2.5 seconds of tail. It also found vocal fitting based on only the first beat lane and a fixed guess for the gain of the vocal effects. The following production sources informed the changes. All thresholds and scoring weights are SIB design decisions.

- **Pulse and groove.** [Ableton's groove guide](https://www.ableton.com/en/live-manual/12/using-grooves/) distinguishes timing changes from velocity changes. SIB keeps the kick on the grid and moves lighter percussion and backbeats separately. The same timing drives the score, audio and MIDI onsets.
- **Trap and drill.** [Lex Luger's production walkthrough](https://blog.native-instruments.com/watch-lex-luger-build-a-cinematic-trap-beat-with-maschine/) demonstrates triplet hats and pattern changes. [MusicRadar's drill breakdown](https://www.musicradar.com/news/the-beginners-guide-to-drill) describes the sparse hats, offbeat snares and bass slides that distinguish drill. SIB varies pickups, protects the backbeat, and puts slides on later accents so the bass root establishes each chord.
- **Hook writing.** [Ableton on melodic motion](https://learningmusic.ableton.com/make-melodies/love-will-tear-us-apart.html) discusses contrasting steps and leaps. The candidate ranking considers pitch span, repeated notes, short moves, large jumps, variation in the kicks and phrase occupancy. It scores notes before audio rendering. It cannot predict whether a particular artist will like a phrase.
- **Arrangement.** [Ableton on song structure](https://learningmusic.ableton.com/song-structure/song-structure.html) and [Native Instruments on developing a beat into a song](https://blog.native-instruments.com/music-essentials-bundle/) informed the section lengths, layer entrances and drum breaks. [TSB's production session](https://blog.native-instruments.com/sketches-tsb/) informed the supporting counter-line and contrast between texture and lead.
- **Low end.** [iZotope on 808s](https://izotope.com/community/blog/how-to-mix-808s), [kick and bass separation](https://izotope.com/community/blog/how-to-mix-kick-and-bass), and [Sound On Sound's bass examples](https://www.soundonsound.com/techniques/mixing-bass-media) cover competing fundamentals, upper harmonics and balance. SIB limits the bass root register, varies note lengths, adds harmonic color, and briefly ducks the bass when the kick hits. Listen in mono and on small speakers as well as headphones.
- **Voice placement.** [iZotope's rap vocal walkthrough](https://www.izotope.com/community/blog/how-to-mix-rap-vocals) and [Sound On Sound on vocal production](https://www.soundonsound.com/techniques/vocal-production) informed the rider, compressor, de-esser and supporting layers. The new racks use an adaptive input trim and do less noise reduction when the evidence for background noise is weak.
- **Depth.** [iZotope's reverb guide](https://izotope.com/community/blog/what-is-reverb) informed ducking and timing space around the words. Relative to the main voice, SIB attenuates doubles, harmonies and ad-libs, takes more bottom end out, and varies width and pre-delay.
- **Level verification.** [ITU-R BS.1770](https://www.itu.int/rec/R-REC-BS.1770/en) provides the measurement framework for programme loudness and true peaks. SIB uses its own loudness estimator and checks the generated master with 4× oversampling, attenuating as needed for a −1.4 dBTP ceiling. The target and margin are production choices. This is not certification of a broadcast meter.

## Scope and limitations

- The generator is a local arrangement and synthesis engine. It parses a supported vocabulary of genres, moods, tempo, key and instruments. It does not send a recording or prompt to a music service. Automatic drafts use built-in instruments, with optional reference samples. The manual sound menu also supports installed banks and plugins.
- Save audio alongside plans that use a reference kit or external instruments. The plan contains no reference samples or third-party instruments. The built-in fallback can sound different.
- Vocal fitting uses unmuted beat clips with their pan and fader settings, before beat inserts, sends and master effects. The fader estimate measures a representative processed passage of up to six seconds. Very short takes and third-party racks can retain the original fader. Check the full mix after automation and sends.
- Vocal processing is track-wide. A new punch on the same lane can change how earlier clips on that lane sound. Keep intentionally different performances on separate tracks. Previously printed effects are already in the recorded file.
- The original performance, recording space, mic and headphone bleed affect the result. Noise reduction, tuning and level matching cannot fully restore a clipped recording or remove every room reflection. Use the comparison and bypass controls before export.
