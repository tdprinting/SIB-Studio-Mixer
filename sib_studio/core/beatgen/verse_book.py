"""Original offline writing prompts. A verse and its refrain share a scene.

Each theme starts with rap, melodic trap, R&B, country, then a flexible
fifth option. Keep a scene together when switching sections. The caller
can select another index to move to a new image or point of view.
"""
from __future__ import annotations

import re


_SCENES = {
    "Come-up": (
        (("Two bus rides for a ten-minute set", "Now the driver wants a signed cassette"),
         ("From the back row to the bill", "I know every seat here still")),
        (("First show, six people in the rain", "All six backstage when they called my name"),
         ("Six voices in the rain", "Still louder than my name")),
        (("We shared one coat outside the ticket line", "Now your name's up there in lights with mine"),
         ("Come stand in the light", "You kept me warm that night")),
        (("I hung the lights above this county fair", "Tonight they're spelling out my name up there"),
         ("Same old boards beneath my feet", "New boots keeping time with me")),
        (("I wrote the rent in red above the sink", "This month I crossed it out in fountain ink"),
         ("Leave that red pen in the drawer", "We don't need it anymore")),
    ),
    "Money": (
        (("First big check, I put a roof on the place", "Next rain came, saw a grin on her face"),
         ("Paid in full, dry inside", "Let it pour all Friday night")),
        (("My first free Friday since the rent went up", "I watched the sun come through a paper cup"),
         ("Let it sit, let it stay", "I got nothing due today")),
        (("We split a peach above a paper plate", "Two paychecks cleared, you still like cheap dates"),
         ("Keep the change, keep the car", "Take me where the peaches are")),
        (("Sold that mare to keep the well pump on", "Now the grass is green and she's long gone"),
         ("Well runs cold, grass grows tall", "Still no footsteps in that stall")),
        (("Jar full of quarters, change for the train", "By June we rolled enough to see Maine"),
         ("Roll it up, count it twice", "Two train seats at half the price")),
    ),
    "Grind": (
        (("Punch out at ten, punch in on the tape", "Same sore wrist, different kind of ache"),
         ("Clock me out, count me in", "Hear those little reels spin")),
        (("Cold fries in the bag by the screen", "Still chasing that note from my dream"),
         ("Run it back, one more try", "Hear the birds outside")),
        (("I sing it soft so the baby sleeps", "My lowest note's the one we keep"),
         ("Turn me down, leave it low", "That's the take, don't let it go")),
        (("That metronome was louder than my thumb", "By three a.m. I made that banjo hum"),
         ("Half a song, half past three", "One more chord and I'll be free")),
        (("I heard the room go quiet on take nine", "By twenty-two I'd found the missing line"),
         ("Back it up, let me hear", "Where the words fell clear")),
    ),
    "Pain": (
        (("They brought food, filled the fridge to the top", "A week went by, then the doorbell stopped"),
         ("It's the quiet after that", "When I wish they'd all come back")),
        (("I pay the bill on your old mobile phone", "Your voice says leave a message at the tone"),
         ("Let it ring, let it ring", "I still need to hear one thing")),
        (("I laugh too hard when there's a lull in the room", "I used to trade a little look with you"),
         ("There's a pause I can't get through", "That's where I would look at you")),
        (("They put your coat up on a folding chair", "For half a second I could see you there"),
         ("Leave it hanging by the door", "Let me have that second more")),
        (("I made it through the service dry and proud", "Then your favorite ad came on too loud"),
         ("One dumb jingle in the car", "Took me right back to your arms")),
    ),
    "Loyalty": (
        (("You packed the van for my first little show", "Now the contract says you get the whole front row"),
         ("Front row, take a seat", "This one's on me")),
        (("Ran out of gas on the road by the lake", "You brought a full can and my birthday cake"),
         ("If I make it home by ten", "It's you and that old van again")),
        (("You knew to knock twice, then use your key", "Brushed out my hair and let me be"),
         ("Stay till I can face the day", "You don't have to know what to say")),
        (("The night my barn came down in sheets of tin", "You showed at six with half your kin"),
         ("Truck by truck, board by board", "By sundown we had a door")),
        (("I saved your place through every empty year", "The chair still squeaks, sit down right here"),
         ("Pull it close, take your time", "Your side's right next to mine")),
    ),
    "Betrayal": (
        (("You told my business like a joke at the bar", "Even used my voice, got the laugh, went too far"),
         ("Who gave you the right", "To sell my worst night")),
        (("First red light I said, nobody knows", "Two more lights, they're blowing up my phone"),
         ("How'd it get around", "Before I got across town")),
        (("She wore the shade I left inside your car", "Said you picked it out for her in March"),
         ("How'd my red get on her lips", "Who taught you a lie like this")),
        (("You shook my hand and swore the land was mine", "Your brother got the deed at closing time"),
         ("You can keep the family name", "I won't shake that hand again")),
        (("You gave my spare to somebody new", "She knew her way around my kitchen too"),
         ("Your key, same old lock", "Who else knows the way to knock")),
    ),
    "Love": (
        (("Your half of the closet took a little of mine", "I slid my shirts down, never drew a line"),
         ("Make some room, let it grow", "I like where your things go")),
        (("Your head on my sleeve, last stop gone by", "I could wake you up, but I like this ride"),
         ("Ride one more stop with me", "Let the city fall asleep")),
        (("You hum the bass, I take the high part", "We miss our turn when the harmonies start"),
         ("Go around the block again", "I like where our voices blend")),
        (("Your coffee ring sits just inside of mine", "Two mornings on the same old piece of pine"),
         ("Leave those circles on the wood", "That's how I know we got it good")),
        (("You leave the last ripe berry in the bowl", "I save the crunchy corner of the roll"),
         ("One for you, one for me", "That's our kind of poetry")),
    ),
    "Heartbreak": (
        (("Changed the lock, got caught by a smaller thing", "Your little plastic tag on my key ring"),
         ("Keys still make that sound", "Even with you out of town")),
        (("Your exit's closed, they tore up the lane", "I slowed down there out of habit anyway"),
         ("Tell me how I still turn", "Where the road used to curve")),
        (("I let your record play past the last word", "That little click's the hardest sound I've heard"),
         ("Take your time, take your time", "Let it click a little while")),
        (("I patched that screen that caught your old blue jeans", "Now I miss the way you leaned against the seams"),
         ("Swing shut, baby, stay shut", "I fixed that screen for both of us")),
        (("I ordered one, they brought a second glass", "I let it sit until the train went past"),
         ("One for me, one for you", "One old habit coming through")),
    ),
    "Street": (
        (("The grocer kept our tabs in a book", "Our whole block ate off the chances he took"),
         ("Keep that little blue light on", "Half the block still walks you home")),
        (("Blue flash on the ceiling at three", "My little brother counts the lights with me"),
         ("Count to four, back to sleep", "Let the bus roll down our street")),
        (("The laundromat is playing something slow", "Another quarter just to dance before we go"),
         ("Spin it round, spin it round", "Last slow dance in this town")),
        (("They paved the road that used to eat our tires", "Still got shoes up on the telephone wires"),
         ("Roll on slow, look both ways", "Kids still own this street by day")),
        (("Fresh white paint across the bakery sign", "I can read the old one if the sun hits right"),
         ("Look again, underneath", "That's the street I used to see")),
    ),
    "Family": (
        (("Dad kept a tape of my first little show", "Half of it's his thumb, half him yelling go"),
         ("Play that shaky tape again", "I just want to hear him yell")),
        (("My sister and I on the back porch swing", "We still go quiet when the screen door sings"),
         ("Hear that hinge, there she goes", "Mama knows when we're close")),
        (("My daughter's singing while I rinse her hair", "And there's my mother's alto, clear as air"),
         ("Three of us in one small room", "Every time she sings that tune")),
        (("We measured every kid against that frame", "Grandpa shrank an inch, we wrote his name"),
         ("Mark it twice, make it plain", "Every inch has got a name")),
        (("There's an extra leaf behind the kitchen door", "One quick pull, we got room for four more"),
         ("Bring a chair, make it two", "There's a place for both of you")),
    ),
    "Faith": (
        (("I went in late, tried to slip down the side", "That lady in the third row scooted over, smiled"),
         ("There's a seat for me", "Right where I can breathe")),
        (("I said a little prayer in the checkout line", "Lady at the register said, take your time"),
         ("I heard grace, clear as day", "In the words we always say")),
        (("I lost the words halfway through the hymn", "You held my note till I came back in"),
         ("Hold it there, hold it true", "Let me find my way through you")),
        (("My daddy prayed beside a busted plow", "Then grabbed a wrench to show the good Lord how"),
         ("Hands together, sleeves rolled high", "Faith gets dirt on it sometimes")),
        (("I asked for help and felt the phone light up", "My neighbor had a thermos and two cups"),
         ("Small amen, big enough", "Steam rising from a paper cup")),
    ),
    "Flex": (
        (("Fresh crease, cheap tee, still shut down the shoot", "Had the stylist taking notes on my boots"),
         ("Cost me ten, looks like more", "They keep asking, what store")),
        (("Left my chain on the sink in the suite", "Still got flashbulbs following my feet"),
         ("Look my way, no gold", "I can make a plain tee glow")),
        (("I walk in late, the band goes half speed", "That little pause is all the proof I need"),
         ("Slow it down, let it play", "Every mirror looks my way")),
        (("That old blue truck they laughed at last July", "Just dragged their shiny new one up the drive"),
         ("Hook it up, hold on tight", "Old blue's pulling chrome tonight")),
        (("The tailor pinned my name inside the seam", "Half the room is dressed like last year's me"),
         ("Check the cut, check the fit", "I was first to wear it")),
    ),
    "Fame": (
        (("Crowd knew the words I forgot on the flight", "Ten thousand people got the last line right"),
         ("Sing it back, help me out", "That's my voice inside that crowd")),
        (("My name in lights through a hotel blind", "My real name's on the call I just declined"),
         ("Say my name how you do", "I sound like me with you")),
        (("I took a bow and left the flowers there", "I saved the note you folded up so square"),
         ("After all that sound", "It's your words I carry out")),
        (("My hometown paper got my last name wrong", "Mom framed the page and hung it all year long"),
         ("There I am, crooked frame", "Mama loves that misspelled name")),
        (("I know the sound of every backstage door", "I miss the one that scraped our kitchen floor"),
         ("Lights go down, curtains close", "Take me where the screen door groans")),
    ),
    "Mind": (
        (("Three things I can touch, two things I can hear", "One slow breath, let the room reappear"),
         ("Count me back into the room", "One more breath and I'll be through")),
        (("My head runs laps at a quarter past two", "I walk barefoot down the hall to you"),
         ("One floorboard at a time", "Walk me out of my mind")),
        (("You drew a circle on my palm in blue", "I follow it around when I miss you"),
         ("Round and round I go", "Till my breathing slows")),
        (("I stack the split oak straight along the shed", "One row done, a little less in my head"),
         ("Swing it high, split it slow", "Let the axe fall, let it go")),
        (("I wrote tomorrow on a grocery list", "Folded it up and let tonight exist"),
         ("Leave tomorrow on the shelf", "Keep tonight here for myself")),
    ),
    "Night": (
        (("That last train shakes the coins in the tray", "My downstairs neighbor's just starting his day"),
         ("Lights go out, lights come on", "Somebody works till dawn")),
        (("Red motel light blinking on my sheets", "Every third blink it forgets the beat"),
         ("Blink twice, miss one", "Stay up till the buses run")),
        (("Our shadows meet before we cross the street", "A little closer every time we breathe"),
         ("Meet me at the yellow light", "Let it change a hundred times")),
        (("A freight train lays a low note on the hill", "The crickets take it higher when it's still"),
         ("Keep that low note rolling by", "Let the crickets take the high")),
        (("That all-night diner serves a slice of pie", "The color of the four o'clock sky"),
         ("Coffee dark, cherry red", "One more hour before bed")),
    ),
    "Legacy": (
        (("I showed the kid next door my first four bars", "Now I hear his little brother out in the yard"),
         ("Four bars through the wall", "Now he's writing for us all")),
        (("Put my voice on a tape for when you're grown", "Flip it over, leave a message of your own"),
         ("Turn it over, press rewind", "Your first song backed with mine")),
        (("She taught me how to bend a note in two", "I hear it every time I sing to you"),
         ("Listen close, there she is", "In the way I sing like this")),
        (("His hammer's got a dent beside the grip", "My boy put one beside it when he slipped"),
         ("One old handle, two new hands", "Both dents fit inside my hand")),
        (("I wrote the date beneath the final stair", "Somebody fixing it will find me there"),
         ("When the boards come loose", "Leave a little mark here too")),
    ),
    "Party": (
        (("Couch in the hall, rug rolled by the wall", "Two kicks in, there goes the mirror ball"),
         ("Floorboards talk, bass talks back", "Put another spin on that")),
        (("My shoes light up in the spill on the floor", "I said I was leaving three songs before"),
         ("One more, then I'm gone", "I said that three songs ago")),
        (("The ice gave out around a quarter to two", "My drink went warm while I danced with you"),
         ("Let it melt, let it slide", "I got nowhere else tonight")),
        (("They ran a cord out through the kitchen door", "Two porch lights and a plywood floor"),
         ("Kick that dust off, come on in", "Let the fiddle start again")),
        (("The birthday girl's up dancing on a chair", "One red heel and one foot hanging bare"),
         ("One shoe gone, one shoe on", "She's been dancing all night long")),
    ),
    "Road": (
        (("State line, brake lights, hard rain on the hood", "One mile more and the signal quits for good"),
         ("No bars, got a full tank", "Two more towns till the riverbank")),
        (("Your note in the glove box is faded and gray", "I've read it at every stop on the way"),
         ("Write it down, leave it there", "I'll read it halfway to nowhere")),
        (("My hand goes dancing in the passing air", "Your fingers find the beat against my chair"),
         ("Take the long way, take it slow", "Let the mile signs come and go")),
        (("Every mile the station fades a little more", "That last clear note was back at forty-four"),
         ("Sing the rest from memory", "Till the next town comes in clear")),
        (("Three exits back I saw the morning break", "Now it's burning gold across the lake"),
         ("Windows down, daylight in", "Let the road unroll again")),
    ),
    "Hope": (
        (("Vacant lot, broke glass, weeds by the gate", "Now it's fresh greens on a kid's lunch plate"),
         ("Look at that, pushing through", "Give it rain, give it room")),
        (("First time in weeks I bought something green", "Set it where the morning hits the screen"),
         ("Grow a little, I'll try too", "I'll get up to water you")),
        (("I caught myself picking a paint shade today", "I hadn't made a plan since you went away"),
         ("Maybe blue, maybe white", "I can see next spring tonight")),
        (("A week of frost took half the orchard down", "I saw a spot of pink from lower ground"),
         ("One pink blossom on the tree", "That's enough to bet on spring")),
        (("I bought two tickets for a show in May", "It felt so good to count that far away"),
         ("Put a circle round that date", "I got something worth the wait")),
    ),
    "Hometown": (
        (("They moved the bus stop right across the street", "My feet still take me where we used to meet"),
         ("Same old route, different view", "Still the same walk home to you")),
        (("That water tower pokes above the trees", "I lose ten years when it looks back at me"),
         ("There it is, faded blue", "I was seventeen with you")),
        (("The woman at the counter knows my face", "She pours it black and leaves a little space"),
         ("One more cup, just the same", "No one has to ask my name")),
        (("The high school changed its colors twice since then", "Our names still show beneath the visitor bench"),
         ("New colors, same old crowd", "Friday night still shakes this town")),
        (("I took a picture of the empty lot", "My brother sent one back of what was on that spot"),
         ("Line them up, old and new", "I can see the town through you")),
    ),
}
THEMES = tuple(_SCENES)

