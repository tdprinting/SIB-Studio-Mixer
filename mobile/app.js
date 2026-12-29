import {writingVisible,attachWriting,draftId,windowsProject,openWriting} from './write.js'
import {$,all,el,btn,label,select,tabs,icon,repaint,showWave,update,error,toast,sheet,close,pretty} from './ui.js'
import {preview,unpack,filename,projectDir,sources,resolveMedia,mono} from './audio.js'
import {library,save,loadAudio,offline,share} from './storage.js'
import {editor} from './editor.js'

const player=$('#player'),keys=['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']
let C,worker,cancelJob,session,clip,rec,recTimer,pads=[],padStart,history=[],pendingFiles=[],busy=false
let cacheReady
const auto={'':'Auto'},list=x=>Object.fromEntries(x.map(k=>[k,pretty(k)]))
const guard=fn=>async(...args)=>{try{return await fn(...args)}catch(e){error(e)}}
function show(tab){
 tabs(tab)
 writingVisible(tab==="write")
 refreshMini()
 if(tab==='session')update()
 if(tab==='library')library(load).catch(error)
 if(tab==='make')repaint()
}
all('[data-tab]').forEach(b=>b.onclick=()=>show(b.dataset.tab))
$('#open').onclick=$('#browse').onclick=()=>$('#files').click()
$('#offline').onclick=offline
function progress(text,amount){
 $('#message').textContent=text
 $('#percent').textContent=Math.round(amount*100)+'%'
 $('#status progress').value=amount*100
}
function refreshMini(){
 const hidden=!session||busy||(!$('#session').hidden&&$('.player').getBoundingClientRect().bottom>0)
 $('#mini').hidden=hidden
 document.body.classList.toggle('hasMini',!hidden)
}
addEventListener('scroll',refreshMini,{passive:true})
addEventListener('resize',refreshMini)
let wake
async function keepAwake(){
 if(!busy||document.hidden||!navigator.wakeLock||wake)return
 try{
  const lock=await navigator.wakeLock.request('screen')
  if(!busy||document.hidden||wake){await lock.release();return}
  wake=lock
  lock.onrelease=()=>{if(wake===lock)wake=null}
 }catch{} // Low Power Mode may deny the request. Rendering still works.
}
document.addEventListener('visibilitychange',keepAwake)
function work(state){
 busy=state
 for(const b of all('#voiceControl button,#voiceControl select,#save,#share'))b.disabled=state
 refreshMini();$('#status').hidden=!state;$('#generate').disabled=state
 if(state)keepAwake()
 else if(wake){wake.release().catch(()=>{});wake=null}
 if(state){$('#alert').hidden=true;player.pause();$('#inputAudio').pause();progress('Preparing the studio',.01);window.scrollTo(0,0)}
}
async function request(data){
 if(busy)throw Error('Wait for the current render or cancel it first.')
 work(true)
 try{
  if(!worker&&cacheReady){
   const cancelled=new Promise((_,reject)=>{cancelJob=()=>reject(Error('Render cancelled.'))})
   await Promise.race([cacheReady,cancelled,new Promise(resolve=>setTimeout(resolve,4000))])
  }
  return await new Promise((ok,no)=>{
   worker??=new Worker('worker.js')
   cancelJob=()=>{worker?.terminate();worker=null;no(Error('Render cancelled. Your previous take is still available.'))}
   worker.onerror=e=>{worker.terminate();worker=null;no(Error(e.message||'The audio engine stopped. Retry a shorter section.'))}
   worker.onmessage=({data:m})=>{
     if(m.message)progress(m.message,m.progress)
     if(m.error)no(Error(m.error))
     if(m.result)ok(m.result)
   }
   worker.postMessage(data,data.audio?[data.audio]:[])
  })
 }finally{work(false);cancelJob=null}
}
$('#cancel').onclick=()=>cancelJob?.()
const control=(parent,id,title,choices,initial)=>{
 const s=select(id,choices,initial);$(parent).append(label(title,s));return s
}
function input(parent,id,title,type,min,max,step,initial){
 const c=el('input');Object.assign(c,{id,type,min,max,step,value:initial})
 const l=label(title,c)
 if(type==='range'){
  const out=el('span');out.style.float='right';l.prepend(out)
  c.oninput=()=>out.textContent=+c.value<0?'Auto':c.value+'%';c.oninput()
 }else{c.placeholder='Auto';c.inputMode='numeric'}
 $(parent).append(l);return c
}
const val=id=>$('#'+id)?.value
function metadata(){
 const name=C.presets[+val('preset')]?.name||'Custom beat'
 $('#presetName').textContent=name.split(' Â· ').at(-1)
 $('#tag').textContent=val('preset')===''?'CUSTOM':'PRESET '+String(+val('preset')+1).padStart(2,'0')
 if(!val('preset'))$('#presetName').textContent='Custom beat'
 const bpm=val('bpm')?val('bpm')+' BPM':'Auto tempo'
 $('#meta').replaceChildren(el('span',C.styles[val('style')]||'Auto genre'),el('span',bpm+'  Â·  '+(val('mood')?pretty(val('mood')):'Auto mood')))
 $('#position').textContent=val('preset')===''?'Custom':(+val('preset')+1)+' / '+C.presets.length
 repaint()
}
function preset(i){
 $('#preset').value=i
 const p=i===''?{}:C.presets[+i]
 for(const [id,init] of Object.entries({idea:'',bpm:'',mood:'',style:'',length:'auto_song',humanize:26,glide:-1,drive:-1,swing:-1,energy:100,root:'',scale:'',seed:'',flow:'auto',density:'balanced',environment:'rain',progression:'auto',chord_rhythm:'auto',direction:'',palette:'session',fills:'auto',bass:'auto',voice:'',lead:'',kit:'',harmony:'',low:'',reply:''})){
  const control=$('#'+id)
  control.value=id==='bpm'&&p.bpm===0?'':p[id]??init
  if(control.type==='range')control.oninput()
 }
 metadata()
}
async function init(){
 if('serviceWorker' in navigator){
  cacheReady=navigator.serviceWorker.register('./sw.js').then(()=>navigator.serviceWorker.ready)
    .catch(()=>toast('Offline mode needs HTTPS.'))
 }
 C=await(await fetch('catalog.json')).json()
 $('#credits').textContent='SIB Studio Mixer '+C.version+' Â· Tevin Dahl and Erik Lewis. '+C.credit
 C.presets.forEach((p,i)=>$('#preset').add(new Option(p.name,String(i))))
 $('#preset').add(new Option('Custom beat',''))
 control('#primary','style','Genre',{...auto,...C.styles})
 input('#primary','bpm','Tempo Â· BPM','number',40,220,1,'')
 control('#primary','mood','Mood',{...auto,...list(C.moods)})
 control('#primary','length','Length',C.forms)
 for(const [id,title,choices] of [
  ['flow','Rap flow',C.flows],['density','Density',C.density],['root','Key',{...auto,...keys}],['scale','Scale',{...auto,...list(C.scales)}],
  ['fills','Drum fills',C.fills],['bass','Bass movement',C.bass],['direction','Direction',{...auto,...C.directions}],
  ['environment','Ambience',C.ambience],['progression','Progression',Object.fromEntries(Object.entries(C.progressions).map(([k,v])=>[k,v[0]]))],
  ['chord_rhythm','Chord rhythm',list(['auto','sustain','stabs','syncopated','pulse','broken','arp'])]])control('#advanced',id,title,choices)
 for(const [id,title,min,max,v] of [['energy','Energy',50,150,100],['humanize','Humanize',0,100,26],['glide','808 glide',-1,100,-1],['drive','808 punch',-1,100,-1],['swing','Swing',-1,50,-1]])input('#advanced',id,title,'range',min,max,1,v)
 input('#advanced','seed','Seed','number',0,999999999,1,'')
 const music={...auto,...C.sounds,...Object.fromEntries(C.synths.map(k=>['synth:'+k,pretty(k)]))}
 for(const [id,title,choices] of [['voice','Vocal style',{...auto,...C.vocals}],['kit','Drum kit',{...auto,...C.kits}],['lead','Melody',music],['harmony','Chords',music],['low','Bass',{...auto,'synth:808':'808','synth:sub':'Sub','live:upright':'Upright','live:bass':'Electric','live:softbass':'Soft bass'}],['reply','Counter melody',music],['palette','Palette',{session:'Recorded band',acoustic:'Acoustic',classic:'Classic'}]])control('#band',id,title,choices)
 $('#preset').onchange=()=>preset(val('preset'))
 const step=delta=>{
  const n=C.presets.length,i=val('preset')===''?(delta>0?-1:0):+val('preset')
  preset(String((i+delta+n)%n))
 }
 $('#prevPreset').onclick=()=>step(-1)
 $('#nextPreset').onclick=()=>step(1)
 let origin
 $('.hero').addEventListener('touchstart',e=>{
  origin=e.touches.length===1&&e.target.closest('.sleeve')?e.touches[0]:null
 },{passive:true})
 $('.hero').addEventListener('touchend',e=>{
  if(!origin)return
  const end=e.changedTouches[0],dx=end.clientX-origin.clientX,dy=end.clientY-origin.clientY
  if(Math.abs(dx)>45&&Math.abs(dx)>Math.abs(dy)*2)step(dx<0?1:-1)
  origin=null
 },{passive:true})
 $('#addAudio').onclick=()=>{
  $('#capture').open=true
  $('#capture').scrollIntoView({block:'start',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'})
  $('#capture summary').focus({preventScroll:true})
 }
 $('#dice').onclick=()=>preset(String((+val('preset')+1+Math.floor(Math.random()*(C.presets.length-1)))%C.presets.length))
 $('#blank').onclick=()=>{preset('');$('#idea').focus()}
 $('#compose').oninput=metadata
 preset('0')
 $('#generate').disabled=false
 for(const q of ['#environment option[value=auto]','#environment option[value=off]','#voice option[value=off]'])$(q)?.remove()
 $('#layers').append($('#voice').parentElement,$('#environment').parentElement)
 resetLayers()
 show('make')
}
init().catch(error)
function values(){
 const options={}
 for(const k of ['idea','flow','style','mood','length','scale','density','environment','progression','chord_rhythm','palette','direction'])if(val(k))options[k]=val(k)
 for(const k of ['root','bpm','seed'])if(val(k)!=='')options[k]=+val(k)
 for(const k of ['glide','humanize','drive','swing','energy'])if(+val(k)>=0)options[k==='drive'?'bass_drive':k]=+val(k)/100
 const sounds={}
 for(const [k,s] of Object.entries({kit:'drums',lead:'melody',harmony:'chords',low:'bass',reply:'counter'}))if(val(k))sounds[s]=val(k)
 if(Object.keys(sounds).length)options.sounds=sounds
 const edit={}
 for(const k of ['bass','fills'])if(val(k)&&val(k)!=='auto')edit[k]=val(k)
 options.beat_vocals=vocals.checked
 options.environment=atmosphere.checked?val('environment')||'rain':'off'
 if(vocals.checked&&val('voice'))edit.voice=val('voice')
 return {options,edit}
}
const vocals=$('#beatVocals'),atmosphere=$('#atmosphere')
function showLayers(){
 $('#layers').hidden=!vocals.checked&&!atmosphere.checked
 $('#voice').parentElement.hidden=!vocals.checked
 $('#environment').parentElement.hidden=!atmosphere.checked
}
function resetLayers(){
 vocals.checked=atmosphere.checked=false
 showLayers()
}
vocals.onchange=atmosphere.onchange=showLayers
const submit=guard(async()=>{
 if(rec?.state==='recording')return toast('Stop the recording first.')
 const audio=clip?await mono(clip):{}
 const data=await request({action:'compose',...values(),...audio,source:clip?val('source'):null,pads,takes:$('#takes').checked,part:'Hook'})
 resetLayers()
 attachWriting(takeTitle(data.takes[0].plan),data.takes[0].plan.bpm)
 history=[];playResult(data,0,'Hook')
})
$('#compose').onsubmit=e=>{e.preventDefault();submit()}
function takeTitle(p){return p.title||C.styles[p.style]||'SIB beat'}
function transport(blob,title,detail,tag,loop){
 const old=player.src
 player.pause()
 $('#nowTitle').textContent=title
 player.src=URL.createObjectURL(blob)
 if(old.startsWith('blob:'))URL.revokeObjectURL(old)
 $('#empty').hidden=true;$('#loaded').hidden=false
 $('#title').textContent=title;$('#subtitle').textContent=detail;$('#playTag').textContent=tag
 $('#project').replaceChildren()
 player.loop=loop;$('#loop').setAttribute('aria-pressed',loop)
 show('session');showWave(blob)
 player.play().catch(e=>{if(e.name==='NotAllowedError')toast('Tap Play to listen.')})
}
function playResult(data,index,part,group){
 const info=data.takes[0],p=info.plan,takes=group||data.takes
 takes[index]=info
 if(part!=='full'&&!info.passages.includes(part))part=info.passages[0]||'full'
 const audio=new Blob([data.bytes],{type:'audio/wav'})
 const title=takeTitle(p)
 session={name:title,audio,info,takes,index,part}
 const holder=$('#takeTabs');holder.replaceChildren()
 if(takes.length>1)takes.forEach((t,i)=>{
  const b=btn(t.plan.take||'Take '+(i+1),()=>rerender({},part,i))
  b.setAttribute('aria-pressed',index===i);holder.append(b)
 })
 transport(audio,title,[C.styles[p.style],p.bpm+' BPM',keys[p.root]+' '+p.scale].join(' Â· '),part==='full'?'FULL MIX':'4 BARS  /  '+part.toUpperCase(),part!=='full'||p.length.startsWith('loop')&&!p.custom_sections)
 editor(info,C,(ops,section=part)=>rerender(ops,section,index,true),section=>rerender({},section),part,history.length?undo:null)
}
const rerender=guard(async(ops,part,index=session.index,edited=false)=>{
 const prev=session,plan=prev.takes[index].plan
 const position=player.currentTime,paused=player.paused
 const switching=Object.hasOwn(ops,'beatVocals')||ops.scene
 const data=await request({action:'render',plan,part,edit:ops})
 if(edited){history.push({index,plan,part:prev.part});if(history.length>10)history.shift()}
 playResult(data,index,part,prev.takes)
 if(switching){
  if(paused)player.pause()
  if(position)player.currentTime=position
  toast(ops.scene?'Atmospheric FX Â· '+C.ambience[ops.scene]:ops.beatVocals?'Beat vocals on':'Beat vocals off')
 }
})
const undo=guard(async()=>{
 const entry=history.at(-1)
 const result=await request({action:'render',plan:entry.plan,part:entry.part})
 history.pop();playResult(result,entry.index,entry.part,session.takes)
})
player.onplay=player.onpause=()=>{
 document.body.classList.toggle('playing',!player.paused)
 for(const b of all('#play,#miniPlay')){
  icon(b,player.paused?'play':'pause')
  b.setAttribute('aria-label',player.paused?'Play':'Pause')
 }
}
$('#miniPlay').onclick=()=>$('#play').click()
$('#miniShare').onclick=()=>$('#share').click()
player.ontimeupdate=player.onloadedmetadata=update
player.onerror=()=>error(Error(session?.info?'This browser could not play the mix. You can still save it or share the WAV.':'This browser could not play this file. Try WAV or AAC.'))
$('#play').onclick=()=>player.paused?player.play().catch(error):player.pause()
$('#restart').onclick=()=>{player.currentTime=0;player.play().catch(error)}
$('#loop').onclick=()=>{player.loop=!player.loop;$('#loop').setAttribute('aria-pressed',player.loop)}
$('#seek').oninput=e=>{if(player.duration)player.currentTime=player.duration*+e.target.value/1000}

function raw(audio,name,description,project=null){
 if(project||description==='From Files')attachWriting(name,project?.bpm,undefined,project)
 session={audio,name,part:'full'}
 for(const k of ['#takeTabs','#locations','#edits','#songActions','#voiceControl'])$(k).replaceChildren()
 transport(audio,name,description,project?'PROJECT PREVIEW':'AUDIO',false)
 if(project){
  const target=$('#project')
  project.tracks.forEach(t=>target.append(el('p',t.name+' Â· '+t.clips.length+' clips'+(t.mute?' Â· Muted':t.solo?' Â· Solo':''))))

 }
}
async function openBeat(plan){
 const part=plan.length?.startsWith('loop')?'full':'Hook'
 const result=await request({action:'render',plan,part})
 attachWriting(takeTitle(plan),plan.bpm)
 history=[];playResult(result,0,part)
}
const openFiles=guard(async selected=>{
 if(!selected.length||busy)return
 $('#alert').hidden=true
 const files=await unpack(selected)
 const beats=files.filter(f=>/\.sibbeat\.json$/i.test(f.name)),doc=files.find(f=>/\.sibproj$/i.test(f.name))
 if(doc){
  const p=JSON.parse(await doc.text()),folder=projectDir(doc)
  if(!Array.isArray(p.tracks)||!p.files)throw Error('This is not a SIB desktop session.')
  const printed=resolveMedia(files,'SIB preview.wav',folder)
  if(printed)return raw(printed,p.name,'Desktop print Â· effects included',p)
  if(!sources(p).length&&p.lyrics?.text){openWriting(p);show('write');return}
  const missing=[...new Set(sources(p).map(({c})=>p.files[c.file_id]?.path).filter(s=>!s||!resolveMedia(files,s,folder)))]
  if(missing.length){
   pendingFiles=files
   sheet('Add project audio',el('p','The .sibproj stores edits separately from the recordings. Select the matching files from Audio, or open a ZIP containing the project and Audio folder.'),el('p',missing.slice(0,8).join(' Â· ')),
    ...(p.lyrics?.text?[btn('Open lyrics without audio',()=>{pendingFiles=[];close();openWriting(p);show('write')})]:[]),
    btn('Select matching audio',()=>{close();$('#files').click()},'main'),btn('Cancel',()=>{pendingFiles=[];close()}))
   return
  }
  work(true);$('#cancel').hidden=true
  try{raw(await preview(p,files,folder,progress),p.name,'Clip preview Â· levels, fades and pan Â· desktop effects bypassed',p)}
  finally{work(false);$('#cancel').hidden=false}
 }else if(beats.length>1){
   sheet('Choose a beat',...beats.map(f=>btn(f.name,()=>{close();openFiles([f])})))
 }else if(beats.length||files.find(f=>/\.json$/i.test(f.name))){
   const f=beats[0]||files.find(f=>/\.json$/i.test(f.name))
   if(f.size>25e6)throw Error('This plan is too large for mobile. Use a WAV preview.')
   await openBeat(JSON.parse(await f.text()))
 }else if(files.length){
   const f=files[0]
   raw(f,f.name,'From Files')
 }else throw Error('No SIB project, beat plan or audio found.')
})
$('#files').onchange=e=>{
 const list=[...e.target.files]
 e.target.value=''
 if(!list.length)return
 const files=list.some(f=>/\.(zip|sibproj|json)$/i.test(f.name))?list:[...pendingFiles,...list]
 pendingFiles=[];openFiles(files)
}
$('#save').onclick=()=>{
 const field=el('input');field.value=session.name;field.maxLength=90
 sheet('Save to library',label('Title',field),el('p','Keeps the current audio and the editable beat when available. Export to Files for a separate copy.'),
 btn('Save on this device',guard(async()=>{
   close()
   const s=session,name=filename(field.value)
   const plan=s.info?{...s.info.plan,title:name}:null
   const {plan:original,...editor}=s.info||{}
   await save({name,plan,draftId:draftId(),part:s.part,audio:s.audio,editor:original?editor:null})
   s.name=name;if(plan)s.info.plan=plan
   if(session===s)$('#nowTitle').textContent=$('#title').textContent=name;toast('Saved to Library')
 }),'main'))
}
const load=guard(async item=>{
 if(busy)return toast('Finish or cancel the render first.')
 const file=await loadAudio(item.id)
 attachWriting(item.name,item.plan?.bpm,item.draftId||item.id)
 if(!file){if(item.plan)return openBeat(item.plan);throw Error('Audio unavailable. Reopen the original file.')}
 $('#alert').hidden=true
 if(item.plan){
  // Playback must work offline, even if the engine hasn't been downloaded.
  history=[]
  if(file.editor)return playResult({takes:[{...file.editor,plan:item.plan}],bytes:file.data},0,item.part)
  // Legacy entries have no cached editor data. Play immediately and load the editor on demand.
  raw(new Blob([file.data],{type:item.type}),item.name,'On this device')
  session.info={plan:item.plan};session.part=item.part;session.takes=[session.info];session.index=0
  if(item.part!=='full')$('#playTag').textContent='4 BARS'
  $('#songActions').append(btn('Open editor',guard(async()=>{
    const result=await request({action:'inspect',plan:item.plan})
    playResult({...result,bytes:file.data},0,item.part)
  }),'main'))
 }else raw(new Blob([file.data],{type:item.type}),item.name,'On this device')
})
function send(file){close();return share(file)}
$('#share').onclick=()=>{
 const s=session,base=filename(s.name),p=s.info?.plan
 const ext=s.audio.type==='audio/wav'||s.audio.type==='audio/x-wav'?'.wav':(/\.[a-z0-9]{2,5}$/i.exec(s.audio.name||s.name)?.[0]||'.wav')
 const buttons=[btn(s.part==='full'?'Share audio or save to Files':'Share four-bar preview',()=>send(new File([s.audio],base.replace(/\.(m4a|mp3|wav|aac|flac)$/i,'')+(s.part==='full'?'':' - Preview')+ext,{type:s.audio.type||'audio/wav'})))]
 if(p){
  if(s.part!=='full')buttons.unshift(btn('Render full mix to share',async()=>{
    close()
    await rerender({},'full')
    if(session!==s&&session.part==='full'&&session.takes===s.takes)$('#share').click()
  },'main'))
  buttons.push(btn('Editable SIB beat',()=>send(new File([JSON.stringify(p,null,1)],base+'.sibbeat.json',{type:'application/json'}))))
  for(const [action,label,extension,mime] of [['midi','MIDI file','.mid','audio/midi'],['stems','Stems, mix, MIDI & project','.zip','application/zip']]){
    buttons.push(btn(label,guard(async()=>{
     close()
     const data=await request({action,plan:p,part:'full',sr:16000})
     const file=new File([data.bytes],base+extension,{type:mime})
     sheet(label,el('p',file.name+' Â· '+(file.size/1e6).toFixed(1)+' MB'),btn('Share or save to Files',()=>send(file),'main'))
    })))
  }
  if(p.vocal_hook)buttons.push(el('p',C.credit))
 }
 buttons.push(btn('Windows project with lyrics',()=>$('#toWindows').click()))
 sheet('Export',...buttons)
}
function attach(file){
 clip=file
 const a=$('#inputAudio')
 if(a.src)URL.revokeObjectURL(a.src)
 a.hidden=!file
 if(file){a.src=URL.createObjectURL(file);$('#captureInfo').textContent=file.name||'Recording'}
 else{a.pause();a.removeAttribute('src');$('#captureInfo').textContent=''}
}
$('#clip').onclick=()=>$('#clipFile').click()
$('#clipFile').onchange=e=>{if(e.target.files[0])attach(e.target.files[0]);e.target.value=''}
$('#record').onclick=guard(async()=>{
 if(rec?.state==='recording'){rec.stop();return}
 player.pause();$('#inputAudio').pause()
 const stream=await navigator.mediaDevices.getUserMedia({audio:true})
 const chunks=[]
 try{
  rec=new MediaRecorder(stream)
  rec.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)}
  rec.onstop=()=>{
   stream.getTracks().forEach(t=>t.stop());clearTimeout(recTimer)
   attach(new Blob(chunks,{type:rec.mimeType}))
   $('#record').classList.remove('recording');$('#record').textContent='Record';icon($('#record'),'mic')
  }
  rec.start();$('#record').classList.add('recording');$('#record').textContent='Stop recording'
  recTimer=setTimeout(()=>{if(rec.state==='recording')rec.stop()},60000)
 }catch(e){stream.getTracks().forEach(t=>t.stop());throw e}
})
let context
for(const b of all('[data-hit]'))b.onpointerdown=e=>{
 e.preventDefault()
 const now=performance.now(),type=b.dataset.hit
 if(!pads.length||now-padStart>16000){pads=[];padStart=now}
 pads.push([(now-padStart)/1000,type,100]);$('#padInfo').textContent=pads.length+' hits captured'
 context??=new AudioContext();context.resume()
 const osc=context.createOscillator(),g=context.createGain(),t=context.currentTime
 osc.type=type==='kick'?'sine':'triangle'
 osc.frequency.setValueAtTime({kick:145,snare:400,hat:7000}[type],t)
 osc.frequency.exponentialRampToValueAtTime(type==='kick'?42:180,t+.08)
 g.gain.setValueAtTime(.21,t);g.gain.exponentialRampToValueAtTime(.001,t+.12)
 osc.connect(g).connect(context.destination);osc.start();osc.stop(t+.13)
}
$('#resetCapture').onclick=()=>{pads=[];attach(null);$('#padInfo').textContent='Tap to start finger drumming'}

