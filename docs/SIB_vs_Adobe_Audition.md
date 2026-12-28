# SIB Studio Mixer vs Adobe Audition

*SIB Studio Mixer 1.2 · written 22 November 2026*

This writeup explains what SIB Studio Mixer is and everything it can do. It also gives an honest comparison with Adobe Audition: where SIB goes further, where the two are even, and where Audition is still ahead.

[Effect-by-effect audit and upgrade order](#10-effect-by-effect-audit)

---

## 1. The short answer

**Adobe Audition is a general-purpose audio editor.** It's built for podcasts, radio, film and video sound, restoration and mastering. It's very deep, but it knows nothing about rap. You bring the knowledge: what key the beat is in, how to tune a voice to it, which EQ and compression a rap vocal needs, and how loud the vocal should sit against the beat.

**SIB Studio Mixer is built for one job: making a rap song over a beat**, from the first written line to the finished master. It has that knowledge built in:
- It listens to the beat and works out the key, tempo and real tuning.
- It sets up the whole vocal chain for you.
- It helps you write, record, judge and fix your takes.
- It can even make the beat.

So the honest summary:
- **SIB does a lot that Audition can't:** writing, beat making, automatic matching to the beat, coaching and checking.
- **Audition does a lot that SIB doesn't:** video, surround sound, deep restoration, and automation for any setting. (Since 2026-11-22 SIB also has real-time effects.)
- **For a rap vocal session, SIB gets you to a finished song in far fewer steps.**
- **They work together:** SIB reads and writes Audition sessions, so you can move a song across at any point.

---

## 2. Who each program is for

| | SIB Studio Mixer | Adobe Audition |
|---|---|---|
| Built for | Rappers and small studios recording vocals over pre-made beats | Audio professionals: podcast, broadcast, film/video post-production, restoration, mastering |
| Knows about | Keys, scales, BPM, bars, 808s, rap vocal tone, flows and rhymes | Waveforms, spectra, loudness standards, dialogue, video timelines |
| Learning curve | Guided: four stages (Write, Record, Edit, Mix) and a self-ticking song checklist | Steep: a pro tool that assumes you know audio engineering |
| Platform | Windows 10/11 | Windows and macOS |
| Cost | Free. You own it, it runs offline, and no account is needed | Monthly or yearly Adobe Creative Cloud subscription |
| Internet | Never needed (the optional first-time downloads are the only exception) | Needed for sign-in and licence checks |

---

## 3. At a glance

✅ = has it · ◐ = partly, or it can be done by hand · ❌ = doesn't have it

| Feature | SIB | Audition |
|---|:-:|:-:|
| Multitrack recording and editing | ✅ | ✅ |
| Detect the beat's key, scale, BPM and real tuning (A4) | ✅ | ❌ |
| One click to set up every vocal to match the beat (**Auto-Match**) | ✅ | ❌ |
| Auto-tune that follows the beat's key automatically | ✅ | ◐ (you set the key by hand) |
| Tuning reference beyond A440 | ✅ (automatically measured from the beat) | ✅ (manual calibration) |
| Note-by-note pitch editor | ✅ | ◐ (a pitch curve you redraw) |
| Breath detection and control | ✅ | ❌ (by hand) |
| Align doubles to the lead | ✅ | ◐ (Automatic Speech Alignment, made for dialogue) |
| Quantize vocal phrases to the beat grid | ✅ | ❌ |
| Rap vocal style chains (Trap, Drill, Boom Bap, Melodic…) | ✅ (11) | ❌ (general presets) |
| Sidechain EQ that carves the beat only while you rap (**Beat Carve**) | ✅ | ◐ (can be built by hand with sidechain effects) |
| Masking finder (where the beat buries the vocal) | ✅ | ❌ |
| Loudness-matched reference track A/B | ✅ | ❌ |
| Match EQ to a reference | ✅ | ❌ (matches loudness, not tone) |
| Vocal Check: score out of 100 with one-click fixes | ✅ | ❌ |
| Take Coach: scores every take | ✅ | ❌ |
| Lyrics editor with rhyme colouring, bar and syllable counts | ✅ | ❌ |
| 126,000-word rhyme dictionary, live rhymes while typing | ✅ | ❌ |
| Flow checker with suggested rewrites | ✅ | ❌ |
| Teleprompter that scrolls with the beat | ✅ | ❌ |
| Beat Maker (describe a beat, get a mixed beat) | ✅ | ❌ |
| MIDI export of generated beats | ✅ | ❌ (no MIDI at all) |
| Ad-lib creator and shareable ad-lib library | ✅ | ❌ |
| Delay and reverb throws on chosen words | ✅ | ◐ (by hand with automation) |
| Song checklist that ticks itself off | ✅ | ❌ |
| Streaming delivery check | ✅ | ◐ (loudness meters; you interpret them) |
| Song versions / snapshots | ✅ | ❌ (save copies by hand) |
| VST3 plugins | ✅ | ✅ (plus VST2, and AU on Mac) |
| Effects heard while you play | ✅ (eligible inserts run live, prepared inserts update after rendering) | ✅ (supports real-time racks and pre-rendering) |
| Automation of any setting | ◐ (volume only) | ✅ |
| Spectral editing | ◐ (box-select repair) | ✅ (spot healing brush, lasso, many tools) |
| DeReverb | ✅ (prepared insert with focus and removed-signal audition) | ✅ |
| Sound Remover and Essential Sound panel | ❌ | ✅ |
| Video, surround (5.1), CD burning, batch GUI | ❌ | ✅ |
| Read and write Audition sessions (.sesx) | ✅ | ✅ (native) |

---

## 4. What SIB can do that Audition can't

### 4.1 It listens to the beat and sets everything up (Auto-Match)

This is SIB's main feature, and nothing in Audition comes close. You press **Auto-Match** (Ctrl+M) and SIB does three things.

**1. It analyses the beat:**
- key and scale, with a confidence score and the next most likely keys
- BPM, with half- and double-time options
- where the beat grid starts
- the beat's **real tuning**: many beats aren't at A440, and SIB measures the actual A4 frequency
- the beat's loudness, and how crowded the vocal frequency range is

**2. It analyses your vocals:**
- your pitch range, and whether you're rapping or singing
- the frequency of your esses
- your background noise level and your tone balance
- your level, and your timing against the grid

**3. It writes the settings for you:**
- auto-tune key, scale and tuning
- a high-pass filter set from your lowest note
- EQ moves compared with a reference rap-vocal tone and adjusted for how busy the beat is
- a de-esser on *your* sibilance frequency
- noise reduction from your noise floor
- compressor threshold from your level
- delay times and reverb pre-delay from the BPM
- track volumes so the vocal sits at the right loudness above the beat
- optionally, a timing nudge onto the grid

It also adds **Beat Carve**, a sidechain dynamic EQ that dips the beat's 2–4 kHz range only while you're rapping, so the words cut through without the beat sounding thinner the rest of the time.

**In Audition**, every one of those is a manual decision. You'd need a separate tool (or your ear) to find the key and tempo, then type them into the pitch corrector, then build and tune the chain by hand. Audition has no idea that a beat might be tuned to 432 Hz or 446 Hz. SIB tunes your voice to the beat's *actual* pitch, so the hook doesn't sound slightly sour against the melody.

Every setting stays open afterwards, so Auto-Match is a starting point you can change, not a black box.

### 4.2 Writing tools: lyrics, rhymes, flow and teleprompter

Audition has no writing tools. SIB has a full writing studio built in:
- **Lyrics editor.** Rhymes light up in colour as you type (end rhymes, internal rhymes, or strict perfect rhymes). Every line shows its bar number and syllable count, with warnings when a bar is too crowded. It includes song templates, `{2}` for two-bar lines, and LRC/TXT import and export. Section markers (Intro, Verse, Hook…) appear on the timeline.
- **Rhyme finder.** An offline 126,000-word dictionary with perfect rhymes, multi-syllable rhymes and slant rhymes, ranked by how common the word is. A live rhyme strip sits under the lyrics, and Tab inserts the top word. Click any word to see its rhymes.
- **Ideas tab.** Theme-matched rhymes, a word bank, line sketches and a Concept box.
- **🌊 Flow checker.** Squiggly underlines on lines that break the bar: crowded or empty bars, stress pile-ups, dangling endings, a broken rhyme scheme, or lines too fast for the BPM. Each one comes with rewrites you can insert. It also marks the alliteration and internal rhymes that work.
- **Teleprompter (Ctrl+L).** Big-text lyrics that move with the beat while you record. The current line fills like karaoke, the next lines are shown, and it counts you in. It runs full screen on a second monitor or tablet, and has a mirror mode for a booth reflector. **Tap-sync (T)** times each line exactly.
- **Loop 4/8/16 bars for writing**, so the beat cycles while you write.

### 4.3 Beat Maker

Audition can't make music; it has no MIDI and no instruments. SIB's Beat Maker:
- **Make a beat from a description.** Type something like "dark trap with bells and hard 808s, 140 bpm, F minor" and get a finished, mixed beat played by real sampled instruments (the MuseScore General library is built in).
- **10 styles:** Trap, Drill, Boom Bap, Lo-fi, R&B, West Coast, Phonk, Afrobeats, Jersey Club and Pop Rap.
- **Loops or full songs.** A 4-bar loop, or a ~2-minute arrangement with intro, hooks, verses, outro, drum drops, risers and filtered sections.
- **Remake one part at a time.** Drums, 808, chords and melody each have their own sound picker, a 🎲 re-roll and an on/off switch.
- **"Leave room for vocals"** carves a 1–4 kHz pocket for your voice. Beats come out mastered to about -11 LUFS.
- **"Sound like a beat you love."** Load a beat and SIB reads its tempo, key, swing, drum pattern, 808 and chords, and cuts out its drum sounds. It then writes a new beat with that feel and those sounds (only use beats you have the rights to).
- **Beat Brain.** 👍 / 👎 teach it your taste, offline, on your PC.
- **Export:** WAV or **MIDI** to finish in FL Studio or Ableton, or add to the song as one track or four stems.

### 4.4 Coaching and checking: SIB tells you what's wrong

Audition gives you meters and graphs, but it doesn't judge anything. SIB does:
- **Vocal Check.** It listens to a vocal next to the beat like an engineer would, and scores it out of 100. It checks:
  - clipping and level
  - background noise and hum
  - timing against the grid, and untuned melody
  - mud, presence and air compared with a finished rap vocal
  - the beat covering the vocal's 2–5 kHz range
  - level against the beat, uneven dynamics, harsh esses, and dryness

  Every tip has a one-click fix, and *Fix all* does them all (undoable).
- **Take Coach.** Scores every take out of 100 (level, clipping, noise, timing on the beat, pitch drift, pops, esses, breaths), says how to improve the next one, and switches to the best take with one click.
- **Song checklist.** 20 steps from beat to master. It ticks itself off as you work, shows the next step with why and how, and its button opens the right tool.
- **Masking finder** (in the Analyzer). Shows exactly where the beat buries the vocal, and how to fix it.
- **Delivery check.** Explains in plain words what Spotify, Apple Music and other services will do to your export: how much they'll turn it down, and whether peaks will distort after encoding.

### 4.5 Vocal tools built for rap

- **SIB Tune.** Auto-tune with key and scale (12 scales), retune speed, humanize, Flex-Tune, note stickiness, transpose, formant/throat control, and the beat-tuning lock. It uses PSOLA resynthesis, which keeps the voice natural. One-click styles go from Natural to Robot.
- **Note-level pitch editor.** Drag notes, snap them to the key, and shape pitch drift and vibrato per note. A graph shows your notes against the notes in key, before and after tuning. Audition's Manual Pitch Correction is a curve you redraw by hand, not a set of notes.
- **Breath control.** Finds every breath and marks it on the timeline for review. It then turns breaths down, sets them to a target level, or mutes them with fades, and timing never changes. Audition has nothing dedicated to this; breaths are edited by hand.
- **Align to lead.** Tightens doubles and stacks to the lead, phrase by phrase (VocAlign-style). Audition's Automatic Speech Alignment is the nearest match, but it's made for dialogue replacement.
- **Quantize phrases** to the beat grid while keeping some human feel. Audition has no musical grid quantize for audio.
- **Strip silence** into phrases, and **instant doubles**.
- **Throws:** delay throws, reverb throws and reverse-reverb swells on chosen words. They're non-destructive, so you can move or remove them.
- **Creative edits:** stutter (1/16 and 1/8), tape stop and tape start, filter sweeps, and beat drops.
- **Ad-lib creator and library.** Save any selection as an ad-lib, optionally styled (ad-lib chain, phone, chipmunk, demon, octave stack, reverse, stutter, throw, big reverb). Insert it once or every 1/2/4 bars. Share packs between artists as zip files. It starts with generated producer FX: riser, downlifter, 808 sub drop, impact, reverse swell and laser.
- **11 style chains:** Clean Rap Lead, Hard Auto-Tune (Trap), Melodic Rap, Drill/Aggressive, Boom Bap, Lo-Fi/Phone, Ad-libs, Doubles/Stacks, Hook/Chorus, Whisper and Raw. Save your own as presets.

### 4.6 Mixing against real songs

- **Reference track.** Load a finished song and A/B it with the **REF** button. The levels are matched, so the louder one doesn't fool your ears.
- **Match EQ.** Moves a vocal's tone, or the whole master, toward the reference. Audition can match *loudness* but not *tone*.
- **Beat tools:**
  - transpose the beat to fit your voice
  - change the beat's tempo without changing its key
  - remove vocals from a beat by centre cancel (Audition's Center Channel Extractor does a similar job)

### 4.7 Projects and safety

- **Song versions.** Ctrl+Alt+S saves a named snapshot, and every export saves one automatically. You can restore any version, and the restore itself can be undone.
- **Your recordings are never overwritten.** Every edit writes a new file, which is what makes undo safe.
- **Project Manager and Beat Library.** Browse every song and beat with its BPM, key, length and a preview.
- **Command line:** batch analyse beats, or mix a whole song from files with one command.

### 4.8 Speed where it counts (new on 22 Nov 2026)

- **Changes while you play.** Turn any knob during playback and you hear the change in about a second, even with 14 effects stacked on a 3-minute vocal (it used to take 48 s).
- **Play starts at once.** Press Play on a song you just opened and it starts in about 2 seconds (it used to wait about 90 s for every track to render).
- **Faster export.** Tracks render in parallel, so a 3-minute song with 4 vocals exports in 86 s instead of 163 s.

---

## 5. Where Audition is still ahead

SIB isn't a replacement for everything Audition does. If you need any of these, Audition is the better tool.

| Area | Audition | SIB today |
|---|---|---|
| **Real-time effects** | Every effect is heard instantly as you turn it, with plugin delay compensation | Since 2026-11-22, most effects run live (LIVE) and changes are heard in about 40 ms. Noise Reduction, De-Click, Breath Control and SIB Tune on a track still render first (a preview arrives in about 1 s) |
| **Automation** | Automate any setting of any effect, on lanes, with curves | Volume automation only |
| **Restoration** | Spectral display with spot healing brush and lasso; Sound Remover, DeReverb, DeNoise, adaptive noise reduction, a full diagnostics suite | Noise reduction (noise print), DeReverb, de-click, de-plosive, de-hum, De-Clipper, and box-select spectral repair |
| **Recording many inputs at once** | Multichannel recording from many inputs | Since 2026-11-22, a producer plus 2 singers record at once, each with their own mic, headphones (jack, USB or Bluetooth at once) and live effects |
| **Video and post-production** | Video track, Premiere Pro Dynamic Link, dialogue tools, Essential Sound panel, auto-ducking, Remix (fit music to a length) | None |
| **Formats and delivery** | Surround 5.1, CD burning, a batch processing window, many file formats | Stereo; WAV, MP3 and FLAC export (MP3 needs ffmpeg); batch via command line only |
| **Plugins** | VST, VST3, and AU on Mac | VST3 only |
| **Platform and support** | Windows and Mac, years of polish, Adobe support, tutorials everywhere | Windows only, new, supported by you two |
| **Generators** | Tones, noise, text-to-speech | Producer FX in the ad-lib library, plus the Beat Maker |

**Bottom line on this section:** for podcasts, video, surround, or deep restoration of damaged audio, use Audition. For making a rap song, SIB covers the work and adds a lot Audition doesn't.

---

## 6. What both do

They're on par for the everyday basics of a vocal session:
- **Recording:** multitrack timeline, count-in, metronome, input monitoring, punch in/out, loop recording with takes, latency compensation.
- **Editing:** move, trim, fade and split clips; range editing with cut, copy, paste, ripple delete and duplicate; snap; markers; zoom.
- **Destructive edits** (like Audition's Waveform editor): amplify, normalize (peak or LUFS), fades, silence, reverse, invert, pitch shift, time stretch, and applying any effect to a selection.
- **Effects** (SIB has 47 built-in, plus VST3 plugins):
  - **EQ & Filter:** parametric, graphic, dynamic EQ, notch
  - **Dynamics:** compressors (including tube and parallel), multiband, gate/expander, limiter, transient shaper, Vocal Rider
  - **Color:** saturation, exciter, lo-fi, telephone
  - **Pitch & space:** doubler, harmonizer, chorus, phaser, flanger, tremolo, tempo-synced delay, reverb, stereo width
- **Mixing and finishing:** mixer with faders, pan, mute and solo; send buses; bounce/print effects; a mastering chain with a LUFS target and true-peak ceiling; stem export; an analyzer with LUFS, peak and phase correlation.

---

## 7. Using them together

You don't have to choose:
- **Audition → SIB.** *File > Import Adobe Audition session* (or drag a `.sesx` onto the window) brings in:
  - tracks, clips, fades, clip gain, volume, pan, mute and solo
  - tempo and markers
  - effect racks, the track EQ, the master rack, and reverb/delay sends

  Each Audition effect becomes its SIB equivalent with its settings mapped. Popular plugins (Auto-Tune, FabFilter, Waves, Valhalla, Soothe…) become the matching SIB effect, and anything without an equivalent is kept as a bypassed placeholder. An import report lists every decision. (It reads multitrack sessions from Audition CC 2015 onward.)
- **SIB → Audition.** *Export to Adobe Audition* (Ctrl+Shift+A) writes a `.sesx` with every track, clip position, fade, clip gain, volume, mute, tempo and marker. It can also add a marker at every breath. You choose processed tracks, dry editable clips, or both, and it opens the session in Audition.

A typical split is to write, record, Auto-Match and rough-mix in SIB, then send the session to Audition if an engineer wants to finish it there.

---

## 8. The same session in both programs

**Recording a verse, double and ad-libs over a beat, and exporting a finished song:**

| Step | Adobe Audition | SIB Studio Mixer |
|---|---|---|
| Find the beat's key and BPM | Use another tool or your ear, then type them in | Automatic on import (shown in the toolbar) |
| Write the verse | In another app | Lyrics tab: rhymes, bar counts, flow checker, loop 8 bars |
| Read lyrics while recording | Phone or paper | Teleprompter scrolls with the beat |
| Record takes | Arm, record, comp by hand | Same, plus Take Coach scores each take and picks the best |
| Tune to the key | Add Automatic Pitch Correction, set key and scale by hand, guess the tuning | Auto-Match sets key, scale and the beat's real tuning |
| Clean breaths | Find and turn down each one by hand | Breaths tab: detect, review, apply |
| Tighten the double | Edit by hand or Automatic Speech Alignment | Align to lead (one click) |
| Build the vocal chain | Choose and tune every effect yourself | Auto-Match writes the chain from your voice and the beat; or pick a style chain |
| Make room in the beat | Sidechain routing and EQ by hand | Beat Carve (automatic) and the masking finder |
| Check the mix | Your ears and meters | Vocal Check score with one-click fixes, reference A/B, Match EQ |
| Master and export | Mastering effects and meters | Mastering chain to a LUFS target, delivery check, export, and an automatic version snapshot |

---

## 9. Final verdict

| If you want to… | Use |
|---|---|
| Write, record and mix a rap song over a beat, quickly | **SIB** |
| Get your vocal matched to the beat without knowing engineering | **SIB** |
| Write lyrics with rhyme and flow help, and read them while recording | **SIB** |
| Make a beat from a description | **SIB** |
| Get told what's wrong with a take or a mix, with fixes | **SIB** |
| Work without a subscription or internet | **SIB** |
| Edit podcasts or dialogue, or work with video | Audition |
| Repair badly damaged audio (spectral healing, de-reverb) | Audition |
| Automate any effect setting, or hear every change instantly | Audition |
| Mix in surround or burn CDs | Audition |
| Finish a SIB song with an engineer who uses Audition | **Both** (.sesx export) |

**In one sentence:** Audition is a powerful general audio workstation that leaves the rap-specific decisions to you, while SIB Studio Mixer makes those decisions, helps you write and judge the music, and still hands the song to Audition when you need to.

---

*Comparison based on SIB Studio Mixer 1.2 and Adobe Audition's published feature set. Adobe and Audition are trademarks of Adobe Inc.; SIB Studio Mixer is not affiliated with Adobe.*

## 10. Effect-by-effect audit

The audit covers all 48 SIB rack entries as of November 23, 2026. It compares SIB's source and signal tests with Adobe's published controls. Audition output still needs a head-to-head listening test. **Live** means eligible for SIB's track engine in real-time mode. Inserts before a prepared processor can also be prepared so the chain stays in order. **Prepared** means SIB renders the insert ahead of playback. [SIB effect registry](../sib_studio/core/effects.py) · [SIB live rack](../sib_studio/core/realtime.py)

### Restoration

Audition gives an engineer more control over what to remove and lets them preview or review the result at the repair stage. SIB's best additions would make its existing automatic repair decisions easy to check before expanding the number of processors. [Adobe restoration effects](https://helpx.adobe.com/audition/desktop/effects-reference/noise-reduction-restoration-effects.html) · [Adobe Diagnostics](https://helpx.adobe.com/audition/desktop/effects-reference/diagnostics-effects-waveform-editor-only.html)

| SIB effect | Route | Closest Audition tool | Upgrade worth making |
|---|---|---|---|
| Noise Reduction | Prepared | Noise Reduction and DeNoise | Supports a captured noise print and removed-signal audition. Reusable profiles and FFT detail controls remain open. |
| Adaptive Noise Reduction | Prepared | Adaptive Noise Reduction | SIB learns from quieter frames in a rolling window and exposes a maximum cut, tracking window, and removed-signal audition. Adobe documents real-time processing for its adaptive effect. [Adobe restoration effects](https://helpx.adobe.com/audition/desktop/effects-reference/noise-reduction-restoration-effects.html) |
| DeReverb | Prepared | DeReverb | Both have amount, frequency focus, and output level controls. SIB adds a room-decay setting and a removed-signal audition for the insert. [Adobe DeReverb controls](https://helpx.adobe.com/audition/desktop/effects-reference/noise-reduction-restoration-effects.html) |
| Hum Remover | Live | DeHummer | Add a mains-frequency finder, a narrow manual frequency offset, and level controls for harmonics. Keep the fast 50/60 Hz choice. |
| De-Click | Prepared | Automatic Click Remover, Diagnostics DeClicker | Repair review shows click candidates per channel with a waveform and original, repaired, and difference audition. Apply any checked subset. |
| De-Clipper | Prepared | Diagnostics DeClipper | Repair review marks flat-topped peaks, shows reconstructed levels, and offers two spline modes and optional clip headroom. The rack uses the improved plateau detector. |
| De-Plosive | Live | Spectral repair and a targeted low-frequency cut | Keep the automatic P/B detector. Expose the detected regions and a removed-signal audition so users can distinguish a mic pop from a bassy delivery. |
| Breath Control | Prepared | Clip gain, spectral selection, Delete Silence for related edits | Keep speech-specific detection and the reviewed breath regions. Link review edits to the rack so a corrected detection survives subsequent changes. |

### Pitch and stacking

Audition documents automatic and manual pitch correction, FFT size, selectable analysis channel, A4 calibration, and a correction meter. SIB already derives key and tuning from the beat, supports humanize and formant controls, and offers a separate microphone tuner. A correction meter and a clearer live-versus-print preview would help performers hear how much the tuning changes their delivery. [Adobe time and pitch effects](https://helpx.adobe.com/audition/desktop/effects-reference/time-pitch-manipulation-effects.html) · [Adobe modulation effects](https://helpx.adobe.com/audition/desktop/effects-reference/modulation-effects.html)

| SIB effect | Route | Closest Audition tool | Upgrade worth making |
|---|---|---|---|
| SIB Tune | Prepared, with separate live mic variant | Automatic and Manual Pitch Correction | Add a cents-corrected meter and voiced-confidence readout. Test sustained notes, slides, and consonants through both tracking and export. |
| Harmonizer | Prepared | Pitch-shifted copies plus manual pitch correction | Keep beat-key-aware scale degrees. Add individual voice audition and extraction to editable double tracks. |
| Pitch Shifter | Prepared, with separate live mic variant | Pitch Shifter and Stretch and Pitch | Show which settings apply in vocal and full-mix modes. Add a quality/transient control for full-mix transposition after comparing rhythm smearing. |
| Vocal Doubler | Live | Chorus or delayed copies | Keep the compact stack controls. Add mono audition and per-voice timing for vocals where repeats sound too mechanical. |

### EQ and filters

Audition's general-purpose EQ offers more freedom to place, enable, and shape bands. SIB's named vocal bands are a useful starting point and can coexist with freely assignable bands in the same rack. [Adobe filter and EQ effects](https://helpx.adobe.com/audition/desktop/effects-reference/filter-equalizer-effects.html) · [Adobe special effects](https://helpx.adobe.com/audition/desktop/effects-reference/special-effects.html)

| SIB effect | Route | Closest Audition tool | Upgrade worth making |
|---|---|---|---|
| Parametric EQ | Live | Parametric Equalizer | Pro EQ adds up to 16 freely placed bands, band enable and solo preview, pass slopes, output trim, and input/output spectra from a timeline excerpt. The fixed vocal controls remain available on legacy inserts. |
| Filter (HP/LP/Band) | Live | Scientific Filter, Parametric Equalizer | Keep the simple cutoff control. Add independent edges in band mode and additional slope or response choices in Pro. |
| Graphic EQ | Live | Graphic Equalizer | The 10-band layout is sufficient for quick tone work. Add a 30-band option only for users who specifically need fixed narrow bands. |
| Match EQ (reference) | Live after analysis | Manual EQ and Frequency Analysis | Keep the automatic reference curve. Show the captured before/reference/after spectra, output compensation, and editable limits on what it can boost. |
| Vocal Enhancer | Live | Vocal Enhancer | Amount now blends the whole effect and is transparent at zero. Use insert audition for a matched-level check of each voice mode. |
| Bass & Treble | Live | Shelves in Parametric Equalizer | Keep it small. Show a two-shelf response preview and offer output trim for louder settings. |
| Notch Filter | Live | Notch Filter | SIB provides three notches with shared Q, while Audition documents six configurable bands. Add per-band enable, Q, and depth before raising the band count. |

### Dynamics

Audition documents gain-reduction meters and offers deeper dynamics controls. SIB would gain more from showing which words trigger each detector than from adding several more compressor models. [Adobe amplitude and compression effects](https://helpx.adobe.com/audition/desktop/effects-reference/amplitude-compression-effects.html)

| SIB effect | Route | Closest Audition tool | Upgrade worth making |
|---|---|---|---|
| Noise Gate / Expander | Live | Dynamics gate and expander | Add an open/close indicator, hysteresis, and a detector filter so low rumble triggers fewer openings. |
| Compressor | Live | Single-Band Compressor, Dynamics Processing | Add a gain-reduction meter and detector filter. Keep the existing threshold, timing, knee, makeup and detector modes. |
| De-Esser | Live | DeEsser | Add sibilance-only audition, reduction metering, and a clear split-band versus broadband choice. |
| Vocal Rider | Live | Speech Volume Leveler, clip volume automation | Show the gain trace and allow conversion to editable volume points. Keep the voice-level target and bounded corrections. |
| Multiband Compressor | Live | Multiband Compressor | Add band solo, mute/bypass, and per-band gain reduction. Visualize the crossovers before widening advanced parameter ranges. |
| Hard Limiter | Live | Hard Limiter | Keep the sample ceiling labeled in dBFS. Add a separate true-peak mode for final limiters only after measuring oversampling and look-ahead cost. |
| Dynamic EQ | Live | DeEsser or multiband compression for related jobs | Keep the targeted dynamic cut. Show the reduction on an EQ graph, then add a second band and optional external detector. |
| Transient Shaper | Live | Chorus/Flanger Transience and manual envelope edits | Keep the dedicated attack/sustain shape. Add matched output and frequency-limited shaping if tests show it helps consonants without lifting breaths. |
| Tube Compressor | Live | Tube-Modeled Compressor | Add gain reduction and a true output trim. Keep the existing color and wet/dry controls apart from the main clean compressor. |

### Color effects

Audition's Distortion exposes editable transfer curves and creative shaping options. SIB's preset directions already match common rap uses. Level-matched audition and oversampling quality checks would help distinguish color from the loudness a drive stage adds. [Adobe special effects](https://helpx.adobe.com/audition/desktop/effects-reference/special-effects.html) · [Adobe filter and EQ effects](https://helpx.adobe.com/audition/desktop/effects-reference/filter-equalizer-effects.html)

| SIB effect | Route | Closest Audition tool | Upgrade worth making |
|---|---|---|---|
| Saturation | Live | Distortion and Guitar Suite | Retain the tape, tube, and other modes. Add output matching and measured oversampling for heavy drive. |
| Exciter | Live | Mastering exciter | Add wet-band audition and a high cut before adding more color styles. |
| Lo-Fi / Bitcrusher | Live | Distortion and sample-format processing for related textures | Keep wet/dry bit and rate reduction in one insert. Show the resulting rate in Hz and consider a filter after the crusher. |
| Telephone / Radio | Live | Band-pass EQ plus Distortion | Keep the one-insert workflow. Add simple phone, handheld radio, and megaphone presets that remain editable. |
| 808 / Bass Enhancer | Live | Low-shelf EQ and harmonic distortion for related jobs | Keep frequency-selective harmonic generation. Add harmonics-only audition and level compensation so phone translation can be checked fairly. |

### Delay, space, and modulation

Audition separates delay into distinct algorithms and documents both a lightweight Studio Reverb and impulse-response convolution. SIB has a direct route from beat divisions to delay sends and word throws. Its next space tools should keep stacking costs visible. [Adobe delay and echo effects](https://helpx.adobe.com/audition/desktop/effects-reference/delay-echo-effects.html) · [Adobe reverb effects](https://helpx.adobe.com/audition/desktop/effects-reference/reverb-effects.html) · [Adobe modulation effects](https://helpx.adobe.com/audition/desktop/effects-reference/modulation-effects.html) · [Adobe stereo imagery](https://helpx.adobe.com/audition/desktop/effects-reference/stereo-imagery-effects.html)

| SIB effect | Route | Closest Audition tool | Upgrade worth making |
|---|---|---|---|
| Delay / Echo | Live | Delay, Echo, Analog Delay | Keep beat sync and ping-pong. Add independent L/R times, feedback tone, and ducking so repeats clear out during the next line. |
| Reverb | Live | Studio Reverb and Convolution Reverb | Offer a low-CPU tracking room and a prepared mode with user IRs. Add tail EQ and decay visualization to the existing shared reverb bus. |
| Chorus | Live | Chorus, Chorus/Flanger | Add stereo phase, feedback, and independent voice spread for hook stacks. Keep subtle verse presets. |
| Stereo Width | Live | Stereo Expander | Show stereo correlation and mono compatibility next to the width control. An optional low-frequency mono band is useful on beat and master buses. |
| Phaser | Live | Phaser | Add bipolar feedback and stereo phase offset. Keep the existing sweep bounds and stage choices. |
| Flanger | Live | Flanger | Add explicit delay endpoints and polarity modes, then tempo sync for beat-locked transitions. |
| Tremolo / Gate Stutter / Auto-Pan | Live | Audio envelopes and related modulation effects | Keep the beat-synced square gate. Add phase reset at section boundaries and adjustable smoothing for clicks on deep stutters. |

### Mix routing, utility, and delivery

Audition documents more detailed channel routing and keyframed clip and track effects. Its Match Loudness tool includes true-peak limiting and batch targets. SIB's near-term gains are selectable sidechain sources, per-insert level-matched bypass, and automation for send level and insert wet/bypass. [Adobe amplitude and compression effects](https://helpx.adobe.com/audition/desktop/effects-reference/amplitude-compression-effects.html) · [Adobe Match Loudness](https://helpx.adobe.com/uk/audition/desktop/editing-audio-files/match-loudness.html) · [Adobe automation](https://helpx.adobe.com/audition/desktop/mixing-multitrack-sessions/automating-mixes-envelopes1.html) · [Adobe stereo imagery](https://helpx.adobe.com/audition/desktop/effects-reference/stereo-imagery-effects.html)

| SIB effect | Route | Closest Audition tool | Upgrade worth making |
|---|---|---|---|
| Beat Carve | Prepared | Band EQ and level automation for a similar result | Keep the vocal-triggered frequency cut. Add a Lead/All/Selected source selector and a reduction trace. Prototype streaming after the detector route is explicit. |
| Sidechain Duck | Prepared | Track ducking and gain automation | Add selectable sends or source tracks, detector listen, and a fast block-based gain envelope. Preserve the current vocal-bus shortcut. |
| Vocal Remover (beat) | Live | Center Channel Extractor | Label it as center cancellation. Adobe exposes phase and frequency discrimination. Add a center-band audition and keep-bass response control before pursuing separate source separation. |
| Gain / Amplify | Live | Amplify | Keep the linked gain control. Add linked/unlinked channel trim where users encounter uneven stereo sources. |
| Normalize / Match Loudness | Prepared | Normalize and Match Loudness | Add a scan view with before/after LUFS, optional true-peak ceiling, and separate batch matching for multiple takes. |
| Channel Tools | Live | Channel Mixer, DC repair, Automatic Phase Correction | Add per-channel polarity and a small stereo routing matrix. Keep the four common switches directly accessible. |
| Mastering | Prepared | Mastering plus Match Loudness | The final 4× peak check now enforces the selected ceiling in the measured output. Next show any loudness reduction required by that ceiling and add a dedicated loudness/peak history view. |
| Soft Clipper | Live | Distortion curve for soft clipping, Hard Limiter for peak control | Add oversampled quality and a shave meter. The clipper's sample ceiling and a final true-peak limiter should keep separate labels. |

### Imported effects and plug-ins

| SIB entry | Route | Closest Audition tool | Upgrade worth making |
|---|---|---|---|
| Audition effect (imported) | Preserved as an unmapped entry | Native Audition insert | Show the imported effect name and state. Identify which rack entries need a SIB equivalent or a printed stem for exchange. |
| VST3 plug-in | Prepared | Audio Plug-in Manager | Keep saving plug-in state. Add clearer missing/incompatible states and scanner isolation before supporting arbitrary plug-ins in live playback. |

Adobe documents VST3, legacy VST and macOS Audio Units. Plug-in performance remains specific to the installed plug-in and host. [Adobe plug-in support](https://helpx.adobe.com/audition/desktop/applying-effects/adding-third-party-plug-ins.html)

### Selection-based processing and creative edits

The Process menu also exposes one-shot commands. Amplify, Normalize, Noise Reduction, De-Click, De-Plosive, Hum Remover, Breath Control, Pitch Shifter and hard tuning share the jobs covered above. This table covers the other processing and creative controls outside the rack. [SIB Process menu](../sib_studio/gui/main_window.py) · [SIB creative actions](../sib_studio/gui/features.py)

| SIB command | Closest Audition workflow | Upgrade worth making |
|---|---|---|
| Fade in and Fade out | Fade and gain envelopes | Offer adjustable linear, equal-power and S-curve clip fades, with the existing quick fade as the default. |
| Silence, Reverse, and Invert polarity | Waveform Silence, Reverse, and Invert | Keep these direct. Add per-channel selection to Invert for stereo repair and preview Reverse across a short range. |
| Time Stretch Clip and Change Beat Tempo | Stretch and Pitch, multitrack clip stretching | Add an explicit transient-sensitive mode and show target duration and tempo together before applying. |
| Transpose Beat | Pitch Shifter, Stretch and Pitch | Keep the beat key in view. Add matched before/after audition to flag transients or stereo image changes. |
| Spectral Repair | Spectral selection and Spot Healing Brush | Start with previewable multi-selection and isolated brush repair for short clicks. Keep the existing rectangle workflow for narrow bands. |
| Stutter, Tape Start/Stop, Filter Sweep, and Beat Drop | Clip repeats, pitch/volume envelopes, and EQ automation | Keep the one-click, grid-based operations. Add editable length, curve and transition controls so the punchline lands precisely. |
| Delay Throw, Reverb Throw, and Reverse Swell | Send/insert automation, reverse plus rendered reverb | Keep word-level placement. Show the tail boundary and add editable wet level and timing on the arrangement. |

Audition allows separate waveform and spectral selections, more fade-envelope choices, and clip or track automation. That depth is most relevant to SIB's repair preview and to tweaking a creative edit after applying it. [Adobe waveform transforms](https://helpx.adobe.com/sg/audition/desktop/editing-audio-files/inverting-reversing-silencing-audio.html) · [Adobe spectral selection and repair](https://helpx.adobe.com/ca/audition/desktop/editing-audio-files/selecting-audio.html) · [Adobe automation](https://helpx.adobe.com/audition/desktop/mixing-multitrack-sessions/automating-mixes-envelopes1.html) · [Adobe time and pitch effects](https://helpx.adobe.com/audition/desktop/effects-reference/time-pitch-manipulation-effects.html)

### Which improvements should ship first

1. **Make existing tools easier to verify.** SIB now has compressor and de-esser reduction meters, noise and sibilance audition, and level-matched insert bypass. Vocal Enhancer's zero setting now leaves the audio unchanged.
2. **Improve beat and vocal control.** SIB now has selectable sidechain sources, detector audition, sample-based reverb and delay send envelopes, wet/dry and bypass envelopes for individual inserts, and a freely configurable Pro EQ.
3. **Expand repair depth.** Click and clipping candidates have a review and audition workflow. DeReverb and Adaptive Noise Reduction run as prepared inserts. Listening tests on varied recordings remain open.
4. **Expand creative effects on shared buses.** Add a low-CPU tracking reverb, custom IRs for prepared playback, and duckable delay. Benchmark eight stacked vocal tracks, both shared buses, and a monitored singer before enabling new processing on tracking presets.

The mastering regression reached about **+1.83 dBTP** while the requested ceiling was **−1 dBTP**. The same synthetic signal now measures **−1.00 dBTP**. The delivery meter scans the whole file in bounded blocks. A second regression covers two vocal tracks with sidechain inserts. The keyed track is excluded from its own detector, and other keyed vocals feed the detector from their dry audio to avoid a render dependency cycle. [Regression tests](../tests/test_effect_audit.py)

All 46 native processors produced finite, length-preserving output at 138 combined minimum, default, and maximum settings during the offline sweep. The stimulus included voiced harmonics, sibilance, hum, impulses, flat-topped peaks, a low-frequency pop, and quieter regions. All 35 track-live processors separately passed a 512-sample rack probe. These are execution and output-shape checks. The proposed upgrades still need listening tests with vocal material and device-load measurements before release.
