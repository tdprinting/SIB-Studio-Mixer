# Mixer effects audit

The mixer registry contains **50 insert types and 271 parameter keys** across ten categories. Of these, 37 run in the playback rack. The remaining 13 render up front, including two pitch effects that also offer lightweight microphone monitoring.

## Results

The focused test run passed all **56 tests** on Windows, covering 50 registry entries and six additional regression cases.

The sweep exercised **605 offline configurations**, **412 matching playback configurations**, and **52 microphone pitch-monitor configurations**. The registry has 213 floating-point values, eight integer controls, 19 toggles, 20 choice controls with 116 listed options, and 11 stored fields. The cases cover defaults, both numeric endpoints, both switch positions and all choices individually. Additional fixture tests cover custom EQ bands, extreme delay modulation, low sample rates and plugin blending.

| Finding | Change | Evidence |
|---|---|---|
| Vocal Rider was smoothing the look-ahead padding as if it were music. The error could last well into the clip. | Reflect the first real power samples and start the smoother at the first valid detector window. | Worst relative RMS difference across the sweep fell from 19.07% to 0.0321%. |
| Chorus and Doubler could request future audio when depth exceeded delay. At the end of a live block this could insert silence. | Limit both fractional readers to the current sample. | Worst Chorus difference fell from 2.17% to 0.169%. |
| VST3 output trim scaled dry audio in playback. | Apply output to the plugin signal before blending, as in export. | A simulated polarity-inverting plugin checks 0%, 35% and 100% mix at −6 dB trim. |
| High crossover settings could raise errors in Multiband. Phaser could become unstable at low sample rates. | Bound both filters below Nyquist in both processors. | Additional 16 kHz probes use the maximum crossover and sweep frequencies. |

## Method and limits

The source is a repeatable stereo probe of 20,480 frames at 44.1 kHz, with two tones, noise, a quiet gap, flat-topped peaks and an isolated spike. Playback uses 512-frame blocks, compensates the rack's reported latency, and primes the de-esser. Relative RMS difference is the norm of the error divided by the norm of the offline reference, excluding 1,024 frames at each end. A silent reference uses a small denominator floor. These checks run without audio hardware.

- The default playback tolerance is 1%. Two algorithms have separate tolerances. The live de-esser uses a rolling percentile and reached 1.034% in wide mode, with a 1.5% test limit. The live limiter omits an additional centered smoothing pass used in export. It reached 3.816% at maximum input gain, with a 4% limit. Both use a sample peak ceiling.
- The sweep verifies controls individually. It does not cover every combination, intermediate value, feedback tail, device setting or listening environment. Delays longer than the short fixture are checked for safe processing only. Detector-based effects may leave an unsuitable test signal unchanged.
- Input monitoring for SIB Tune uses a short delay-line shifter. Humanize, Flex-Tune and formant controls belong to the full render. The live Pitch Shifter uses semitones and cents only. Input-mode tests check operation and finite output. There is no expectation of waveform equality with rendered pitch processing.
- VST3 coverage includes missing-plugin passthrough and a test processor. External vendor binaries, user presets, native plugin editors and latency reporting were outside this sweep. Imported Audition effects without an equivalent are retained as bypassed metadata.
- This audit covers the mixer insert registry. It excludes Beat Maker instrument effects, standalone clip edits, the GUI and physical playback.

Run the focused audit from the workspace root in PowerShell.

```powershell
$env:OPENBLAS_NUM_THREADS = '1'
$env:OMP_NUM_THREADS = '1'
$env:NUMBA_NUM_THREADS = '1'
.venv\Scripts\python.exe -m pytest tests/test_fx_audit.py -q
```

## Reading the inventory

**Track** means live playback and microphone support. **Prefix** means the renderer processes the chain through the last enabled offline insert before playback. The remaining inserts then run live. **Prefix + mic** adds a monitor-only pitch alternative. VST3 runs on tracks only.

Numeric values show the default followed by the available range. Bold entries identify the default choice. Toggles show their initial state. Stored fields include the EQ editor's bands and trim, the reference curve and name, detector routing, and plugin or import metadata. The EQ editor supports bell, low and high shelves, notch, high-pass, low-pass and band-pass, with orders 1, 2, 4, 6 and 8 on cut filters. A custom band list supersedes the fixed vocal EQ controls.


### Repair

