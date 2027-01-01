// Node only. Use the studio's local ZIP codec and tiny synthetic files.
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const fflate=require('../build/phone/runtime/fflate.js')
const read=name=>fs.readFileSync(path.resolve(__dirname,'../mobile',name),'utf8')
const audio=new Function('fflate',read('audio.js').replace(/^export /gm,'')+
 '\nreturn {unpack,projectDir,resolveMedia,sources,filename}')(fflate)
const elements={},events={},urls=new Map(),jobs=[],writing=[],alerts=[]
let menu,shared,stored,serial=0
const el=(tag,text,cls)=>({text,cls,value:'',children:[],style:{},classList:{add(){},remove(){}},
 prepend(...items){this.children.unshift(...items)},setAttribute(k,v){this[k]=String(v)},click(){return this.onclick()},
 append(...items){this.children.push(...items)},replaceChildren(){this.children=[]}})
const $=s=>elements[s]??=el('div')
const btn=(text,onclick,cls)=>Object.assign(el('button',text,cls),{onclick})
const addEventListener=(name,fn)=>events[name]=fn
const document={hidden:false,addEventListener,body:{classList:{toggle(){}}}}
class Media{
 constructor(){this.src='';this.paused=true;this.starts=0;this.dataset={}}
 set src(value){this.url=value;this.currentTime=0;this.error=null;this.readyState=1}
 get src(){return this.url}
 getAttribute(name){return this[name]||null}
 play(){
  if(this.error)return Promise.reject(Error('Source interrupted'))
  this.starts++;this.paused=false;this.onplay?.();return Promise.resolve()
 }
 pause(){if(!this.paused){this.paused=true;this.onpause?.()}}
}
const player=new Media(),samplePlayer=new Media(),inputs=[new Media(),new Media()]
const info=plan=>({plan,passages:['Hook'],passageBars:{Hook:4},markers:[],parts:[]})
const mocks={clearStudy(){},window:{SIBWriter:{setBeatMap(){}}},
 select:(id,values,value)=>Object.assign(el('select'),{id,value}),
 ...audio,$,el,btn,player,samplePlayer,document,addEventListener,keys:[],
 all:s=>s==='#capture audio'?inputs:[$('#play'),$('#miniPlay')],
 URL:{createObjectURL(blob){const key='blob:'+ ++serial;urls.set(key,blob);return key},revokeObjectURL:key=>urls.delete(key)},
 sheet:(title,...items)=>menu={title,items},close(){menu=null},label:(_,field)=>field,guard:f=>f,
 C:{styles:{},monitors:{stereo:'Stereo',mono:'Mono'}},editor:()=>()=>false,
 icon(){},showWave(){},update(){},refreshMini(){},show(){},error:e=>alerts.push(e.message),toast:m=>alerts.push(m),
 attachWriting:(name,bpm,id,project)=>writing.push(project?.name),draftSnapshot:()=>({id:'local'}),rememberWriting(){},
 save:async item=>{stored={...item,audioName:item.audio.name,type:item.audio.type,data:await item.audio.arrayBuffer()}},
 loadAudio:async()=>stored,share:file=>{shared=file},
 request:async job=>{
  jobs.push(job)
  if(job.action==='inspect')return {takes:[{...info(job.plan),flow:{flow:1},suggestions:{suggestions:[]}}]}
  if(job.action==='finisher_ab')return {part:job.part,bytes:'basic',finisher:{active:false,lufs:-18}}
  return {takes:[info(job.plan)],bytes:'print',part:'Hook'}
 }
}
const app=read('app.js'),between=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)))
const api=new Function(...Object.keys(mocks),'let session,history=[],busy=false,opening=0,pendingFiles\n'+
 between('async function playAudio(','function show(tab)')+
 between('function takeTitle(','function audioSource(')+
 between('samplePlayer.onplay=',"$('#source').onchange=")+
 '\nreturn {openFiles,playResult,playAudio,load,get current(){return session}}')(...Object.values(mocks))