# Common concepts that the general rhyme helper does not distinguish.
# Prefer an explicit subject over a mood, e.g. "sad song about my sister".
_SUBJECTS = {
    "Heartbreak": "heartbreak|breakup|break up|broken heart|divorce|ex wife|ex husband|missing you|lost love|goodbye",
    "Betrayal": "don t trust|can t trust|trust issues|backstabbed|backstabbing|double crossed|two faced|cheating|betrayed|fake friends",
    "Loyalty": "day ones|best friend|true friends|friendship|ride together",
    "Pain": "loss|losing someone",
    "Come-up": "came up|come up|coming up|made it|from nothing|underdog|making it|rags to riches",
    "Hometown": "home town|small town|back home|coming home|growing up|childhood",
    "Road": "road trip|driving|drive|highway|back roads|open road|cruising|travel",
    "Party": "party|club|dance|birthday|celebration|celebrate|going out",
    "Hope": "second chance|fresh start|moving on|moving forward|new beginnings|starting over|recovery|healing",
    "Love": "wedding|anniversary|marriage|wife|husband|girlfriend|boyfriend|crush|falling in love",
    "Family": "parents?|grandkids|grandfather|grandmother|brothers and sisters|my (?:sister|brother|dad|mom|father|mother|son|daughter|kids)",
    "Faith": "prayer|gospel|religion|christian",
    "Mind": "demons|anxiety|self doubt|in my head|panic|overthinking|burnout|worry|insomnia",
    "Grind": "working|night shift|overtime|recording|studio",
    "Money": "payday|rent|bills|getting paid",
    "Night": "after hours|neon",
}
_MOODS = {
    "Pain": "sad|hurt|sorrow|mourning|heavy|emotional|melancholy",
    "Heartbreak": "lonely|bittersweet|heartbroken",
    "Love": "romantic|tender|intimate|sweet",
    "Flex": "confident|cocky|bragging|aggressive|defiant|swagger",
    "Grind": "motivated|motivation|ambitious|focused|determined",
    "Hope": "hopeful|happy|optimistic|uplifting|inspiring",
    "Party": "hype|fun|upbeat|energetic",
    "Mind": "anxious|reflective|stressed|restless",
    "Night": "dark|mysterious|dreamy|chill|moody|atmospheric|late night",
    "Hometown": "nostalgic|nostalgia|memories",
}


def _words(text):
    return " ".join(re.findall(r"[a-z0-9]+", (text or "").casefold()))


def _match(text, cues):
    for theme, terms in cues.items():
        if re.search(r"\b(?:" + terms + r")\b", text):
            return theme
    return None


