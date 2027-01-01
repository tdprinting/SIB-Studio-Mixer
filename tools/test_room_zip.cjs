// Node 22+, in-memory ZIP. No persistent storage, audio devices or Web Audio.
// Run from the repository root after tools/build_mobile.py.
const fs=require('node:fs'),assert=require('node:assert/strict'),vm=require('node:vm')
const fflate=require(process.cwd()+'/build/phone/runtime/fflate.js')
const read=path=>fs.readFileSync(path,'utf8')
const app=read('mobile/app.js')
const writer=read('mobile/write.js').replace(/^import .+\r?\n/gm,'').replace(/^export /gm,'')
const audio=new Function('fflate',read('mobile/audio.js').replace(/^export /gm,'')+
 '\nreturn {unpack,projectDir,resolveMedia,filename,sources,preview}')(fflate)
function section(a,b){
 const i=app.indexOf(a),j=app.indexOf(b,i)
 assert.ok(i>=0&&j>i,a);return app.slice(i,j)
}
const handlers=section('function takeTitle(','let moveMap=')+
 section('function clearEditor(', "$('#files').onchange")+'\nthis.readFiles=openFiles'
const flow={flow:1,bpm:120,style:'trap',mood:'',form:[['Intro',4],['Hook',4]],
 swing:[0,0,0,0],bars:Array.from({length:8},()=>[0,0,0,0,0])}
const plan={title:'Demo take',bpm:120,root:0,scale:'minor',style:'trap',length:'auto_song',
 sounds:{bass:'Bass',melody:'Keys'},melody:[[0,1,60,80],[4,2,64,70]],mixer:{muted:[]}}
const data={name:'ZIP demo',time_sig:4,bpm:120,sr:48000,beat_offset_s:0,
 tracks:[{name:'Beat',kind:'beat',clips:[{file_id:'beat',start:0,length:16*48000,src_in:0}]}],
 files:{beat:{name:'Beat',path:'Audio/Beat.wav',channels:1}},beat_flow:{...flow,files:['beat']},
 lyrics:{title:'Demo sheet',text:'[Hook]\nFirst entry\nSecond entry',timings:{1:396000,2:432000},bars_per_line:1}}
function pcm24(){
 // Synthetic mono integer PCM at 24 kHz, 16 s. Two nonzero samples.
 const count=24000*16,b=Buffer.alloc(44+count*3)
 b.write('RIFF');b.writeUInt32LE(b.length-8,4);b.write('WAVEfmt ',8);b.writeUInt32LE(16,16)
 b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);b.writeUInt32LE(24000,24);b.writeUInt32LE(72000,28)
 b.writeUInt16LE(3,32);b.writeUInt16LE(24,34);b.write('data',36);b.writeUInt32LE(count*3,40)
 b.writeIntLE(4194304,44,3);b.writeIntLE(-4194304,44+3*198000,3)
 return b
}
const json=obj=>fflate.strToU8(JSON.stringify(obj))
const legacyZip=new File([fflate.zipSync({'Demo/Song.sibproj':json(data),'Demo/Beat.sibbeat.json':json(plan),
 'Demo/Audio/Beat.wav':new Uint8Array(pcm24())})],'Demo.zip')
