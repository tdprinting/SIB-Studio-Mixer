import {$,all,btn,el,clock,toast,sheet,close,pretty} from './ui.js'
import {share} from './storage.js'
import {filename} from './audio.js'

const pad=$('#lyrics'),audio=$('#player'),status=$('#draftStatus')
const prefix='sib-draft-',current='sib-current-draft'
const fields=['songTitle','concept','lyricBpm','firstBar','lineBars','scheme','rhymeMode']
let draft,tempo=100,track='',before,worker,queued,running=false,revision=0,timer,releaseTimer
function read(id){
 try{return JSON.parse(localStorage.getItem(prefix+id))}catch{return null}
}
function store(){
 draft.text=pad.value
 for(const k of fields)draft[k]=$('#'+k).value
 draft.modified=Date.now()
 try{
  localStorage.setItem(prefix+draft.id,JSON.stringify(draft))
  localStorage.setItem(current,draft.id)
  status.textContent='Saved on device'
  return true
 }catch{
  status.textContent='Not saved · export to Files'
  return false
 }
}
function use(d={}){
 draft={id:crypto.randomUUID(),text:'',times:{},sections:{},lyricBpm:tempo,...d}
 pad.value=draft.text
 for(const k of fields){
  const field=$('#'+k)
  if(field.tagName==='SELECT')field.selectedIndex=k==='lineBars'?1:0
  else field.value=k==='firstBar'?'1':''
  if(draft[k]!=null)field.value=draft[k]
 }
 pad.setSelectionRange(pad.value.length,pad.value.length)
 $('#rhymeWord').value=''
 $('#undoLine').hidden=true
 status.textContent=d.modified?'Saved on device':'New draft'
 for(const id of ['matches','starters','report'])$('#'+id).replaceChildren()
 if(d.modified)try{localStorage.setItem(current,d.id)}catch{}
 schedule()
}
let last
try{last=localStorage.getItem(current)}catch{}
export function attachWriting(name,bpm,id,project){
 tempo=Number(bpm)||100
 track=name
 if(!draft)use(read(last)||{})
 if(project?.lyrics?.text){
  const l=project.lyrics
  const times=Object.fromEntries(Object.entries(l.timings||{}).map(([k,v])=>[k,v/(project.sr||48000)]))
  use({songTitle:name,text:String(l.text),times,sections:l.section_bars||{},firstBar:l.start_bar||1,lineBars:l.bars_per_line||1,concept:l.concept||''})
  store()
 }else if(id!==undefined){
  use(read(id)||{id:id||crypto.randomUUID(),songTitle:name})
  draft.linked=true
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
 if(draft.modified)store()
 return draft.id
}
export function writingVisible(visible){
 clearTimeout(releaseTimer)
 if(visible){
  if(!draft)use(read(last)||{})
  $('#rehearse').title=track||'Practice with a timer'
  schedule()
 }else releaseTimer=setTimeout(()=>{
  worker?.terminate();worker=null;running=false;queued=null
 },60000)
}
function title(d){return d.songTitle?.trim()||d.text.split('\n').find(t=>t.trim()&&!t.startsWith('['))?.slice(0,48)||'Untitled song'}
$('#drafts').onclick=()=>{
 const list=[]
 try{
  for(let i=0;i<localStorage.length;i++){
   const key=localStorage.key(i)
   if(key.startsWith(prefix)){const d=read(key.slice(prefix.length));if(d)list.push(d)}
  }
 }catch{}
 sheet('Song drafts',btn('New song',()=>{close();use();store();pad.focus()},'main'),
  ...list.sort((a,b)=>b.modified-a.modified).map(d=>btn((d.id===draft.id?'✓ ':'')+title(d)+' · '+new Date(d.modified).toLocaleDateString(),()=>{close();use(d)})))
}
function number(id,min,max,base){return Math.min(max,Math.max(min,Number($('#'+id).value)||base))}
const bpm=()=>number('lyricBpm',30,300,tempo)
const bars=()=>number('lineBars',.5,4,1)
const start=()=>number('firstBar',1,999,1)
const cursor=()=>pad.value.slice(0,pad.selectionStart).split('\n').length-1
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
  queued={id:revision,line,text,word:$('#rhymeWord').value.trim().split(/\s+/)[0],scheme:$('#scheme').selectedIndex,
   concept:$('#concept').value,mode:$('#rhymeMode').value,bpm:bpm(),bars:bars(),start:start(),sections:draft.sections}
  pump()
 },230)
}
function failed(){
 worker?.terminate();worker=null;running=false
 $('#toolsState').textContent='Writing tools unavailable. Keep writing or reconnect and retry.'
 $('#toolsState').append(btn('Retry',schedule,'text'))
}
function pump(){
 if(running||!queued)return
 if(!worker){
  $('#toolsState').textContent='Opening the English rhyme dictionary…'
  worker=new Worker('words.js')
  worker.onerror=failed
  worker.onmessage=({data})=>{
   running=false
   if(data.failed){failed();return}
   if(data.id===revision){
    $('#toolsState').textContent=''
    display(data.result)
   }
   pump()
  }
 }
 running=true;worker.postMessage(queued);queued=null
}
function changed(){
 const old=draft.text.split('\n'),now=pad.value.split('\n')
 if(old.length!==now.length){
  let a=0,b=0
  while(a<Math.min(old.length,now.length)&&old[a]===now[a])a++
  while(b<Math.min(old.length,now.length)-a&&old.at(-1-b)===now.at(-1-b))b++
  for(const key of ['times','sections']){
   const shifted={}
   for(const [k,v] of Object.entries(draft[key])){
    const i=+k
    if(i<a)shifted[i]=v
    else if(i>=old.length-b)shifted[i+now.length-old.length]=v
    else if(i===a&&a<now.length-b)shifted[a]=v
   }
   draft[key]=shifted
  }
 }
 store();schedule()
}
pad.oninput=()=>{$('#undoLine').hidden=true;changed()}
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
 before=structuredClone(draft)
 pad.setRangeText(value,a,b,'end')
 $('#undoLine').hidden=false
 changed()
}
$('#undoLine').onclick=()=>{use(before);store()}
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
  box.append(el('p','Rhymes for “'+ideas.target+'” · tap to insert'))
  const {perfect,multi,near}=ideas.rhymes
  chips(box,'Perfect',perfect);chips(box,'Multi-syllable',multi);chips(box,'Slant',near)
  if(!perfect.length&&!multi.length&&!near.length)box.append(el('p','Try another word or spelling.'))
 }else box.append(el('p','Start a line or search for a word. Select text in your lyrics to replace it with a rhyme.'))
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
 const source=pad.value,rows=source.split('\n')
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
 const list=[]
 let bar=start()
 pad.value.split('\n').forEach((s,i)=>{
  const raw=s.trim()
  if(!raw)return
  if(/^\[.*\]$/.test(raw)||/^\(.*\)$/.test(raw)||/:$/.test(raw)){
   bar=Number(draft.sections[i])||bar
   return
  }
  const match=raw.match(/^\{(\d+(?:\.\d+)?)\}\s*/)
  const text=raw.slice(match?.[0].length||0)
  const t=draft.times[i]??((bar-1)*240/bpm())
  if(text)list.push({i,text,t})
  bar+=Number(match?.[1])||bars()
 })
 return list
}
const playing=()=>track?!audio.paused:!!started
const time=()=>track?audio.currentTime:elapsed+(started?(performance.now()-started)/1000:0)
function pause(){
 if(track)audio.pause()
 else{elapsed=time();started=0}
}
function seek(t){
 if(track)audio.currentTime=t
 else{elapsed=t;if(started)started=performance.now()}
 active=-2;tick()
}
function tick(){
 const t=time()
 let idx=-1
 lines.forEach((l,i)=>{if(l.t<=t&&(!lines[idx]||lines[idx].t<=l.t))idx=i})
 if(idx!==active){
  active=idx
  const box=$('#cues')
  Array.from(box.children).forEach((b,i)=>b.classList.toggle('current',i===idx))
  const node=box.children[Math.max(idx,0)]
  if(node)box.scrollTop=node.offsetTop-box.clientHeight*.34
 }
 $('#syncInfo').textContent=clock(t)+' · '+(next<lines.length?'Sync line '+(next+1):'All lines synced')
 $('#stamp').disabled=next>=lines.length
 $('#singPlay').textContent=playing()?'Pause':'Play'
}
$('#rehearse').onclick=()=>{
 lines=cues()
 if(!lines.length)return toast('Write at least one line first.')
 elapsed=started=next=0;active=-2
 const box=$('#cues');box.replaceChildren()
 lines.forEach((l,i)=>box.append(btn(l.text,()=>{next=i;seek(l.t)})))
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
 if(next&&t<=lines[next-1].t){$('#syncInfo').textContent='Play past the previous line';return}
 const l=lines[next++]
 draft.times[l.i]=l.t=t
 store();tick()
}
$('#resetSync').onclick=()=>{
 if(!confirm('Clear the tapped timings for this draft?'))return
 draft.times={};store();lines=cues();next=0;seek(0)
}
function stamp(t){
 const cs=Math.round(t*100),two=n=>String(n).padStart(2,'0')
 return '['+two(Math.floor(cs/6000))+':'+two(Math.floor(cs/100)%60)+'.'+two(cs%100)+']'
}
$('#sendLyrics').onclick=()=>{
 if(!pad.value.trim())return toast('Write a line first.')
 const send=(ext,text)=>{close();share(new File([text],filename(title(draft))+ext,{type:'text/plain'}))}
 sheet('Share lyrics',btn('Lyrics · TXT',()=>send('.txt',pad.value)),
  btn('Timed lyrics · LRC',()=>send('.lrc',cues().sort((a,b)=>a.t-b.t).map(l=>stamp(l.t)+l.text).join('\n'))))
}