| Insert | Playback | Parameters and saved options |
|---|---|---|
| Noise Reduction `noise_reduction` | Prefix | `reduction_db` 12.0 (0 to 40) dB<br>`sensitivity` 1.5 (1.0 to 4.0)<br>`smoothing` 0.5 (0 to 1) |
| Adaptive Noise Reduction `adaptive_noise` | Prefix | `reduction_db` 12.0 (0 to 24) dB<br>`tracking_s` 1.0 (0.4 to 2.0) s |
| DeReverb `dereverb` | Prefix | `amount` 45.0 (0 to 100) %<br>`focus` **Full range** / Low / Mid / High / Low and high<br>`decay_s` 0.65 (0.2 to 2) s<br>`output_db` 0.0 (-12 to 12) dB |
| Hum Remover `hum_remover` | Track | `base_hz` 50 / **60**<br>`harmonics` 6 (1 to 12)<br>`q` 30.0 (5 to 80) |
| De-Click (mouth clicks) `declick` | Prefix | `sensitivity` 6.0 (2 to 20)<br>`max_click_ms` 2.0 (0.5 to 6) ms |
| De-Clipper `declip` | Prefix | `threshold` 97.0 (80 to 100) % of peak<br>`max_run_ms` 6.0 (0.5 to 20) ms<br>`output_db` -3.0 (-12 to 0) dB |
| De-Plosive (pops) `deplosive` | Track | `freq` 150.0 (60 to 300) Hz<br>`sensitivity_db` 10.0 (0 to 20) dB<br>`max_reduction_db` 12.0 (0 to 30) dB |
| Breath Control `breath_control` | Prefix | `sensitivity` 0.5 (0 to 1)<br>`mode` **reduce** / target / silence<br>`reduce_db` -12.0 (-60 to 0) dB<br>`target_db` -45.0 (-80 to -20) dBFS<br>`fade_ms` 15.0 (1 to 60) ms<br>`min_ms` 120.0 (40 to 400) ms<br>`max_ms` 1200.0 (300 to 3000) ms |

### Pitch

| Insert | Playback | Parameters and saved options |
|---|---|---|
| SIB Tune (Auto-Tune) `sib_tune` | Prefix + mic | `key` **Auto (from beat)** / C / C# / D / D# / E / F / F# / G / G# / A / A# / B<br>`scale` **Auto (from beat)** / Chromatic / Major / Minor / Harmonic Minor / Melodic Minor / Minor Pentatonic / Major Pentatonic / Blues / Dorian / Phrygian / Mixolydian / Phrygian Dominant<br>`a4` 0.0 (0 to 466) Hz<br>`retune_ms` 25.0 (0 to 400) ms<br>`humanize` 20.0 (0 to 100) %<br>`flex_cents` 15.0 (0 to 100) cents<br>`amount` 100.0 (0 to 100) %<br>`hysteresis` 20.0 (0 to 50) cents<br>`transpose` 0 (-12 to 12) st<br>`formant` 0.0 (-6 to 6) st<br>`fmin` 60.0 (40 to 300) Hz<br>`fmax` 900.0 (300 to 1600) Hz<br>`mix` 100.0 (0 to 100) % |
| Harmonizer `harmonizer` | Prefix | `key` **Auto (from beat)** / C / C# / D / D# / E / F / F# / G / G# / A / A# / B<br>`scale` **Auto (from beat)** / Chromatic / Major / Minor / Harmonic Minor / Melodic Minor / Minor Pentatonic / Major Pentatonic / Blues / Dorian / Phrygian / Mixolydian / Phrygian Dominant<br>`a4` 0.0 (0 to 466) Hz<br>`voice1` 2 (-7 to 7) deg<br>`voice1_db` -8.0 (-40 to 0) dB<br>`voice1_pan` -0.5 (-1 to 1)<br>`voice2_on` off<br>`voice2` -3 (-7 to 7) deg<br>`voice2_db` -10.0 (-40 to 0) dB<br>`voice2_pan` 0.5 (-1 to 1)<br>`formant` 0.0 (-6 to 6) st<br>`retune_ms` 10.0 (0 to 200) ms |
| Pitch Shifter `pitch_shift` | Prefix + mic | `semitones` 0.0 (-12 to 12) st<br>`cents` 0.0 (-100 to 100) cents<br>`formant` 0.0 (-6 to 6) st<br>`mode` **vocal** / full mix / beat |
| Vocal Doubler `doubler` | Track | `voices` 2 (1 to 6)<br>`detune_cents` 8.0 (0 to 30) cents<br>`delay_ms` 18.0 (2 to 60) ms<br>`spread` 0.8 (0 to 1)<br>`mix` 50.0 (0 to 100) % |

### EQ & Filter