def topic(text: str) -> str | None:
    """Resolve a concept or mood. Unknown subjects stay available to the caller."""
    text = _words(text)
    if not text:
        return None
    for name in THEMES:
        if text == _words(name):
            return name
    event = _event(text)
    if event:
        return _STORIES[event][0]
    name = _match(text, _SUBJECTS)
    if name:
        return name
    for name in THEMES:
        if f" {_words(name)} " in f" {text} ":
            return name
    from .. import writing
    # The rhyme helper includes moods as keywords. Test specific words
    # first so a phrase like "dark song about my mom" stays about family.
    specific = " ".join(w for w in text.split() if not _match(w, _MOODS)
                        and w not in ("trap", "rap", "soul", "drill", "country"))
    themes = writing.detect_themes(specific, top=1)
    if themes:
        return themes[0][0]
    return _match(text, _MOODS)


# A possession ("lost my brother's coat") is a different story from
# losing the person. Match passing as a euphemism only at a boundary,
# so a father passing on his guitar or passing a truck is still alive.
_KIN = (r"(?:mother|father|dad|mom|mama|momma|daddy|pops|brother|sister|son|daughter|child|"
        r"friend|grandma|grandpa|grandfather|grandmother|wife|husband|aunt|uncle|cousin)")
_PERSON = rf"(?:my|our) (?:(?:little|big|older|younger|only|baby|best|closest|dear) )?{_KIN}(?! s\b)"
_PASS = (r"(?:passed|passing)(?: away|(?: on)?(?=$| (?:last|this|yesterday|today|tonight|"
         r"before|after|when|while|and|in \d{4}|on (?:monday|tuesday|wednesday|thursday|friday|saturday|sunday))\b))")
_GRIEF = (rf"(?<!never )(?<!almost )(?<!not )(?:lost|losing|buried|burying) {_PERSON}"
          r"(?! (?:in (?:a|the) crowd|at (?:a|the) (?:mall|store))\b)|"
          rf"(?:he|she|you|they|who|{_KIN}) (?:died(?! laughing\b)|dying(?! to\b)|(?:s )?{_PASS})|"
          rf"(?:the )?(?:death|passing|loss) of {_PERSON}|"
          r"lost a loved one|gone too soon|funeral|grieving|(?<!never )(?<!not )passed away|cemetery|mourning|grief")


