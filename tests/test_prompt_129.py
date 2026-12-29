"""Translate requests into parts that can still be edited and recalled."""
import pytest

from sib_studio.core.beatgen import engine as E, flow, guitar, producer, voices


@pytest.mark.parametrize("text,root,scale", [
    ("in G phrygian", 7, "phrygian"), ("A-flat Dorian", 8, "dorian"),
    ("in D harmonic minor", 2, "harmonic minor"), ("key of F♯ minor", 6, "minor"),
    ("F#m", 6, "minor"), ("in Ab", 8, "minor"), ("G♭-major", 6, "major"),
    ("i am in a bar", None, None), ("a beat in a club in C# minor", 1, "minor"),
    ("C major, 135 BPM", 0, "major"), ("F-sharp minor", 6, "minor"),
])
def test_prompt_keys_and_modes(text, root, scale):
    p = E.parse_idea(text)
    assert (p["root"], p["scale"]) == (root, scale)


def test_rap_intent_and_named_flows_take_precedence_over_mood_defaults():
    for seed in range(8):
        slow = E.make_plan("Drake type beat", seed=seed)
        rap = E.make_plan("Drake rap beat", seed=seed)
        assert slow["style"] == "rnb" and 72 <= slow["bpm"] <= 86
        assert rap["style"] == "melodic_trap" and 120 <= rap["bpm"] <= 136
        assert flow.mode(rap) == "float"
    for key in flow.MODES:
        text = "psychedelic trap, " + flow.CHOICES[key]
        assert flow.mode(E.make_plan(text, seed=4, flow="auto")) == key
        assert flow.mode(E.make_plan(text, seed=4, flow="push")) == "push"
    p = E.make_plan("late-night rap, no 808", seed=2, sounds={"bass": "live:upright"})
    assert p["sounds"]["bass"] == "live:upright"


@pytest.mark.parametrize("words", ("melodic rap", "dark rap", "a melodic hip-hop instrumental"))
def test_melodic_rap_establishes_a_full_groove_and_honors_explicit_genres(words):
    p = E.make_plan(words, seed=4316)
    assert p["style"] == "melodic_trap" and p["length"] == "auto_song"
    assert flow.mode(p) == "float" and 120 <= p["bpm"] <= 136 and p["sounds"]["bass"] == "synth:808"
    assert E.make_plan(words+", 4 bar loop", seed=4316)["length"] == "loop"
    assert E.make_plan("UK drill with melodic rap", seed=4316)["style"] == "drill"
    assert E.make_plan("classic boom bap with melodic rap", seed=4316)["style"] == "boombap"


@pytest.mark.parametrize("words", (
    "dark and spacious rap beat", "ambient hip hop", "dark, slow rap instrumental",
    "wavy rap beat", "spacious trap", "a modern hip-hop instrumental",
))
def test_description_of_the_rap_groove_stays_with_the_genre(words):
    p = E.make_plan(words, seed=731)
    assert p["style"] == "melodic_trap" and p["length"] == "auto_song"
    assert flow.mode(p) == "float" and 120 <= p["bpm"] <= 136 and p["sounds"]["bass"] == "synth:808"
    custom = E.make_plan(words+", 94 bpm, no 808, 4 bar loop", seed=731, flow="swing")
    assert custom["bpm"] == 94 and custom["length"] == "loop" and flow.mode(custom) == "swing"
    assert custom["sounds"]["bass"] != "synth:808"


def test_a_named_genre_wins_over_a_rap_description_and_instrumental_can_come_first():
    for name, style in (("UK drill", "drill"), ("boom bap", "boombap"), ("R&B", "rnb"),
                        ("country", "country"), ("West Coast", "westcoast")):
        assert E.parse_idea(name+" with a dark rap verse")["style"] == style
        assert E.parse_idea(name+" with atmospheric rap")["style"] == style
    for genre in ("trap", "rap", "hip-hop", "boom bap", "melodic trap", "808"):
        for prefix in ("instrumental ", "a beat for "):
            p = E.make_plan(prefix+genre, seed=742)
            assert p["length"] == "auto_song" and E.songcraft.active(p)
            assert E.suggested_length(prefix+genre+" 8-bar loop") == "loop8"
    assert E.suggested_length("trap with piano") == "loop"
    assert E.suggested_length("soulful R&B with hats behind the beat") == "loop"


