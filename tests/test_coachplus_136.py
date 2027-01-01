"""Offline Coach model checks. No audio, device, network or Qt required."""
from copy import deepcopy
from pathlib import Path

import pytest

from sib_studio.core import studio_coach as SC
from sib_studio.core.project import Clip, Project, Track, UndoStack


def _session():
    p = Project("Session", sr=24000, folder=str(Path(__file__).parent))
    p.bpm = 120.0
    for role in ("Beat", "Lead", "Double", "Double", "Ad-lib", "Hook"):
        t = Track("Take" if role != "Beat" else role, role=role,
                  kind="beat" if role == "Beat" else "vocal",
                  volume_db=-4.0, clips=[Clip("unused", 0, 100)])
        p.tracks.append(t)
    return p


def _report(p, items, **metrics):
    mix = SC.PillarReport("Mixing", 75, "", items=items, metrics=metrics)
    return SC.SongCoachReport(p.name, 75, "", "", {"Mixing": mix})


def _issue(t, inner, severity=2):
    return SC.CoachItem("Mixing", severity, "Measured", "Listen on that line", track_id=t.id,
                        fix_label="Apply", fix=dict(type="vocal_fix", track_id=t.id, inner=inner))


def test_plain_requests_route_to_existing_tools():
    p = _session()
    original = deepcopy(p.to_dict())
    for request, action in (
        ("compress my lead", "fx"), ("comp my takes", "take_coach"),
        ("tune my lead to the beat", "pitch"), ("my vocals sound muddy", "fx"),
        ("make my vocals pop", "audit"), ("improve the ad-libs", "audit"),
        ("make vocals sit on the beat", "audit"), ("mix my voice over this beat", "audit"),
        ("clean up my lead", "audit"), ("improve my doubles", "audit"),
        ("pan my doubles", "mixer"), ("mix this beat", "beatmaker"),
        ("make me a beat", "beatmaker"), ("master the beat", "export"),
        ("write a trap beat", "beatmaker"), ("make me a dark rap beat", "beatmaker"),
        ("delay on my lead", "mixer"),
    ):
        reply = SC.ask_coach(p, request)
        assert reply["action"] == action and reply["steps"] and not reply["fix"], request
    assert "Check mix" in SC.ask_coach(p, "mix the beat")["answer"]
    assert "Ad-libs" in SC.ask_coach(p, "how to mix adlibs and doubles")["title"]
    assert p.to_dict() == original


def test_lyrics_preview_uses_the_director_and_never_modifies_song():
    p = _session()
    p.lyrics.update(text="My first line", concept="a night shift")
    original = deepcopy(p.to_dict())
    reply = SC.ask_coach(p, "write me a bar about my red truck over this beat")
    assert reply["action"] == "lyrics" and not reply["fix"]
    assert len(reply["answer"].splitlines()) == 2 and "truck" in reply["answer"].lower()
    assert "120 BPM" in reply["title"] and "Director" in reply["steps"][-1]
    hook = SC.ask_coach(p, "help with writing flow and hook")
    assert "Hook" in hook["title"] and "night shift" in hook["answer"].lower()
    assert p.to_dict() == original


def test_faders_are_local_audible_and_one_undo_step():
    p = _session()
    d1, d2 = p.tracks[2:4]
    d1.pan, d2.pan = -.4, .4
    d1.sends["reverb"] = -12.
    d2.automation = [[20, -2.]]
    for mute, empty in ((True, False), (False, True), (False, False)):
        p.tracks.append(Track("Take", role="Double", mute=mute,
                              clips=[] if empty else [Clip("unused", 0, 100, muted=not mute)]))
    original = deepcopy(p.to_dict())
    answer = SC.ask_coach(p, "Could you turn my doubles down by 2 dB?")
    assert p.to_dict() == original and not p.dirty
    undo = UndoStack(p)
    undo.push(answer["fix_label"])
    msg, ids, special = SC.apply_coach_fix(p, answer["fix"])
    assert msg and ids == [d1.id, d2.id] and not special
    expected = deepcopy(original)
    for i in (2, 3):
        expected["tracks"][i]["volume_db"] -= 2
    assert p.to_dict() == expected
    assert SC.apply_coach_fix(p, answer["fix"]) == ("", [], "")
    undo.do_undo()
    assert p.to_dict() == original


@pytest.mark.parametrize("change", ("gain", "solo", "role", "clip"))
def test_stale_fader_change_is_rejected_as_a_group(change):
    p = _session()
    proposal = SC.ask_coach(p, "turn down the doubles")["fix"]
    t = p.tracks[3]
    if change == "gain":
        t.volume_db += .5
    elif change == "solo":
        t.solo = True
    elif change == "role":
        t.role = "Lead"
    else:
        t.clips[0].muted = True
    before = deepcopy(p.to_dict())
    assert SC.apply_coach_fix(p, proposal) == ("", [], "")
    assert p.to_dict() == before and not p.dirty


def test_unambiguous_role_and_conservative_limits():
    p = _session()
    for q, index, delta in (("lead up 1 dB", 1, 1.), ("make my lead louder", 1, 1.5),
                            ("my ad libs are too loud", 4, -1.5), ("lower the beat 1db", 0, -1.),
                            ("raise the hook by 0.5 dB", 5, .5)):
        f = SC.ask_coach(p, q)["fix"]
        assert list(f["before"]) == [p.tracks[index].id] and f["delta"] == delta
    report = _report(p, [_issue(p.tracks[1], dict(type="volume", db=-1.))])
    for request in ("don't turn my lead down", "turn vocals up", "lower my double", "lead down 8 dB", "lower lead to -6 dB",
                    "turn lead up and adlibs down", "lower the lead in verse two", "raise lead 0 dB"):
        assert not SC.ask_coach(p, request, report)["fix"], request
    p.tracks[1].volume_db = 11.5
    assert not SC.ask_coach(p, "lead up 1 dB", report)["fix"]
    p.tracks[1].mute = True
    assert not SC.ask_coach(p, "lower my lead")["fix"]


def test_audit_is_scoped_to_the_requested_role_and_avoids_rack_rewrites():
    p = _session()
    lead, double, adlib = p.tracks[1], p.tracks[2], p.tracks[4]
    layer = SC.CoachItem("Mixing", 2, "Competes", "Layer is loud", track_id=double.id,
                         fix=dict(type="blend_layers"))
    report = _report(p, [_issue(adlib, dict(type="compress", spread=16), 3),
                         _issue(lead, dict(type="eq", mud=-2)), layer], layer_steps={double.id: -1.5})
    answer = SC.ask_coach(p, "improve my lead", report)
    assert answer["fix"]["track_id"] == lead.id
    lead.fx_bypass = True
    assert not SC.ask_coach(p, "improve my lead", report)["fix"]
    assert not SC.ask_coach(p, "improve my ad-libs", report)["fix"]
    answer = SC.ask_coach(p, "mix my doubles", report)
    assert answer["fix"] == dict(type="vocal_fix", track_id=double.id, inner=dict(type="volume", db=-5.5))


def test_buried_lead_uses_level_evidence_only():
    p = _session()
    p.tracks[-1].mute = True
    i = _issue(p.tracks[1], dict(type="volume", db=-1.))
    report = _report(p, [i], overlap_s=3.2, vocal_vs_beat_lu=-6., presence_gap=-10.5)
    assert SC.ask_coach(p, "lead buried by beat", report)["fix"] == i.fix
    report.pillars["Mixing"].metrics["vocal_vs_beat_lu"] = -.2
    reply = SC.ask_coach(p, "buried vocal", report)
    assert "-10.5 dB" in reply["answer"] and not reply["fix"]
