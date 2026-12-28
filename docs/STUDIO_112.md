# SIB Studio Mixer 1.12 · vocals and live playback

## Try a lead and an ad-lib

1. Record a lead or import a dry take. In the lane, choose **Lead**, then **Enhance → Clear diction**. For a softer take try **Warm and close**. Play a few bars with the beat.
2. The button now reads **Vocal FX**. Choose **Bypass treatment** to hear just your existing inserts and **Hear treatment** to bring the new ones back. Try **Amount → Light** if the consonants jump out.
3. Put a response on its own **Ad-lib** lane. Try **Call and response** for a rhythmic echo or **Radio shout** to narrow the tone. Set the project BPM first.
4. For a sung line choose **Melody → Enhance → Smooth sustain**. For a wider refrain choose **Hook**. **Double** and **Harmony** have separate treatments for support parts.

Changing the track role sets its starting pan and volume. You choose when to apply a sound. The 15 [vocal treatments](VOCAL_LAYERS.md) use editable inserts. **Light**, **Balanced** and **Bold** set 35%, 65% and 95%. Reapplying or changing the amount replaces the inserts created by that treatment, including any direct tweaks to them. Other inserts, their automation and the source recording stay intact. **Remove treatment** removes just the managed inserts. Use **Undo** to restore your previous settings.

For detailed work use **FX Rack → Add effect** and type a sound or parameter, such as “hiss”, “threshold” or “delay”. The **Chain** menu holds Save, Copy and Paste. The style **Load** button replaces the chain. Use **Enhance** to keep a custom chain. Check the track's FX switch if a change is silent.

## Find a tool quickly

Press **Ctrl+K** in the studio and try “make a beat”, “fix pitch”, “enhance vocal” or “Night orbit”. Use the arrows and Enter, or click a result. Choosing a beat preset fills in the idea and controls. **Generate beat** starts the render. **View → Reduce animations** keeps the controls still.

**Ctrl+A** selects all lanes on the timeline. A multi-track paste keeps the lane relationships. A single-track paste follows the selected destination. For ripple delete select a time range first. When takes overlap, select a clip to process that take alone. A time range processes all intersecting takes on the selected lanes.

## What runs live

Leave **Mix → Real-time effects** and **Balance heavy mixes** on. The mixer counts live inserts in each track after any processing that needs the whole take. It gives priority to the current track and then to armed tracks. Short chains can run together. At higher sample rates it reserves more time per track. The default is a conservative estimate of work per block. It does not measure the speed of individual third-party plugins.

On a busy song the first Play can take longer. The mixer prepares the remaining tracks with their effects on up to two background workers, then reuses those renders. During playback, a change to a prepared rack can require a short handoff while the previous track is prepared. The mixer uses one worker for that group. It keeps the current assignment while recording. Muting, volume, pan and live send controls remain separate. Studio monitoring and export use their existing processing paths. Hover over the sample-rate indicator to check how many tracks were prepared, look-ahead, fallback time and capture gaps.

Playback batches chains with at least ten live inserts into blocks of at least 2,048 frames. The device and microphone block sizes stay as configured. With 48 kHz audio, one 2,048-frame block spans 42.7 ms. The program works ahead so insert changes can take about 0.13 s to reach the speakers. Some inserts still need an offline pass, particularly full pitch repair and noise removal.

## Measured playback load

These are paced software callbacks on this Windows computer under varying system load. Each of 12 synthetic stereo vocal tracks used EQ, compression, de-essing, saturation, delay, reverb and limiting. The test also mixed a beat, fader automation, two shared effects and one simulated microphone through a four-insert monitoring chain. The device block was 256 frames at 48 kHz, a 5.33 ms period.

| Run | Playback DSP block | Live / prepared vocals | Audio falling back | 95th percentile callback | Longest callback |
|---|---:|---:|---:|---:|---:|
| Previous scheduling, 6 s | 512 | 12 / 0 | 96.8% | 8.20 ms | 120.97 ms |
| Larger blocks alone, 6 s | 2,048 | 12 / 0 | 94.2% | 5.06 ms | 52.52 ms |
| Balanced, 6 s | 2,048 | 2 / 10 | 0% | 3.03 ms | 41.73 ms |
| Balanced repeat, 8 s | 2,048 | 2 / 10 | 0% | 2.70 ms | 29.70 ms |

Fallback counts frames where the live queue could not deliver processed audio in time. The two balanced runs retained the effects throughout and recorded zero simulated capture gaps, processor errors or callback exceptions. **Some individual callbacks exceeded the device period.** Hardware dropouts remain possible. The test has no actual audio device, audio driver, third-party plugin or real singer. Preparing ten tracks serially in this benchmark took 6.42 and 7.34 s respectively. This is separate from the playback CPU time and depends on song length and effects. The app can prepare two tracks in parallel.

Reproduce a run with `python -m sib_studio.core.rt_benchmark --tracking --tracks 12 --seconds 8 --balance`. For the previous scheduling, omit `--balance` and set `--dsp-frames 512`.

## What was checked

The [menu guide](COMMANDS_112.md) lists 176 commands with their experience levels and shortcuts. The menu snapshot also included an empty recent-files placeholder, which is omitted from the guide.

- [Effect behavior](EFFECT_AUDIT.md) covers the 50 registered effects, all 271 keys and the differences measured between real-time and offline processing. The live de-esser and limiter retain small algorithm differences.
- [Effect controls](FX_EDITOR.md) covers 260 visible settings at the three experience levels, precision, bypass and reset.
- [Editing](EDIT_AUDIT.md) covers the command definitions, target lanes, overlapping takes, clipboard, undo and redo. An isolated Windows window also enumerated 128, 171 and 177 menu entries at Beginner, Intermediate and Pro levels. The 51, 54 and 55 distinct nonempty shortcut strings respectively showed no duplicate binding between differently named visible menu items.
- [Beat Maker](STUDIO_111.md) includes six original full songs with saved plans and MIDI. All 25 preset choices were loaded through the UI. [Jee Juh listening notes](JEEJUH.md) cover rhythm and arrangement.

These checks do not exercise every combination of settings, live driver, plugin interface or file dialog. Test a short recording with your normal interface and headphones before tracking a long session.
