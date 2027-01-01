# SIB Studio Mixer 1.36.0

[Beat Director and songwriting walkthrough](BEAT_DIRECTOR.md)

## Rehearse a decision before printing it

Give Automatic a three-note idea. Compare the first and last hooks. Listen for where a note comes back, where the rhythm stays familiar through a chord change, and which player finishes the line. Pick the take that leaves space for the artist.

A cue can request a high or low register, a one-bar riff, a particular backbeat, a bridge return or a held chord before a hook. The Director uses a small musical vocabulary, a scored performance and optional local studies. It does not run a language model, send audio out for inference or retrain a network. An unsupported phrase in a creation request can be ignored. Use **Add cue** to choose known instructions. **Check edit** is stricter and reports an unsupported command or an empty target.

## Listening decisions

- **Keep a recognizable idea.** A short motif can recur on a new chord, then change its landing. SIB compares the actual opening and the returns after arranging. If the answering player is waiting, the original player can finish the phrase. A written rest remains a rest. See [Berklee on melodic development](https://online.berklee.edu/takenote/simple-tools-for-better-melodies/) and [BMI on repeating a distinctive rhythm](https://www.bmi.com/advice/5-tips-for-strengthening-your-songs-melodic-hooks).
- **Give each hand a job.** Kick and snare accents define a stable reference for the other instruments. Some 808 replies arrive a sixteenth after an accent. Other lines hold a note out under the drummer. The player keeps the pitch and respects the next attack. A bass release alone is weak evidence of a full-band cut. Check the upper instruments for sustain or a pickup before silencing them. See [Open Music Theory on drum patterns](https://viva.pressbooks.pub/openmusictheory/chapter/drumbeats/).
- **Keep movement playable.** Score the guitar entrance against the performed chord and the note it resolves to. A longer fall needs two open beats. A sustained chord uses the voicing already under the hand. Compare [Chris Buck on slides](https://www.chrisbuckguitar.com/sliding-into-notes-guitar/) and [Berklee on voice leading](https://online.berklee.edu/takenote/voice-leading-paradigms-for-harmony-in-music-composition/).
- **Sample the band.** An explicit chop, scratch or pitch drop stores positions in the beat, with no audio embedded. An attack and a later rest in the same bar become a short reply. The playback head changes speed under a shaped gain envelope. Leave a clear edge before the next hit. [Hansen and Bresin’s study of scratching](https://www.csc.kth.se/~kjetil/files/papers/2003-SMAC-HansenBresin_Scratching.pdf) discusses the relationship between record motion and the fader.
- **Judge a mix at comparable loudness.** Audition the same phrase before changing anything else. Inspect competing center energy, kick definition and bass sustain. A limiter can catch peaks without having to shape the entire attack. Remeasure the final print after output conversion. See [iZotope on reference mixes](https://izotope.com/community/blog/13-tips-for-using-references-while-mixing) and [FabFilter on limiting](https://www.fabfilter.com/help/pro-l/using/advancedsettings).
- **Write to the artist’s entrances.** A lyric’s bar number is only a starting point. A pickup can start before beat one. The writing tools preserve tapped entries and distinguish the current performance from other takes at the same tempo. [Kyle Adams on rap flow](https://www.mtosmt.org/issues/mto.09.15.5/mto.09.15.5.adams.html) explains how rhythmic placement shapes the delivery.

## Where to look in the code

| Responsibility | Files under `sib_studio/core/beatgen` |
| --- | --- |
| Parse, choose a band and rehearse | `workstation.py`, `producer.py`, `director.py`, `director_score.py` |
| Study a recording or the current take | `reference.py`, `reference_music.py`, `reference_recall.py`, `reference_releases.py`, `take_study.py`, `study_book.py` |
| Motif, phrasing, entrances and releases | `director_theme.py`, `director_story.py`, `director_recall.py`, `director_handoff.py`, `director_releases.py` |
| Drums, bass and touch | `director_rhythm.py`, `director_hats.py`, `director_hands.py`, `director_bass_touch.py`, `director_bottom.py` |
| Reversible edits and audition | `director_commands.py`, `director_moves.py`, `director_chops.py`, `director_echo.py`, `director_width.py`, `compare.py` |
| Mixing, mastering and personal preferences | `director_engineer.py`, `auto_mix.py`, `finisher.py`, `director_balance.py`, `director_lessons.py` |
| Songwriting and project transfer | `flow_coach.py`, `word_room.py`, `verse_book.py`, `personal_phrase.py`, `project_beat.py` |

A study is a bounded set of measurements. Timing, tonality and repeated material can be ambiguous in a stereo file. Treat the band and beat grid as suggestions. A study saves no source audio or identifiable filenames. The audio-file and sample-preserving modes are distinct. The development references, local guide collection and generated listening sessions stay outside the repository. For the analysis concepts see [spectral novelty](https://www.audiolabs-erlangen.de/resources/MIR/FMP/C6/C6S1_NoveltySpectral.html), [pitch salience](https://essentia.upf.edu/reference/std_PitchSalienceFunction.html) and [self-similarity](https://www.audiolabs-erlangen.de/resources/MIR/FMP/C4/C4S2_SSM.html).

## Check a release

Use Python 3.12, Git LFS assets, the dependencies in `requirements.txt` and pytest. Run the following from the repository root, one test process at a time on low-memory machines.

```text
python -m pytest -q tests
node tools/test_direction_stale.cjs
node tools/test_memory_storage.cjs
node tools/test_phone_room.cjs
node tools/test_room_zip.cjs
node tools/test_mobile_listening131.cjs
python tools/build_mobile.py
python -m http.server 8768 --bind 127.0.0.1 --directory build/phone/site
```

Leave the local server running. With Playwright Core, Chrome and WebKit available, open a second terminal using the same Python environment.

```text
node tools/test_mobile_director.cjs http://127.0.0.1:8768/
node tools/test_mobile_director.cjs http://127.0.0.1:8768/ --webkit
node tools/test_mobile_parity.cjs http://127.0.0.1:8768/ --all --director
node tools/test_mobile_parity.cjs http://127.0.0.1:8768/ --all --director --webkit
```

The browser comparisons check scores, MIDI and rendered PCM. On a system without playback codecs, inspect the decoded WAV separately. Test a physical iPhone for Safari’s audio session, home-screen cache and share sheet. Open an existing project before testing edits on a copy. Confirm the original print remains available, the edited plan can travel with the lyrics and an undo restores the expected performance.