def test_alternative_atmospheric_references_and_explicit_rnb_tempo_and_feel():
    words = "a beat Drake or Travis Scott would use"
    plans = [E.make_plan(words, seed=i) for i in range(16)]
    assert {(p["direction"], p["style"]) for p in plans} == {
        ("night", "rnb"), ("haze", "melodic_trap")}
    for i,p in enumerate(plans):
        assert E.make_plan("Travis Scott or Drake type beat", seed=i)["direction"] == p["direction"]
        assert p["length"] == "auto_song" and E.songcraft.active(p)
        assert E.make_plan(words+", psychedelic trap", seed=i)["direction"] == "haze"
        q = E.make_plan(words+", R&B instrumental at 83 bpm", seed=i)
        assert q["style"] == "rnb" and q["direction"] == "night" and q["bpm"] == 83
        assert E.make_plan(words+", beat switch", seed=i)["direction"] == "switch"
        for genre in ("rap", "hip-hop"):
            q = E.make_plan(words+", "+genre+" instrumental", seed=i)
            assert q["style"] == "melodic_trap" and q["direction"] == p["direction"]
            assert q["bpm"] >= 120 and flow.mode(q) in ("float", "late")
        rnb = E.make_plan("Travis Scott type R&B song", seed=i)
        assert rnb["direction"] == "night" and rnb["style"] == "rnb"
        assert rnb["design"]["night_pocket"] == 1 and rnb["design"]["structure"]
    assert E.suggested_length("smooth R&B instrumental") == "auto_song"
    assert E.suggested_length("smooth R&B instrumental, 8-bar loop") == "loop8"
    assert E.suggested_length("soulful R&B") == "loop"


@pytest.mark.parametrize("seed", (3, 8))
def test_mixed_reference_shortlist_keeps_one_time_and_key_per_session(seed):
    takes = producer.shortlist(idea="Drake or Travis Scott type rap beat", seed=seed)
    shared = {tuple(p[k] for k in ("style", "direction", "bpm", "root", "scale")) for p in takes}
    assert len(shared) == 1 and len(takes) == 3
    assert takes[0]["style"] == "melodic_trap" and takes[0]["bpm"] >= 120
    assert all(E.songcraft.active(p) and flow.mode(p) for p in takes)


@pytest.mark.parametrize("idea,style,direction,voice,glide", [
    ("Drake type beat with sliding 808s", "rnb", "night", None, .85),
    ("Drake rap beat with a classic 808", "melodic_trap", "night", "classic", None),
    ("Travis Scott beat with a hard 808", "melodic_trap", "haze", "punch", None),
    ("Travis Scott with classic 808s", "melodic_trap", "haze", "classic", None),
    ("slow R&B with a deep sliding 808", "rnb", None, "round", .85),
    ("UK drill with a classic sliding 808", "drill", None, None, .85),
    ("classic boom bap with a sliding 808", "boombap", None, None, None),
])
def test_patch_or_glide_does_not_reroute_the_genre(idea, style, direction, voice, glide):
    p = E.make_plan(idea, seed=39, flow="auto")
    assert p["style"] == style and p.get("direction") == direction
    assert p["sounds"]["bass"] == "synth:808"
    if voice:
        assert p["design"]["sub_voice"] == voice
    if glide is not None:
        assert p["glide"] == glide


def test_excluding_a_player_applies_to_the_generated_band_and_recasting():
    for seed in range(15):
        p = E.make_plan("country instrumental, no guitar, fiddle or harmonica", seed=seed)
        for band in (p, producer.change_instruments(p, "acoustic")):
            assert not (set(guitar.SOUNDS) | {"live:solo", "live:pedalsteel", "live:harmonica"}
                        ).intersection(band["sounds"].values())
        p = E.make_plan("psychedelic trap without 808s, piano or guitar", seed=seed)
        assert p["sounds"]["bass"] == "live:bass" and not p["rhythm"]["sub"]
        assert not set(guitar.SOUNDS).intersection(p["sounds"].values())
        assert p["sounds"]["chords"] not in ("live:grand", "live:piano", "synth:tapekeys")
    assert E.make_plan("country beat with upright bass, no 808", seed=3)["sounds"]["bass"] == "live:upright"