# Each scene has two detailed couplets, two shorter ones for a tight
# delivery and two hook couplets. Keep new lines self-contained so a
# writer can swap in a personal bar. Sequence comes from the lyric sheet.
_STORIES = {
    "unsaid": (
        "Pain", r"(?:never|didn t|couldn t|did not|could not) (?:get |got |getting )?(?:a |the )?"
                r"(?:chance )?(?:to )?say (?:goodbye|good bye|bye)|no chance to say goodbye",
        ("I start a letter with the words I missed", "A second page and I'm still making lists",
         "I fold the paper down to pocket size", "It rides along with me on every drive",
         "A page a day", "Still more to say",
         "I fold the page tight", "It rides with me at night"),
        ("I still write to you", "One more page or two",
         "I carry the words", "You never heard"),
    ),
    "papers": (
        "Heartbreak", r"divorce papers|(?:signed|signing|served|filed|filing) (?:me |you )?"
                      r"(?:(?:the|our|those|for a|for) )?divorce",
        ("The clerk slid both the copies down the line", "I reached for yours, you had to point to mine",
         "I held the door before I thought it through", "My hand still knows the things it does for you",
         "Two names in blue", "One copy for you",
         "I hold the door", "Like a thousand times before"),
        ("Mine and yours", "I still say ours",
         "One copy each", "Still learning how to speak"),
    ),
    "backseat": (
        "Pain", r"(?<!never )(?<!not )(?<! t )(?<!dont )(?<!didnt )(?<!no longer )"
                r"(?:sleep|slept|sleeping|live|lived|living) (?:in|out of) (?:the back of )?"
                r"(?:my|our|the|a) (?:old )?(?:car|truck|van|chevy|pickup)",
        ("I fold my coat and tuck it by my ear", "The cleaning crew will be the first ones here",
         "My work shirt hangs behind the driver's seat", "I press the wrinkles out across my knees",
         "Coat for a bed", "One sleeve under my head",
         "Dawn on the glass", "The first bus rolls past"),
        ("Give me till the light", "Just one quiet night",
         "Let me sleep till dawn", "Then I'll be gone"),
    ),
    "estranged": (
        "Family", r"(?:never knew|never met|don t know) my (?:dad|father|mother|mom|mama)|"
                  r"(?:not having|grew up without|growing up without|never had|don t have) (?:a|my) (?:dad|father|mom|mother|mama)(?! s\b)|"
                  r"my (?:father|mother|dad|mom|mama) (?:left(?! (?:me |us )?(?:his|her|my|a|an|the) )|walked out|was never there)",
        ("They say I make the same face when I laugh", "I check the mirror for the other half",
         "I filled the family tree in pencil first", "That empty branch was all the teacher circled",
         "I get that look", "From a face in a book",
         "They say I sound like you", "How would I know it's true"),
        ("Whose eyes are these", "Looking back at me",
         "I know my name", "Who gave me this face"),
    ),
    "visits": (
        "Family", r"miss(?:ing)? my (?:daughter|son|kids|child|little girl|little boy)|custody|"
                  r"(?:son|daughter|kids|little girl|little boy) (?:keeps? )?ask(?:s|ing)? why i m gone",
        ("I count the sleeps the way you taught me to", "I cross one off and send a kiss to you",
         "Your little shoes are lined up by the stairs", "I take my boots off just to leave them there",
         "Five sleeps to go", "You count them slow",
         "One tick in blue", "One day closer to you"),
        ("How many sleeps", "Till you're here with me",
         "Count down with me", "Five, four, three"),
    ),
    "collect": (
        "Family", r"(?:brother|sister|mom|dad|friend|son|daughter|man|girl|wife|husband|cousin) "
                  r"(?:(?:s|is|in|to) )?(?:doing time|locked up|jail|prison|behind bars)",
        ("I pick up on the first ring every time", "A stranger reads the minutes on the line",
         "We race to fit the week into a call", "Then sit there saying nothing much at all",
         "A voice counts down", "Tell me how you sound",
         "Three beeps, one click", "Those minutes go quick"),
        ("Stay on the line", "I'll spend my last dime",
         "Keep talking to me", "Right through the beep"),
    ),
    "foot": (
        "Grind", r"walk(?:ing)? to (?:work|my job|the factory)|on foot|no car|"
                 r"(?:don t|can t|never|do not|without) (?:own|owned|drive|afford|have)? ?(?:a|my) (?:car|truck|pickup)",
        ("I clock a mile before I clock a shift", "I know the curb where every slab has split",
         "I put a folded pay stub in my shoe", "To stop the morning leaking through the glue",
         "One mile unpaid", "Before the first day's wage",
         "One sole worn thin", "I lace up again"),
        ("Step after step", "I earn the first check",
         "One foot, then two", "The whole way through"),
    ),
    "distance": (
        "Heartbreak", r"(?:no longer|not|ain t|wasn t|never)(?: been| was)? in love|"
                      r"(?:don t|do not|didn t|never|can t) love (?:you|her|him)|"
                      r"(?:done|through) with love|fell out of love|better off as friends|just friends|"
                      r"don t want you back|don t call me|never call (?:you|me)|no more calls",
        ("I let the last word settle on the floor", "It took me years to say it at the door",
         "I wear the quiet like a shirt that fits", "I make one cup and take my time with it",
         "My phone face down", "I let the last word sound",
         "One cup for me", "I let the silence be"),
        ("Let the line go still", "I said what I feel",
         "Let the whole room hear", "I meant it, crystal clear"),
    ),
    "vowless": (
        "Love", r"(?:not|never|ain t) (?:getting )?married|(?:don t|do not|never) need (?:a|no) (?:ring|wedding)|"
                r"without a (?:ring|wedding)",
        ("You hum while you fix the kitchen sink", "I know the key before you start to sing",
         "We split the last cold orange by the stove", "You slide the sweeter half beside my phone",
         "No dotted line", "Just your hand in mine",
         "No church bell", "We know each other well"),
        ("Keep the gold", "I'll keep your hand to hold",
         "No paper, no pen", "I choose you again"),
    ),
    "fresh": (
        "Hope", r"won t go back|not going back|ain t going back|never going back|can t go back|"
                r"old ways|rock bottom|turned my life around",
        ("I know the shortcut, I can name each crack", "I cross the street before it leads me back",
         "My feet still turn before I tell them no", "I let the bus I used to catch just go",
         "One turn I pass", "One name on the glass",
         "My feet know how", "I stop them now"),
        ("Keep walking past", "Let that be the last",
         "One step off that track", "No turning back"),
    ),
    "sober": (
        "Hope", r"sober|sobriety|quit drinking|gave up drinking|bottle down|last drink",
        ("I pour the ice and leave it in the glass", "I hear the first cube crack and let it pass",
         "I call a friend who knows this hour by name", "We talk until the kitchen light turns gray",
         "Ice splits in two", "I talk it out with you",
         "One night down", "Sun on the ground"),
        ("All the way through", "One clear morning with you",
         "I remember last night", "Every word, every light"),
    ),
    "shared": (
        "Loyalty", r"(?:broke|break|breaking) bread|split (?:a|the|one) plate|shared (?:a|the) meal",
        ("We set a place for anyone who knocked", "Somebody brought a chair from down the block",
         "The last piece made a lap around the plate", "Each one of us was saying we just ate",
         "Pull up a chair", "Cut me half your share",
         "One slice, four ways", "We made it last for days"),
        ("Pass it round", "Everybody sit down",
         "All of us ate", "Off that same blue plate"),
    ),
    "fabric": (
        "Legacy", r"(?:(?:your|my|his|her|that) (?:[a-z]+ ){0,2}|^(?:the|a) )(?:hoodie|sweater|jacket|shirt|sweatshirt|coat)",
        ("One loose thread is hanging from a sleeve", "I wind it round a finger as I breathe",
         "I find a folded ticket in the lining", "The ink is gone, the date is still in writing",
         "One thread, one sleeve", "A little piece of me",
         "The cotton's worn", "I mend it every fall"),
        ("Thread by thread", "All the things we said",
         "Stitch by stitch", "I remember this"),
    ),
    "redlight": (
        "Heartbreak", r"(?:heart|left me|broke up) (?:at|by) (?:the|a) (?:red )?light",
        ("Two greens went by before I made that right", "A pair of headlights blinked at me twice",
         "A city bus rolled slowly past the glass", "Your shape in every window as it passed",
         "Green turned red", "I heard what you said",
         "One long wait", "One turn too late"),
        ("Let the light change", "I can't say the same",
         "Green, gold, red", "Still hearing what you said"),
    ),
    "page": (
        "Grind", r"(?:spitting|writing|wrote|write|rap) (?:my |these )?(?:bars|rhymes)|"
                 r"(?:with|through) (?:a|my|the) pen|(?:never|haven t) (?:been .{1,12})?prison .*bars",
        ("I cross a sentence out and count to ten", "The ink bleeds through, I read the line again",
         "My thumb is blue, my notebook's getting thin", "I turn it over, start the other end",
         "Blue ink, black book", "One word, one hook",
         "The pen runs dry", "I shake it one more time"),
        ("Page after page", "I can hear the stage",
         "Word after word", "I want this one heard"),
    ),
    "ring": (
        "Heartbreak", r"(?:threw|tossed|left|sold|took off|pawned) (?:[a-z]+ ){0,3}(?:ring|wedding band)",
        ("I turn my finger where the metal sat", "A strip of skin the sun can finally catch",
         "I brush a little flour off my hand", "One pale circle underneath my tan",
         "A stripe of white", "A finger full of light",
         "The summer stays", "The circle fades"),
        ("Little line of gold", "I let you go",
         "One hand free", "The rest is up to me"),
    ),
    "own": (
        "Come-up", r"my own (?:luck|lane|way|business|boss|path)|never lost my way|self made|bet on myself|independent artist",
        ("I paid the deposit with a jar of change", "I kept the first receipt and had it framed",
         "The ink went gray beneath the window light", "I know the number with my eyes shut tight",
         "Each dime I saved", "One more bill I paid",
         "First sale, one frame", "The ink still spells my name"),
        ("Built it up slow", "Watch that number grow",
         "I signed my name", "I own the frame"),
    ),
    "regret": (
        "Betrayal", r"i (?:lied|cheated|let you down|broke (?:my|a|that) promise)|no more lies|owe you an apology",
        ("I wrote the truth across a grocery bill", "Both hands shaking just to hold it still",
         "I had a speech rehearsed at every light", "I said three words and let you take your time",
         "I lost the speech", "Put the paper out of reach",
         "No excuse this time", "That mistake was mine"),
        ("I was wrong", "Three words took so long",
         "That part's on me", "I owe you honesty"),
    ),
    "jobloss": (
        "Pain", r"lost my job|laid off|let me go at work|layoff|got fired|out of work|unemployed",
        ("My pass went red against the factory gate", "The boys inside still waved like I was late",
         "I set the clock for five out of routine", "At five I watched the numbers on the screen",
         "My lunch was packed", "I took it right back",
         "Five on the dot", "The coffee's still hot"),
        ("Five in the morning", "I wake up on time",
         "I used to sell this hour", "Now the hour is mine"),
    ),
    "wallet": (
        "Family", r"(?:broke|money|rent|bills|poor|rich) .*my (?:daughter|son|kids|child)|my (?:daughter|son|kids|child) .* (?:money|broke|poor|rich)",
        ("I found two quarters in the driver's door", "We bought a little planet at the store",
         "A rubber ball with rings of green and blue", "I had the world for half a buck with you",
         "Two coins and a spin", "Look what came rolling in",
         "That ball bounced twice", "You said we bought the sky"),
        ("Round and round, bright blue", "A little world for two",
         "Half a dollar buys", "A planet in your eyes"),
    ),
    "longdistance": (
        "Love", r"long distance|miles apart|different time zones|far away from you|distance between us",
        ("I see the sunrise in your window frame", "The moon above my shoulder looks the same",
         "Your coffee steams, my supper's getting cold", "I turn my phone so you can see it snow",
         "Your day, my night", "Two little squares of light",
         "The screen goes dim", "I tap you back in"),
        ("Stay a minute more", "Morning at your door",
         "Midnight here with me", "One more cup of tea"),
    ),
    "loss": (
        "Pain", _GRIEF,
        ("Your laugh comes out when I can barely speak", "I find your smile in photographs of me",
         "A story starts, I almost make the call", "I tell it to your picture in the hall",
         "Your number's in my phone", "I leave that name alone",
         "I laugh, the kids laugh too", "I catch a little bit of you"),
        ("There's that laugh again", "Coming through my grin",
         "I hear a bit of you", "In every breath I let through"),
    ),
    "wedding": (
        "Love", r"wedding|anniversary|bride|groom|married|marriage|marry|honeymoon|vows",
        ("The band packed up, we danced without a sound", "Your heels in my hand, your feet on the ground",
         "The last white ribbon came off in the car", "I tied it to a mason jar",
         "Two forks, one slice", "You wore the icing twice",
         "One dance, no band", "Your shoes still in my hand"),
        ("Leave the lights down low", "Take the long way home",
         "One more dance for two", "I'm still here with you"),
    ),
    "motor": (
        "Road", r"truck|car|chevy|pickup|dashboard|ford|diesel|engine|mustang|silverado|camaro|motor",
        ("That crooked dial on the dash is stuck", "I hit it once to wake the bass back up",
         "The seat spring sings when the pavement breaks", "I know this road by the noise it makes",
         "That dent in the dash", "One knock, bass comes back",
         "Loose change in the tray", "Keeps time all the way"),
        ("One tap on the dash", "Bring that bass back",
         "Let the whole cab shake", "Every turn we take"),
    ),
    "rent": (
        "Money", r"rent|eviction|landlord|bills|debt|overdraft|paycheck|payday|two jobs|flat broke|went broke|(?:i m|i am|we re|we are) broke|late fee|pay the light",
        ("I count up the tips on the hood in the rain", "I trade all that silver for one more day",
         "I write what I owe on the back of my hand", "I wash off a shift and the numbers still stand",
         "Tips in a jar", "Gas in the car",
         "One week behind", "One shift at a time"),
        ("Keep the lights on here", "One more month, one more year",
         "Put my name on that door", "I can work one Friday more"),
    ),
    "studio": (
        "Grind", r"studio|recording|booth|microphone|headphones|mic|music|guitar|piano|record|songwriting|tape|writing (?:bars|verses|songs)|my beat|(?:made|making|wrote|writing) (?:a|my) beat|my (?:last |first |next )?(?:album|song|record)|beats|track|mixtape|freestyle",
        ("I put a folded towel beneath the door", "The bass still finds a way through the floor",
         "The man downstairs hits the ceiling twice", "I looped those knocks and let him set the time",
         "One light on the board", "One frayed yellow cord",
         "Two knocks from below", "Now they run the show"),
        ("Two knocks through the floor", "Give me two knocks more",
         "Play it back on two", "Let the house sing too"),
    ),
    "work": (
        "Grind", r"night shift|graveyard shift|overtime|work|working|factory|job|shift|hard work|hustle|grinding",
        ("Steel toes tapping on the break room tile", "I nurse the last cup for a little while",
         "The sun comes up as the gate swings wide", "The whole town's headed to the other side",
         "Punch out, blue sky", "The morning crew rolls by",
         "The sun clocks in", "I beat it home again"),
        ("Sun up, hands sore", "Leave the boots by the door",
         "First light through the blinds", "The next eight hours are mine"),
    ),
    "voicemail": (
        "Pain", r"voicemail|voice mail|missed calls?|phone|text|ringtone|left on read|call (?:you|me|her|him)|when my (?:mom|mama|dad|brother|sister) calls",
        ("I know how long to wait before the tone", "I mouth your words and listen on my own",
         "I let the last half second play again", "There's a breath before the message ends",
         "A thumb above the glass", "I let a minute pass",
         "One beep, one breath", "I save the little that's left"),
        ("Let that last note play", "One more word, then stay",
         "Right before the tone", "I don't feel alone"),
    ),
    "desert": (
        "Hometown", r"arizona|phoenix|tucson|mesa|desert|sonoran|cactus|heat wave",
        ("Heat off the hood makes the gas pumps sway", "A thin line of dust takes the mountains away",
         "The first drop hits and the whole street knows", "That smell in the dirt when the dry wind goes",
         "Red dust on my shoes", "Sky split in two",
         "Rain on the stone", "I can smell my way home"),
        ("Red dust, blue rain", "Wash my street again",
         "Rain on red stone", "I know my way home"),
    ),
    "trust": (
        "Betrayal", r"betrayal|fake friends?|snitch|backstab\w*|cheat\w*|double crossed|two faced|trust issues|don t trust|can t trust|no trust|lied|lies|broke my trust",
        ("I said it once behind a deadbolt lock", "I heard it twice on a walk round the block",
         "I changed the names to see where it would land", "The wrong one came back just the way I planned",
         "One key, one lock", "Word around the block",
         "One door, one friend", "My own words in the wind"),
        ("Tell me who you told", "How'd that story grow",
         "I told just one friend", "I hear my words again"),
    ),
    "mind": (
        "Mind", r"demons|anxiety|anxious|panic|overthinking|self doubt|thoughts|insomnia|mental health|can t sleep|still awake|wide awake|head won t|in my head|depression",
        ("I count the seconds when the fridge kicks in", "It shuts off and the other sounds begin",
         "A stripe of morning slips across the floor", "I follow it as far as the door",
         "Both feet on the tile", "I stand there a while",
         "Two breaths, then three", "The room comes back to me"),
        ("Count me in real slow", "One breath, let it go",
         "Feet against the floor", "I can take one more"),
    ),
    "road": (
        "Road", r"road|drive|driving|cruising|freeway|turnpike|highway|miles|mile marker|state line|interstate",
        ("The exit sign is missing half a name", "I know that turn by the fields just the same",
         "I lose the station halfway up the hill", "I sing the part I can remember still",
         "White lines in pairs", "No signal out there",
         "I turn the dial", "One song, one more mile"),
        ("Sing me up that hill", "I can hear you still",
         "Sing another mile", "Stay a little while"),
    ),
    "door": (
        "Hometown", r"door|porch|house|apartment|stairs|staircase|hallway|front step",
        ("The lock still sticks, you lift it with your knee", "I learned that trick before I had a key",
         "I step around the board that used to groan", "My feet remember how to get me home",
         "Third stair, soft step", "One light on the left",
         "That old screen swings", "I know the note it sings"),
        ("Lift that latch for me", "I don't need a key",
         "Hear that screen door hum", "Here I come, here I come"),
    ),
    "kitchen": (
        "Family", r"kitchen|stove|cooking|cook|dinner|recipe|baking|bread|biscuits",
        ("A little flour in the fold of the page", "The ink ran blue where the butter left a stain",
         "The written part stops short of what to do", "I taste it twice the way you taught me to",
         "One pinch, no scale", "White dust on my nails",
         "One chipped blue plate", "I get the taste straight"),
        ("Stir it once for me", "Twice for memory",
         "A pinch without a scale", "I know that smell"),
    ),
    "photo": (
        "Legacy", r"picture|portrait|photo|photograph|polaroid|camera|scrapbook|snapshot",
        ("A white line runs across the paper sky", "I bent it once to keep it by my side",
         "I flipped it over just to check the year", "Your handwriting is what kept me here",
         "One date in blue", "One corner chewed",
         "I turn it around", "Your name makes a sound"),
        ("Turn it over slow", "Look at how you wrote",
         "A whole year in blue", "One more piece of you"),
    ),
    "train": (
        "Road", r"train|bus|station|ticket|subway|platform",
        ("Another face asleep against the glass", "The same red sign reflected as we pass",
         "I fold my ticket down to half its size", "The streetlights read the lines across my eyes",
         "End of the line", "Rain on the sign",
         "Doors open wide", "I finish my ride"),
        ("One stop, two more", "Meet me at the door",
         "Ride that silver line", "Save a seat by mine"),
    ),
    "rain": (
        "Night", r"rain|raining|thunder|storm|lightning|drizzle|snow",
        ("The gutter plays a roll against the tin", "I crack the window just to let it in",
         "A headlight drags a river up the wall", "The room goes dark, I hear the water fall",
         "A flash, then a wait", "I count to eight",
         "Low roll, slow fade", "Hear the roof keep pace"),
        ("Rain against the tin", "Let a little in",
         "Hear that low roll", "Shake the window closed"),
    ),
    "court": (
        "Come-up", r"basketball|hockey|football|baseball|basketball court|bleachers|stadium|locker room|team|game day",
        ("The paint wore thin right where I plant my feet", "I did the same drill on an empty street",
         "I hear the whole place go quiet for a breath", "I catch my eye on the clock, one second left",
         "A squeak on the floor", "One shot, one more",
         "One voice cuts through", "I turn and look for you"),
        ("One left on the clock", "Let the whole place stop",
         "One voice in the crowd", "I can pick you out"),
    ),
    "child": (
        "Family", r"my (?:son|daughter|child|kids|baby girl|little boy|little girl)|parenthood|fatherhood|motherhood|raising kids",
        ("A little hand is reaching for my sleeve", "That grip says more than I could ever teach",
         "I thought I'd be the one to lead the way", "Now I get up for you on harder days",
         "A drawing in blue", "Two stick figures, me and you",
         "One hand in mine", "I take the stairs in half time"),
        ("Hold on to my sleeve", "You're the best of me",
         "I'll slow down for you", "I was little too"),
    ),
    "family": (
        "Family", r"family|father|mother|mom|momma|mama|dad|daddy|grandpa|grandma|grandfather|grandmother|"
                  r"brother|sister|cousin|aunt|uncle|parents|pops",
        ("We take a picture on the count of three", "Ten different faces, same crooked teeth",
         "I hear your old joke slipping off my tongue", "I get the part I missed when I was young",
         "One room, six chairs", "Two kids on the stairs",
         "One joke too old", "We laugh before it's told"),
        ("Say it one more time", "Your laugh sounds like mine",
         "Same smile, new face", "Save a little space"),
    ),
    "love": (
        "Love", r"wife|husband|girlfriend|boyfriend|falling in love|my girl|my man|your touch|in your arms|kiss(?:ed|ing)?|in love|love",
        ("You draw a little circle on my wrist", "I keep on talking just to see if you quit",
         "You move my watch a little further down", "I let the last train leave without a sound",
         "Your thumb turns slow", "I miss my ride home",
         "One touch, one more", "The train shuts its doors"),
        ("Round my wrist again", "Don't let that circle end",
         "Let that last train go", "I can take it slow"),
    ),
    "breakup": (
        "Heartbreak", r"heartbreak|heartbroken|breakup|break up|broke up|broke (?:my|your|her|his) heart|divorce|my ex|goodbye|you left|left me|let you go|miss you",
        ("I put your spare key in an envelope", "The edge wore through a corner of the fold",
         "I walked it down to where the blue box stood", "I took the long way back because I could",
         "One key, one stamp", "A walk in the damp",
         "Two hands in my coat", "No room for a note"),
        ("One key in my hand", "Tell me where it lands",
         "One lock, one turn", "Let the rest be yours"),
    ),
    "friend": (
        "Loyalty", r"friendship|my best friend|friends|my friend|day ones?|loyalty|ride together|stood by me|always there",
        ("You brought a second plate to every shift", "You knew the days my check was running thin",
         "I caught the bill before it hit the table", "I paid you back as soon as I was able",
         "Two plates, one tab", "You split what you had",
         "My turn, sit down", "I got us this round"),
        ("Save a seat for two", "I got one for you",
         "You can put it down", "I can pay this round"),
    ),
    "show": (
        "Come-up", r"came up|come up|coming up|making it|made it out|underdog|from nothing|struggle|first show|first gig|chasing dreams|rap career",
        ("I used to tape my posters to the gate", "Now there's a line before the doors at eight",
         "I see the kid who lent me my first mic", "I stop the show and make them hit the lights",
         "Ten deep at the gate", "Doors open at eight",
         "One face I know", "Front row at my show"),
        ("Turn the house lights on", "Where'd my people go",
         "Front row, back wall", "I can see you all"),
    ),
    "street": (
        "Street", r"street|streets|the block|hood|projects|corner store|neighborhood",
        ("The barber sweeps the sidewalk half a block", "Two folding chairs are taking up his spot",
         "He tells a kid to pull his collar straight", "Then flips the sign and cuts his hair at eight",
         "One chair by the door", "One kid off the floor",
         "A tip in a jar", "A kid walks out a star"),
        ("Leave the door unlocked", "One more on the block",
         "Barber's light still on", "Long after the sun's gone"),
    ),
    "faith": (
        "Faith", r"church|faith|god|lord|jesus|prayer|praying|gospel|religion|christian",
        ("I said my prayer in a parking space", "I wiped the fog off just to see my face",
         "The choir was halfway through the second song", "I left the window down and sang along",
         "The door swung wide", "I heard them outside",
         "One voice went low", "Right where mine could go"),
        ("Save a low note for me", "That's the one I need",
         "Meet me where I am", "Let me sing again"),
    ),
    "flex": (
        "Flex", r"flex|swagger|confidence|bragging|big money|rich|luxury|chains?|diamonds",
        ("The tailor kept my number on the wall", "No tape around my neck, he knows it all",
         "A little extra room inside the cuff", "One look at how I move and that's enough",
         "New suit, old walk", "I let the lining talk",
         "One flash of red", "I leave the rest unsaid"),
        ("Cut it just like that", "Red inside the black",
         "Same walk, clean fit", "That's the whole trick"),
    ),
    "fame": (
        "Fame", r"fame|famous|celebrity|spotlight|paparazzi|fans|viral",
        ("The whole front row can finish every line", "I miss a word and get it back in time",
         "I cut the mic and listen from the wing", "I never knew my quiet part could ring",
         "No mic, one room", "A thousand voices bloom",
         "I lose a line", "The crowd supplies the rhyme"),
        ("Sing my quiet part", "Learned it all by heart",
         "Take the words from me", "Let me hear you breathe"),
    ),
    "night": (
        "Night", r"night|midnight|after hours|neon|moonlight|tonight|late nights|late night|dark|wait up for me",
        ("A taxi takes the corner running slow", "A stripe of yellow walks across the stove",
         "I pull the blind to see who's coming home", "This block and I are up alone",
         "Blue light, top floor", "One cab, two doors",
         "A key turns twice", "The whole block sighs"),
        ("Lights on, lights out", "Somebody's still up",
         "Last light, top floor", "I can wait one more"),
    ),
    "legacy": (
        "Legacy", r"legacy|remember me|when i m gone|leave behind|my story|memories|memory",
        ("I wrote the date inside the bottom drawer", "I left a pencil there to write some more",
         "Somebody years from now might find the place", "I left a little room to sign their name",
         "One name, one date", "A little empty space",
         "A line of lead", "A message left unread"),
        ("Leave a little room", "For a name or two",
         "Right below my own", "There's a place for you"),
    ),
    "party": (
        "Party", r"party|club|dance|birthday|celebration|celebrate|going out|dancing",
        ("We put the kitchen table in the hall", "The bass shook loose a picture from the wall",
         "I caught it by the corner of the frame", "The crowd went up, the DJ did the same",
         "No chairs, no space", "Big grin on your face",
         "One shoe comes loose", "I kick off mine too"),
        ("Push it to the wall", "Make room for us all",
         "One shoe, make it two", "Show me how you move"),
    ),
    "hope": (
        "Hope", r"hope|new start|fresh start|second chance|new beginnings|starting over|recovery|healing|sober|sobriety",
        ("I bought a little basil for the sill", "I thought the cold had got it, there it is",
         "A crooked stem is leaning for the sun", "I turn the pot a quarter turn at lunch",
         "One leaf, then two", "A little green came through",
         "I water mine", "One cup at a time"),
        ("Green against the blue", "I can grow back too",
         "Turn me to the light", "Just a little at a time"),
    ),
    "town": (
        "Hometown", r"hometown|home town|small town|back home|coming home|growing up|childhood|school|old town|my city",
        ("The drugstore turned into a laundromat", "The curb still dips where all the kids once sat",
         "I walk the long way by the empty lot", "I know the shape of everything it's not",
         "Left at the sign", "Past closing time",
         "One turn, I'm ten", "I know this place again"),
        ("One turn round the bend", "Take me there again",
         "Every street I know", "Finds a way back home"),
    ),
    "detail": (
        "", r"",
        ("Some things look different in the morning light", "I had to stay awake to get it right",
         "I take the long way round to get a view", "I stand a little closer, something moves",
         "A second look", "Was all it took",
         "The edges fade", "The shape has stayed"),
        ("Hold it in the light", "Let me get it right",
         "Even with my eyes closed", "I can see it now"),
    ),
}
_STORY_LINES = {_words(line): key for key, (_, _, verse, hook) in _STORIES.items() for line in verse+hook}
_STORY_TOPICS = {theme: key for key, (theme, _, _, _) in _STORIES.items() if theme}
_STORY_TOPICS.update(Road="road", Pain="loss", Night="night")

