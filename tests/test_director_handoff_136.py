"""Section handoffs are composed at rehearsal, with no extra noise by default."""
from copy import deepcopy
import json
from types import SimpleNamespace

import numpy as np
import pytest

from sib_studio.core.beatgen import (auto_mix, director, director_handoff as hand, director_score,
                                     engine, guitar, mixing, sends, workstation)


@pytest.fixture(scope="module")
def song():
    return workstation.compose(False, director="auto", style="trap", length="auto_song", seed=137144,
                               idea="Full dark rap song, room for verses", beat_vocals=False, environment="off")[0]


def test_new_arrival_uses_existing_players_and_preserves_legacy_swell(song):
    plan = deepcopy(song)
    assert "handoffs" in plan["director"]
    d = plan["director"]
    form = engine.sections(plan)
    sr, sps = 8000, 15/plan["bpm"]
    frames = 1+round(sum(n for _, n, *_ in form)*16*sr*sps)
    assert hand.active(plan, form)
    assert not engine.voices.active(plan) and plan["ambience"]["scene"] == "off"
    assert mixing.transition_track(plan, form, sps, frames, sr) is None
    keep = engine.deserialize_plan(json.loads(json.dumps(engine.serializable_plan(plan))))
    assert d == keep["director"]
    assert engine.arrange(keep) == engine.arrange(plan)
    d.pop("handoffs")
    assert not hand.active(plan, form)
    original = mixing.transition_track(plan, form, sps, frames, sr)
    assert np.max(abs(original)) > .0001
    director.review(plan)
    assert "handoffs" not in plan["director"]
    assert mixing.transition_track(sends.change(plan, reverse=False), form, sps, frames, sr) is None


@pytest.mark.parametrize("label,kind", list(zip(workstation.CUES["Into the hook"],
                                                ("hold", "ring", "rise", "dive", "clean", "fx"), strict=True)))
def test_editable_hook_prompts(label, kind):
    assert hand.request(label) == kind
    assert hand.request("No risers. "+label) != "fx"
    assert hand.request("No effects. "+label) == "clean"


def test_requested_and_automatic_arrangements_stay_separate():
    for opts in (dict(idea="Full rap song, riser before the hook"), dict(director="classic"),
                 dict(transitions=dict(hook_drop_beats=1.)), dict(length="loop8"),
                 dict(style="country"), dict(idea="Full rap, keep the hook")):
        settings = dict(style="trap", length="auto_song", seed=12003, director="auto")
        p, = workstation.compose(False, **dict(settings, **opts))
        assert "handoffs" not in (p.get("director") or {})


@pytest.mark.parametrize("bad", (None, {}, [[True, "rise"]], [[1, "rise"]], [[3, "cut"], [3, "hold"]],
                                [[3, {}]], [[3, "bad"]], [[3, "rise", 3]], [[-1, "ring"]]))
def test_only_unique_hook_boundaries_are_valid(bad):
    d = dict(version=1, mode="space", parts=[[2, 2, 2, 2, 2, 16]]*8, layout=[["Verse", 4], ["Hook", 4]])
    director_score.check(dict(d, handoffs=[[3, "ring"]]))
    with pytest.raises(ValueError, match="hook pickup"):
        director_score.check(dict(d, handoffs=bad))


def example(song, kind="dive"):
    plan = deepcopy(song)
    parts = {"drums", "chords", "melody", "bass"}
    form = [("Verse", 4, .8, parts), ("Hook", 4, 1., parts)]
    plan.update(idea="", bpm=92, humanize=.6, transitions=dict(hook_drop_beats=0), design={},
                guitar=guitar.settings("clean guitar", 14, "auto"),
                sounds=dict(melody="live:clean", chords="live:grand"),
                director=dict(version=1, mode="space", parts=[[2, 2, 2, 2, 2, 16]]*8,
                              layout=director_score.layout(form)))
    plan["guitar"].update(version=3, solo="off")
    out = dict(chords=[(48, 7., 50, 64), (54, 4., 57, 60)], melody=guitar.Notes(), bass=[], counter=[], drums=[])
    out["melody"].append((64, 3., 67, 92))
    chart = [(SimpleNamespace(role=role, visit=0), {2, 6, 9}, parts) for role, size, *_ in form for _ in range(size)]
    if kind == "ring":
        out["melody"].insert(0, (56, 1.4, 69, 77))
    hand.write(plan, {}, kind, form, director._listen(out, 8), chart)
    return plan, out, chart, form