@pytest.mark.parametrize("text,parts", [
    ("drumless late-night rap", {"drums"}),
    ("psychedelic trap without drums or bass", {"drums", "bass"}),
    ("country beat, no lead melody or counter melody", {"melody", "counter"}),
])
def test_omitted_parts_stay_out_of_audio_and_midi_until_arranged_by_hand(text, parts):
    p = E.make_plan(text, seed=509, length="auto_song")
    ev, _ = E.arrange(p)
    assert {k for k,v in ev.items() if not v} == parts
    assert all(not (mask & parts) for _,_,_,mask in E.sections(p))
    assert E.arrange(E.deserialize_plan(E.serializable_plan(p)))[0] == ev
    rerolled = E.reroll(p, "chords")
    assert all(not E.arrange(rerolled)[0][k] for k in parts)
    revised = dict(p, custom_sections=[["Hook", 8, 1., E.PARTS]])
    assert all(E.arrange(revised)[0][k] for k in parts)


def test_negative_solo_or_vocal_request_keeps_the_lead_instrument():
    p = E.make_plan("country backing beat without a lead singer, no guitar solo", seed=2)
    assert not voices.active(p)
    assert not p["design"].get("omit_parts")
    assert p["guitar"]["solo"] == "off"
    assert E.arrange(p)[0]["melody"]


@pytest.mark.parametrize("wording", ["lead guitar", "guitar lead", "melody on guitar"])
def test_excluding_lead_guitar_leaves_the_acoustic_chords_and_the_tune(wording):
    text = f"Texas shuffle instrumental, acoustic guitar chords, no {wording} or bass"
    assert E.parse_idea(text)["roles"] == ["guitar"]
    for seed in (7, 36, 92, 187):
        p = E.make_plan(text, seed=seed)
        for q in (p, producer.change_instruments(p, "session"), E.deserialize_plan(E.serializable_plan(p))):
            assert q["sounds"]["chords"] == "live:guitar"
            assert q["sounds"]["melody"] not in (*guitar.SOUNDS, "live:pedalsteel", "live:stickgtr")
            assert q["guitar"]["solo"] == "off"
            assert q["design"]["omit_parts"] == ["bass"]
            assert q["design"].get("verse_lead") and not q["design"].get("open_hook")
        score = E.arrange(p)[0]
        assert score["melody"] and score["chords"] and not score["bass"]


def test_excluding_an_instrument_from_one_job_keeps_the_others_available():
    text = "country song with lead guitar but no rhythm guitar"
    p = E.make_plan(text, seed=17)
    assert p["sounds"]["melody"] == "live:guitar" and p["sounds"]["chords"] not in guitar.SOUNDS
    p = E.make_plan("country, no piano chords or guitar lead", seed=17,
                    sounds={"chords": "live:grand", "melody": "live:twang"})
    assert p["sounds"]["melody"] == "live:twang" and p["sounds"]["chords"] == "live:grand"
    p = E.make_plan("R&B with Tape Keys melody but no Tape Keys chords or flute replies", seed=46)
    assert p["sounds"]["melody"] == "synth:tapekeys" and p["sounds"]["counter"] != "live:flute"
    assert p["sounds"]["chords"] != "synth:tapekeys" and not p["design"].get("omit_parts")


def test_negation_scope_includes_the_last_item_and_stops_before_a_new_request():
    text = "atmospheric rap, no synth brass, pads, hi-hats, or vocals, with a deep 808"
    parsed = E.parse_idea(text)
    assert not parsed["roles"] and {"synth:velvet", "synth:halo"} <= set(parsed["excluded_sounds"])
    assert "synth:808" not in parsed["excluded_sounds"]
    p = E.make_plan(text, seed=7)
    assert not voices.active(p) and p["sounds"]["bass"] == "synth:808"
    assert p["design"]["hat_style"] == "off"
    assert not any(name in ("hat", "openhat", "pedal") for _, name, _ in E.arrange(p)[0]["drums"])
    p = E.make_plan("country song, skip the guitar solo, vocals, and bass", seed=17)
    assert not voices.active(p) and p["guitar"]["solo"] == "off"
    assert p["design"]["omit_parts"] == ["bass"]
    for word in ("bass", "guitar", "lead guitar"):
        parsed = E.parse_idea(f"country song, no drums, piano chords, or {word} during the first verse")
        assert not any(k in parsed for k in ("excluded_players", "excluded_sounds", "omit_parts", "no_solo"))


