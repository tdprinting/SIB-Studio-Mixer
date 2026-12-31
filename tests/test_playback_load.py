"""Playback route planning, foreground promotion and impact on project settings."""
from types import SimpleNamespace

import numpy as np

from sib_studio.core.effects import new_instance
from sib_studio.core.realtime import live_budget
from sib_studio.core.rt_benchmark import CHAIN
from sib_studio.core.project import Project
from sib_studio.gui.features import FeatureMixin


def test_live_insert_budget():
    chains=[(str(i), [new_instance(eid) for eid in CHAIN]) for i in range(12)]
    held=live_budget(chains,"11",{"4"})
    assert len(held)==10 and not {"4","11"} & held
    assert len(live_budget(chains,"11",{"4"},96000))==11
    assert not live_budget(chains[:2])
    cheap=[(str(i),[new_instance("gain")]) for i in range(12)]
    assert not live_budget(cheap)
    for _,chain in chains:
        for inst in chain:
            inst["enabled"]=False
    assert not live_budget(chains)


class Session(FeatureMixin):
    def __init__(self,p):
        self.state=SimpleNamespace(project=p,current_track=p.tracks[-1].id)
        self.ab_dry=False
        self.live_fx_on=True
        self.balance_fx=True
        self.engine=SimpleNamespace(available=True)


def test_automatic_mix_reserves_room_for_monitored_and_printed_racks(tmp_path):
    p = Project("Monitor", sr=48000, folder=str(tmp_path))
    for i in range(3):
        t = p.add_track(f"Vocal {i}")
        p.add_clip_from_array(t, np.full(1200, .1, np.float32), 0, "vocal")
        t.fx = [new_instance(eid) for eid in CHAIN]
    s = Session(p)
    focus = s.state.current_track
    user = dict(id="producer", rack=[new_instance("reverb")], print_fx=True)
    s.engine.people = [dict(id="disabled", enabled=False, monitor=True, rack=user["rack"]), user]
    s._balance_playback()
    assert len(s._prepared_fx) == 1
    s._balance_playback(record=True)
    assert len(s._prepared_fx) == 2 and focus not in s._prepared_fx
    s.engine.record_people = set()
    s._balance_playback(record=True)
    assert len(s._prepared_fx) == 1
    s.a_monitor = SimpleNamespace(isChecked=lambda: True)
    s._balance_playback()
    assert len(s._prepared_fx) == 2
    s.a_monitor = SimpleNamespace(isChecked=lambda: False)
    user["monitor"] = True
    s._balance_playback()
    assert len(s._prepared_fx) == 2
    user["monitor"] = False
    p.tracks[0].sends["reverb"] = -6.
    s._balance_playback()
    assert len(s._prepared_fx) == 2 and focus not in s._prepared_fx
    s.balance_fx = False
    s._balance_playback()
    assert not s._prepared_fx


def test_other_tracks_play_wet_audio_and_work_with_automation(tmp_path):
    p=Project("Heavy",sr=24000,folder=str(tmp_path))
    for i in range(4):
        t=p.add_track(f"Vocal {i}")
        p.add_clip_from_array(t,np.full(1200,.1,np.float32),0,"vocal")
        t.fx=[new_instance("gain",gain_db=-2.) for _ in range(10)]
        t.automation=[[0,-3.],[3000,-7.]]
    s=Session(p)
    s._balance_playback()
    assert len(s._prepared_fx)==2
    p.render_tracks([t for t in p.tracks if t.id in s._prepared_fx],workers=1)
    routes={r["id"]:r for r in s._engine_tracks(render=False)}
    for t in p.tracks:
        if t.id in s._prepared_fx:
            assert not routes[t.id].get("rack")
            assert not routes[t.id].get("auto")
            np.testing.assert_allclose(routes[t.id]["data"],p.track_audio(t)[1])
        else:
            assert len(routes[t.id]["rack"])==10
    focus=next(iter(s._prepared_fx))
    s._balance_playback(focus)
    assert focus not in s._prepared_fx
    s.balance_fx=False
    s._balance_playback()
    assert not s._prepared_fx and all(len(t.fx)==10 for t in p.tracks)
