import {writingVisible,selectedTapBar,releaseWriting,attachWriting,draftSnapshot,hasWriting,rememberWriting,canRecoverWriting,recoverWriting,windowsProject,openWriting} from './write.js'
import {$,all,el,btn,label,select,tabs,icon,repaint,showWave,update,error,toast,sheet,close,pretty} from './ui.js'
import {preview,unpack,filename,projectDir,sources,resolveMedia,mono} from './audio.js'
import {library,save,loadAudio,offline,share} from './storage.js'
import {editor} from './editor.js'

const player=$('#player'),keys=['C','C#','D','D#','E','F','F#','G','G#','A','A#','B']
let C,worker,cancelJob,session,clip,rec,recTimer,pads=[],padStart,history=[],pendingFiles,busy=false,micPending=false
let drumClip,phraseRevision=0,opening=0
let cacheReady,memory,auditionUrl
const samplePlayer=new Audio()
const memoryKey='sib-beat-memory-v1'
const studyHelp=$('#studyHint').textContent
const changedStudies='Beat memory changed. Check your selection and try again.'
let storedMemory,studyRows=[],studyCards=[],memoryReadable=false
function readMemory(){
 let raw,next
 memoryReadable=false
 try{
  raw=localStorage.getItem(memoryKey)
  if(raw===storedMemory){memoryReadable=true;return false}
  next=JSON.parse(raw)
  if(raw!==null&&next?.version!==1)return false
 }catch{return false}
 memoryReadable=true;storedMemory=raw;memory=next
 studyCards=Array.isArray(memory?.studyCards)?memory.studyCards:[]
 if(memory)delete memory.studyCards
 memoryStatus()
 return true
}
function updateMemory(next,cards){
 // Never replace a library we could not read. Advance the visible study
 // list and comparison undo marker only after storage accepts the write.
 if(!memoryReadable)return false
 const labels=cards??(JSON.stringify(studyRows)===JSON.stringify(next?.guides||[])?studyCards:[])
 let raw
 try{
  raw=JSON.stringify(labels.length?{...next,studyCards:labels}:next)
  try{localStorage.setItem(memoryKey,raw)}
  catch(e){
   if(!labels.length||e.name!=='QuotaExceededError')throw e
   // Descriptions can be rebuilt, unlike the measurements and ratings.
   raw=JSON.stringify(next)
   localStorage.setItem(memoryKey,raw)
  }
 }catch{return false}
 storedMemory=raw;memory=next;studyCards=labels
 memoryStatus()
 return true
}
function selectedStudy(){
 const number=Number($('#studyChoice').value)
 return {number,expected:studyRows[number-1]}
}
function showStudy(){
 const {number,expected}=selectedStudy()
 const card=studyCards[number-1]
 $('#studyHint').textContent=!expected?studyHelp:typeof card==='string'?card.replaceAll('\n',' · '):'Select the study again for details.'
 $('#studyPlayersRow').hidden=!expected?.ensemble
 $('#forgetStudy').hidden=!expected
 $('#forgetStudy').textContent=expected?'Forget Study '+number+'…':''
}
function clearStudy(){
 $('#studyChoice').value=''
 showStudy()
}
function memoryStatus(){
 const count=Object.values(memory?.recent_songs||{}).reduce((n,items)=>n+(Array.isArray(items)?items.length:0),0)
 $('#memoryState').textContent=`${memory?.ratings||0} ratings · ${count} recent takes on this device`
 const selector=$('#studyChoice'),previous=selectedStudy().expected
 const rows=Array.isArray(memory?.guides)?memory.guides:[]
 studyRows=JSON.parse(JSON.stringify(rows))
 selector.replaceChildren(new Option('Auto match',''))
 for(const [i,row] of rows.entries()){
  const text='Study '+(i+1)+' · '+pretty(String(row?.style||''))+' · '+row?.bpm+' BPM · '+row?.shape?.bars?.length+' bars'
  selector.add(new Option(text,String(i+1)))
 }
 if(previous){
  const key=JSON.stringify(previous)
  const index=rows.findIndex(row=>JSON.stringify(row)===key)
  if(index>=0)selector.value=String(index+1)
 }
 showStudy()
 $('#studyRow').hidden=!rows.length
 $('#studyState').textContent=rows.length+' of 48 studies on this device'
 $('#forgetStudies').disabled=$('#exportStudies').disabled=!rows.length
}
if(!readMemory())memoryStatus()
const auto={'':'Auto'},list=x=>Object.fromEntries(x.map(k=>[k,pretty(k)]))
const guard=fn=>async(...args)=>{try{return await fn(...args)}catch(e){error(e)}}
let measuredStudy
async function saveStudies(op,value){
 const data=await request({action:'study',op,value})
 if(op==='remove')toast('Study '+value.number+' removed. Ratings kept.')
 else if(op==='forget'||op==='reset')toast(op==='forget'?'Studies removed. Ratings kept.':'Ratings and history reset. Studies kept.')
 else if(op==='take'&&data.added)toast('Study '+studyRows.length+' saved. Choose it in Create.')
 else toast(data.added?'Studies saved · '+data.added:'Study already saved.')
 return data
}
async function importStudies(file){
 if(!file)return
 if(file.size>512*1024)throw Error('Choose a SIB study file under 512 KB.')
 return saveStudies('import',await file.text())
}
$('#studyChoice').onchange=guard(async()=>{
 showStudy()
 if(!val('studyChoice'))return
 releaseStartupPreset()
 if(val('themeId'))clearTheme()
 metadata()
 if(val('director')==='classic')$('#director').value='auto'
 if(clip||pads.length)toast('The numbered study will guide the next song. Your recording stays here.')
 if(!studyCards[selectedStudy().number-1]){
  // Older memory may have no cached descriptions. Never generate audio to preview a study.
  const rows=studyRows
  $('#studyHint').textContent='Reading study details…'
  try{
   const data=await request({action:'study',op:'preview'})
   if(studyRows===rows){studyCards=data.studyCards||[];showStudy()}
  }catch(e){
   if(studyRows===rows&&val('studyChoice'))$('#studyHint').textContent='Study details unavailable. Select the study again to retry.'
   throw e
  }
 }
})
$('#saveStudy').onclick=guard(async()=>{
 if(!measuredStudy)return
 const current=measuredStudy
 await saveStudies('save',current)
 if(current===measuredStudy)$('#saveStudy').textContent='Study saved'
})
$('#importStudies').onclick=()=>$('#studyFile').click()
$('#studyFile').onchange=guard(async event=>{
 const file=event.target.files[0]
 event.target.value=''
 await importStudies(file)
})
$('#exportStudies').onclick=guard(async()=>{
 const data=await request({action:'study',op:'export'})
 const file=new File([data.text],'Director.sibstudy.json',{type:'application/json'})
 sheet('Export Director studies',el('p','Only musical measurements travel with this file.'),
       shareExport(file,'Save or share studies'),btn('Cancel',close))
})
$('#forgetStudy').onclick=()=>{
 const value=selectedStudy()
 if(!value.expected||busy)return
 const label='Forget Study '+value.number
 sheet(label+' on this device?',el('p',$('#studyHint').textContent),
  el('p','Later studies will be renumbered. Ratings and saved beats will stay.'),
  btn('Cancel',close),btn(label,guard(async()=>{
   close()
   if(selectedStudy().expected!==value.expected||selectedStudy().number!==value.number)throw Error(changedStudies)
   await saveStudies('remove',value)
   $('#saveStudy').textContent='Save as a Director study'
  })))
}
$('#forgetStudies').onclick=()=>sheet('Forget all studies on this device?',el('p','Your ratings and saved beats will stay.'),
 btn('Forget all studies',guard(async()=>{close();await saveStudies('forget');$('#saveStudy').textContent='Save as a Director study'}),'main'),btn('Cancel',close))
$('#forget').onclick=()=>sheet('Reset ratings and history?',el('p','Your beats, lyrics, Director studies and saved faders will stay on this device.'),
 btn('Reset ratings',guard(async()=>{close();await saveStudies('reset')}),'main'),btn('Cancel',close))
