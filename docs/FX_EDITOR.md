# FX Rack

## Find a sound

Click **+ Add effect**. Search for a problem such as `hiss`, a sound such as
`echo`, or a control such as `threshold`. Filter by category, use the arrow
keys to read descriptions, then press Enter to insert after the selected
effect. Escape cancels. The browser prioritizes name matches and tools for
your experience level. Higher-level choices stay available with a label.

The 50 registry entries include 48 built-in choices, an imported Audition
placeholder and the VST3 host. Imported settings stay in existing sessions.
Use **Plugins (VST3)** at Intermediate or Pro to select an installed plugin,
scan, or add a folder. Match EQ needs a reference curve from the Mix menu.

## Listen and edit

- Uncheck an effect in the list or use **On** in its header. Both controls
  operate the same insert. The track's playback mode, freeze and chain bypass
  still determine what you hear. Hover over a slot for its playback status.
- Use **Audition** for a level-matched comparison. **Show all settings** opens
  additional controls for this effect. In Pro, parametric EQ groups the low,
  middle and high bands. Hover over controls for help and numeric ranges.
- **Reset** restores the selected effect's controls, including a custom Pro EQ
  curve. It keeps the enabled state, automation, sidechain source, Match EQ
  reference and VST3 identity and plugin state. Resetting a plugin changes
  the rack's mix and output controls. Undo restores previous values.

## Audit notes

The rack uses registry defaults and level rules. Its numeric controls now
retain declared precision, including 0.25 dB steps and the 0.707 filter Q.
The editor keeps the selected insert through refreshes. Moving to another
track before the 350 ms update timer expires commits the original track's
edit. The master preset list now names the actual built-in mastering chain
and retains user presets.

Run `.venv\Scripts\python.exe -m pytest -q tests/test_fx_editor_ui.py` for
the offscreen checks. They compare the editor against all 260 visible
parameters at three levels and exercise search, bypass, reset and track
changes. They do not open external plugins, verify audio by ear or exercise
hardware playback. The numeric precision changes are scoped to the rack.
