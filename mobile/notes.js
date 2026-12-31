import {btn,el,label,select,toast} from './ui.js'

const name=n=>['C','C♯','D','D♯','E','F','F♯','G','G♯','A','A♯','B'][n%12]+(Math.floor(n/12)-1)
const num=(title,min,max,value,step=1)=>{
 const control=el('input')
 Object.assign(control,{type:'number',min,max,value,step,inputMode:step===1?'numeric':'decimal'})
 return label(title,control)
}
// Keep full-precision performed notes, including strum offsets and bass slide targets.
// Only a touched track becomes a manual piano roll on the saved take.
export function noteEditor(box,info,parts,apply,listen){
 const notes=structuredClone(info.notes),dirty=new Set(),size=info.plan.loop_bars
 const track=select('noteTrack',Object.fromEntries(Object.keys(notes).map(k=>[k,parts[k]])),'melody')
 const bar=select('noteBar',Array.from({length:size},(_,i)=>'Bar '+(i+1)),0)
 const heading=el('div','','fields'),cells=el('div','','chips'),form=el('div','','fields')
 const hear=btn('Hear bar',()=>listen({track:track.value,notes:notes[track.value],start:16*+bar.value,length:16}))
 const add=btn('Add note',()=>{
  const key=track.value,item=[16*+bar.value,2,key==='bass'?36:60,88]
  if(key==='bass')item.push(null)
  notes[key].push(item);dirty.add(key);draw(item)
 })
 const actions=el('div','','row equal')
 actions.append(hear,add)
 heading.append(label('Player',track),label('Position',bar))
 function draw(selected){
  const key=track.value,start=16*+bar.value
  const line=notes[key].filter(n=>Math.floor(n[0]/16)===+bar.value).sort((a,b)=>a[0]-b[0]||a[2]-b[2])
  selected??=line[0]
  cells.replaceChildren();form.replaceChildren()
  for(const n of line){
   const cell=btn(`${name(n[2])} · ${+(n[0]-start+1).toFixed(2)}`,()=>{
    draw(n);listen({track:key,notes:[n]})
   })
   cell.setAttribute('aria-pressed',n===selected);cells.append(cell)
  }
  if(!selected){cells.append(el('p','No notes in this bar.'));return}
  const fields=[num('Step · 1 to 16',1,16.99999,selected[0]-start+1,'any'),
   num('Length · 16ths',.01,size*16,selected[1],'any'),num('MIDI pitch',0,127,selected[2]),num('Velocity',1,127,selected[3])]
  if(key==='bass')fields.push(num('Glide from · MIDI',0,127,selected[4]??''))
  fields.forEach((field,i)=>{
   const input=field.lastChild
   input.onchange=()=>{
    const v=input.value
    if(!input.checkValidity()||v===''&&i!==4){draw(selected);return}
    selected[i]=v===''?null:i===0?start+Number(v)-1:Number(v)
    dirty.add(key)
    const b=cells.querySelector('[aria-pressed=true]')
    b.textContent=`${name(selected[2])} · ${+(selected[0]-start+1).toFixed(2)}`
   }
   form.append(field)
  })
  form.append(btn('Hear note',()=>listen({track:key,notes:[selected]})),btn('Remove note',()=>{
   notes[key].splice(notes[key].indexOf(selected),1);dirty.add(key);draw()
  }))
 }
 track.onchange=bar.onchange=()=>draw()
 function hasChanges(key){
  const source=info.notes[key],rows=notes[key]
  // Adding then removing a note, or putting a control back, must not
  // turn a generated part into a permanent manual performance.
  return rows.length!==source.length||rows.some((n,j)=>n.length!==source[j].length||
   n.some((v,i)=>v!==source[j][i]&&!(i===0&&Math.abs(v-source[j][i])<1e-12)))
 }
 box.append(el('p','Tap a note to hear it. Applying changes replaces automatic writing for the edited player.'),heading,cells,form,actions,
  btn('Apply notes',()=>{
   const changed={}
   for(const key of dirty)if(hasChanges(key))changed[key]=notes[key].slice().sort((a,b)=>a[0]-b[0]||a[2]-b[2])
   if(!Object.keys(changed).length)return toast('Change a note first.')
   apply({notes:changed})
  },'main'))
 draw()
 return ()=>[...dirty].some(hasChanges)
}