| Insert | Playback | Parameters and saved options |
|---|---|---|
| Parametric EQ `eq` | Track | `hpf_on` on<br>`hpf_freq` 90.0 (20 to 400) Hz<br>`hpf_slope` 12 dB/oct / **24 dB/oct** / 48 dB/oct<br>`low_shelf_freq` 150.0 (40 to 500) Hz<br>`low_shelf_gain` 0.0 (-12 to 12) dB<br>`mud_freq` 300.0 (150 to 600) Hz<br>`mud_gain` -2.5 (-12 to 12) dB<br>`mud_q` 1.0 (0.2 to 8)<br>`nasal_freq` 900.0 (500 to 2000) Hz<br>`nasal_gain` -1.0 (-12 to 12) dB<br>`nasal_q` 1.5 (0.2 to 8)<br>`presence_freq` 3500.0 (1500 to 8000) Hz<br>`presence_gain` 2.5 (-12 to 12) dB<br>`presence_q` 0.8 (0.2 to 8)<br>`air_freq` 12000.0 (6000 to 18000) Hz<br>`air_gain` 2.5 (-12 to 12) dB<br>`lpf_on` off<br>`lpf_freq` 18000.0 (2000 to 20000) Hz<br>`bands` stored<br>`output_db` stored |
| Filter (HP/LP/Band) `filter` | Track | `type` **highpass** / lowpass / bandpass / notch<br>`freq` 200.0 (20 to 20000) Hz<br>`q` 0.707 (0.1 to 20)<br>`order` **2** / 4 / 8 |
| Graphic EQ (10-band) `graphic_eq` | Track | `g31` 0.0 (-15 to 15) dB<br>`g63` 0.0 (-15 to 15) dB<br>`g125` 0.0 (-15 to 15) dB<br>`g250` 0.0 (-15 to 15) dB<br>`g500` 0.0 (-15 to 15) dB<br>`g1000` 0.0 (-15 to 15) dB<br>`g2000` 0.0 (-15 to 15) dB<br>`g4000` 0.0 (-15 to 15) dB<br>`g8000` 0.0 (-15 to 15) dB<br>`g16000` 0.0 (-15 to 15) dB<br>`q` 1.4 (0.5 to 4) |
| Match EQ (reference) `match_eq` | Track | `amount` 70.0 (0 to 100) %<br>`curve` stored<br>`reference` stored |
| Vocal Enhancer `vocal_enhancer` | Track | `mode` **low voice** / high voice / music / beat<br>`amount` 60.0 (0 to 100) % |
| Bass & Treble `tone` | Track | `bass_db` 0.0 (-15 to 15) dB<br>`bass_freq` 120.0 (40 to 500) Hz<br>`treble_db` 0.0 (-15 to 15) dB<br>`treble_freq` 6000.0 (1500 to 16000) Hz |
| Notch Filter `notch` | Track | `f1` 1000.0 (20 to 20000) Hz<br>`f2_on` off<br>`f2` 2000.0 (20 to 20000) Hz<br>`f3_on` off<br>`f3` 4000.0 (20 to 20000) Hz<br>`q` 12.0 (1 to 60) |

### Dynamics

