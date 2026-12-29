import {writingVisible,attachWriting,draftId,windowsProject,openWriting} from './write.js'
import {$,all,el,btn,label,select,tabs,icon,repaint,showWave,update,error,toast,sheet,close,pretty} from './ui.js'
import {preview,unpack,filename,projectDir,sources,resolveMedia,mono} from './audio.js'
import {library,save,loadAudio,offline,share} from './storage.js'
import {editor} from './editor.js'

const player=$('#player'),keys=['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']
let C,worker,cancelJob,session,clip,rec,recTimer,pads=[],padStart,history=[],pendingFiles=[],busy=false,micPending=false
let drumClip,phraseRevision=0
let cacheReady,memory,auditionUrl
const samplePlayer=new Audio()
const memoryKey='sib-beat-memory-v1'
try{memory=JSON.parse(localStorage.getItem(memoryKey))}catch{}
function updateMemory(next){
 memory=next
 try{if(memory)localStorage.setItem(memoryKey,JSON.stringify(memory));else localStorage.removeItem(memoryKey)}
 catch{toast('Beat Maker memory is available for this session only.')}
 memoryStatus()
}
function memoryStatus(){
 const count=Object.values(memory?.recent_songs||{}).reduce((n,items)=>n+items.length,0)
 $('#memoryState').textContent=`${memory?.ratings||0} ratings · ${count} recent takes on this device`
}
$('#forget').onclick=()=>sheet('Reset Beat Maker memory?',el('p','Your saved beats and lyrics will stay on this device.'),
 btn('Reset memory',()=>{close();updateMemory(null)},'main'),btn('Cancel',close))
