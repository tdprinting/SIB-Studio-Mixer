"""A genre-only country request should compare the actual bands fairly."""
from sib_studio.core.beatgen import director, workstation


def test_auto_focus_does_not_charge_one_band_for_a_random_space_draw():
    options = dict(style="country", bpm=104, seed=10432)
    session = director.Session("auto", options)
    plan = dict(director={"mode": "space"}, design={"auto_country_band": 1})
    assert session.match(plan, (0, .7, 1.)) == 0.
    plan["director"]["mode"] = "pulse"
    assert session.match(plan, (0, .7, 1.)) == 0.
    assert director.Session("pulse", options).match(plan, (0, .7, 1.)) > 0.
    plan["director"]["mode"] = "space"
    assert director.Session("space", options).match(plan, (0, .7, 1.)) < 0.


def test_country_director_keeps_competitive_alternate_bands():
    plans = workstation.compose(True, director="auto", style="country", seed=10432, bpm=104)
    assert [p["playing"]["country"] for p in plans] == ["shuffle", "highway", "radio"]
    assert all(p["length"] == "auto_song" for p in plans)
