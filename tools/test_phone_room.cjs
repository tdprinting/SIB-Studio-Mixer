// Run in Node. Real writer, Director, audition, render and undo handlers with
// an in-memory document, a deferred worker, and no audio or persistent data.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm')
const assert=require('node:assert/strict')
const src=name=>fs.readFileSync(path.join(process.argv[2]||path.join(__dirname,'..','mobile'),name),'utf8')
const app=src('app.js')
function section(from,to){
 const i=app.indexOf(from),j=app.indexOf(to,i)
 assert.ok(i>=0&&j>i,from)
 return app.slice(i,j)
}
const methods=section('function sameBeatPlan(', 'const openProject=')+section('const audition=guard','const control=')+
 section('function directionDesk(','function showDirector(')+section('const rerender=guard','player.onplay=')
const writer=src('write.js').replace(/^import .+\r?\n/gm,'').replace(/^export /gm,'')
const plain=x=>JSON.parse(JSON.stringify(x))
const flow={flow:1,bpm:120,style:'trap',mood:'',form:[['Intro',4],['Verse',4]],swing:[0,0,0,0],
 bars:Array.from({length:8},()=>[0,0,0,0,0])}
const text='[Verse]\n{0.5}Private lyrics\n\nA second line\nAnother line'
const project=()=>({name:'Import',beat_flow:{...plain(flow),files:['beat']},time_sig:4,bpm:120,sr:48000,beat_offset_s:0,
 tracks:[{kind:'beat',clips:[{file_id:'beat',length:768000,start:0,src_in:0}]}],
 lyrics:{title:'Imported draft',text,timings:{1:408000},bars_per_line:1}})
