# SIB Studio Mixer — User Guide

Start with [the country, rap, trap and R&B demos](TAKES.md), [the listening comparison](LISTENING.md), [the six production directions](GROOVE.md), [writing a full song](SONGWRITING.md) or [the instrument and drum kit guide](SESSION_BAND.md).
The [production guide](PRODUCTION_NOTES.md) covers Auto Producer, the animated Beat view, vocal enhancement and exporting your song.

*Shadows in the Booth Studio Mixer, by Tevin Dahl (Red Eyes) and Erik Lewis (Blue Eyes).*

## 1. The screen
| Area | What's there |
|---|---|
| **Session header** | Project name, tempo, key and meter. Search, Studio settings, Save and Export are available in every stage. |
| **Transport** | Play, record, time and bar/beat readout, and meters. Each stage brings its loop, monitor, or mix controls forward. The stage row's **All tools** view shows every control allowed by your experience level. |
| **Arrangement** | Add tracks, fit the entire session, or open the mixer. The ruler shows bars, time, loops and markers. Track headers have mute, solo, arm, FX bypass, volume and pan. |
| **Inspector** | Stage shortcuts sit above the current panel. Use **Browse tools** or search with **Ctrl+K**. **Ctrl+\** collapses and reopens the Inspector. |
| **Mixer** | Track faders, pan, mute and solo, shared reverb and delay, and master level. The FX Rack shows how each track insert runs and explains its status on hover. |

## 2. Recording over a beat
1. Open **File > Studio settings > Audio** and choose the input, input channel, and headphones. **Check device settings** verifies that the selected channels and rates are supported.
   - Use the **Tracking**, **Balanced**, or **Mixing** buffer size, or choose an exact size. The duration shown is one buffer at the current project rate. The **New projects** rate applies to songs you create afterward.
   - If takes land late against the beat, raise **Recording offset** by a few milliseconds and test another take.
2. Click **●** on a vocal track to arm it (only one armed at a time). The **IN** meter shows your level. Aim for peaks around
   -18 to -12 dBFS (the meter's yellow zone). After each take SIB warns you if it clipped or was too quiet.
3. Press **R** (or ● REC). The count-in plays (Off / 1 bar / 2 bars), then recording starts at the playhead.
4. **Space** stops. The take appears as a clip named *“Lead Vocal take N”*.
5. **Loop recording:** Shift-drag on the ruler to set a loop (or select a range and press **L**), turn Loop on and record.
   Each pass becomes a new take on top of the last. Right-click a take > **Use this take (bring to front)** to pick
   which one plays, or split the takes and bring different pieces to the front to comp the best lines.
6. **Monitor** lets you hear your dry mic in your headphones (use it only if your interface has no direct monitoring).
7. **Click** plays the metronome while recording (Transport > *Metronome during playback too* for playback).

### Rehearse before recording

In the **Record** stage, open **Rehearsal** and select a lyric section, section marker, timeline selection, saved loop, or the whole song. Choose a lead-in and optionally open the synced teleprompter. **Start rehearsal** plays the lead-in once and repeats the section. **End rehearsal** or **Space** returns to your previous playhead. **Use as song loop** sets the range for ordinary playback and loop recording.

Under **Studio settings > Workspace**, you can choose your experience level and recording count-in, reduce motion, or turn off the start card and automatic stage suggestions when opening songs.

## 3. Editing
- **Click** an empty spot to move the playhead. **Drag** to select a time range (Shift = add tracks / extend).
- **Drag a clip** to move it (snaps to the grid unless you hold Alt; drag up/down to move to another track).
- **Clip edges** trim; the **white squares** at the top corners drag fades.
- **Double-click** a clip to select its range.
- **Right-click** a clip: split, use take, mute, clip gain, rename, duplicate, quick fades, find breaths, analyse pitch, delete.
- **Edit menu:** cut/copy/paste (paste goes to the selected track at the playhead), delete (leaves a gap), ripple delete
  (closes the gap), split at playhead, trim to selection, duplicate, nudge ±10 ms, select all.
- **Process menu** changes the audio permanently (still undoable). It works on the selected range, or on the selected clip(s):
  amplify, normalize, normalize to LUFS, fade in/out, silence, reverse, invert, noise reduction, de-click, de-plosive,
  de-hum, pitch shift, time stretch (clip), hard auto-tune.
- **Noise print:** select a bit of pure room noise (no voice) > *Process > Capture noise print*, then select the vocal >
  *Noise reduction*. Without a print, SIB learns the noise from the quietest parts automatically.

## 4. Auto-Match (Ctrl+M)
**Listen to beat** detects key (with confidence and alternatives), BPM (half/double shown), grid start, real tuning
(A4 Hz) and loudness. It runs automatically when you import a beat. If the key looks wrong, pick one of the alternatives in
**Manual override** (or tap the tempo) and click *Apply override*.

**Auto-Match vocals** options:
| Option | Meaning |
|---|---|
| Style | *Keep each track's chain* (uses the role's default chain) or load one style for the matched tracks |
| Auto-Tune | **auto** (natural for rapping, tighter for singing), **rap** (45 ms, 70%), **melodic** (18 ms), **hard** (0 ms robotic), **off** |
| Vocal level vs beat | How many LU louder than the beat the lead sits (doubles/ad-libs automatically lower) |
| Carve space in the beat | Enables **Beat Carve** on the beat: a sidechain dynamic EQ dip at the vocal's clarity zone, only while vocals play |
| Nudge timing | Moves a take that is consistently early/late onto the 1/16 grid (only if it clearly helps) |
| Selected track only | Match just the current track |

The report lists every change, so you can see what moved and why.

## 5. FX Rack
- Shows the chain of the selected track (click a track header). **Master bus** button edits the master chain.
- Tick/untick to enable, drag or ▲▼ to reorder, *Duplicate*, *Remove*, **+ Add effect** (by category).
- Select an effect to edit its controls. **Show all settings** reveals controls hidden by the current experience level. Hover a setting for help or use **Reset** to restore the defaults.
- **Style > Load** replaces the chain with a style; **Save…** stores your chain as a ★ preset (in `%APPDATA%\SIB Studio Mixer\presets`).
- **Apply this effect to selection** prints the current effect into the selected audio (Waveform-editor style).
- The track header's **FX** button bypasses the whole chain. The toolbar **A/B Dry** compares the song with its unprocessed tracks.

### Hear what an insert changes

Select an insert and open **Audition**. SIB uses your timeline selection, up to 12 seconds, or a short excerpt near the playhead. **Bypassed** plays the signal entering that slot. **Processed** plays what comes out of it. Both include the preceding inserts and are matched in loudness so a level change is easier to distinguish from a tone change.