# A writer's own adjective can carry a scene through a verse, a shorter
# delivery and a hook. Each slot takes only the specific words listed here.
# Register all variants as authored suggestions so they are never mistaken
# for the writer's personal line when looking back for a title.
_PAINT = "red blue green black white pink gold silver yellow purple gray grey"
_OBJECTS = {
    "ticket": (
        "Road", _PAINT+" old torn creased paper folded faded",
        ("I fold that ticket on the crease", "A whole July on one receipt",
         "The ink comes off when I rub my thumb", "I lose a little of the town I'm from",
         "That ticket bends", "Where the date ends", "A town in ink", "Gone in a blink"),
        ("That ticket in my hand", "One seat, a hundred plans",
         "Turn the paper round", "Take me through that town"),
    ),
    "ribbon": (
        "Legacy", _PAINT+" old silk satin frayed faded",
        ("A thread hangs off that ribbon's end", "I tie it tight, it slips right out again",
         "I try the knot you always used to do", "One loop too big, the other slips right through",
         "That ribbon curls", "A little whirl", "One loose end", "I start again"),
        ("That ribbon in a bow", "Show me how it goes",
         "One turn, then two", "The way I learned from you"),
    ),
    "balloon": (
        "Hope", _PAINT+" little striped",
        ("I bet that balloon could hide the moon", "I pinch the string and line it up just so",
         "One step left, the night shines through", "One step right, the sky's got two",
         "That balloon sways", "The moon stays", "One step right", "Two moons tonight"),
        ("That balloon up high", "One more moon tonight",
         "Let it climb a little", "Right up through the middle"),
    ),
    "bicycle": (
        "Hometown", _PAINT+" old rusty",
        ("That bicycle remembers rain", "I hear it ticking in the chain",
         "One broken spoke, one crooked wheel", "I knew each crack in the street by feel",
         "That bicycle sings", "A squeak, a ring", "A card in the spokes", "A motor of my own"),
        ("That bicycle and me", "Two skinned knees",
         "Down the hill we flew", "Right on past curfew"),
    ),
    "locket": (
        "Legacy", "gold golden silver brass heart old little tiny",
        ("I hear that locket click against a key", "One face inside still looks a lot like me",
         "A thumbprint blurs the corner of a smile", "I leave the glass that way a little while",
         "That locket swings", "A chain of rings", "One tiny frame", "Two copies of a name"),
        ("That locket on a chain", "A little windowpane",
         "I can see you there", "Same eyes, different hair"),
    ),
    "watch": (
        "Legacy", "gold golden silver brass old busted cracked",
        ("I know that watch by every dent", "A minute hand that points to where we went",
         "The strap's worn smooth around a single hole", "I pull it tight and feel my own pulse go",
         "That watch runs slow", "I let it go", "One worn strap", "A pulse comes back"),
        ("That watch on my arm", "A little weight, a little warmth",
         "Almost half past two", "Another minute with you"),
    ),
    "letter": (
        "Love", "old first last folded faded handwritten",
        ("I press that letter to my palm", "The paper rattles till my hands get calm",
         "That extra loop you put beneath your name", "I trace it till my fingers do the same",
         "That letter's creased", "From folding it in three", "A curl of ink", "A kiss, I think"),
        ("That letter in hand", "I read it where I stand",
         "Read the last line slow", "Read it once before you go"),
    ),
    "boots": (
        "Road", "old black brown leather dusty worn work muddy cowboy",
        ("Those boots leave half a moon in clay", "One heel wore down the year I went away",
         "A little gravel in the rubber tread", "I hear the road right there beside my bed",
         "Those boots leave tracks", "Red as rust", "One heel low", "One toe through"),
        ("Those boots by the bed", "A little road left",
         "Shake the gravel loose", "Put it back to use"),
    ),
    "phone": (
        "Pain", "cracked old prepaid flip black pink red new",
        ("I light the room with that phone", "A patch of blue that moves when I'm alone",
         "I swipe my finger where the screen went dark", "It spells your name in little question marks",
         "That phone lights up", "My coffee cup", "A tiny crack", "I tilt it back"),
        ("That phone face down", "One buzz, one sound",
         "Make the table shake", "I'm already awake"),
    ),
    "guitar": (
        "Grind", _PAINT+" old first pawnshop acoustic",
        ("I taught that guitar your part", "One open string can tell me where to start",
         "I let the last note circle round the room", "I keep the second verse in tune with you",
         "That guitar rings", "On five good strings", "A mark on the neck", "I know the rest"),
        ("That guitar hums", "I tune the low E",
         "A little out of tune", "One more song for you"),
    ),
    "tree": (
        "Hometown", "oak maple pine willow apple lemon cherry elm pear peach sycamore",
        ("That tree still wears the marks we made", "Three names we cut with Grandpa's pocket blade",
         "We used to climb until the cars looked small", "We knew the branch that held us if we'd fall",
         "That tree stood tall", "We started small", "A branch for two", "A better view"),
        ("Under that tree", "You counted, I hid",
         "I still count to ten", "I can be that kid again"),
    ),
    "mic": (
        "Grind", "old cheap first borrowed busted dusty silver gold",
        ("I cup that mic and hold it still", "I hear the fan above the windowsill",
         "A little hum that cuts across the track", "I mute it once and put it right back",
         "That mic runs hot", "One take, one shot", "The window fan", "My backing band"),
        ("That mic in my hand", "One voice and a fan",
         "Let the room come through", "I can sing it too"),
    ),
}