$('#toWindows').onclick=()=>{
 const s=session,doc=windowsProject()
 const options=[]
 if(doc.lyrics.text.trim()){
  options.push(btn('Lyrics project Â· .sibproj',()=>{
   send(new File([JSON.stringify(doc)],filename(doc.name)+' - Lyrics.sibproj',{type:'application/octet-stream'}))
  },'main'))
 }
 if(s?.info&&s.part==='full'){
  options.push(btn('Beat and lyrics Â· ZIP',guard(async()=>{
   const bytes=new Uint8Array(await s.audio.arrayBuffer())
   const view=new DataView(bytes.buffer)
   const rate=view.getUint32(24,true),channels=view.getUint16(22,true),block=view.getUint16(32,true)
   let offset=12
   while(offset+8<=bytes.length&&view.getUint32(offset)!==0x64617461){
    const n=view.getUint32(offset+4,true);offset+=8+n+n%2
   }
   if(offset+8>bytes.length||!block||!rate){close();throw Error('Could not package this WAV.')}
   const length=Math.floor(Math.min(view.getUint32(offset+4,true),bytes.length-offset-8)/block)
   const project=windowsProject(44100)
   project.name=filename(project.lyrics.title||s.name)
   project.files.beat={name:s.name,path:'Audio/Beat.wav',channels}
   project.tracks=[{name:s.name,kind:'beat',role:'Beat',clips:[{file_id:'beat',start:0,length:Math.round(length*project.sr/rate),name:s.name}]},
    {name:'Lead vocal',kind:'vocal',role:'Lead',clips:[]}]
   const zip=fflate.zipSync({'Song.sibproj':fflate.strToU8(JSON.stringify(project)),
    'Audio/Beat.wav':bytes,'Beat.sibbeat.json':fflate.strToU8(JSON.stringify(s.info.plan))},{level:0})
   const file=new File([zip],project.name+' - SIB.zip',{type:'application/zip'})
   sheet('Ready for Windows',el('p','Extract the ZIP on your PC, then open Song.sibproj. The mix, lyrics and an empty lead vocal track are ready together.'),
    btn('Share or save ZIP',()=>send(file),'main'))
  })))
 }else if(s?.info){
  options.push(btn('Render full mix for Windows',async()=>{
   close();await rerender({},'full')
   if(session!==s&&session.takes===s.takes)$('#toWindows').click()
  }))
 }
 if(!options.length){close();show('write');toast('Write a line first.');return}
 sheet('Send to Windows',el('p','Open the .sibproj in Windows, or use Lyrics â†’ Import lyrics from iPhone to update a song without changing its tracks.'),...options)
}