@pytest.mark.parametrize("phrase", ["without synths", "no synthesizers", "avoid synthesisers"])
def test_no_synths_keeps_real_players_and_honors_an_explicit_sub(phrase):
    for i in range(20):
        p = E.make_plan("Travis Scott type beat, "+phrase, seed=i)
        for q in (p, producer.change_instruments(p,"session")):
            assert all(q["sounds"][k].startswith("live:") for k in E.PARTS if k!="drums")
        q = E.make_plan("late night rap, deep 808 but "+phrase, seed=i)
        assert q["sounds"]["bass"] == "synth:808"
        assert all(q["sounds"][k].startswith("live:") for k in ("melody","chords","counter"))


def test_excluding_a_patch_or_synth_lead_leaves_a_playable_melody():
    text = "psychedelic trap without a synth lead, Tape Keys or Drift Pad"
    parsed = E.parse_idea(text)
    assert not parsed["roles"] and not parsed.get("omit_parts")
    blocked = {"synth:lead", "synth:silk", "synth:tapekeys", "synth:drift"}
    assert blocked.issubset(parsed["excluded_sounds"])
    for i in range(24):
        p = E.make_plan(text, seed=i)
        assert not blocked.intersection(p["sounds"].values())
        assert p["melody"] and p["sounds"]["bass"]=="synth:808"
    assert E.make_plan(text, seed=33, sounds={"melody":"synth:silk"})["sounds"]["melody"] == "synth:silk"


@pytest.mark.parametrize("phrase,sid", [("chopped Drift Pad", "synth:drift"),
                                         ("guitar chops", "live:guitar"),
                                         ("sliced piano", "live:grand")])
def test_named_slice_source_plays_the_chords(phrase, sid):
    for text in (phrase, phrase+" and flute", "flute and "+phrase):
        p = E.make_plan("psychedelic trap with "+text, seed=203)
        assert p["effect"]["mode"] == "slices"
        assert p["sounds"]["chords"] == sid
        if "flute" in text:
            assert p["sounds"]["melody"] == "live:flute"
        assert producer.change_instruments(p, "session")["sounds"]["chords"] == sid


@pytest.mark.parametrize("text,expected", [
    ("country shuffle with piano chords and upright bass", {"chords": "live:grand"}),
    ("country shuffle with banjo melody, steel guitar replies and acoustic guitar chords",
     {"melody": "live:banjo", "counter": "live:pedalsteel", "chords": "live:guitar"}),
    ("atmospheric rap with Stage 73 chords, flute replies, clean guitar lead",
     {"chords": "live:stage73", "counter": "live:flute", "melody": "live:clean"}),
    ("R&B with chords on Tape Keys, melody on guitar, sax on the counter melody",
     {"chords": "synth:tapekeys", "melody": "live:guitar", "counter": "live:sax"}),
    ("psychedelic trap, half-speed guitar, lead on Prism Pluck and cello answers",
     {"melody": "synth:prism", "chords": "live:guitar", "counter": "live:cello"}),
    ("country with lead pedal steel guitar and rhythm guitar",
     {"melody": "live:pedalsteel", "chords": "live:guitar"}),
    ("country with piano lead and fiddle replies", {"melody": "live:grand", "counter": "live:solo"}),
    ("R&B, piano chords and answering flute", {"chords": "live:grand", "counter": "live:flute"}),
])
def test_named_players_follow_their_jobs_in_any_order(text, expected):
    for seed in (10, 90, 109):
        p = E.make_plan(text, seed=seed, length="loop8")
        assert "synth" not in E.parse_idea(text)["roles"]
        for q in (p, producer.change_instruments(p, "session"), E.reroll(p, "chords"),
                  E.deserialize_plan(E.serializable_plan(p))):
            assert {k: q["sounds"][k] for k in expected} == expected
            assert len(set(q["sounds"].values())) == 5
            assert q["sounds"]["chords"][5:] not in E.S.session.SOLOISTS


