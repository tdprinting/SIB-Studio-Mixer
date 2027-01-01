"""Scoped stereo rides use the same reversible editor as levels and echoes."""
import numpy as np
from sib_studio.core.beatgen import director_commands as cmd, director_moves as desk, director_width as width

FORM = [("Verse",2),("Hook",2),("Verse",2),("Hook",2)]
BAND = dict(sounds=dict(chords="live:pizz",melody="live:vibes",counter="live:glass"))


def rejects(fn,*args):
    try:
        fn(*args)
    except ValueError:
        return
    raise AssertionError(args)


def test_width_language():
    for text, lane, value, windows in (
            ("make chorus 2 wider","all",1,[[6,8]]),
            ("widen my last hook","all",1,[[6,8]]),
            ("make the first hook sound wider","all",1,[[2,4]]),
            ("narrow the chords in verse 1","chords",-1,[[0,2]]),
            ("make the replies narrower in bar 5","counter",-1,[[4,5]]),
            ("widen the bell in bars 4-6","melody",1,[[3,6]]),
            ("restore natural width","all",0,[[0,8]]),
            ("restore the original width of the chords in verse one","chords",0,[[0,2]])):
        move = cmd.parse(BAND, FORM, text)
        assert move==dict(action="width", lane=lane, amount=value, windows=windows),text
        assert "width" in cmd.label(move).lower() or "wide" in cmd.label(move).lower() or "narrow" in cmd.label(move).lower()
    assert cmd.parse(BAND, FORM, "make the second hook bigger")["action"]=="lift"
    for text in ("make the drums wider","widen bass","narrow the kick","don't widen the hook",
                 "widen the hats", "narrow 808 in verse 1", "widen the lead by 6 dB"):
        rejects(cmd.parse,BAND,FORM,text)


def test_width_state_and_protection():
    moves=[cmd.parse(BAND,FORM,x) for x in ("widen the whole song","narrow the chords in verse one",
                                             "restore natural width in bar 2")]
    p=dict(BAND,directions=dict(version=1,form=[list(r) for r in FORM],moves=moves))
    desk.check(p["directions"])
    assert width.curve(p,moves,"chords",8)==[-1,0,1,1,1,1,1,1]
    assert width.curve(p,moves,"melody",8)==[1,0,1,1,1,1,1,1]
    assert not any(width.curve(p,moves,"drums",8))
    assert not any(width.curve(p,moves,"bass",8))
    for lane, changes in (("melody",dict(instrument_clip=dict(enabled=True))),
                          ("chords",dict(edited_parts=["chords"])),
                          ("melody",dict(sketch=True)),
                          ("counter",dict(vocal_hook={"mode":"answer"})),
                          ("counter",dict(sounds={"counter":"live:voxair"})),
                          ("chords",dict(sounds={"chords":"synth:choir"}))):
        assert width.curve(dict(p,**changes),moves,lane,8)==[0]*8
    q=dict(p,design=dict(player_edits={"Hook/1":[["melody"],[]]}))
    assert width.curve(q,moves,"melody",8)==[1,0,1,1,1,1,0,0]
    assert not desk.active(q,[("Verse",8)])
    for key, value in (("lane","drums"), ("lane","bass"), ("amount",True), ("amount",1.0), ("amount",9)):
        rejects(desk.check,dict(p["directions"],moves=[dict(moves[0],**{key:value})]))
    assert desk._conflicts(moves[0],moves[1])
    assert not desk._conflicts(moves[1],dict(moves[0],windows=[[2,3]]))


def test_width_native_mono_and_bounds():
    rng=np.random.default_rng(16)
    sr=8000
    samples=rng.uniform(-.3,.3,8*sr).astype(np.float32)
    mono=np.column_stack((samples,samples))
    for audio in (samples,samples[:,None],mono,np.broadcast_to(samples[:,None],mono.shape)):
        assert width.apply(audio,sr,120,[1,-1,0,1],0,consume=False) is audio
    side=rng.uniform(-.045,.045,len(samples)).astype(np.float32)
    x=np.column_stack((samples+side,samples-side))
    backup=x.copy()
    y=width.apply(x,sr,120,[0,1,1,0],0,consume=False)
    assert np.array_equal(x,backup)
    assert np.array_equal(x[:2*sr+1],y[:2*sr+1]) and np.array_equal(x[6*sr-1:],y[6*sr-1:])
    np.testing.assert_allclose(y.sum(axis=1),x.sum(axis=1),rtol=0,atol=1e-7)
    np.testing.assert_allclose(y[3*sr:5*sr,0]-y[3*sr:5*sr,1],2.5*side[3*sr:5*sr],rtol=0,atol=1e-7)
    x.flags.writeable=False
    seg=width.apply(x[2*sr:4*sr],sr,120,[0,1,1,0],1,consume=True)
    assert np.array_equal(y[2*sr:4*sr],seg)
    assert width.apply(x,sr,120,[0]*4,0,consume=False) is x
    opposed=np.column_stack((samples,-samples))
    assert width.apply(opposed,sr,120,[1]*4,0,consume=False) is opposed


def test_width_fades_and_no_repeated_attack():
    x=np.tile(np.array([.41,.29],np.float32),(8*8000,1))
    for mode in (1,-1):
        y=x.copy()
        assert width.apply(y,8000,120,[0,mode,mode,0],0,consume=True) is y
        assert np.max(np.abs(np.diff(y[:,0]))) < .0002
        assert y[31999,0] == y[32000,0]
        assert abs((y[32000,0]-y[32000,1])/.12-(1.25 if mode==1 else .68)) < 1e-5


def test_width_ride_history_and_dry_restore():
    form=[(name,size,1.,set(cmd.LANES)) for name,size in FORM]
    p=dict(BAND,bpm=120,custom_sections=form)
    a=desk._pack(p,form,cmd.parse(p,form,"widen the second verse"))
    b=desk._pack(a,form,cmd.parse(a,form,"restore natural width in the second verse"))
    assert desk.undo(b)==a and desk.undo(a)==p
    excerpt={"start":4*16}
    raw=np.tile(np.array([.22,.28],np.float32),(8000,1))
    for lane in cmd.LANES:
        result=desk.ride(dict(a,_audition=excerpt),8000,lane,raw,consume=False)
        assert np.array_equal(result,raw)==(lane in ("drums","bass"))
        assert np.array_equal(desk.ride(dict(b,_audition=excerpt),8000,lane,raw,consume=False),raw)
        assert np.array_equal(desk.ride(dict(a,_audition=excerpt,_skip_directions=True),
                                       8000,lane,raw,consume=False),raw)
    assert np.array_equal(desk.ride(dict(a,custom_sections=form[:-1]),8000,"chords",raw,consume=False),raw)
    assert np.array_equal(desk.ride(dict(a,_audition=excerpt,edited_parts=["chords"]),
                                   8000,"chords",raw,consume=False),raw)