const tick=()=>new Promise(resolve=>setImmediate(resolve))
function setup({full=false,projectDoc=null}={}){
 const nodes=[],ids=new Map(),requests=[],renders=[],history=[],notices=[],local=new Map()
 function el(tag,text,cls){
  const node={tag,textContent:text||'',className:cls,value:'',children:[],options:[{value:'first'}],
   dataset:{},classList:{toggle(){}},paused:true,pause(){this.paused=true},hidden:true,showModal(){},
   blur(){},scrollIntoView(){},setAttribute(){},setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b},
   append(...x){this.children.push(...x)},replaceChildren(...x){this.children=x;this.textContent=''}}
  nodes.push(node);return node
 }
 function $(selector){
  if(!ids.has(selector))ids.set(selector,el('div'))
  return ids.get(selector)
 }
 const btn=(s,onclick)=>Object.assign(el('button',s),{onclick})
 const button=name=>nodes.find(n=>n.tag==='button'&&n.textContent===name)
 const get=id=>nodes.find(n=>n.id===id)
 const shared={window:{},$,el,btn,all:()=>[],toast:s=>notices.push(s)}
 const w={...shared,clock:String,crypto:{randomUUID:()=>'uuid'},structuredClone,
  localStorage:{getItem:k=>local.get(k),setItem:(k,v)=>local.set(k,v)},
  setTimeout(){},setInterval(){},clearTimeout(){},clearInterval(){},confirm:()=>true}
 vm.runInNewContext(writer,w)
 const take=Symbol(),player=$('#player')
 player.dataset.songOffset=full?'0':'8'
 const passage=full?null:{bar:4,part:'Verse'}
 w.attachWriting('Sample',120,undefined,projectDoc,undefined,false,take)
 if(!projectDoc)w.use({text,lyricBpm:120,songTitle:'Draft A',lineBars:1})
 w.setBeatMap(flow,'Sample',passage,take)
 const stamp=(index,t)=>{
  $('#rehearse').onclick();$('#cues').children[index].onclick()
  player.currentTime=t;$('#stamp').onclick()
 }
 const info={plan:{title:'Sample',bpm:120,take:'Deep pocket'},passages:['Intro','Verse'],passageBars:{Intro:0,Verse:4}}
 const owner={name:'Sample',index:1,part:full?'full':'Verse',info,takes:[{},info],roomTake:take,hasPending:()=>owner.pending}
 let modal,complete
 const sample={paused:true,pause(){this.paused=true},dataset:{},starts:0}
 const ctx={...shared,session:owner,player,samplePlayer:sample,C:{},busy:false,history,hasEditor:()=>true,
  sheet:(title,...items)=>{modal=items},close:()=>{modal=null},
  select:(id,values,value)=>Object.assign(el('select'),{id,value}),label:(s,node)=>node,
  guard:f=>f,leaveEditor:()=>true,playResult:(...args)=>renders.push(args),auditionUrl:null,
  URL:{createObjectURL:()=>'',revokeObjectURL(){}},Blob:class {},playAudio:async s=>{s.starts++;s.paused=false},
  request:async data=>{
   assert.equal(ctx.busy,false);ctx.busy=true;requests.push(data)
   try{return await new Promise(resolve=>{complete=resolve})}
   finally{ctx.busy=false}
  }}
 vm.runInNewContext(methods+'\ndirectionDesk(session.info.plan,{});this.doUndo=undo;this.doRender=rerender',ctx)
 const proposal={request:'Lower counter 2 dB in bar 5',label:'Lower reply',detail:'Bar 5. Line 2.',first:4,part:'Verse'}
 const finish=async result=>{assert.ok(complete);complete(result||{proposal});complete=null;await tick()}
 const tap=name=>modal.find(n=>n.textContent===name).onclick()
 const ask=()=>{get('checkLyrics').onclick();return modal?.map(n=>n.textContent).join(' ')}
 const confirm=()=>tap('Check this take')
 const begin=()=>{assert.match(ask(),/Check this take/);confirm()}
 const checked=async()=>{begin();await finish();assert.equal(get('acceptDirection').hidden,false)}
 const change=()=>{$('#songTitle').value='Changed';$('#songTitle').oninput()}
 return {w,ctx,owner,player,sample,get,button,ask,confirm,tap,begin,checked,change,stamp,finish,$,history,requests,
  renders,notices,take,passage,room:()=>w.lyricRoom(take,120),note:nodes.find(n=>n.className==='directionCheck')}
}
const cases={
 'missing taps offer a route to Write without sending a request'(){
  const f=setup();assert.equal(f.ask(),undefined)
  assert.match(f.note.children[0].textContent,/Rehearse and tap Sync/)
  let tab;f.ctx.show=value=>{tab=value};f.button('Open Write').onclick()
  assert.equal(tab,'write');assert.equal(f.requests.length,0)
 },
 'explicit taps only, no heading or inferred cues, correct span and passage offset'(){
  const f=setup()
  assert.throws(f.room,/Sync/)
  f.stamp(0,.5);const capture=f.room()
  assert.deepEqual(plain(capture.data.rows),[[1,8.5,.5]])
  assert.equal(capture.data.rate,1);assert.equal(capture.current(),true)
  f.stamp(1,1.5);assert.equal(capture.current(),false)
  assert.deepEqual(plain(f.room().data.rows),[[1,8.5,.5],[3,9.5,1]])
  const snap=f.w.draftSnapshot()
  assert.deepEqual(plain(snap.times),{1:8.5,3:9.5})
  assert.equal(Object.keys(snap).some(k=>k.includes('room')),false)
  f.w.use(snap);assert.throws(f.room,/Re-sync/)
 },
 'full song keeps zero and moving to another passage does not add a second offset'(){
  const f=setup({full:true});f.stamp(0,0)
  assert.equal(f.room().data.rows[0][1],0)
  f.w.setBeatMap(flow,'Sample',{bar:4,part:'Verse'},f.take);f.player.dataset.songOffset='8'
  f.stamp(1,.25);assert.deepEqual(plain(f.room().data.rows),[[1,0,.5],[3,8.25,1]])
  f.$('#resetSync').onclick();assert.throws(f.room,/Sync/)
 },
 'unknown clock, standalone timer, altered line and tempo fail closed'(){
  const f=setup();f.stamp(0,.5)
  for(const t of ['unknown','',undefined,'0']){
   f.player.dataset.songOffset=t;assert.throws(f.room,/timed passage/)
  }
  f.player.dataset.songOffset='8'
  f.$('#lyricBpm').value='121';assert.throws(f.room,/tempo/)
  f.$('#lyricBpm').value='120';f.$('#lyrics').value=text.replace('Private','New');assert.throws(f.room,/Re-sync/)
  f.w.attachWriting('',120);f.w.setBeatMap(flow,'Sample',f.passage,f.take);assert.throws(f.room,/timed passage/)
 },
 'same-map take change plus one new tap cannot rebind a different line'(){
  const f=setup();f.stamp(0,.5);f.stamp(1,1.5)
  const other=Symbol();f.w.setBeatMap(flow,'Sample',f.passage,other)
  f.stamp(0,.25);assert.throws(()=>f.w.lyricRoom(other,120),/line 4/)
 },
 'only matching original Windows chart and unshifted backing can be confirmed'(){
  const f=setup({projectDoc:project()})
  assert.equal(f.room().imported,true);assert.match(f.ask(),/Includes imported/)
  assert.deepEqual(plain(f.room().data.rows),[[1,8.5,.5]])
  for(const mutate of [p=>p.tracks[0].clips[0].start=2,p=>p.tracks[0].clips[0].src_in=1,
   p=>p.beat_flow.bars[4][0]=99,p=>p.lyrics.timings[1]='408000',p=>delete p.sr,
   p=>p.tracks[0].clips[0].file_id='other',p=>p.time_sig=3,p=>p.beat_offset_s=.1,
   p=>{p.lyrics.flow=flow;p.tracks=[];delete p.beat_flow}]){
   const p=project();mutate(p);f.w.openWriting(p);assert.throws(f.room,/Re-sync|4\/4/)
  }
 },
 'named confirmation can cancel and cannot outlive an edited sheet'(){
  const f=setup();f.stamp(0,.5)
  const prompt=f.ask()
  for(const expected of ['Sample','Take 2','Deep pocket','Draft A','Verse','bars 5–8','120 BPM','4/4','0:00','8.50 s'])
   assert.ok(prompt.includes(expected),expected)
  assert.doesNotMatch(prompt,/Private lyrics/)
  f.tap('Cancel');assert.equal(f.requests.length,0)
  f.ask();f.change();f.confirm();assert.equal(f.requests.length,0)
 },
 async 'only numeric taps and clean map reach the score worker, no proposal leaves no Apply'(){
  const f=setup();f.stamp(0,.5);f.begin()
  const q=f.requests[0];assert.equal(q.action,'inspect');assert.equal(q.checkLyrics,'Verse')
  assert.doesNotMatch(JSON.stringify(q),/Draft A|Private lyrics/)
  assert.deepEqual(plain(q.lyricTaps.rows),[[1,8.5,.5]])
  await f.finish({proposal:{detail:'No clear cut.'}})
  assert.equal(f.note.textContent,'No clear cut.');assert.equal(f.get('acceptDirection').hidden,true)
 },
 async 'changes during inspection reject the result'(){
  for(const mode of ['pending','lyrics','plan','passage','session']){
   const f=setup();f.stamp(0,.5);f.begin()
   if(mode==='pending')f.owner.pending=true
   if(mode==='lyrics')f.change()
   if(mode==='plan')f.owner.info.plan={...f.owner.info.plan}
   if(mode==='passage')f.get('mixPassage').value='Intro'
   if(mode==='session')f.ctx.session={...f.owner}
   await f.finish();assert.equal(f.get('acceptDirection').hidden,true)
  }
 },
 async 'pending changes block confirmation and apply'(){
  const f=setup();f.stamp(0,.5);f.owner.pending=true
  assert.equal(f.ask(),undefined);assert.match(f.notices.at(-1),/pending/)
  f.owner.pending=false;await f.checked();f.owner.pending=true
  f.get('acceptDirection').onclick();assert.equal(f.requests.length,1);assert.equal(f.get('acceptDirection').hidden,true)
 },
 async 'returning to Session clears proposals after changing a clock or line'(){
  const f=setup();f.stamp(0,.5);await f.checked()
  f.$('#lyricBpm').value='123';f.$('#lyricBpm').oninput();f.owner.checkLyricReview()
  assert.equal(f.get('acceptDirection').hidden,true)
  assert.match(f.note.textContent,/Check lyrics again/)
 },
 async 'dismiss restores typed text without leaving a generated edit in the field'(){
  const f=setup();f.stamp(0,.5)
  const input=f.get('directionEdit');input.value='Keep this';input.oninput()
  await f.checked();assert.equal(input.value,'')
  f.button('Dismiss').onclick();assert.equal(input.value,'Keep this')
  f.get('acceptDirection').onclick();assert.equal(f.requests.length,1)
 },
 async 'new timing during A/B and new lyrics during Apply never install old results'(){
  for(const stage of ['hearDirection','acceptDirection']){
   const f=setup();f.stamp(0,.5);await f.checked()
   f.get(stage).onclick()
   if(stage==='hearDirection')f.stamp(0,.25);else f.change()
   await f.finish({bytes:[]})
   assert.equal(f.sample.starts,0);assert.equal(f.renders.length,0);assert.equal(f.history.length,0)
   assert.equal(f.get('acceptDirection').hidden,true)
  }
 },
 async 'valid audition, apply and undo reuse existing paths'(){
  const f=setup();f.stamp(0,.5);await f.checked()
  f.get('hearDirection').onclick();await f.finish({bytes:[]})
  assert.equal(f.sample.starts,1);assert.equal(f.requests[1].checkDirection,'Lower counter 2 dB in bar 5')
  f.get('acceptDirection').onclick();await f.finish({bytes:[]})
  assert.equal(f.requests[2].edit.directionEdit,f.requests[1].checkDirection)
  assert.equal(f.history.length,1);assert.equal(f.renders.length,1);assert.equal(f.renders[0][5],undefined)
  f.ctx.doUndo();await f.finish({bytes:[]})
  assert.equal(f.requests[3].plan,f.owner.info.plan);assert.equal(f.renders.length,2);assert.equal(f.history.length,0)
 },
 async 'level directions keep verified verse taps through both undos and Windows transfer'(){
  for(const deskUndo of [true,false]){
   const f=setup(),original={...f.owner.info,flow}
   f.owner.info.flow=flow
   const move={action:'level',lane:'counter',windows:[[4,5]],amount:-2}
   const edited={...original,plan:{...original.plan,directions:{version:1,form:flow.form,moves:[move]}}}
   f.w.filename=s=>s
   f.ctx.playResult=({takes:[info]},index,part,group,resume,token=Symbol())=>{
    f.owner.info=group[index]=info
    f.owner.roomTake=token
    f.w.setBeatMap(info.flow,'Sample',f.passage,token)
   }
   f.stamp(0,.5);await f.checked()
   const verify=()=>{
    assert.deepEqual(plain(f.w.lyricRoom(f.owner.roomTake,120).data.rows),[[1,8.5,.5]])
    const doc=f.w.windowsProject(48000,f.owner.info)
    assert.equal(doc.lyrics.timings[1],408000)
    assert.equal(doc.lyrics.timings_need_sync,undefined)
   }
   f.get('acceptDirection').onclick();await f.finish({takes:[edited]});verify()
   if(deskUndo)f.ctx.doRender({directionEdit:'Undo last direction'},'Verse',1,true)
   else f.ctx.doUndo()
   await f.finish({takes:[original]});verify()
  }
 },
 async 'different clocks, scores and non-level edits still invalidate taps'(){
  for(const change of ['map','score','action']){
   const f=setup();f.owner.info.flow=flow
   const info=plain(f.owner.info)
   const move={action:'level',lane:'counter',windows:[[4,5]],amount:-2}
   info.plan.directions={version:1,form:flow.form,moves:[move]}
   if(change==='map')info.flow.swing[1]=.2
   if(change==='score')info.plan.seed=75
   if(change==='action')move.action='thin'
   f.ctx.doRender({directionEdit:'Lower counter 2 dB in bar 5'},'Verse',1,true)
   await f.finish({takes:[info]});assert.equal(f.renders[0][5],undefined)
  }
 },
 async 'unmodified transport renders keep the same take identity'(){
  const f=setup();f.ctx.doRender({},'full');await f.finish({part:'full'})
  assert.equal(f.renders[0][5],f.take)
 }
}
;(async()=>{
 let passed=0
 for(const [name,run] of Object.entries(cases)){
  try{await run();passed++}catch(e){process.exitCode=1;console.error('FAILED',name,e.stack)}
 }
 console.log(passed+'/'+Object.keys(cases).length,'phone writer and Director checks passed')
})()
