"""A singer is the clock and harmonic guide. Only the new score travels."""
from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path

import numpy as np
import pytest

from sib_studio.core import vocal_analysis as A, vocal_fit as F, vocal_session as V
from sib_studio.core import vocal_timing as timing, vocal_source as source
from sib_studio.core.beatgen import engine as E, vocal_backing as band
from sib_studio.core.project import Marker, Project, UndoStack


def test_only_fade_edges_need_scratch_copies_even_for_cropped_auditions(monkeypatch):
    sr = 8000
    vocal = np.random.default_rng(138).uniform(-.3, .3, (sr*4, 2)).astype("f")
    keep = vocal.copy()
    piece = timing.Piece(300, sr*3, 512, 48, 48)
    placed = timing.Timing((piece,), (0.,), 0.)
    apply_fade = timing.dsp.apply_fade
    expected = np.zeros((placed.end+10, 2), "f")
    expected[piece.start:placed.end] = apply_fade(vocal[300:300+piece.length], 48, 48)
    sizes = []

    def record(block, *args, **kwargs):
        sizes.append(len(block))
        return apply_fade(block, *args, **kwargs)

    monkeypatch.setattr(timing.dsp, "apply_fade", record)
    for frames in (128, 513, 540, 560, 4096, placed.end-23, placed.end, placed.end+10):
        np.testing.assert_array_equal(placed.render(vocal, frames), expected[:frames])
    np.testing.assert_array_equal(vocal, keep)
    assert max(sizes) == 48


