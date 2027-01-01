# Beat Director

The Director writes and edits the same beat you can open in the piano roll. It works offline using SIB’s instruments, musical rules, local measurements and your choices. It does not send prompts or music to a model. If a direction has no suitable opening, try a different phrase in **Check edit**.

## Make a first song

1. In Windows, open **Beat Maker**. On iPhone, open **Create**. Set **Beat Director** to **Automatic**. Leave **Auto Producer** on in Windows or **3 takes** on the phone to compare three performances chosen from twelve drafts.
2. Try *Dark trap song at 140 BPM in F minor. Three note falling hook, felt piano lead, clean guitar replies. Sparse verses and a big last hook.* Choose **Generate beat**.
3. Listen to the same passage across takes. Pick a hook you can hum, then listen to the verse with your own first line. On iPhone use **Render full song** to hear the whole arrangement.
4. Open the Director in the current take. Check the section map and listen to a phrase. Try an edit, compare it, and apply it only if you like it.
5. Save an editable copy. A WAV is useful for recording, a beat plan keeps the instruments and score, and a project keeps the words with the backing.

**Leave room** favors breathing space, **Big hook** emphasizes the refrain, and **Driving drums** favors the rhythm section. **Classic writer** keeps the earlier workflow. Explicit control settings take priority. A fixed seed helps you repeat a take and skips personal taste and remembered faders. A specifically selected study can still guide it.

### Give the band a direction

Use **Add cue** to see the vocabulary. The phrases remain editable. Start with one or two important decisions and let the other players respond.

| Try this | Listen for |
| --- | --- |
| Three note falling one-bar riff | A short call, an answer and a different fourth bar |
| Two stage hook | The main player finishes first. The reply enters later |
| Interlocking intro. Bring back the intro. | The opening rhythm returning in another section |
| Hold the last chord into the hook | The upper voicing sustains while the bass can release |
| Falling pickup into the hook | A chord tone leading into a clear hook entrance. A clean electric guitar can use a longer slide |
| No transition effects | The band carries the change, keeping any written rest |
| Chop the lead in the last hook | Two cuts from the same performance in a gap after a note |
| Scratch the lead in the first hook | A brief forward and reverse pass through that instrument |
| Pitch drop on the lead in hooks | A falling answer made from the played note |

The last three choices are under **Resample**. Give each resampling request its own sentence. Try *Scratch the lead in the first hook. Chop the lead in the last hook.* The Director checks up to three such edits as one group. Pick separate passages for different treatments of the same part. These effects use an existing instrument from the current take. They leave the original notes, drums and tempo in place. A separate **DJ scratch answers** cue uses the beat-four break. Synthetic singing and atmospheric scenes are opt-in. An old project can retain a voice or scene you already chose.

## Teach it your taste

| Goal | Windows | iPhone |
| --- | --- | --- |
| Study a finished instrumental | **Beat Brain and instruments → Study audio files**. Select one or more songs. **Study my Beat Library** reads the local library | **Create → Add audio → Follow my groove → Audio file**. Analyze the song and choose **Save as a Director study** |
| Learn an edited arrangement | Apply your changes, then **Study this beat** | **Study this beat** on the current take |
| Choose a guide | Use the numbered study selector in Beat Maker | Choose **Director study** in Create |
| Carry studies to another device | **Beat Brain and instruments → Export studies** or **Import studies** | **More → Beat memory → Export studies** or **Import studies** |
| Learn different strengths from the three takes | **Learn from takes** after generating with Auto Producer | **Learn from takes** on a three-take session |

A study stores bounded measurements of timing, section lengths, energy, playing style and instrument choices. It contains no recording, filename, title or lyric sheet. It guides a new composition. **Use study instruments** follows the inferred band when available. Turn it off to try a new band with the same guide. **Keep drum hits and 808** and **Keep my recording** are separate audio workflows.

The library holds up to 48 studies. Each song can cover up to 256 bars. A valid import can update a matching study with new measurements. Distinct takes in one file keep their own slots. Reimporting the same file is safe. Export a copy before forgetting studies.

**Learn from takes** compares the parts actually played. Pick a different favorite for the drums, melody, vocal space or instruments. Skip any category you don’t care about. These preferences affect future takes in that genre on this device. Compare a new song without a fixed seed to hear the effect. Mix learning uses the applied faders as a starting point for that genre, capped at 3 dB per part. Study files carry the studies only. They leave local ratings and fader preferences alone.

## Work on the current take

On iPhone expand **Session → Beat Director · Edit and listen**. In Windows, use the Director alongside your take. Choose a phrase and use **Listen**. **Check mix** measures that passage after the player levels and suggests a small change when parts compete. A suggestion can be just an observation. **Check edit** interprets a request against the actual song. Use **Hear A/B** on Windows or **Hear before + after** on iPhone. The original comes first. **Apply** keeps it. **Undo** reverses the last direction, including a group applied together.

Try *less busy drums in verse 1 and lift the last hook*, *lower replies 2 dB in bar 5*, *widen the chords in the last hook*, or *chop the lead in bars 9–12*. Name a section or a range of bars starting at 1. Group up to three compatible edits. *Clear sample cuts on the lead* removes that layer. A later break or mute takes priority. The Director leaves a source clip or voice alone when sampling instruments.

The automatic mix balances the players and manages competing energy. The finisher shapes the stereo master. Compare at similar playback levels. Leave headroom for a vocal and keep a clean instrumental. A mix check cannot tell you whether the hook tells the right story.

## Write and record

Open **Write to beat** in Windows or **Write lyrics** from Session on iPhone. In **Lyrics → Director**, choose a section and use **Starters**, **My idea** or **My line**. My line keeps your text and offers a reply. Step through the pairs before inserting one. **Shape line** gives a shorter alternative. **Check section** reviews a group of bars. Use rehearsal and Sync to mark when your lines really start.

**Check lyrics** compares the timed line starts with the lead and replies on that beat. It reads your timing marks and score without recording you. If a phrase crowds the line, audition a quieter instrument. A different take or changed rhythm can require new timing marks. An unchanged take with a level-only Director edit keeps its verified entrances.

To record, send the chosen beat to a Windows project and use the lead-vocal track. The beat can carry its editable plan. **Edit project beat** reopens a compatible embedded score. Save a copy before replacing a take in a project you want to keep.

## Move a song between devices

- For the beat and lyrics, use **Beat and lyrics · ZIP**. On the phone choose **Library → Open files**. On Windows extract the complete folder and open the `.sibproj` beside its **Audio** folder.
- A project with an embedded portable plan can also regenerate the beat without the WAV. A project containing only recorded audio needs its matching files to play those recordings. The embedded beat represents the instrumental. Other live tracks still need their recordings.
- A `.sibbeat.json` keeps the editable beat. A `.sibstudy.json` guides new writing. A `.sibproj` carries the project and its lyrics. File transfer is manual.
- Opening a beat saved in an older iPhone Library can show **Load Beat Director** or **Open editor**. Tap it to build the writing map and suggestions while keeping the saved audio. Save the upgraded take as a new Library copy to keep this information.
- For offline use, open the [iPhone studio](https://tdprinting.github.io/SIB-Studio-Mixer/) in Safari, choose **Share → Add to Home Screen**, then **More → Offline studio → Download all** on Wi-Fi. Open Lyrics once while online. Keep important files backed up outside browser storage.