For **Noise Reduction** and **De-Esser**, choose **Removed** to hear the signal that was taken out. Switching keeps your place in the loop. Use **Stop** or **Space** to stop the preview.

**Compressor** and **De-Esser** show gain reduction during live playback on the selected track or send. The meter measures the detector before makeup gain and parallel blend. The audition window also shows the maximum reduction in its excerpt when the insert runs prepared.

### Automate an insert

Select an effect on a track, shared send, or the master bus and open **Automation…**. Click the graph to add points, drag to move them, or right-click to remove them. For exact placement, enter a time or choose **Use playhead**, set a value, and click **Set point**. A timeline selection can narrow the graph to the phrase you are editing.

**Wet/Dry** blends the signal going into the insert with its processed output. Ramp it up to bring in a distorted hook or dip it to reveal a dry line. **Bypass** holds each state until the next point and uses a short crossfade at each switch. Set an initial point to establish how the song starts. The rack checkbox still switches the whole insert off.

**Apply automation** commits both envelopes as one undo step. **Clear envelope** clears the lane you are viewing. Envelopes follow song time during seeks, loops, mixdowns and wet stem exports. The **Processed** insert audition also follows the envelopes. They are saved in the project, and a duplicated insert gets its own copy. Rack presets carry the effect settings between songs.

### Shape a vocal with Pro EQ

Select **Parametric EQ** in a track, send or master rack and open **Pro EQ…**. The editor opens with the audible shape of your current EQ. Double-click empty space in the graph to add a bell, or use **+ Band**. Drag a numbered handle to move it, or enter exact values below the graph. Each insert can have up to 16 bands, with independent enable switches, bell and shelf gain, Q, and high-pass or low-pass slopes from 6 to 48 dB/octave. **Output trim** adjusts the level after the bands.

The violet line shows the filter response in dB. The gray and green traces show the averaged input and output spectra of the selected timeline range or an excerpt near the playhead. Use **Hear input** and **Hear EQ** to compare them or turn on **Solo band** to hear the selected frequency region. Edits while listening keep the excerpt at the same position. To hear the EQ against the beat, apply it and use normal song playback.

Choose **Apply EQ** to save the curve to the insert as one undo step. **Vocal curve** loads the stock vocal shape in the editor, and **Flat** clears it. Solo is a preview control. Existing projects and presets keep their original sound when opened. Auto-Match keeps a custom curve when it works with the current rack, and Vocal Check can add a separate corrective EQ.

### Review clicks and clipping

Pick a clip or drag over the phrase that needs repair. Open **Process → Review clicks and clipping…**, or choose **Review repairs…** on a De-Click or De-Clipper track insert. Switch between **Clicks** and **Clipping**, select a source clip, and use **Scan** after changing the settings. Candidate times refer to the song and each row identifies the affected channel.

Select a candidate to see its original and repaired waveform. **Hear original**, **Hear repair**, and **Difference** loop the same source excerpt. The difference is the audio changed by the repair. Check the candidates you want, then apply them together as one undo step.

Clipping review looks for flat-topped peaks with usable audio on both sides. **Gentle spline** limits the amount of reconstructed peak above the plateau. **Trim clip to −1 dBFS if needed** can lower the clip gain to leave headroom. Repairs create a new source for the chosen clip, so other clips sharing the original source retain their audio.

### Reduce room sound with DeReverb

Choose **+ Add effect → Repair → DeReverb** on a recorded vocal. Start with **Amount** and a phrase that has room sound after the last word. **Focus** narrows processing to lows, mids, highs, or the low and high ends together. **Room decay** adjusts how long the effect expects the room to ring. **Output trim** adjusts level after the cleanup.

Use **Audition → Removed** to hear what DeReverb is taking out before output trim. If the removed sound contains a clear word or consonant, ease back the amount or shorten the room decay. The insert is prepared ahead of playback and is included in rendered mixes and wet stems.

### Follow changing noise with Adaptive Noise Reduction

Choose **+ Add effect → Repair → Adaptive Noise Reduction** on a recorded vocal. The effect updates its estimate from quieter moments in the take. **Reduction** limits how far it can turn noise down. Shorten the **Tracking window** for faster changes, or lengthen it to include more space between words. Use **Audition → Removed** to listen for syllables that are being picked up with the noise.

The effect is prepared ahead of playback and included in mixdowns and wet stems. A recording with clear pauses gives the effect more material to learn from. For steady noise with an isolated sample, the existing **Noise Reduction** and **Capture noise print** tools are available.

[Effect-by-effect reference](SIB_vs_Adobe_Audition.md#10-effect-by-effect-audit)

### Typical rap chain order (what the styles use)
Channel tools → Noise reduction → De-click → De-plosive → Breath control → **SIB Tune** → EQ → Vocal Rider →
Compressor → De-esser → Parallel compressor → Saturation → Delay → Reverb.

## 6. Breaths
1. Select a vocal track > **Detect breaths** (sensitivity and min/max length adjustable).
2. Breaths show as **orange bars** on the timeline and in the list. Click one to jump there and select it.
   Untick any you want to keep (a breath before a big line can add energy).
3. Choose **reduce** (e.g. -12 dB; natural), **target** (every breath to the same quiet level), or **silence**, and a fade.
4. **Apply to ticked breaths.** Timing never changes.

The *Breath Control* effect in each chain also does this automatically on every render. Use the tab when you want to review breaths by hand.

## 7. Pitch / Key
Select a vocal clip > **Analyze pitch**. The graph shows your voice (grey) against the result after SIB Tune (red),
with the notes in the key as blue lines. It also reports your range, average pitch drift, whether you're rapping or singing,
and the key your melody fits. **Use the vocal's key** sets the project key from your melody (useful on beats with
ambiguous harmony).

## 8. Exporting
- **Ctrl+E Export mixdown:** choose 16- or 24-bit WAV, 32-bit float WAV, MP3, or FLAC. Export the whole song, selection, or loop.
  Choose whether to apply the master chain or include wet and dry stems. **Peak protection** lowers the mix only when
  needed for the selected −1 or −2 dBTP ceiling. Select **Off** to export with the mix's existing gain. SIB reads the
  encoded file back and reports its actual loudness, true peak, sample rate, and duration.
- **Stem packs:** turn off **Stereo mixdown** to export stems on their own. **Processed stems** sum at unity to the mix
  before the master chain and export peak protection. **Dry stems** keep clip timing, fades, and clip gain, ready for
  a fresh mix. Both formats use the same start and length. Choose 32-bit float to keep peaks above full scale.
  Each export creates a new folder with the audio and `Stem notes.txt`, including the sample offset for placing a
  loop or selection back into the full song.
- **Ctrl+Shift+A Export to Adobe Audition:** writes `Audition\Song.sesx` + WAVs:
  - *Processed + dry (recommended):* SIB-processed tracks play, and the editable dry clips sit underneath, muted.
  - *Processed only* or *Dry only*.
  - Optional breath markers. Markers also come as a CSV for Audition's Markers panel.
  - Opens Audition automatically if it's installed.