const tick=()=>new Promise(resolve=>setImmediate(resolve))
const project={...data,name:'Project',beat_plan:plan}
const doc=(p=project)=>new File([json(p)],'Song.sibproj')
const sibling=(p=plan)=>new File([json(p)],'Beat.sibbeat.json')
const zip=(files={})=>new File([fflate.zipSync({'Demo/Song.sibproj':json(project),...files})],'Demo.zip')
function fixture(mockPreview=false){
 const ids=new Map(),saved=new Map(),notices=[],previews=[]
 let modal,dialogs=[],calls=0
 function el(tag,text){
  return {tag,textContent:text||'',children:[],dataset:{},options:[{value:'first'}],value:'',
   src:'',currentTime:0,hidden:true,paused:true,play(){this.paused=false;return Promise.resolve()},
   pause(){this.paused=true},click(){return this.onclick?.()},classList:{toggle(){}},setAttribute(){},setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b},
   showModal(){this.open=true},close(){this.open=false;dialogs.push(()=>this.onclose?.())},
   append(...items){this.children.push(...items)},replaceChildren(...items){this.children=items}}
 }
 function $(id){if(!ids.has(id))ids.set(id,el('div'));return ids.get(id)}
 const btn=(text,onclick)=>Object.assign(el('button',text),{onclick})
 const shared={window:{},$,el,btn,all:()=>[],toast:s=>notices.push(s),filename:audio.filename}
 const w={...shared,Blob,clock:String,crypto:{randomUUID:()=>String(++calls)},structuredClone,
  localStorage:{getItem:k=>saved.get(k),setItem:(k,v)=>saved.set(k,v)},confirm:()=>true,
  setTimeout(){},setInterval(){return 1},clearTimeout(){},clearInterval(){}}
 vm.runInNewContext(writer,w)
 const player=$('#player'),noop=()=>{},requests=[]
 const ctx={...shared,...audio,player,samplePlayer:el('audio'),C:{styles:{trap:'Trap'}},keys:['C'],
  busy:false,session:null,opening:0,pendingFiles:null,history:[],guard:f=>f,Blob,URL:{createObjectURL:()=>'blob:dummy',revokeObjectURL:noop},
  showDirector:noop,resetSinger:noop,learnTakes:noop,renderFinisherCard:noop,editor:()=>()=>false,error:e=>{throw e},
  leaveEditor:()=>true,showWave:noop,playAudio:e=>e.play(),show:noop,pauseInputs:noop,progress:noop,clearStudy:noop,
  work:state=>{ctx.busy=state;if(state)++ctx.opening},sheet:(title,...items)=>{modal={title,items}},close:()=>{modal=null},
  attachWriting:w.attachWriting,request:async req=>{
   requests.push(req);++ctx.opening
   if(req.plan.invalid)throw Error("Invalid score")
   return {part:req.part,bytes:[],takes:[{plan:req.plan,flow:structuredClone(flow),passages:['Intro','Hook'],passageBars:{Intro:0,Hook:4}}]}
  }}
 if(mockPreview)ctx.preview=async p=>{previews.push(p.name);return new Blob([])}
 vm.runInNewContext(handlers,ctx)
 const buttons=()=>modal.items.filter(x=>x.tag==='button').map(item=>item.textContent)
 async function choose(choice){
  const action=modal.items.find(item=>item.textContent===choice)
  assert.ok(action,choice+' missing from '+buttons().join(', '));await action.onclick()
 }
 async function load(choice){
  await ctx.readFiles([legacyZip]);assert.equal(modal.title,'Open session')
  const action=modal.items.find(item=>item.textContent===choice)
  assert.ok(action);await action.onclick()
  for(let i=0;i<50&&(!ctx.session||ctx.busy);i++)await tick()
  assert.ok(ctx.session)
 }
 const editable=()=>load('Open editable beat')
 const room=()=>w.lyricRoom(ctx.session.roomTake,120)
 return {w,ctx,player,$,editable,load,room,requests,notices,choose,previews,buttons,menu:()=>modal,open:ctx.readFiles,
  deliver:()=>{while(dialogs.length)dialogs.shift()()}}
}
const edit='Edit project beat',preview='Preview project'
const tests={
 async 'standalone without Audio asks first, then renders the project take and checks matching taps'(){
  const f=fixture(true);await f.open([doc()])
  assert.deepEqual(f.buttons(),[edit,preview]);assert.equal(f.requests.length,0);assert.equal(f.ctx.session,null)
  await f.choose(edit)
  assert.equal(f.requests.length,1);assert.equal(f.requests[0].action,'render')
  assert.deepEqual(JSON.parse(JSON.stringify(f.requests[0].plan)),plan)
  assert.equal(f.player.dataset.songOffset,'8')
  assert.equal(f.room().imported,true);assert.equal(f.room().data.rows[0][1],8.25)
  assert.equal(f.w.draftSnapshot().beat_plan,undefined)
 },
 async 'Preview and supplying missing audio do not return to the chooser'(){
  const f=fixture(true);await f.open([doc()]);await f.choose(preview)
  assert.equal(f.menu().title,'Add project audio');await f.choose('Select matching audio')
  await f.open([new File(['audio'],'Beat.wav')],f.ctx.pendingFiles)
  assert.equal(f.requests.length,0);assert.deepEqual(f.previews,['Project'])
  assert.equal(f.ctx.session.info,undefined);assert.throws(f.room,/timed passage/)
 },
 async 'nested keys may reorder in an identical sibling and preview still uses the desktop print'(){
  const twin={...Object.fromEntries(Object.entries(plan).reverse()),sounds:{melody:'Keys',bass:'Bass'}}
  const f=fixture(true);await f.open([zip({'Demo/Beat.sibbeat.json':json(twin),'Demo/SIB preview.wav':Uint8Array.of(1)})])
  assert.deepEqual(f.buttons(),[edit,preview]);await f.choose(preview)
  assert.equal(f.ctx.session.audio.name,'SIB preview.wav');assert.equal(f.requests.length,0)
 },
 async 'edited sibling survives deduplication including changes to note order or gains'(){
  const other={...plan,melody:[...plan.melody].reverse()},mix={...plan,mixer:{muted:['bass']}}
  const f=fixture(true);await f.open([zip({'Demo/Beat.sibbeat.json':json(plan),
   'Demo/Notes.sibbeat.json':json(other),'Demo/Mix.sibbeat.json':json(mix)})])
  assert.deepEqual(f.buttons(),[edit,'Notes.sibbeat.json','Mix.sibbeat.json',preview])
  await f.choose('Notes.sibbeat.json')
  assert.equal(f.requests[0].plan.melody[0][0],4);assert.equal(f.room().data.rows[0][1],8.25)
 },
 async 'a single distinct sibling is clearly named alongside the project beat'(){
  const f=fixture(true);await f.open([doc(),sibling({...plan,title:'Another version'})])
  assert.deepEqual(f.buttons(),[edit,'Beat.sibbeat.json',preview])
  await f.choose('Beat.sibbeat.json');assert.equal(f.ctx.session.name,'Another version')
 },
 async 'malformed embedded headers never start the renderer or hide Preview'(){
  for(const value of [false,[],{},42,'score',{bpm:120,length:4}]){
   const f=fixture(true);await f.open([doc({...project,beat_plan:value})])
   assert.deepEqual(f.buttons(),[preview]);await f.choose(preview)
   assert.equal(f.requests.length,0);assert.equal(f.menu().title,'Add project audio')
  }
 },
 async 'full validation failure keeps the last session and explicitly offers Preview'(){
  const f=fixture(true);await f.open([doc()]);await f.choose(edit);const old=f.ctx.session
  await f.open([doc({...project,beat_plan:{...plan,invalid:true}})]);await f.choose(edit)
  assert.equal(f.ctx.session,old);assert.equal(f.room().imported,true)
  assert.match(f.menu().items[0].textContent,/Invalid score/);await f.choose(preview)
  assert.equal(f.menu().title,'Add project audio')
 },
 async 'unreadable sibling does not block a valid embedded beat'(){
  const f=fixture(true);await f.open([doc(),new File(['bad JSON'],'Beat.sibbeat.json')])
  assert.ok(f.buttons().includes(preview));await f.choose(edit);assert.equal(f.ctx.session.name,plan.title)
 },
 async 'legacy sibling-only projects retain their familiar entry'(){
  const old=data
  const f=fixture(true);await f.open([doc(old),sibling()]);assert.deepEqual(f.buttons(),['Open editable beat',preview])
  await f.choose('Open editable beat');assert.equal(f.room().imported,true)
 },
 async 'shifted backing or mismatched chart never authorizes imported cues'(){
  for(const change of [p=>p.tracks[0].clips[0].start=1,p=>p.beat_flow.bars[0][0]=1]){
   const p=structuredClone(project);change(p);const f=fixture(true)
   await f.open([doc(p)]);await f.choose(edit);assert.throws(f.room,/Re-sync/)
  }
 },
 async 'a later file selection cancels an unfinished sibling comparison'(){
  let finish
  const f=fixture(true),slow={name:'Wait.sibbeat.json',size:100,text:()=>new Promise(resolve=>{finish=resolve})}
  const pending=f.open([doc(),slow]);await tick();assert.ok(finish)
  await f.open([doc({...project,beat_plan:{...plan,title:'Latest'}})])
  finish(JSON.stringify({...plan,title:'Stale'}));await pending
  assert.deepEqual(f.buttons(),[edit,preview]);await f.choose(edit)
  assert.equal(f.ctx.session.name,'Latest')
 },
 async 'Project preview resolves a nested 24-bit PCM backing and preserves timing'(){
  const f=fixture();await f.load('Preview project')
  assert.equal(f.requests.length,0)
  const view=new DataView(await f.ctx.session.audio.arrayBuffer())
  assert.equal(view.getUint32(24,true),24000);assert.equal(view.getUint16(22,true),2)
  assert.equal(view.getInt16(44,true),16050);assert.equal(view.getInt16(44+4*198000,true),-16050)
  assert.equal(f.player.dataset.songOffset,'0');assert.equal(f.w.draftSnapshot().times[1],8.25)
  assert.throws(f.room,/timed passage/)
 },
 async 'Editable sibling opens against its own chart, accepts pause and seek and counts the offset once'(){
  const f=fixture();await f.editable()
  assert.equal(f.requests[0].action,'render');assert.equal(f.requests[0].plan.title,plan.title)
  assert.equal(f.player.dataset.songOffset,'8');const review=f.room()
  assert.equal(review.imported,true);assert.equal(review.data.rows[0][1],8.25)
  f.$('#rehearse').onclick();f.$('#singPlay').onclick()
  assert.equal(f.player.paused,true);f.$('#cues').children[0].onclick()
  assert.equal(f.player.currentTime,.25);assert.equal(review.current(),true)
  f.player.currentTime=.5;f.$('#stamp').onclick();assert.equal(review.current(),false)
  assert.equal(f.room().data.rows[0][1],8.5)
 },
 async 'An open rehearsal cannot replace cue times after switching projects'(){
  const f=fixture();await f.editable()
  f.$('#rehearse').onclick()
  const changed=structuredClone(data);changed.lyrics.text='[Intro]\nReplacement\nNext line'
  changed.lyrics.timings={1:6000,2:24000}
  f.w.openWriting(changed)
  f.$('#stamp').onclick()
  assert.equal(f.w.draftSnapshot().times[1],.125)
  assert.equal(f.$('#stage').open,false)
 },
 async 'Reset timing discards old cue targets, even when clicking the same line'(){
  const f=fixture();await f.editable()
  f.$('#rehearse').onclick();const cue=f.$('#cues').children[1]
  cue.onclick();assert.equal(f.player.currentTime,1)
  f.$('#resetSync').onclick();cue.onclick();assert.equal(f.player.currentTime,0)
  assert.equal(Object.keys(f.w.draftSnapshot().times).length,0)
 },
 async 'Ordinary rehearsal close still pauses its track'(){
  const f=fixture();await f.editable()
  f.$('#rehearse').onclick();f.$('#exitStage').onclick();f.deliver()
  assert.equal(f.player.paused,true)
 },
 async 'An old dialog close cannot pause the newly rendered transport'(){
  const f=fixture();await f.editable()
  f.$('#rehearse').onclick();f.$('#exitStage').onclick()
  await f.editable();assert.equal(f.player.paused,false)
  f.deliver();assert.equal(f.player.paused,false)
 },
 async 'A mismatched sheet cannot gain verified taps just by exporting a new matching chart'(){
  const f=fixture();await f.editable()
  const shifted=structuredClone(data);shifted.tracks[0].clips[0].start=48000
  f.w.openWriting(shifted);assert.throws(f.room,/Re-sync/)
  const combined=f.w.windowsProject(44100,{plan,flow})
  combined.files=data.files;combined.tracks=structuredClone(data.tracks)
  combined.tracks[0].clips[0].length=16*44100
  assert.equal(combined.beat_flow.files[0],'beat');assert.equal(combined.lyrics.timings[1],363825)
  f.w.openWriting(combined)
  assert.throws(f.room,/Re-sync/)
  assert.equal(f.w.draftSnapshot().times[1],8.25)
  f.$('#rehearse').onclick();f.player.currentTime=.25;f.$('#stamp').onclick()
  assert.throws(f.room,/Re-sync/)
  f.player.currentTime=1;f.$('#stamp').onclick()
  assert.equal(f.room().imported,false)
  assert.equal(f.w.windowsProject(44100,{plan,flow}).lyrics.timings_need_sync,undefined)
 },
 async 'Replacing a 3/4 source clock with 4/4 does not certify old taps'(){
  const f=fixture();await f.editable()
  const other=structuredClone(data);other.time_sig=3;other.beat_offset_s=.375
  f.w.openWriting(other);assert.throws(f.room,/4\/4/)
  const paired=f.w.windowsProject(44100,{plan,flow})
  paired.files=data.files;paired.tracks=structuredClone(data.tracks)
  assert.equal(paired.time_sig,4);assert.equal(paired.beat_offset_s,0)
  f.w.openWriting(paired);assert.throws(f.room,/Re-sync/)
 },
 async 'A valid Windows chart and independent taps still round trip'(){
  const f=fixture();await f.editable()
  const combined=f.w.windowsProject(44100,{plan,flow})
  combined.files=data.files;combined.tracks=structuredClone(data.tracks)
  combined.tracks[0].clips[0].length=16*44100
  f.w.openWriting(combined);assert.equal(f.room().data.rows[0][1],8.25)
  assert.equal(combined.lyrics.timings_need_sync,undefined)
 },
 async 'Only portable scores travel in the project itself'(){
  const f=fixture();await f.editable()
  const score={...plan,sounds:{drums:'kit:sib'}}
  const exportPlan=extra=>f.w.windowsProject(44100,{plan:{...score,...extra},flow}).beat_plan
  assert.deepEqual(exportPlan({}),score)
  for(const data of [{instrument_clip:{audio:'private'}},{reference:{}},{embedded_kit:{}},
                     {kit_source:{}},{sounds:{drums:'kit:ref'}},{idea:'x'.repeat(524289)}])
   assert.equal(exportPlan(data),undefined)
 }
}
;(async()=>{
 let passed=0
 for(const [name,test] of Object.entries(tests)){
  try{await test();passed++;console.log('PASS',name)}catch(e){console.error('FAIL',name,e.stack);process.exitCode=1}
 }
 console.log(passed+'/'+Object.keys(tests).length,'room ZIP checks passed')
})()
