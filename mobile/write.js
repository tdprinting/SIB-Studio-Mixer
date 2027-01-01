import {$,all,btn,el,clock,toast,sheet,close,pretty} from './ui.js'
import {share} from './storage.js'
import {filename} from './audio.js'

const pad=$('#lyrics'),audio=$('#player'),status=$('#draftStatus')
const schemes=['Previous line','Two lines up (ABAB)',"Section's main rhyme"]
const modes={end:'end',internal:'all',perfect:'strict end',off:'off'}
// Mirror lyrics.is_section so the local teleprompter and LRC export work
// offline before the Python word bank has loaded.
const heading=s=>s.length<80&&Array.from(s).length<40&&/^(?:[\[(]\s*[^\])]+?\s*[\])]|(?:intro|verse|hook|chorus|pre-?hook|pre-?chorus|bridge|outro|break|interlude|refrain)(?![\p{L}\p{N}_])[^a-z]*\d*\s*:?)$/iu.test(s.trim())
// Python splitlines() recognizes separators pasted from other writing apps.
// Keep the original text intact for sharing while matching its line numbers.
const rowsOf=text=>text.split(/\r\n|[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]/)
const firstLine=text=>rowsOf(text).find(s=>s.trim()&&!heading(s.trim()))
function excerpt(){
 $('#excerpt').textContent=firstLine(pad.value)||''
}
const prefix='sib-draft-',current='sib-current-draft'
const fields=['songTitle','concept','lyricBpm','firstBar','lineBars','scheme','rhymeMode']
// A failed autosave must not discard a revision when another draft opens.
const unsaved=new Map()
const past=[],future=[]
let input
let beatMap=null,beatTitle='',passage=null,pairTake=0,pairTotal=5,pairMode='',preview
// A draft's flow follows the preview. Keep the origin of each actual tap
// separately, in this session only, so a new tap cannot rebind older lines.
let roomTake=null,roomRevision=0
const roomTaps=new Map()
let draft,tempo=100,track='',before,worker,queued,running=false,revision=0,timer,releaseTimer
function read(id){
 if(unsaved.has(id))return unsaved.get(id)
 try{return JSON.parse(localStorage.getItem(prefix+id))}catch{return null}
}
function collect(){
 draft.text=pad.value
 if(beatMap)draft.flow=beatMap
 else delete draft.flow
 for(const k of fields)draft[k]=$('#'+k).value
}
function showReview(){
 $('#reviewTaps').hidden=!(roomTaps.size&&clockMatches(roomTake,beatMap?.bpm))
}
function savedState(){
 showReview()
 status.textContent=unsaved.has(draft.id)?'In memory only · export to Files':draft.modified?'Saved on device':'New draft'
}
function persist(){
 try{
  localStorage.setItem(prefix+draft.id,JSON.stringify(draft))
  localStorage.setItem(current,draft.id)
  unsaved.delete(draft.id)
 }catch{
  unsaved.set(draft.id,draft)
 }
 savedState()
 return !unsaved.has(draft.id)
}
function store(){
 roomRevision++
 excerpt();collect()
 draft.modified=Date.now()
 return persist()
}
function use(d={}){
 endRehearsal()
 roomRevision++;roomTaps.clear()
 past.length=future.length=0
 input=before=undefined
 chooseSource('')
 $('#pairTheme').selectedIndex=$('#pairSection').selectedIndex=0
 $('#pairLines').replaceChildren()
 $('#pairNotes').replaceChildren()
 $('#pairSource').textContent=$('#pairCue').textContent=''
 draft={id:crypto.randomUUID(),text:'',times:{},sections:{},lyricBpm:tempo,...d}
 if(!track)setBeatMap(draft.flow,draft.songTitle)
 pad.value=draft.text;draft.text=pad.value;excerpt()
 for(const k of fields){
  const field=$('#'+k)
  if(field.tagName==='SELECT')field.selectedIndex=k==='lineBars'?1:0
  else field.value=['firstBar','lineBars'].includes(k)?'1':''
  if(draft[k]!=null)field.value=draft[k]
 }
 pad.setSelectionRange(pad.value.length,pad.value.length)
 $('#rhymeWord').value=''
 $('#undoLine').hidden=true
 savedState()
 for(const id of ['matches','starters','report','checklist'])$('#'+id).replaceChildren()
 if(d.modified)try{localStorage.setItem(current,d.id)}catch{}
 schedule()
}
let last,savedCopy
try{last=localStorage.getItem(current)}catch{}
function savedDraft(id,snapshot){
 const local=read(id)
 return snapshot?.id===id&&(!local||(snapshot.modified||0)>(local.modified||0))?snapshot:local
}
export function hasWriting(id,snapshot){
 return !!savedDraft(id,snapshot)?.text
}
export function rememberWriting(snapshot,trackName){
 if(draft?.id===snapshot.id&&trackName){
  if(beatTitle===track)beatTitle=trackName
  track=trackName
  // Rename only the placeholder on an untouched sheet. An artist's title
  // and words can belong to more than one instrumental.
  if(!draft.modified&&!draft.text&&!snapshot.modified)
   draft.songTitle=$('#songTitle').value=snapshot.songTitle||''
 }
 savedCopy=snapshot
}
export function canRecoverWriting(id,snapshot){
 if(!id||snapshot?.id!==id||!snapshot.text?.trim())return false
 const local=savedDraft(id,snapshot)
 return local!==snapshot&&(local.modified!==snapshot.modified||local.text!==snapshot.text||
  ['times','sections'].some(k=>JSON.stringify(local[k]||{})!==JSON.stringify(snapshot[k]||{})))
}
export function recoverWriting(snapshot,{standalone=false}={}){
 if(standalone){track='';tempo=Number(snapshot.lyricBpm)||100;savedCopy=null}
 use({...structuredClone(snapshot),id:crypto.randomUUID(),linked:true})
 store()
}
function projectFlow(doc){
 const tracks=Array.isArray(doc?.tracks)?doc.tracks.filter(t=>t?.kind==='beat'&&Array.isArray(t.clips)&&t.clips.length):[]
 if(!tracks.length)return doc?.lyrics?.flow
 const data=doc.beat_flow
 if(!Array.isArray(data?.files)||data.files.length>64||doc.time_sig!==4||
    Math.abs(doc.beat_offset_s||0)>.001||Math.abs(doc.bpm-data.bpm)>.01)return null
 const active=tracks.filter(t=>!t.mute)
 const parts=active.some(t=>t.solo)?active.filter(t=>t.solo):active
 const clips=parts.flatMap(t=>t.clips.filter(c=>c&&!c.muted&&c.length))
 if(clips.some(c=>c.start||c.src_in)||clips.length!==data.files.length)return null
 const files=clips.map(c=>c.file_id).sort()
 return files.every((f,i)=>f===data.files[i])?data:null
}
export function attachWriting(name,bpm,id,project,snapshot,keepMap=false,take=null){
 tempo=Number(bpm)||100
 track=name
 savedCopy=snapshot
 if(!draft)use(read(last)||{})
 if(!keepMap)setBeatMap(project?projectFlow(project):snapshot?.flow,name||project?.name,null,take)
 if(project?.lyrics?.text){
  const l=project.lyrics
  const sr=Number(project.sr)||44100
  const times=Object.fromEntries(Object.entries(l.timings||{}).filter(([k,v])=>
   /^\d+$/.test(k)&&v!=null&&String(v).trim()&&Number.isFinite(+v)&&+v>=0).map(([k,v])=>[k,v/sr]))
  use({songTitle:l.title||name,text:String(l.text),times,flow:beatMap,sections:l.section_bars||{},firstBar:l.start_bar||1,
   lineBars:l.bars_per_line||1,concept:l.concept||'',artist:l.artist||'',fontSize:l.font_size||34,
   scheme:$('#scheme').options[Math.max(0,schemes.indexOf(l.rhyme_scheme))].value,
   rhymeMode:Object.keys(modes).find(k=>modes[k]===l.rhyme_mode)||'end',
   meter:Number(project.time_sig)||4,offset:Number(project.beat_offset_s)||0,sr,linked:true})
  // A project with unshifted, matching backing clips has its own chart.
  // Never use the current preview to certify an imported clock.
  const original=projectFlow(project)
  if(roomTake&&!l.timings_need_sync&&original?.files?.length&&original===project.beat_flow&&project.time_sig===4&&
     original.files.every(id=>typeof id==='string'&&id.length>0&&id.length<=128)&&
     Number.isInteger(project.sr)&&project.sr>=4000&&project.sr<=768000&&
     project.bpm===original.bpm&&(project.beat_offset_s??0)===0){
   const map=checkedMap(original)
   if(map)rowsOf(pad.value).forEach((raw,i)=>{
    if(Object.hasOwn(times,i)&&Number.isSafeInteger(l.timings[i]))
     roomTaps.set(i,{map,raw,t:times[i],take:roomTake,imported:true})
   })
  }
  store()
 }else if(id!==undefined){
  const saved=savedDraft(id,snapshot)
  // Tapping a line mutates draft.times. Keep the library copy independent.
  use(saved?structuredClone(saved):{id:id||crypto.randomUUID(),songTitle:name})
  draft.linked=true
  // Restoring or linking isn't an edit. A later library snapshot can be newer.
  if(saved===snapshot&&saved?.modified)persist()
 }else if(draft.linked){
  use({songTitle:name})
 }else if(!draft.modified){
  $('#lyricBpm').value=tempo
  $('#songTitle').value=name
 }
}
export function draftId(){
 if(!draft)use(read(last)||{})
 draft.linked=true
 if(draft.modified)persist()
 return draft.id
}
export function draftSnapshot(){
 if(!draft)use(read(last)||{})
 collect()
 draftId()
 return structuredClone(draft)
}
export function writingVisible(visible){
 clearTimeout(releaseTimer)
 if(visible){
  if(!draft)use(read(last)||{})
  showReview()
  $('#rehearse').title=track||'Practice with a timer'
  schedule()
 }else releaseTimer=setTimeout(releaseWriting,60000)
}
// A full beat render can need the memory occupied by the idle word bank.
// Drafts, timing history and paper stay in the foreground application.
export function releaseWriting(){
 clearTimeout(releaseTimer)
 clearTimeout(timer)
 const prior=worker
 worker=null;running=false;queued=null
 prior?.terminate()
}
function title(d){return d.songTitle?.trim()||firstLine(d.text)?.slice(0,48)||'Untitled song'}
$('#drafts').onclick=()=>{
 const list=new Map(unsaved)
 const copy=savedCopy
 try{
  for(let i=0;i<localStorage.length;i++){
   const key=localStorage.key(i)
   if(key.startsWith(prefix)){const d=read(key.slice(prefix.length));if(d)list.set(d.id,d)}
  }
 }catch{}
 sheet('Song drafts',btn('New song',()=>{close();use();store();pad.focus()},'main'),
  ...(canRecoverWriting(draft.id,copy)?[btn('Recover saved lyrics as new draft',()=>{close();recoverWriting(copy)})]:[]),
  ...[...list.values()].sort((a,b)=>b.modified-a.modified).map(d=>btn((d.id===draft.id?'✓ ':'')+title(d)+' · '+
   (unsaved.has(d.id)?'In memory only':new Date(d.modified).toLocaleDateString()),()=>{close();use(d)})))
}
function number(id,min,max,base){return Math.min(max,Math.max(min,Number($('#'+id).value)||base))}
const bpm=()=>number('lyricBpm',30,300,tempo)
const bars=()=>number('lineBars',.25,8,1)
const start=()=>number('firstBar',1,999,1)
const cursor=()=>rowsOf(pad.value.slice(0,pad.selectionStart)).length-1
const pairRow=()=>rowsOf(pad.value.slice(0,Math.max(pad.selectionStart,pad.selectionEnd-1))).length-1
const inDirector=()=>!$('#lyricDirector').hidden
function schedule(quick){
 revision++
 preview=null
 $('#usePair').disabled=$('#nextPair').disabled=$('#shapeLine').disabled=$('#checkSection').disabled=true
 $('#pairPreview').setAttribute('aria-busy','true')
 clearTimeout(timer)
 if($('#write').hidden)return
 const text=pad.value,line=cursor(),count=text.trim()?text.trim().split(/\s+/).length:0
 $('#syllables').replaceChildren()
 $('#lineCount').textContent='Line '+(line+1)
 $('#lyricStats').textContent=count+' words · '+bpm()+' BPM'
 timer=setTimeout(()=>{
  if($('#write').hidden)return
  queued={id:revision,line,text:rowsOf(text).join('\n'),word:$('#rhymeWord').value.trim().split(/\s+/)[0],scheme:$('#scheme').selectedIndex,
   concept:$('#concept').value,mode:$('#rhymeMode').value,bpm:bpm(),bars:bars(),start:start(),sections:draft.sections}
  if(inDirector())queued.director={map:beatMap,passage,row:pairRow(),take:pairTake,material:pairMode,
   timed:Object.keys(draft.times||{}).length>0,
   times:pairMode==='line'?nearbyTaps(pairRow()):undefined,
   section:$('#pairSection').value,theme:$('#pairTheme').value}
  pump()
 },quick===true?0:230)
}
function failed(){
 releaseWriting()
 $('#toolsState').textContent='Writing tools unavailable. Keep writing or reconnect and retry.'
 $('#toolsState').append(btn('Retry',schedule,'text'))
}
function pump(){
 if(running||!queued)return
 if(!worker){
  $('#toolsState').textContent=inDirector()?'Loading the lyric director…':'Loading rhymes…'
  try{worker=new Worker('words.js')}catch{failed();return}
  const active=worker
  worker.onerror=worker.onmessageerror=()=>{if(worker===active)failed()}
  worker.onmessage=({data})=>{
   if(worker!==active)return
   running=false
   if(!data?.result||data.failed){failed();return}
   if(data.id===revision){
    $('#toolsState').textContent=''
    if(data.result.sectionCheck)showSection(data.result.sectionCheck)
    else display(data.result)
   }
   pump()
  }
 }
 const query=queued
 running=true;queued=null
 try{worker.postMessage(query)}catch{failed()}
}
// A textarea's native Undo restores only the text. Keep a bounded history
// of its cue maps and match the restored text, including grouped keystrokes.
const timingState=()=>({text:draft.text,times:{...draft.times},sections:{...draft.sections}})
function restoreEdit(type){
 const undo=type==='historyUndo',source=undo?past:future,target=undo?future:past
 if(undo||type==='historyRedo'){
  for(let i=source.length-1;i>=0;i--)if(source[i].text===pad.value){
   target.push(timingState())
   while(source.length>i+1)target.push(source.pop())
   Object.assign(draft,source.pop())
   return true
  }
 }
 future.length=0
 if(!past.length&&!Object.keys(draft.times).length&&!Object.keys(draft.sections).length)return true
 past.push(timingState())
 if(past.length>128)past.shift()
 return false
}
function moveCues(a,b){
 const from=draft.text,to=pad.value,old=rowsOf(from),now=rowsOf(to)
 // Selection offsets and String.slice both use UTF-16 units. Preserve the
 // identity of repeated hooks, even after an emoji or accent.
 if(a==null||to.length<from.length-b+a||!to.startsWith(from.slice(0,a))||!to.endsWith(from.slice(b))){
  // Backspace, autocorrect and some keyboards edit beyond the selection.
  let first=0,tail=0
  const n=Math.min(from.length,to.length)
  while(first<Math.min(a??n,n)&&from[first]===to[first])first++
  while(tail<n-first&&from.at(-1-tail)===to.at(-1-tail))tail++
  a=first;b=from.length-tail
 }
 const head=rowsOf(from.slice(0,a)),end=rowsOf(from.slice(0,b)),added=rowsOf(to.slice(0,b+to.length-from.length))
 const boundary=!end.at(-1)&&!added.at(-1)
 let low=head.length-1,high=end.length-Number(boundary),next=added.length-Number(boundary)
 // Unchanged fragments keep their original line, including a surviving
 // suffix when the paste adds a new line and a few words before it.
 if(low<Math.min(high,next)&&head.at(-1).trim())low++
 if(!boundary&&low<Math.min(high,next)&&old[high-1].slice(end.at(-1).length).trim()){high--;next--}
 // Inside a multiline paste, keep identical lines and one-for-one rewrites.
 const positions=new Map(),mapping=new Map()
 for(let i=next-1;i>=low;i--){
  if(!positions.has(now[i]))positions.set(now[i],[])
  positions.get(now[i]).push(i)
 }
 let src=low,dst=low
 function rewrites(i,j){
  if(i-src===j-dst)while(src<i)mapping.set(src++,dst++)
  // A split or a merged flow suggestion keeps the first entrance.
  else if(Math.min(i-src,j-dst)===1)mapping.set(src,dst)
  src=i+1;dst=j+1
 }
 for(let i=low;i<high;i++){
  const matches=positions.get(old[i])
  while(matches?.length&&matches.at(-1)<dst)matches.pop()
  if(!matches?.length)continue
  const j=matches.pop()
  rewrites(i,j);mapping.set(i,j)
 }
 rewrites(high,next)
 for(const key of ['times','sections']){
  const shifted={},section=key==='sections'
  for(const [k,v] of Object.entries(draft[key])){
   const i=+k,j=i<low?i:i>=high?i+next-high:mapping.get(i)
   const prev=old[i]?.trim(),line=now[j]?.trim()
   if(prev&&line&&heading(prev)===section&&heading(line)===section)shifted[j]=v
  }
  draft[key]=shifted
 }
}
function changed(a,b,type){
 if(draft.text!==pad.value&&!restoreEdit(type))moveCues(a,b)
 store();schedule()
}
pad.onbeforeinput=e=>{input={a:pad.selectionStart,b:pad.selectionEnd,type:e.inputType}}
pad.oninput=e=>{
 $('#undoLine').hidden=true
 changed(input?.a,input?.b,e.inputType||input?.type)
 input=undefined
}
pad.onclick=pad.onkeyup=pad.onselect=schedule
for(const k of fields)$('#'+k).oninput=()=>{store();schedule()}
$('#rhymeWord').oninput=schedule
for(const b of all('#assist button'))b.onclick=()=>{
 const wasDirector=inDirector()
 for(const other of all('#assist button')){
  other.setAttribute('aria-pressed',other===b)
  $('#'+other.dataset.pane).hidden=other!==b
 }
 $('#subject').hidden=$('#ideas').hidden&&!inDirector()
 if(wasDirector!==inDirector()){
  for(const id of ['matches','starters','report','checklist'])$('#'+id).replaceChildren()
  schedule(true)
 }
}
function replace(value,a=pad.selectionStart,b=pad.selectionEnd){
 before=timingState()
 $('#undoLine').textContent='Undo rewrite'
 pad.setRangeText(value,a,b,'end')
 $('#undoLine').hidden=false
 changed(a,b)
}
$('#undoLine').onclick=()=>{use({...draft,...before});store()}
function insert(word){
 const a=pad.selectionStart,b=pad.selectionEnd
 replace((a&&!/\s/.test(pad.value[a-1])?' ':'')+word+(b<pad.value.length&&!/[\s.,!?]/.test(pad.value[b])?' ':''))
}
$('#structure').onclick=()=>sheet('Add at cursor',...['Verse','Hook','Bridge','Intro','Outro','Song outline'].map(name=>btn(name,()=>{
 close()
 const text=name==='Song outline'?'[Intro]\n\n[Hook]\n\n[Verse 1]\n\n[Hook]\n\n[Verse 2]\n\n[Bridge]\n\n[Hook]\n\n[Outro]':'['+name+']'
 replace((pad.selectionStart&&pad.value[pad.selectionStart-1]!=='\n'?'\n':'')+text+'\n')
 pad.focus()
})))
function chips(box,label,words){
 if(!words?.length)return
 const row=el('div','','chips')
 for(const w of words.slice(0,30))row.append(btn(w,()=>insert(w)))
 box.append(el('h3',label),row)
}
// Only the small score masks go to the writing worker. Never clone an
// imported plan, samples or project into a notebook request.
function checkedMap(data){
 let chart=null
 const mask=n=>Number.isInteger(n)&&n>=0&&n<=65535
 if(data?.flow===1&&Array.isArray(data.bars)&&data.bars.length&&data.bars.length<=256&&
    data.bars.every(row=>Array.isArray(row)&&row.length===5&&row.every(mask))&&
    Number.isFinite(data.bpm)&&data.bpm>=30&&data.bpm<=300){
  const clean=s=>typeof s==='string'?s.slice(0,64):''
  const form=Array.isArray(data.form)?data.form.slice(0,256).filter(x=>Array.isArray(x)&&
    x.length===2&&mask(x[1])).map(([role,n])=>[clean(role),n]):[]
  const swing=Array.isArray(data.swing)?data.swing.slice(0,4).map(n=>Number.isFinite(n)?n:0):[]
  chart={flow:1,bpm:data.bpm,style:clean(data.style),mood:clean(data.mood),
   bars:data.bars.map(x=>x.slice()),form,swing}
 }
 return chart
}
export function setBeatMap(data,title='',location=null,take=null){
 endRehearsal()
 if(take!==roomTake)roomTaps.clear()
 roomRevision++;roomTake=take
 beatMap=checkedMap(data)
 beatTitle=beatMap&&typeof title==='string'?title.slice(0,64).trim():''
 passage=beatMap&&Number.isInteger(location?.bar)&&location.bar>=0&&location.bar<beatMap.bars.length?
  {bar:location.bar,part:typeof location.part==='string'?location.part.slice(0,48):''}:null
 $('#pairLines').replaceChildren()
 $('#pairNotes').replaceChildren()
 $('#pairSource').textContent=$('#pairCue').textContent=''
 pairTake=0
 $('#pairSection').selectedIndex=0
 if(!roomTaps.size)$('#reviewTaps').hidden=true
 if(draft&&inDirector())schedule(true)
}
export function openDirector(){
 $('#writeDirector').click()
 if(!$('#write').hidden){
  $('#writeDirector').focus({preventScroll:true})
  $('#assist').scrollIntoView({block:'start'})
 }
}
function clockMatches(take,bpm){
 return !!(track&&take&&take===roomTake&&beatMap&&audio.dataset.songOffset?.trim()&&
  Number.isFinite(origin())&&origin()===(passage?.bar||0)*240/bpm)
}
function lyricRoom(take,tempo){
 const help='In Write, open Rehearse and tap Sync at each line start on this take.'
 if(!draft||!clockMatches(take,tempo))throw Error('Load a timed passage or full take first.')
 if(beatMap.bpm!==tempo||Number($('#lyricBpm').value)!==tempo||
    (draft.meter??4)!==4||(draft.offset??0)!==0)throw Error('Match the draft tempo to this take and use 4/4 from 0:00.')
 const rows=[],map=JSON.stringify(beatMap)
 let imported=false,bound=null
 rowsOf(pad.value).forEach((raw,i)=>{
  const t=draft.times?.[i],line=raw.trim()
  if(t==null||!line||heading(line))return
  const match=line.match(/^\{(\d+(?:\.\d+)?)\}\s*/)
  if(!line.slice(match?.[0].length||0))return
  const tap=roomTaps.get(i)
  if(!tap||tap.t!==t||tap.raw!==raw||tap.take!==take||
     (tap.map!==beatMap&&JSON.stringify(tap.map)!==map))throw Error('Re-sync line '+(i+1)+' on this take. '+help)
  const span=Number(match?.[1]??$('#lineBars').value)
  if(!Number.isFinite(t)||t<0||t>=beatMap.bars.length*240/tempo||t<=(rows.at(-1)?.[1]??-1)||
     !Number.isFinite(span)||span<.25||span>8)throw Error('Check the timing and bar length on line '+(i+1)+'.')
  imported||=!!tap.imported
  bound??=tap.map
  rows.push([i,t,span])
 })
 if(!rows.length)throw Error(help)
 if(rows.length>1024)throw Error('Check up to 1,024 tapped lines.')
 const stamp=roomRevision,song=draft,offset=origin(),width=$('#lineBars').value
 return {title:$('#songTitle').value.trim()||'Untitled draft',imported,
  data:{map:structuredClone(bound),bpm:tempo,meter:4,offset:0,rate:1,rows},
  current:()=>stamp===roomRevision&&draft===song&&draft.text===pad.value&&clockMatches(take,tempo)&&origin()===offset&&
   Number($('#lyricBpm').value)===tempo&&$('#lineBars').value===width}
}
// Jump to the phrase of the selected line. A shortcut is never authorization
// to edit. The desk validates every tap again and asks about its clock.
export function selectedTapBar(){
 const row=rowsOf(pad.value.slice(0,pad.selectionStart)).length-1
 const tap=roomTaps.get(row)||roomTaps.values().next().value
 if(!tap||!beatMap)return
 // Match word_room's nearest swung sixteenth, including taps just before a downbeat.
 const raw=tap.t*beatMap.bpm/15,i=Math.floor(raw)
 const error=k=>Math.abs(k+(beatMap.swing[k%4]||0)-raw)
 const slot=[i-1,i,i+1].filter(k=>k>=0).reduce((a,b)=>error(a)<=error(b)?a:b)
 return Math.floor(slot/16)
}
window.SIBWriter={setBeatMap,openDirector,lyricRoom}

