import {$,btn,el,toast,error,icon} from './ui.js'
let database
function open(){
 return database??=new Promise((resolve,reject)=>{
  const r=indexedDB.open('sib-mobile-v1',1)
  r.onupgradeneeded=()=>r.result.createObjectStore('songs',{keyPath:'id'})
  r.onsuccess=()=>resolve(r.result)
  r.onerror=()=>reject(r.error)
 })
}
async function tx(mode,fn){
 const db=await open()
 return new Promise((ok,no)=>{
  const t=db.transaction('songs',mode),r=fn(t.objectStore('songs'))
  t.oncomplete=()=>ok(r.result)
  t.onabort=()=>no(t.error||new Error('This device could not store the file. Use Export to save in Files.'))
 })
}
export async function save(item){
 const id=crypto.randomUUID()
 // Keep the song and its audio together even if the device runs out of space.
 // Use a buffer because older Safari releases cannot reliably persist Blobs.
 const data=await item.audio.arrayBuffer()
 await tx('readwrite',s=>{
   s.put({id:'audio-'+id,data,editor:item.editor})
    return s.put({id,name:item.name,draftId:item.draftId,plan:item.plan,part:item.part,medium:item.medium,created:Date.now(),type:item.audio.type})
 })
 return id
}
export function loadAudio(id){return tx('readonly',s=>s.get('audio-'+id))}
function filterLibrary(){
 const q=$('#search').value.trim().toLowerCase()
 const fav=$('#favorites').getAttribute('aria-pressed')==='true'
 let shown=0
 for(const row of $('#saved').querySelectorAll('.item')){
  row.hidden=(fav&&row.dataset.favorite!=='true')||!row.dataset.key.includes(q)
  if(!row.hidden)shown++
 }
 if($('#noResults'))$('#noResults').hidden=!!shown
}
$('#search').oninput=filterLibrary
$('#favorites').onclick=e=>{
 const b=e.currentTarget
 b.setAttribute('aria-pressed',b.getAttribute('aria-pressed')!=='true')
 filterLibrary()
}
let revision=0
export async function library(load){
 const current=++revision
 const box=$('#saved')
 box.replaceChildren()
 const keys=await tx('readonly',s=>s.getAllKeys())
 const list=await Promise.all(keys.filter(id=>!id.startsWith('audio-')).map(id=>tx('readonly',s=>s.get(id))))
 if(current!==revision)return
 $('#find').hidden=!list.length
 if(!list.length)box.append(el('p','Saved beats appear here.'))
 for(const item of list.sort((a,b)=>b.created-a.created)){
  const row=el('div','','item'),b=btn(item.name,()=>load(item))
  row.dataset.medium=item.medium||(item.plan?'vinyl':'cd')
  b.append(el('small',new Date(item.created).toLocaleDateString()+' · '+(item.plan?item.plan.bpm+' BPM · '+item.part:item.medium==='tape'?'Project preview':'Audio')))
  row.dataset.key=(item.name+' '+(item.plan?.bpm||'')+' BPM '+(item.plan?.style||'')).toLowerCase()
  const heart=btn('',async()=>{
   heart.disabled=true
   try{
    const next={...item,favorite:!item.favorite}
    await tx('readwrite',s=>s.put(next))
    item.favorite=next.favorite;mark();filterLibrary()
   }catch(e){error(e)}finally{heart.disabled=false}
  },'icon')
  function mark(){
   row.dataset.favorite=!!item.favorite
   heart.setAttribute('aria-pressed',!!item.favorite)
   heart.setAttribute('aria-label','Favorite '+item.name)
  }
  icon(heart,'heart');mark()
  row.append(b,heart,btn('Remove',async()=>{
    if(!confirm('Remove “'+item.name+'” from this device’s SIB library?'))return
    await tx('readwrite',s=>{s.delete('audio-'+item.id);return s.delete(item.id)})
    library(load)
  }))
  box.append(row)
 }
 if(list.length){
  const empty=el('p','No matches.')
  empty.id='noResults';box.append(empty);filterLibrary()
 }
 $('#storage').textContent=list.length?'Local copies only. Export for backup.':''
}
export async function share(file){
 try{
  if(navigator.canShare?.({files:[file]})){
   await navigator.share({files:[file]})
   return
  }
 }catch(e){if(e.name==='AbortError')return}
 const a=document.createElement('a')
 a.href=URL.createObjectURL(file);a.download=file.name
 document.body.append(a);a.click();a.remove()
 setTimeout(()=>URL.revokeObjectURL(a.href),60000)
 toast('Check Downloads in Files.')
}
export async function offline(){
 const b=$('#offline'),info=$('#cacheState')
 b.disabled=true
 try{
  const worker=navigator.serviceWorker?.controller
  if(!worker)throw Error('Reopen SIB in Safari once to finish installing offline support.')
  const channel=new MessageChannel()
  const name=await new Promise((ok,no)=>{
    const t=setTimeout(()=>no(Error('Reopen SIB and retry.')),5000)
    channel.port1.onmessage=e=>{clearTimeout(t);ok(e.data)}
    worker.postMessage('cache',[channel.port2])
  })
  const cache=await caches.open(name),sizes=await(await fetch('files.json')).json()
  const queue=Object.keys(sizes)
  const total=Object.values(sizes).reduce((x,y)=>x+y,0)
  let done=0
  async function next(){
   while(queue.length){
    const file=queue.shift()
    if(!await cache.match(file)){
     const r=await fetch(file)
     if(!r.ok)throw Error('Download interrupted. Retry to resume.')
     if(!await cache.match(file))await cache.put(file,r)
    }
    done+=sizes[file]
    info.textContent=Math.round(done/1e6)+' / '+Math.round(total/1e6)+' MB saved. Keep SIB open.'
   }
  }
  await Promise.all([next(),next(),next()])
  info.textContent='Ready offline. This version and all instruments are saved on this device.'
 }catch(e){error(e)}finally{b.disabled=false}
}
