"""Test the actual player, mix and exported performance alongside the fretboard."""
from copy import deepcopy

import numpy as np
import pytest

from sib_studio.core.beatgen import engine as E, guitar, mixing, performance, producer, rap


def country():
    return E.make_plan("country in G major, electric guitar solo with bends over acoustic guitar strumming and piano",
                       seed=74,bpm=104,progression=[0,4,5,3],length="auto_song",humanize=.43)


def test_solo_playback_midi_and_edits(tmp_path):
    p=country()
    before=deepcopy(p)
    score,_=E.arrange(p)
    line=score["melody"]
    assert line.solos and len(line.solos)==4
    for bar in line.solos:
        phrase=[n for n in line if n[0]//16==bar]
        chord={k%12 for t,d,k,v in score["chords"] if t//16==bar}
        assert phrase and phrase[-1][2]%12 in chord
    played,_,_=performance.perform(p,"melody",line)
    assert {"bend","slide"}<={n[4].mode for n in played}
    assert played==performance.perform(p,"melody",line)[0]
    f=tmp_path/"song.mid"
    E.write_midi(p,f)
    data=f.read_bytes()
    assert bytes([0xB2,6,12]) in data and bytes([0xE2,0,64]) in data
    dry=guitar.change(guitar.change(p,"slides",False),"bends",False)
    assert all(not n[4].speed for n in performance.perform(dry,"melody",line)[0])
    edited=dict(p,edited_parts=["chords","melody"])
    assert not guitar.accompany(edited) and guitar.soloist(edited) is None
    with pytest.raises(ValueError):
        guitar.change(edited,"mode","pick")
    assert p==before


def test_warped_audio_preserves_the_source():
    sr=16000
    t=np.arange(sr)/sr
    wave=np.repeat(np.sin(440*2*np.pi*t)[:,None],2,axis=1).astype("float32")
    wave.setflags(write=False)
    touch=guitar.Touch(-1,"bend",-2.,.18)
    assert np.allclose(guitar.pitch(touch,np.array([0,.18,.24])),[-2.,0.,0.])
    y=guitar._warp(wave,touch,sr//2,sr)
    assert not np.allclose(y,wave[:len(y)])
    assert np.all(np.isfinite(y)) and np.max(abs(y))<=1.001


def test_right_hand_and_recast():
    p=country()
    s,_=E.arrange(p)
    pick=guitar.change(p,"mode","pick")
    assert E.arrange(pick)[0]["chords"]!=s["chords"]
    notes,_,_=performance.perform(p,"chords",s["chords"])
    ends={}
    for t,d,_,_,touch in notes:
        assert ends.get(touch.string,0)<=t
        ends[touch.string]=t+d
    assert len(ends)>=4
    p=E.make_plan("country with fingerpicked guitar",seed=5)
    assert producer.change_instruments(p,"session")["sounds"]["chords"]=="live:guitar"
    assert guitar.settings("solo violin and strumming",1,None)["solo"]=="auto"


@pytest.mark.parametrize("idea,lane",[
    ("G-Eazy","bay"),("J. Cole","soul"),("Travis Scott","orbit"),
    ("Joyner Lucas fast","bars"),("Joyer Lucas","bars")])
def test_rap_briefs(idea,lane):
    p=E.make_plan(idea+", quick intro",seed=5)
    assert p["rap"]["lane"]==lane
    assert E.sections(p)[0][:2]==("Intro",1)
    assert any(t<16 for t,*_ in E.arrange(p)[0]["melody"])


def test_staged_opening_and_four_bar_break():
    p=E.make_plan("full melodic trap song, night orbit with staged intro and bass break",bpm=144,seed=76)
    sections=E.sections(p)
    assert sections[0][:2]==("Intro",8)
    verse=0
    for name,size,*_ in sections:
        if name=="Verse":
            break
        verse+=size
    score,_=E.arrange(p)
    def kit(start):
        return {v for t,v,_ in score["drums"] if start<=t//16<start+4}
    assert not kit(0) and "kick" not in kit(4) and "hat" in kit(4)
    assert "kick" in kit(verse) and "kick" in kit(verse+8)
    assert "kick" not in kit(verse+4) and kit(verse+4)&{"clap","snare"}
    assert not any(verse+4<=t//16<verse+8 for t,*_ in score["bass"])
    assert any(verse+4<=t//16<verse+8 for t,*_ in score["chords"])
    manual=dict(p,custom_sections=E.serialize_sections(p))
    assert any(verse+4<=t//16<verse+8 for t,*_ in E.arrange(manual)[0]["bass"])


def test_music_cut_is_short_and_bypassed_for_hand_edits():
    p=E.make_plan("G-Eazy",seed=81)
    sections=E.sections(p)
    cut=rap.phrase_cut(p,sections)
    assert cut[1]-cut[0]==2
    assert rap.phrase_cut(dict(p,edited_parts=["chords"]),sections) is None
    assert rap.phrase_cut(dict(p,custom_sections=E.serialize_sections(p)),sections) is None
    audio=np.ones((9000,2),np.float32)
    mixing._cut_backing(audio,8000,120,(4,6))
    assert np.all(audio[:4000]==1) and np.all(audio[6000:]==1)
    assert np.all(audio[4100:5900]==0) and np.max(abs(np.diff(audio[:,0])))<.02