def test_descending_guitar_pickup_uses_the_chord_and_only_an_open_slot(song):
    plan, out, chart, form = example(song)
    assert plan["director"]["handoffs"] == [[3, "dive"]]
    old = deepcopy(out)
    hand.play(plan, out, chart[:4])
    assert out == old  # The shortlist can end exactly on the section boundary.
    hand.play(plan, out, chart)
    t, length, midi, velocity = out["melody"][0]
    assert 56 <= t < t+length < 64 and velocity <= 92
    assert midi % 12 in chart[3][1]
    mode, amount = out["melody"].landings[t, midi]
    assert mode == "fall" and (midi+amount) % 12 in chart[3][1]
    assert out["melody"][1:] == old["melody"] and out["chords"] == old["chords"]
    touch = guitar.Touch(-1, mode, amount, .7, fretted=True)
    curve = guitar.pitch(touch, np.arange(800)/1000)
    assert np.isfinite(curve).all() and np.allclose(curve[:120], amount) and np.allclose(curve[-90:], 0.)
    assert np.max(np.diff(curve)) <= 1e-6 and np.max(abs(np.diff(curve))) < .05
    for modification in (dict(edited_parts=["melody"]), dict(sketch={"v": 1}),
                         dict(design={"player_edits": {"Verse/0": [["melody"], []]}})):
        keep = deepcopy(old)
        hand.play(dict(plan, **modification), keep, chart)
        assert keep == old
    crowded = deepcopy(old)
    crowded["counter"] = [(59, 4., 62, 82)]
    hand.play(plan, crowded, chart)
    assert crowded["melody"] == old["melody"]


def test_held_chord_changes_only_its_release(song):
    plan, out, chart, form = example(song, "hold")
    assert plan["director"]["handoffs"] == [[3, "hold"]]
    before = deepcopy(out)
    hand.play(plan, out, chart)
    assert out["chords"][-1][1] > before["chords"][-1][1]
    keep = out["chords"][-1]
    assert sum(keep[:2]) < 64
    out["chords"][-1] = (keep[0], before["chords"][-1][1], *keep[2:])
    assert out == before


def test_echo_reaches_print_and_audition_but_not_user_edits(song, monkeypatch):
    plan, out, chart, form = example(song, "ring")
    assert plan["director"]["handoffs"] == [[3, "ring"]]
    monkeypatch.setattr(engine, "sections", lambda _: form)
    sr, length = 12000, 240./plan["bpm"]*12000
    x = np.zeros((round(8*length), 2), np.float32)
    start = round(3.5*length)
    x[start:start+1200] = .1*np.sin(np.arange(1200)[:, None]*.23)
    def printed(p, signal=x):
        return dict(auto_mix.refine(p, sr, iter([("melody", signal)])))["melody"]
    y = printed(plan)
    a, b = round(3*length), round(4*length)
    assert np.max(abs(y[a:b]-x[a:b])) > .001
    assert np.array_equal(x[:a], y[:a]) and np.array_equal(x[b:], y[b:])
    window = dict(plan, _audition=dict(start=48, generated_form=True))
    assert np.max(abs(printed(window, x[a:b])-x[a:b])) > .001
    assert np.array_equal(printed(dict(plan, edited_parts=["melody"])), x)
    assert np.array_equal(printed(sends.change(plan, echo=False)), x)
    assert np.array_equal(printed(sends.change(plan, dry=["melody"])), x)
    assert np.array_equal(printed(dict(plan, design=dict(sends=dict(no_echo=["melody"])))), x)


def test_natural_gap_tightens_only_the_last_half_beat(song, monkeypatch):
    plan, _, _, form = example(song, "cut")
    monkeypatch.setattr(engine, "sections", lambda _: form)
    assert plan["director"]["handoffs"] == [[3, "cut"]]
    sr = 8000
    b = round(4*240.*sr/plan["bpm"])
    x = np.ones((b*2, 2), np.float32)
    y = hand.release(plan, sr, "chords", x, consume=False)
    assert np.min(y[b-800:b]) == 0 and np.max(abs(np.diff(y[:, 0]))) < .02
    assert np.all(y[b:] == 1.) and np.all(y[:b-round(sr*.4)] == 1.)
    assert np.all(x == 1.)


def test_hook_picker_preserves_preset_and_selects_a_song():
    preset = next(p for p in workstation.PRESETS if p.get("chord_rhythm") not in (None, "auto"))
    base = preset["idea"]
    join = " " if base.endswith((".", "!", "?", ",")) else ". "
    for cue in workstation.CUES["Into the hook"]:
        opts = dict(idea=cue)
        director.Session("auto", opts)
        assert opts.get("length") == "auto_song"
        assert workstation._preset_comp(base+join+cue+".", preset["chord_rhythm"])
        assert not workstation._preset_comp(base+join+cue+". Different piano.", preset["chord_rhythm"])
        fixed = dict(idea=cue, length="loop8")
        director.Session("auto", fixed)
        assert fixed["length"] == "loop8"
    assert hand.request("No white noise risers") != "fx"
    assert hand.request("Don't use any cymbal risers") != "fx"