| Insert | Playback | Parameters and saved options |
|---|---|---|
| Noise Gate / Expander `gate` | Track | `threshold_db` -45.0 (-80 to 0) dB<br>`ratio` 4.0 (1 to 50) :1<br>`range_db` -30.0 (-80 to 0) dB<br>`attack_ms` 1.0 (0.1 to 50) ms<br>`hold_ms` 60.0 (0 to 500) ms<br>`release_ms` 120.0 (5 to 1000) ms |
| Compressor `compressor` | Track | `threshold_db` -20.0 (-60 to 0) dB<br>`ratio` 4.0 (1 to 20) :1<br>`attack_ms` 10.0 (0.1 to 100) ms<br>`release_ms` 80.0 (5 to 1000) ms<br>`knee_db` 6.0 (0 to 24) dB<br>`makeup_db` 0.0 (-12 to 24) dB<br>`auto_makeup` on<br>`detector` **peak** / rms<br>`mix` 100.0 (0 to 100) % |
| De-Esser `deesser` | Track | `freq` 6500.0 (3000 to 12000) Hz<br>`threshold_db` 0.0 (-20 to 20) dB<br>`max_reduction_db` 6.0 (0 to 20) dB<br>`mode` **split** / wide<br>`auto` on<br>`listen` off |
| Vocal Rider (auto level) `vocal_rider` | Track | `target_db` -18.0 (-40 to -6) dB<br>`max_boost_db` 6.0 (0 to 18) dB<br>`max_cut_db` 6.0 (0 to 18) dB<br>`speed_ms` 150.0 (20 to 1000) ms<br>`gate_db` -50.0 (-80 to -20) dB |
| Multiband Compressor `multiband` | Track | `low_x` 200.0 (60 to 800) Hz<br>`high_x` 4000.0 (1500 to 10000) Hz<br>`low_thr` -24.0 (-60 to 0) dB<br>`low_ratio` 3.0 (1 to 20)<br>`low_gain` 0.0 (-12 to 12) dB<br>`mid_thr` -24.0 (-60 to 0) dB<br>`mid_ratio` 2.0 (1 to 20)<br>`mid_gain` 0.0 (-12 to 12) dB<br>`high_thr` -28.0 (-60 to 0) dB<br>`high_ratio` 3.0 (1 to 20)<br>`high_gain` 0.0 (-12 to 12) dB |
| Hard Limiter `limiter` | Track | `input_db` 0.0 (-12 to 24) dB<br>`ceiling_db` -1.0 (-12 to 0) dBFS<br>`release_ms` 60.0 (5 to 500) ms<br>`lookahead_ms` 3.0 (0.5 to 10) ms |
| Dynamic EQ (harshness tamer) `dynamic_eq` | Track | `freq` 3000.0 (100 to 12000) Hz<br>`q` 1.5 (0.3 to 8)<br>`threshold_db` -30.0 (-60 to 0) dB<br>`max_cut_db` 6.0 (0 to 18) dB<br>`attack_ms` 5.0 (0.5 to 100) ms<br>`release_ms` 80.0 (10 to 1000) ms |
| Transient Shaper (punch) `transient` | Track | `attack_db` 4.0 (-12 to 12) dB<br>`sustain_db` 0.0 (-12 to 12) dB<br>`speed` 1.0 (0.25 to 4) |
| Tube Compressor `tube_comp` | Track | `threshold_db` -18.0 (-50 to 0) dB<br>`ratio` 3.0 (1 to 10)<br>`attack_ms` 15.0 (0.5 to 100) ms<br>`release_ms` 120.0 (10 to 1000) ms<br>`drive_db` 6.0 (0 to 24) dB<br>`mix` 100.0 (0 to 100) % |

### Color

| Insert | Playback | Parameters and saved options |
|---|---|---|
| Saturation `saturation` | Track | `mode` **tape** / tube / warm / hard<br>`drive_db` 6.0 (0 to 30) dB<br>`mix` 35.0 (0 to 100) %<br>`tone` 0.0 (-6 to 6) dB<br>`output_db` 0.0 (-12 to 12) dB |
| Exciter (clarity) `exciter` | Track | `freq` 3500.0 (1500 to 10000) Hz<br>`drive_db` 12.0 (0 to 30) dB<br>`amount` 20.0 (0 to 100) % |
| Lo-Fi / Bitcrusher `lofi` | Track | `bits` 10 (3 to 16)<br>`downsample` 2 (1 to 16)<br>`mix` 50.0 (0 to 100) % |
| Telephone / Radio `telephone` | Track | `low` 400.0 (100 to 1500) Hz<br>`high` 3400.0 (1500 to 8000) Hz<br>`drive_db` 6.0 (0 to 24) dB<br>`mix` 100.0 (0 to 100) % |
| 808 / Bass Enhancer `bass_enhancer` | Track | `freq` 100.0 (40 to 250) Hz<br>`drive_db` 12.0 (0 to 30) dB<br>`amount` 30.0 (0 to 100) % |

### Space