def _describe(noun, word, line):
    return line.replace(noun, word+" "+noun, 1)


for _noun, (_theme, _mods, _verse, _refrain) in _OBJECTS.items():
    _STORIES[_noun] = (_theme, "", _verse, _refrain)
    for _line in _verse+_refrain:
        _STORY_LINES[_words(_line)] = _noun
        if _noun in _line:
            for _mod in _mods.split():
                _STORY_LINES[_words(_describe(_noun, _mod, _line))] = _noun


# A few especially singable callbacks. Only offer these if the writer
# introduced the keyword themselves in this scene, and it actually rhymes.
_RETURNS = {
    ("train", "rain"): ("The platform turns to silver in the rain", "Rails shining in the rain"),
    ("rain", "train"): ("The first low roll sounds like a passing train", "Thunder like a train"),
    ("motor", "lane"): ("I miss my exit just to hold this lane", "I stay in this lane"),
    ("motor", "rain"): ("The wipers cut a rhythm through the rain", "Wipers chasing rain"),
    ("road", "home"): ("I count the yellow lines from here to home", "White lines lead me home"),
    ("road", "light"): ("The motel sign's the only strip of light", "One thin strip of light"),
    ("voicemail", "name"): ("I know the buzz before I read the name", "One buzz, your name"),
    ("voicemail", "tone"): ("I practice being brave until the tone", "Brave until the tone"),
    ("work", "pay"): ("I check the hours twice against the pay", "Two hours short on pay"),
    ("rent", "time"): ("I sign my name to buy a little time", "A week of borrowed time"),
    ("studio", "room"): ("I sample every squeak inside this room", "I sample the room"),
    ("studio", "track"): ("I leave the sound of breathing on the track", "One breath on the track"),
    ("night", "light"): ("I watch a moth keep tapping at the light", "Wings against the light"),
    ("door", "home"): ("I turn the key before I call it home", "One turn from home"),
    ("love", "name"): ("You let the last beat linger in my name", "You stretch my name"),
    ("love", "slow"): ("You take the long way when we dance real slow", "One turn, real slow"),
}
for (_scene, _word), _answers in _RETURNS.items():
    for _line in _answers:
        _STORY_LINES[_words(_line)] = _scene