def test_honour_new_rest_and_cancel_a_stale_audition(song):
    p, out, chart, form = example(song)
    old = deepcopy(out)
    chart[3][0].cut = 8
    hand.play(p, out, chart)
    assert out == old
    assert not hand.active(dict(p, _audition=dict(generated_form=True)), form[:1])
    assert hand.active(dict(p, _audition=dict(generated_form=True, handoff_form=True)), form[:1])
    p["transitions"]["hook_drop_beats"] = 2
    assert not list(hand.live(p, form, "dive"))


def test_composed_ring_can_be_cleared_without_affecting_the_hat_edit(song):
    from sib_studio.core.beatgen import director_echo
    p, _, _, sections = example(song, "ring")
    values = dict(lane="melody", count=8, plan=p, sections=sections)
    hats = dict(action="thin", lane="hat", windows=[[3,4]], amount=-2)
    clear = dict(action="echo", lane="melody", windows=[[3,4]], amount=0)
    new_echo = dict(clear, amount=3)
    assert director_echo.curve([], **values)[3] == 2
    assert director_echo.curve([hats], **values)[3] == 2
    assert director_echo.curve([hats, clear], **values)[3] == 0
    assert director_echo.curve([clear, new_echo], **values)[3] == 3
    p["transitions"].update(hook_drop_beats=1.)
    assert not any(director_echo.curve([], **values))


@pytest.mark.parametrize("fx", ["whoosh", "swoosh", "white noise risers", "whooshes", "swooshes"])
def test_single_and_multiple_transition_fx(fx):
    assert hand.request(f"{fx} into the hook") == "fx"
    assert hand.request("No " + fx) == "clean"
    assert hand.request(f"No {fx}, echo the lead into the hook") == "ring"


@pytest.mark.parametrize("text", ["No transition effects", "No risers", "Avoid the swoosh"])
def test_explicit_break_not_undone_by_clean_instructions(text):
    p, = workstation.compose(False, style="trap", length="auto_song", seed=12003, director="auto",
                             idea=f"Full rap song. {text}.", transitions=dict(hook_drop_beats=1.))
    assert p["transitions"]["hook_drop_beats"] == 1.
    assert p["director"]["handoffs"] == []
    assert hand.active(p, engine.sections(p))
    assert mixing.transition_track(p, engine.sections(p), 15/p["bpm"], 80000, 8000) is None


def test_explain_missed_requests_and_retire_superseded_notes(song):
    p, _, _, form = example(song, "ring")
    assert "echoes" in hand.note(p, form)
    p["transitions"]["hook_drop_beats"] = 1.
    assert hand.note(p, form) is None
    p["transitions"]["hook_drop_beats"] = 0.
    clear = dict(action="echo", lane="melody", windows=[[3, 4]], amount=0)
    p["directions"] = dict(moves=[clear], form=director_score.layout(form))
    assert hand.note(p, form) is None
    p["idea"] = "Hold the last chord before the hook"
    p["director"]["handoffs"] = []
    assert "No opening for a held chord" in hand.note(p, form)
    p["idea"] = "Full song"
    assert hand.note(p, form) is None


def test_handoff_reaches_direct_stems_when_automatic_mixing_is_off(song, monkeypatch):
    from sib_studio.core.beatgen import director_moves, finisher
    p = finisher.change(deepcopy(song), profile="off")
    p["design"].pop("mix_pass", None)
    d = p["director"]
    for k in ("breaks", "releases"):
        d.pop(k, None)
    bar, _ = next(hand._ends(d["layout"]))
    d["handoffs"] = [[bar, "ring"]]
    assert not auto_mix.supported(p)
    sr, step = 12000, 15./p["bpm"]
    ev, _ = engine.arrange(p)
    calls = []
    real = director_moves.ride
    def track(plan, rate, part, audio, *, consume):
        calls.append(part)
        return real(plan, rate, part, audio, consume=consume)
    monkeypatch.setattr(director_moves, "ride", track)
    def mix(post):
        signal = np.zeros((sr, 2), np.float32)
        signal[:1200] = .1*np.sin(np.arange(1200)[:, None]*.15)
        engine.process_stems(p, {"melody": signal}, ev, sr, step, apply_user_gains=post)
    mix(False)
    assert not calls
    mix(True)
    assert calls == ["melody"]
    d["handoffs"] = []
    mix(True)
    assert calls == ["melody"]
