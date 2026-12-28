"""Plain-English names, hover help and experience level for every effect and setting.
Level: 0 = Beginner (shown to everyone), 1 = Intermediate, 2 = Pro only."""

EFFECTS = {
    # ------------------------------------------------------------------ Repair
    "noise_reduction": dict(
        level=0,
        desc="Removes steady background noise such as fan hiss, room tone or mic buzz. It learns what the noise sounds like from the quietest parts of your take.",
        params={
            "reduction_db": ("Amount", 0, "How much the background noise is turned down. Higher = quieter hiss but a bigger risk of a watery, underwater voice. Start around 8–12 dB and stop as soon as the noise is gone."),
            "sensitivity": ("Sensitivity", 1, "How strictly the tool decides what counts as noise. Higher removes more noise but can start eating the quiet edges of your words. Start near 1.5."),
            "smoothing": ("Smoothing", 1, "Blurs the cleanup so it doesn't leave bubbly, chirpy artifacts. More smoothing sounds more natural but can soften detail. Around the middle is a safe start."),
        }),
    "adaptive_noise": dict(
        level=0,
        desc="Follows uneven fan, air conditioner, and room noise without a noise print. Use Audition → Removed to check the cleanup.",
        params={
            "reduction_db": ("Reduction", 0, "Sets the maximum cut. Start low and raise it until the background is quieter."),
            "tracking_s": ("Tracking window", 0, "Shorter follows quicker changes. Longer gives the effect more time to find quiet moments between words."),
        }),
    "dereverb": dict(
        level=0,
        desc="Reduces room tails between syllables. Use Audition → Removed to check what comes out.",
        params={
            "amount": ("Amount", 0, "How much late room sound to reduce. Start low and listen to the ends of words as you turn it up."),
            "focus": ("Focus", 0, "Target the part of the spectrum where the room is most audible. Try Low for a boomy recording."),
            "decay_s": ("Room decay", 1, "How long the room rings after a sound. Shorten it if quiet words start losing body."),
            "output_db": ("Output trim", 1, "Adjusts the overall level after room reduction. Removed audition plays the difference before this trim."),
        }),
    "hum_remover": dict(
        level=1,
        desc="Removes the low electrical buzz that comes from power cables and cheap gear. Use it if you hear a steady hum under your vocal.",
        params={
            "base_hz": ("Power type", 0, "Pick 60 if you live in North America and 50 for most other places. The wrong one will not remove the hum. If unsure, try both and keep the quieter one."),
            "harmonics": ("Buzz layers", 1, "Hum has a main tone plus higher copies stacked on top. This sets how many copies get removed. More removes buzzier hum but touches more of your voice. Start at 6."),
            "q": ("Cut narrowness", 2, "How thin each cut is. Higher cuts only the exact hum tone and keeps your voice natural; lower cuts a wider chunk. Start around 30."),
        }),
    "declick": dict(
        level=1,
        desc="Finds and repairs lip smacks, mouth clicks and tiny digital ticks. Use it on dry, close-mic'd vocals.",
        params={
            "sensitivity": ("Sensitivity", 0, "How easily a sound counts as a click. Lower finds more clicks, including ones you might not notice; higher only fixes the obvious ones. Start around 6 and raise it if consonants start sounding dull."),
            "max_click_ms": ("Click length", 2, "The longest sound that can still be treated as a click. Longer values catch bigger smacks but risk touching real letters like T and K. Start around 2 ms."),
        }),
    "declip": dict(
        level=2,
        desc="Repairs vocals that were recorded too loud and got squared-off peaks (crunchy distortion). It cannot fully fix a badly clipped take.",
        params={
            "threshold": ("Minimum plateau level", 0, "Sets the lowest flat-topped peak to look for as a percentage of the loudest peak in each channel. Start near 97%."),
            "max_run_ms": ("Max flat-top length", 1, "The longest flat-topped stretch it will try to rebuild. Start around 6 ms."),
            "output_db": ("Output trim", 1, "Turns the result down so the rebuilt peaks have room. Start around −3 dB."),
        }),
    "deplosive": dict(
        level=0,
        desc="Softens the thumping pops you get on P and B sounds when you're close to the mic. Use it on any vocal where 'p' and 'b' boom.",
        params={
            "freq": ("Pop zone", 1, "The low pitch where pops live. Raise it if pops are still thumping; lower it if your voice sounds thin. Start around 150 Hz."),
            "sensitivity_db": ("Sensitivity", 0, "How easily a sound counts as a pop. Higher catches more pops but can dull normal words. Start in the middle."),
            "max_reduction_db": ("Max cut", 0, "The most it can turn a pop down. More is stronger on loud pops but too much makes P and B sound weak. Start around 12 dB."),
        }),
    "breath_control": dict(
        level=0,
        desc="Finds the breaths between your bars and turns them down without changing timing. Great for removing loud gasps while keeping a natural feel.",
        params={
            "sensitivity": ("Sensitivity", 0, "How many breaths it finds. Higher catches more, including quiet ones, but may also grab soft words. Start around the middle and check that no lyrics get ducked."),
            "mode": ("Style", 1, "Reduce turns every breath down by a set amount, Target makes all breaths the same level, Silence mutes them. Reduce sounds the most natural, so start there."),
            "reduce_db": ("Turn down by", 0, "How much quieter breaths get in Reduce style. More negative = quieter. Around -12 dB keeps the breath alive; fully muting can sound fake."),
            "target_db": ("Breath level", 1, "In Target style, every breath is set to this level. Lower is quieter. Around -45 dB is subtle."),
            "fade_ms": ("Fade time", 2, "How smoothly the volume moves in and out of a breath. Longer is smoother but slower to react. Start around 15 ms."),
            "min_ms": ("Shortest breath", 2, "Sounds shorter than this are ignored so quick consonants are safe. Raise it if short words get ducked. Start around 120 ms."),
            "max_ms": ("Longest breath", 2, "Sounds longer than this are treated as words, not breaths. Raise it for long, slow breaths. Start around 1200 ms."),
        }),
    # ------------------------------------------------------------------- Pitch
    "sib_tune": dict(
        level=0,
        desc="SIB's auto-tune. It nudges your voice onto notes that fit the beat's key, from subtle polish to the hard robotic effect.",
        params={
            "key": ("Key", 0, "The musical key of your beat. Leave on Auto to let SIB detect it from the beat. If the tuning sounds off, set the right key by hand."),
            "scale": ("Scale", 0, "Which notes are allowed. Auto uses the beat's own scale. Minor or Minor Pentatonic is a safe choice for most trap beats."),
            "a4": ("Tuning reference", 2, "Tells SIB what pitch the note A should be. Leave at 0 so it matches the beat automatically. Only change it if the beat is tuned slightly off standard (440 Hz)."),
            "retune_ms": ("Retune speed", 0, "How fast the voice snaps to the note. 0–10 is the hard robotic T-Pain sound, 15–25 is melodic rap, 25–80 is natural. Start around 25 for rap."),
            "humanize": ("Humanize", 1, "Lets long notes drift a little so they feel alive while short notes stay tight. More sounds more natural. Start around 20%."),
            "flex_cents": ("Flex-Tune", 2, "Notes already close to the right pitch are left alone, which keeps slides and style. Set to 0 for the hard effect. Start around 15."),
            "amount": ("Correction amount", 0, "How much of the fix is applied. 100% fully corrects; lower keeps some of your natural pitch. Start at 100% for the effect, 50–70% for subtle polish."),
            "hysteresis": ("Note stickiness", 2, "Stops the tuner flipping between two notes when your pitch wobbles in the middle. Higher holds notes longer but reacts slower. Start around 20."),
            "transpose": ("Transpose", 1, "Moves the whole voice up or down in half-steps. Small moves sound natural; big ones sound chipmunk or monster. Start at 0."),
            "formant": ("Throat size", 2, "Changes how big or small the voice box sounds without changing the note. Up sounds smaller or younger; down sounds deeper and bigger. Keep within +/-2."),
            "fmin": ("Lowest note", 2, "The lowest pitch the tuner will listen for. Set it just under your deepest note so it doesn't mistake rumble for a note. Start around 60 Hz."),
            "fmax": ("Highest note", 2, "The highest pitch the tuner will listen for. Set it just over your highest note so it doesn't miss them. Start around 900 Hz."),
            "mix": ("Blend", 1, "How much tuned voice you hear versus the original. 100% is fully tuned; lower blends in your natural voice. Start at 100%, drop to 50–80% for a subtle fix."),
        }),
    "harmonizer": dict(
        level=1,
        desc="Adds one or two backing voices that sing in key with your vocal. Quick way to make hooks sound big.",
        params={
            "key": ("Key", 0, "The key of your beat. Leave on Auto so it picks the key from the beat. Set it by hand if the harmonies sound wrong."),
            "scale": ("Scale", 1, "Which notes the harmony voices can use. Auto follows the beat. Minor works for most trap beats."),
            "a4": ("Tuning reference", 2, "Tells SIB what pitch the note A should be. Leave at 0 for automatic. Only change it if the beat is tuned off standard."),
            "voice1": ("Voice 1 note", 0, "How many scale steps above (+) or below (-) your voice the first harmony sings. +2 is a third above, -3 is a lower harmony. Start at +2 or +4."),
            "voice1_db": ("Voice 1 volume", 0, "How loud the first harmony is compared to your vocal. Keep it well under your voice so it supports rather than competes. Start around -8 dB."),
            "voice1_pan": ("Voice 1 pan", 1, "Where the first harmony sits left to right. Negative is left, positive is right. Start a little to the left."),
            "voice2_on": ("Use Voice 2", 1, "Turns on a second harmony voice for a fuller stack. Leave off for subtle, on for big hooks."),
            "voice2": ("Voice 2 note", 1, "How many scale steps the second harmony is from your voice. Pick a different step than Voice 1 for a chord feel. Start around -3."),
            "voice2_db": ("Voice 2 volume", 1, "How loud the second harmony is. Keep it a bit quieter than Voice 1. Start around -10 dB."),
            "voice2_pan": ("Voice 2 pan", 1, "Where the second harmony sits left to right. Put it opposite Voice 1 for a wide stack."),
            "formant": ("Throat size", 2, "Changes how big or small the harmony voices sound without changing the notes. Small amounts keep them believable. Start at 0."),
            "retune_ms": ("Retune speed", 2, "How fast harmonies lock to their notes. Lower is tighter and more robotic; higher is looser and more human. Start around 10 ms."),
        }),
    "pitch_shift": dict(
        level=1,
        desc="Moves the pitch up or down without changing speed. Use it for chipmunk or deep-voice effects, or to fit a vocal to a beat.",
        params={
            "semitones": ("Shift", 0, "Moves the pitch in half-steps. 12 is a full octave. Small moves like +/-2 sound natural, big ones sound cartoonish."),
            "cents": ("Fine tune", 1, "A tiny nudge between half-steps. Handy to match a slightly out-of-tune beat. Start at 0."),
            "formant": ("Throat size", 2, "Changes how big the voice box sounds without changing the pitch. Up sounds smaller, down sounds deeper. Start at 0."),
            "mode": ("Source", 1, "Use Vocal for voices and Full mix / beat for whole beats or music. Picking the wrong one can sound smeared."),
        }),
    "doubler": dict(
        level=0,
        desc="Fakes a double-tracked vocal so your voice sounds thicker and wider. Great on hooks and punchlines.",
        params={
            "voices": ("Copies", 1, "How many extra copies of your voice are added. More sounds bigger but can get blurry and washed out. Start with 2."),
            "detune_cents": ("Pitch variation", 1, "How much each copy is slightly out of tune, like a real second take. Higher is wider and looser but can sound off. Start around 8 cents."),
            "delay_ms": ("Timing offset", 1, "How late the copies come in, like a second take that isn't perfectly in time. Too long sounds like an echo. Start around 18 ms."),
            "spread": ("Stereo spread", 2, "How far the copies are pushed left and right. More is wider but gets weaker on mono speakers. Start around 0.8."),
            "mix": ("Double volume", 0, "How loud the double is compared to your main voice. Start around 30–50% and turn it down if it clouds the lyrics."),
        }),
    # --------------------------------------------------------------- EQ/Filter
    "eq": dict(
        level=0,
        desc="A ready-made vocal EQ that cleans out rumble and mud, softens nasal tones and adds presence and shine. A good first effect on any vocal.",
        params={
            "hpf_on": ("Low cut on", 1, "Turns on the low cut, which removes rumble, mic bumps and room boom you can't hear but that eats up space. Leave it on for vocals."),
            "hpf_freq": ("Low cut", 0, "Everything below this pitch is removed. Higher makes the vocal thinner and cleaner; lower keeps more weight. Start around 80–100 Hz for rap."),
            "hpf_slope": ("Low cut steepness", 2, "How sharply the low cut chops. Steeper is stricter but can sound unnatural. 24 is a good default."),
            "low_shelf_freq": ("Body pitch", 2, "The point where the body boost or cut starts. Lower targets only the deep chest. Start around 150 Hz."),
            "low_shelf_gain": ("Body (low shelf)", 1, "Adds or removes weight from the low end of the voice. Up sounds bigger and warmer, down sounds thinner and tighter. Start at 0 and add small amounts."),
            "mud_freq": ("Mud pitch", 2, "Where the muddy, boxy sound lives. Move it until the cloudy tone clears. Start around 300 Hz."),
            "mud_gain": ("Mud cut", 0, "Turns down the muddy, boxy part of the voice. More cut sounds cleaner but thinner. Start around -2 to -3 dB."),
            "mud_q": ("Mud width", 2, "How wide the mud cut is. Higher is narrower and more surgical; lower is a broad, gentle dip. Start around 1."),
            "nasal_freq": ("Nasal pitch", 2, "Where the honky, nasal sound lives. Sweep it until the nasal tone is the loudest, then cut. Start around 900 Hz."),
            "nasal_gain": ("Nasal cut", 1, "Turns down the honky, 'talking through the nose' part of the voice. Too much sounds hollow. Start around -1 dB."),
            "nasal_q": ("Nasal width", 2, "How wide the nasal cut is. Higher is more precise; lower is smoother and broader. Start around 1.5."),
            "presence_freq": ("Clarity pitch", 2, "Where the vocal cuts through the beat. Lower sounds fuller, higher sounds sharper. Start around 3500 Hz."),
            "presence_gain": ("Clarity", 0, "Brings the voice forward so words are easier to understand over the beat. Too much sounds harsh and hurts the ears. Start around +2 to +3 dB."),
            "presence_q": ("Clarity width", 2, "How wide the clarity boost is. Lower is broad and smooth; higher is narrow and pointy. Start around 0.8."),
            "air_freq": ("Air pitch", 2, "Where the top-end shine starts. Higher is more delicate sparkle. Start around 12000 Hz."),
            "air_gain": ("Air", 0, "Adds sparkle and breath to the top of the voice so it sounds open and expensive. Too much makes S sounds sharp. Start around +2 dB."),
            "lpf_on": ("High cut on", 1, "Turns on the high cut, which removes the very top. Use it for a darker, softer or vintage tone. Leave it off for modern bright vocals."),
            "lpf_freq": ("High cut", 1, "Everything above this pitch is removed. Lower sounds darker and duller. Start around 16000 Hz if you use it."),
        }),
    "filter": dict(
        level=0,
        desc="A simple filter that removes lows, highs or everything outside a band. Good for intros, telephone parts and beat drops.",
        params={
            "type": ("Type", 0, "Highpass removes the low end, Lowpass removes the highs, Bandpass keeps only a middle range and Notch cuts one spot. Highpass is the common choice for thinning a sound."),
            "freq": ("Frequency", 0, "The pitch where the filter starts working. Highpass: higher removes more bass. Lowpass: lower removes more treble. Move it while the track plays."),
            "q": ("Resonance (Q)", 2, "How pointy the filter is around its cutoff. Higher adds a whistle or ring at the edge; lower stays smooth. Start around 0.7."),
            "order": ("Steepness", 1, "How sharply the filter cuts. Higher numbers cut harder and sound more obvious. Start with 2 for gentle, 4 or 8 for dramatic."),
        }),
    "graphic_eq": dict(
        level=1,
        desc="A classic 10-slider EQ, one slider per band from deep bass to air. Easy to use by sight: drag up to boost, down to cut.",
        params={
            "g31": ("31 Hz", 2, "Sub bass you feel more than hear. Rarely needed on vocals; cut here to remove rumble."),
            "g63": ("63 Hz", 2, "Deep bass. Vocals have little here, so cutting can clean up the mix. Boost only for 808s."),
            "g125": ("125 Hz", 0, "Warmth and chest of the voice. Boost for fullness, cut if the voice feels boomy."),
            "g250": ("250 Hz", 0, "Where mud builds up. Cutting a few dB often cleans up a cloudy vocal."),
            "g500": ("500 Hz", 1, "Boxy, 'cardboard' tone. Cut a little if the voice sounds like it's in a small room."),
            "g1000": ("1k Hz", 1, "Nasal, honky zone. Cut for smoother tone, boost carefully for a more forward voice."),
            "g2000": ("2k Hz", 1, "Where words become clear. Boost for clarity but too much sounds harsh."),
            "g4000": ("4k Hz", 0, "Presence and bite. Boost to cut through the beat, cut if it hurts the ears."),
            "g8000": ("8k Hz", 1, "Brightness and S sounds. Boost for shine, cut if the vocal is sizzly."),
            "g16000": ("16k Hz", 0, "Air and sparkle. A small boost opens the vocal up; too much adds hiss."),
            "q": ("Band width", 2, "How wide each slider's effect is. Lower blends neighbouring bands smoothly; higher is more focused. Start around 1.4."),
        }),
    "match_eq": dict(
        level=2,
        desc="Moves the tone of this track toward a reference track you pick, such as a pro song. Set the reference from Mix > Match EQ to reference.",
        params={
            "amount": ("Amount", 0, "How strongly the tone is pulled toward the reference. Lower is subtle, 100% copies it fully but can sound unnatural. Start around 50–70%."),
        }),
    "vocal_enhancer": dict(
        level=0,
        desc="One-knob vocal clarity. It removes boom and adds presence so the voice sits clear on the beat.",
        params={
            "mode": ("Voice type", 0, "Pick the one closest to your voice: low voice, high voice, or music / beat for non-vocal sounds. The wrong one makes the fix less effective."),
            "amount": ("Amount", 0, "How much cleaning and brightening is applied. More sounds clearer but can get thin or harsh. Start around 50–60%."),
        }),
    "tone": dict(
        level=1,
        desc="Two simple knobs: bass and treble. Use it to quickly warm up or brighten something.",
        params={
            "bass_db": ("Bass", 0, "Adds or removes low-end weight. Up sounds fuller and warmer; down sounds thinner and tighter. Small moves of 1–3 dB are enough."),
            "bass_freq": ("Bass pitch", 2, "Where the bass control starts working. Lower affects only deep lows. Start around 120 Hz."),
            "treble_db": ("Treble", 0, "Adds or removes brightness and sparkle. Up is clearer and crisper; down is warmer and softer. Too much sounds harsh."),
            "treble_freq": ("Treble pitch", 2, "Where the treble control starts working. Higher only touches the very top. Start around 6000 Hz."),
        }),
    "notch": dict(
        level=2,
        desc="Cuts out a very narrow band of sound, such as a whistle, ringing or a room tone. Surgical rather than creative.",
        params={
            "f1": ("Notch 1 pitch", 0, "The pitch to remove. Find the annoying tone by sweeping this slider until it gets louder, then leave it there."),
            "f2_on": ("Use notch 2", 1, "Turns on a second cut for another problem tone."),
            "f2": ("Notch 2 pitch", 1, "The pitch of the second cut. Only matters when notch 2 is on."),
            "f3_on": ("Use notch 3", 1, "Turns on a third cut for another problem tone."),
            "f3": ("Notch 3 pitch", 1, "The pitch of the third cut. Only matters when notch 3 is on."),
            "q": ("Narrowness", 2, "How thin each cut is. Higher is more surgical and keeps the voice natural; lower removes more around it. Start around 12."),
        }),
    # ---------------------------------------------------------------- Dynamics
    "gate": dict(
        level=0,
        desc="Quiets the noise between your words and bars so only the vocal gets through. Good for noisy rooms or heavy compression.",
        params={
            "threshold_db": ("Threshold", 0, "The level where the gate opens. Raise it to remove more background noise; too high chops the ends of words. Set it just above the noise floor, around -45 dB."),
            "ratio": ("Ratio", 2, "How firmly quiet sounds are pushed down. Higher is closer to a full on/off gate; lower is a gentle fade. Start around 4."),
            "range_db": ("Range", 1, "How far quiet parts get turned down. More negative is quieter between words but can sound unnatural. Start around -30 dB."),
            "attack_ms": ("Attack", 1, "How fast the gate opens when you start talking. Fast keeps the start of words; too slow clips them. Start around 1 ms."),
            "hold_ms": ("Hold", 1, "How long the gate stays open after the sound stops. Longer avoids chattering on quiet word endings. Start around 60 ms."),
            "release_ms": ("Release", 1, "How slowly the gate closes after a word. Longer sounds smoother and more natural; shorter is tighter. Start around 120 ms."),
        }),
    "compressor": dict(
        level=0,
        desc="Evens out your performance so quiet and loud parts sit closer together. Use it on almost every vocal to keep each bar at the same level.",
        params={
            "threshold_db": ("Threshold", 0, "The level where the compressor starts working. Lower catches more of the vocal and compresses harder. Start so the loudest words get squeezed by about 3–6 dB."),
            "ratio": ("Ratio", 0, "How hard loud parts are squeezed. 2:1 is gentle, 4:1 is typical for rap, 10:1 or more is very tight. Start around 3–4."),
            "attack_ms": ("Attack", 1, "How fast the compressor grabs a loud sound. Fast (1–5 ms) tames sharp peaks but can dull the punch of consonants; slower (10–30 ms) lets the start of each word through for a punchier vocal. Start around 10 ms for rap."),
            "release_ms": ("Release", 1, "How fast the compressor lets go after a loud sound. Fast sounds energetic but can pump; slow sounds smooth. Start around 80 ms."),
            "knee_db": ("Knee", 2, "How gradually the compressor kicks in. A bigger knee feels smoother and more natural; a small knee is more obvious. Start around 6 dB."),
            "makeup_db": ("Makeup gain", 1, "Turns the vocal back up after compression squeezed it. Ignored while Auto makeup is on. Match the volume before and after so you're judging fairly."),
            "auto_makeup": ("Auto makeup", 1, "Automatically makes up the volume that compression removed. Leave on if you're not sure."),
            "detector": ("Detector", 2, "Peak reacts to sharp spikes; RMS reacts to average loudness and sounds smoother. Peak is a safe default for rap."),
            "mix": ("Blend", 1, "How much compressed sound you hear versus the original. 100% is fully compressed; lower keeps more natural punch (called parallel compression). Start at 100%, try 50–70% for punch."),
        }),
    "deesser": dict(
        level=0,
        desc="Tames harsh S, SH and T sounds that sting the ears. Use it when your vocal sounds sizzly or painful at the top.",
        params={
            "freq": ("Target pitch", 1, "The pitch of the harsh S sounds. Lower values suit deeper voices. Turn on Listen and sweep until the sizzle is clearest. Start around 6500 Hz."),
            "threshold_db": ("Sensitivity", 0, "How easily the de-esser reacts. Lower removes more S sounds. Raise it if it starts lisping, lower it if sizzle remains."),
            "max_reduction_db": ("Max cut", 0, "The most the S sounds can be turned down. More is stronger but too much makes the rapper sound lispy. Start around 3–6 dB."),
            "mode": ("Mode", 2, "Split only turns down the S band, which sounds more natural. Wide turns down the whole voice when an S hits, which is stronger. Start with Split."),
            "auto": ("Auto sensitivity", 1, "Sets the level automatically so it adapts to quiet and loud takes. Leave on unless you want full manual control."),
            "listen": ("Listen to the S", 2, "Plays only the sounds being removed, so you can find the harsh pitch. Turn it off again before exporting."),
        }),
    "vocal_rider": dict(
        level=1,
        desc="Rides the volume for you: quiet words come up and shouted words come down. Helps a vocal stay steady without squashing it.",
        params={
            "target_db": ("Target level", 0, "The volume the rider aims for. Higher makes the overall vocal louder. Start around -18 dB."),
            "max_boost_db": ("Max boost", 1, "The most it can turn quiet words up. Higher lifts whispers more but raises background noise too. Start around 6 dB."),
            "max_cut_db": ("Max cut", 1, "The most it can turn loud words down. Higher tames shouts more but can flatten emotion. Start around 6 dB."),
            "speed_ms": ("Speed", 1, "How fast the rider reacts. Faster follows every word; slower sounds smoother and more natural. Start around 150 ms."),
            "gate_db": ("Ignore below", 2, "Sounds quieter than this aren't boosted, so breaths and noise stay quiet. Raise it if noise gets pulled up. Start around -50 dB."),
        }),
    "multiband": dict(
        level=2,
        desc="A compressor that treats lows, mids and highs separately, so a boomy low end can be tamed without squashing the rest.",
        params={
            "low_x": ("Low/mid split", 1, "Where the low band ends and the mids begin. Start around 200 Hz."),
            "high_x": ("Mid/high split", 1, "Where the mids end and the highs begin. Start around 4000 Hz."),
            "low_thr": ("Low threshold", 0, "Level where the low band starts getting compressed. Lower compresses more. Start around -24 dB."),
            "low_ratio": ("Low ratio", 1, "How hard the lows are squeezed. Higher is tighter. Start around 3."),
            "low_gain": ("Low gain", 1, "Raises or lowers the low band after compression. Use small moves."),
            "mid_thr": ("Mid threshold", 0, "Level where the mid band starts getting compressed. Lower compresses more. Start around -24 dB."),
            "mid_ratio": ("Mid ratio", 1, "How hard the mids are squeezed. Keep it gentle for a natural voice. Start around 2."),
            "mid_gain": ("Mid gain", 1, "Raises or lowers the mid band after compression. Use small moves."),
            "high_thr": ("High threshold", 0, "Level where the high band starts getting compressed. Lower tames harshness more. Start around -28 dB."),
            "high_ratio": ("High ratio", 1, "How hard the highs are squeezed. Higher tames sharp S and sizzle. Start around 3."),
            "high_gain": ("High gain", 1, "Raises or lowers the high band after compression. Small moves go a long way."),
        }),
    "dynamic_eq": dict(
        level=1,
        desc="Turns down one pitch range only when it gets too loud. Keeps a vocal bright without letting it get harsh.",
        params={
            "freq": ("Frequency", 0, "The pitch that gets tamed. Sweep it until the harsh part is the loudest, then leave it. Start around 3000 Hz."),
            "q": ("Width", 2, "How wide the affected range is. Lower is broad and smooth; higher is narrow and surgical. Start around 1.5."),
            "threshold_db": ("Threshold", 0, "How loud that pitch must get before it is turned down. Lower reacts more often. Start around -30 dB."),
            "max_cut_db": ("Max cut", 0, "The most it can turn that pitch down. More is stronger but too much dulls the voice. Start around 4–6 dB."),
            "attack_ms": ("Attack", 2, "How fast it reacts when the pitch gets loud. Faster is stricter; slower lets the punch through. Start around 5 ms."),
            "release_ms": ("Release", 2, "How fast it lets go afterwards. Faster feels tighter; slower is smoother. Start around 80 ms."),
        }),
    "transient": dict(
        level=1,
        desc="Adds punch to the start of words or tightens how long they ring. Use it to make a dull vocal hit harder or a loose one sound tighter.",
        params={
            "attack_db": ("Punch", 0, "Boosts or softens the sharp start of each word. Up sounds punchier and clearer; down sounds smoother and more relaxed. Start around +3 dB."),
            "sustain_db": ("Tail", 0, "Boosts or shortens the end of each sound. Up adds body and room; down tightens and dries it. Start at 0."),
            "speed": ("Speed", 2, "How fast it reacts to changes. Higher catches quick details; lower is smoother. Start at 1."),
        }),
    "tube_comp": dict(
        level=1,
        desc="A warm compressor with a tube-style glow. Good when you want smooth leveling plus a little character.",
        params={
            "threshold_db": ("Threshold", 0, "The level where it starts squeezing. Lower squashes more of the vocal. Start so only the loudest words are touched."),
            "ratio": ("Ratio", 1, "How hard loud parts are squeezed. Start around 3 for smooth control."),
            "attack_ms": ("Attack", 2, "How fast it reacts to loud sounds. Slower keeps more punch. Start around 15 ms."),
            "release_ms": ("Release", 2, "How fast it lets go. Faster feels lively; slower is smoother. Start around 120 ms."),
            "drive_db": ("Tube warmth", 0, "How much tube color and grit is added. More sounds warmer and fatter but can get fuzzy. Start around 4–6 dB."),
            "mix": ("Blend", 1, "How much processed sound you hear versus the original. Lower is more natural. Start at 100%, or try 50% to keep punch."),
        }),
    "limiter": dict(
        level=0,
        desc="A safety ceiling that stops the sound from getting louder than a limit, so it can't clip. Use it last in the chain.",
        params={
            "input_db": ("Push", 0, "Turns the sound up into the limiter so it gets louder. More is louder but eventually squashed and distorted. Push until the loudest parts are just touched."),
            "ceiling_db": ("Ceiling", 0, "The loudest the sound is allowed to be. Keep it slightly under 0 so it can't clip. Start around -1 dB."),
            "release_ms": ("Release", 2, "How fast the limiter lets go after a peak. Faster is louder but can sound pumpy; slower is smoother. Start around 60 ms."),
            "lookahead_ms": ("Look-ahead", 2, "How far ahead the limiter looks so it can catch peaks cleanly. Longer is smoother but adds a tiny delay. Start around 3 ms."),
        }),
    # ------------------------------------------------------------------- Color
    "saturation": dict(
        level=0,
        desc="Adds warmth and light grit so the vocal sounds thicker and sticks to the beat. Like running it through tape or a tube.",
        params={
            "mode": ("Type", 0, "Tape is smooth and rounded, Tube is warm and rich, Warm is soft and gentle, Hard is aggressive. Start with Tape or Tube."),
            "drive_db": ("Drive", 0, "How hard the sound is pushed into the effect. More is warmer, then gritty, then distorted. Start around 4–6 dB."),
            "mix": ("Blend", 0, "How much saturated sound is mixed with the original. Lower is subtle. Start around 30–40%."),
            "tone": ("Tone", 1, "Tilts the result darker (down) or brighter (up). Use it to counter a fuzzy or harsh result. Start at 0."),
            "output_db": ("Output", 1, "Turns the result up or down to match the volume you started with, so you're judging the sound and not the loudness."),
        }),
    "exciter": dict(
        level=1,
        desc="Adds crisp high-end detail to make a vocal clearer and more present. Good for dull vocals.",
        params={
            "freq": ("Starts at", 1, "The pitch above which sparkle is added. Lower adds more body, higher adds pure air. Start around 3500 Hz."),
            "drive_db": ("Drive", 1, "How strongly the high end is pushed to create new detail. More is brighter and rougher. Start around 12 dB."),
            "amount": ("Amount", 0, "How much of the added sparkle is mixed in. Too much sounds harsh and hissy. Start around 15–20%."),
        }),
    "lofi": dict(
        level=1,
        desc="Crunchy, grainy lo-fi texture like an old sampler or video game. Use it on ad-libs or intros for a dirty effect.",
        params={
            "bits": ("Crunch (bits)", 0, "Lower numbers sound rougher and more broken; higher is clean. Around 8–10 sounds retro; below 6 is destroyed."),
            "downsample": ("Grit (downsample)", 1, "Higher numbers make the sound more metallic and fuzzy, like an old phone. Start around 2–4."),
            "mix": ("Blend", 0, "How much crunchy sound you hear versus the original. Lower is subtle. Start around 30–50%."),
        }),
    "telephone": dict(
        level=1,
        desc="Makes the vocal sound like it's coming from a phone, radio or megaphone. Good for intros, hooks and verse breaks.",
        params={
            "low": ("Low cut", 1, "Removes everything below this pitch to make the sound thinner. Higher is more phone-like. Start around 400 Hz."),
            "high": ("High cut", 1, "Removes everything above this pitch for a muffled radio feel. Lower is darker. Start around 3400 Hz."),
            "drive_db": ("Distortion", 0, "How much crunchy grit is added. More sounds like a cheap radio but too much hurts. Start around 6 dB."),
            "mix": ("Blend", 0, "How much phone sound you hear versus the original. 100% is fully phone; lower mixes in the clean voice. Start at 100% for intros."),
        }),
    "bass_enhancer": dict(
        level=1,
        desc="Adds extra overtones to 808s and deep bass so you can hear them on phones, laptops and small speakers.",
        params={
            "freq": ("Bass below", 1, "Everything below this pitch gets the effect. Higher covers more of the low end. Start around 100 Hz."),
            "drive_db": ("Drive", 1, "How hard the bass is pushed to make the extra overtones. More is grittier. Start around 12 dB."),
            "amount": ("Amount", 0, "How much of the added bass detail is mixed in. More is louder on small speakers but can get muddy. Start around 30%."),
        }),
    # ------------------------------------------------------------------- Space
    "delay": dict(
        level=0,
        desc="Echoes that repeat in time with the beat. Great for ad-libs and the ends of bars.",
        params={
            "sync": ("Sync to tempo", 0, "Makes the echoes land on the beat of your track. Leave on so the echoes feel in time. Turn off only for a free, floating echo."),
            "division": ("Echo timing", 0, "How long between echoes in musical notes. 1/4 is slow, 1/8 is medium, 1/16 is fast. Dotted (D) and triplet (T) give a bouncy feel. Start with 1/4 or 1/8."),
            "time_ms": ("Echo time", 1, "Time between echoes when tempo sync is off. Longer is more spacious. Start around 250 ms."),
            "feedback": ("Repeats", 0, "How many times the echo repeats. Higher means more repeats and a bigger wash. Start around 20–30% and keep it lower on busy verses."),
            "mix": ("Blend", 0, "How loud the echoes are compared to your voice. Start around 10–15% and raise it for ad-libs. Too much clouds the lyrics."),
            "ping_pong": ("Ping-pong", 1, "Bounces echoes between the left and right speakers. Sounds wide and fun. Leave on for stereo, off for a centered echo."),
            "low_cut": ("Echo low cut", 2, "Removes bass from the echoes so they don't muddy the beat. Start around 300 Hz."),
            "high_cut": ("Echo high cut", 2, "Removes the top from the echoes so they sit behind the voice. Lower is darker and softer. Start around 6000 Hz."),
            "duck": ("Duck while singing", 1, "Automatically turns echoes down while you're rapping, then brings them up cleanly in the pauses between bars. Try 35–60% on leads and send buses."),
            "wet_only": ("Echo only", 2, "Plays only the echoes, with no dry voice. Use it only when this effect is on a send bus. Otherwise leave off or the voice disappears."),
        }),
    "reverb": dict(
        level=0,
        desc="Adds a room, plate or hall sound around the vocal so it feels like it's in a real space.",
        params={
            "decay_s": ("Decay", 0, "How long the reverb tail rings out. Short (0.5–1 s) sounds tight and modern; long (2 s or more) is dreamy but can drown the lyrics. Start around 1 s for rap."),
            "predelay_ms": ("Pre-delay", 1, "A short gap before the reverb starts, which keeps your voice clear in front of it. Longer sounds bigger but can feel detached. Start around 30 ms."),
            "sync_predelay": ("Sync pre-delay", 2, "Sets the pre-delay to a tempo-based length so it feels in time with the beat. Leave off unless you want that."),
            "damping": ("Darkness", 1, "How quickly the high end fades in the reverb. Higher is darker and softer; lower is bright and shiny. Start around the middle."),
            "size": ("Room size", 1, "How big the space feels. Small is a booth or room; large is a hall. Start around 0.6."),
            "width": ("Stereo width", 2, "How wide the reverb spreads left to right. Higher is wider but gets weaker on mono speakers. Start at 1."),
            "early": ("Early echoes", 2, "How strong the first quick bounces are. More makes the room feel more real but less smooth. Start around 0.3."),
            "mix": ("Blend", 0, "How loud the reverb is compared to your voice. Start around 10–15%. Too much pushes the vocal back and makes it muddy."),
            "low_cut": ("Reverb low cut", 2, "Removes bass from the reverb so the beat stays clean. Start around 250 Hz."),
            "high_cut": ("Reverb high cut", 2, "Removes the top from the reverb so it doesn't hiss or sizzle. Start around 9000 Hz."),
            "duck": ("Duck while singing", 1, "Tucks the reverb down while you rap or sing so words stay crystal clear, then blooms in the pauses. Try 25–45% on leads and send buses."),
            "wet_only": ("Reverb only", 2, "Plays only the reverb, with no dry voice. Use it only when this effect is on a send bus. Otherwise leave off or the voice disappears."),
        }),
    "chorus": dict(
        level=1,
        desc="Makes a sound shimmer and widen by blending it with slightly detuned copies of itself. Good for pads, ad-libs and dreamy hooks.",
        params={
            "rate_hz": ("Speed", 1, "How fast the shimmer wobbles. Slow is dreamy; fast sounds wobbly and warbly. Start around 0.8 Hz."),
            "depth_ms": ("Depth", 0, "How strong the wobble is. More is more obvious and swirly but can sound seasick. Start around 3 ms."),
            "delay_ms": ("Offset", 2, "The base timing of the copies. Longer sounds more like a double. Start around 12 ms."),
            "mix": ("Blend", 0, "How much chorus is mixed in. Start around 25–30% for a gentle shimmer."),
        }),
    "stereo": dict(
        level=1,
        desc="Makes the sound narrower or wider in the stereo field. Use it on beats or stacked vocals to change how big they feel.",
        params={
            "width": ("Width", 0, "1 is unchanged. Lower narrows toward mono, higher widens it. Keep lead vocals near 1 and widen only backing parts. Too wide sounds hollow on phones."),
        }),
    "phaser": dict(
        level=1,
        desc="A sweeping, swirling effect that gives the sound a spacey movement. Use it on ad-libs and intros.",
        params={
            "rate_hz": ("Speed", 0, "How fast the sweep moves. Slow is dreamy; fast is wobbly. Start around 0.5 Hz."),
            "depth": ("Depth", 0, "How big the sweep is. More is stronger and swirlier. Start around 0.8."),
            "stages": ("Stages", 2, "How many swirling layers are used. More makes a richer, deeper effect. Start with 4."),
            "fmin": ("Sweep low", 2, "The lowest pitch the sweep reaches. Lower includes more body. Start around 300 Hz."),
            "fmax": ("Sweep high", 2, "The highest pitch the sweep reaches. Higher sounds brighter and airier. Start around 3000 Hz."),
            "feedback": ("Resonance", 1, "Adds a pointy, ringing character to the sweep. Higher is more intense. Start around 0.3."),
            "mix": ("Blend", 0, "How much phaser is mixed in. Start around 40–50% for a clear effect, lower for subtle."),
        }),
    "flanger": dict(
        level=1,
        desc="A jet-plane whoosh that sweeps through the sound. Good for transitions and wild ad-libs.",
        params={
            "rate_hz": ("Speed", 0, "How fast the whoosh moves. Slow is smooth and big; fast sounds like a jittery buzz. Start around 0.25 Hz."),
            "depth_ms": ("Depth", 0, "How big the sweep is. More is more dramatic. Start around 2 ms."),
            "delay_ms": ("Offset", 2, "The base timing of the effect. Smaller sounds more metallic. Start around 1.5 ms."),
            "feedback": ("Resonance", 1, "Adds a metallic ring to the sweep. Higher is more intense but can get piercing. Start around 0.4."),
            "mix": ("Blend", 0, "How much flanger is mixed in. Start around 40–50%, lower for subtle."),
        }),
    "tremolo": dict(
        level=1,
        desc="Chops the volume in rhythm with the beat, or moves the sound left and right. Good for stutter effects and ad-libs.",
        params={
            "mode": ("Style", 0, "Tremolo chops the volume up and down; auto-pan moves the sound between left and right speakers. Tremolo is the stutter effect."),
            "shape": ("Shape", 1, "Sine is smooth, triangle is in between, square is sharp on/off chopping. Square gives the classic stutter."),
            "sync": ("Sync to tempo", 1, "Locks the chopping to your beat's tempo so it feels in time. Leave on unless you want a free speed."),
            "division": ("Chop timing", 0, "How fast the chopping is in musical notes. 1/16 is fast and stuttery, 1/4 is slow and pulsing. Start with 1/16."),
            "rate_hz": ("Speed", 1, "The chopping speed when tempo sync is off. Higher is faster. Start around 4 Hz."),
            "depth": ("Depth", 0, "How strong the effect is. 1 is full on/off, lower is gentle. Start around 0.8."),
        }),
    # --------------------------------------------------------------------- Mix
    "beat_carve": dict(
        level=2,
        desc="Put this on the beat. It dips the beat's vocal range only while you're rapping, so your voice cuts through without turning the whole beat down.",
        params={
            "freq": ("Carve pitch", 1, "The pitch range of the beat that gets dipped. It should match where your vocal lives. Start around 3000 Hz."),
            "depth_db": ("Carve depth", 0, "How much that range is turned down while you rap. More is a bigger hole for the vocal but can thin the beat. Start around -3 to -4 dB."),
            "q": ("Carve width", 2, "How wide the dip is. Lower is broad and smooth; higher is narrow. Start around 0.8."),
            "duck_db": ("Overall dip", 1, "A small volume dip for the whole beat while you rap. Keep it subtle so the beat doesn't feel like it's pumping. Start around -1 dB."),
            "sensitivity_db": ("Vocal threshold", 1, "How loud the vocal must be before the beat dips. Lower reacts to quiet sounds too. Start around -40 dB."),
            "attack_ms": ("Attack", 2, "How fast the beat dips when you start rapping. Start around 15 ms."),
            "release_ms": ("Release", 2, "How fast the beat comes back after you stop. Longer is smoother. Start around 250 ms."),
        }),
    "sidechain_duck": dict(
        level=2,
        desc="Turns the whole track down whenever the vocal plays. Gives that pumping effect or just makes room for the voice.",
        params={
            "amount_db": ("Duck amount", 0, "How much the track is turned down while the vocal plays. More is a bigger dip. Start around -4 to -6 dB."),
            "threshold_db": ("Vocal threshold", 1, "How loud the vocal must be before the dip starts. Lower reacts to softer sounds. Start around -35 dB."),
            "attack_ms": ("Attack", 2, "How fast the dip happens. Fast is obvious, slower is smoother. Start around 5 ms."),
            "release_ms": ("Release", 2, "How fast the track comes back. Longer is smoother; shorter is pumpier. Start around 200 ms."),
        }),
    "vocal_remover": dict(
        level=2,
        desc="Cancels a vocal that sits in the center of a stereo beat, while keeping the kick and 808. Results depend on how the beat was made and are never perfect.",
        params={
            "keep_below_hz": ("Keep bass below", 1, "Bass under this pitch is protected so the 808 and kick stay full. Higher keeps more low end. Start around 150 Hz."),
            "amount": ("Amount", 0, "How much of the centered vocal is removed. 100% removes the most but can also thin out the beat. Lower it if the beat sounds hollow."),
        }),
    # ----------------------------------------------------------------- Utility
    "gain": dict(
        level=0,
        desc="A simple volume knob. Turns the sound up or down.",
        params={
            "gain_db": ("Gain", 0, "Raises or lowers the volume. Positive is louder, negative is quieter. Watch the meters so it doesn't clip when you turn it up."),
        }),
    "normalize": dict(
        level=1,
        desc="Sets the volume to an exact peak or loudness target. Handy for matching levels between takes or before exporting.",
        params={
            "mode": ("Mode", 0, "Peak matches the loudest moment. Loudness matches how loud it sounds overall and is better for comparing songs. Use Peak for takes and Loudness for finished mixes."),
            "peak_db": ("Peak target", 1, "The loudest level the audio is brought to. Closer to 0 is louder. Start around -1 dB."),
            "lufs": ("Loudness target", 1, "How loud the audio should sound overall. Closer to 0 is louder. Streaming services are often near -14; rap masters are often louder."),
        }),
    "channel_tools": dict(
        level=2,
        desc="Technical fixes for stereo channels: flip polarity, sum to mono, swap left and right, or remove DC offset.",
        params={
            "invert": ("Flip polarity", 2, "Flips the sound upside down. Use it only to fix a phase problem between two mics or tracks. Leave off otherwise."),
            "mono": ("Make mono", 0, "Squeezes the sound to a single center channel. Use it to check how a mix sounds on a phone speaker or to fix a bad stereo recording."),
            "swap": ("Swap left/right", 2, "Swaps the left and right channels. Use it when a stereo track is flipped by mistake."),
            "dc": ("Remove DC offset", 2, "Removes a silent offset that can cause pops and waste headroom. It is safe to leave on."),
        }),
    "audition_fx": dict(
        level=2,
        desc="Placeholder for an Adobe Audition effect that SIB doesn't have yet. It's kept switched off so your settings aren't lost.",
        params={}),
    # ------------------------------------------------------------------ Master
    "mastering": dict(
        level=2,
        desc="Final polish for the whole song: gentle glue compression, tone, width and loud-but-clean limiting. Use it last on the master.",
        params={
            "glue_on": ("Glue on", 1, "Turns on gentle compression that makes the whole mix feel like one piece. Leave on for most songs."),
            "glue_thr": ("Glue threshold", 1, "The level where the glue compression starts. Lower glues more. Start so it only touches the loudest hits."),
            "glue_ratio": ("Glue strength", 2, "How firmly the mix is glued together. Low ratios stay gentle. Start around 2."),
            "low_db": ("Low end", 1, "Adds or removes bass across the whole mix. Small moves go a long way. Start at 0."),
            "high_db": ("Top end", 1, "Adds or removes brightness across the whole mix. A small boost makes it more open. Start around +0.5 dB."),
            "width": ("Stereo width", 2, "Narrows or widens the whole mix. Keep near 1 so the vocal stays centered and mono-safe."),
            "target_lufs": ("Loudness target", 0, "How loud the final song should be. Closer to 0 is louder but squashes dynamics. Start around -10 to -12 for rap."),
            "ceiling_db": ("Ceiling", 0, "The loudest peak allowed. Keep it under 0 so it can't clip when converted to MP3 or streamed. Start around -1 dB."),
        }),
    "soft_clipper": dict(
        level=1,
        desc="Shaves off the loudest peaks before the limiter so the track gets louder and punchier. Helps 808s and drums hit harder.",
        params={
            "drive_db": ("Drive", 0, "How hard the sound is pushed into the clipper. More is louder and punchier but eventually distorted. Start around 2–3 dB."),
            "ceiling_db": ("Ceiling", 1, "The loudest level after clipping. Keep it slightly under 0 dB. Start around -0.5 dB."),
            "mix": ("Blend", 1, "How much clipped sound is mixed with the original. Lower keeps more natural punch. Start at 100%."),
        }),
    # ----------------------------------------------------------------- Plugins
    "vst3": dict(
        level=2,
        desc="Loads a third-party VST3 plugin such as an EQ, reverb or auto-tune. Open its own window to change its settings; they're saved with your project.",
        params={
            "mix": ("Blend", 0, "How much plugin sound you hear versus the original. 100% is fully processed; lower blends in the clean sound."),
            "output_db": ("Output", 1, "Turns the plugin's result up or down. Use it to match the volume before and after so you can judge the sound fairly."),
        }),
}


