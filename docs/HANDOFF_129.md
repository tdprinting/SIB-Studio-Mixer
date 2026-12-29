# SIB Studio Mixer 1.29.1 · Developer handoff

**29 December 2026 · [Repository](https://github.com/tdprinting/SIB-Studio-Mixer) · [iPhone app](https://tdprinting.github.io/SIB-Studio-Mixer/) · [Builds and deployments](https://github.com/tdprinting/SIB-Studio-Mixer/actions)**

Resume on `main`. The 1.29.0 engine landed in `d1d8550`, followed by the shared workstation, mobile app and booth artwork in `95a5434`. The 1.29.1 changes and this handoff travel together. Run `git log -1 --oneline -- docs/HANDOFF_129.md` to identify this checkpoint. Check both Actions jobs on that revision. The Windows job runs the full suite, opens the app, builds the executable and tests the packaged app. Its download is the **SIB-Studio-Mixer-Windows** artifact. The Pages job publishes the phone app separately.

## Try it

1. On iPhone, open the link in Safari and use **Share → Add to Home Screen**. Reopen after closing older tabs to activate a new service worker. Use **Offline** over Wi-Fi to download the instrument packs. A library save stays on that device. Back up important work to Files.
2. On Windows, open **Write → Beat Maker**. Pick **Rap · Still here**, **Trap · Pressure drop**, **R&B · Let it ring**, **Hip-hop · Old photos** or **Country · Dust settles**. Choose **3 takes** on the phone or Auto Producer on desktop to compare the four-bar previews before rendering a whole song.
3. To hear the same composition change direction, switch **Emotion** and **Song arc** on the existing take. Compare Heartbreak / Gradually pull back with Hope / Build to the last hook. Return to **As written** and **Stay close** to remove the interpretation. Generating a new song can also change its tempo, harmony and band.
4. Try `country shuffle with mandolin lead and acoustic guitar chords`, then `country instrumental with mandolin chords and fiddle lead`. The first uses short repeated picks and grace notes; the second uses muted backbeats. Try `R&B after hours with sung duet and piano` with Vocals enabled. A single requested keyboard accompanies the singer.
5. For transfer, export a `.sibbeat.json` for the editable arrangement or **Beat and lyrics · ZIP** for the stereo track, lyrics, plan and `Song.sibproj`. Extract the whole package on Windows. The current bridge is file-based.

## What changed

- `sib_studio/core/beatgen/workstation.py` shares generation, settings and the catalog between `sib_studio/gui/beatmaker_panel.py` and `mobile/studio.py`. Both use the same Python performance. The mobile worker runs it locally in Pyodide. Keep IndexedDB `sib-mobile-v1` intact.
- `expression.py` implements eight emotions plus As written, six arcs, prompt recognition, melodic contour, articulation and dynamics. `harmonic_paths.py` supplies eligible new charts. `arrangement.score()` shapes generated phrases before the other players answer, then applies dynamics to the finished arrangement. Hand edits, supplied charts, sketches, vocal and reference performances have protection rules. A saved `design.expression` controls interpretation.
- `rap.py`, `cadences.py`, `rap_drums.py`, `boom_pocket.py`, `sub_bass.py`, `hi_hats.py`, `kit_attack.py` and `echo_pocket.py` address repeated endings, scene-specific phrasing, kick/bass timing, recorded attacks and echo masking. `country_phrasing.py` handles sung endings; `mandolin.py` writes strokes into the shared score. `brain.py` and `producer.py` limit repeated learned choices and distinguish competitive takes.
- 80 presets. The shared menus expose 225 melodic choices, 18 bass choices and 26 kits, excluding the user reference kit. Some choices occur in multiple menus: **259 distinct IDs**. The mobile build indexed 3,114 recorded samples. `tools/build_mobile.py` makes 109 on-demand packs. The full catalog should load without fetching them.
- `studio-players.zip` adds mandolin, drawbar organ, CP80, Pianet T and Wurlitzer EP200. Preserve [credits and licenses](STUDIO_PLAYERS.md). `Studio-Synths-v1.zip` holds five Surge XT recipes. The 32 `dexed:*` IDs use original SIB FM interpretations because the installed cartridge differs from the advertised names. `MuseScore-General.zip` supplies 128 GM programs and five kits. Keep the [upstream notice](../sib_studio/data/MuseScore-General-credits.txt) with distributed samples. GM modulation and filtering are approximations; some missing 808 percussion keys use Standard samples.
- New plans use `design.studio_bank = 1`. Older desktop plans can use their original plug-ins. For unavailable custom sounds the phone substitutes a player for playback and retains the original IDs for the saved plan and MIDI. Preserve existing design markers and manual edits on reroll. Use the **session seed** and original settings to repeat Auto Producer; a chosen take's seed alone omits the shortlist settings.

## Verification and limits

- 302 focused bank, workstation, prompt, switch and comparison tests passed. A later 90-test run covered the mandolin, country phrasing, harmony, vocal controls and unavailable-sound fallback, including the six previously failing phrasing cases. The final 29-test run covered 14 emotion and integration cases plus the 15 mandolin checks. The Windows source app opened and exited with isolated settings.
- Changing interpretation now retains the lead's written pitches on fixed charts, cello parts and arrangements without responsive hook accompaniment. Touch and note lengths can still change. The four R&B reproducers (seeds 4733, 4318 and 2364) retained their original intervals. A separate score comparison preserved 556 sung events, requested rests, four edited parts and a cleared drum bar. The switch at seed 714 recalled the same five-note opening on all three returns.
- `tools/audit_beat_generation.py --midi-only docs/audio`: all 57 reference MIDI files matched byte for byte; 12 other plans had no reference.
- Chrome and Playwright WebKit each rendered all 259 sound IDs through the real worker. Both verified non-silent stereo WAV previews, mixed-bank generation, a change of interpretation and a fresh worker replaying six representative sounds offline. The rebuilt phone form, artwork, credits and reduced-motion checks passed in Chrome. These are automated checks. Physical iPhone playback, recording and listening judgments remain open.
- The last local full-suite run was interrupted by a server restart. Use the Windows Actions result for the release-wide verdict. The earlier local `dist/studio-1.28` directory is an older build. The planned 25-song listening collection and eight recording mixes are unfinished.

## Resume here

1. **Prioritize the remaining rhythmic contrast problem.** Ten four-bar trap excerpts at 12 kHz showed median sixteenth-note contrast of 4.67 dB versus 12.79 dB in six reference passages. Chords and melody contributed 84–95% of isolated power at 210–480 Hz. Long 808 sustains filled gaps in three examples; keys filled them in two. A diagnostic trial reached 12.05 dB contrast, with low-mid share still about 4.5 dB above the references. That treatment is experimental and has not shipped. Compare gentler changes to long automatic 808 gates and low keyboard voices at matched level. Protect slides, explicit holds, exposed intros and user edits.
2. On the original development machine see `build/qa129/agent_returns/contrast/results.md`, `pulse_study.py`, `agent_bass/expression/verify.py`, `agent_research/production_notes.md` and `cache_check.py`. These local research files and reference audio are excluded from Git. Preserve the original before renders. Recheck emotional changes for close dissonances, out-of-range leads, hook recall, edited parts and rests. Repeat cached versus fresh renders, high-rate phone exports and shortlist versus full-score ranking before the listening collection.
3. Separate automatic tempo/key draws from the composition random stream. The non-country automatic root pool in `engine.make_plan` skips E; explicit E works. Preserve reproducible older examples. Broaden automatic genre casting for the five new recorded players, which are already selectable by name and menu.
4. **Drive collaboration and mobile Adobe Audition editing are outstanding.** Google sign-in needs an OAuth client, authorized web origin and appropriate Picker configuration. Repository variable management previously returned HTTP 403. Keep credentials out of Git. Plan per-user folders, invitations and attributed versioned updates with local working copies. For `.sesx`, resolve linked media, preserve the source document and unsupported data, then add reversible edits. Start with `tests/test_sesx_open.py` and existing mobile project previews.

## Reproduce locally

Use Git LFS for `sib_studio/data/session-v1.zip`, Python 3.12, `requirements.txt` and pytest. Commands below assume the existing Windows virtual environment. Run memory-heavy renders, tests and packaging sequentially. Check free disk space first.

```powershell
git lfs pull
$env:OPENBLAS_NUM_THREADS='1'
$env:OMP_NUM_THREADS='1'
$env:QT_QPA_PLATFORM='offscreen'
.\.venv\Scripts\python.exe -X utf8 -m pytest -q tests --tb=short
.\.venv\Scripts\python.exe -X utf8 tools/audit_beat_generation.py --midi-only docs/audio
.\.venv\Scripts\python.exe -X utf8 tools/build_mobile.py
.\.venv\Scripts\python.exe -X utf8 -m http.server 8766 --bind 127.0.0.1 --directory build/phone/site
```

Use a second terminal for browser tests. These paths refer to the local Playwright installation; a fresh checkout needs `playwright-core`, Chrome and Playwright WebKit. `--ui` on the builder skips Python and catalog changes.

```powershell
$env:NODE_PATH="$pwd\build\qa123\node_modules"
$env:PLAYWRIGHT_BROWSERS_PATH="$pwd\build\phone\browsers"
node tools/test_mobile_sounds.cjs http://127.0.0.1:8766/ --all
node tools/test_mobile_sounds.cjs http://127.0.0.1:8766/ --webkit --all
node tools/test_mobile_studio.cjs http://127.0.0.1:8766/ --exports
node tools/test_mobile.cjs http://127.0.0.1:8766/
```