function syncChoices(id,values){
 const box=$('#'+id),value=box.value
 if(values.length===box.options.length-1&&values.every((v,i)=>box.options[i+1].value===v))return
 box.options.length=1
 for(const v of values)box.add(new Option(v,v))
 if(values.includes(value))box.value=value
}
function pairLane(events,start,width){
 const lane=el('div','','pairLane')
 lane.style.setProperty('--steps',width)
 lane.setAttribute('role','img')
 lane.setAttribute('aria-label','Stresses. '+events.filter(p=>p.stress).map(p=>
  p.word+' on '+p.beat+', bar '+p.bar).join('. '))
 for(let i=0;i<width;i++)if((start+i)%4===0){
  const n=el('span',String(1+Math.floor((start+i)%16/4)))
  n.style.gridColumn=i+1;lane.append(n)
 }
 for(const p of events){
  const dot=el('i')
  dot.style.gridColumn=p.step-start+1
  dot.classList.toggle('strong',p.stress)
  dot.classList.toggle('hit',['kick','backbeat'].includes(p.accent))
  lane.append(dot)
 }
 return lane
}
function showPair(result){
 if(!inDirector())return
 if(result.row!==pairRow()){schedule(true);return}
 syncChoices('pairSection',result.options)
 syncChoices('pairTheme',result.themes)
 const source=beatMap?((beatTitle||'Beat')+' · Bar '+result.bar):'Practice grid'
 $('#pairSource').textContent=source+' · '+result.bpm+' BPM'
 const box=$('#pairLines'),width=Math.round(result.bars_per_line*16)
 pairTotal=result.choices??5
 pairTake=pairTake%Math.max(pairTotal,1)
 const reply=result.material==='line'
 box.replaceChildren(el('p',result.blocked||result.section+' · '+(result.treatment||result.theme)+' · '+(pairTake+1)+' of '+pairTotal))
 $('#usePair').textContent=reply?'Use reply':'Use pair'
 $('#nextPair').textContent=reply?'Next reply':'Next pair'
 if(!result.blocked)result.lines.forEach((line,i)=>{
  const row=el('div','','row apart')
  row.append(el('strong',line),el('small',result.syllables[i]+' syl'))
  const [at,n]=result.lanes?.[i]||[i*width,width]
  box.append(row,pairLane(result.placements[i],at,n))
 })
 $('#pairCue').textContent=result.cue
 const fit=result.line_number&&result.material!=='idea'?'Your line '+result.line_number:'First line'
 const span=result.bars_per_line===bars()?'':result.bars_per_line===1?' Try one bar per line.':' Try '+result.bars_per_line+' bars per line.'
 $('#pairNotes').replaceChildren(el('p',fit+' · '+result.fit),el('p',result.rhyme),el('p',result.note+span),
  el('p','Larger dots take the stress. Tall marks land on a kick or backbeat.'))
 if(result.blocked){
  const notes=$('#pairNotes')
  notes.replaceChildren()
  if(result.placements?.[0]?.length){
   box.append(pairLane(result.placements[0],...result.lanes[0]))
   notes.append(el('p',fit+' · '+result.fit))
  }
  notes.append(el('p',result.note))
 }
 preview={id:draft.id,revision,row:pairRow(),text:pad.value,lines:result.insert||result.lines,reply,
  personal:result.personal,index:result.line_number-1}
 $('#shapeLine').hidden=!result.personal
 $('#shapeLine').disabled=pad.readOnly
 $('#checkSection').disabled=false
 $('#shapeLine').textContent=(result.personal?.choices?.length?'Shape':'Practice')+' line '+result.line_number
 $('#pairPreview').setAttribute('aria-busy','false')
 $('#nextPair').disabled=pairTotal<2
 $('#usePair').disabled=!!result.blocked||!!pad.readOnly
}
// Run only when asked. A pair preview remains available after closing the report.
function currentSection(saved){
 return saved&&saved===preview&&inDirector()&&!$('#write').hidden&&saved.id===draft.id&&
  saved.revision===revision&&saved.row===pairRow()&&saved.text===pad.value
}
$('#checkSection').onclick=()=>{
 if(!currentSection(preview)){schedule(true);return}
 $('#checkSection').disabled=true
 $('#toolsState').textContent='Checking this section…'
 queued={id:revision,line:pairRow(),text:rowsOf(pad.value).join('\n'),concept:'',start:start(),bars:bars(),
  bpm:bpm(),sections:draft.sections,check:{map:beatMap,passage,times:draft.times,offset:draft.offset}}
 pump()
}
function showSection(report){
 const saved=preview
 $('#checkSection').disabled=false
 if(!currentSection(saved))return
 function item(row){
  const jump=btn('',()=>{
   close()
   if(!currentSection(saved)){toast('Your draft changed. Check this section again.');return}
   const lines=rowsOf(pad.value)
   if(!Number.isInteger(row.index)||!lines[row.index])return
   const end=lines.slice(0,row.index+1).join('\n').length
   chooseSource('line')
   $('#pairSection').selectedIndex=0
   pad.focus({preventScroll:true})
   pad.setSelectionRange(end,end)
   pad.scrollIntoView({block:'center'})
   schedule(true)
  },'sectionJump')
  const hook=row.status==='Hook'
  jump.classList.toggle('review',['Tighten','Check cue','Check'].includes(row.status))
  jump.classList.toggle('refrain',hook)
  jump.append(el('small',row.label+(hook?'':' · '+row.status)),el('strong',row.text),el('span',row.cue))
  return jump
 }
 const help=report.lines.length?' Tap a line to open My line and preview changes.':''
 sheet(report.title,el('p',report.summary+help),...(report.hook?[item(report.hook)]:[]),...report.lines.map(item))
 $('#sheet').scrollTop=0
}
function currentLine(saved){
 return saved&&saved===preview&&inDirector()&&saved.id===draft.id&&saved.revision===revision&&
  saved.row===pairRow()&&saved.text===pad.value&&!pad.readOnly&&saved.personal&&
  rowsOf(pad.value)[saved.index]===saved.personal.raw
}
$('#shapeLine').onclick=()=>{
 const saved=preview
 if(!currentLine(saved)){schedule(true);return}
 const line=saved.personal,n=saved.index+1
 const original=el('div','','lineReading')
 original.append(el('small',line.clock+' · '+line.meter),el('strong',line.raw),el('p',line.cue))
 const title=$('#shapeLine').textContent
 if(!line.choices.length){
  sheet(title,original,el('p','Keep your wording. Try the delivery above.'))
  return
 }
 const picker=el('select')
 for(const choice of line.choices)picker.add(new Option(choice.label))
 const label=el('label','Preview an edit')
 label.append(picker)
 const change=el('div','','lineReading preview')
 change.setAttribute('aria-live','polite')
 picker.onchange=()=>{
  const choice=line.choices[picker.selectedIndex]
  change.replaceChildren(el('small',choice.meter),el('strong',choice.text),el('p',choice.note),el('p',choice.cue))
 }
 picker.onchange()
 const apply=btn('Apply to line '+n,()=>{
  if(!currentLine(saved)){close();schedule(true);toast('Your line changed. Preview it again.');return}
  const rows=rowsOf(pad.value),a=rows.slice(0,saved.index).join('\n').length+Number(saved.index>0)
  close()
  replace(line.choices[picker.selectedIndex].text,a,a+line.raw.length)
  $('#undoLine').textContent='Undo line edit'
  pad.focus({preventScroll:true})
  pad.scrollIntoView({block:'center'})
 },'main lineAction')
 sheet(title,original,label,change,apply,btn('Keep original',close,'lineAction'))
}
function nearbyTaps(row){
 const taps={}
 for(let i=row;i>=0&&row-i<64;i--){
  const t=draft.times?.[i]
  if(Number.isFinite(t)&&t>=0)taps[i]=t
 }
 return taps
}
function chooseSource(key){
 pairMode=key
 pairTake=0
 for(const [id,value] of [['pairStarters',''],['pairIdea','idea'],['pairLine','line']])
  $('#'+id).setAttribute('aria-pressed',String(key===value))
}
$('#pairStarters').onclick=()=>{chooseSource('');schedule(true)}
$('#pairIdea').onclick=()=>{chooseSource('idea');schedule(true)}
$('#pairLine').onclick=()=>{chooseSource('line');schedule(true)}
$('#pairSection').onchange=()=>schedule(true)
$('#pairTheme').onchange=()=>{pairTake=0;schedule(true)}
$('#nextPair').onclick=()=>{pairTake=(pairTake+1)%Math.max(pairTotal,1);schedule(true)}
$('#usePair').onclick=()=>{
 if(!preview||!preview.lines.length||!inDirector()||preview.revision!==revision||preview.id!==draft.id||
   preview.row!==pairRow()||preview.text!==pad.value||pad.readOnly){
  schedule(true);return
 }
 const rows=rowsOf(pad.value)
 let row=preview.row
 if(rows[row].trim()&&rows[row+1]==='')row++
 const a=rows.slice(0,row+1).join('\n').length
 const blank=!rows[row].trim()
 // Consume only empty template slots. Keep selected words and all
 // following headers intact, even for a backwards multiline selection.
 const b=a+Number(blank&&preview.lines.length===2&&rows[row+1]==='')
 const undo=preview.reply?'Undo reply':'Undo pair'
 replace((blank?'':'\n')+preview.lines.join('\n'),a,b)
 $('#undoLine').textContent=undo
 pad.focus({preventScroll:true})
 pad.scrollIntoView({block:'center'})
}