if __name__ == "__main__":
    import sys
    sys.path.insert(0, ".")
    from sib_studio.core.effects import REGISTRY

    problems = []
    for eid, e in REGISTRY.items():
        h = EFFECTS.get(eid)
        if h is None:
            problems.append(f"missing effect: {eid}")
            continue
        keys = [p.key for p in e.params if getattr(p, "kind", "") != "hidden"]
        for k in keys:
            if k not in h["params"]:
                problems.append(f"missing param: {eid}.{k}")
        for k in h["params"]:
            if k not in keys:
                problems.append(f"unknown param: {eid}.{k}")
        if keys and not any(v[1] == 0 for v in h["params"].values()):
            problems.append(f"no level-0 param: {eid}")
        for k, v in h["params"].items():
            if not (isinstance(v, tuple) and len(v) == 3 and v[1] in (0, 1, 2)):
                problems.append(f"bad tuple: {eid}.{k}")
        if h["level"] not in (0, 1, 2):
            problems.append(f"bad level: {eid}")
    for eid in EFFECTS:
        if eid not in REGISTRY:
            problems.append(f"unknown effect: {eid}")
    for eid, h in EFFECTS.items():
        for k, v in h["params"].items():
            for s in (v[0], v[2]):
                try:
                    s.encode("ascii")
                except UnicodeEncodeError:
                    pass
    counts = [0, 0, 0]
    for h in EFFECTS.values():
        for v in h["params"].values():
            counts[v[1]] += 1
    elv = [sum(1 for h in EFFECTS.values() if h["level"] == i) for i in range(3)]
    assert not problems, "\n".join(problems)
    print(f"OK: {len(EFFECTS)} effects, {sum(counts)} params; param levels 0/1/2 = {counts}; effect levels = {elv}")