| Insert | Playback | Parameters and saved options |
|---|---|---|
| Delay / Echo `delay` | Track | `sync` on<br>`division` 1/1 / 1/2 / 1/2D / **1/4** / 1/4D / 1/4T / 1/8 / 1/8D / 1/8T / 1/16 / 1/16D / 1/32<br>`time_ms` 250.0 (10 to 2000) ms<br>`feedback` 25.0 (0 to 95) %<br>`mix` 12.0 (0 to 100) %<br>`ping_pong` on<br>`low_cut` 300.0 (20 to 2000) Hz<br>`high_cut` 6000.0 (1000 to 20000) Hz<br>`duck` 0.0 (0 to 100) %<br>`wet_only` off |
| Reverb `reverb` | Track | `decay_s` 1.1 (0.1 to 8) s<br>`predelay_ms` 30.0 (0 to 200) ms<br>`sync_predelay` off<br>`damping` 0.5 (0 to 1)<br>`size` 0.6 (0 to 1)<br>`width` 1.0 (0 to 1.5)<br>`early` 0.3 (0 to 1)<br>`mix` 12.0 (0 to 100) %<br>`low_cut` 250.0 (20 to 1000) Hz<br>`high_cut` 9000.0 (2000 to 20000) Hz<br>`duck` 0.0 (0 to 100) %<br>`wet_only` off |
| Chorus `chorus` | Track | `rate_hz` 0.8 (0.05 to 8) Hz<br>`depth_ms` 3.0 (0 to 15) ms<br>`delay_ms` 12.0 (1 to 40) ms<br>`mix` 30.0 (0 to 100) % |
| Stereo Width `stereo` | Track | `width` 1.0 (0 to 2) |
| Phaser `phaser` | Track | `rate_hz` 0.5 (0.05 to 8) Hz<br>`depth` 0.8 (0 to 1)<br>`stages` 4 (2 to 12)<br>`fmin` 300.0 (50 to 2000) Hz<br>`fmax` 3000.0 (500 to 12000) Hz<br>`feedback` 0.3 (0 to 0.9)<br>`mix` 50.0 (0 to 100) % |
| Flanger `flanger` | Track | `rate_hz` 0.25 (0.02 to 5) Hz<br>`depth_ms` 2.0 (0.1 to 10) ms<br>`delay_ms` 1.5 (0.1 to 10) ms<br>`feedback` 0.4 (0 to 0.9)<br>`mix` 50.0 (0 to 100) % |
| Tremolo / Gate Stutter / Auto-Pan `tremolo` | Track | `mode` **tremolo** / auto-pan<br>`shape` sine / triangle / **square**<br>`sync` on<br>`division` 1/1 / 1/2 / 1/2D / 1/4 / 1/4D / 1/4T / 1/8 / 1/8D / 1/8T / **1/16** / 1/16D / 1/32<br>`rate_hz` 4.0 (0.1 to 20) Hz<br>`depth` 0.8 (0 to 1) |

### Mix

| Insert | Playback | Parameters and saved options |
|---|---|---|
| Beat Carve (make room for vocals) `beat_carve` | Prefix | `detector_source` stored<br>`freq` 3000.0 (500 to 8000) Hz<br>`depth_db` -4.0 (-15 to 0) dB<br>`q` 0.8 (0.2 to 4)<br>`duck_db` -1.0 (-12 to 0) dB<br>`sensitivity_db` -40.0 (-70 to -10) dB<br>`attack_ms` 15.0 (1 to 200) ms<br>`release_ms` 250.0 (20 to 2000) ms |
| Sidechain Duck (pump) `sidechain_duck` | Prefix | `detector_source` stored<br>`amount_db` -6.0 (-24 to 0) dB<br>`threshold_db` -35.0 (-70 to -5) dB<br>`attack_ms` 5.0 (0.5 to 100) ms<br>`release_ms` 200.0 (10 to 2000) ms |
| Vocal Remover (beat) `vocal_remover` | Track | `keep_below_hz` 150.0 (40 to 400) Hz<br>`amount` 100.0 (0 to 100) % |

### Utility

| Insert | Playback | Parameters and saved options |
|---|---|---|
| Gain / Amplify `gain` | Track | `gain_db` 0.0 (-48 to 24) dB |
| Normalize / Match Loudness `normalize` | Prefix | `mode` **peak** / loudness (LUFS)<br>`peak_db` -1.0 (-24 to 0) dBFS<br>`lufs` -16.0 (-36 to -5) LUFS |
| Channel Tools `channel_tools` | Track | `invert` off<br>`mono` off<br>`swap` off<br>`dc` on |
| Audition effect (imported) `audition_fx` | Bypass | `name` stored<br>`raw` stored |

### Master

| Insert | Playback | Parameters and saved options |
|---|---|---|
| Mastering (glue + loudness) `mastering` | Prefix | `glue_on` on<br>`glue_thr` -14.0 (-40 to 0) dB<br>`glue_ratio` 2.0 (1 to 6)<br>`low_db` 0.0 (-6 to 6) dB<br>`high_db` 0.5 (-6 to 6) dB<br>`width` 1.0 (0.5 to 1.5)<br>`target_lufs` -10.0 (-20 to -6) LUFS<br>`ceiling_db` -1.0 (-3 to 0) dBTP |
| Soft Clipper (loudness) `soft_clipper` | Track | `drive_db` 3.0 (0 to 18) dB<br>`ceiling_db` -0.5 (-6 to 0) dBFS<br>`mix` 100.0 (0 to 100) % |

### Plugins

| Insert | Playback | Parameters and saved options |
|---|---|---|
| VST3 plugin `vst3` | Track only | `path` stored<br>`plugin_name` stored<br>`state` stored<br>`mix` 100.0 (0 to 100) %<br>`output_db` 0.0 (-24 to 12) dB |