function display({lines,ideas,issues,groups,stats,director}){
 const line=lines.find(v=>v.index===cursor())
 if(line)$('#lineCount').textContent='Bar '+line.bar+' · '+line.syllables+' syllables'
 const rhythm=$('#syllables')
 rhythm.replaceChildren()
 const count=line?.syllables||0
 for(let i=0;i<Math.min(count,24);i++){
  const mark=el('i')
  mark.style.animationDelay=i*14+'ms'
  rhythm.append(mark)
 }
 $('#lyricStats').textContent=stats.bars+' bars · '+stats.words+' words · '+bpm()+' BPM'
 if(director){showPair(director);return}
 const box=$('#matches'),bank=$('#starters'),report=$('#report')
 box.replaceChildren();bank.replaceChildren();report.replaceChildren()
 if(ideas.target){
  box.append(el('p','Rhymes for “'+ideas.target+'”'))
  const {perfect,multi,near}=ideas.rhymes
  chips(box,'Perfect',perfect);chips(box,'Multi-syllable',multi);chips(box,'Slant',near)
  if(!perfect.length&&!multi.length&&!near.length)box.append(el('p','Try another word or spelling.'))
 }else box.append(el('p','Write a line or search above.'))
 chips(bank,'On theme',ideas.word_bank)
 chips(bank,'Line endings',ideas.endings.map(x=>x[0]))
 for(const tip of ideas.tips.slice(0,2))bank.append(el('p',tip))
 for(const s of ideas.sketches.slice(0,6))bank.append(btn(s,()=>insert(s),'sketch'))
 const list=$('#checklist')
 list.replaceChildren()
 for(const [label,met] of [
  ['Title',$('#songTitle').value.trim()],['Verse',lines.some(l=>/verse/i.test(l.section))],
  ['Hook',lines.some(l=>/hook|chorus/i.test(l.section))],['8 bars',stats.bars>=8],
  ['Tap synced',lines.length&&lines.every(l=>draft.times[l.index]!=null)]
 ])list.append(el('span',(met?'✓ ':'○ ')+label,met?'met':''))
 const source=pad.value,rows=rowsOf(source)
 for(const l of lines){
  const i=l.index,raw=rows[i],offset=rows.slice(0,i).join('\n').length+(i?1:0)
  const item=el('div','','flowRow')
  const text=btn('',()=>{pad.focus();pad.setSelectionRange(offset,offset+raw.length);pad.scrollIntoView({block:'center'})})
  const chars=Array.from(raw)
  let pos=0
  for(const [a,b,n] of groups[i]||[]){
   const word=el('span',chars.slice(a,b).join(''))
   word.style.color=['#ff987f','#89c5ff','#b2e795','#e3abff','#f7d27d'][n%5]
   text.append(chars.slice(pos,a).join(''),word);pos=b
  }
  text.append(chars.slice(pos).join(''))
  item.append(el('small','Bar '+l.bar+' · '+l.syllables+' syllables'),text)
  for(const issue of issues[i]||[]){
   const d=el('details')
   d.append(el('summary',issue.message))
   for(const fix of issue.suggestions){
    d.append(btn(fix.label+' — '+fix.new_text,()=>{
     if(source!==pad.value)return toast('Wait for the updated flow check.')
     const end=offset+rows.slice(i,i+fix.lines).join('\n').length
     replace(fix.new_text,offset,end);toast('Line updated')
    },'sketch'))
   }
   item.append(d)
  }
  report.append(item)
 }
}

