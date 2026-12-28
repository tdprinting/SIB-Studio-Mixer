# Editing and command audit

## Scope

I traced action registration, menu insertion, shortcuts and the handlers behind Edit, clip context actions, destructive processing and pitch editing. The source scan covered `MainWindow._build_actions`, `_build_menus`, `FeatureMixin._feature_actions` and `_feature_menus`. It found 142 calls to the action factory and 46 distinct fixed shortcut strings, with no duplicate strings. A call in a loop can produce several actions. This count excludes dynamically assigned panel numbers, recent files, dock actions, the People and Beat Sources installers and dialog-local shortcuts. Every direct method bound by name resolved to a method in the window, the feature mixin or Qt's inherited close method.

## Command inventory

| Menu | Commands and entry points |
|---|---|
| File | New Ctrl+N, open Ctrl+O, recent, project manager Ctrl+Shift+O, save Ctrl+S, save as Ctrl+Shift+S, save version Ctrl+Alt+S, versions, import beat Ctrl+B, vocal Ctrl+I, Audition session Ctrl+Shift+I, beat library Ctrl+Shift+B, Beat Sources when installed, mixdown Ctrl+E, Audition export Ctrl+Shift+A and reopen, settings Ctrl+comma, exit Ctrl+Q |
| Edit | Undo Ctrl+Z, redo Ctrl+Y or Ctrl+Shift+Z, cut Ctrl+X, copy Ctrl+C, paste Ctrl+V, delete Delete, ripple delete Shift+Delete, split S, trim to selection, duplicate Ctrl+D, nudge Alt+Left or Alt+Right, select all Ctrl+A, deselect Escape, snap, marker M |
| Process | Amplify, peak or loudness normalization, fade in and out, silence, reverse, polarity, noise print and reduction, repair review, mouth click, plosive and hum removal, breaths, pitch shift, time stretch, hard tune, two stutters, tape start and stop, filter sweeps in both directions, spectral repair |
| Track | New vocal by role, default vocal Ctrl+T, beat, duplicate, instant double, stereo stack, bounce, freeze, move up or down, delete |
| Transport | Play or stop Space, record R, punch selection Ctrl+Shift+R, punch mode, Home and End, loop L, metronome during recording and playback, monitoring, dry comparison and master preview |
| View | Zoom = and -, fit F, follow, panel navigation Ctrl+1 through Ctrl+0 in panel order, command palette Ctrl+K, experience, inspector, collapse Ctrl+backslash, mixer, breath markers, themes, motion and platform backdrop |
| Lyrics | Lyrics pad, teleprompter Ctrl+L, rehearse, tap sync T, set start bar, 4, 8 or 16 bar writing loop |
| Vocal | Strip silence, align stack, quantize, rate, compare and comp takes, throw editor, automatic throws, delay, reverb, reverse and remove throws, save selection as ad-lib, ad-lib library |
| Mix | Studio Coach Ctrl+Shift+C, beat analysis, Auto-Match Ctrl+M, vocal stack and blend, song markers, mixer, two send editors and quick sends, import reference, tone matching to track or master, transpose and tempo, drop, tape stop, stutter, both underwater sweeps, extend, hook drops, center cancel and analyzer |
| Help | Quick start F1, vocal tips, keyboard shortcuts and credits |

Right-click a clip for local split, take order, comparison, quantization, mute, gain, rename, duplicate, quick fades, breath search, delay throw, pitch analysis and delete. Right-click an empty lane for paste, import or marker. Other context commands depend on track type, clip state and whether the pointer is inside the recording selection. Automation lanes use right-click to remove a point. Ctrl bypasses automation editing.

## Changes and behavior

- Multi-track cuts now copy each targeted lane before deleting any audio. Multi-track paste restores the original lanes at the playhead with their relative offsets, and aborts if one is missing. A single copied lane still follows the current destination. Paste overwrites the destination span. Opening a different project clears the audio clipboard because file IDs belong to that project.
- Ctrl+A selects the complete project range on every lane. The pitch canvas handles its own Ctrl+A. Shift+Delete needs a time range, so a clip-only selection gets a prompt instead of a normal deletion. Group nudge and duplicate keep relative offsets, including at sample zero.
- Undo and both redo bindings check history before refreshing, and a restore drops stale clip and track IDs. A text field handles its own redo. An empty split, trim, process, blocked nudge or unsuccessful cut preserves redo history. The session keeps up to 60 project snapshots. Lyrics and checklist edits live outside this history.
- With clips selected, Process applies once to each selected take even if takes overlap. A time range still acts on every intersecting take on its targeted lanes. Pitch Apply only writes the analyzed clip. A changed source, trim, project switch or undo invalidates an old analysis.

## Verification and limits

`tests/test_edit_audit.py` exercises the handlers with temporary project audio, including multi-track cut and paste, single-lane routing, empty history, group timing, undo, redo, stale pitch references and overlapping takes. The background test runs the submitted function synchronously. This isolates target selection from worker scheduling.

The menu inventory is a source inspection. It does not certify every modal dialog, hardware route, platform shortcut override or DSP result. Remaining manual checks include real-time undo while audio is running, project switches during generic background processing, and desktop focus in each editor. The context menu has its own split and delete callbacks, separate from the keyboard handlers. Time stretch operates on whole selected clips. Ctrl+A and multi-track paste can affect several lanes, so inspect the highlighted lanes before applying a destructive command.
