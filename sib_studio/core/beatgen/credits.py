"""The same printable sample credits travel with a beat on both platforms."""
from . import voices


PIANO = ("Salamander Grand Piano v3, recorded by Alexander Holm and mapped by kinwie. "
         "https://github.com/sfzinstruments/SalamanderGrandPiano, CC BY 3.0 "
         "https://creativecommons.org/licenses/by/3.0/. SIB trimmed, leveled and repitched individual notes.")
KEYS = ("Greg Sullivan's E-Pianos, recorded by Greg Sullivan and mapped by kinwie. "
        "https://github.com/sfzinstruments/GregSullivan.E-Pianos, CC BY 3.0 "
        "https://creativecommons.org/licenses/by/3.0/. SIB edited and repitched individual notes.")
DRUMS = ("Naked Drums by Wilkinson Audio, SFZ edition by kinwie. "
         "https://github.com/sfzinstruments/WilkinsonAudio.NakedDrums, CC BY 4.0 "
         "https://creativecommons.org/licenses/by/4.0/. SIB trimmed, layered and processed individual hits.")


def for_plan(plan, part=None):
    players = plan.get("sounds") or {}
    sounds = set(players.values()) if part is None else {players.get(part)}
    # The backing player can return between vocal phrases.
    if part in (None, "counter", "melody"):
        sounds.add((plan.get("vocal_hook") or {}).get("sound"))
    notes = []
    if plan.get("songbook") and part in (None, "melody"):
        from . import songbook
        notes.append(songbook.credit(plan))
    if voices.VOICE in sounds:
        notes.append(voices.CREDIT)
    if "live:c5grand" in sounds:
        notes.append(PIANO)
    if sounds.intersection(("live:cp80", "live:wurli", "live:pianet")):
        notes.append(KEYS)
    if sounds.intersection(("kit:flashpop", "kit:dustcut", "kit:nightwire")):
        notes.append(DRUMS)
    return "\n\n".join(notes)
