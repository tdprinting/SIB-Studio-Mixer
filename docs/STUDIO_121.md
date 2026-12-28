# Turn an instrument recording into a beat

1. In **Write → Beat Maker**, choose a genre. For a first listen, leave the key, progression and tempo on Auto. Choose a loop for a quick draft or a full song for verses and hooks.
2. Select **Hum / Tap / Clip → Instrument clip…** and open a file. Use the dedicated clip button for instruments. The Melody row’s **Import…** is for humming.
3. Listen with **Preview**. Try a different **From … s** entry to start on a particular strum. The length control on the Melody row lets you choose one, two, four or eight bars. Each new phrase begins at its first detected attack.
4. Leave **Keep recorded sound** off to hear editable notes played by a new instrument. Turn it on to hear the actual pick attacks, chord color and string noise. Preview plays the selected sound. You can change the playback tempo while keeping the same rhythm.
5. Optionally beatbox or tap along using the Drums row or **Start pad take**. With Auto tempo selected, three or more drum hits set the playback tempo. Manual tempo overrides both estimates.
6. Choose **Generate beat**. Audition Hook, Space and Bounce with Auto Producer enabled. Try **Piano Roll** to correct a pitch, shorten a note or move an attack.
7. For a beat that includes recorded audio, use **Sounds → Play recorded instrument** to compare with the Melody sound. Selecting another Melody instrument switches to that sound. Turn recorded playback back on at any time.

## Saving and sharing

- A notes-only beat contains detected notes and timing. The recording stays on your computer.
- **Keep recorded sound** embeds a compressed mono copy of the selected passage in the saved beat. Keep the original file separately. Switching playback off leaves the audio in the plan. To save a version without it, import with the checkbox off.
- Open saved `.sibbeat.json` files from **Beat Maker → Open…**. MIDI stores the notes, timing and other parts. Export WAV for the full performance with the recorded tone.

## Recording tips

Record one instrument clearly, with a few repeats at a steady tempo. Put the first strong hit on beat one. A clean picked line is easiest to read. On ringing chords the detector follows one moving voice and uses other pitches to suggest harmony. It can miss quiet notes, bends or individual strings. Listen for wrong octaves and use the piano roll to correct them. Dense mixes and free-time performances can give ambiguous results.

The first two minutes of the file are analyzed locally. WAV and FLAC are convenient choices. Studio uses FFmpeg for M4A, AAC and other files the native decoder cannot open. If FFmpeg is unavailable, export a WAV first. Hum, beatbox and pad recording retain their 36-second limit.
