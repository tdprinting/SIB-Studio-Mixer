import {$,btn,el,label,select,pretty,icon,clock,toast} from './ui.js'
import {noteEditor} from './notes.js'
const parts={drums:'Drums',bass:'Bass',melody:'Melody',chords:'Chords',counter:'Reply',fx:'FX'}
const row=(...items)=>{const r=el('div','','row');r.append(...items);return r}
function panel(title,symbol){
 const d=el('details'),s=el('summary',title);icon(s,symbol);d.append(s);$('#edits').append(d);return d
}
function toggle(text,on,change){
 const c=el('input');c.type='checkbox';c.checked=on;c.onchange=()=>change(c.checked)
 const l=el('label','','switch');l.append(c,document.createTextNode(text));return l
}
function performance(info,catalog,apply){
 const p=info.plan
 for(const [group,fields] of Object.entries(info.controls||{})){
  const box=panel(group,group==='Song structure'?'stack':'sliders')
  const settings={},masks={},choices=el('div','','fields')
  const values=Object.fromEntries(fields.map(f=>[f.key,f.value]))
  function sync(){
   // A bypassed option keeps its saved value. Never send a hidden edit to the renderer.
   fields.forEach(({key,when,value},i)=>{
    const hidden=Object.entries(when||{}).some(([source,allowed])=>!allowed.includes(values[source]))
    choices.children[i].hidden=hidden
    if(hidden||values[key]===value)delete settings[key]
    else settings[key]=values[key]
   })
  }
  for(const field of fields){
   const {key,value,label:title}=field
   const update=next=>{values[key]=next;sync()}
   if(!field.choices){
    const check=toggle(title,value,update)
    check.firstChild.id='edit-'+key
    choices.append(check)
   }else{
    const s=select('edit-'+key,field.choices.map(pair=>pair[1]),field.choices.findIndex(([k])=>k===value))
    s.onchange=()=>update(field.choices[+s.value][0])
    choices.append(label(title,s))
   }
  }
  sync()
  box.append(choices)
  if(group==='Effects & sends'){
   if(p.effect&&p.effect.mode!==info.effect)box.append(el('p','The selected effect is bypassed by the current routing.'))
   for(const [key,title] of Object.entries(catalog.masks)){
    const selected=new Set(p.design?.sends?.[key]||[])
    const r=el('div','','fields sends')
    for(const id of catalog.sendParts)r.append(toggle(info.vocalParts.includes(id)?'Vocals':parts[id],selected.has(id),on=>{
     if(on)selected.add(id);else selected.delete(id)
     masks[key]=[...selected]
    }))
    box.append(el('b',title),r)
   }
  }
  box.append(btn('Apply '+group.toLowerCase(),()=>{
   if(!Object.keys(settings).length&&!Object.keys(masks).length)return toast('Choose a setting to change.')
   apply({settings,masks})
  },'main'))
 }
}
export function editor(info,catalog,apply,render,part,undo,listen,rate){
 const p=info.plan,box=$('#edits'),actions=$('#songActions')
 box.replaceChildren();actions.replaceChildren()
 const full=part==='full'
 const voiceBox=$('#voiceControl')
 voiceBox.replaceChildren()
 // Keep the last rendered choice visible if the user cancels the render.
 function layerChoice(id,title,choices,current,edit){
  const control=select(id,choices,current)
  control.onchange=()=>{
   const next=control.value
   control.value=current
   apply(edit(next),part,title+' · '+choices[next])
  }
  return label(title,control)
 }
 // Earlier device-library entries don't have the vocalParts field.
 const singers=info.vocalParts??Object.keys(p.sounds).filter(k=>['live:voxair','synth:choir','sf:0:52','sf:0:53','sf:0:54','sf:0:91','dexed:29'].includes(p.sounds[k]))
 if(singers.length||!p.edited_parts?.includes('counter')){
  const on=singers.some(k=>p.mixer?.solo?.length?p.mixer.solo.includes(k):!p.mixer?.muted?.includes(k))
  const button=btn('Beat vocals',()=>apply(singers.length?{beatVocals:!on}:{voice:'refrain',beatVocals:true}),'vocalSwitch')
  button.setAttribute('role','switch')
  button.setAttribute('aria-checked',on)
  button.setAttribute('aria-label','Beat vocals')
  icon(button,'mic')
  button.append(el('span',on?'On':'Off'))
  voiceBox.append(button)
  if(on){
   const voiceFields=el('div','','fields')
   if(p.vocal_hook&&!p.edited_parts?.includes('counter')){
    const styles={...catalog.vocals}
    delete styles.off
    voiceFields.append(layerChoice('sessionVoice','Vocal style',styles,p.vocal_hook.mode,voice=>({voice})))
   }
   for(const key of singers){
    const current=Math.round(100*(p.gains[key]??1))
    const gains=Object.fromEntries([25,50,75,100,125,150,current].map(n=>[n,n+'%']))
    const title=singers.length===1?'Vocal level':parts[key]+' vocals'
    voiceFields.append(layerChoice('level-'+key,title,gains,current,n=>({gains:{[key]:+n/100}})))
   }
   voiceBox.append(voiceFields)
  }
 }
 const scene=p.ambience?.scene||'off'
 const scenes={...catalog.ambience}
 delete scenes.auto
 const fxFields=el('div','','fields')
 fxFields.append(layerChoice('sessionScene','Atmospheric FX',scenes,scene,scene=>({scene})))
  if(scene!=='off'&&catalog.ambienceLevels){
   fxFields.append(layerChoice('sessionSceneLevel','Atmosphere level',catalog.ambienceLevels,
    p.ambience.level,sceneLevel=>({sceneLevel})))
   fxFields.append(btn('Vary atmosphere',()=>apply({shuffleScene:true},part,'New atmosphere'),'text'))
 }
 voiceBox.append(fxFields)
 if(!full)actions.append(btn('Render full '+(p.length.startsWith('loop')?'loop':'song'),()=>render('full'),'main'))
 else if(p.length.startsWith('loop')&&!p.custom_sections)actions.append(btn('Expand into full song',()=>apply({form:'auto_song'},'full'),'main'))
  if(undo)actions.append(btn('Undo last edit',undo,'text'))
  if(full&&info.passages?.length)actions.append(btn('Audition four bars',()=>render(info.passages.includes('Hook')?'Hook':info.passages[0]),'text'))
 const loc=$('#locations');loc.replaceChildren()
 if(full){
  for(const [t,name] of info.markers){
   const b=btn(name+' · '+clock(t),()=>{$('#player').currentTime=t;$('#player').play().catch(()=>{})})
   b.dataset.start=t;loc.append(b)
  }
 }else{
  for(const name of info.passages){
   const b=btn(name,()=>render(name));b.setAttribute('aria-pressed',name===part);loc.append(b)
  }
 }
 const summary=panel('Take details & ratings','heart')
  const seed=p.session_seed==null?'':`Session seed ${p.session_seed} · `
  summary.append(el('p',p.idea||'Custom beat'),el('p',`${p.bpm} BPM · ${info.parts.reduce((n,s)=>n+s[1],0)} bars · ${seed}Take seed ${p.seed}`))
 for(const [k,id] of Object.entries(info.substitutions||{}))summary.append(el('p',`${parts[k]}: hearing ${catalog.sounds[id]||catalog.kits[id]||id} here. Your desktop sound stays in the plan.`))
 const votes=row(btn('More like this',()=>rate(true)),btn('Less like this',()=>rate(false)))
 votes.classList.add('equal');summary.append(votes,el('p','Ratings guide future beats on this device.'))
 const mix=panel('Mixer & variations','sliders')
 const ops={gains:{...p.gains},layers:{}}
 const muted=new Set(p.mixer?.muted||[]),solos=new Set(p.mixer?.solo||[])
 for(const [key,labelText] of Object.entries(parts)){
  const name=singers.includes(key)?'Vocals':labelText
  const f=el('input');f.type='range';f.min=0;f.max=150;f.value=Math.round(100*(p.gains[key]??1));f.setAttribute('aria-label',name+' volume')
  const l=el('label',name),value=el('small',f.value+'%')
  f.oninput=()=>{ops.gains[key]=Number(f.value)/100;value.textContent=f.value+'%'}
  const mute=btn('Mute',()=>{if(muted.has(key))muted.delete(key);else muted.add(key);mute.setAttribute('aria-pressed',muted.has(key));ops.muted=[...muted]})
  mute.setAttribute('aria-pressed',muted.has(key))
  const r=row(l,f,value,mute);r.classList.add('bus');mix.append(r)
  if(key==='fx')continue
  const solo=btn('Solo',()=>{if(solos.has(key))solos.delete(key);else solos.add(key);solo.setAttribute('aria-pressed',solos.has(key));ops.solos=[...solos]})
  solo.setAttribute('aria-pressed',solos.has(key));r.append(solo)
  const reroll=btn('Vary '+name.toLowerCase(),()=>{
   const written=(info.written||p.edited_parts||[]).includes(key)
    ||key==='drums'&&!!p.rhythm?.hook_edits||key==='melody'&&!!(p.instrument_clip||p.sketch?.follow)
   if(written&&!confirm(`Replace your ${name.toLowerCase()} edits with a new performance?`))return
   apply({reroll:key,replaceWritten:written})
  })
  const k=p.sounds[key],s=el('small',catalog.sounds[k]||catalog.kits[k]||k)
  const sub=row(s,reroll);sub.classList.add('apart','bus');sub.style.border='0';sub.style.paddingTop='0';mix.append(sub)
 }
 if(info.studio)mix.append(toggle('Studio balance',!!p.design.production_mix,x=>ops.studio=x))
 if(p.treatment)mix.append(toggle('Studio texture',p.treatment.enabled,x=>ops.texture=x))
 for(const [k,v] of Object.entries(info.layers))mix.append(toggle(v,!p.vocal_hook.muted?.includes(k),x=>ops.layers[k]=x))
 mix.append(btn('Apply mix',()=>apply(ops),'main'))
 const inst=panel('Sounds & rhythm','keys'),fields=el('div','','fields'),changes={sounds:{}}
 inst.append(fields)
 for(const [k,v] of Object.entries(parts)){
  if(k==='fx'||k==='counter'&&p.vocal_hook)continue
  const choices=k==='drums'?(p.embedded_kit?{'kit:ref':'My sampled kit',...catalog.kits}:catalog.kits):k==='bass'?catalog.bassSounds:catalog.melodic
  const id=p.sounds[k],sel=select('change-'+k,{[id]:choices[id]||id,...choices},id,
   choices===catalog.melodic?catalog.instrumentGroups:null)
  sel.onchange=()=>changes.sounds[k]=sel.value
  const field=el('div','','sound')
   const controls=row(btn('Hear',()=>listen({action:'audition',sound:choices[sel.value]?sel.value:info.substitutions?.[k]||sel.value,root:p.root,
    ...(sel.value==='kit:ref'&&p.embedded_kit?{plan:p}:{})}),'text'))
  if(k!=='drums')for(const delta of [-1,1]){
   const b=btn(delta<0?'−8ve':'+8ve',()=>apply({octave:[k,delta]}),'text')
   b.setAttribute('aria-label',v+(delta<0?' down':' up')+' an octave');controls.append(b)
  }
  field.append(label(v,sel),controls);fields.append(field)
 }
 for(const [k,title,choices,initial] of [['voice','Vocals',catalog.vocals,p.vocal_hook?.mode||'off'],['fills','Fills',catalog.fills,p.rhythm?.fills],['bass','Bass line',catalog.bass,p.rhythm?.bass]]){
  if(k==='voice'?p.edited_parts?.includes('counter'):p.edited_parts?.some(part=>['drums','bass'].includes(part)))continue
  const s=select('change-'+k,choices,initial);s.onchange=()=>changes[k]=s.value;fields.append(label(title,s))
 }
 inst.append(btn('Apply sounds',()=>apply(changes),'main'))
 inst.append(row(btn('Recorded band',()=>apply({recast:'session'})),btn('Acoustic band',()=>apply({recast:'acoustic'}))))
 if(info.solo)inst.append(row(btn('New guitar solo',()=>apply({solo:true})),btn('Restore solo',()=>apply({solo:'restore'}))))
 if(info.canFollow)inst.append(btn('Follow melody accents',()=>apply({follow:true})))
 performance(info,catalog,apply)
 const form=panel('Arrange sections','stack'), sections=structuredClone(info.parts)
 const list=el('div')
 function draw(){
  list.replaceChildren()
  sections.forEach(([name,bars],i)=>{
   const input=el('input');input.type='number';input.min=1;input.max=32;input.value=bars;input.style.width='68px';input.setAttribute('aria-label',name+' bars')
   input.onchange=()=>sections[i][1]=Math.max(1,Math.min(32,Math.round(+input.value||1)))
   const up=btn('↑',()=>{if(i){sections.splice(i-1,0,sections.splice(i,1)[0]);draw()}})
   const dupe=btn('+',()=>{sections.splice(i+1,0,structuredClone(sections[i]));draw()})
   const remove=btn('−',()=>{if(sections.length>1){sections.splice(i,1);draw()}})
   const title=el('span',name);title.style.flex='1'
   const r=row(title,input,up,dupe,remove);r.classList.add('sectionRow')
   const players=el('details'),inputs=el('div','','fields sends')
   players.append(el('summary','Players'),inputs)
   const chosen=new Set(sections[i][3])
   for(const [key,name] of Object.entries(parts)){
    if(key==='fx')continue
    const soft=key==='melody'&&chosen.has('melody_soft')
    inputs.append(toggle(name,chosen.has(key)||soft,on=>{
     const value=soft?'melody_soft':key
     if(on)chosen.add(value)
     else{chosen.delete(key);chosen.delete(value)}
     sections[i][3]=[...chosen]
    }))
   }
   list.append(r,players)
  })
 }
 draw()
 form.append(el('p','Edit bar counts, move sections up, duplicate or remove them.'),list,btn('Render arrangement',()=>apply({sections},'full'),'main'))
 const chord=panel('Chord progression','keys'),bars=Array.from({length:p.loop_bars},(_,i)=>'Bar '+(i+1))
 if(info.chords?.length){
  let cursor=0
  const cards=el('div','','chordCards')
  for(const [i,[name,count]] of info.parts.entries()){
   const line=info.chords.slice(cursor,cursor+count)
   const card=el('div');card.append(el('small',info.markers[i]?.[1]||name),el('p',line.join('  ·  ')))
   cards.append(card);cursor+=count
  }
  chord.append(cards)
 }
 const bar=select('chordBar',bars,0),degree=select('degree',['I','II','III','IV','V','VI','VII']),quality=select('quality',catalog.qualities)
 bar.onchange=()=>{const i=+bar.value;degree.value=p.progression[i%p.progression.length];quality.value=p.chord_qualities?.[i%p.chord_qualities.length]||'auto'}
  bar.onchange();chord.append(row(bar,degree),quality,btn('Update chord',()=>{
   const written=!!p.edited_parts?.includes('chords')
   if(written&&!confirm(`Replace your written chords in bar ${+bar.value+1}?`))return
   apply({chord:[+bar.value,+degree.value,quality.value],replaceWritten:written})
  },'main'))
 if(info.notes)noteEditor(panel('Edit notes','keys'),info,parts,apply,listen)
 if(!info.grid?.length)return
 const grid=structuredClone(info.grid),seq=panel('Drum sequencer','wave'),g=el('div','','grid')
 const position=select('drumBar',grid.map((_,i)=>'Bar '+(i+1)),0)
 const tool=select('hitType',['Toggle','Soft','Accent','Double','Triplet','Roll'])
 let sound=true,hooksOnly=!!info.canHook
 function show(){
  g.replaceChildren()
  for(const [name,cells] of Object.entries(grid[+position.value])){
   g.append(el('b',pretty(name)))
   cells.forEach((hit,i)=>{
    const pad=btn('',()=>{
      const preset=+tool.value
      if(!preset)hit.on=!hit.on
       else Object.assign(hit,{on:true,vel:preset===1?55:preset===2?115:85,div:Math.max(1,preset-1)})
       paint()
       if(sound&&hit.on)listen({grid,bar:+position.value,voice:name,step:i})
    },i%4===0?'beat':'')
    function paint(){pad.setAttribute('aria-pressed',hit.on);pad.textContent=hit.on&&hit.div>1?'×'+hit.div:''}
    pad.setAttribute('aria-label',name+' step '+(i+1));paint();g.append(pad)
   })
  }
 }
 position.onchange=show;show()
 seq.append(row(position,tool),g,toggle('Hear active steps',true,x=>sound=x))
 if(info.canHook)seq.append(toggle('Change hooks only',hooksOnly,x=>hooksOnly=x))
 seq.append(btn('Apply pattern',()=>apply({grid,hooksOnly}),'main'))
}