def test_job_assignments_respect_pins_singer_and_playable_chords():
    p = E.make_plan("R&B piano chords, guitar melody, flute replies and a duet", seed=7)
    assert p["sounds"]["counter"] == "live:voxair" and p["vocal_hook"]["sound"] == "live:flute"
    assert E.songcraft.active(p, "trade_leads")
    assert voices.change(p, "off")["sounds"]["counter"] == "live:flute"
    p = E.make_plan("country song with fiddle chords and harmonica melody", seed=107)
    assert p["sounds"]["chords"][5:] not in E.S.session.SOLOISTS
    assert {p["sounds"]["counter"], p["sounds"]["melody"]} == {"live:solo", "live:harmonica"}
    p = E.make_plan("atmospheric rap with Tape Keys chords, guitar lead and answering flute",
                    seed=41, sounds={"chords": "live:stage73"})
    assert p["sounds"]["chords"] == "live:stage73" and p["sounds"]["counter"] == "live:flute"
    assert p["sounds"]["melody"] == "live:guitar"
    p = E.make_plan("country shuffle, Drift Pad chords and fiddle melody", palette="acoustic", seed=5)
    assert p["sounds"]["melody"] == "live:solo" and p["sounds"]["chords"].startswith("live:")


@pytest.mark.parametrize("text,active,sound", [
    ("country, only guitar chords", {"chords"}, "live:guitar"),
    ("slow R&B, piano chords only", {"chords"}, "live:grand"),
    ("R&B with only chords on felt piano", {"chords"}, "live:felt"),
    ("country beat, only drums and chords with piano", {"chords", "drums"}, "live:grand"),
    ("country, just chords with grand piano, 100 bpm", {"chords"}, "live:grand"),
    ("atmospheric rap, only drums and Tape Keys chords", {"drums", "chords"}, "synth:tapekeys"),
    ("psychedelic trap, drums, deep 808 and Drift Pad chords only", {"drums", "bass", "chords"}, "synth:drift"),
])
def test_narrowed_bands_play_the_named_chords_and_effect(text, active, sound):
    for seed in range(5):
        p = E.make_plan(text, length="loop", seed=seed)
        assert p["sounds"]["chords"] == sound
        assert {k for k,v in E.arrange(p)[0].items() if v} == active
        assert E.motion.PART.get(p["effect"]["mode"], "chords") in active
    assert E.make_plan("psychedelic trap, drums and bass only", seed=11)["effect"]["mode"] == "off"


def test_named_players_survive_shortlisting_and_session_bank_fallback(monkeypatch):
    text = "psychedelic trap with flute replies, reversed felt piano and a Prism Pluck lead"
    for p in producer.shortlist(idea=text, length="loop", seed=412):
        assert p["sounds"]["melody"] == "synth:prism"
        assert p["sounds"]["chords"] == "live:felt"
        assert p["sounds"]["counter"] == "live:flute"
        assert p["effect"]["mode"] == "backwards"
    monkeypatch.setattr(E.S.session, "installed", lambda: False)
    monkeypatch.setattr(E.S, "available", lambda sid: sid.startswith(("synth:", "kit:sib")))
    for sounds in (None, {"chords": "synth:tapekeys"}):
        p = E.make_plan(text, seed=4312, sounds=sounds, length="loop")
        assert p["sounds"]["chords"] == ("synth:tapekeys" if sounds else "synth:piano")
        assert p["sounds"]["melody"] == "synth:prism" and p["sounds"]["counter"] == "synth:whine"
    assert E.make_plan("country beat, felt piano", seed=11)["sounds"]["melody"] == "synth:piano"
    assert E.S.portable_sound("live:felt", "chords") == "synth:piano"


@pytest.mark.parametrize("phrase,sid,mode", [
    ("chopped Velvet Brass", "synth:velvet", "slices"),
    ("sliced Halo Pad", "synth:halo", "slices"),
    ("felt piano chops", "live:felt", "slices"),
    ("reverse choir pad", "synth:halo", "backwards"),
    ("half-speed synth brass", "synth:velvet", "halfspeed"),
])
def test_print_the_requested_layer_from_its_named_player(phrase, sid, mode):
    p = E.make_plan(f"atmospheric rap with {phrase} and a flute lead", seed=312)
    assert p["sounds"]["melody"] == "live:flute" and p["sounds"]["chords"] == sid
    assert p["effect"]["mode"] == mode and not voices.active(p)
    assert producer.change_instruments(p, "session")["sounds"]["chords"] == sid