const zip=(name,files)=>new File([fflate.zipSync(files)],name,{type:'application/zip'})
const json=doc=>fflate.strToU8(JSON.stringify(doc))
async function choose(name){
 const item=menu.items.find(b=>b.text===name)
 assert.ok(item,name+' missing in '+menu.title)
 await item.click();await new Promise(resolve=>setImmediate(resolve))
}
const trackA=Uint8Array.of(73,68,51,1),trackB=Uint8Array.of(73,68,51,2)
const plan=title=>({title,bpm:120,length:'auto_song'})
const pack=zip('Listen.zip',{
 'Tracks/01 Air.mp3':trackA,'Tracks/02 Moon.MP3':trackB,'Credits.txt':fflate.strToU8('Credits'),
 'Editable beats/01 Air.sibbeat.json':json(plan('Air')),'Editable beats/02 Moon.sibbeat.json':json(plan('Moon'))
})
const doc={name:'Band',tracks:[{name:'Lead',clips:[]}],files:{},lyrics:{text:'Project lyrics'}}
const project=zip('Band.zip',{'Band.sibproj':json(doc),'SIB preview.wav':Uint8Array.of(1,2,3),'Audio/Lead.wav':Uint8Array.of(4)})
;(async()=>{
 await inputs[0].play()
 await api.openFiles([pack]);await choose('Listen to audio files');await choose('Tracks/02 Moon.MP3')
 assert.equal(inputs[0].paused,true)
 assert.equal(api.current.name,'02 Moon.MP3')
 assert.equal(jobs.length,0)
 $('#save').click();await choose('Save on device')
 await api.openFiles([project,pack]);await choose('1 · Band.zip/Band.sibproj')
 assert.equal(api.current.name,'Band')
 assert.equal(writing.at(-1),'Band')
 await api.load(stored)
 $('#share').click();await choose('Audio file')
 assert.equal(shared.type,'audio/mpeg')
 assert.equal(shared.name,'02 Moon.mp3')
 assert.deepEqual(new Uint8Array(await shared.arrayBuffer()),trackB)
 await api.openFiles([project,pack]);await choose('Listen to audio files')
 assert.deepEqual(menu.items.map(b=>b.text),['2 · Listen.zip/Tracks/01 Air.mp3','2 · Listen.zip/Tracks/02 Moon.MP3'])
 await choose('2 · Listen.zip/Tracks/01 Air.mp3')
 assert.equal(writing.at(-1),undefined)
 assert.equal(jobs.length,0)
 const single=zip('One.zip',{'Band.mp3':trackA,'Band.sibbeat.json':json(plan('Unrelated'))})
 await api.openFiles([single,new File([json(doc)],'Band.sibproj')])
 await choose('Band.sibbeat.json')
 assert.equal(jobs[0].plan.title,'Unrelated')
 assert.equal(writing.at(-1),undefined)
 assert.deepEqual(alerts.splice(0),['Saved to Library'])
 console.log('PASS compact ZIP, mixed project selection, isolated lyrics, MP3 library and share bytes')

 await inputs[1].play()
 assert.ok(player.paused)
 await samplePlayer.play()
 assert.ok(inputs[1].paused)
 await $('#play').click()
 assert.ok(samplePlayer.paused)
 assert.equal(player.paused,false)
 const starts=player.starts
 player.paused=true // Suspended while hidden, without a pause event.
 events.pageshow()
 assert.equal($('#miniPlay')['aria-label'],'Play')
 assert.equal(player.starts,starts)
 const stale={src:'old',play:async()=>{throw new DOMException('Old song','NotAllowedError')}}
 const pending=api.playAudio(stale);stale.src='new';await pending
 assert.deepEqual(alerts,[])
 console.log('PASS exclusive playback, stale playback failure and silent foreground return')

 api.playResult({takes:[info(plan('Retry'))],clips:{stereo:['stereo'],mono:['mono']}},0,'Hook')
 $('#monitor').children[1].click()
 const current=api.current,old=player.src
 player.currentTime=4.75;player.ontimeupdate()
 player.currentTime=0;player.error={code:2};player.onerror();player.ontimeupdate()
 assert.equal($('#play')['aria-label'],'Play')
 await $('#miniPlay').click()
 assert.ok(!urls.has(old))
 assert.equal(urls.size,1)
 assert.equal(await urls.get(player.src).text(),'mono')
 assert.equal(player.currentTime,4.75)
 assert.equal(player.loop,true)
 assert.equal(api.current,current)
 $('#share').click();await choose('Four-bar preview')
 assert.equal(await shared.text(),'stereo')
 player.error={code:1};player.onerror()
 await $('#restart').click()
 assert.equal(player.currentTime,0)
 assert.equal(player.paused,false)
 console.log('PASS interrupted media retry, last position, monitor, restart and stereo sharing')

 const measured={active:true,autoMix:true,unmask:true,lufs:-18,truePeakDb:-7.3,stemMoves:['Bass -1.1 dB']}
 const switches=()=>$('#finisherHost').children[0].children[1].children.find(e=>e.cls==='row equal').children
 const cache=info(plan('First title'))
 api.playResult({takes:[cache],clips:{stereo:['take'],mono:['mono']},takeMeters:[measured]},0,'Hook')
 const [compare]=switches()
 assert.equal(compare.disabled,false)
 player.currentTime=3.75
 await compare.click()
 assert.equal(jobs.at(-1).matchLufs,-18)
 assert.equal(await api.current.playback.text(),'basic')
 assert.equal(player.currentTime,3.75)
 $('#save').click()
 menu.items[0].value='Named take'
 await choose('Save on device')
 assert.equal(stored.name,'Named take')
 assert.equal(await stored.audio.text(),'take')
 assert.equal(stored.editor.previewLufs,-18)
 assert.deepEqual(stored.editor.cachedMeter.stemMoves,['Bass -1.1 dB'])
 await compare.click()
 assert.equal($('#title').textContent,'Named take')
 assert.equal(await api.current.playback.text(),'take')
 await api.load(stored)
 assert.equal(api.current.meter.lufs,-18)
 assert.equal(api.current.previewLufs,-18)
 assert.equal(switches()[0].disabled,false)
 await switches()[0].click()
 $('#share').click();await choose('Four-bar preview')
 assert.equal(await shared.text(),'take')
 const loadDirector=()=>$('#songActions').children.find(e=>e.text==='Load Beat Director')
 assert.ok(loadDirector(),'An older cached passage must be able to load its missing score')
 const order=jobs.length
 player.currentTime=2.25
 await loadDirector().click()
 assert.deepEqual(jobs.slice(order).map(x=>x.action),['inspect'])
 assert.equal(api.current.info.flow.flow,1)
 assert.equal(api.current.meter.lufs,-18)
 assert.equal(api.current.previewLufs,-18)
 assert.equal(player.currentTime,2.25)
 assert.equal(player.dataset.songOffset,String(4*240/stored.plan.bpm))
 assert.equal(await urls.get(player.src).text(),'take')
 $('#songActions').replaceChildren()
 await api.load({...stored,part:'full'})
 assert.ok(loadDirector())
 await loadDirector().click()
 assert.equal(player.dataset.songOffset,'0')
 assert.equal(await urls.get(player.src).text(),'take')
 $('#songActions').replaceChildren()
 Object.assign(stored.editor,{flow:{flow:1},suggestions:{suggestions:[]}})
 await api.load(stored)
 assert.ok(!loadDirector())
 console.log('PASS 1.35 Library upgrade keeps saved audio, playback position, timing and levels')
 const legacy={...stored,part:'Removed section'}
 await api.load(legacy)
 assert.equal(player.dataset.songOffset,'unknown')
 assert.equal(switches()[0].disabled,true,'A missing section must never be compared against a different passage')
 console.log('PASS matched levels, saved meter, title, original stereo and unavailable passage guard')
})().catch(e=>{console.error(e);process.exitCode=1})