memoryStatus()
const auto={'':'Auto'},list=x=>Object.fromEntries(x.map(k=>[k,pretty(k)]))
const guard=fn=>async(...args)=>{try{return await fn(...args)}catch(e){error(e)}}
// Starting a render, switching takes or tapping Pause can cancel play()
// while the browser is still decoding the previous WAV.
async function playAudio(audio){
 const source=audio.src
 try{await audio.play()}
 catch(e){
  if(e.name==='AbortError'&&(audio.paused||audio.src!==source))return
  if(e.name==='NotAllowedError'){toast('Tap Play to listen.');return}
  if(audio.id==='phraseAudio'&&(audio.error?.code===4||e.name==='NotSupportedError')){
   toast('The phrase is ready. This browser cannot play the preview.')
   return
  }
  // The main transport's media error handler also explains the export options.
  if(audio!==player||!audio.error)throw e
 }
}
function show(tab){
 tabs(tab)
 writingVisible(tab==="write")
 refreshMini()
 if(tab==='session')update()
 if(tab==='library')library(load).catch(error)
 if(tab==='make')repaint()
}
all('[data-tab]').forEach(b=>b.onclick=()=>show(b.dataset.tab))
$('#about').onclick=()=>show('settings')
$('#downloads').onclick=()=>{
 show('settings');$('#offlinePanel').open=true
 $('#offlinePanel').scrollIntoView({block:'center'})
}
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
function work(state,quiet=false){
 busy=state
 for(const b of all('#voiceControl button,#voiceControl select,#save,#share,#previewPhrase'))b.disabled=state
 refreshMini();$('#status').hidden=!state;$('#generate').disabled=state
 if(state)keepAwake()
 else if(wake){wake.release().catch(()=>{});wake=null}
  if(state){
   $('#alert').hidden=true;samplePlayer.pause();pauseInputs()
   if(!quiet){player.pause();window.scrollTo(0,0)}
   progress('Preparing the studio',.01)
  }
}
async function request(data){
 if(busy)throw Error('Wait for the current render or cancel it first.')
 work(true,['rate','listen','audition','guide'].includes(data.action))
 if(data.action==='compose'||data.action==='rate'||data.edit?.reroll)data.memory=memory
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
     if(m.error){
      // A failed first download can leave an incomplete WebAssembly
      // runtime. Drop it, but keep the current session and previous audio.
      if(m.restart){worker.terminate();worker=null}
      no(Error(m.error))
      return
     }
     if(m.result){
      if(m.result.memory)updateMemory(m.result.memory)
      ok(m.result)
     }
   }
   worker.postMessage(data,[data.audio,data.drumAudio].filter(Boolean))
  })
 }finally{work(false);cancelJob=null}
}
$('#cancel').onclick=()=>cancelJob?.()
const audition=guard(async data=>{
 if(busy)return
 player.pause()
 const {bytes}=await request(data)
 if(auditionUrl)URL.revokeObjectURL(auditionUrl)
 samplePlayer.src=auditionUrl=URL.createObjectURL(new Blob([bytes],{type:'audio/wav'}))
 await playAudio(samplePlayer)
})
const control=(parent,id,title,choices,initial,groups)=>{
 const s=select(id,choices,initial,groups);$(parent).append(label(title,s));return s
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
 $('#presetName').textContent=name.split(' · ').at(-1)
 $('#tag').textContent=val('preset')===''?'CUSTOM':'PRESET  '+String(+val('preset')+1).padStart(2,'0')+' / '+C.presets.length
 if(!val('preset'))$('#presetName').textContent='Custom beat'
 const theme=C.songbook.find(s=>s.id===val('themeId'))
 if(theme){
  $('#tag').textContent='SONGBOOK · '+C.themeModes[val('themeMode')].toUpperCase()
  $('#presetName').textContent=theme.title.split(',')[0]
 }
 const tempo=val('bpm')||theme?.bpm
 const bpm=tempo?tempo+' BPM':'Auto tempo'
 $('#meta').replaceChildren(el('span',C.styles[val('style')||theme?.style]||'Auto genre'),el('span',bpm+'  ·  '+(val('mood')?pretty(val('mood')):'Auto mood')))
 repaint()
}
let inherited={},replaceIdea=false
function setField(id,value){
 const control=$('#'+id)
 control.value=id==='bpm'&&!value?'':value??''
 if(control.type==='range')control.oninput()
}
function preset(i){
 initialPreset=false
 clearTheme()
 $('#preset').value=i
 const p=i===''?{}:C.presets[+i]
 inherited={}
 for(const [id,init] of Object.entries({idea:'',...C.defaults})){
  setField(id,p[id]??init)
  if(id!=='idea'&&p[id]!=null&&p[id]!==init)inherited[id]=val(id)
 }
 if(i===''){
  for(const [id,value] of Object.entries({length:'',root:'',scale:'',seed:'',density:'balanced',environment:'rain',direction:'',palette:'session',fills:'auto',bass:'auto',voice:'',lead:'',kit:'',harmony:'',low:'',reply:''}))setField(id,value)
  $('#pocket').checked=true
  for(const b of all('#band .text'))b.hidden=true
 }
 metadata()
 resetGuide()
}
function clearTheme(){
 $('#themeId').value=''
 $('#themeMode').value='replay'
 $('#themeMode').parentElement.hidden=true
 $('#themeNote').textContent='Play a historical theme with your band or chop its notes into a new groove. Choose any genre above.'
}
function selectTheme(){
 const theme=C.songbook.find(s=>s.id===val('themeId'))
 if(!theme){clearTheme();metadata();return}
 if(clip||pads.length||rec||micPending){
  clearTheme()
  metadata()
  return toast('Finish and reset your recording or taps before choosing a Songbook theme.')
 }
 if(val('source')==='reference'){$('#source').value='replay';captureFields()}
 // Release only the untouched startup preset. A chosen preset can score the theme.
 if(val('preset')==='0'&&val('idea')===C.presets[0].idea&&initialPreset){
  for(const [id,original] of Object.entries(inherited))if(val(id)===original)setField(id,C.defaults[id])
  inherited={}
  $('#preset').value=''
  $('#idea').value=''
 }
 $('#themeMode').parentElement.hidden=false
 $('#themeNote').textContent=theme.composer+' · '+theme.year+' · '+theme.bars+' bars. Auto uses '+theme.key+' at '+theme.bpm+' BPM. Choose any genre above.'
 metadata()
}
let initialPreset=true
async function init(){
 if('serviceWorker' in navigator){
  cacheReady=navigator.serviceWorker.register('./sw.js').then(()=>navigator.serviceWorker.ready)
    .catch(()=>toast('Offline mode needs HTTPS.'))
 }
 C=await(await fetch('catalog.json')).json()
 $('#version').textContent='SIB Studio Mixer · '+C.version
 $('#voiceCredit').textContent=C.credit
 $('#dedication').textContent=C.dedication
 for(const [name,nick] of C.creators){
  const artist=el('div')
  artist.append(el('b',nick),document.createTextNode(' '),el('span','('+name+')'))
  $('#creators').append(artist)
 }
 C.presets.forEach((p,i)=>$('#preset').add(new Option(p.name,String(i))))
 $('#preset').add(new Option('Custom beat',''))
 for(const s of C.songbook)$('#themeId').add(new Option(s.title+' · '+s.category,s.id))
 for(const [key,name] of Object.entries(C.themeModes))$('#themeMode').add(new Option(name,key))
 $('#themeId').onchange=selectTheme
 $('#themeMode').onchange=metadata
 control('#primary','style','Genre',{...auto,...C.styles})
 input('#primary','bpm','BPM','number',40,220,1,'')
 control('#primary','mood','Mood',{...auto,...list(C.moods)})
 control('#primary','length','Length',{...auto,...C.forms})
 control('#primary','emotion','Emotion',{...auto,...C.emotions})
 control('#primary','arc','Song arc',{...auto,...C.arcs})
 control('#phraseFields','clipPlayer','Replay with',C.clipPlayers,'auto')
 for(const [i,key] of ['phraseBars','rhythmBars'].entries()){
  const counts=C.sketchBars[i].map(n=>[n,n===1?'1 bar':n+' bars'])
  const s=control('#phraseFields',key,i?'Drum length':'Melody length',{})
  s.add(new Option('Auto bars','0'))
  for(const [n,title] of counts)s.add(new Option(title,n))
 }
 for(const [id,title,choices] of [
  ['flow','Rap flow',C.flows],['density','Density',C.density],['root','Key',{...auto,...keys}],['scale','Scale',{...auto,...list(C.scales)}],
  ['fills','Drum fills',C.fills],['bass','Bass movement',C.bass],['direction','Direction',{...auto,...C.directions}],
   ['environment','Ambience',C.createScenes],['progression','Progression',C.progressions],
   ['chord_rhythm','Chord rhythm',C.chordRhythms]])control('#advanced',id,title,choices)
 for(const [id,title,min,max] of [['energy','Energy',40,130],['humanize','Humanize',0,100],['glide','808 glide',-1,100],['drive','808 punch',-1,100],['swing','Swing',-1,40]])input('#advanced',id,title,'range',min,max,1,C.defaults[id])
 input('#advanced','seed','Seed','number',0,999999999,1,'')
 const music={...auto,...C.melodic}
 for(const [id,title,choices] of [['voice','Vocal style',{...auto,...C.vocals}],['kit','Drum kit',{...auto,...C.kits}],['lead','Melody',music],['harmony','Chords',music],['low','Bass',{...auto,...C.bassSounds}],['reply','Counter melody',music],['palette','Palette',{session:'Recorded band',acoustic:'Acoustic',classic:'Classic'}]]){
  const s=control('#band',id,title,choices,undefined,choices===music?C.instrumentGroups:null)
  if(['voice','palette'].includes(id))continue
  const hear=btn('Hear '+title.toLowerCase(),()=>audition({action:'audition',sound:s.value,root:+val('root')}),'text')
  hear.hidden=true;s.onchange=()=>hear.hidden=!s.value
  s.parentElement.after(hear)
 }
 $('#preset').onchange=()=>{initialPreset=false;preset(val('preset'))}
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
 $('#newIdea').onclick=()=>{preset('');$('#idea').value=C.ideas[Math.floor(Math.random()*C.ideas.length)];$('#idea').focus()}
 const idea=$('#idea')
 idea.onbeforeinput=()=>replaceIdea=idea.selectionStart===0&&idea.selectionEnd===idea.value.length
 idea.oninput=()=>{
  $('#preset').value=''
  if(replaceIdea||!idea.value.trim()){
   for(const [id,original] of Object.entries(inherited))if(val(id)===original)setField(id,C.defaults[id])
   inherited={}
  }
  replaceIdea=false
 }
 $('#compose').oninput=metadata
 for(const field of ['#idea','#bpm'])$(field).addEventListener('input',resetGuide)
 preset('');preset('0');initialPreset=true
 $('#generate').disabled=false
 $('#voice option[value=off]')?.remove()
 $('#layers').append($('#voice').parentElement,$('#environment').parentElement)
 resetLayers()
 show('make')
}
init().catch(error)
function values(){
 const options={}
 if(val('themeId'))Object.assign(options,{theme_id:val('themeId'),theme_mode:val('themeMode')})
 for(const k of ['idea','flow','style','mood','emotion','arc','length','scale','density','environment','progression','chord_rhythm','palette','direction'])if(val(k))options[k]=val(k)
 for(const k of ['root','bpm','seed'])if(val(k)!=='')options[k]=+val(k)
 for(const k of ['glide','humanize','drive','swing','energy'])if(+val(k)>=0&&!(k==='energy'&&+val(k)===100))options[k==='drive'?'bass_drive':k]=+val(k)/100
 options.vocal_pocket=$('#pocket').checked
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
 if(rec||micPending)return toast('Finish recording before generating a beat.')
 const data=await request({action:'compose',...values(),...await phraseData(),takes:$('#takes').checked,part:'Hook'})
 resetLayers()
 attachWriting(takeTitle(data.takes[0].plan),data.takes[0].plan.bpm)
 history=[];playResult(data,0,'Hook')
})
$('#compose').onsubmit=e=>{e.preventDefault();submit()}
function takeTitle(p){return p.title||C.styles[p.style]||'SIB beat'}
function transport(blob,title,detail,tag,loop,resume){
 const old=player.src
 player.pause();samplePlayer.pause()
 $('#nowTitle').textContent=title
 player.src=URL.createObjectURL(blob)
 if(old.startsWith('blob:'))URL.revokeObjectURL(old)
 $('#empty').hidden=true;$('#loaded').hidden=false
 $('#title').textContent=title;$('#subtitle').textContent=detail;$('#playTag').textContent=tag
 $('#project').replaceChildren()
 player.loop=loop;$('#loop').setAttribute('aria-pressed',loop)
 if(!resume?.stay)show('session')
 showWave(blob)
 if(resume?.position)player.currentTime=resume.position
 if(!resume?.paused)playAudio(player).catch(error)
}
function playResult(data,index,part,group,resume){
 const info=data.takes[data.clips?index:0],p=info.plan,takes=group||data.takes
 takes[index]=info
 part=data.part||part
 if(part!=='full'&&!info.passages.includes(part))part=info.passages[0]||'full'
 const clips=data.clips,mode=clips?resume?.mode||'stereo':'stereo'
 const audio=new Blob([clips?clips.stereo[index]:data.bytes],{type:'audio/wav'})
 const title=takeTitle(p)
 session={name:title,audio,info,takes,index,part,clips,mode,shared:data.shared}
 function switchTo(i,next){
  if(busy||session.takes!==takes)return
  const position=player.currentTime,paused=player.paused
  playResult({clips,takes,shared:data.shared},i,part,takes,{position,paused,mode:next,stay:true})
 }
 const holder=$('#takeTabs');holder.replaceChildren()
 if(takes.length>1)takes.forEach((t,i)=>{
   const b=btn(t.plan.take||'Take '+(i+1),()=>clips?switchTo(i,mode):rerender({},part,i))
   b.setAttribute('aria-pressed',index===i);holder.append(b)
 })
 const monitors=$('#monitor');monitors.replaceChildren()
 if(clips)for(const [id,text] of Object.entries(C.monitors)){
  const b=btn(text,()=>switchTo(index,id));b.setAttribute('aria-pressed',mode===id);monitors.append(b)
 }
 else if(takes.length===3)monitors.append(btn('Compare four bars',()=>compareTakes(part==='full'?'Hook':part)))
 const playing=mode==='stereo'?audio:new Blob([clips[mode][index]],{type:'audio/wav'})
 transport(playing,title,[C.styles[p.style],p.bpm+' BPM',keys[p.root]+' '+p.scale].join(' · '),part==='full'?'FULL MIX':(clips?'MATCHED':'4 BARS')+'  /  '+part.toUpperCase(),part!=='full'||p.length.startsWith('loop')&&!p.custom_sections,resume)
 editor(info,C,(ops,section=part,notice)=>rerender(ops,section,index,true,notice),
   section=>data.shared?.includes(section)?compareTakes(section):rerender({},section),part,history.length?undo:null,
   req=>audition({plan:p,action:'listen',...req}),guard(async liked=>{
    await request({action:'rate',plan:p,liked})
    toast('Rating saved on this device')
   }))
}
const compareTakes=guard(async part=>{
 const {takes,index,mode}=session
 const result=await request({action:'compare',plans:takes.map(t=>t.plan),part})
 playResult(result,index,result.part,undefined,{mode})
})
const rerender=guard(async(ops,part,index=session.index,edited=false,notice)=>{
 const prev=session,plan=prev.takes[index].plan
 const position=player.currentTime,paused=player.paused
 const switching=notice||Object.hasOwn(ops,'beatVocals')
 const data=await request({action:'render',plan,part,edit:ops})
 if(edited){history.push({index,plan,part:prev.part});if(history.length>10)history.shift()}
 playResult(data,index,part,prev.takes,switching||index!==prev.index&&part===prev.part?{position,paused}:null)
 if(switching){
   toast(notice||(ops.beatVocals?'Beat vocals on':'Beat vocals off'))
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
$('#play').onclick=()=>player.paused?playAudio(player).catch(error):player.pause()
$('#restart').onclick=()=>{player.currentTime=0;playAudio(player).catch(error)}
$('#loop').onclick=()=>{player.loop=!player.loop;$('#loop').setAttribute('aria-pressed',player.loop)}
$('#seek').oninput=e=>{if(player.duration)player.currentTime=player.duration*+e.target.value/1000}

function raw(audio,name,description,project=null){
 if(project||description==='From Files')attachWriting(name,project?.bpm,undefined,project)
 session={audio,name,part:'full',medium:project?'tape':'cd'}
 for(const k of ['#takeTabs','#monitor','#locations','#edits','#songActions','#voiceControl'])$(k).replaceChildren()
 transport(audio,name,description,project?'PROJECT PREVIEW':'AUDIO',false)
 if(project){
  const target=$('#project')
  project.tracks.forEach(t=>target.append(el('p',t.name+' · '+t.clips.length+' clips'+(t.mute?' · Muted':t.solo?' · Solo':''))))

 }
}
async function openBeat(plan,project){
 const part=plan.length?.startsWith('loop')?'full':'Hook'
 const result=await request({action:'render',plan,part})
 attachWriting(takeTitle(plan),plan.bpm,undefined,project)
 history=[];playResult(result,0,part)
}
async function readBeat(file,project){
 if(file.size>25e6)throw Error('This plan is too large for mobile. Use a WAV preview.')
 return openBeat(JSON.parse(await file.text()),project)
}
const openFiles=guard(async selected=>{
 if(!selected.length||busy)return
 $('#alert').hidden=true
 const files=await unpack(selected)
 const beats=files.filter(f=>/\.sibbeat\.json$/i.test(f.name)),doc=files.find(f=>/\.sibproj$/i.test(f.name))
 if(doc){
  const p=JSON.parse(await doc.text()),folder=projectDir(doc)
  if(!Array.isArray(p.tracks)||!p.files)throw Error('This is not a SIB desktop session.')
   if(beats.length){
    const choices=beats.map(f=>btn(beats.length===1?'Open editable beat':f.name,guard(async()=>{
     close()
     await readBeat(f,projectDir(f)===folder?p:undefined)
    }),'main'))
    sheet('Open session',el('p','Edit the beat in Beat Maker or listen to the project mix.'),...choices,
      btn('Preview project',()=>{close();openFiles(files.filter(f=>!beats.includes(f)))}))
    return
   }
  const printed=resolveMedia(files,'SIB preview.wav',folder)
  if(printed)return raw(printed,p.name,'Desktop print · effects included',p)
  if(!sources(p).length&&p.lyrics?.text){openWriting(p);show('write');return}
  const missing=[...new Set(sources(p).map(({c})=>p.files[c.file_id]?.path).filter(s=>!s||!resolveMedia(files,s,folder)))]
  if(missing.length){
   pendingFiles=files
   sheet('Add project audio',el('p','The .sibproj stores edits separately from the recordings. Select the matching files from Audio, or open a ZIP containing the project and Audio folder.'),el('p',missing.slice(0,8).join(' · ')),
    ...(p.lyrics?.text?[btn('Open lyrics without audio',()=>{pendingFiles=[];close();openWriting(p);show('write')})]:[]),
    btn('Select matching audio',()=>{close();$('#files').click()},'main'),btn('Cancel',()=>{pendingFiles=[];close()}))
   return
  }
  work(true);$('#cancel').hidden=true
  try{raw(await preview(p,files,folder,progress),p.name,'Clip preview · levels, fades and pan · desktop effects bypassed',p)}
  finally{work(false);$('#cancel').hidden=false}
 }else if(beats.length>1){
   sheet('Choose a beat',...beats.map(f=>btn(f.name,()=>{close();openFiles([f])})))
 }else if(beats.length||files.find(f=>/\.json$/i.test(f.name))){
   const f=beats[0]||files.find(f=>/\.json$/i.test(f.name))
   await readBeat(f)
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
 sheet('Save to library',label('Title',field),
 btn('Save on device',guard(async()=>{
   close()
   const s=session,name=filename(field.value)
   const plan=s.info?{...s.info.plan,title:name}:null
   const {plan:original,...editor}=s.info||{}
    await save({name,plan,draftId:draftId(),part:s.part,audio:s.audio,editor:original?editor:null,medium:plan?'vinyl':s.medium})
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
 }else{
  raw(new Blob([file.data],{type:item.type}),item.name,item.medium==='tape'?'Project preview':'On this device')
  session.medium=item.medium||'cd'
 }
})
function send(file){close();return share(file)}
async function chooseRate(info, action, title, render){
 const rates=info.exportRates||(await request({action:'inspect',plan:info.plan})).takes[0].exportRates
 const options=rates[action==='stems'?'stems':'mix']
 const plan=btn('Send editable beat',()=>send(new File([JSON.stringify(info.plan)],filename(takeTitle(info.plan))+'.sibbeat.json',{type:'application/json'})))
 if(!options.length){
  sheet(title,el('p','Send this arrangement to desktop to render at full length.'),plan)
  return
 }
 const rate=select('wavRate',options.map(hz=>`${hz/1000} kHz`),0)
 const detail=action==='recording'?'Before mastering, with at least 6 dB of headroom.':
  action==='stems'?'Aligned 24-bit tracks, master, MIDI and editable beat.':'Full-length stereo master.'
 const items=[el('p',detail),label('Sample rate',rate)]
 if(options[0]<44100)items.push(el('p','For 44.1 kHz at this length, send the editable beat to desktop.'))
 items.push(btn('Render 24-bit '+(action==='stems'?'stems':'WAV'),guard(async()=>{
  close()
  await render(options[+rate.value])
 }),'main'))
 if(options[0]<44100)items.push(plan)
 sheet(title,...items)
}
$('#share').onclick=()=>{
 const s=session,base=filename(s.name),p=s.info?.plan
 const ext=s.audio.type==='audio/wav'||s.audio.type==='audio/x-wav'?'.wav':(/\.[a-z0-9]{2,5}$/i.exec(s.audio.name||s.name)?.[0]||'.wav')
  const buttons=[btn(s.part==='full'?'Audio file':'Four-bar preview',()=>send(new File([s.audio],base.replace(/\.(m4a|mp3|wav|aac|flac)$/i,'')+(s.part==='full'?'':' - Preview')+ext,{type:s.audio.type||'audio/wav'})))]
 if(p){
   if(s.part!=='full')buttons.unshift(btn('Render full mix',async()=>{
    close()
    await rerender({},'full')
    if(session!==s&&session.part==='full'&&session.takes===s.takes)$('#share').click()
  },'main'))
  buttons.push(btn('Editable SIB beat',()=>send(new File([JSON.stringify(p,null,1)],base+'.sibbeat.json',{type:'application/json'}))))
  if(s.info.credits)buttons.push(btn('Sample credits',()=>send(new File([s.info.credits],base+' - Credits.txt',{type:'text/plain'}))))
   for(const [action,label,extension,mime] of [['midi','MIDI file','.mid','audio/midi'],['chart','Timestamped chords',' - Chords.txt','text/plain'],['master','Studio master · 24-bit WAV',' - Master.wav','audio/wav'],['recording','Recording mix · 24-bit WAV',' - Recording.wav','audio/wav'],['stems','Stems, mix, MIDI & project','.zip','application/zip']]){
    if(action==='chart'&&s.info.chords?.length===0)continue
    buttons.push(btn(label,guard(async()=>{
     close()
     const render=async sr=>{
      const data=await request({action,plan:p,part:'full',sr})
      const file=new File([data.chart??data.bytes],base+extension,{type:mime})
      const details=[file.name,file.size<1e5?Math.ceil(file.size/1000)+' KB':(file.size/1e6).toFixed(1)+' MB']
      if(data.sr)details.push(data.sr+' Hz')
      if(action==='recording')details.push('Unmastered · at least 6 dB of headroom')
      sheet(label,el('p',details.join(' · ')),btn('Share or save to Files',()=>send(file),'main'))
     }
     if(['master','recording','stems'].includes(action))await chooseRate(s.info,action,label,render)
     else await render()
    })))
  }
  if(p.vocal_hook)buttons.push(el('p',C.credit))
 }
 buttons.push(btn('Windows project with lyrics',()=>$('#toWindows').click()))
 sheet('Export',...buttons)
}
function pauseInputs(){
 for(const a of all('#capture audio'))a.pause()
}
function audioSource(id,file){
 const a=$(id)
 a.pause()
 if(a.src)URL.revokeObjectURL(a.src)
 a.hidden=!file
 if(file)a.src=URL.createObjectURL(file)
 else a.removeAttribute('src')
}
function resetGuide(){
 phraseRevision++
 audioSource('#phraseAudio',null)
 $('#phraseInfo').textContent=''
}
function drumOnly(){return !!clip&&['beatbox','taps'].includes(val('source'))}
function captureFields(){
 resetGuide()
 const follow=val('source')==='reference'
 $('#referenceFields').hidden=!follow
 $('#refNote').textContent=$('#refKit').checked?'Short hits will be saved in shared beats. This replaces your kit choice.':'Only the groove analysis travels with your beat.'
 const melody=!!clip&&!drumOnly()&&!follow,instrument=melody&&val('source')!=='hum'
 const extra=melody&&!!drumClip,drums=drumOnly()||extra
 $('#phraseFields').hidden=follow||!clip&&!pads.length
 $('#phraseGuide').hidden=follow?!clip:!clip&&!pads.length
 $('#phraseBars').parentElement.hidden=!melody
 $('#rhythmBars').parentElement.hidden=!drums&&!pads.length
 $('#startField').hidden=!instrument||$('#phraseStart').options.length<2
 $('#clipPlayer').parentElement.hidden=!instrument||val('source')!=='replay'
 $('#cleanField').hidden=!instrument||val('source')!=='sample'
 $('#extraDrums').hidden=!melody
 $('#drumTake').hidden=!extra
 $('#pads').hidden=follow||drums
 $('#padInfo').textContent=follow?(clip?'Groove ready':'Choose a beat'):extra?'Using paired drums':drums?'Using recorded rhythm':pads.length?pads.length+' hits captured':'Tap a rhythm'
 $('#previewPhrase').textContent=follow?'Analyze groove':instrument?'Preview & find starts':'Preview phrase'
 if(!extra)$('#drumAudio').pause()
}
function attach(file,drums=false){
 if(file&&val('themeId')){clearTheme();metadata()}
 if(drums)drumClip=file
 else{
  clip=file
  $('#phraseStart').replaceChildren(new Option('Auto phrase',''))
  $('#clipPlayer').value='auto'
  $('#cleanClip').checked=true
   if(!file)$('#refKit').checked=false
 }
 audioSource(drums?'#drumAudio':'#inputAudio',file)
 $(drums?'#drumName':'#captureInfo').textContent=file?file.name||'Recording':''
 captureFields()
}
async function phraseData(){
 if(val('source')==='reference'){
  if(!clip)throw Error('Record or choose your own beat to follow its groove.')
  const rev=phraseRevision,take=await mono(clip,44100,60)
  if(rev!==phraseRevision)throw Error('Your recording changed. Please try again.')
  return {source:'reference',...take,useRefTempo:$('#refTempo').checked,useRefKit:$('#refKit').checked}
 }
 if(!clip&&!pads.length)return {}
 const rev=phraseRevision,source=clip?val('source'):null
 const extra=clip&&!drumOnly()&&drumClip
 const phrase={bars:+val('phraseBars'),rhythmBars:+val('rhythmBars'),player:val('clipPlayer'),
   clean:$('#cleanClip').checked,index:val('phraseStart')===''?null:+val('phraseStart')}
 const data={source,phrase,pads:extra||drumOnly()?[]:pads}
 if(clip)Object.assign(data,await mono(clip))
 if(extra){
  const take=await mono(extra)
  Object.assign(data,{drumSource:val('drumSource'),drumAudio:take.audio,drumRate:take.rate})
 }
 if(rev!==phraseRevision)throw Error('The recording changed. Preview your current phrase again.')
 return data
}
$('#previewPhrase').onclick=guard(async()=>{
 if(rec||micPending)return toast('Finish recording before previewing the phrase.')
 player.pause()
 const rev=phraseRevision
 const data=await request({action:'guide',options:values().options,...await phraseData()})
 if(rev!==phraseRevision)return
 if(data.reference){
  $('#phraseInfo').textContent=[data.bpm+' BPM',data.key,data.style,data.kit.length?'Found '+data.kit.join(', '):'No clear individual hits'].join(' · ')
  if(data.bytes){audioSource('#phraseAudio',new Blob([data.bytes],{type:'audio/wav'}));await playAudio($('#phraseAudio'))}
  return
 }
 if(data.starts.length){
  const s=$('#phraseStart'),prior=s.value
  s.replaceChildren(new Option('Auto phrase',''),...data.starts.map(([i,title])=>new Option(title,i)))
  if([...s.options].some(o=>o.value===prior))s.value=prior
  $('#startField').hidden=false
 }
 const about=[data.bpm+' BPM']
 if(data.notes)about.push(data.notes+(data.notes===1?' note':' notes'))
 if(data.hits)about.push(data.hits+(data.hits===1?' hit':' hits'))
 if(data.starts.length)about.push('from '+data.start.toFixed(2)+' s')
 if(C.melodic[data.player])about.push(C.melodic[data.player])
 $('#phraseInfo').textContent=about.join(' · ')
 audioSource('#phraseAudio',new Blob([data.bytes],{type:'audio/wav'}))
 await playAudio($('#phraseAudio'))
})
for(const a of all('#capture audio'))a.onplay=()=>{
 player.pause()
 for(const other of all('#capture audio'))if(other!==a)other.pause()
}
$('#source').onchange=()=>{
 if(val('source')!=='reference')$('#refKit').checked=false
 else if(val('themeId')){clearTheme();metadata()}
 captureFields()
}
$('#refTempo').onchange=$('#refKit').onchange=captureFields
$('#phraseFields').onchange=$('#drumSource').onchange=resetGuide
$('#pairDrums').onclick=()=>{
 const fields=$('#drumControls')
 fields.hidden=!fields.hidden
 $('#pairDrums').setAttribute('aria-expanded',String(!fields.hidden))
 if(fields.hidden)$('#drumAudio').pause()
}
$('#clearDrums').onclick=()=>attach(null,true)
function microphone(button,drums){
 return guard(async()=>{
  if(micPending)return
  if(rec){if(rec.state==='recording')rec.stop();return}
  player.pause();pauseInputs()
  const chunks=[]
  let stream
  function release(){
   stream?.getTracks().forEach(t=>t.stop())
   clearTimeout(recTimer)
   micPending=false
   rec=null
   button.classList.remove('recording');button.textContent='Record';icon(button,'mic')
   for(const b of all('#capture button,#capture select'))b.disabled=false
  }
  for(const b of all('#capture button,#capture select'))b.disabled=true
  try{
   micPending=true
   stream=await navigator.mediaDevices.getUserMedia({audio:true})
   rec=new MediaRecorder(stream)
   micPending=false
   rec.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)}
   rec.onstop=()=>{
    const file=new Blob(chunks,{type:rec.mimeType})
    release()
    if(file.size)attach(file,drums)
    else toast('No audio recorded. Try again.')
   }
   rec.start();button.disabled=false;button.classList.add('recording');button.textContent='Stop'
   const short=drums||['beatbox','taps','hum'].includes(val('source'))
   recTimer=setTimeout(()=>{if(rec?.state==='recording')rec.stop()},short?C.takeSeconds*1000:60000)
  }catch(e){release();throw e}
 })
}
for(const [record,load,input,drums] of [['#record','#clip','#clipFile',false],['#recordDrums','#loadDrums','#drumFile',true]]){
 $(load).onclick=()=>$(input).click()
 $(input).onchange=e=>{if(e.target.files[0])attach(e.target.files[0],drums);e.target.value=''}
 $(record).onclick=microphone($(record),drums)
}
let context
for(const b of all('[data-hit]'))b.onpointerdown=e=>{
 e.preventDefault()
 if(rec||micPending||b.disabled)return
 if(val('themeId')){clearTheme();metadata()}
 const now=performance.now(),type=b.dataset.hit
 if(!pads.length||now-padStart>C.takeSeconds*1000){pads=[];padStart=now}
 pads.push([(now-padStart)/1000,type,108]);captureFields()
 const Context=globalThis.AudioContext||globalThis.webkitAudioContext
 // The pad timestamp is still useful when the device has no monitor.
 if(!Context)return
 try{context??=new Context();context.resume().catch(()=>{})}catch{return}
 const osc=context.createOscillator(),g=context.createGain(),t=context.currentTime
 osc.type=type==='kick'?'sine':'triangle'
 osc.frequency.setValueAtTime({kick:145,snare:400,hat:7000}[type],t)
 osc.frequency.exponentialRampToValueAtTime(type==='kick'?42:180,t+.08)
 g.gain.setValueAtTime(.21,t);g.gain.exponentialRampToValueAtTime(.001,t+.12)
 osc.connect(g).connect(context.destination);osc.start();osc.stop(t+.13)
}
$('#resetCapture').onclick=()=>{
 pads=[]
 $('#source').value='replay'
 $('#refTempo').checked=true
 $('#refKit').checked=false
 $('#drumControls').hidden=true
 $('#pairDrums').setAttribute('aria-expanded','false')
 for(const id of ['#phraseBars','#rhythmBars'])$(id).value='0'
 attach(null,true);attach(null)
}

$('#toWindows').onclick=()=>{
 const s=session,doc=windowsProject()
 const options=[]
 if(doc.lyrics.text.trim()){
  options.push(btn('Lyrics project · .sibproj',()=>{
   send(new File([JSON.stringify(doc)],filename(doc.name)+' - Lyrics.sibproj',{type:'application/octet-stream'}))
  },'main'))
 }
 if(s?.info&&s.part==='full'){
  options.push(btn('Beat and lyrics · ZIP',guard(async()=>{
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
    ...(s.info.credits?{'Credits.txt':fflate.strToU8(s.info.credits)}:{}),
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
 sheet('Send to Windows',el('p','Open the .sibproj in Windows, or use Lyrics → Import lyrics from iPhone to update a song without changing its tracks.'),...options)
}