const stage=$('#stage')
let lines=[],next=0,interval,elapsed=0,started=0,active=-2
// A file read or render can finish while the old rehearsal is open.
// Retire its cues before switching drafts or transport clocks.
function endRehearsal(){
 if(!lines.length)return
 clearInterval(interval)
 lines=[]
 if(stage.open)stage.close()
}
function cues(){
 const list=[],seconds=(draft.meter||4)*60/bpm()
 let bar=start()
 rowsOf(pad.value).forEach((s,i)=>{
  const raw=s.trim()
  if(!raw)return
  if(heading(raw)){
   bar=Number(draft.sections[i])||bar
   return
  }
  const match=raw.match(/^\{(\d+(?:\.\d+)?)\}\s*/)
  const text=raw.slice(match?.[0].length||0)
  const span=match?Number(match[1]):bars()
  // A negative desktop beat offset can put the beginning of a line before
  // the recording. Clamp the seek and LRC output, not the line's end.
  const t=draft.times[i]??((draft.offset||0)+(bar-1)*seconds)
  if(text)list.push({i,text,t,duration:span*seconds})
  bar+=span
 })
 return list
}
const playing=()=>track?!audio.paused:!!started
// The transport plays a four-bar passage from t=0. Windows, LRC and saved
// taps use the full song clock, including during a passage rehearsal.
const origin=()=>track?Number(audio.dataset.songOffset??0):0
const time=()=>track?origin()+audio.currentTime:elapsed+(started?(performance.now()-started)/1000:0)
function pause(){
 if(track)audio.pause()
 else{elapsed=time();started=0}
}
function seek(t){
 if(track)audio.currentTime=Number.isFinite(origin())?Math.max(0,t-origin()):0
 else{elapsed=Math.max(0,t);if(started)started=performance.now()}
 active=-2;tick()
}
function tick(){
 const t=time()
 $('#singPlay').textContent=playing()?'Pause':'Play'
 // Legacy clips can play offline before we know where the passage begins.
 if(!Number.isFinite(t)){
  $('#syncInfo').textContent='Open Session to load timing or render a full mix.'
  $('#stamp').disabled=true
  return
 }
 let idx=-1,upcoming=-1
 lines.forEach((l,i)=>{
  if(l.t<=t&&(!lines[idx]||lines[idx].t<=l.t))idx=i
  if(l.t>t&&(!lines[upcoming]||lines[upcoming].t>l.t))upcoming=i
 })
 if(idx>=0&&t>=lines[idx].t+lines[idx].duration)idx=-1
 if(idx!==active){
  active=idx
  const box=$('#cues')
  Array.from(box.children).forEach((b,i)=>b.classList.toggle('current',i===idx))
  const node=box.children[idx>=0?idx:upcoming>=0?upcoming:lines.length-1]
  if(node)box.scrollTop=node.offsetTop-box.clientHeight*.34
 }
 $('#syncInfo').textContent=clock(t)+' · '+(next<lines.length?'Sync line '+(next+1):'All lines synced')
 $('#stamp').disabled=next>=lines.length
}
$('#rehearse').onclick=()=>{
 lines=cues()
 if(!lines.length)return toast('Write at least one line first.')
 elapsed=started=next=0;active=-2
 const box=$('#cues');box.replaceChildren()
 lines.forEach((l,i)=>{
  const b=btn(l.text,()=>{if(lines[i]){next=i;seek(lines[i].t)}})
  b.disabled=!Number.isFinite(origin())
  box.append(b)
 })
 stage.showModal();tick();interval=setInterval(tick,100)
}
$('#exitStage').onclick=()=>stage.close()
stage.onclose=()=>{
 // The browser delivers close asynchronously. A newer transport may own
 // the audio element by then, or another rehearsal may already be open.
 if(stage.open||!lines.length)return
 endRehearsal();pause();schedule()
}
$('#singPlay').onclick=()=>{
 if(!lines.length)return
 if(playing())pause()
 else if(track)audio.play().catch(()=>toast('Press Play in Session first.'))
 else started=performance.now()
 tick()
}
$('#backStart').onclick=()=>{if(lines.length){next=0;seek(0)}}
$('#stamp').onclick=()=>{
 if(next>=lines.length)return
 const t=time()
 if(!Number.isFinite(t))return
 if(next&&t<=lines[next-1].t){$('#syncInfo').textContent='Play past the previous line';return}
 const l=lines[next++]
 past.length=future.length=0
 draft.times[l.i]=l.t=t
 roomTaps.delete(l.i)
 if(clockMatches(roomTake,beatMap?.bpm)&&Number($('#lyricBpm').value)===beatMap.bpm&&
    (draft.meter??4)===4&&(draft.offset??0)===0)
  roomTaps.set(l.i,{map:beatMap,raw:rowsOf(pad.value)[l.i],t,take:roomTake})
 $('#undoLine').hidden=true
 store();tick()
}
$('#resetSync').onclick=()=>{
 if(!lines.length||!confirm('Clear the tapped timings for this draft?'))return
 $('#undoLine').hidden=true
 past.length=future.length=0
 roomTaps.clear()
 draft.times={};store();lines=cues();next=0;seek(0)
}
function stamp(t){
 const cs=Math.round(Math.max(0,t)*100),two=n=>String(n).padStart(2,'0')
 return '['+two(Math.floor(cs/6000))+':'+two(Math.floor(cs/100)%60)+'.'+two(cs%100)+']'
}
$('#sendLyrics').onclick=()=>{
 if(!pad.value.trim())return toast('Write a line first.')
 const send=(ext,text)=>{close();share(new File([text],filename(title(draft))+ext,{type:'text/plain'}))}
 sheet('Share lyrics',btn('Send to Windows',()=>$('#toWindows').click(),'main'),btn('Lyrics · TXT',()=>send('.txt',pad.value)),
  btn('Timed lyrics · LRC',()=>send('.lrc',cues().sort((a,b)=>a.t-b.t).map(l=>stamp(l.t)+l.text).join('\n'))))
}