# A familiar word can already be the writer's rhyme. Supply an entire
# alternate line in its original verse slot so the next line still follows.
# Leave intentional repetitions in hooks alone.
_ALTERNATE_LINES = {
    "studio": {1: "I feel the kick come up through every board",
               3: "Two knocks became the count before my rhyme"},
    "bicycle": {2: "A bent front fork, a rim of pitted steel"},
    "party": {1: "A picture tilted, then began to fall"},
    "door": {1: "I knew the trick when I was only three"},
    "court": {1: "I ran that drill before I made the team"},
    "fame": {1: "I drop a word, a thousand voices chime"},
    "legacy": {3: "I left a little room below the date"},
}
for _scene, _alternates in _ALTERNATE_LINES.items():
    for _line in _alternates.values():
        _STORY_LINES[_words(_line)] = _scene

_CHANGED = re.compile(
    r"\b(?:no|not|never|without|t|none|nothing|cannot|ain|(?:ai|ca|do|does|did|wo|would|could|"
    r"should|is|are|was|were|has|have|had|must)nt|sold|lost|gone|"
    r"dead|death|died|dying|passed|stolen|stole|threw|burned|ripped|divorce|broke up|ex)\b")


def _image(cue):
    """Use approved adjacent word pairs only. Never detach a negative."""
    if _CHANGED.search(cue):
        return
    words = cue.split()
    for i, (a, b) in enumerate(zip(words, words[1:])):
        if (b == "letter" and words[i+2:i+3] == ["of"]) or (
                b == "ticket" and any(w in words for w in ("lottery", "parking", "speeding"))):
            continue
        if b in _OBJECTS and a in _OBJECTS[b][1].split():
            return b, a


def _material(key, source, concept, current):
    _, _, verse, hook = _STORIES[key]
    if current and key in _ALTERNATE_LINES:
        # Only see this section through the cursor. Keep the same variant
        # once accepted, even when its original prompt has scrolled away.
        heard = set(current)
        endings = {row.rsplit(" ", 1)[-1] for row in current[-8:]}
        for i, alt in _ALTERNATE_LINES[key].items():
            base, option = _words(verse[i]), _words(alt)
            if option in heard or (base not in heard and base.rsplit(" ", 1)[-1] in endings
                                    and option.rsplit(" ", 1)[-1] not in endings):
                verse = verse[:i]+(alt,)+verse[i+1:]
    if key in _OBJECTS:
        for cue in (_words(source), _words(concept), *reversed(current)):
            pair = _image(cue)
            if pair and pair[0] == key:
                return tuple(tuple(_describe(key, pair[1], line) for line in group) for group in (verse, hook))
    return verse, hook



_STARTERS = {_words(line): (theme, i, bool(part)) for theme, scenes in _SCENES.items()
             for i, scene in enumerate(scenes) for part, pair in enumerate(scene) for line in pair}


# A second verse couplet for each of the five original starter scenes.
_FOLLOW = {
    "Come-up": (
        ("I wrote his route down underneath my name", "He kept me on the road before the fame"),
        ("I found the ticket stubs inside my case", "I let them write the next date on the face"),
        ("You pull my collar up against the breeze", "I tuck the ticket in your sleeve to keep"),
        ("One bulb went dark before the second song", "I knew the ladder, put it back at dawn"),
        ("I took a picture, sent it to the crew", "We split that first late notice five ways too"),
    ),
    "Money": (
        ("That bucket in the hall was catching drops", "She filled it up with flowers from the shop"),
        ("No double shift, no walking home at three", "I took my time, that part was free"),
        ("The juice ran down the sleeve of your new coat", "You laughed and wiped it on my fancy clothes"),
        ("The gate still swings when that north wind blows", "I step outside before my coffee's cold"),
        ("At every stop we heard that silver shake", "We kept two quarters for a last milkshake"),
    ),
    "Grind": (
        ("That box cutter left a line across my palm", "I felt it hit the desk and wrote a song"),
        ("I heard the little hum behind the fan", "I built the bottom of the track by hand"),
        ("Now every time I hear the second verse", "I hear a little sigh that came in first"),
        ("I took the batteries out at half past four", "My boot kept better time against the floor"),
        ("I kept the stumble right before the word", "The clean one never sounded quite as hurt"),
    ),
    "Pain": (
        ("I washed a dish and drove it back at nine", "I needed one more reason to take time"),
        ("I know the little cough before you speak", "I used to skip it, now it's all I need"),
        ("I turn my head to where you used to sit", "I catch myself halfway and laugh at it"),
        ("I slipped a hand inside the pocket seam", "A peppermint, still wrapped in red and green"),
        ("I sang the number at the bottom of the screen", "And lost it halfway through the last three"),
    ),
    "Loyalty": (
        ("They gave me keys and said to take my pick", "I picked the van, you know the way it shifts"),
        ("The candles wouldn't hold against the wind", "You cupped your hands and lit them all again"),
        ("A cup of tea was cooling by the bed", "You know how much I hear in what's unsaid"),
        ("By lunch the little ones were sorting nails", "By dark the hay was dry beneath the rails"),
        ("You know the spot to wedge a folded dime", "We fix the chair before we talk of time"),
    ),
    "Betrayal": (
        ("I let the silence settle on the crowd", "Then told the part you never say out loud"),
        ("I took the next right just to get some air", "You'd sent the story from the passenger chair"),
        ("I left the tube beside the parking brake", "She named the shade before I saw her face"),
        ("I left my boot prints in the loading yard", "They charged me for the fence I built by hand"),
        ("She knew what drawer I kept the matches in", "I took the key and changed the lock again"),
    ),
    "Love": (
        ("You left a cedar block between us two", "Now even when I'm out I smell like you"),
        ("The driver caught my eye and let us stay", "I paid another fare and looked away"),
        ("I drop a third and you come up a fifth", "The road gets longer every time we miss"),
        ("I moved my cup to make the circles meet", "We left the house and let the stain sink deep"),
        ("You say you didn't save it, play it cool", "I know the little ways you break the rules"),
    ),
    "Heartbreak": (
        ("I cut it loose and let it hit the floor", "I heard it once, then missed it at the door"),
        ("The detour puts me right beside your street", "I miss the light and watch the numbers bleed"),
        ("I lift the needle, set it down again", "I want to hear the room you sang it in"),
        ("The wind will always find the smallest hole", "I let that little whistle take control"),
        ("The waiter set a napkin by the plate", "I folded it the way you'd always hate"),
    ),
    "Street": (
        ("The cover split, I bought him something new", "He tore my page and called it paid in full"),
        ("I tell him it's a plane above the trees", "He says the planes don't stop outside like these"),
        ("The whites are dry, the colors need a spin", "You feed the slot and pull me close again"),
        ("The city drew a line across our court", "We moved the hoop and played a foot short"),
        ("The B still curls the way my uncle wrote", "A little loop like every birthday note"),
    ),
    "Family": (
        ("I cleaned the tape to get the picture right", "Then turned the screen off just to hear that night"),
        ("She calls us both by one long tangled name", "We answer at the same time just the same"),
        ("I turn the faucet off to catch the sound", "She laughs and asks me why I'm kneeling down"),
        ("He took the pen and stood up on his toes", "We drew a second line above his nose"),
        ("We moved the vase to let the elbows fit", "The youngest grabbed a stool and made us shift"),
    ),
    "Faith": (
        ("I couldn't read the page, I knew the tune", "I found a little air inside that room"),
        ("She saw me putting half the groceries back", "And slipped the loaf of bread inside my bag"),
        ("I heard the note you carried through the rest", "It shook a little when it left your chest"),
        ("The first green line came up beside a stone", "He bowed his head and left that one alone"),
        ("He never asked me how I got so low", "He stayed until the coffee had gone cold"),
    ),
    "Flex": (
        ("They lit the room, I told them kill the flash", "My heel hit once, the whole floor clapped right back"),
        ("The doorman held my coat up like a prize", "I got the room to turn without the ice"),
        ("I take a seat, the drummer finds the one", "A nod is all it takes to make him run"),
        ("He offered cash, I pointed to the chain", "I said hang on to that till it rains again"),
        ("The only label showing when I leave", "My little niece's name across my sleeve"),
    ),
    "Fame": (
        ("I turned around and pointed to the stands", "The verse came home in ten thousand hands"),
        ("I call back from the hallway by the ice", "The only voice that never asks the price"),
        ("I pressed it in the book beside my bed", "The corners curled around the words you said"),
        ("She crossed a letter out in ballpoint blue", "Her handwriting's the part I point folks to"),
        ("I lift the handle like I used to do", "It opens easy, wish it stuck like glue"),
    ),
    "Mind": (
        ("My shoes, the railing, cold against my hand", "A faucet running, tires on the sand"),
        ("You scoot without a word and turn the sheet", "The other side is warm beneath my feet"),
        ("The ink wore off the night I washed my hands", "My thumb still makes the turn before it lands"),
        ("The top log rolled and knocked the others wide", "I took a breath and started down the side"),
        ("The milk, the bread, a call I need to make", "The paper got the shift I couldn't take"),
    ),
    "Night": (
        ("His kettle clicks, I hear the shower run", "My day is over when his has begun"),
        ("I held a note across the missing light", "A busted sign kept time with me all night"),
        ("You reach the curb a half a step ahead", "Our shadows kiss before a word is said"),
        ("A hound adds one long note from past the creek", "The night lets every little voice speak"),
        ("The lady pours another inch of black", "The sun comes up before I ask the tab"),
    ),
    "Legacy": (
        ("I leaned outside to hear what he would say", "He changed my ending, I like it his way"),
        ("Don't clear the little hiss before the song", "That's where I tried the note and got it wrong"),
        ("You bend it back before I sing the line", "Now I can hear her voice inside of mine"),
        ("We marked the day beneath the handle's end", "He wants to know when we can build again"),
        ("A name in pencil underneath my own", "Somebody beat me to it years ago"),
    ),
    "Party": (
        ("It spun a hundred moons across the door", "The dog went chasing shadows on the floor"),
        ("My ride sent me a picture of the street", "I sent my shoes still moving to the beat"),
        ("I left the straw beside a slice of lime", "You stole my hand the second time"),
        ("One little spark and every lamp went black", "The boots kept time until the lights came back"),
        ("We found the other shoe behind the cake", "She made us put it back for pictures' sake"),
    ),
    "Road": (
        ("I drew a map in dust along the dash", "A thumbprint for the town we just passed"),
        ("The paper split along the oldest fold", "I know the missing words by how you spoke"),
        ("I lift two fingers as the lines turn white", "You tap the rest against my seat all night"),
        ("The hiss comes up to cover up the bass", "I hear my daddy singing in its place"),
        ("I took the first turn down to water's edge", "And let the engine cool beside the bridge"),
    ),
    "Hope": (
        ("The woman with the shovel by the fence", "Has half the school out pulling weeds at ten"),
        ("One little leaf is leaning toward the light", "I leave the blinds up for the first time"),
        ("The clerk gave me a strip of seven blues", "I like the one they call a second June"),
        ("That tree was one I nearly cut in two", "I took the saw back to the shed at noon"),
        ("I wrote it on the fridge in letters wide", "And left the second name for me to decide"),
    ),
    "Hometown": (
        ("I let the first one go and cross the road", "I miss the days the driver knew us both"),
        ("I found the ladder with the missing rung", "You carved your name there when the paint was young"),
        ("I used to fill that little space with cream", "Now it's a place the morning lets me breathe"),
        ("I put my thumb inside the deeper groove", "That's how I know which letter came from you"),
        ("We stood our phones together on the sill", "A swing set came back up against the hill"),
    ),
}
_STARTERS.update({_words(s): (name, i, False) for name, rows in _FOLLOW.items()
                  for i, pair in enumerate(rows) for s in pair})


