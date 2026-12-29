# SIB Studio Mixer 1.30.0

[Windows build](https://github.com/tdprinting/SIB-Studio-Mixer/actions/workflows/build-windows.yml) · [iPhone studio](https://tdprinting.github.io/SIB-Studio-Mixer/) · [Previous handoff](HANDOFF_129.md)

This release builds on `4a6fd95` on `main`. Open **Write → Beat Maker** in the desktop
studio or **Create** on iPhone. The sound and score changes live in the shared Python
engine. The Windows vocal project builder and mobile sharing controls each have a
device-specific interface.

## Try it

- Start with **Trap · Cold iron**, **Trap · Ink water** or **Rap · Palm shadows**.
  Compare a hook with a verse. Listen for a backbeat at the same point with a different
  weight, a bass note that lifts before a pickup and a different answer on the last hook.
  Explicit backbeat choices still win. The singer and environmental effects remain
  independent opt-ins.
- On Windows open **Beat Maker → Build around a vocal…**. Open a second SIB project
  with its Audio folder or an isolated vocal file, then select a track or clip.
  **Analyze take** finds phrase entries, energy, pitch and pulse. Check the grid,
  tempo and key, especially on fast speech or a free performance. Pick **Full song**
  to extend a short idea and **Generate beat** to write a new instrumental.
- Use **New beat** to audition another band. The version picker holds scores for this
  take. Choose **Gentle** or **Tight** and use **A/B** or Alt+A to hear the timing
  difference without restarting. **Original** preserves the source timing. The
  adjustments move phrases at quiet boundaries. They preserve pitch and speed.
  **Save new song…** writes separate beat and vocal tracks, a copied vocal file,
  section markers and an editable beat plan. **Add both to song** changes the open
  song's grid and mutes previous beats and the local source. One Undo restores it.
- Direct desktop imports can read iPhone M4A voice memos through the bundled
  [Qt audio decoder](https://doc.qt.io/qt-6/qaudiodecoder.html) when the FFmpeg command
  is absent. The decoder reads the selected local file in short buffers. A saved
  project's audio references stay on the separate project reader in the vocal builder.
- In **Songbook**, try **Play the theme** with Beethoven or **Chop & flip** with
  Joplin. The seven [classical](CLASSICAL_BOOK.md) and [early American](OLD_SONGBOOK.md)
  themes come from printed scores. The first hook states the selected line or a
  reordering of it. Verse accompaniment and later replies are generated.
- On iPhone, open in Safari and choose **Share → Add to Home Screen**. For travel,
  use **Offline** over Wi-Fi. Use **Record & sample** for a melody, the original
  instrument recording, finger taps or a beat of your own. **Keep drum hits and 808**
  embeds actual audio in the transferable plan. Leave it off to share a groove analysis
  without those cut samples.

## Compatibility and limits

- 85 presets, 229 melody choices, 19 bass choices and 29 kits. The new recordings and
  their sources are documented in [Session colors](SESSION_COLORS.md),
  [Accent players](ACCENT_PLAYERS.md) and [Studio kits](STUDIO_KITS.md). Keep the
  credits beside exported samples. Desktop and phone use the same portable banks.
  Projects that depend on a separate desktop plug-in can need a substitute.
- A `.sibbeat.json` from the vocal builder carries the accompaniment and musical cues.
  To move the actual singing, copy the complete project folder or share a stereo WAV.
  Phone and desktop drafts are local. Dropbox and automatic synchronization are deferred.
- The vocal builder handles 4/4, 40–220 BPM, recordings up to ten minutes and arrangements
  up to 256 bars including intro and ending. It uses the dry take. A file already mixed
  with a beat can confuse its pitch and onset detection. It does not isolate singers.
- On the phone, preview audio uses 24 kHz. Export rates depend on duration and the
  memory budget for a mix or a stem pack. Long projects may need a lower rate or a
  desktop export. The app and its sample packs total approximately 326 MB in this build.
  A physical iPhone, microphone, external audio interface and Share Sheet require a
  device check. Browser tests use generated tones and files.
- The live insert worker wakes as the device consumes prepared audio. It keeps reverb
  and delay history through short slips and reserves extra playback blocks for larger
  racks on small device buffers. Live input monitoring keeps its device buffer. A
  long operating-system stall can still exhaust the reserve.

## Implementation map

| Area | Source |
| --- | --- |
| Voice input, musical cues, safe edits and project transfer | `core/vocal_source.py`, `phone_audio.py`, `vocal_analysis.py`, `vocal_fit.py`, `vocal_timing.py`, `vocal_session.py`, `gui/vocal_beat.py` |
| Instrumental response to the vocalist | `core/beatgen/vocal_backing.py`, `ensemble.py`, `phrase_development.py` |
| Beat structure, groove and articulation | `core/beatgen/drumcraft.py`, `rap_drums.py`, `phrase_direction.py`, `pocket_mix.py` |
| Old melodies and source notes | `core/beatgen/songbook.py`, `classical_book.py`, `old_songbook.py` |
| Shared catalogs, plan transfer, samples and credits | `core/beatgen/workstation.py`, `portable_kit.py`, `credits.py`, `mobile/studio.py`, `tools/build_mobile.py` |
| Live playback queue | `gui/audio_engine.py`, `tests/test_live_queue_130.py` |

The `core` and `gui` directories above are under `sib_studio`. Keep instrument and
score changes in the shared engine. Perform a full phone rebuild after Python edits.
The UI-only build skips Python and catalog updates.

## Verification

[Listening notes, producer references and comparisons](PRODUCTION_130.md) describe
the example songs and their seeds. Level-matched A/B files and the separate two-track
demo are local listening material. The site build excludes user projects.

Use Git LFS for the session bank and Python 3.12 with the project dependencies and
pytest. Run expensive renders and browser sweeps sequentially on a memory-limited machine.

```powershell
git lfs pull
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:QT_QPA_PLATFORM='offscreen'
$env:SIB_PYTHON="$pwd\.venv\Scripts\python.exe"
& $env:SIB_PYTHON -X utf8 -m pytest -q tests --tb=short
& $env:SIB_PYTHON -X utf8 tools/audit_beat_generation.py --midi-only docs/audio
& $env:SIB_PYTHON -X utf8 tools/build_mobile.py
& $env:SIB_PYTHON -X utf8 -m http.server 8766 --bind 127.0.0.1 --directory build/phone/site
```

Use a second terminal with `playwright-core`, Chrome and Playwright WebKit.
The parity test runs the actual browser worker and an independent desktop score
and render. The full sweep includes all presets, both modes of every theme,
an optional vocal loop with rain and two instrumental plans from a test vocal.
It checks exact MIDI and arrangement data as well as relative waveform error.
The two runtimes can round audio samples differently.

```powershell
$env:SIB_PYTHON="$pwd\.venv\Scripts\python.exe"
$url='http://127.0.0.1:8766/'
node tools/test_mobile.cjs $url
node tools/test_mobile_pcm.cjs
node tools/test_mobile_exchange.cjs $url --interrupt
node tools/test_mobile_exchange.cjs $url --webkit
node tools/test_mobile_parity.cjs $url --all
node tools/test_mobile_parity.cjs $url --webkit --all
node tools/test_mobile_sounds.cjs $url --all
node tools/test_mobile_sounds.cjs $url --webkit --all
node tools/test_mobile_studio.cjs $url --exports
node tools/test_mobile_studio.cjs $url --webkit
```