// Write the desktop Project schema. Tapped cues use samples on Windows, seconds on mobile.
export function windowsProject(rate,beat){
 if(!draft)use(read(last)||{})
 const sr=rate||draft.sr||44100
 const timings=Object.fromEntries(Object.entries(draft.times).map(([i,t])=>[i,Math.round(t*sr)]))
 const project={app:'SIB Studio Mixer',version:1,name:filename(title(draft)),sr,bpm:bpm(),
  time_sig:draft.meter||4,beat_offset_s:draft.offset||0,tracks:[],files:{},
  lyrics:{text:rowsOf(pad.value).join('\n'),title:$('#songTitle').value,artist:draft.artist||'',font_size:draft.fontSize||34,
   start_bar:start(),bars_per_line:bars(),section_bars:draft.sections,timings,
   concept:$('#concept').value,rhyme_mode:modes[$('#rhymeMode').value]||'end',
   rhyme_scheme:schemes[$('#scheme').selectedIndex]}}
 if(!beat?.plan&&beatMap)project.lyrics.flow=beatMap
 if(beat?.plan){
  const chart=checkedMap(beat.flow)
  if(chart)project.beat_flow={...chart,files:['beat']}
  // Like Windows Beat Maker, the full WAV starts on beat one. Passage taps
  // already include their song offset, so only convert seconds to samples.
  const {plan,markers=[]}=beat
  // A small score can also travel in the project alone. Imported audio
  // stays in the separately chosen .sibbeat export.
  if(chart&&plan.sounds&&plan.sounds.drums!=='kit:ref'&&!plan.reference&&!plan.kit_source&&
     !plan.instrument_clip&&!plan.embedded_kit){
   const score=JSON.stringify(plan)
   if(score.length<=524288&&new Blob([score]).size<=524288)project.beat_plan=plan
  }
  // The full mix gets a new chart and clock. Keep existing cues usable for
  // rehearsal, but do not promote unbound times to verified taps on reimport.
  if(Object.keys(timings).length){
   let verified=false
   try{
    const taps=lyricRoom(roomTake,plan.bpm)
    verified=JSON.stringify(taps.data.map)===JSON.stringify(chart)
   }catch{} // An unverified sheet is still a valid export.
   if(!verified)project.lyrics.timings_need_sync=true
  }
  project.bpm=plan.bpm
  project.time_sig=4
  project.beat_offset_s=0
  project.key_root=plan.root
  project.key_scale=plan.scale?.replace(/\b[a-z]/g,c=>c.toUpperCase())
  project.markers=markers.map(([t,name])=>({pos:Math.round(t*sr),name,kind:'section'}))
 }
 return project
}
export function openWriting(doc,{standalone=false}={}){
 if(!doc?.lyrics?.text||typeof doc.lyrics.text!=='string')throw Error('This file has no lyrics. Choose a .sibproj with a written verse or hook.')
 // A sheet can be rehearsed with the beat already playing on this phone.
 attachWriting(standalone?'':track,doc.bpm,undefined,{...doc,lyrics:{...doc.lyrics,title:doc.lyrics.title||doc.name}},
  undefined,!standalone&&!!track)
}
$('#getProject').onclick=()=>$('#lyricFile').click()
$('#lyricFile').onchange=async e=>{
 const file=e.target.files[0];e.target.value=''
 if(!file)return
 try{
  if(!/\.sibproj$/i.test(file.name))throw Error('Open a .sibproj file from SIB Studio Mixer.')
  const doc=JSON.parse(await file.text())
  openWriting(doc)
  toast('Opened lyrics as a new draft')
 }catch(err){toast(err instanceof SyntaxError?'Could not read this project.':err.message)}
}
