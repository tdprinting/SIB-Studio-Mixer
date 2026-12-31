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
let draft,tempo=100,track='',before,worker,queued,running=false,revision=0,timer,releaseTimer
function read(id){
 if(unsaved.has(id))return unsaved.get(id)
 try{return JSON.parse(localStorage.getItem(prefix+id))}catch{return null}
}
function collect(){
 draft.text=pad.value
 for(const k of fields)draft[k]=$('#'+k).value
}
function savedState(){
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
 excerpt();collect()
 draft.modified=Date.now()
 return persist()
}
function use(d={}){
 past.length=future.length=0
 input=before=undefined
 draft={id:crypto.randomUUID(),text:'',times:{},sections:{},lyricBpm:tempo,...d}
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
export function rememberWriting(snapshot){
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
export function attachWriting(name,bpm,id,project,snapshot){
 tempo=Number(bpm)||100
 track=name
 savedCopy=snapshot
 if(!draft)use(read(last)||{})
 if(project?.lyrics?.text){
  const l=project.lyrics
  const sr=Number(project.sr)||44100
  const times=Object.fromEntries(Object.entries(l.timings||{}).filter(([k,v])=>
   /^\d+$/.test(k)&&v!=null&&String(v).trim()&&Number.isFinite(+v)&&+v>=0).map(([k,v])=>[k,v/sr]))
  use({songTitle:l.title||name,text:String(l.text),times,sections:l.section_bars||{},firstBar:l.start_bar||1,
   lineBars:l.bars_per_line||1,concept:l.concept||'',artist:l.artist||'',fontSize:l.font_size||34,
   scheme:$('#scheme').options[Math.max(0,schemes.indexOf(l.rhyme_scheme))].value,
   rhymeMode:Object.keys(modes).find(k=>modes[k]===l.rhyme_mode)||'end',
   meter:Number(project.time_sig)||4,offset:Number(project.beat_offset_s)||0,sr,linked:true})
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
 draftId()
 collect()
 return structuredClone(draft)
}
export function writingVisible(visible){
 clearTimeout(releaseTimer)
 if(visible){
  if(!draft)use(read(last)||{})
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
function schedule(){
 revision++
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
  pump()
 },230)
}
function failed(){
 releaseWriting()
 $('#toolsState').textContent='Writing tools unavailable. Keep writing or reconnect and retry.'
 $('#toolsState').append(btn('Retry',schedule,'text'))
}
function pump(){
 if(running||!queued)return
 if(!worker){
  $('#toolsState').textContent='Loading rhymes…'
  try{worker=new Worker('words.js')}catch{failed();return}
  const active=worker
  worker.onerror=worker.onmessageerror=()=>{if(worker===active)failed()}
  worker.onmessage=({data})=>{
   if(worker!==active)return
   running=false
   if(!data?.result||data.failed){failed();return}
   if(data.id===revision){
    $('#toolsState').textContent=''
    display(data.result)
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
 for(const other of all('#assist button')){
  other.setAttribute('aria-pressed',other===b)
  $('#'+other.dataset.pane).hidden=other!==b
 }
}
function replace(value,a=pad.selectionStart,b=pad.selectionEnd){
 before=timingState()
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
function display({lines,ideas,issues,groups,stats}){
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
  const b=btn(l.text,()=>{next=i;seek(l.t)})
  b.disabled=!Number.isFinite(origin())
  box.append(b)
 })
 stage.showModal();tick();interval=setInterval(tick,100)
}
$('#exitStage').onclick=()=>stage.close()
stage.onclose=()=>{clearInterval(interval);pause();schedule()}
$('#singPlay').onclick=()=>{
 if(playing())pause()
 else if(track)audio.play().catch(()=>toast('Press Play in Session first.'))
 else started=performance.now()
 tick()
}
$('#backStart').onclick=()=>{next=0;seek(0)}
$('#stamp').onclick=()=>{
 if(next>=lines.length)return
 const t=time()
 if(!Number.isFinite(t))return
 if(next&&t<=lines[next-1].t){$('#syncInfo').textContent='Play past the previous line';return}
 const l=lines[next++]
 past.length=future.length=0
 draft.times[l.i]=l.t=t
 $('#undoLine').hidden=true
 store();tick()
}
$('#resetSync').onclick=()=>{
 if(!confirm('Clear the tapped timings for this draft?'))return
 $('#undoLine').hidden=true
 past.length=future.length=0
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
 if(beat?.plan){
  // Like Windows Beat Maker, the full WAV starts on beat one. Passage taps
  // already include their song offset, so only convert seconds to samples.
  const {plan,markers=[]}=beat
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
 attachWriting(standalone?'':track,doc.bpm,undefined,{...doc,lyrics:{...doc.lyrics,title:doc.lyrics.title||doc.name}})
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