def _continue(name, scene, heard):
    """The first and second verse pairs share the original chorus."""
    opening = _SCENES[name][scene][0]
    return _FOLLOW[name][scene] if any(_words(s) in heard for s in opening) else opening


# A single prop or location may belong to the subject in the idea box.
# Keep statements about people, relationships, events and negations literal.
_SETTING = {"motor", "studio", "road", "door", "kitchen", "photo", "train", "rain",
            "court", "street", "flex", "night", "party"}


def _evidence(key, cue):
    """Count distinct matched words. A named object already has a modifier."""
    if key in _OBJECTS:
        return 2
    terms = _STORIES[key][1]
    hits = re.finditer(r"\b(?:"+terms+r")\b", cue)
    return len({word for hit in hits for word in hit[0].split()})


def _subject(key, source, idea, theme):
    """One incidental prop may serve the writer's more specific subject."""
    if (key not in _SETTING or not idea or source == idea or len(source.split()) < 3
            or _evidence(key, source) != 1):
        return key
    # "My car" is more specific than a car in the background.
    possession = r"\b(?:my|our|your|their|his|her) (?:[a-z]+ ){0,2}"
    if re.search(possession+r"(?:"+_STORIES[key][1]+r")\b", source):
        return key
    subject = _direct(idea)
    if (subject and subject != key and _evidence(subject, idea) >= 2
            and (not theme or topic(theme) == _STORIES[subject][0])):
        return subject
    return key


_EVENTS = {key: re.compile(r"\b(?:"+_STORIES[key][1]+r")\b")
           for key in ("unsaid", "loss", "papers", "backseat")}


def _event(cue):
    """Use the same specific events for the starter topic and a personal reply."""
    if re.search(rf"\b(?:lost|losing) (?:{_PERSON}|(?:my|our) \w+) to (?:jail|prison)\b", cue):
        return "collect"
    for key, pattern in _EVENTS.items():
        if pattern.search(cue):
            return key
    if re.search(r"\b(?:not married anymore|no longer married|divorced|got dumped|"
                 r"(?:my |your )?ex (?:wife|husband|girlfriend|boyfriend)|"
                 r"(?:wife|husband|girlfriend|boyfriend) left me|gave up on love)\b", cue):
        return "breakup"


def _direct(cue):
    # Match casual lyrics with or without an apostrophe. Never
    # respell the source, which the performer can quote later.
    cue = re.sub(r"\b(don|can|won|ain|wasn|didn|couldn|wouldn|isn|aren)t\b", r"\1 t", cue)
    # An explicit loss takes precedence over a passing reference
    # to a visit or a wedding. Don't promise a homecoming.
    if key := _event(cue):
        return key
    if re.search(r"\b(?:not|no longer|never|can t stay|ain t) sober\b", cue):
        return "mind"
    image = _image(cue)
    for key, (_, terms, _, _) in _STORIES.items():
        if terms and key not in _EVENTS and re.search(r"\b(?:"+terms+r")\b", cue):
            # A concrete object carries more than its setting. Specific
            # events like a loss, a wedding or unpaid bills still come first.
            if image and key in ("studio", "work", "voicemail", "road", "door", "kitchen", "photo",
                                 "train", "rain", "family", "love", "friend", "night", "town", "legacy"):
                return image[0]
            if image and key in _SETTING and _evidence(key, cue) == 1:
                return image[0]
            return key
    if image:
        return image[0]


def _story(text, concept, theme, history, current=()):
    """Follow a specific image before falling back to the broader theme."""
    source = _words(text)
    idea = _words(concept)
    if source in _STORY_LINES:
        return _STORY_LINES[source]
    changed = _CHANGED.search(source)
    for cue in (source, idea):
        if cue and (key := _direct(cue)) and not (changed and key in _OBJECTS):
            return _subject(key, source, idea, theme) if cue == source and not changed else key
    # If the writer names a subject in one line, they needn't repeat it
    # on the next. Never reach across a heading to infer a new detail.
    chosen = topic(theme)
    if not changed:
        for row in reversed(current[-6:]):
            if row != source and row not in _STARTERS:
                if key := _STORY_LINES.get(row) or _direct(row):
                    if not chosen or chosen == _STORIES[key][0]:
                        return key
                    break
                if _CHANGED.search(row):
                    break
    # A personal line can name its subject only once in the whole song.
    remembered = next((_STORY_LINES[row] for row in reversed(history) if row in _STORY_LINES), None)
    if remembered and remembered not in _OBJECTS and (not chosen or chosen == _STORIES[remembered][0]):
        return remembered
    name = chosen or topic(idea) or topic(source)
    return _STORY_TOPICS.get(name, "detail")


def _order(style):
    words = _words(style)
    if "country" in words or "nashville" in words:
        return (3, 4, 1, 2, 0)
    if words in ("rnb", "r b", "r and b", "soul", "pop", "neo soul"):
        return (2, 1, 4, 0, 3)
    if "melodic" in words or words in ("pluggnb", "lofi", "sad trap"):
        return (1, 2, 0, 4, 3)
    return (0, 1, 4, 2, 3)


def pairs(theme: str, style: str, section: str) -> tuple[tuple[str, str], ...]:
    """Five complete two-line choices. Keep the same index for a matching hook."""
    order = _order(style)
    name = topic(theme) or ("Come-up", "Night", "Love", "Hometown")[order[0]]
    hook = bool(set(_words(section).split()) & {"hook", "chorus", "refrain", "prechorus"})
    return tuple(_SCENES[name][i][int(hook)] for i in order)