def _voice(bars=12, bpm=120., sr=12000, *, singing=True, quiet_first=True, shift=.044):
    bar = 240./bpm
    duration = bars*bar
    frames = round(sr*duration)
    samples = np.zeros((frames,2), np.float32)
    notes, phrases, onsets = [], [], []
    for i in range(bars):
        t = bar*i+shift
        d = bar*.68
        energy = .37 if quiet_first == (i < bars//2) else .88
        key = (57,62,60,64)[i%4]
        if singing:
            notes.append(A.Note(t,t+d,key,.93))
        phrases.append(A.Phrase(t,t+d,energy))
        onsets.extend((A.Onset(t,.93),A.Onset(t+bar*(7 if i%2 else 5)/16,.77)))
        start = round(t*sr)
        y = np.arange(round(d*sr))/sr
        wave = energy*.24*np.sin(2*np.pi*440.*2**((key-69)/12)*y)
        samples[start:start+len(y)] = np.stack((wave,.83*wave),axis=1)
    env = tuple(p.energy for p in phrases for _ in range(round(bar/.05)))
    take = source.VocalTake("clip:private","Private","Unreleased","clip","Private","unused",duration,
                            0.,False,bpm,samples,sr,0.,4,9,"Minor",())
    analysis = A.VocalAnalysis(duration,bpm,.90,tuple(onsets),tuple(phrases),(),tuple(notes),
                               9 if singing else None, "minor" if singing else None, .81 if singing else 0.,
                               .80 if singing else 0.,env)
    return take, analysis


@pytest.mark.parametrize("feel", ["gentle", "tight"])
def test_nudge_after_automatic_alignment_does_not_disappear_near_the_start(feel):
    take,a = _voice(shift=.073)
    clock = timing.beat_clock(take,a)
    def adjusted(ms):
        return timing.place(a, clock, take.sr, len(take.audio), mode=feel, nudge_ms=ms)
    initial, later = adjusted(0), adjusted(32)
    assert initial.shifts_ms == later.shifts_ms
    assert later.pieces[0].start - initial.pieces[0].start == round(take.sr*.032)


def test_track_grid_and_clip_downbeat_and_free_recording():
    take,a = _voice()
    clock = timing.beat_clock(replace(take,beat_offset_s=-65.25),a,intro=2)
    assert clock.project and clock.pad == 5.25
    assert (clock.pad-65.25)%clock.bar == pytest.approx(0)
    assert timing.beat_clock(take,a).pad == 0.
    free = timing.beat_clock(replace(take,bpm=None),a)
    assert not free.project
    assert (free.pad+a.onsets[0].time)/.5 == pytest.approx(round((free.pad+a.onsets[0].time)/.5),abs=.08)
    assert not timing.beat_clock(replace(take,time_sig=3),a).project
    with pytest.raises(ValueError, match="40"):
        timing.beat_clock(take,a,bpm=0.)


def test_adjustments_keep_stereo_pitch_and_editable_phrase_edges():
    take,a = _voice(bars=6)
    a=replace(a,onsets=tuple(replace(o,time=o.time-.078 if 1.8 < o.time < 3. else o.time) for o in a.onsets))
    # The first attack of the second line is just before the beat.
    a=replace(a,phrases=tuple(replace(p,start=p.start-.078) if i==1 else p for i,p in enumerate(a.phrases)))
    clock=timing.beat_clock(take,a,intro=1)
    def placed(mode, nudge=0):
        return timing.place(a,clock,take.sr,len(take.audio),mode=mode,nudge_ms=nudge)
    original=placed("original")
    np.testing.assert_array_equal(original.render(take.audio)[2*take.sr:],take.audio)
    gentle,tight=placed("gentle"),placed("tight")
    assert 0 > gentle.shifts_ms[0] > tight.shifts_ms[0] >= -88
    assert 0 < gentle.shifts_ms[1] < tight.shifts_ms[1] <= 88
    assert max(abs(x) for x in gentle.shifts_ms) <= 42.1
    assert len(tight.pieces) >= 3
    assert all(l.start+l.length <= r.start for l,r in zip(tight.pieces,tight.pieces[1:]))
    y=tight.render(take.audio)
    for i,delta in enumerate(tight.shifts_ms):
        t=(2*i+1)*take.sr
        dest=t+2*take.sr+round(delta*take.sr/1000)
        np.testing.assert_array_equal(y[dest:dest+500],take.audio[t:t+500])
    assert placed("tight", -125).shifts_ms == tight.shifts_ms
    assert placed("tight", -125).end == tight.end-round(.125*take.sr)


def test_early_nudge_stops_before_first_consonant_and_breathless_phrases_move_together():
    take,a=_voice(3,shift=.185)
    clock=timing.beat_clock(take,a)
    move=timing.place(a,clock,take.sr,len(take.audio),nudge_ms=-230)
    assert -106 < move.nudge_ms < -104
    assert move.pieces[0].start == 0
    np.testing.assert_array_equal(move.render(take.audio),take.audio[move.pieces[0].src:])
    a=replace(a,phrases=(A.Phrase(.185,2.09,.8),A.Phrase(2.18,3.8,.9)),
              onsets=(A.Onset(.17,.95),A.Onset(2.065,.91)))
    tight=timing.place(a,clock,take.sr,len(take.audio),mode="tight")
    assert len(tight.pieces)==1 and tight.shifts_ms[0]==tight.shifts_ms[1]


@pytest.mark.parametrize("style",["trap","melodic_trap","boombap","rnb","country","pop"])
def test_an_original_song_spans_the_take_and_roundtrips_without_the_recording(style):
    take,a=_voice()
    song=F.compose(take,a,F.Options(style=style,intro=2),seed=217)
    p=song.plan
    assert p["style"]==style and p["bpm"]==120 and p["root"]==9 and p["scale"]=="minor"
    assert p["reference"] is None and not p.get("sketch") and not p.get("instrument_clip")
    assert not E.voices.vocal_parts(p) and p["ambience"]["scene"]=="off"
    score,count=E.arrange(p)
    assert count==len(band.rows(p))==len(E.song_chords(p))
    assert count*song.clock.bar >= song.clock.pad+take.duration_s
    assert all(score[part] for part in ("drums","bass","chords","melody"))
    assert all(0 < v <= 127 for notes in score.values() for t,*row in notes
               for v in [row[1] if len(row)==2 else row[2]])
    assert {"Verse","Hook","Intro","Outro"}.issubset(set(s[0] for s in E.sections(p)))
    assert E.section_markers(p)[1][0] == pytest.approx(4.)
    encoded=json.dumps(E.serializable_plan(p))
    for secret in (take.name,take.label,take.id,".sibproj","audio_data"):
        assert secret not in encoded
    restored=E.deserialize_plan(json.loads(encoded))
    assert E.arrange(restored)==(score,count)
    assert E.song_chords(restored)==E.song_chords(p)


def test_vocal_backing_can_lift_an_answer_without_lifting_the_sung_line():
    from sib_studio.core.beatgen import auto_mix
    sr = 12000
    take, a = _voice(6, sr=sr)
    song = F.compose(take, a, F.Options(style="trap", intro=1), seed=2281)
    p = song.plan
    assert auto_mix.enabled(p) and E.finisher.config(p)["profile"] == "vocal_ready"
    assert E.finisher.config(E.reroll(p, "chords"))["profile"] == "vocal_ready"
    assert not E.voices.vocal_parts(p) and p["ambience"]["scene"] == "off"
    # Steady, quiet instrumental answers would usually receive a lift.
    t = np.arange(sr*4)/sr
    def note(hz, amp):
        x = (amp*np.sin(2*np.pi*hz*t)).astype("f")
        return np.column_stack((x, x))
    lead = note(520., .024)
    drum = note(115., .25)
    def listen(plan):
        return dict(auto_mix.refine(plan, sr, [("drums", drum), ("melody", lead)]))["melody"]
    protected = listen(p)
    assert np.std(protected[:sr]) > np.std(lead[:sr])*1.05
    sung = slice(2*sr+sr//3, 3*sr)
    np.testing.assert_array_equal(protected[sung], lead[sung])
    assert np.std(listen(dict(p, vocal_pocket=False))[sung]) > np.std(lead[sung])*1.05
    clip = listen(dict(p, _audition={"start": 16}))
    np.testing.assert_array_equal(clip[sr//3:sr], lead[sr//3:sr])
    reduction = np.full(80, -1.5)
    np.testing.assert_array_equal(auto_mix._reserve_voice(p, sr, 512, reduction), reduction)
    # Monitoring uses the same backing as the recording export, without
    # applying the final profile's compression to the imported performance.
    guide = V.Guide(take, a, -22., V._peak(take.audio))
    original = take.audio.copy()
    backing = V.render(guide, song)
    restored = E.deserialize_plan(E.serializable_plan(p))
    np.testing.assert_array_equal(backing.audio, E.render_mix(restored, sr, recording=True))
    assert 0 < backing.peak <= .502
    np.testing.assert_array_equal(take.audio, original)


def test_new_beat_and_reversed_delivery_are_musically_distinct():
    take,a=_voice(bars=16)
    _,b=_voice(bars=16,quiet_first=False)
    options=F.Options(style="trap")
    first=F.compose(take,a,options,seed=811).plan
    second=F.compose(take,a,options,seed=905).plan
    reversed_take=F.compose(take,b,options,seed=811).plan
    assert E.sections(first)[0][0]=="Verse" and E.sections(reversed_take)[0][0]=="Hook"
    a_score,b_score=E.arrange(first)[0],E.arrange(second)[0]
    assert a_score["drums"] != b_score["drums"] and a_score["chords"] != b_score["chords"]
    assert a_score["bass"] != b_score["bass"]
    assert E.arrange(reversed_take)[0]["drums"] != a_score["drums"]


def test_repeated_quiet_refrain_or_real_project_sections_win_over_volume():
    take,a=_voice(12)
    mid=tuple(A.Onset(i*2+s,.8) for i in range(4,8) for s in (.36,.84,1.25))
    a=replace(a,onsets=a.onsets[:8]+mid+a.onsets[16:],
              envelope=(.38,)*80+(.98,)*160+(.38,)*160,
              notes=tuple(replace(n,midi=66) if 4<=i<8 else n for i,n in enumerate(a.notes)))
    p=F.compose(take,a,seed=313).plan
    assert [s[0] for s in E.sections(p)][:3]==["Hook","Verse","Hook"]
    marked=replace(take,markers=((0.,"Verse 1","section"),(8.,"Chorus","section"),
                                  (16.,"Verse 2","section"),(22.,"Private comment","cue")))
    p=F.compose(marked,a,seed=313).plan
    assert [s[0] for s in E.sections(p)][:3]==["Verse","Hook","Verse"]
    assert "Private comment" not in json.dumps(E.serializable_plan(p))


@pytest.mark.parametrize("bpm",[64.,128.,189.])
def test_full_song_extends_a_single_hook_without_looping_the_singer(bpm):
    take,a=_voice(3,bpm=bpm)
    p=F.compose(take,a,F.Options(full_song=True),seed=814).plan
    sections=E.sections(p)
    rows=band.rows(p)
    assert sum(s[1] for s in sections)==len(rows)
    assert 120 <= len(rows)*240/bpm <= 180
    assert sum(s[0]=="Hook" for s in sections)>=2
    assert any(s[0]=="Verse" for s in sections)
    assert not any(g[0] for g in rows[3:])
    assert E.arrange(p)[1]==len(rows)


def test_long_backing_with_one_hook_brings_the_fitted_chords_back_without_cutting_the_take():
    take,a=_voice(4)
    p=F.compose(take,a,F.Options(style="trap",full_song=True),seed=3145).plan
    rows=band.rows(p)
    cursor=0
    returns=[]
    for name,count,*_ in E.sections(p):
        if name=="Hook":
            returns.append([row[4] for row in rows[cursor:cursor+4]])
        cursor+=count
    assert len(returns)>=2 and all(r==returns[0] for r in returns)
    assert all(not row[0] for row in rows[4:])
    assert p["transitions"]["hook_drop_beats"]==0.
    assert not p["transitions"].get("final_hook_drop_beats")


@pytest.mark.parametrize("singing", [True, False])
def test_instrumental_return_quotes_the_delivery_without_a_second_vocal(singing):
    take,a=_voice(4, bpm=136, singing=singing)
    p=F.compose(take,a,F.Options(style="trap",full_song=True),seed=3145).plan
    call=p["vocal_fit"]["call"]
    assert [t for t,pc in call]==[0,5,16,23]
    assert any(pc >= 0 for t,pc in call) == singing
    score,bars=E.arrange(p)
    restored=E.deserialize_plan(json.loads(json.dumps(E.serializable_plan(p))))
    assert E.arrange(restored)==(score,bars)
    cursor=0
    quoted=[]
    for role,n,*_ in E.sections(p):
        if role=="Hook" and cursor>=4:
            for j in (0,1):
                start=16*(cursor+j)
                heard=[int(t-start) for t,*_ in score["melody"] if start<=t<start+16]
                quoted.append(heard==[t%16 for t,_ in call if t//16==j])
        if role=="Bridge":
            assert n<=8
        cursor+=n
    assert quoted and any(quoted)
    assert not E.voices.vocal_parts(p)
    for bad in ([[1,10],[1,9]], [[3,15]], [[-3,7]], [["t",0]], [[33,0]], None):
        with pytest.raises(ValueError,match="map"):
            E.deserialize_plan(dict(p,vocal_fit=dict(p["vocal_fit"],call=bad)))


def test_breath_answers_fit_the_beat_and_differ_in_length_and_rhythm():
    from sib_studio.core.beatgen.arrangement import Bar
    from sib_studio.core.beatgen import drums
    bar=Bar("Hook",0,3,8,False,False,1.,16,absolute=3)
    rhythms=set()
    for seed in range(0,56,7):
        p={"seed":seed, "swing":.3, "design":{"swing_division":8}}
        feel=drums.swing_for(p)
        for end in (55,56,60):
            reply=band._answer(p,bar,{0,4,7},[60,62,67,69],-1,52,end,feel)
            times=[drums.apply_swing(t,feel) for t,*_ in reply]+[drums.apply_swing(end,feel)]
            assert all(t>=52 and d>0 and m%12 in {0,4,7} and times[i]+d<times[i+1]
                       for i,(t,d,m,v) in enumerate(reply))
            if end==60:
                rhythms.add(tuple(t for t,*_ in reply))
    assert len(rhythms)>=4


def test_extended_vocal_answer_develops_after_the_first_instrumental_hook():
    """A gap inside the recording cannot trigger a rewrite of the sung refrain."""
    from copy import deepcopy
    from sib_studio.core.beatgen import arrangement, drumcraft, phrase_development

    rows = [[0, 0, 0, 0, 0, 0] for _ in range(32)]
    rows[0][0] = rows[6][0] = 0xfff0
    p = dict(seed=3200, root=9, scale="minor", swing=.25, density="open", style="melodic_trap", writing=1,
             design=dict(version=2, motif=902126746, studio_pocket=1, production_mix=1),
             vocal_fit=dict(version=1, bars=rows, performance=1, call=[[5, -1], [9, 9]]),
             sounds={"drums": "kit:nightwire"}, rhythm=dict(seed=3200), rap=dict(phrasing=2))
    chart = [(arrangement.Bar("Hook", i//8, i%8, 8, i>=24, False, 1., 16,
                              absolute=i, root_pc=4), {4, 7, 11}, {"melody", "chords"})
             for i in range(32)]
    base = {i: [(2, 2.64, 67, 86), (5, 2.78, 64, 78)] for i in range(32)}
    initial = {"melody": [(16*i+t, d, m, v) for i in base for t,d,m,v in base[i]],
               "counter": [], "chords": []}
    assert band.after_take(p) == 7
    for edited in ("melody", "chords", "counter"):
        score = deepcopy(initial)
        phrase_development.hooks(dict(p, edited_parts=[edited]), score, chart)
        assert score == initial
    score = deepcopy(initial)
    phrase_development.hooks(p, score, chart)
    written = phrase_development._lane(score["melody"])
    assert all(written[i] == base[i] for i in range(16))
    assert all(written[i] == base[i] for i in (16, 17, 24, 25))
    assert len({tuple((t,m) for t,d,m,v in written[i]) for i in (15,23,31)}) == 3
    for i in (23,31):
        assert written[i][-1][2] % 12 in chart[i][1]
    kit = [(8, "clap", 110)]
    assert drumcraft.backbeat_phrase(p, chart[3][0], kit, 16) is kit
    assert drumcraft.backbeat_phrase(p, chart[8][0], kit, 16) != kit
    assert band.after_take(dict(p, vocal_fit=dict(p["vocal_fit"], follow_chords=False))) is None


def test_new_beat_can_prefer_a_fresh_trio_for_the_same_take():
    take,a=_voice(8)
    opts=F.Options(style="trap")
    one=F.compose(take,a,opts,seed=811).plan
    two=F.compose(take,a,opts,seed=811,recent=[one["sounds"]]).plan
    assert E.sections(one)==E.sections(two)
    assert [row[:4] for row in band.rows(one)]==[row[:4] for row in band.rows(two)]
    assert any(one["sounds"][k]!=two["sounds"][k] for k in ("melody","chords"))


def test_rap_without_a_clear_key_can_use_project_or_manual_controls():
    take,a=_voice(8,singing=False)
    song=F.compose(take,a,seed=433)
    assert song.key_source=="project"
    assert all(not row[5] for row in band.rows(song.plan))
    manual=F.compose(take,a,F.Options(bpm=90,project_grid=False,key=(0,"major"),mood="happy"),seed=433)
    assert (manual.clock.bpm,manual.plan["root"],manual.plan["scale"])==(90,0,"major")
    assert manual.clock.pad>=0. and manual.plan["mood"]=="happy"
    with pytest.raises(ValueError,match="256 bars"):
        F.compose(take,replace(a,duration=590.),F.Options(bpm=220.),seed=123)


def test_bar_harmony_and_rhythm_follow_sustained_notes_and_real_word_accents():
    take,a=_voice(8)
    p=F.compose(take,a,F.Options(style="trap"),seed=74).plan
    assert sum(n.midi%12 in {x%12 for x in E.T.chord(9,"minor",row[4])}
               for n,row in zip(a.notes,band.rows(p)))>=7
    from sib_studio.core.beatgen.arrangement import Bar
    bar=Bar("Verse",0,1,8,False,False,.84,16,root_pc=9,absolute=0)
    hit=[(0,"kick",96),(7,"kick",87),(8,"snare",98),(11,"hat",65)]
    bass=[(0,5,33,93,None),(7,6,33,88,None)]
    p=dict(p,vocal_fit=dict(version=1,bars=[[65535,32,32,87,0,0]]))
    kit,low=band.rhythm(p,bar,hit,bass)
    assert [t for t,name,_ in kit if name=="kick"]==[0,5]
    assert [t for t,*_ in low]==[0,5] and low[0][1]<=5
    assert [h for h in kit if h[1]=="snare"]==[hit[2]]
    assert band.rhythm(dict(p,edited_parts=["drums"]),bar,hit,bass)==(hit,bass)


def test_invalid_map_is_rejected_and_a_reroll_preserves_the_guide():
    take,a=_voice(5)
    p=F.compose(take,a,F.Options(style="boombap"),seed=717).plan
    reload=E.reroll(p,"bass")
    assert reload["vocal_fit"]==p["vocal_fit"] and E.sections(reload)==E.sections(p)
    assert not E.reroll(p,"chords")["vocal_fit"]["follow_chords"]
    for row in ([0,0,0,61,-1,0],[65537,0,0,61,3,0],[0,1,1,75,1,"C"]):
        with pytest.raises(ValueError,match="map"):
            E.deserialize_plan(dict(p,vocal_fit=dict(version=1,bars=[row])))


def test_publish_waits_for_transient_windows_scan_but_respects_existing_song(tmp_path, monkeypatch):
    work, dest = tmp_path / "stage", tmp_path / "song"
    work.mkdir()
    (work / "take").write_bytes(b"new")
    real_rename = Path.rename
    attempts = []
    def locked_once(self, target):
        attempts.append(target)
        if len(attempts) == 1 or target.exists():
            err = PermissionError("scan")
            err.winerror = 5
            raise err
        return real_rename(self, target)
    monkeypatch.setattr(Path, "rename", locked_once)
    V._publish_song(work, dest)
    assert attempts == [dest, dest] and (dest / "take").read_bytes() == b"new"
    work.mkdir()
    with pytest.raises(FileExistsError):
        V._publish_song(work, dest)
    assert (dest / "take").read_bytes() == b"new" and work.is_dir()


def test_monitor_save_and_undo_use_exactly_the_same_dry_copy(tmp_path):
    take,a=_voice(5)
    original=take.audio.copy()
    song=F.compose(take,a,F.Options(style="trap",intro=1),seed=2281)
    guide=V.Guide(take,a,-22.,V._peak(take.audio))
    bed=np.zeros((round(len(band.rows(song.plan))*song.clock.bar*take.sr),2),np.float32)
    bed[::300]=.39
    backing=V.Backing(song,bed,take.sr,-22.,.39)
    new=V.monitor(guide,backing,mode="tight",nudge_ms=-15,level_db=1.5)
    before=V.monitor(guide,backing)
    compare=V.monitor(guide,backing,mode="tight",nudge_ms=-15,listen="original")
    np.testing.assert_array_equal(compare.audio,before.audio)
    assert not np.array_equal(new.audio,before.audio)
    assert V._peak(new.audio)<1
    for mode in ("beat","voice"):
        assert V._peak(V.monitor(guide,backing,listen=mode).audio)>0.
    path=V.save_new(guide,backing,new,tmp_path)
    assert Path(path).with_suffix(".sibbeat.json").is_file()
    assert V.save_new(guide,backing,new,tmp_path)!=path
    result=Project.open(path)
    assert result.bpm==take.bpm and [t.kind for t in result.tracks]==["beat","vocal"]
    expected=sum(result.render_track_dry(t,0,len(new.audio))[1] for t in result.tracks)
    np.testing.assert_allclose(expected,new.audio,atol=1e-6)
    tr=result.tracks[1]
    np.testing.assert_allclose(result.pool.get(tr.clips[0].file_id),original)
    np.testing.assert_array_equal(take.audio,original)
    active=Project("Current",sr=take.sr,folder=str(tmp_path/"Open"))
    previous=active.add_track("Old","beat")
    old=active.add_track("My vocal")
    active.markers=[Marker(123,"Keep me")]
    staged=V.stage(guide,backing,new,active.folder)
    undo=UndoStack(active)
    undo.push("Build around a vocal")
    V.install(active,staged,mute_source=old.id)
    assert previous.mute and old.mute and len(active.tracks)==4
    assert any(m.name=="Keep me" for m in active.markers)
    assert undo.do_undo()=="Build around a vocal"
    assert len(active.tracks)==2 and all(not tr.mute for tr in active.tracks)
    assert undo.do_redo()=="Build around a vocal"
    assert len(active.tracks)==4 and active.bpm==take.bpm



def test_hook_audition_uses_the_same_late_vocal_envelope_as_the_full_song():
    sr = 1200
    step = 150
    p = dict(bpm=120., vocal_fit=dict(version=1, bars=[[0,0,0,0,0,0]]*4 +
                                         [[0xffff,0,0,95,0,0]]*3 + [[0,0,0,0,0,0]]))
    song = np.ones((8*16*step,2),np.float32)
    hook = np.ones((4*16*step,2),np.float32)
    band.ride(song,sr,p,"melody")
    band.ride(hook,sr,dict(p,_audition={"start":64}),"melody")
    assert np.min(song[:40*step]) == 1. and np.min(hook) < .8
    np.testing.assert_array_equal(song[64*step:],hook)


def test_one_chord_change_keeps_the_other_bars_of_vocal_harmony():
    take,a=_voice(12)
    p=F.compose(take,a,F.Options(style="trap"),seed=901).plan
    original=E.song_chords(p)
    degree=(band.rows(p)[1][4]+2)%7
    q=E.update_chord_bar(p,1,degree=degree)
    chart=E.song_chords(q)
    assert original[1]!=chart[1]
    assert E.song_chords(p)==original
    assert band.rows(q)[1][4]==degree
    start=0
    for _,bars,_,_ in E.sections(p):
        for i in range(bars):
            if i%p["loop_bars"] != 1:
                assert original[start+i]==chart[start+i]
        start+=bars
