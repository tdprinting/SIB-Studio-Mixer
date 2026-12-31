"""Public composition choices exercised by Beat Studio on both platforms."""
import pytest

from sib_studio.core.beatgen import compare, country_player, engine as E, session, workstation


def _train(**options):
    return workstation.compose(False, idea="country train beat with steel-string guitar and fiddle",
                               seed=7433, style="country", length="auto_song", bpm=115, **options)[0]


@pytest.mark.parametrize("kit", ["country", "brushroom"])
def test_train_rebound_is_under_the_pick_and_offbeat_without_changing_the_pattern(kit):
    plan = _train(sounds={"drums": "kit:" + kit})
    assert plan["sounds"]["drums"] == "kit:" + kit
    assert country_player.phrasing(plan, "drums")
    start, _ = compare.passages(plan)["Hook"]
    def measure(p):
        return [(round(t - start), v, a) for t, v, a in E.arrange(p)[0]["drums"]
                if start <= round(t) < start + 16]
    measured = measure(plan)
    snares = {t: a for t, v, a in measured if v == "snare"}
    assert set(snares) == set(range(16))
    assert [t for t, v, _ in measured if v == "kick"] == [0, 4, 8, 12]
    for beat in range(0, 16, 4):
        assert snares[beat + 2] > 1.5 * snares[beat]
        assert max(snares[beat + 1], snares[beat + 3]) < snares[beat + 2] / 2
    manual = dict(plan, edited_parts=["drums"])
    assert not country_player.phrasing(manual, "drums")
    assert not country_player.phrasing(dict(plan, humanize=0), "drums")
    assert not country_player.phrasing(dict(plan, density="full"), "drums")
    # Files without the newer performance flags keep their written dynamics.
    legacy = dict(plan, design=dict(plan["design"], song_pocket=0))
    old = measure(legacy)
    assert [(t, v) for t, v, _ in old] == [(t, v) for t, v, _ in measured]
    assert sum(a for _, v, a in measured if v == "snare") < sum(a for _, v, a in old if v == "snare")


def test_train_can_use_the_room_recordings_and_still_works_without_the_bank(monkeypatch):
    monkeypatch.setattr(session, "kit_installed", lambda k: k == "brushroom")
    assert session.kit_choices("country", "train") == ("country",)
    assert set(session.kit_choices("country", "train", focused=True)) == {"brushroom", "country"}
    assert _train()["sounds"]["drums"] == "kit:brushroom"
    monkeypatch.setattr(session, "kit_installed", lambda k: False)
    assert session.kit_choices("country", "train", focused=True) == ("country",)


def test_rhodes_resolution_uses_the_recorded_tines_without_claiming_fm_keys():
    for text in ("Rhodes", "Rhodes piano", "stage 73"):
        assert E.parse_idea(text)["roles"] == ["stage73"]
    assert E.parse_idea("FM keys")["roles"] == ["fmkeys"]
    assert E.parse_idea("electric piano")["roles"] == ["rhodes"]
    plan = workstation.compose(False, idea="dark melodic trap with muted nylon guitar and warm Rhodes",
                               style="melodic_trap", seed=98107, length="auto_song")[0]
    assert "live:stage73" in plan["sounds"].values()
