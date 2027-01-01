// Simulate editor interactions without a browser, downloads or user files.
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const read=f=>fs.readFileSync(path.resolve(__dirname,'../mobile',f),'utf8')
const fields={},requests=[]
function el(tag,text='',cls=''){
 return {tag,text,cls,value:'',children:[],style:{},classList:{add(){},remove(){}},prepend(...items){this.children.unshift(...items)},
  get lastChild(){return this.children.at(-1)},
  setAttribute(k,v){this[k]=String(v)},append(...items){this.children.push(...items)},
  replaceChildren(){this.children=[]},click(){return this.onclick()}}
}
const $=id=>fields[id]??=el('div')
const btn=(name,onclick,cls)=>Object.assign(el('button',name,cls),{onclick})
const select=(id,choices,value)=>fields['#'+id]=Object.assign(el('select'),{value:String(value)})
const label=(name,input)=>Object.assign(el('label',name),{children:[input]})
const mock={$,el,btn,label,select,document:{createTextNode:s=>s},icon(){},toast(){},pretty:String}
const notes=read('notes.js').replace(/^import .*$/gm,'').replace(/^export /gm,'')
mock.noteEditor=new Function(...Object.keys(mock),notes+'\nreturn noteEditor')(...Object.values(mock))
const src=read('editor.js').replace(/^import .*$/gm,'').replace(/^export /gm,'')
const editor=new Function(...Object.keys(mock),src+'\nreturn editor')(...Object.values(mock))
const player={currentTime:0,paused:true,loop:true,dataset:{}}
Object.defineProperty(player,'pause',{value(){this.paused=true}})
const pausedAt={currentTime:1.3,paused:true,loop:false,dataset:{songOffset:'16'}}
let playing,restarts=0,next,prompts=0,discard=false,stored,rendering,menu
const opened=[]
$('#restart').onclick=()=>restarts++
const C={styles:{},monitors:{stereo:'Stereo',mono:'Mono'},sounds:{},kits:{},bassSounds:{},melodic:{},
 ambience:{off:'Off',rain:'Rain'},vocals:{off:'Off',refrain:'Refrain'},fills:{},bass:{},qualities:{}}
const ui={...mock,val:id=>$('#'+id).value,editor,player,C,keys:[],guard:f=>f,takeTitle:p=>p.take,
 all:()=>[],refreshMini(){},keepAwake(){},window:{scrollTo(){},SIBWriter:{setBeatMap(){}}},clearStudy(){},samplePlayer:{dataset:{},pause(){}},pauseInputs(){},progress(){},
 values:()=>({options:{},edit:{}}),resetLayers(){},projectDir:()=>'',loadAudio:()=>stored,unpack:files=>Promise.all(files),
 resolveMedia:(files,path)=>files.find(f=>f.name===path),sources:p=>p.tracks.flatMap(t=>t.clips),
 attachWriting:name=>opened.push(name),openWriting:p=>opened.push(p.name),
 hasWriting:()=>true,canRecoverWriting:()=>true,close(){},sheet:(_, ...options)=>menu=options,
 confirm(message){assert.match(message,/unapplied/);prompts++;return discard},
 transport(blob,title,detail,tag,loop,resume){
  playing=blob
  Object.assign(player,{currentTime:resume?.position||0,paused:!!resume?.paused,loop})
 },
 async run(data){
  requests.push(structuredClone(data))
  if(rendering)await rendering
  return {takes:[next],part:'Hook',bytes:'updated'}
 }
}
const app=read('app.js')
const between=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)))
const session=new Function(...Object.keys(ui),'let session,busy=false,history=[],opening=0,wake,rec,micPending,pendingFiles\n'+
 between('function work(','async function request(')+
 'async function request(data){work(true);try{return await run(data)}finally{work(false)}}\n'+
 between('const submit=guard(',"$('#compose').onsubmit=")+
 between('function hasEditor(','player.onplay=')+
 between('function renderFinisherCard(',"$('#save').onclick=")+
 between('function projectLyrics(','function send(file)')+
 between('const audioSuffix=','function extension(')+
 '\nreturn {playResult,load,openFiles,submit,get current(){return session},get history(){return history}}')(...Object.values(ui))