## 9. Projects & safety
- Projects live in `Documents\SIB Studio Projects\<Song>\` unless you choose otherwise.
- Auto-save every 3 minutes once a project has been saved. You're asked to save on exit.
- Every recording and edit is kept as its own WAV in `Audio\`, so undo can always go back.

## 10. Troubleshooting
| Problem | Fix |
|---|---|
| No sound / “Could not start audio” | In File > Studio settings > Audio, pick the output explicitly and use Check device settings. |
| Crackles | Raise buffer size (512 → 1024) |
| Takes land late/early | Adjust **Recording offset** in Studio settings > Audio. |
| MP3 beat won't import | Install FFmpeg (`winget install ffmpeg`) or convert to WAV |
| Auto-tune sounds wrong | Check the key in Auto-Match; try an alternative key; check the beat's tuning (A4); raise retune speed / Flex-Tune for natural sound |
| Vocal buried | Raise *Vocal level vs beat*, enable Beat Carve, raise EQ presence |
| Esses too harsh / lispy | De-esser *Threshold offset* down (more) or *Max reduction* down (less) |


---

# New in 1.1

## 11. Lyrics & teleprompter
**Writing.** Open the **Lyrics** tab. Write one line per bar. Section headers like `[Verse 1]` or `Hook:` turn blue.
Start a line with `{2}` if it spans 2 bars.
- Rhyming words are coloured by sound. *Rhymes*: **end** (last word of each line), **all** (internal rhymes too),
  **strict end** (perfect rhymes only).
- The gutter shows each line's **bar** and **syllable count**. The count turns yellow at 13+ and red at 17+, where
  it's hard to fit at most tempos. The status line shows syllables/bar and syllables/second at the beat's BPM.
- **Rhyme finder:** type a word or click one in your lyrics. Tabs show **Perfect** (cat/hat), **Multis**
  (fire/higher/buyer, which match the last two vowel sounds) and **Slant** (time/mind/right). Double-click a word
  to insert it.
- **Templates:** 16-bar verse, 8-bar hook, full song layouts.
- **Loop 4 / 8 / 16:** loops that many bars from the playhead so you can write over the beat.
- *File ▾*: import/export `.txt`, export synced `.lrc` (used by streaming lyrics services), and add section
  markers to the timeline.

**Placing lyrics on the beat.** Set **Start bar** (or click *= playhead*) and **Bars/line**. For exact timing, place the cursor on the first line you want to cue, turn on **Tap-sync**, and press **T** at each entrance during playback. The **Timing** menu can set the current line’s cue at the playhead, jump to its cue, or reset it to the bar grid. Exact cues follow their lyric lines as you insert or remove other lines.

**Rehearse lyrics.** Select a few lines, or leave the cursor on a single line, and press **Rehearse**. Playback uses the lead-in setting from the Rehearsal panel and loops the selected lyrics. The last lyric selection stays available in that panel if you want to practice it again or use it as the song loop.

**Teleprompter** (*Ctrl+L*, or the 🎤 Prompter button):
- The current line is big and fills red→blue as the bar plays. The next lines and the previous line are shown.
- Bar/beat lights, a timer for the next cue during gaps, and a large countdown during the count-in.
- Drag the window to a second monitor or tablet. **F11** or double-click = full screen, **+/-** or mouse wheel =
  text size, **M** = mirror (for teleprompter glass), **Esc** = close.
- **Space**, **R** and **T** still control the studio while the teleprompter has focus.

## 12. Punch in / out
Select the phrase on a vocal lane, then press **Ctrl+Shift+R** or choose **Record selection on this lane** from the
timeline's right-click menu. Turn off **Snap** when you need to isolate a word or syllable. Playback gives you one bar
of lead-in, then records the selected range and stops automatically. The new take uses short fades to blend into the
take underneath. Use **Undo** to remove the punch or **Take Coach** to compare overlapping takes.

For repeated fixes with your normal recording setup, enable **Punch mode** in the Transport menu or click **Punch**
in the transport bar. While this mode is on, **R** requires a timeline range.

## 13. Ad-lib Creator & Library (Ad-libs tab)
1. Drag over an ad-lib on a vocal track (or click its clip) > **Save selection as ad-lib** (or *Vocal > Save
   selection as ad-lib*).
2. Name it, pick a category (Hype, Yeah/Uh/Ay, Laughs, Shouts, Whispers, Signature tag, Producer tag…) and a
   **style** to print in: Ad-lib chain, Phone/radio, Pitch up (chipmunk), Pitch down (demon), Octave stack,
   Reverse, Stutter, Delay throw, Big reverb. Silence is trimmed and the level normalised.
3. Inserting: select it in the library, then **Insert** (or double-click). It goes to the selected vocal track,
   or the Ad-libs track if you're on the beat. Options: *Once at playhead*, *Every bar / 2 bars / 4 bars in the
   selection*, snap to beat, or a new ad-lib track.
4. Use ★ to favourite, ✎ to rename, 🗑 to delete, ▶ to preview (*auto* previews as you scroll).
5. **Export pack / Import pack** zips the library so Red Eyes and Blue Eyes can share ad-libs and producer tags.

The library lives in `%APPDATA%\SIB Studio Mixer\adlibs` and starts with generated producer FX (riser,
downlifter, 808 sub drop, impact, reverse swell, laser).

## 14. Take Coach

1. Open **Record > Take Coach > Compare & comp** or right-click a vocal clip and choose **Compare takes here**.
2. Pick two overlapping takes from the same track. **Shift-drag** across the body of a clip to narrow the comparison to one phrase. With no time selection, SIB uses the part both takes cover.
3. Click **Listen A** or **Listen B**. The dry phrase loops at matched loudness. Switching keeps your place in the phrase. **Stop** or **Space** ends the preview.
4. Click **Use A for phrase** or **Use B for phrase** to add an editable comp clip over that range. The original takes stay available. Undo reverses the phrase choice.

In **Coach notes**, select a range and click **Rate selected phrase** to score the same line across every take that covers it. With no range, **Rate takes on track** analyzes whole clips. Select a result to read its notes or open it in **Compare & comp**. **Use for phrase** comps the selected result into the time range. **Use entire take** brings the selected clip to the front when there’s no time range. Silent clips and excerpts under half a second stay available for audition and comping as **Unrated**.

## 15. Vocal editing tools (Vocal menu)
| Tool | What it does |
|---|---|
| Strip silence | Splits clips into phrases and removes the silence between them (non-destructive) |
| Align vocal stack | Reviews and auditions timing moves against a guide vocal, then applies the moves you confirm |
| Quantize vocal phrases | Reviews and auditions phrase onsets against straight or triplet grids before applying timing moves |
| Vocal throws | Edit the source range and level of a delay, reverb, or reverse swell. Markers on the track show the source words |
| Delay / reverb throw | Quick commands for adding an echo or reverb tail to the selected words |
| Reverse-reverb swell | Builds before the selected word, including before the track’s first clip when there’s room |
| Remove throws | Clears throws inside the selection |

To align doubles, select the track you want to move and open **Vocal > Align vocal stack**. Choose a guide and work on selected clips, clips fully inside a time selection, or the whole track. Lower **Strength** to retain more of the original timing. **Split at long pauses** lets phrases move independently. Find the proposed moves and listen to the dry guide on the left and the stack on the right. **Apply moves** commits the edits in one undo step. Clips that overlap other takes are protected.

To tighten your delivery against the beat, open **Vocal > Quantize vocal phrases**, or right-click a vocal clip to start with that clip. Choose a grid and **Strength**. Use **Timing pocket** to place the target slightly ahead of the beat (negative) or behind it (positive). **Maximum move** skips larger edits. **Split at long pauses** lets phrases move independently and trims quiet gaps when they need room. Find the timing moves, select a row and compare the dry before and after previews with the optional beat click. Apply the edit in one undo step. The time-selection scope protects its boundaries, and overlapping takes are skipped.

For a throw, select the last word of a line and choose **Vocal > Vocal throws**. Add a throw at the selection, or select an existing throw to edit it. Delay lets you choose a note division, maximum echoes, feedback, and left/right alternation. Reverb and reverse swells have a decay control. Choose **Use selection** to move an existing throw to the current time range. **Apply** saves the edits in one undo step.

**Process menu additions:** stutter edit (1/16 or 1/8), tape stop, tape start, filter sweep down/up.
**Spectral tab:** *Show spectrum* for the selected clip/range. Drag a box around a noise (cough, chair, phone
buzz, harsh S) and choose *Apply to box* to turn just that region down.

## 16. Automation

Open the arrow beside **A** on a track header and choose **Volume**, **Reverb send**, or **Delay send**. Click the lane to add points, drag to move them, and right-click a point to delete it. Hold Ctrl to edit clips while the envelope is visible.

Send points set the send level in dB. The bottom of the lane turns the send off. Once a send has points, the envelope controls it and its mixer slider is disabled. Choose **Clear selected envelope** to return to the slider. For a delay throw, add points at the bottom before and after the words, with higher points over the words you want to echo.

## 17. Send buses & mixing
- **Mixer** (View > Mixer, or Mix > Mixer): each strip has **Rev** and **Dly** send sliders (far left = off).
  The **Reverb bus** and **Delay bus** strips have their own fader, mute and **FX** button, which edits the bus
  effect in the FX Rack.
- Quick setups: *Mix > Send all vocals to Reverb bus* and *Send ad-libs to Delay bus*.
- Using one shared reverb for all the vocals makes lead, doubles and ad-libs sound like one performance in one
  room.
- Sends are **post-fader** (like Audition): turning a track down turns its reverb and delay down with it.
- The shared reverb and delay play from the processed vocals before track pan. Their return faders and mute
  still work while the song plays. Chains with an effect that requires rendering use a prepared return.
- **Track > Freeze or unfreeze track inserts** uses a prepared render for a heavy track. You can still edit
  its clips, effects, fader, pan, and sends. The FX Rack shows **Frozen** until you unfreeze the track.
- **Processed stems** export one file per audible track plus active Reverb and Delay buses. At unity they rebuild
  the mix with its master fader gain, before master effects and export peak protection.

**Beat Carve** and **Sidechain Duck** use the **Detector source** in the FX Rack. Choose **All vocals**, **Lead vocals**, or an individual track. The source uses its track audio and volume envelope before the mixer fader and pan. Muting or deleting a source removes it from the detector. Other tracks can still trigger the detector while the target is soloed. Use **Audition > Detector** to hear the trigger in the selected excerpt.

## 18. Reference track, Match EQ & Analyzer
- **Mix > Import reference track** loads a finished song for comparison. Press **REF** while listening to switch at the same playhead position. Use the arrow next to **REF** to pick a reference, jump to its start, or turn **Match loudness** off. Reference tracks stay out of exports.
- **Match loudness** measures up to 12 seconds where the mix and reference share a timeline range. It uses the time selection, the loop, or an excerpt near the playhead. **Recalculate level match** measures a new excerpt. The reference monitor caps gain to preserve peak headroom and shows the resulting levels.
- *Mix > Match selected track's tone to reference* (use an acapella reference for vocals) or *Match master to
  reference track* uses the selected reference and adds a **Match EQ** at 70%. Adjust *Amount* in the FX Rack.
- **Analyzer tab:** live spectrum with peak hold; LUFS (momentary / short-term / integrated); peak (red near
  0 dB); phase correlation (red when negative, which means mono problems). **Find where beat and vocals clash**
  overlays the beat (red) and vocals (blue) and shades the clash zones, then tells you where to put Beat Carve or
  an EQ boost.

## 19. Beat tools (Mix menu)
- **Transpose beat** ±6 semitones to fit the beat to your voice. The project key follows, so SIB Tune stays correct.
- **Change beat tempo** time-stretches the beat to a new BPM without changing its key.
- **Beat drop on selection** cuts the beat out under a line (the classic drop before the hook).
- **Remove vocals from beat** adds a centre-cancel Vocal Remover for beats that still have a vocal on them.

## 20. Importing Adobe Audition sessions
*File > Import Adobe Audition session (.sesx)*, Ctrl+Shift+I, or drag the `.sesx` onto SIB.

| Comes across | How |
|---|---|
| Tracks, clip positions, source in/out, clip gain, clip mute, fades | Exactly |
| Track volume, pan, mute, solo; tempo, time signature; markers | Exactly |
| Media files | Found by relative path, absolute path, or by searching the session folder |
| Track effect racks, the track EQ, the master rack | Each effect becomes its SIB equivalent, with settings mapped by name. Audition stores settings normalised, so treat them as close starting points |
| Clip effects | The clip moves to its own "(clip FX)" track with those effects plus the track's effects |
| Sends to reverb/delay buses | Mapped onto SIB's shared Reverb/Delay bus with the bus's reverb/delay settings |
| Plug-ins (Auto-Tune, Melodyne, FabFilter Pro-Q/C/L/DS, Waves, Valhalla, EchoBoy, Decapitator, Ozone, RX, Soothe…) | Replaced by the matching SIB effect with default settings (plug-in settings are private to the plug-in) |
| Anything else | Kept as a bypassed "Audition effect (imported)" placeholder so nothing disappears silently |

Afterwards an **import report** lists every track, clip count, effect mapping, missing file and skipped item. The
imported project is saved as a new SIB project. Your original Audition session is never changed.

---

# New in 1.2

## 21. Start screen and the four stages
- SIB opens with its logo assembling itself while the app loads. Click or press any key to skip it.
  *View > Reduce animations* shows the logo without the animation, and switches off every other animation too.
- The bar above the timeline splits the work into **1 Write · 2 Record · 3 Edit · 4 Mix**. Each stage shows only
  the tools for that step. A pulsing dot marks the step SIB suggests next. **All tools** shows everything.

## 22. Beat Maker (Write stage)
- For a vocal hook, try **Trap · Cross town** in **Start from a preset…**. For a rap instrumental,
  choose **Rap · Night shift**. Press **Generate beat**. Auto Producer compares the playing in each
  take: **Hook** favors a memorable phrase, **Space** leaves room to record, and **Bounce** favors
  offbeat kicks and shorter bass notes. On **Space**, try answering the guitar in the second bar
  of a *Night shift* hook or singing the third bar yourself on *Cross town*.
  [Hear both songs and open the editable beats](STUDIO_120.md).
- To change the backing while keeping the same take, open **Sounds → Backing band**:
  - **Instrument replies** lets Counter answer the main riff. When the singers take the lead,
    the instrument on Melody plays between their lines.
  - **Open chord voicings** spreads close notes across octaves, keeping the chord tones and rhythm.
  - **Kick and bass turns** varies accents near phrase endings. Leave bass on **Auto** for pickups
    into the next chord. **Space** and low-energy takes keep their rests.
  - Use **Turn all off** and **Turn all on** to compare. **Save .sibbeat…** keeps the switches.
    They start on for compatible new beats. Open an older beat and turn them on to try them.
    Editing a part by hand disables the options that would rewrite it. Reference beats, sketches
    and Beat switch keep their own arrangement.
- Try **Trap · Night orbit** for fingerpicked guitar and 808, **Trap · Cut time** for a fast verse,
  **Rap · Crate soul** for swung drums or **Rap · Bay lights** for a clipped, bouncing hook.
  In an automatic full song, add “quick intro”, “staged intro” or “bass break” to the idea.
  A staged intro adds upper drums halfway through eight bars. A bass break takes out the kick and bass
  for four bars in the first verse. A custom section layout takes priority.
- For **Guitar · Porch light** or **Guitar · Open road**, leave chord rhythm on **Auto** and generate a take.
  Open **Sounds → Guitar** to switch between strums, fingerpicking and the written pattern. With a lead
  guitar you can toggle the solo, bends and slides. Controls appear for compatible recorded parts.
  Hand-edited parts keep their notes. Save your beat plan to keep your choices.
  [Listen to the differences and open a plan](STUDIO_111.md).
- Pick **Country · Back porch**, **Country · Train beat**, **Rap · Chopped keys**, **Trap · Low brass**
  or **R&B · Slow sway** in **Start from a preset…**. Leave the chord rhythm on **Auto** for the
  style's own picking or chord accents. Type “4 bar loop” in the idea for a short preview on automatic length.
- In **Sounds → Instrument effect**, choose a new sound or **No extra effect** to compare the
  same performance. **Studio texture** must be on when available. Save the beat plan to keep the choice.
  [Listen to all five presets, or open their full arrangements](TAKES.md).
- After generating a new take in a supported style, choose **Sounds → Studio texture** to compare
  the same performance with and without the extra drum, bass and instrument processing.
  The switch is saved in the beat plan. [Hear the examples and see the supported styles](LISTENING.md).
  Older plans and reference-based takes keep their existing sound.
- Open **Start from a preset…** or type an idea such as “Story verse, 92 bpm, piano and strings”.
  With automatic length, the six new [directions](GROOVE.md) generate whole songs. Use “4 bar loop” for a quick sketch.
- Just above **Drum sequencer and rolls**, click **Solo pair** to hear drums and bass. Try **Follow kick** for every kick,
  **Long & sparse** for more space or **Short & bouncy** for shorter notes. Use **Section ends** for
  occasional fills, **More fills** for more frequent responses or **No fills** to remove the added figures.
  Click **Solo pair** again before exporting the full mix. Check the other mute and solo buttons too.
- On new *Night shift* and *Cross town* beats, listen for a two-bar hi-hat figure. One bar can accent
  an offbeat kick. The other can answer with an early hit, a late hit or a rest. **Space** favors rests;
  **Bounce** can add a quiet pickup. The figure is part of the drum take, so **Turn all off** leaves it in place.
- Open **Drum sequencer and rolls**. Each numbered button opens one bar. On compatible new beats,
  you can edit all eight bars of a longer phrase. Try a quiet percussion hit in bar six. The other
  bars keep their accents and rolls, and the bass keeps its pickups when the kicks stay in place.
- On a generated song, leave **Hooks only** checked and press **Apply to hooks** to change the selected
  steps in each hook. The verses and bridge keep their own rhythms. Moving a kick changes the generated
  bass in that bar. A bass line you wrote in the piano roll keeps its notes.
- To repeat the full pattern throughout a song, turn off **Hooks only** and press **Apply pattern**.
  A full manual drum pattern or a hand-written bass line disables the automatic groove menus.
  Save the beat plan before editing if you want to return to the original performance.
  On **Beat switch**, the bridge tape stop can be switched off in the arrangement editor.
- When you export a new four- or eight-bar loop as MIDI, each track includes its final rests so the next
  downbeat lines up, even if you import a single part.
- Add “full song” to an idea with the length on **Auto · from idea**. Or generate a loop and click **Full song** on
  the preview to build an arrangement around the selected take. The length menu overrides the idea.
- Click the colored section names above the waveform to jump to the start of a verse, hook or bridge.
  **Build song** offers specific structures. See [the song guide](SONGWRITING.md) for examples and MIDI files.
- Try “90s boom bap with piano and double bass in D minor 92 BPM”. Set the length, then press **Generate beat**.
- **Studio band** selects instruments for the style. **All sampled** uses recordings for all five parts, including bass.
  Keep **Kit by genre** to match the drums to the style, or pick one of the [15 kits](SESSION_BAND.md#compare-the-kits).
- Leave **Auto Producer** on to compare three takes. **Sounds** changes instruments on the current take.
  **Edit chords and mix** opens individual sound and mix controls.
- **Use beat** adds one stereo track. **Add to song → As stems** separates drums, bass, chords, melody and counter melody.
  Use **Save .sibbeat** to keep an editable plan. WAV exports the audio and MIDI exports the notes.
- **Sound like a beat you love:** load any beat (or *Use the song's beat*). SIB reads its tempo, key, swing, drum
  pattern, 808 and chords, and cuts its drum sounds out. The new beat uses those sounds and that feel, with new
  chords, melody and pattern. Only use beats you have the rights to.
- **Beat Brain:** 👍 / 👎 and the reference beats you load teach it what you like. It learns offline, on your PC,
  and never steers more than 70%. *Forget everything* resets it.
- The recorded instruments work offline. If MuseScore General is also installed, it has its own separate cache.

## 23. Writing help
- **Rhymes while you type:** a live rhyme strip under the lyrics (Tab inserts the top word), a word card, a
  Concept box and a 💡 Ideas tab.
- **🌊 Flow checker** (Lyrics > Flow): squiggly underlines on lines that break the bar (crowded or empty bars,
  stress pile-ups, dangling endings, broken rhyme scheme, too fast for the BPM), each with rewrites you can
  insert. Blue dotted marks show alliteration and internal rhymes that work.
- **Song checklist** (top of the Inspector): 20 steps from beat to master. It ticks itself off as you work, and
  *Do it* opens the right tool.

## 24. Vocal Check and pitch editing
- **Vocal Check** listens like an engineer: timing against the beat, mud, harshness, level against the beat, clipping
  and more. You get a score out of 100 and tips, each with a one-click fix (*Fix all* does them all).
- **Pitch / Key:** one-click tuning styles (Natural to Robot), a Strength knob, and a note editor. Drag notes,
  snap them to the key, and shape pitch drift and vibrato per note.
- **De-Clipper** (FX Rack > Repair) rebuilds peaks from a take that was recorded too hot.

## 25. Versions, plugins and libraries
- **File > Save version…** (Ctrl+Alt+S) and **Versions…** keep snapshots of the song. Restoring one can be undone,
  and every export saves a version automatically.
- **VST3 plugins:** + Add effect > Plugins. *Scan for plugins* finds what's installed, and each plugin opens in its
  own window.
- **Beat Library** (Ctrl+Shift+B) and **Project Manager** (Ctrl+Shift+O) list your beats and songs with BPM, key and a
  preview.

## 26. Hearing changes while you play: real-time effects

**Real-time effects** in the **Mix** menu starts enabled. The FX Rack labels each insert **Live**, **Prepared**, or with its current bypass or freeze status. Live settings are updated at a playback block boundary. Audible response depends on the look-ahead that keeps playback steady.

Noise Reduction, De-Click, Breath Control, and track-based SIB Tune are examples of prepared effects. SIB renders through the last prepared insert before running the rest of the chain live. Export renders the full effect chain.

Cold sessions may take time to prepare. If the playback worker misses a block, SIB uses an available matching render or the dry audio for that moment. The audio status tooltip reports fallback time, device underruns, and capture gaps.

The toolbar shows only what the current stage needs (Write, Record, Edit & Tune, Mix & Finish). Click **All tools** to see every button at once. The Song checklist is one line; click **ⓘ** for why and how, or **All steps** for the full list.

## 27. People & headphones: a producer and two singers at once (new)

**File > People & headphones…** (Ctrl+Shift+H). Up to three people can record together: the **Producer** plus **Singer 1** and **Singer 2**. Each person picks:

- **Microphone** and **Mic channel**: any input on the PC, such as the laptop's built-in mic, a USB headset, an audio interface input, or a Bluetooth headset's mic.
- **Headphones**: any output. The laptop's 3.5 mm jack, USB headphones and Bluetooth headphones can all run at the same time, one per person. SIB keeps them in step even though each device has its own clock.
- **Hear my mic in my headphones**, **My mic level** and **Headphone volume**.
- **Live effects**: a ready-made rack (Clean + reverb, Auto-Tune (melodic), Hard Auto-Tune, Radio voice, Big hook, Full & rich, Pro rap lead, Smooth R&B, Trap upfront) or your own with **Edit…**. Live Auto-Tune works on the mic as you sing.
- **Record with the effects**: off is best. The take is recorded clean and its track gets the same effects, which you can still change later.
- **Record this person**: each armed person gets their own "<Name> Vocal" track. Press Record once and everyone's take is recorded together.
- **Delay fix** and **Clap test…**: clap along to 8 clicks and SIB measures how late that person's mic and headphones are, then fills in the fix so their takes line up with the beat.

Hold **Talk** on the toolbar to speak into the singers' headphones (it shows when more than one person is set up).

Tips:
- Wired headphones have almost no delay. Bluetooth headphones add 150–300 ms, which is fine to listen with, but run the Clap test.
- Using a Bluetooth headset's *mic* switches it to low-quality "call" sound. Record with another mic if you can.
- Turn "Hear my mic" off for anyone listening through speakers, or you'll get feedback.
- Each person's **Mic** meter works as soon as the window opens. If it stays empty for 3 seconds, SIB says the mic may be muted: check the mute key, or **Windows Settings > System > Sound > Input volume**. SIB also warns after a take if the mic sent no sound.

![People & headphones](screenshots/2026-11-22_people-headphones.png)

## 28. Beat Sources: free beats, Jee Juh store and SoundCloud (new)

**File > Beat Sources (free beats, Jee Juh)…** has three tabs:

- **Free Beat Finder**: search free beats from Openverse and ccMixter (try "boom bap", "trap", "lofi 90 bpm"). Preview, then **Download & import** puts the beat on your Beat track. Each beat shows its licence:
  - **CC0 / Public domain**: use it however you like.
  - **CC-BY**: free, but put the credit line in your song's description. SIB saves the credit next to the file.
  - **NC** (non-commercial) beats are hidden while **Free for profit only** is ticked. "No derivatives" beats are never shown, because rapping over them isn't allowed.
- **Jee Juh Store**: the jeejuh.com store inside SIB. Buy beats there as normal; you check out and pay on Jee Juh's own PayPal page, and SIB never sees your payment. When you download a beat you bought, SIB imports it automatically.
- **Jee Juh SoundCloud**: soundcloud.com/jeejuh. When a track has SoundCloud's **Download** button turned on by the artist, clicking it imports the beat straight into SIB. Tracks without that button can only be listened to.

Both free sites are searched at the same time. If one of them is down, SIB says which one and still shows results from the other. Clips shorter than 30 seconds are hidden, because they're sound effects, not beats.

Downloads are kept in your Beat Library with a small licence note beside each file.

![Beat Sources](screenshots/2026-11-22_beat-sources.png)

## 29. Pro vocal presets: Full & Rich, Pro Rap Lead, Smooth R&B, Trap Upfront (new)

Four new chains in the **FX Rack** preset list (pick one, then **Load**). They're also in **Match vocals to the beat** > Style. Each one follows how mix engineers commonly set up a vocal. Treat them as starting points and adjust by ear for your voice and beat.

| Preset | Sound | What's in it |
| --- | --- | --- |
| **Full & Rich Vocal** | Thicker, warmer, bigger | +2 dB at 200 Hz, −2 dB at 400 Hz (keeps it from going muddy). Blended tube compression (35%) for body, blended tape saturation (30%) for warm harmonics, a subtle double (30%) and a small plate. An octave-down layer is in the chain but **off**: tick it for extra weight, keeping it quiet |
| **Pro Rap Lead (radio-ready)** | Clear, punchy, sits on top of the beat | Cut first (mud −3 dB at 300 Hz). Two compressors that each do a little: a fast 4:1 that catches peaks (1 ms attack, 40 ms release, so it lets go before the next syllable) into a gentle 2.5:1 that evens the level. De-ess after the compressors, then a presence and air boost, 15% tape saturation, a 100 ms mono slap and a short plate |
| **Smooth R&B** | Silky, lush, even | Slow, gentle compression (3:1, 30 ms attack, 250 ms release), a small dip at 3.5 kHz with extra air for a smooth top, a vocal rider, stronger de-essing, a light double, a quarter-note delay and a 1.8 s plate with a short 15 ms pre-delay |
| **Trap Upfront** | Hard, in your face, cuts through 808s | Higher cut at 110 Hz, a fast 5:1 compressor into a gentle leveller, tube grit in the mids (that's what cuts through a busy beat, more than extra treble), a little exciter, a 90 ms slap and a short plate pushed back with a long 70 ms pre-delay |

All four run live (amber light) after the clean-up effects at the top, so knob changes are heard right away.

**Live versions for the mic**: the same four sounds are in **People & headphones** > Live effects. The rapper or singer hears them in their headphones while recording. The take still records clean, unless "Record with the effects" is ticked. The live Smooth R&B uses a 1.4 s reverb to keep CPU use down.

Tips:
- Pro Rap Lead and Trap Upfront come out about 9 dB louder than the raw take. Pull the track fader down if the vocal jumps out.
- If it sounds muddy, turn the first EQ's low shelf down. If it's harsh, raise the de-esser's reduction.
- Save your tweaked version with **Save…** so it shows up with a ★ in the list.

![Pro vocal presets](screenshots/2026-11-22_pro-vocal-presets.png)

## 30. Beginner, Intermediate and Pro modes (new)

Pick your level at the bottom right of the window (**Mode: Beginner**), or in **View > Experience level**. Switching never changes your songs or effects; it only changes what's on screen.

| | Beginner | Intermediate | Pro |
| --- | --- | --- | --- |
| Effect settings | Simple combined knobs, about 2–3 per effect | The main settings (Threshold, Ratio, Attack…) | Every setting |
| "+ Add effect" | 16 core vocal effects (the rest are under **More effects**) | 37 effects, plus your VST3 plugins | All 48 |
| Menus | The everyday ones; no Process menu | Adds Process (destructive edits), ripple/trim/nudge, bounce, beat tempo and key | Adds Audition export, master preview, spectral repair, center-cancel |
| Side panels | Spectral, Analyzer and Markers are hidden | Adds Analyzer and Markers | All |

**Combined knobs in Beginner mode**: similar settings are merged into one control that moves them together:
- **Compressor**: **Amount** (threshold and ratio together) and **Speed** (Fast / Medium / Slow sets attack and release)
- **Reverb**: **Room size** (decay, size and pre-delay) and **Brightness**
- **Delay**: **Timing** (1/4, 1/8, dotted 1/8, 1/2, or a short slap) and **Echoes**
- **Auto-Tune (SIB Tune)**: **Style** (Natural / Smooth / Melodic / Hard)
- **Others**: Tube Comp (Amount, Warmth), Saturation (Warmth), Doubler (Width), De-Esser (Strength), Noise Reduction (Amount), Gate (Strength), Limiter (Loudness), Multiband (Amount), Chorus (Amount), Breath Control (Amount)

They set the real settings underneath, so a chain you build in Beginner opens exactly the same in Pro. Need one specific setting? Click **Show all settings** under any effect to see everything for just that effect.

**Hover help**: hold the mouse over any setting's name or control. You get a plain-English explanation of what it does, what turning it up or down sounds like, a good starting value for rap vocals, and its range and default.

**Every track has its own effects rack.** The top of the FX Rack says **Effects for: Lead** (or Ad-libs, Double…). Pick another track there, or click the track in the timeline, to edit its own chain. New Ad-lib tracks start with the Ad-libs chain, Doubles with the Doubles / Stacks chain, and so on, so ad-libs can sound completely different from the main vocal.

![Beginner mode](screenshots/2026-11-22_mode-beginner.png)
![Pro mode](screenshots/2026-11-22_mode-pro.png)

## 31. The new look (2026-11-22)

SIB has a new look, modelled on studio hardware (mixing consoles, MPCs, tape machines) instead of a glossy app:
- **Matte graphite panels** with thin edges, in place of the glass and glow.
- **One colour per job**:
  - **Blue** means selected or active.
  - **Red** means record and export, and marks the current step (the lit square key).
  - **Amber** is for displays: the clock, the key and tempo, the setting values, and the song-progress strip.
- **Fader caps** on every slider, like the fader in the SIB logo.
- **LED meters** with green, amber and red segments.
- **Numbered effect slots**, like the inserts on a console channel. Amber light = live, grey = rendered.
- **Tidier effect settings**: names and values line up in columns, grouped under QUICK CONTROLS, SETTINGS and FINE TUNING, with each value shown in a small amber readout.

![The new look, Pro mode](screenshots/2026-11-22_facelift-pro.png)
![Write stage with the mixer](screenshots/2026-11-22_facelift-write.png)

## 32. SIB on a Mac (new)

SIB now runs on macOS 11 (Big Sur) or newer, on Apple Silicon and Intel Macs. To make the Mac app, copy the SIB folder to the Mac, open **Terminal** in it, and run:

```
bash build_mac.sh
```

It installs what it needs into a private `.venv-mac` folder and builds **SIB Studio Mixer.app**. It also makes a **.dmg** in `dist/` that you can hand to a friend: they open it and drag SIB onto Applications.

What's different on a Mac:
- **Microphone permission:** the first time you record, macOS asks whether SIB may use the microphone. Click **Allow**. If you clicked Don't Allow, turn it back on in System Settings > Privacy & Security > Microphone.
- **Your files** (beats library, ad-libs, presets, plugin list) live in `~/Library/Application Support/SIB Studio Mixer`.
- **Plugins:** SIB scans the Mac VST3 folders, `/Library/Audio/Plug-Ins/VST3` and `~/Library/Audio/Plug-Ins/VST3`.
- **Audio devices:** Core Audio is already low-latency, so pick your interface or headset directly. Several headsets at once (People panel) work the same way as on Windows.
- **Fonts and icons:** the Mac uses its own system font, DIN Alternate for the panel labels, and Menlo for numbers. The toolbar icons are simple symbols that every Mac has.
- **Shortcuts:** every Ctrl shortcut is Cmd on a Mac (Cmd+S saves, Cmd+K opens commands).
- **M4A/AAC beats** need FFmpeg: `brew install ffmpeg`. WAV, MP3, FLAC, OGG and AIFF work without it.
- **Opening on another Mac:** the app isn't notarized by Apple, so the first time, right-click it, choose **Open**, then **Open** again.

![Icons with the Mac stand-ins (tested on Windows with the Windows icon font switched off)](screenshots/2026-11-22_mac-icon-fallback.png)

---

# New in 1.3

## 33. Studio Coach (Ctrl+Shift+C)
Open the **Studio Coach** tab (or press **Ctrl+Shift+C**) for a holistic 5-pillar producer and mix-engineer review of your entire song:
- **Song Audit** scores **Writing**, **Production**, **Recording**, **Mixing**, and **Mastering** out of 100 with an animated circular readiness gauge (`ScoreRing`), score deltas after fixes, and one-click fixes (**Fix all** or per-card).
- **One-Click Studio Recipes**: **Studio Polish** (blends doubles & ad-libs L/R around the lead, wires ducked sends, adds phrase throws, and enables mastering), **Vocal stack** (creates Lead, Hook, Double L/R, and Ad-libs L/R lanes), **Blend layers**, and **Studio sends**.
- **Ask the Coach**: interactive offline Q&A tuned to your current song's actual measurements (key, BPM, vocal/beat loudness, mud, harshness, ad-lib overlap).
- **Song Builder**: generates section blueprints, timeline markers, vibe-matched vocal chains, and lyric-based ad-lib & double recording cues.

## 34. Expanded Beat Sources (7 free libraries) & Beat Library Hub
**File > Beat Sources…** (also accessible directly from the **Beats** tab via **Find free beats…** and from the Welcome Card) now searches **7 open, no-API-key free beat libraries** in parallel:
- **Openverse** (Jamendo, Freesound, Wikimedia), **ccMixter**, **Free Music Archive** (via Internet Archive), **Internet Archive** (CC / Public Domain), **Audius** (artist-enabled free downloads), **Incompetech** (1,200+ CC-BY 4.0 tracks with BPM), and **Wikimedia Commons**.
- Use the **10 quick genre chips** (*Trap*, *Boom Bap*, *Lo-Fi*, *Drill*, *R&B*, *West Coast*, *Afrobeats*, *Dark Piano*, *Chill Guitar*, *Hip-Hop*), **Load more** pagination, **+ Add to Beat Library** (saves to your library without replacing your current beat), or **Download & use in song**.
- Web tabs include **Jee Juh Store**, **Jee Juh SoundCloud**, **Free Music Archive**, and **Looperman (Free Loops)**.

## 35. Beat Maker Pro Upgrades & Beat Chop Tools
- **15 Styles** (added **Melodic Piano Trap**, **Rage / Hypertrap**, **Detroit / Flint**, **Pluggnb / Cloud**, and **Latin Trap / Reggaeton**) and **8 one-click Producer Blueprints** (*Metro Dark Trap*, *Piano Pain*, *Rage Anthem*, *UK Drill*, *Detroit 192*, *90s Boom Bap*, *Late Night Lo-Fi*, *Smooth R&B*).
- **6 New Built-In Synths** (*SIB Felt Piano*, *SIB Rhodes EP*, *SIB Dark Bell*, *SIB Crystal Arp*, *SIB Rage Supersaw*, *SIB Dark Choir*) plus a **5th Counter-Melody / Arp stem** included in stems and 6-track MIDI export.
- **6 Song Forms**, collapsible **Producer Controls** (named chord progressions, chord rhythms, energy, swing, 808 punch/glide, humanize), **Per-Part Mix Sliders**, **-8v / +8v octave shift**, an interactive **16-Step Drum Pattern Sequencer**, **+ Beat Library** direct save, and automatic timeline section markers.
- **Beat Chop & Arrangement Tools (Mix menu)**: **Beat tape stop** (DJ vinyl brake), **Beat stutter** (4× rhythmic build), **Underwater filter sweep (down / up)**, **Extend / loop selected beat section**, and **Auto beat drops before Hook markers**.

## 36. Ducked Vocal Space, Modern Presets & Booth Teleprompter
- **Ducked Delay & Ducked Reverb**: both Delay and Reverb include a **Duck (0–100%)** control (with live real-time and offline parity) so echoes and tails step down while you rap and bloom cleanly in the gaps.
- **6 New Vocal Chain Presets**: *Modern Melodic Trap (Ducked Space)*, *Atmospheric Auto-Tune (Ducked)*, *Detroit / Fast Flow Punch*, *West Coast / Crisp Clear*, *R&B Harmony / Lush Stack*, and *Radio / Phone Ad-lib Throw* (21 total presets).
- **Vocal Workflow Accelerators**: **Auto-Comp** best phrases across takes, **Auto-Throw** on phrase endings, **Instant Stereo Stack** (L/R doubles), **In lead vocal gaps** call-and-response ad-lib placement, **Copy / Paste FX chain**, live per-track mixer meters with **Group Trim**, **Performance / Show Mix** (no lead vocal) export, and **Teleprompter inline `(ad-lib)` cue highlighting** (toggleable with **A**).

## 37. Themes & Studio Graphics (Glass, Simplistic, Detailed)
Switch themes live from the **header Theme button**, **View > Theme**, or **File > Studio settings > Workspace**:
- **Glass**: frosted translucent cards, aurora studio backdrop, luminous EQ/spectrum glows, and glowing peak-hold LED meters.
- **Simplistic**: crisp flat matte charcoal, minimal borders, and zero visual clutter.
- **Detailed**: brushed gunmetal studio hardware console, beveled metallic controls, and warm amber/gold highlights.
- Includes custom retina vector studio icons, hover sheen & click-ripple button animations, and a live animated brand waveform mark (all respecting **View > Reduce animations**).

## 38. Vocal roles and busy mixes

Choose a role on the vocal lane, then **Enhance**. Try **Clear diction** on a lead, **Radio shout**
on an ad-lib or **Smooth sustain** on a melody. **Vocal FX → Bypass treatment** compares the two
sounds with your other effects still active. **Amount** replaces the treatment's own inserts, including
manual changes to them. Use **Undo** to restore a previous version.

**Mix → Balance heavy mixes** prepares some tracks before playback and leaves the foreground rack
live. Hover over the buffer indicator to check playback load. See the [guide and measurements](STUDIO_112.md).
Open [the FX Rack](screenshots/Studio-1.12-Mix.png) to search for more effects, or press **Ctrl+K**
and search for a task or [beat preset](screenshots/Studio-1.12-Beats.png).
