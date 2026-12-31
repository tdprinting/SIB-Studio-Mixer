"""Historical melody, source credit and editing ownership in both studios."""
import numpy as np
import pytest

from sib_studio.core.beatgen import credits, drums, engine as E, pocket_mix, songbook as book, workstation


def opening(p):
    ev, _ = E.arrange(p)
    t = 0
    for name, count, _, parts in E.sections(p):
        if name.startswith(("Hook", "Loop")) and "melody" in parts:
            size = min(len(book.get(p["songbook"]["id"])["degrees"]), count)
            return [(round(s-t,3),m) for s,d,m,v in ev["melody"] if t<=s<t+16*size]
        t += count*16
    raise AssertionError("No hook with the lead")


def test_country_strums_only_ease_on_a_strong_shared_backbeat():
    plan = dict(style="country", bpm=90, swing=.25, songbook={"id": "hard_times"},
                guitar={"mode": "auto"}, sounds={"chords": "live:steelgtr"},
                design={"theme_accompaniment": 1, "swing_division": 8})
    sr = 24000
    notes = [(t + offset, 4, m, 70) for t in (2, 6, 10)
             for offset, m in ((0., 55), (.075, 59), (.145, 62))]
    notes.append((14, 2, 64, 72))
    hits = [(2, "snare", 80), (2, "clap", 81), (6, "snare", 45),
            (10, "kick", 98), (14, "snare", 90)]

    def mix(p, events):
        a = np.ones((sr*3, 2), np.float32)
        pocket_mix.shape(a, sr, p, "chords", dict(chords=notes, drums=events))
        return a

    dry, wet = mix(plan, []), mix(plan, hits)
    t = round(drums.apply_swing(2, drums.swing_for(plan))*sr*15/plan["bpm"])
    assert wet[t, 0] / dry[t, 0] == pytest.approx(.69, abs=.001)
    np.testing.assert_array_equal(wet[:, 0], wet[:, 1])
    np.testing.assert_array_equal(wet[:t-sr//50], dry[:t-sr//50])
    np.testing.assert_array_equal(wet[t+sr//5:], dry[t+sr//5:])
    for override in (dict(edited_parts=["chords"]), dict(guitar={"mode": "pick"}),
                     dict(sounds={"chords": "live:grand"}), dict(songbook=None),
                     dict(style="trap"), dict(design={})):
        p = dict(plan, **override)
        np.testing.assert_array_equal(mix(p, hits), mix(p, []))


def test_changing_only_the_snare_drops_cached_country_strums():
    p = E.make_plan(theme_id="hard_times", style="country", seed=10838289)
    p["sounds"]["chords"] = "live:steelgtr"
    assert pocket_mix.balance_strums(p)
    score, _ = E.arrange(p)
    cache = {k: object() for k in score}
    assert "chords" in E.reusable_units(p, p, score, score, set(), cache)
    later = dict(score, drums=score["drums"] + [(4, "snare", 100)])
    assert "chords" not in E.reusable_units(p, p, score, later, {"drums"}, cache)


@pytest.mark.parametrize("name", list(book.THEMES))
def test_score_and_flipped_hook_reopen_with_notes_and_source(name, tmp_path):
    s = book.get(name)
    count = len(s["degrees"])
    assert count in (4, 8) and s["published"] <= 1925 and s["url"].startswith("https://")
    assert all(0 <= t < t+d <= 16*count+.00001 and 0<m<128 and 0<v<128 for t,d,m,v in s["notes"])
    assert all(t+d <= u+.00001 for (t,d,*_),(u,*_) in zip(s["notes"],s["notes"][1:]))
    expected = [(round(t,3),m) for t,d,m,v in s["notes"]]
    for mode in ("replay", "flip"):
        p = E.make_plan(theme_id=name, theme_mode=mode, seed=631, beat_vocals=False, environment="off")
        assert p["length"]=="auto_song"
        assert p["root"]==s["key"] and p["bpm"]==s["bpm"]
        assert not E.voices.active(p)
        assert p["progression"]==list(s["degrees"])
        rows = [(round(t,3),m) for t,d,m,v in p["melody"] if t<count*16]
        assert (rows==expected) == (mode=="replay")
        assert all(m in {n[2] for n in s["notes"]} for _,m in rows)
        assert all(t+d<=u+.00001 for (t,d,*_),(u,*_) in zip(p["melody"],p["melody"][1:]))
        assert opening(p)==rows
        path=tmp_path/(name+".sibbeat.json")
        E.save_plan_json(p,path)
        other=E.load_plan_json(path)
        assert opening(other)==rows
        assert s["composer"] in credits.for_plan(other)
        assert s["url"] in credits.for_plan(other, "melody")
        assert s["url"] not in credits.for_plan(other,"drums")
        E.write_midi(other,tmp_path/"arrangement.mid")
        assert (tmp_path/"arrangement.mid").read_bytes()[:4]==b"MThd"


def test_explicit_settings_transpose_the_whole_line_and_do_not_rewrite_it():
    source = book.THEMES["hard_times"]
    p = E.make_plan(style="melodic_trap", bpm=146, root=6, theme_id="hard_times", seed=4634,
                    length="loop", sounds={"melody":"live:c5grand"})
    assert p["length"]=="loop8" and p["loop_bars"]==8
    assert p["sounds"]["melody"]=="live:c5grand" and p["bpm"]==146 and p["style"]=="melodic_trap"
    assert [m for _,_,m,_ in p["melody"]]==[m+3 for _,_,m,_ in source["notes"]]
    assert E.update_chord_bar(p,1,5)["melody"]==p["melody"]
    q=E.reroll(p, "drums")
    assert q["songbook"]==p["songbook"] and q["melody"]==p["melody"]
    assert "songbook" not in E.reroll(p,"melody")
    changed=E.apply_note_edits(p, {"melody":[(0,4,68,78),(6,6,64,85)]})
    assert E.arrange(changed)[0]["melody"]==changed["melody"]


def test_three_take_search_keeps_the_selected_theme_and_fails_cleanly_on_bad_sources():
    takes = workstation.compose(True,theme_id="elise",seed=1210,beat_vocals=False)
    assert len(takes)==3 and len({p["sounds"]["melody"] for p in takes})>1
    for p in takes:
        assert p["scale"]=="harmonic minor" and p["swing"]==0 and p["style"]=="melodic_trap"
        assert opening(p)==[(round(t,3),m) for t,_,m,_ in book.get("elise")["notes"]]
    with pytest.raises(ValueError,match="Songbook"):
        E.make_plan(theme_id="other")
    with pytest.raises(ValueError,match="recording"):
        E.make_plan(theme_id="elise", reference={"bpm":78.})
    with pytest.raises(ValueError,match="Songbook"):
        E.deserialize_plan(dict(takes[0], songbook={"id":"other","version":1,"mode":"flip"}))


def test_lead_register_follows_the_score_and_respects_a_chosen_band():
    def pool(name, key=None, selected=None, **directions):
        source = book.get(name)
        result = set()
        for seed in range(64):
            _, players = book.defaults(source, "flip", seed, dict(roles=[], **directions),
                                       selected, True, root=source["key"] if key is None else key,
                                       scale=book.source_scale(source), style=None)
            if players and "melody" in players:
                result.add(players["melody"])
        return result

    # A high violin passage loses its attack on the short pizzicato sample.
    assert "live:pizz" not in pool("nachtmusik")
    assert "live:pizz" in pool("nachtmusik", key=2)
    assert "live:nylon" in pool("bach_prelude")
    assert "live:nylon" not in pool("bach_prelude", selected={"chords": "live:clean"})
    assert "live:trumpet" not in pool("memphis_blues", key=0)
    assert "live:trumpet" in pool("memphis_blues")
    assert pool("nachtmusik", selected={"melody": "live:pizz"}) == {"live:pizz"}
    assert not pool("bach_prelude", players={"melody": "jazzgtr"})
    assert not pool("hard_times", excluded_sounds={"live:solo"})


@pytest.mark.parametrize("name", list(book.THEMES))
def test_automatic_leads_keep_the_printed_notes_and_have_a_non_keyboard_voice(name):
    source = book.get(name)
    available = set()
    for seed in range(32):
        _, players = book.defaults(source, "replay", seed, {"roles": []}, None, True,
                                   root=source["key"], scale=book.source_scale(source), style=None)
        available.add(players["melody"])
    assert any(not E.ensemble.same_family(lead, "live:grand") for lead in available)
    written = [(round(t, 3), m) for t, _, m, _ in source["notes"]]
    for lead in sorted(available):
        p = E.make_plan(theme_id=name, seed=773, palette="session",
                        sounds={"melody": lead}, length="auto_song")
        assert p["sounds"]["melody"] == lead
        assert opening(p) == written


def test_switching_bach_to_minor_lowers_the_third_but_keeps_the_grid():
    p=E.make_plan(theme_id="bach_prelude",style="trap",root=2,scale="minor",seed=412)
    phrase=opening(p)
    assert phrase[:8]==list(enumerate((62,65,69,74,77,69,74,77)))
    assert len(phrase)==64
    assert all(m%12 in E.T.scale_notes(2,"minor") for _,m in phrase)
    assert opening(E.deserialize_plan(E.serializable_plan(p)))==phrase
    display=next(s for s in book.catalog() if s["id"]=="elise")
    assert display["key"]==E.T.key_name(9,"harmonic minor")


def test_phone_catalog_contains_titles_and_controls_without_embedding_the_notes():
    catalog=workstation.catalog()
    assert catalog["themeModes"]==book.MODES
    assert {s["id"] for s in catalog["songbook"]}==set(book.THEMES)
    assert not any("notes" in s for s in catalog["songbook"])
    for _,*roles in book._PLAYERS.values():
        assert all("live:"+role in catalog["melodic"] for role in roles)
