import {$,btn,el,label,select,pretty,icon,clock} from './ui.js'
const parts={drums:'Drums',bass:'Bass',melody:'Melody',chords:'Chords',counter:'Reply',fx:'FX'}
const row=(...items)=>{const r=el('div','','row');r.append(...items);return r}
function panel(title,symbol){
 const d=el('details'),s=el('summary',title);icon(s,symbol);d.append(s);$('#edits').append(d);return d
}
function toggle(text,on,change){
 const c=el('input');c.type='checkbox';c.checked=on;c.onchange=()=>change(c.checked)
 const l=el('label','','switch');l.append(c,document.createTextNode(text));return l
}
export function editor(info,catalog,apply,render,part,undo){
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
 }
 voiceBox.append(fxFields)
 if(!full)actions.append(btn('Render full '+(p.length.startsWith('loop')?'loop':'song'),()=>render('full'),'main'))
 else if(p.length.startsWith('loop')&&!p.custom_sections)actions.append(btn('Expand into full song',()=>apply({form:'auto_song'},'full'),'main'))
 if(undo)actions.append(btn('Undo last edit',undo,'text'))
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
 const mix=panel('Mixer & variations','sliders')
 const ops={gains:{...p.gains},layers:{}}
 const muted=new Set(p.mixer?.solo?.length?Object.keys(parts).filter(k=>!p.mixer.solo.includes(k)):p.mixer?.muted||[])
 for(const [key,labelText] of Object.entries(parts)){
  const name=singers.includes(key)?'Vocals':labelText
  const f=el('input');f.type='range';f.min=0;f.max=150;f.value=Math.round(100*(p.gains[key]??1));f.setAttribute('aria-label',name+' volume')
  const l=el('label',name),value=el('small',f.value+'%')
  f.oninput=()=>{ops.gains[key]=Number(f.value)/100;value.textContent=f.value+'%'}
  const mute=btn('Mute',()=>{if(muted.has(key))muted.delete(key);else muted.add(key);mute.setAttribute('aria-pressed',muted.has(key));ops.muted=[...muted]})
  mute.setAttribute('aria-pressed',muted.has(key))
  const r=row(l,f,value,mute);r.classList.add('bus');mix.append(r)
  if(key==='fx')continue
  const reroll=btn('Vary '+name.toLowerCase(),()=>apply({reroll:key}))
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
  const choices=k==='drums'?catalog.kits:{...catalog.sounds,...Object.fromEntries(['808','sub','piano','pad','arp','bell',...catalog.synths].map(k=>['synth:'+k,pretty(k)]))}
  const id=p.sounds[k],sel=select('change-'+k,{[id]:choices[id]||id,...choices},id)
  sel.onchange=()=>changes.sounds[k]=sel.value
  fields.append(label(v,sel))
 }
 for(const [k,title,choices,initial] of [['voice','Vocals',catalog.vocals,p.vocal_hook?.mode||'off'],['fills','Fills',catalog.fills,p.rhythm?.fills],['bass','Bass line',catalog.bass,p.rhythm?.bass]]){
  const s=select('change-'+k,choices,initial);s.onchange=()=>changes[k]=s.value;fields.append(label(title,s))
 }
 inst.append(btn('Apply sounds',()=>apply(changes),'main'))
 if(info.solo)inst.append(btn('New guitar solo',()=>apply({solo:true})))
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
   const r=row(title,input,up,dupe,remove);r.style.marginBottom='7px';list.append(r)
  })
 }
 draw()
 form.append(el('p','Edit bar counts, move sections up, duplicate or remove them.'),list,btn('Render arrangement',()=>apply({sections},'full'),'main'))
 const chord=panel('Chord progression','keys'),bars=Array.from({length:p.loop_bars},(_,i)=>'Bar '+(i+1))
 const bar=select('chordBar',bars,0),degree=select('degree',['I','II','III','IV','V','VI','VII']),quality=select('quality',catalog.qualities)
 bar.onchange=()=>{const i=+bar.value;degree.value=p.progression[i%p.progression.length];quality.value=p.chord_qualities?.[i%p.chord_qualities.length]||'auto'}
 bar.onchange();chord.append(row(bar,degree),quality,btn('Update chord',()=>apply({chord:[+bar.value,+degree.value,quality.value]}),'main'))
 if(!info.grid?.length)return
 const grid=structuredClone(info.grid),seq=panel('Drum sequencer','wave'),g=el('div','','grid')
 const position=select('drumBar',grid.map((_,i)=>'Bar '+(i+1)),0)
 const tool=select('hitType',['Toggle','Soft','Accent','Double','Triplet','Roll'])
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
    },i%4===0?'beat':'')
    function paint(){pad.setAttribute('aria-pressed',hit.on);pad.textContent=hit.on&&hit.div>1?'×'+hit.div:''}
    pad.setAttribute('aria-label',name+' step '+(i+1));paint();g.append(pad)
   })
  }
 }
 position.onchange=show;show()
 seq.append(row(position,tool),g,btn('Apply pattern',()=>apply({grid}),'main'))
}