// Starting a render, switching takes or tapping Pause can cancel play()
// while the browser is still decoding the previous WAV.
async function playAudio(audio){
 const source=audio.src
 try{await audio.play()}
 catch(e){
  if(audio.src!==source||e.name==='AbortError'&&audio.paused)return
  if(e.name==='NotAllowedError'){toast('Tap Play to listen.');return}
  if(audio.id==='phraseAudio'&&(audio.error?.code===4||e.name==='NotSupportedError')){
   toast('The phrase is ready. This browser cannot play the preview.')
   return
  }
  // The main transport's media error handler also explains the export options.
  if(audio!==player||!audio.error)throw e
 }
}
$('#reviewTaps').onclick=()=>{
 if(busy)return
 if(!session?.openLyricCheck||!$('#checkLyrics'))return toast('Load the editable beat in Session first.')
 const bar=selectedTapBar()
 show('session')
 $('#directorReport').open=true
 session.openLyricCheck(bar)
}
function show(tab){
 tabs(tab)
 writingVisible(tab==="write")
 refreshMini()
 if(tab==='session'){update();session?.checkLyricReview?.()}
 if(tab==='library')library(load).catch(error)
 if(tab==='make')repaint()
}
all('[data-tab]').forEach(b=>b.onclick=()=>show(b.dataset.tab))
$('#songLyrics').onclick=()=>{show('write');window.SIBWriter.openDirector()}
$('#about').onclick=()=>show('settings')
$('#downloads').onclick=()=>{
 show('settings');$('#offlinePanel').open=true
 $('#offlinePanel').scrollIntoView({block:'center'})
}
$('#open').onclick=$('#browse').onclick=()=>{pendingFiles=null;$('#files').click()}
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
 for(const b of all('#voiceControl button,#voiceControl select,#save,#share,#previewPhrase,#studyChoice,#studyPlayers,#forgetStudy'))b.disabled=state
 // Non-audition jobs may replace the editor. A second edit during the
 // render would otherwise vanish when we install the returned take.
 $('#edits').inert=state&&!quiet
 $('#finisherHost').inert=state
 $('#directionDesk').inert=state&&!quiet
 refreshMini();$('#status').hidden=!state;$('#generate').disabled=state||!C
 if(state)keepAwake()
 else if(wake){wake.release().catch(()=>{});wake=null}
  if(state){
   ++opening
   $('#alert').hidden=true;samplePlayer.pause();pauseInputs()
   if(!quiet){player.pause();window.scrollTo(0,0)}
   progress('Preparing the studio',.01)
  }
}
function idleWorkerError(event){
 if(worker&&event.currentTarget===worker){worker.terminate();worker=null}
}
async function request(data){
 if(busy)throw Error('Wait for the current render or cancel it first.')
 const usesMemory=['compose','rate','study','lesson'].includes(data.action)||data.edit?.reroll
 if(usesMemory&&readMemory()&&(data.action==='study'||data.action==='lesson'||data.study))throw Error(changedStudies)
 if(!C&&['inspect','render','compose','guide','compare'].includes(data.action))
  throw Error('Beat Maker needs the instrument list. Check Create to retry. Your current song is still here.')
 if($('#write').hidden&&['render','compose','compare','master','recording','stems'].includes(data.action))releaseWriting()
 work(true,['rate','listen','audition','guide','finisher_ab','study','lesson'].includes(data.action)||!!data.checkDirection||!!data.checkMix||!!data.checkLyrics)
 if(usesMemory)data.memory=memory
 try{
  // Claim the job before decoding either recording. A second tap must
  // not start another decode or send an older phrase to a new worker.
   const cancelled=new Promise((_,reject)=>{cancelJob=()=>reject(new DOMException('Render cancelled.','AbortError'))})
  if(data.action==='guide'||(data.action==='compose'&&!data.study)){
   if(clip||pads.length)progress('Reading your recording',.02)
   Object.assign(data,await Promise.race([phraseData(),cancelled]))
  }
  if(!worker&&cacheReady){
   await Promise.race([cacheReady,cancelled,new Promise(resolve=>setTimeout(resolve,4000))])
  }
  return await new Promise((ok,no)=>{
   worker??=new Worker('worker.js')
   const active=worker
   cancelJob=()=>{worker?.terminate();worker=null;no(new DOMException('Render cancelled. Your previous take is still available.','AbortError'))}
   worker.onmessageerror=worker.onerror=e=>{
    if(worker!==active)return
    active.terminate();worker=null;no(Error(e.message||'The audio engine stopped. Retry a shorter section.'))
   }
   worker.onmessage=({data:m})=>{
     if(worker!==active)return
     if(m.message)progress(m.message,m.progress)
     if(m.error){
      // A failed first download can leave an incomplete WebAssembly
      // runtime. Drop it, but keep the current session and previous audio.
      if(m.restart){worker.terminate();worker=null}
      no(Error(m.error))
      return
     }
     if(m.result){
      if(m.result.memory){
       // A different tab may have removed or imported studies while the worker was busy.
       if(readMemory()){
        if(data.action==='study'||data.action==='rate'||data.action==='lesson')return no(Error(changedStudies))
        toast('Beat memory changed in another window. History was left unchanged.')
       }else if(!updateMemory(m.result.memory,m.result.studyCards)){
        if(data.action!=='compose')return no(Error('Beat memory could not be saved. Check browser storage and try again.'))
        toast('Beat ready. History could not be saved on this device.')
       }
      }
      ok(m.result)
     }
   }
   worker.postMessage(data,[data.audio,data.drumAudio].filter(Boolean))
  })
 }finally{
  // Resolve/reject handlers can keep the completed WAV or ZIP alive for
  // the lifetime of an idle worker. Keep only a handler for late failures.
  if(worker){
   worker.onmessage=null
   worker.onmessageerror=worker.onerror=idleWorkerError
  }
  work(false);cancelJob=null
 }
}
$('#cancel').onclick=()=>cancelJob?.()
const audition=guard(async (data,current)=>{
 if(busy)return
 player.pause()
 const {bytes}=await request(data)
 // A quiet render leaves the request, phrase selector and transport live.
 if(current&&(!current()||!player.paused))return
 if(auditionUrl)URL.revokeObjectURL(auditionUrl)
 samplePlayer.dataset.phrase=data.listenMix?'yes':data.checkDirection?'edit':''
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
function bandClock(active){
 for(const key of ['bpm','swing']){
  if(!(key in inherited))continue
  const reset=key==='bpm'?'':String(C.defaults[key])
  if(val(key)===(active?inherited[key]:reset))setField(key,active?reset:inherited[key])
 }
}
function countryControls(){
 const field=$('#country_feel')
 if(!field)return
 const country=val('style')==='country'
 const show=country&&val('density')!=='original'&&!val('themeId')&&!clip&&!pads.length
 field.parentElement.hidden=!show
 if(!show&&field.value!=='auto'){
  field.value='auto'
  bandClock(false)
 }
 $('#flow').parentElement.hidden=country
 $('#direction').disabled=field.value!=='auto'
}
function metadata(){
 countryControls()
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
 const feel=val('country_feel')
 const range=C.countryTempos?.[feel]?.join('–')
 $('#bpm').placeholder=range?'Auto '+range:'Auto'
 const bpm=tempo?tempo+' BPM':range?range+' BPM':'Auto tempo'
 const genre=feel&&feel!=='auto'?C.countryFeels[feel]:C.styles[val('style')||theme?.style]
 $('#meta').replaceChildren(el('span',genre||'Auto genre'),el('span',bpm+'  ·  '+(val('mood')?pretty(val('mood')):'Auto mood')))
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
 clearStudy()
 resetSinger()
 clearTheme()
 $('#preset').value=i
 $('#country_feel').value='auto'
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
function releaseStartupPreset(){
 // The opening record is a suggestion. Preserve any controls the artist
 // has touched, and never clear an explicitly chosen preset or edited idea.
 if(!initialPreset||val('preset')!=='0'||val('idea')!==C.presets[0].idea)return
 initialPreset=false
 for(const [id,original] of Object.entries(inherited))if(val(id)===original)setField(id,C.defaults[id])
 inherited={}
 $('#preset').value=''
 $('#idea').value=''
}
function selectTheme(){
 if(val('themeId'))clearStudy()
 const theme=C.songbook.find(s=>s.id===val('themeId'))
 if(!theme){clearTheme();metadata();return}
 if(clip||pads.length||rec||micPending){
  clearTheme()
  metadata()
  return toast('Finish and reset your recording or taps before choosing a Songbook theme.')
 }
 if(val('source')==='reference'){$('#source').value='replay';captureFields()}
 resetSinger()
 releaseStartupPreset()
 $('#themeMode').parentElement.hidden=false
 $('#themeNote').textContent=theme.composer+' · '+theme.year+' · '+theme.bars+' bars. Auto uses '+theme.key+' at '+theme.bpm+' BPM. Choose any genre above.'
 metadata()
}
let initialPreset=true
if('serviceWorker' in navigator){
 cacheReady=navigator.serviceWorker.register('./sw.js').then(()=>navigator.serviceWorker.ready)
   .catch(()=>toast('Offline mode needs HTTPS.'))
}
async function init(){
 const retry=$('#retryCatalog'),hint=$('#catalogState p')
 retry.hidden=true
 hint.textContent='Loading instruments…'
 try{
  const response=await fetch('catalog.json')
  if(!response.ok)throw Error('Catalog unavailable')
  const data=await response.json()
  const list=['creators','presets','songbook','moods','scales','ideas','sketchBars']
  const maps=['styles','themeModes','defaults','melodic','kits','flows','countryFeels','density','forms','clipPlayers']
  if(!list.every(k=>Array.isArray(data?.[k]))||!data.presets.length||
     !maps.every(k=>data[k]&&typeof data[k]==='object'&&!Array.isArray(data[k]))||
     ![0,1].every(i=>Array.isArray(data.sketchBars[i]))||!data.creators.every(Array.isArray))
    throw Error('Incomplete instrument list')
  C=data
 }catch{
  hint.textContent='Instruments unavailable. Retry when connected. Library and Lyrics still work.'
  retry.hidden=false
  return
 }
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
 const feel=control('#primary','country_feel','Country feel',C.countryFeels,'auto')
 feel.parentElement.classList.add('wide')
 feel.onchange=()=>{
  bandClock(feel.value!=='auto')
  metadata()
 }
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
 const cue=$('#addCue')
 const cueLine=()=>{$('#cueLine').hidden=!C.cues||val('director')==='classic'}
 for(const [name,lines] of Object.entries(C.cues||{})){
  const group=document.createElement('optgroup')
  group.label=name
  for(const line of lines)group.append(new Option(line,line))
  cue.append(group)
 }
 $('#director').addEventListener('change',cueLine)
 $('#studyChoice').addEventListener('change',cueLine)
 cueLine()
 cue.onchange=()=>{
  const text=cue.value
  cue.selectedIndex=0
  if(!text||val('director')==='classic')return
  if(idea.value.toLowerCase().includes(text.toLowerCase()))return
  const tail=idea.value.trimEnd()
  const join=!tail?'':/[.,!?]$/.test(tail)?' ':'. '
  replaceIdea=false
  idea.setRangeText(join+text+'.',idea.value.length,idea.value.length,'end')
  idea.dispatchEvent(new Event('input',{bubbles:true}))
  idea.scrollTop=idea.scrollHeight
 }
 idea.onbeforeinput=()=>replaceIdea=idea.selectionStart===0&&idea.selectionEnd===idea.value.length
 idea.oninput=()=>{
  $('#preset').value=''
  if(replaceIdea||!idea.value.trim()){
   resetSinger()
   for(const [id,original] of Object.entries(inherited))if(val(id)===original)setField(id,C.defaults[id])
   inherited={}
  }
  replaceIdea=false
 }
 $('#compose').oninput=e=>{
  const id=e.target.id
  if(id==='bpm'||id==='swing')delete inherited[id]
  if(id==='style'&&initialPreset&&val('style')!==C.presets[0].style)releaseStartupPreset()
  checkSingerRetry()
  metadata()
 }
 for(const field of ['#idea','#bpm'])$(field).addEventListener('input',resetGuide)
 preset('');preset('0');initialPreset=true
 $('#generate').disabled=busy
 $('#voice option[value=off]')?.remove()
 $('#layers').append($('#voice').parentElement,$('#environment').parentElement)
 resetLayers()
 $('#catalogState').hidden=true
 $('.hero').inert=$('#compose').inert=false
 if(!$('#make').hidden)repaint()
}
show('make')
$('#retryCatalog').onclick=guard(init)
init().catch(error)
function values(){
 checkSingerRetry()
 const options={director:val('director')||'auto'}
 if(val('themeId'))Object.assign(options,{theme_id:val('themeId'),theme_mode:val('themeMode')})
 for(const k of ['idea','flow','style','mood','emotion','arc','length','scale','density','environment','progression','chord_rhythm','palette','direction'])if(val(k))options[k]=val(k)
 if(options.style==='country')options.flow='auto'
 if(!$('#country_feel').parentElement.hidden&&val('country_feel')!=='auto'){
  options.country_feel=val('country_feel')
  delete options.direction
 }
 for(const k of ['root','bpm','seed'])if(val(k)!=='')options[k]=+val(k)
 for(const k of ['glide','humanize','drive','swing','energy'])if(+val(k)>=0&&!(k==='energy'&&+val(k)===100))options[k==='drive'?'bass_drive':k]=+val(k)/100
 options.vocal_pocket=$('#pocket').checked
 const sounds={}
 for(const [k,s] of Object.entries({kit:'drums',lead:'melody',harmony:'chords',low:'bass',reply:'counter'}))if(val(k))sounds[s]=val(k)
 if(Object.keys(sounds).length)options.sounds=sounds
 const edit={}
 for(const k of ['bass','fills'])if(val(k)&&val(k)!=='auto')edit[k]=val(k)
 options.beat_vocals=vocals.checked
 const spec=val('preset')!==''&&C.presets[+val('preset')]
 if(vocals.checked&&spec?.vocalIdea&&options.idea===spec.idea&&!val('voice'))options.idea=spec.vocalIdea
 options.environment=atmosphere.checked?val('environment')||'rain':'off'
 if(vocals.checked&&val('voice'))edit.voice=val('voice')
 return {options,edit,brief:singerBrief()}
}
const vocals=$('#beatVocals'),atmosphere=$('#atmosphere')
let singerRetry
function singerBrief(){
 // Text and themes already reset singing on replacement. A blank idea
 // needs a specific seed or the same captured phrase to count as a retry.
 if(val('idea').trim()||val('themeId'))return true
 const capture=clip||pads.length?phraseRevision:null
 if(val('seed')===''&&capture===null)return false
 const band=val('style')==='country'?val('country_feel'):null
 return JSON.stringify([val('seed'),val('style'),val('mood'),band,capture])
}
function checkSingerRetry(){
 if(singerRetry&&singerRetry!==singerBrief())resetSinger()
}
function showLayers(){
 if(!C||!$('#voice'))return
 $('#singerHint').hidden=!vocals.checked
 $('#layers').hidden=!vocals.checked&&!atmosphere.checked
 $('#voice').parentElement.hidden=!vocals.checked
 $('#environment').parentElement.hidden=!atmosphere.checked
 for(const id of ['lead','harmony','reply']){
  const select=$('#'+id)
  for(const option of select.options)if(C.vocalSounds?.includes(option.value))option.disabled=!vocals.checked
  if(!vocals.checked&&C.vocalSounds?.includes(select.value)){select.value='';select.onchange()}
 }
}
function resetLayers(brief=false){
 if(!brief||brief!==singerBrief())resetSinger()
 singerRetry=vocals.checked&&brief
 atmosphere.checked=false
 showLayers()
}
vocals.onchange=()=>{singerRetry=false;showLayers()}
atmosphere.onchange=showLayers
const submit=guard(async()=>{
 if(rec||micPending)return toast('Finish recording before generating a beat.')
 if(!busy&&C&&!leaveEditor())return
 const {brief,...input}=values()
 if(val('studyChoice')){
  const {number,expected}=selectedStudy()
  if(!expected)throw Error(changedStudies)
  input.study=number
  input.studyExpected=expected
  input.studyPlayers=$('#studyPlayers').checked
 }
 const data=await request({action:'compose',...input,takes:$('#takes').checked,part:'Hook'})
 resetLayers(brief)
 attachWriting(takeTitle(data.takes[0].plan),data.takes[0].plan.bpm)
 history=[];playResult(data,0,'Hook')
})
$('#compose').onsubmit=e=>{e.preventDefault();submit()}
function takeTitle(p){return p.title||C?.styles[p.style]||'SIB beat'}
function transport(blob,title,detail,tag,loop,resume){
 const old=player.src
 player.pause();samplePlayer.pause();pauseInputs()
 session.playback=blob
 session.position=resume?.position||0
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
function hasEditor(info){
 return Array.isArray(info?.passages)&&Array.isArray(info.parts)&&Array.isArray(info.markers)
}
function playResult(data,index,part,group,resume,roomTake=Symbol()){
 const info=data.takes[data.clips?index:0],p=info.plan,takes=group||data.takes
 takes[index]=info
 // A render reports the passage actually printed. A cached WAV may predate
 // the current passage names. Never substitute the first passage's timing.
 part=data.part||part||''
 // Editor callbacks need passage names, not the source bytes copied to audio.
 const {clips,shared,takeMeters}=data,mode=clips?resume?.mode||'stereo':'stereo'
 const audio=new Blob([clips?clips.stereo[index]:data.bytes],{type:'audio/wav'})
 const title=takeTitle(p)
 const meter=takeMeters?.[index]??data.finisher??info.cachedMeter
 // Keep edits to a matched audition at the same listening level. This is
 // preview state only. Full renders, exports and the plan have no trim.
 const previewLufs=part==='full'?undefined:(takeMeters?.[index]?.lufs??data.previewLufs??info.previewLufs)
 session={name:title,audio,info,takes,index,part,clips,mode,shared,meter,previewLufs,roomTake,
  finisherOpen:!!(session?.finisherOpen&&(session.takes===takes||resume?.stay))}
 function switchTo(i){
  if(busy||session?.takes!==takes||i===index)return
  if(!clips)return rerender({},part,i)
  if(!leaveEditor())return
  ++opening // A pending file read must not replace the newly selected take.
  playResult({clips,takes,shared,takeMeters},i,part,takes,
   {position:player.currentTime,paused:player.paused,mode:session.mode,loop:player.loop,stay:true})
 }
 const holder=$('#takeTabs');holder.replaceChildren()
 const labels=takes.map(({plan})=>plan.style==='country'&&C.countryTakeLabels?.[plan.playing?.country])
 const mixed=labels.every(Boolean)&&new Set(labels).size>1
 if(takes.length>1)takes.forEach((t,i)=>{
   const b=btn(t.plan.take||'Take '+(i+1),()=>switchTo(i))
   if(mixed){
     b.classList.add('bandTake')
     b.setAttribute('aria-label',b.textContent+' · '+C.countryFeels[t.plan.playing.country])
     b.append(el('span',labels[i]))
   }
   b.setAttribute('aria-pressed',index===i);holder.append(b)
 })
 const monitors=$('#monitor');monitors.replaceChildren()
 if(clips)for(const [id,text] of Object.entries(C.monitors)){
  const b=btn(text,()=>{
   if(busy||session?.info!==info||session.mode===id)return
   // Monitoring changes only playback. Leave pending notes, mixer controls
   // and the stereo WAV used by Save and Share on the current take.
   session.mode=id
   session.finisherMonitor?.(id)
   for(const button of monitors.children)button.setAttribute('aria-pressed',button===b)
   transport(monitorAudio(id),session.name,detail,tag,player.loop,
    {position:player.currentTime,paused:player.paused,stay:true})
  })
  b.setAttribute('aria-pressed',mode===id);monitors.append(b)
 }
 else if(takes.length===3)monitors.append(btn('Compare four bars',()=>compareTakes(part==='full'?'Hook':part)))
 const monitorAudio=id=>id==='stereo'?audio:new Blob([clips[id][index]],{type:'audio/wav'})
 const bar=info.passages.includes(part)?info.passageBars?.[part]:undefined
 const timed=Number.isInteger(bar)&&bar>=0&&Number.isFinite(+p.bpm)&&p.bpm>0
 window.SIBWriter.setBeatMap(info.flow,title,timed?{bar,part}:null,roomTake)
 const range=timed?'BARS '+(bar+1)+'–'+(bar+4):'4 BARS'
 const tag=part==='full'?'FULL MIX':(Number.isFinite(previewLufs)?'MATCHED · ':'')+range+(part?'  /  '+part.toUpperCase():'')
 player.dataset.songOffset=part==='full'?'0':timed?String(bar*240/p.bpm):'unknown'
 const band=p.style==='country'&&C.countryFeels[p.playing?.country]
 const detail=[band||C.styles[p.style],p.bpm+' BPM',keys[p.root]+' '+p.scale].join(' · ')
 const loop=resume?.loop??(part!=='full'||p.length.startsWith('loop')&&!p.custom_sections)
 transport(monitorAudio(mode),title,detail,tag,loop,resume)
 showDirector(p)
 renderFinisherCard(info,meter,part,index,audio,detail,tag)
 session.hasPending=editor(info,C,(ops,section=part,notice)=>rerender(ops,section,index,true,notice),
   section=>section===part?$('#restart').click():shared?.includes(section)?compareTakes(section):rerender({},section),part,history.length?undo:null,
   req=>audition({plan:p,action:'listen',...req}),guard(async (liked,focus)=>{
    const answer=await request({action:'rate',plan:p,liked,focus})
    toast(focus==='mix'?(liked?'Mix learned for this genre':'Mix preference cleared'):(liked?'More':'Less')+' like this · '+(C.ratingFocus?.[focus]||'Whole beat'))
    return answer
   }),takes,guard(async()=>{
    if(session?.info!==info||busy)return
    if(session.hasPending?.())return toast('Apply or undo pending changes before studying this beat.')
    return saveStudies('take',p)
   }),learnTakes)
}
let moveMap=null
function phraseMap(map,source,owner,clear){
 const rows=[['Drums','#5ca2ff',13],['Bass','#aa85ff',5],['Chords','#ffc078',8],['Lead','#37dbbd',5],['Reply','#fc82ba',4]]
 const size=map.levels.length,phrases=map.phrases
 const length=bar=>[1,2,3].includes(map.short?.[bar])?map.short[bar]:4
 const box=el('div',null,'phraseMap'),names=el('div'),field=el('div')
 field.tabIndex=0;field.id='phraseChart'
 field.setAttribute('role','slider');field.setAttribute('aria-label','Choose a phrase by instrument activity')
 field.setAttribute('aria-valuemin','1');field.setAttribute('aria-valuemax',String(phrases.length))
 field.title='Tap a phrase or use the arrow keys. A brighter stripe means more notes.'
 const display=el('canvas')
 display.width=Math.max(680,size*4);display.height=200
 display.setAttribute('aria-hidden','true')
 const ctx=display.getContext('2d'),step=display.width/size
 rows.forEach(([title,color,peak],j)=>{
  names.append(el('span',title))
  ctx.fillStyle=color;ctx.globalAlpha=.1;ctx.fillRect(0,40*j+5,display.width,30)
  map.levels.forEach((v,i)=>{
   if(!(v[j]>0))return
   ctx.globalAlpha=Math.min(.98,.36+.61*v[j]/peak)
   ctx.fillRect(Math.round(i*step),40*j+5,Math.round((i+1)*step)-Math.round(i*step)-Number(step>=6)*2,30)
  })
 })
 const marker=el('i'),head=el('b')
 head.hidden=true
 field.append(display,marker,head)
 box.append(names,field)
 let index=0
 function sync(){
  const phrase=phrases.find(([name])=>name===source.value)
  const bar=phrase?.[1]??owner.info.passageBars?.[source.value]??0
  index=phrases.reduce((n,p,i)=>Math.abs(p[1]-bar)<Math.abs(phrases[n][1]-bar)?i:n,0)
  field.setAttribute('aria-valuenow',String(index+1));field.setAttribute('aria-valuetext',phrases[index][0])
  marker.style.width=(100*length(bar)/size)+'%'
  marker.style.left=(100*bar/size)+'%'
 }
 function pick(i){
  source.value=phrases[Math.min(phrases.length-1,Math.max(0,i))][0]
  source.dispatchEvent(new Event('change'))
 }
 field.onclick=event=>{
  const rect=field.getBoundingClientRect()
  const bar=(event.clientX-rect.x)*size/Math.max(1,rect.width)
  pick(phrases.reduce((n,p,i)=>Math.abs(p[1]+length(p[1])/2-bar)<Math.abs(phrases[n][1]+length(phrases[n][1])/2-bar)?i:n,0))
 }
 field.onkeydown=e=>{
  const key={Home:0,End:phrases.length-1,ArrowLeft:index-1,ArrowRight:index+1,ArrowDown:index-1,ArrowUp:index+1}[e.key]
  if(Number.isInteger(key)){e.preventDefault();pick(key)}
 }
 source.onchange=()=>{samplePlayer.pause();clear();sync()}
 moveMap=()=>{
  if(session!==owner||!$('#directorReport').open||!owner.info)return
  const first=owner.part==='full'?0:owner.info.passageBars?.[owner.part]
  if(!Number.isInteger(first))return
  const at=first+player.currentTime*owner.info.plan.bpm/240
  head.hidden=at>=size
  head.style.left=(100*at/size)+'%'
 }
 sync();moveMap()
 return box
}
function directionDesk(plan,advice){
 moveMap=null
 const host=$('#directionDesk')
 host.replaceChildren()
 if(!plan||!C||!session?.info||!hasEditor(session.info))return
 // Save to Library gives the same take a new title and plan object.
 // A new take or a render replaces the session or the loaded info.
 const owner=session,sourceInfo=owner.info
 const active=()=>session===owner&&owner.info===sourceInfo
 const ideas=el('div',null,'directionIdeas')
 const feedback=el('p',(advice?.observations||[]).join(' '),'readout')
 const actions=el('div',null,'row directionActs')
 const input=Object.assign(el('input'),{maxLength:180,placeholder:'Bring my melody forward',type:'text',autocomplete:'off',enterKeyHint:'done'})
 input.id='directionEdit'
 const hint=el('p','Try “less busy drums in verse 1 and lift the last hook”. Combine up to three edits and undo them together. Only applied edits are saved.')
 const field=label('Edit this beat',input)
 const check=btn('Check edit',()=>review(input.value.trim()))
 const dismiss=btn('Dismiss',()=>clear(),'text')
 const eligible=()=>{
  if(!draft?.room||draft.room.current())return true
  expired()
  return false
 }
 owner.checkLyricReview=eligible
 const ready=()=>active()&&!busy&&draft&&eligible()&&input.value.trim()===draft.entry
 function preview(query){
  const turn=version
  return audition({action:'audition',plan:draft?.room?sourceInfo.plan:plan,...query},()=>active()&&turn===version&&(!query.checkDirection||ready()))
 }
 const hear=btn('Hear before + after',()=>{
  if(!ready())return
  if(!samplePlayer.paused){samplePlayer.pause();return}
  return preview({checkDirection:draft.text})
 })
 hear.id='hearDirection'
 const apply=btn('Apply',()=>{
  if(!ready())return
  const current=owner.part,first=Number(draft.first),start=owner.info.passageBars?.[current]
  const same=current==='full'||(Number.isInteger(start)&&first>=start&&first<start+4)
  const target=same?current:draft.part
  samplePlayer.pause()
  const chosen=draft
  return rerender({directionEdit:draft.text},target||'full',owner.index,true,draft.label,
    chosen.room?()=>chosen===draft&&ready():undefined)
 },'main')
 apply.id='acceptDirection';check.id='reviewDirection'
 const note=el('div',null,'directionCheck')
 note.setAttribute('role','status')
 let draft=null,version=0
 const clear=()=>{
  if(samplePlayer.dataset.phrase)samplePlayer.pause()
  if(draft?.room&&!input.value)input.value=draft.prior
  ++version;draft=null;note.replaceChildren()
  hear.hidden=apply.hidden=dismiss.hidden=true
  check.disabled=!input.value.trim()||!active()
 }
 function expired(){
  clear()
  note.textContent='Lyrics, take or pending edits changed. Check lyrics again.'
 }
 input.oninput=clear
 input.onkeydown=e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();check.click()}}
 async function review(text,passage='',room=null){
  if(!active()||busy||(!text&&!passage))return
  if(!passage)input.value=text
  clear();input.blur()
  const turn=version
  check.disabled=true
  note.textContent=room?'Checking tapped line starts…':passage?'Checking this phrase with the current mix…':'Checking the score…'
  try{
   const query=room?{checkLyrics:passage,lyricTaps:room.data}:passage?{checkMix:passage}:{checkDirection:text}
   const {proposal}=await request({action:'inspect',plan:room?sourceInfo.plan:plan,...query})
   if(!active()||turn!==version)return
   if(room&&!room.current())return expired()
   const prior=input.value
   if(passage){
    if(owner.hasPending?.())proposal.detail+=' This checks the last render. Unapplied edits stay in the editor.'
    if(!proposal.request){note.textContent=proposal.detail;return}
    // Keep generated gain commands out of the editable field. Rechecking
    // one as free text would silently bypass its take and timing checks.
    text=proposal.request;input.value=room?'':text
   }
   draft={...proposal,text,room,prior,entry:input.value.trim()}
   note.replaceChildren(el('strong',proposal.label),el('small',proposal.detail+' Listen to the phrase, then the same passage with the edit.'))
   hear.hidden=apply.hidden=dismiss.hidden=false
   actions.scrollIntoView({block:'nearest'})
  }catch(e){
   if(active()&&turn===version)note.textContent=e.name==='AbortError'?'Check cancelled.':e.message
  }finally{if(active()&&turn===version)check.disabled=!input.value.trim()}
 }
 const mix=el('div',null,'directionMix')
 const map=advice?.map
 const chart=Array.isArray(map?.levels)&&map.levels.length>0&&map.levels.length<=256&&
     map.levels.every(r=>Array.isArray(r)&&r.length===5)&&Array.isArray(map.phrases)&&map.phrases.length>0&&
     map.phrases.length<=256&&map.phrases.every(r=>Array.isArray(r)&&typeof r[0]==='string'&&Number.isInteger(r[1]))
 const passages=owner.info.passages.filter(name=>typeof name==='string')
 if(chart)passages.push(...map.phrases.map(r=>r[0]))
 if(passages.length){
  const current=passages.includes(owner.part)?owner.part:passages.includes('Hook')?'Hook':passages[0]
  const source=select('mixPassage',Object.fromEntries(passages.map(name=>[name,name])),current)
  source.setAttribute('aria-label','Phrase to check for instrument overlap')
  source.onchange=clear
  const listen=btn('Check mix',()=>review('',source.value))
  listen.id='checkMix'
  const lyrics=btn('Check lyrics',()=>{
   if(!active()||busy)return
   if(owner.hasPending?.())return toast('Apply or undo pending beat edits first.')
   const take=sourceInfo.plan,passage=source.value,turn=version
   let taps
   try{taps=window.SIBWriter.lyricRoom(owner.roomTake,take.bpm)}
   catch(e){
    clear()
    note.replaceChildren(el('p',e.message),btn('Open Write',()=>show('write'),'text'))
    note.scrollIntoView({block:'nearest'})
    return
   }
   const current=()=>active()&&owner.takes?.[owner.index]===sourceInfo&&sourceInfo.plan===take&&
     source.value===passage&&!owner.hasPending?.()&&taps.current()
   const {rows,map:flow}=taps.data
   const bar=startBar(passage)
   if(!Number.isInteger(bar)||bar<0||bar>=flow.bars.length)return toast('Choose a timed passage on this take.')
   const width=[1,2,3].includes(map?.short?.[bar])?map.short[bar]:4
   const when=([,t])=>t.toFixed(2)+' s'
   const range=when(rows[0])+(rows.length>1?' – '+when(rows.at(-1)):'')
   sheet('Check lyrics',
    el('strong',owner.name+' · Take '+(owner.index+1)+(take.take?' · '+take.take:'')),
    el('p',passage+' · bars '+(bar+1)+'–'+Math.min(bar+width,flow.bars.length)+' of '+flow.bars.length+
      ' · '+take.bpm+' BPM · 4/4 · bar 1 at 0:00'),
    el('p',taps.title+' · '+rows.length+(rows.length===1?' tap':' taps')+' · '+range+(taps.imported?' · Includes imported taps.':'')),
    el('p','Were these line starts timed from the beginning of this take? This checks the score only. You can hear a change before applying it.'),
    btn('Cancel',close),btn('Check this take',()=>{
     close()
     if(turn!==version||!active())return
     if(!current())return expired()
     return review('',passage,{data:taps.data,current})
    },'main'))
  })
  const startBar=name=>(chart?map.phrases.find(p=>p[0]===name)?.[1]:undefined)??sourceInfo.passageBars?.[name]
  owner.openLyricCheck=bar=>{
   if(!active())return
   const covers=name=>{
    const start=startBar(name)
    return bar>=start&&bar<start+(map?.short?.[start]||4)
   }
   if(!covers(source.value)){
    const name=passages.find(covers)
    if(name){source.value=name;source.onchange()}
   }
   lyrics.scrollIntoView({block:'center'})
   lyrics.click()
  }
  lyrics.id='checkLyrics'
  lyrics.setAttribute('style','grid-column:1/-1')
  const play=btn('Listen',()=>{
   if(busy||!active())return
   if(!samplePlayer.paused){samplePlayer.pause();return}
   return preview({listenMix:source.value})
  })
  play.id='hearPhrase'
  if(chart)mix.append(phraseMap(map,source,owner,clear))
  mix.append(source,play,listen,lyrics)
 }
 for(const item of (advice?.suggestions||[]).slice(0,4)){
  const button=btn('',()=>review(item.request))
  button.append(el('strong',item.label),el('small',item.reason))
  ideas.append(button)
 }
 clear()
 actions.append(check,hear,apply,dismiss)
 if(advice?.history?.length||plan.directions?.moves?.length){
  const log=el('details')
  log.append(el('summary',advice?.history?.length?'Directions · '+advice.history.length:'Directions'))
  for(const text of advice?.history||[])log.append(el('p',text))
  log.append(btn('Clear directions',()=>review('clear directions')))
  host.append(log,btn('Undo last direction',()=>review('undo last direction'),'text'))
 }
 host.append(feedback,ideas,mix,field,hint,note,actions)
}
function showDirector(plan){
 const report=$('#directorReport'),data=plan?.director
 const clean=s=>typeof s==='string'?s.trim().slice(0,320):''
 const notes=Array.isArray(data?.notes)?data.notes.slice(0,6).map(clean).filter(Boolean):[]
 const lines=[clean(data?.summary),...notes.map(note=>'• '+note)].filter(Boolean)
 $('#directorText').textContent=lines.join('\n')
 $('#directionNotes').hidden=!lines.length
 directionDesk(plan,session?.info?.suggestions)
 report.hidden=!lines.length&&!$('#directionDesk').childElementCount
 if(report.hidden)report.open=false
}
function leaveEditor(){
 if(session?.hasPending?.()&&!confirm('Discard unapplied changes to this take? Cancel to keep editing.'))return false
 $('#alert').hidden=true
 return true
}
const learnTakes=guard(async()=>{
 const owner=session
 if(busy||owner?.takes?.length!==3)return
 if(owner.hasPending?.())return toast('Apply or undo pending edits before comparing takes.')
 const message=(op,extra={})=>({action:'lesson',op,plans:owner.takes.map(t=>t.plan),...extra})
 const {form}=await request(message('preview'))
 if(owner!==session)return
 const picks={}
 const head=el('p','Pick the take you prefer for each part. Tap it again to skip. These differences guide future '+form.genre+' beats on this device. Fixed seeds and the current beat stay the same.')
 const commit=guard(async undo=>{
  if(busy)return
  close()
  if(session!==owner||owner.hasPending?.())throw Error('Your take changed. Compare the takes again.')
  const answer=await request(message(undo?'undo':'learn',{picks,expected:form}))
  toast((undo?'Last comparison undone':'Preferences learned')+(answer.hints?' · '+answer.hints:''))
 })
 const save=btn('Learn my picks',()=>commit(false),'main')
 save.id='savePicks'
 save.disabled=true
 const panels=form.rows.map(row=>{
  const box=el('div',null,'pickGroup')
  const detail=el('small','Skip this part')
  detail.setAttribute('aria-live','polite')
  const buttons=el('div',null,'row equal')
  buttons.setAttribute('role','group')
  buttons.setAttribute('aria-label',row.title)
  buttons.dataset.choice=row.key
  form.takes.forEach((name,i)=>{
   const choice=btn(name,()=>{
    if(picks[row.key]===i)delete picks[row.key]
    else picks[row.key]=i
    const current=picks[row.key]
    Array.from(buttons.children).forEach((b,j)=>b.setAttribute('aria-pressed',j===current))
    detail.textContent=row.choices[current]||'Skip this part'
    save.disabled=!Object.keys(picks).length
   })
   choice.setAttribute('aria-pressed',false)
   choice.setAttribute('aria-description',row.choices[i])
   buttons.append(choice)
  })
  box.append(el('strong',row.title),buttons,detail)
  return box
 })
 if(!panels.length)panels.push(el('p','No clear differences to learn. Try three new takes.'))
 const more=form.undo?[btn('Undo last comparison',()=>commit(true))]:[]
 sheet('Learn from takes',head,...panels,save,...more,btn('Cancel',close))
})
const compareTakes=guard(async part=>{
 if(!busy&&!leaveEditor())return
 const {takes,index,mode,roomTake}=session
 const result=await request({action:'compare',plans:takes.map(t=>t.plan),part})
 playResult(result,index,result.part,undefined,{mode},roomTake)
})
const rerender=guard(async(ops,part,index=session.index,edited=false,notice,stillCurrent)=>{
 const prev=session,plan=prev.takes[index].plan
 const position=player.currentTime,paused=player.paused,loop=player.loop
 const switching=notice||Object.hasOwn(ops,'beatVocals')
 if(!busy&&(!edited||switching)&&!leaveEditor())return
 const previewLufs=part===prev.part?prev.previewLufs:undefined
 const data=await request({action:'render',plan,part,edit:ops,previewLufs})
 if(stillCurrent&&!stillCurrent())return toast('Lyrics or take changed. Nothing applied.')
 const sameTake=index===prev.index&&prev.takes[index]===prev.info
 const levelOnly=edited&&sameTake&&ops.directionEdit&&Object.keys(ops).length===1&&
   sameLevelTake(prev.info,data.takes?.[0])
 const roomTake=sameTake&&(!edited||levelOnly)?prev.roomTake:undefined
 if(edited){history.push({index,plan,part:prev.part,previewLufs:prev.previewLufs,roomTake});if(history.length>10)history.shift()}
 const resume=(switching||index!==prev.index)&&(data.part||part)===prev.part
 playResult(data,index,part,prev.takes,resume?{position,paused,loop}:null,roomTake)
 if(notice&&session.finisherOpen&&ops.settings&&Object.keys(ops.settings).some(k=>k.startsWith('finisher_'))){
   $('#finisherHost').scrollIntoView({block:'nearest'})
 }
 if(switching){
   toast(notice||(ops.beatVocals?'Beat vocals on':'Beat vocals off'))
 }
})
// Keep verified lyric taps across level rides on this take only. Comparing the
// chart alone cannot distinguish takes that share the same rhythmic masks.
function sameLevelTake(before,after){
 if(!before?.flow||!after?.plan||!sameBeatPlan(before.flow,after.flow))return false
 const {directions:oldBook,...oldScore}=before.plan
 const {directions:newBook,...newScore}=after.plan
 if(!sameBeatPlan(oldScore,newScore))return false
 const a=oldBook?.moves||[],b=newBook?.moves||[]
 const [base,extended]=a.length<b.length?[a,b]:[b,a]
 return base.length<extended.length&&sameBeatPlan(base,extended.slice(0,base.length))&&
   extended.slice(base.length).every(move=>move.action==='level')
}
const undo=guard(async()=>{
 if(!busy&&!leaveEditor())return
 const entry=history.at(-1)
 const result=await request({action:'render',plan:entry.plan,part:entry.part,previewLufs:entry.previewLufs})
 const keep=entry.roomTake&&entry.roomTake===session.roomTake&&entry.index===session.index&&
   sameLevelTake(session.info,result.takes?.[0])
 history.pop();playResult(result,entry.index,entry.part,session.takes,undefined,keep?entry.roomTake:undefined)
})
player.onplay=player.onpause=player.onended=playbackState
function playbackState(){
 const playing=!player.paused&&!player.error&&!player.ended&&!!player.getAttribute('src')
 if(playing){samplePlayer.pause();pauseInputs()}
 document.body.classList.toggle('playing',playing)
 for(const b of all('#play,#miniPlay')){
  icon(b,playing?'pause':'play')
  b.setAttribute('aria-label',playing?'Pause':'Play')
 }
}
function refreshPlayback(){
 if(!session||document.hidden)return
 playbackState();update();refreshMini()
}
document.addEventListener('visibilitychange',refreshPlayback)
addEventListener('pageshow',refreshPlayback)
$('#miniPlay').onclick=()=>$('#play').click()
$('#miniShare').onclick=()=>$('#share').click()
player.ontimeupdate=player.onloadedmetadata=player.onseeked=()=>{
 if(session&&player.readyState&&!player.error)session.position=player.currentTime
 moveMap?.()
 update()
}
player.onerror=()=>{
 if(!session||!player.error)return
 playbackState()
 if(player.error.code===1||player.error.code===2)return error(Error('Playback was interrupted. Tap Play to retry.'))
 error(Error(session.info?'This browser could not play the mix. You can still save it or share the WAV.':'This browser could not play this file. Try WAV or AAC.'))
}
function resumePlayback(restart=false){
 if(!session)return
 if(restart)session.position=0
 // After an interruption an errored media element can reject play() until
 // its source is reloaded. Retry only on a tap, using the selected monitor.
 if(player.error||!player.getAttribute('src')){
  const old=player.src
  player.src=URL.createObjectURL(session.playback)
  if(old.startsWith('blob:'))URL.revokeObjectURL(old)
  if(session.position)player.currentTime=session.position
  $('#alert').hidden=true
 }else if(restart)player.currentTime=0
 return playAudio(player).catch(error)
}
$('#play').onclick=()=>player.paused||player.error||player.ended||!player.getAttribute('src')?resumePlayback():player.pause()
$('#restart').onclick=()=>resumePlayback(true)
$('#loop').onclick=()=>{player.loop=!player.loop;$('#loop').setAttribute('aria-pressed',player.loop)}
$('#seek').oninput=e=>{if(player.duration)player.currentTime=player.duration*+e.target.value/1000}

function renderFinisherCard(info,metrics,part,index,finishedAudio,detail,tag){
 const host=$('#finisherHost');if(!host)return
 host.replaceChildren()
 const p=info?.plan;if(!p)return
 const card=el('details','','finisher-card')
 // Old saved previews can lack a meter. Never present estimates as a measurement.
 const m=metrics||{active:(p.design?.studio_finisher===1||!!p.finisher?.profile)&&p.finisher?.profile!=='off',
  profile:p.finisher?.profile||'auto',resolvedLabel:'By genre',autoMix:p.design?.mix_pass===1,
  chorusBloom:p.finisher?.chorus_bloom??true,unmask:p.finisher?.unmask??true,bands:[]}
 card.open=!!session.finisherOpen
 card.ontoggle=()=>{if(session?.info===info)session.finisherOpen=card.open}
 const sum=el('summary')
 icon(sum,'spark')
 const sumTitle=el('span','Studio Finisher · '+(m.active?(m.profile==='auto'?'Auto ('+m.resolvedLabel+')':m.resolvedLabel):'Bypassed'))
 const pill=el('span',m.lufs>-55?m.lufs.toFixed(1)+' LUFS':'—','finisher-pill')
 sum.append(sumTitle,pill)
 card.append(sum)

 const body=el('div')
 const desc=el('p',m.description||'Choose a mastering profile and compare the finished mix with the original.')
 const rides=el('p','','mix-rides')
 rides.setAttribute('aria-live','polite')
 const scope=el('div',part==='full'?'Full mix':Number.isFinite(session.previewLufs)?
   'Level-matched preview · 4 bars':'Preview · 4 bars','meter-scope')
 body.append(scope,desc,rides)

 // A Library preview may predate the mix meter or a renamed passage.
 // Only compare audio for the same passage, at its measured playback level.
 const known=part==='full'||player.dataset.songOffset!=='unknown'
 const measured=Number.isFinite(m.lufs)
 const compareLabel=known?(measured?'Hear before':'Refresh mix'):'Section unavailable'
 let abRaw=false,rawBlob=null,rawMetrics=null
 const abBtn=btn(compareLabel,guard(async()=>{
  if(!m.active||busy||!known||session?.info!==info||session.mode!=='stereo')return
  if(!measured)return rerender({},part,index,false,'Mix refreshed')
  if(!abRaw){
   if(!rawBlob){
    const res=await request({action:'finisher_ab',plan:info.plan,part,matchLufs:m.lufs})
    if(session?.info!==info||session.mode!=='stereo')return
    if(res.part!==part)return toast('Render a fresh mix to compare this section.')
    rawBlob=new Blob([res.bytes],{type:'audio/wav'})
    rawMetrics=res.finisher||m
   }
   abRaw=true
   card.classList.add('is-raw')
   abBtn.textContent='Hear finished'
   abBtn.setAttribute('aria-pressed','true')
   paintTelemetry(rawMetrics)
   transport(rawBlob,session.name,detail,tag+' · BEFORE',player.loop,{position:player.currentTime,paused:player.paused,stay:true})
  }else{
   abRaw=false
   card.classList.remove('is-raw')
   abBtn.textContent='Hear before'
   abBtn.setAttribute('aria-pressed','false')
   paintTelemetry(m)
   transport(finishedAudio,session.name,detail,tag,player.loop,{position:player.currentTime,paused:player.paused,stay:true})
  }
 }),'finisher-ab')
 session.finisherMonitor=mode=>{
  abRaw=false
  card.classList.remove('is-raw')
  abBtn.disabled=!m.active||!known||mode!=='stereo'
  abBtn.textContent=mode==='stereo'?compareLabel:'Stereo to compare'
  abBtn.setAttribute('aria-pressed','false')
  paintTelemetry(m)
 }

 const bypassBtn=btn(m.active?'Bypass':'Enable Auto',()=>rerender({settings:{finisher_profile:m.active?'off':'auto'}},part,index,true,m.active?'Studio Finisher bypassed':'Studio Finisher enabled'))
 const topRow=el('div','','row equal');topRow.append(abBtn,bypassBtn);body.append(topRow)

 const specs=[['auto','Auto','Match genre'],...Object.entries(C?.finisherProfiles||{}).map(
  ([key,profile])=>[key,profile.label,profile.lufs.toFixed(1)+' LUFS target'])]
 const grid=el('div','','finisher-grid')
 for(const [key,name,sub] of specs){
  const b=btn('',()=>rerender({settings:{finisher_profile:key}},part,index,true,'Studio Finisher · '+name),'finisher-prof')
  b.append(el('strong',name),el('small',sub))
  b.setAttribute('aria-pressed',String(m.active&&m.profile===key))
  grid.append(b)
 }
 body.append(grid)

 const metricsBox=el('div','','finisher-metrics')
 const specBox=el('div','','finisher-spec')
 body.append(metricsBox,specBox)

 function paintTelemetry(d){
  if(!d)return
  pill.textContent=(abRaw?'Before · ':'')+(d.lufs>-55?d.lufs.toFixed(1)+' LUFS':'—')
  desc.textContent=abRaw?'Studio Finisher is off for this preview. Saved audio stays finished.':
   m.active?(m.description||'Compare the original and the finished mix.'):'Studio Finisher is bypassed.'
  rides.textContent=abRaw||!m.active||!m.autoMix||!m.unmask?'':!metrics?'Render this beat to measure its mix.':
   m.stemMoves?.length?'Peak gain changes · '+m.stemMoves.join(' · '):'Auto mix found no level changes to make.'
  rides.hidden=!rides.textContent
  metricsBox.hidden=specBox.hidden=!Number.isFinite(d.lufs)
  if(metricsBox.hidden)return
  metricsBox.replaceChildren()
  const stats=[
   ['Loudness',d.lufs>-55?d.lufs.toFixed(1):'—','LUFS'],
   ['True Peak',d.truePeakDb>-55?d.truePeakDb.toFixed(1):'—','dBTP'],
   ['Punch',d.crestDb?d.crestDb.toFixed(1):'—','dB crest'],
   ['Width',(d.stereoWidth??0)+'%','Corr '+(d.correlation>=0?'+':'')+(d.correlation??0).toFixed(2)]
  ]
  for(const [k,v,s] of stats){
   const box=el('div','','finisher-stat')
   box.append(el('span',k),el('strong',v),el('small',s))
   metricsBox.append(box)
  }
  specBox.replaceChildren()
  for(const row of (d.bands||[])){
   const col=el('div','','finisher-band')
   const wrap=el('div','','finisher-barwrap')
   const bar=el('div','','finisher-bar')
   bar.style.height=Math.round(Math.max(8,Math.min(100,(row.norm||0.1)*100)))+'%'
   wrap.append(bar)
   if(d.active&&!abRaw){
    const tick=el('div','','finisher-target')
    tick.style.bottom=Math.round(Math.max(6,Math.min(96,(row.targetNorm||0.5)*100)))+'%'
    wrap.append(tick)
   }
   col.append(wrap,el('small',row.name))
   specBox.append(col)
  }
 }
 session.finisherMonitor(session.mode)

 if(m.active){
  for(const [key,caption,val] of [['finisher_bloom','Chorus bloom',m.chorusBloom],['finisher_unmask',m.autoMix?'Auto mix':'Lead & kick unmasking',m.unmask]]){
   const chk=Object.assign(el('input'),{type:'checkbox',checked:!!val})
   chk.onchange=async()=>{
    const next=chk.checked
    await rerender({settings:{[key]:next}},part,index,true,caption+(next?' on':' off'))
    if(chk.isConnected)chk.checked=!!val // Cancelled or declined an edit.
   }
   const sw=el('label',caption,'switch');sw.prepend(chk);body.append(sw)
  }
 }
 body.append(btn(m.active?'Export 24-bit Mastered WAV':'Export 24-bit WAV',guard(async()=>{
   const heading=m.active?'Studio master · 24-bit WAV':'Standard mix · 24-bit WAV'
  const render=async sr=>{
   const data=await request({action:'master',plan:info.plan,part:'full',sr})
   const file=new File([data.bytes],filename(takeTitle(info.plan))+(m.active?' - Master.wav':' - Mix.wav'),{type:'audio/wav'})
   sheet(heading,el('p',[file.name,(file.size/1e6).toFixed(1)+' MB',data.sr+' Hz'].join(' · ')),shareExport(file,'Share or save to Files'))
  }
  await chooseRate(info,'master',heading,render)
 }),'main'))

 card.append(body)
 host.append(card)
}

function clearEditor(){
 showDirector()
 resetSinger()
 history=[]
 player.dataset.songOffset='0'
 for(const k of ['#takeTabs','#monitor','#locations','#edits','#songActions','#voiceControl','#project','#finisherHost'])$(k).replaceChildren()
}
function resetSinger(){
 const toggle=$('#beatVocals')
 if($('#voice'))$('#voice').value=''
 if(toggle?.checked){
  toggle.checked=false
  toggle.onchange?.()
 }
}
function clearTransport(keepWriting=false){
 if(!keepWriting)window.SIBWriter.setBeatMap(null)
 const old=player.src
 player.pause();samplePlayer.pause()
 session=null
 player.removeAttribute('src');player.load()
 if(old.startsWith('blob:'))URL.revokeObjectURL(old)
 player.loop=false;$('#loop').setAttribute('aria-pressed','false')
 clearEditor()
 for(const k of ['#title','#subtitle','#nowTitle','#playTag'])$(k).textContent=''
 $('#empty').hidden=false;$('#loaded').hidden=true
 showWave()
}
function raw(audio,name,description,project=null){
 clearEditor()
 if(project||description==='From Files')attachWriting(name,project?.bpm,undefined,project)
 session={audio,name,part:'full',medium:project?'tape':'cd'}
 transport(audio,name,description,project?'PROJECT PREVIEW':'AUDIO',false)
 if(project){
  const target=$('#project')
  project.tracks.forEach(t=>target.append(el('p',t.name+' · '+t.clips.length+' clips'+(t.mute?' · Muted':t.solo?' · Solo':''))))

 }
}
async function openBeat(plan,project,saved){
 if(!busy&&C&&!leaveEditor())return
 const part=saved?.part||(plan.length?.startsWith('loop')?'full':'Hook')
 const result=await request({action:'render',plan,part})
 clearStudy()
 resetSinger()
 const roomTake=Symbol()
 attachWriting(saved?.name||takeTitle(plan),plan.bpm,saved?.draftId||saved?.id,project,saved?.snapshot,false,roomTake)
 history=[];playResult(result,0,part,undefined,undefined,roomTake)
}
async function readBeat(file,project){
 if(file.size>25e6)throw Error('This plan is too large for mobile. Use a WAV preview.')
 const ticket=++opening
 const plan=JSON.parse(await file.text())
 if(ticket===opening)return openBeat(plan,project)
}
const labelFile=f=>f.projectPath||f.name
function listeningChoice(files){
 return btn(files.length===1?'Play '+labelFile(files[0]):'Listen to audio files',()=>{
  close();return openFiles(files)
 },'main')
}
// A desktop project and its sibling can serialize object keys differently.
// Compare all fields, including the order of notes and other arrays.
function sameBeatPlan(a,b,depth=0){
 if(a===b)return true
 if(depth>64||!a||!b||typeof a!=='object'||typeof b!=='object')return false
 if(Array.isArray(a))return Array.isArray(b)&&a.length===b.length&&a.every((v,i)=>sameBeatPlan(v,b[i],depth+1))
 if(Array.isArray(b))return false
 const keys=Object.keys(a)
 return keys.length===Object.keys(b).length&&keys.every(k=>Object.hasOwn(b,k)&&sameBeatPlan(a[k],b[k],depth+1))
}
const openProject=guard(async(files,doc,beats=[],previewOnly=false)=>{
 if(busy)return
 const ticket=++opening
 if(doc.size>25e6)throw Error('This project is too large for mobile. Use a desktop preview.')
 const p=JSON.parse(await doc.text()),folder=projectDir(doc)
 if(ticket!==opening)return
 if(!Array.isArray(p?.tracks)||!p.files||p.tracks.some(t=>!Array.isArray(t?.clips)))throw Error('This is not a SIB desktop session.')
 const plan=p.beat_plan
 if(!previewOnly&&(beats.length||plan!=null)){
  const choices=[]
  const choose=message=>sheet('Open session',el('p',message),...choices,
   btn('Preview project',()=>{close();return openProject(files,doc,[],true)}))
  // Screen unusable headers here. The render worker validates the actual
  // score, just as for a standalone beat, only after an explicit choice.
  const embedded=Number.isFinite(plan?.bpm)&&typeof plan.length==='string'
  if(embedded)choices.push(btn('Edit project beat',guard(async()=>{
   if(busy)return
   close()
   const task=openBeat(plan,p),attempt=opening
   try{await task}
   catch(e){
    if(attempt!==opening)return
    if(e.name==='AbortError')throw e
    choose('Could not open the project beat. '+e.message)
   }
  }),'main'))
  for(const f of beats){
   if(embedded&&f.size<=25e6){
    let other
    try{other=JSON.parse(await f.text())}catch{} // A broken sibling must not block preview.
    if(ticket!==opening)return
    if(sameBeatPlan(plan,other))continue
   }
   choices.push(btn(!embedded&&beats.length===1?'Open editable beat':f.name,guard(async()=>{
    close()
    await readBeat(f,p)
   }),'main'))
  }
  choose(embedded?'Edit the saved beat without its audio files, or preview the project mix.':
   plan!=null?'The saved beat plan is incomplete. You can still preview the project.':
   'Edit the beat in Beat Maker or listen to the project mix.')
  return
 }
 const printed=resolveMedia(files,'SIB preview.wav',folder)
 if(printed){
  if(leaveEditor())raw(printed,p.name,'Desktop print · effects included',p)
  return
 }
 const clips=sources(p)
 if(!clips.length&&p.lyrics?.text){projectLyrics(p);return}
 const missing=[...new Set(clips.map(({c})=>p.files[c.file_id]?.path).filter(s=>!s||!resolveMedia(files,s,folder)))]
 if(missing.length){
  sheet('Add project audio',el('p','The .sibproj stores edits separately from the recordings. Select the matching files from Audio, or open a ZIP containing the project and Audio folder.'),el('p',missing.slice(0,8).join(' · ')),
   ...(p.lyrics?.text?[btn('Open lyrics without audio',()=>{close();projectLyrics(p)})]:[]),
   btn('Select matching audio',()=>{close();pendingFiles={files,doc};$('#files').click()},'main'),btn('Cancel',close))
  return
 }
 if(!leaveEditor())return
 work(true);$('#cancel').hidden=true
 try{raw(await preview(p,files,folder,progress),p.name,'Clip preview · levels, fades and pan · desktop effects bypassed',p)}
 finally{work(false);$('#cancel').hidden=false}
})
const openFiles=guard(async(selected,previous)=>{
 if(!selected.length||busy)return
 if(selected.length===1&&/\.sibstudy\.json$/i.test(selected[0].name))return importStudies(selected[0])
 const ticket=++opening
 // The editor remains usable during file reads and file selection. Check
 // its current state only once a choice can replace the song or start work().
 const files=await unpack(selected)
 if(ticket!==opening)return
 const beats=files.filter(f=>/\.sibbeat\.json$/i.test(f.name))
 const docs=files.filter(f=>/\.sibproj$/i.test(f.name))
 if(previous&&!docs.length&&!beats.length){
  return openProject([...previous.files,...files],previous.doc,[],true)
 }
 if(docs.length){
  const owners=new Map()
  for(const beat of beats){
   const nearby=docs.filter(f=>f.archiveIndex===beat.archiveIndex&&projectDir(f)===projectDir(beat))
   const name=beat.name.toLowerCase().replace(/\.sibbeat\.json$/,'')
   const matches=nearby.length===1?nearby:nearby.filter(f=>f.name.toLowerCase()===name+'.sibproj')
   if(matches.length===1)owners.set(beat,matches[0])
  }
  // An ambiguous beat stays available on its own, without attaching
  // another session's lyrics or rehearsal cues to it.
  const extra=beats.filter(f=>!owners.has(f))
  // Keep a separate listening ZIP accessible when Files also supplies a
  // project. Its own clip sources and stems still belong to the project.
  const projects=new Set(docs.map(f=>f.archiveIndex))
  const listening=new Set(beats.filter(f=>f.archiveIndex!=null&&!projects.has(f.archiveIndex)).map(f=>f.archiveIndex))
  const prints=files.filter(f=>listening.has(f.archiveIndex)&&audioSuffix.test(f.name))
  const pick=doc=>{
   const folder=projectDir(doc)
   const same=docs.filter(f=>projectDir(f)===folder)
   // Several .sibproj files in a single directory can share recordings.
   // A single SIB preview.wav cannot unambiguously describe them all.
   const media=files.filter(f=>!beats.includes(f)&&!docs.includes(f)&&!prints.includes(f)&&
    (same.length===1||!/^SIB preview\.wav$/i.test(f.name)))
   return openProject(media,doc,beats.filter(f=>owners.get(f)===doc))
  }
  if(docs.length===1&&!extra.length&&!prints.length)return pick(docs[0])
  sheet('Choose a project',...docs.map(f=>btn(labelFile(f),()=>{close();pick(f)})),
   ...(prints.length?[listeningChoice(prints)]:[]),
   ...extra.map(f=>btn(labelFile(f),()=>{close();openFiles([f])})))
  return
 }
 const prints=beats.length?files.filter(f=>audioSuffix.test(f.name)):[]
 if(beats.length>1||prints.length){
  // A listening pack can hold both studio masters and editable beat plans.
  // Let the listener play those files without loading the renderer. Never
  // assume the recording and plan share a timeline, title or lyric draft.
  sheet('Choose a beat',...(prints.length?[listeningChoice(prints)]:[]),
   ...beats.map(f=>btn(labelFile(f),()=>{close();openFiles([f])})))
 }else if(beats.length||files.some(f=>/\.json$/i.test(f.name))){
  await readBeat(beats[0]||files.find(f=>/\.json$/i.test(f.name)))
 }else if(files.length>1){
  sheet('Choose audio',...files.map(f=>btn(labelFile(f),()=>{close();openFiles([f])})))
 }else if(files.length){
  if(leaveEditor())raw(files[0],files[0].name,'From Files')
 }else throw Error('No SIB project, beat plan or audio found.')
})
$('#files').oncancel=()=>{pendingFiles=null}
$('#files').onchange=e=>{
 const list=[...e.target.files],previous=pendingFiles
 e.target.value=''
 pendingFiles=null
 if(list.length)openFiles(list,previous)
}
$('#save').onclick=()=>{
 const field=el('input');field.value=session.name;field.maxLength=90
 sheet('Save to library',label('Title',field),
 btn('Save on device',guard(async()=>{
   close()
   const s=session,name=filename(field.value)
   const plan=s.info?{...s.info.plan,title:name}:null
   const {plan:original,...editor}=s.info||{}
   if(s.meter)editor.cachedMeter=s.meter
   if(Number.isFinite(s.previewLufs))editor.previewLufs=s.previewLufs
   const snapshot=draftSnapshot()
   if(!snapshot.modified&&!snapshot.text&&snapshot.songTitle===s.name)snapshot.songTitle=name
   await save({name,plan,draftId:snapshot.id,snapshot,part:s.part,audio:s.audio,editor:hasEditor(editor)?editor:null,medium:plan?'vinyl':s.medium})
   s.name=name;if(plan)s.info.plan=plan
   if(session===s){
    rememberWriting(snapshot,name)
    $('#nowTitle').textContent=$('#title').textContent=name
   }
   toast('Saved to Library')
 }),'main'))
}
// Opening a project from Files replaces the current song. The separate
// Import lyrics command in Write still keeps the beat for rehearsal.
function projectLyrics(project){
 if(!leaveEditor())return
 openWriting(project,{standalone:true})
 clearTransport(true)
 show('write')
}
function recover(item,reason){
 const id=item.draftId||item.id
 const options=[el('p',reason)]
 if(item.plan)options.push(btn('Send editable beat',()=>send(new File([JSON.stringify(item.plan,null,1)],
   filename(item.name)+'.sibbeat.json',{type:'application/json'})),'main'))
 if(hasWriting(id,item.snapshot))options.push(btn('Open lyrics without audio',()=>{
  if(!leaveEditor())return
  close()
  clearTransport()
  attachWriting('',item.plan?.bpm,id,undefined,item.snapshot)
  show('write')
 }))
 if(canRecoverWriting(id,item.snapshot))options.push(btn('Recover saved lyrics as new draft',()=>{
  if(!leaveEditor())return
  close()
  clearTransport()
  recoverWriting(item.snapshot,{standalone:true})
  show('write')
 }))
 sheet('Audio unavailable',...options,btn('Cancel',close))
}
const load=guard(async item=>{
 if(busy)return toast('Finish or cancel the render first.')
 const ticket=++opening
 const file=await loadAudio(item.id)
 if(ticket!==opening)return
 if(!file?.data?.byteLength&&!file?.data?.size){
  if(item.plan){
   try{return await openBeat(item.plan,undefined,item)}
   catch(e){
    if(e.name==='AbortError')throw e
    return recover(item,'Could not rebuild the saved preview. '+e.message)
   }
  }
  return recover(item,'Open the original recording in Files to hear it again.')
 }
 if(!leaveEditor())return
 resetSinger()
 attachWriting(item.name,item.plan?.bpm,item.draftId||item.id,undefined,item.snapshot)
 if(item.plan){
  // Playback must work offline, even if the engine hasn't been downloaded.
  history=[]
  const stored=hasEditor(file.editor),cached=stored&&!!C
  // Earlier Library entries include passage times but no writing or direction map.
  // Keep the saved audio playable even before the local score engine is ready.
  const complete=!!(file.editor?.flow&&file.editor?.suggestions)
  const info={...(stored?file.editor:{}),flow:file.editor?.flow??item.snapshot?.flow,plan:item.plan}
  if(cached){
   playResult({takes:[info],bytes:file.data},0,item.part)
   if(complete&&player.dataset.songOffset!=='unknown')return
  }else{
   // Legacy entries can have a missing or empty editor. Play the WAV first.
   raw(new Blob([file.data],{type:item.type}),item.name,'On this device')
   session.info=info
   window.SIBWriter.setBeatMap(info.flow,item.name,{bar:info.passageBars?.[item.part],part:item.part})
   showDirector(item.plan)
   session.part=item.part;session.takes=[session.info];session.index=0
   if(item.part!=='full'){
    $('#playTag').textContent='4 BARS'
    const bar=stored&&file.editor.passages.includes(item.part)?file.editor.passageBars?.[item.part]:undefined
    player.dataset.songOffset=Number.isInteger(bar)&&bar>=0&&Number.isFinite(+item.plan.bpm)&&item.plan.bpm>0?
     String(bar*240/item.plan.bpm):'unknown'
   }
  }
  const label=!cached?'Open editor':complete?'Load passage timing':'Load Beat Director'
  $('#songActions').append(btn(label,guard(async()=>{
    if(!busy&&C&&!leaveEditor())return
    const s=session,resume={position:player.currentTime,paused:player.paused}
    if(C&&!cached&&stored&&complete&&player.dataset.songOffset!=='unknown'){
     playResult({takes:[s.info],bytes:s.audio},0,s.part,undefined,resume)
     return
    }
    const result=await request({action:'inspect',plan:s.info.plan})
    if(session!==s)return
    // Rebuild only the score. The old WAV is still the mix we are hearing.
    playResult({...result,bytes:s.audio,finisher:s.meter,previewLufs:s.previewLufs},0,s.part,undefined,resume,s.roomTake)
    if(player.dataset.songOffset==='unknown')toast('Render a full mix to sync lyrics.')
  }),'main'))
 }else{
  const original=new File([file.data],item.audioName||item.name,{type:item.type})
  raw(original,item.name,item.medium==='tape'?'Project preview':'On this device')
  session.medium=item.medium||'cd'
 }
})
function send(file){close();return share(file)}
function shareExport(file,title){
 // Keep the completed export available if the share sheet is cancelled.
 // A delayed share must not dismiss a newer sheet after the user moves on.
 const button=btn(title,async()=>{
  if(button.disabled)return
  button.disabled=true
  try{
   if(await share(file)&&button.isConnected)close()
  }catch(e){
   if(button.isConnected)button.textContent='Try sharing again'
   error(e)
  }finally{button.disabled=false}
 },'main')
 return button
}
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
const audioSuffix=/\.(m4a|mp4|mp3|wav|aac|flac|oga|ogg|aiff?|webm|opus)$/i
function extension(audio,title){
 const mime=audio.type.toLowerCase().split(';')[0].trim()
 const types={'audio/mpeg':'.mp3','audio/mp3':'.mp3','audio/mp4':'.m4a','audio/x-m4a':'.m4a',
  'audio/aac':'.aac','audio/flac':'.flac','audio/x-flac':'.flac','audio/ogg':'.ogg',
  'audio/aiff':'.aiff','audio/x-aiff':'.aiff','audio/wav':'.wav','audio/x-wav':'.wav','audio/webm':'.webm'}
 return types[mime]||audioSuffix.exec(audio.name||title)?.[0]||'.wav'
}
$('#share').onclick=()=>{
 const s=session,base=filename(s.name),p=s.info?.plan
 const ext=extension(s.audio,s.name)
 const buttons=[btn(s.part==='full'?'Audio file':'Four-bar preview',()=>send(new File([s.audio],
  base.replace(audioSuffix,'')+(s.part==='full'?'':' - Preview')+ext,{type:s.audio.type||'application/octet-stream'})))]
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
      sheet(label,el('p',details.join(' · ')),shareExport(file,'Share or save to Files'))
     }
     if(['master','recording','stems'].includes(action))await chooseRate(s.info,action,label,render)
     else await render()
    })))
  }
  if(p.vocal_hook&&C?.credit)buttons.push(el('p',C.credit))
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
 measuredStudy=null
 $('#saveStudy').hidden=true
 countryControls()
 phraseRevision++
 checkSingerRetry()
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
 $('#padInfo').textContent=follow?(clip?'Groove ready':'Choose a beat'):extra?'Using paired drums':drums?'Using recorded rhythm':pads.length?(pads.length===1?'1 hit captured':pads.length+' hits captured'):'Tap a rhythm'
 $('#previewPhrase').textContent=follow?'Analyze groove':instrument?'Preview & find starts':'Preview phrase'
 if(!extra)$('#drumAudio').pause()
}
function attach(file,drums=false){
 if(file)clearStudy()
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
  const seconds=$('#inputAudio').duration
  // Web Audio may decode the entire compressed file before trimming.
  if(Number.isFinite(seconds)&&seconds>600)throw Error('Choose a recording up to eight minutes long.')
  const shortKit=$('#refKit').checked&&seconds>0&&seconds<=60
  const rev=phraseRevision,take=await mono(clip,shortKit?44100:22050,480)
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
 const data=await request({action:'guide',options:values().options})
 if(rev!==phraseRevision)return
 if(data.reference){
  measuredStudy=data.study
  $('#saveStudy').hidden=!measuredStudy
  $('#saveStudy').textContent='Save as a Director study'
  const shape=data.truncated?'First 8 minutes only · no full-song study':measuredStudy?measuredStudy.shape.bars.length+' bars':'Groove only · no clear full-song map'
  const sampling=data.kit.length?'Found '+data.kit.join(', '):'Sampling off'
  $('#phraseInfo').textContent=[data.bpm+' BPM',data.key,data.style,shape,sampling].join(' · ')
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
samplePlayer.onpause=samplePlayer.onended=()=>{
 const hear=$('#hearDirection'),preview=$('#hearPhrase')
 if(hear)hear.textContent='Hear before + after'
 if(preview)preview.textContent='Listen'
}
samplePlayer.onplay=()=>{
 const hear=$(samplePlayer.dataset.phrase==='yes'?'#hearPhrase':'#hearDirection')
 if(hear&&samplePlayer.dataset.phrase&&!samplePlayer.paused)hear.textContent=samplePlayer.dataset.phrase==='yes'?'Stop':'Stop preview'
 if(samplePlayer.paused)return
 player.pause();pauseInputs()
}
for(const a of all('#capture audio'))a.onplay=()=>{
 if(a.paused)return
 player.pause();samplePlayer.pause()
 for(const other of all('#capture audio'))if(other!==a)other.pause()
}
$('#source').onchange=()=>{
 clearStudy()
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
 let stop
 return guard(async()=>{
  if(stop){stop();return}
  if(rec||micPending||busy||!C)return
  if(!navigator.mediaDevices?.getUserMedia||!globalThis.MediaRecorder)
   throw Error('Microphone recording is unavailable. Open SIB over HTTPS or choose an audio file.')
  player.pause();samplePlayer.pause();pauseInputs()
  const chunks=[]
  let stream,recorder,done=false
  const stopTracks=()=>{stream?.getTracks().forEach(t=>t.stop());stream=null}
  function release(){
   if(done)return
   done=true
   removeEventListener('pagehide',stop)
   stop=null
   stopTracks()
   clearTimeout(recTimer)
   micPending=false
   rec=null
   button.classList.remove('recording');button.textContent='Record';icon(button,'mic')
   for(const b of all('#capture button,#capture select'))b.disabled=false
   $('#previewPhrase').disabled=busy
  }
  stop=()=>{
   if(done)return
   if(!recorder){release();return}
   if(recorder.state==='inactive')return
   try{recorder.stop();stopTracks()}catch(e){release();error(e)}
  }
  addEventListener('pagehide',stop)
  for(const b of all('#capture button,#capture select'))b.disabled=true
  button.disabled=false;button.textContent='Cancel'
  try{
   micPending=true
   stream=await navigator.mediaDevices.getUserMedia({audio:true})
   // A permission prompt can resolve after Cancel or after a newer attempt.
   if(done){stopTracks();return}
   rec=recorder=new MediaRecorder(stream)
   micPending=false
   recorder.ondataavailable=e=>{if(!done&&e.data.size)chunks.push(e.data)}
   recorder.onerror=()=>{
    if(done)return
    release()
    error(Error('Recording was interrupted. Try again or choose an audio file.'))
   }
   recorder.onstop=()=>{
    if(done)return
    const file=new Blob(chunks,{type:recorder.mimeType||chunks[0]?.type})
    release()
    if(file.size)attach(file,drums)
    else toast('No audio recorded. Try again.')
   }
   recorder.start();button.classList.add('recording');button.textContent='Stop'
   const short=drums||['beatbox','taps','hum'].includes(val('source'))
   recTimer=setTimeout(stop,short?C.takeSeconds*1000:val('source')==='reference'?480000:60000)
  }catch(e){
   if(done)return
   release()
   if(e.name==='NotAllowedError')throw Error('Allow microphone access to record, or choose an audio file.')
   throw e
  }
 })
}
for(const [record,load,input,drums] of [['#record','#clip','#clipFile',false],['#recordDrums','#loadDrums','#drumFile',true]]){
 $(load).onclick=()=>$(input).click()
 $(input).onchange=e=>{if(e.target.files[0])attach(e.target.files[0],drums);e.target.value=''}
 $(record).onclick=microphone($(record),drums)
}
let context
function strikePad(b){
 if(rec||micPending||b.disabled)return
 clearStudy()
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
for(const b of all('[data-hit]')){
 // Time fingers at contact. Key and assistive activations send a click
 // without a pointer event. Ignore the follow-up click from a real tap.
 b.onpointerdown=e=>{
  if(e.button!==0)return
  e.preventDefault()
  strikePad(b)
 }
 b.onclick=e=>{if(e.detail===0)strikePad(b)}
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
   const project=windowsProject(44100,s.info)
   const bytes=new Uint8Array(await s.audio.arrayBuffer())
   const view=new DataView(bytes.buffer)
   const rate=view.getUint32(24,true),channels=view.getUint16(22,true),block=view.getUint16(32,true)
   let offset=12
   while(offset+8<=bytes.length&&view.getUint32(offset)!==0x64617461){
    const n=view.getUint32(offset+4,true);offset+=8+n+n%2
   }
   if(offset+8>bytes.length||!block||!rate){close();throw Error('Could not package this WAV.')}
   const length=Math.floor(Math.min(view.getUint32(offset+4,true),bytes.length-offset-8)/block)
   project.name=filename(project.lyrics.title||s.name)
   project.files.beat={name:s.name,path:'Audio/Beat.wav',channels}
   project.tracks=[{name:s.name,kind:'beat',role:'Beat',clips:[{file_id:'beat',start:0,length:Math.round(length*project.sr/rate),name:s.name}]},
    {name:'Lead vocal',kind:'vocal',role:'Lead',clips:[]}]
   const zip=fflate.zipSync({'Song.sibproj':fflate.strToU8(JSON.stringify(project)),
    ...(s.info.credits?{'Credits.txt':fflate.strToU8(s.info.credits)}:{}),
    'Audio/Beat.wav':bytes,'Beat.sibbeat.json':fflate.strToU8(JSON.stringify(s.info.plan))},{level:0})
   const file=new File([zip],project.name+' - SIB.zip',{type:'application/zip'})
   sheet('Ready for Windows',el('p','Extract the ZIP on your PC, then open Song.sibproj. The mix, lyrics and an empty lead vocal track are ready together.'),
     shareExport(file,'Share or save ZIP'))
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
