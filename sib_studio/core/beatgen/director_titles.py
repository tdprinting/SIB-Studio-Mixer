"""Short session titles. The user's text and the name of a study never appear in them."""
from __future__ import annotations

import random

# Pictures that make sense together, plus whole titles for a change of voice.
_ROOMS = {
    "dark": (
        "Black|Late|Cold|Empty|Last|Midnight|Missing|Broken|Ghost",
        "Train|Signal|Window|Room|Station|Bridge|Letter|Elevator|Platform|Circuit",
        "Nobody Up|Almost Home|Lights Out Early|Hold the Line|No One Called|Glass on the Floor|Dead of Winter|Still Moving"),
    "mysterious": (
        "Distant|Hidden|Borrowed|Faint|Lost|Second|Secret|Quiet|Silent",
        "Signal|Light|Frequency|Face|Place|Voice|Exit|Number|Key|Language",
        "Someone Else|House of Mirrors|Behind the Wall|Soft Focus|Still Here|Only a Shadow|In Plain Sight|Who Was There"),
    "emotional": (
        "October|Winter|Sunday|Summer|Autumn|Morning|Evening|April|November",
        "Letters|Light|Drive|Storm|Pages|Rain|Train|Sun|Windows|Blue",
        "How We Left|I Remember|Old Addresses|Missed You Twice|Room for Two|Not Yet|Half of Me|Where You Used to Sit"),
    "sad": (
        "Forgotten|Rainy|Quiet|Distant|Lonely|Sleepless|Long|Blue|Empty",
        "Sundays|Nights|Holidays|Hours|Weekends|Days|Summers|Winters|Mornings",
        "Unsent|Last Seen|Your Side|Almost Gone|Half Awake|Just in Case|If I Stay|It Was Raining"),
    "romantic": (
        "Summer|Midnight|Honey|Rose|Velvet|Amber|Candy|Cherry|Peach",
        "Light|Sky|Silk|Kiss|Moon|Rush|Rain|Glow|Blush",
        "Between Us|Your Sweater|I Kept the Note|No Hurry|Closer Still|Only You Know|Waiting Up|Half the Bed"),
    "chill": (
        "West|South|Cedar|Pacific|Sunset|Silver|Palm|Ocean|Sandy",
        "Terrace|Drive|Bay|Lane|Beach|Grove|Park|Avenue|Canyon|Club",
        "Windows Down|Slow Day|Time to Spare|Easy on Me|Just Breathe|After Lunch|Off the Clock|Long Way Back"),
    "happy": (
        "Golden|Sunny|Bright|Perfect|Endless|Open|Clear|Wild|Warm",
        "Days|Skies|Mornings|Sundays|Afternoons|Summers|Horizons|Weekends",
        "On My Way|Look at Us|Green Lights|One More Round|Out Early|Hey Neighbor|No Plans|Good to Go"),
    "hype": (
        "Front|Back|Top|Outside|North|South|West|East|Upper",
        "Row|Side|Deck|Lane|Lot|Floor|Level|Line|Gate|Court",
        "Clock In|All Day|Made It Move|Try Me|Right Now|Kick It Off|Who Else|No Ceiling"),
    "aggressive": (
        "Broken|Black|Hot|Red|Hard|Steel|Heavy|Iron|Raw",
        "Knuckles|Chains|Teeth|Wheels|Fists|Wire|Concrete|Bars|Glass|Money",
        "No Warning|Up Against It|Overtime|Last Round|Paid in Full|Not a Chance|Bring It Back|Cut the Lights"),
    "epic": (
        "Northern|Burning|Silver|Southern|Eastern|Golden|Fallen|Last|Rising",
        "Empire|Crown|River|Kingdom|Sky|Mountain|Sun|Star|Storm|City",
        "Against the Tide|For the Record|Final Hour|From the Dust|Beyond the Gate|Above It All|Up from Here|Made of Fire"),
}
_PLACES = {
    "westcoast": ("Crenshaw|Venice|Hilltop|Shoreline|Westside|Ocean|Harbor|Palm",
                  "Drive|Sunset|Rush|Lights|Nights|After Dark"),
    "boombap": ("Underpass|Corner Store|Stoop|Brick City|Uptown|South Side|Downtown",
                "Tapes|Freestyle|Blues|Radio|Session|Cypher"),
    "rnb": ("Barefoot|Slow Dancing|Wide Awake|Still Here|Alone|Waiting",
            "at Midnight|in the Rain|on the Roof|by the Phone|at Your Door|in June"),
    "lofi": ("Rain|Tea|Coffee|Static|Sunlight|Dust|Jazz",
             "at Noon|After Class|in May|Before Dawn|at Home|After Hours"),
}


def name(plan):
    rng = random.Random(plan["seed"] ^ 0x3F8C1)
    left, right, singles = _ROOMS.get(plan["mood"], _ROOMS["emotional"])
    if plan["style"] in _PLACES and rng.random() < .4:
        left, right = _PLACES[plan["style"]]
    elif rng.random() < .15:
        return rng.choice(singles.split("|"))
    return rng.choice(left.split("|"))+" "+rng.choice(right.split("|"))