const take=name=>({
 plan:{take:name,bpm:120,length:'auto_song',loop_bars:1,progression:[0],gains:{bass:1.23456,counter:.85},
  mixer:{muted:['counter','drums'],solo:['counter']},vocal_hook:{mode:'refrain',muted:['echo']},
  sounds:{drums:'kit',bass:'sub',melody:'keys',chords:'keys',counter:'live:voxair'}},
 passages:['Hook','Verse'],passageBars:{Hook:8,Verse:0},markers:[],parts:[],layers:{echo:'Echo'},notes:{melody:[]}
})
const takes=['A','B','C'].map(take)
const clips={stereo:['stA','stB','stC'],mono:['moA','moB','moC']}
const buses=()=>$('#edits').children[1].children.slice(1)
const apply=()=>buses().find(b=>b.text==='Apply mix').click()
const tick=()=>new Promise(resolve=>setImmediate(resolve))
const noteButton=text=>$('#edits').children.at(-1).children.flatMap(b=>[b,...b.children]).find(b=>b.text===text).click()
async function replacements(){
 session.playResult({takes,clips,shared:['Hook']},0,'Hook')
 const original=session.current,originalAudio=playing,requestCount=requests.length
 const lead=$('#change-melody'),change=value=>{lead.value=value;lead.onchange()}
 const {plan,...editor}=take('Library beat')
 const saved={data:new Uint8Array([1]),editor}
 const item={id:'item',name:plan.take,part:'Hook',plan}
 discard=false
 prompts=0
 // A delayed database read must check the edits entered after opening Library.
 const db=Promise.withResolvers()
 stored=db.promise
 const load=session.load(item)
 change('guitar')
 db.resolve(saved);await load
 assert.equal(prompts,1)
 assert.equal(session.current,original)
 assert.equal(lead.value,'guitar')
 // File pickers, archive unpacking and plan/project reads can all take time.
 for(const name of ['Clip.wav','Beat.sibbeat.json','Lyrics.sibproj']){
  change('keys')
  const read=Promise.withResolvers(),file={name,text:()=>read.promise}
  const task=session.openFiles([name==='Clip.wav'?read.promise:file])
  await tick()
  const count=prompts
  change('guitar')
  read.resolve(name==='Clip.wav'?file:JSON.stringify({name,tracks:[],files:{},lyrics:{text:'New song'}}))
  await task
  assert.equal(prompts,count+1)
  assert.equal(session.current,original)
 }
 await session.submit()
 assert.equal(prompts,5)
 stored=null
 await session.load({id:'missing'})
 menu.find(b=>b.text==='Open lyrics without audio').click()
 menu.find(b=>b.text==='Recover saved lyrics as new draft').click()
 assert.equal(prompts,7)
 assert.equal(lead.value,'guitar')
 assert.equal(session.current,original)
 assert.equal(playing,originalAudio)
 assert.deepEqual(opened,[])
 assert.equal(requests.length,requestCount)
 console.log('PASS late edits survive cancelled Library, audio, beat, lyrics, recovery and new song replacements')

 change('keys')
 const delayed=Promise.withResolvers()
 stored=delayed.promise
 const stale=session.load(item)
 $('#takeTabs').children[1].click()
 delayed.resolve(saved);await stale
 assert.equal(session.current.info.plan.take,'B')
 await session.load(item)
 assert.equal(session.current.info.plan.take,item.name)
 assert.deepEqual(opened,[item.name])
 assert.equal(prompts,7)
 noteButton('Add note')
 discard=true
 next=take('New song')
 const engine=Promise.withResolvers()
 rendering=engine.promise
 const composing=session.submit()
 assert.equal($('#edits').inert,true)
 assert.equal(session.current.info.plan.take,item.name)
 engine.resolve();await composing
 assert.equal(prompts,8)
 assert.equal($('#edits').inert,false)
 assert.equal(session.current.info.plan.take,'New song')
 await session.openFiles([{name:'Audio.wav'}])
 assert.equal(session.current.name,'Audio.wav')
 assert.equal(prompts,8)
 console.log('PASS reverted controls, stale reads, single confirmation, render lock and clean imports')
}
;(async()=>{
 session.playResult({takes,clips,shared:['Hook']},0,'Hook')
 const voice=$('#voiceControl').children[0]
 assert.equal(voice['aria-checked'],'true') // solo takes priority over mute
 const bass=buses()[2].children[1]
 bass.value='130';bass.oninput()
 const s=session.current
 Object.assign(player,{currentTime:1.3,paused:true,loop:false})
 $('#monitor').children[1].click()
 assert.equal(await playing.text(),'moA')
 assert.equal(await s.audio.text(),'stA')
 assert.equal($('#monitor').children[1]['aria-pressed'],'true')
 $('#monitor').children[1].click();$('#takeTabs').children[0].click();$('#locations').children[0].click()
 assert.equal(restarts,1)
 assert.equal(session.current,s)
 assert.equal(buses()[2].children[1],bass)
 assert.equal(bass.value,'130')
 assert.deepEqual(player,pausedAt)
 assert.equal(prompts,0)
 $('#takeTabs').children[1].click()
 assert.equal(prompts,1)
 assert.equal(session.current,s)
 assert.equal($('#takeTabs').children[0]['aria-pressed'],'true')
 assert.equal(bass.value,'130')
 bass.value='123';bass.oninput();apply()
 assert.equal(requests.length,0)
 assert.equal(s.info.plan.gains.bass,1.23456)
 const lead=$('#change-melody')
 lead.value='guitar';lead.onchange()
 await $('#locations').children[1].click()
 assert.equal(prompts,2)
 assert.equal(lead.value,'guitar')
 assert.equal($('#locations').children[0]['aria-pressed'],'true')
 $('#sessionScene').value='rain';$('#sessionScene').onchange()
 assert.equal(prompts,3)
 assert.equal($('#sessionScene').value,'off')
 assert.equal($('#change-melody').value,'guitar')
 assert.equal(requests.length,0)
 lead.value='keys';lead.onchange()
 assert.equal(s.hasPending(),false)
 noteButton('Add note')
 assert.equal(s.hasPending(),true)
 $('#takeTabs').children[1].click()
 assert.equal(prompts,4)
 noteButton('Remove note')
 assert.equal(s.hasPending(),false)
 console.log('PASS cancelled switches keep active take, scene and changed selections until applied or reverted')
 $('#takeTabs').children[1].click()
 assert.equal(prompts,4)
 assert.equal(await playing.text(),'moB')
 assert.equal(await session.current.audio.text(),'stB')
 assert.equal(session.current.info.plan.take,'B')
 assert.equal(player.loop,false)
 console.log('PASS monitor-only changes preserve pending controls and stereo exports across takes')

 next=take('B')
 next.plan.ambience={scene:'rain'}
 const scene=$('#sessionScene')
 scene.value='rain';scene.onchange()
 assert.equal(scene.value,'off')
 await tick()
 assert.deepEqual(requests[0].edit,{scene:'rain'})
 assert.equal(requests[0].plan.take,'B')
 assert.deepEqual(player,pausedAt)
 assert.equal(await session.current.audio.text(),'updated')
 assert.equal(session.current.info.plan.ambience.scene,'rain')
 assert.equal(session.current.takes[1],next)
 assert.equal(session.current.takes[0],s.info)
 next=take('B')
 const mute=buses()[0].children[3],solo=buses()[8].children[4]
 const echo=buses().find(b=>b.children.includes('Echo')).children[0]
 mute.click();solo.click();echo.checked=true;echo.onchange()
 apply();await tick()
 assert.deepEqual(requests[1].edit,{muted:['counter'],solos:[],layers:{echo:true}})
 assert.equal(requests[1].plan.ambience.scene,'rain')
 $('#voiceControl').children[0].click();await tick()
 assert.deepEqual(requests[2].edit,{beatVocals:false})
 assert.equal(session.history.length,3)
 assert.equal(prompts,4)
 // Only persisted take information travels through the library.
 const cached=structuredClone(session.current.info)
 session.playResult({takes:[cached],bytes:'saved'},0,'Hook')
 assert.equal(session.current.hasPending(),false)
 noteButton('Add note')
 discard=true
 await $('#locations').children[1].click()
 assert.equal(prompts,5)
 assert.equal(requests[3].part,'Verse')
 assert.equal(session.current.hasPending(),false)
 console.log('PASS selected take edits, atmosphere playback, solo precedence, mute and independent vocal layers')
 await replacements()
})().catch(e=>{console.error(e);process.exitCode=1})
