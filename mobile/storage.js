import {$,btn,el,toast,error,icon} from './ui.js'
let database
function open(){
 if(database)return database
 const forget=()=>{if(database===pending)database=null}
 const pending=new Promise((resolve,reject)=>{
  const r=indexedDB.open('sib-mobile-v1',1)
  r.onupgradeneeded=()=>r.result.createObjectStore('songs',{keyPath:'id'})
  r.onsuccess=()=>{
   const db=r.result
   db.onversionchange=()=>{db.close();forget()}
   db.onclose=forget
   resolve(db)
  }
  r.onerror=()=>reject(r.error)
 }).catch(e=>{forget();throw e})
 database=pending
 return pending
}
async function tx(mode,fn,retry=true){
 const connection=open(),db=await connection
 let t
 try{t=db.transaction('songs',mode)}
 catch(e){
  // A suspended page can still hold a closed connection. Retry only
  // transaction creation, before the first read or write was submitted.
  if(!retry||e.name!=='InvalidStateError')throw e
  if(database===connection)database=null
  return tx(mode,fn,false)
 }
 return new Promise((ok,no)=>{
  let r
  // A synchronous failure cloning the metadata can follow a successful
  // audio write. Abort both requests together in that case too.
  try{r=fn(t.objectStore('songs'))}catch(e){t.abort();no(e);return}
  t.oncomplete=()=>ok(r?.result)
  t.onabort=()=>no(t.error?.name==='QuotaExceededError'
   ?new Error('Device storage is full. Share the song to Files or free space and retry.')
   :t.error||new Error('This device could not store the file. Use Export to save in Files.'))
 })
}
export async function save(item){
 const id=crypto.randomUUID()
 // Keep the song and its audio together even if the device runs out of space.
 // Use a buffer because older Safari releases cannot reliably persist Blobs.
 const data=await item.audio.arrayBuffer()
 await tx('readwrite',s=>{
   s.put({id:'audio-'+id,data,editor:item.editor})
   return s.put({id,name:item.name,draftId:item.draftId,snapshot:item.snapshot,plan:item.plan,part:item.part,
    medium:item.medium,created:Date.now(),type:item.audio.type,audioName:item.audio.name})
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
 const items=await Promise.all(keys.filter(id=>!id.startsWith('audio-')).map(id=>tx('readonly',s=>s.get(id))))
 if(current!==revision)return
 const list=items.filter(Boolean)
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
    // Another tab may have removed this beat since the library was opened.
    const updated=await tx('readwrite',s=>{
     const r=s.get(item.id)
     r.onsuccess=()=>{if(r.result)s.put({...r.result,favorite:!item.favorite})}
     return r
    })
    if(!updated){await library(load);return}
    item.favorite=!item.favorite;mark();filterLibrary()
   }catch(e){error(e)}finally{heart.disabled=false}
  },'icon')
  function mark(){
   row.dataset.favorite=!!item.favorite
   heart.setAttribute('aria-pressed',!!item.favorite)
   heart.setAttribute('aria-label','Favorite '+item.name)
  }
  icon(heart,'heart');mark()
  const remove=btn('Remove',async()=>{
    if(!confirm('Remove “'+item.name+'” from this device’s SIB library?'))return
    remove.disabled=heart.disabled=b.disabled=true
    try{
     await tx('readwrite',s=>{s.delete('audio-'+item.id);return s.delete(item.id)})
     await library(load)
    }catch(e){error(e)}
    finally{remove.disabled=heart.disabled=b.disabled=false}
  })
  row.append(b,heart,remove)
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
   return true
  }
 }catch(e){if(e.name==='AbortError')return false}
 const a=document.createElement('a')
 const download='download' in a
 a.href=URL.createObjectURL(file)
 if(download)a.download=file.name
 else{a.target='_blank';a.rel='noopener'}
 document.body.append(a);a.click();a.remove()
 setTimeout(()=>URL.revokeObjectURL(a.href),60000)
 toast(download?'Check Downloads in Files.':'Use Share in the new tab to save the file.')
 return true
}
export async function offline(){
 const b=$('#offline'),info=$('#cacheState')
 b.disabled=true
 try{
  const worker=navigator.serviceWorker?.controller
  if(!worker)throw Error('Reopen SIB in Safari once to finish installing offline support.')
  const channel=new MessageChannel()
  const {cacheName,libraryName,assets}=await new Promise((ok,no)=>{
    const t=setTimeout(()=>{channel.port1.close();no(Error('Reopen SIB and retry.'))},5000)
    channel.port1.onmessage=e=>{clearTimeout(t);channel.port1.close();ok(e.data)}
    worker.postMessage('offline-files',[channel.port2])
  })
  if(!cacheName||!libraryName||!assets)throw Error('Reopen SIB to update offline support.')
  const cache=await caches.open(cacheName),library=await caches.open(libraryName)
  const response=await fetch('files.json')
  if(!response.ok)throw Error('Download interrupted. Retry to resume.')
  const sizes=await response.json()
  const files=Object.keys(sizes)
  if(!['engine.zip','writing.zip','worker.js'].every(file=>sizes[file]>0))throw Error('Incomplete download list. Reopen SIB and retry.')
  const urls=new Set(files.map(file=>new URL(file,location.href).href))
  if(Object.keys(assets).some(url=>!urls.has(url)))throw Error('The instrument list has changed. Reopen SIB and retry.')
  const queue=[...files]
  const total=Object.values(sizes).reduce((x,y)=>x+y,0)
  let done=0
  async function next(){
   while(queue.length){
    const file=queue.shift()
    const key=assets[new URL(file,location.href).href],target=key?library:cache
    if(!await target.match(key||file)){
     const r=await fetch(file)
     if(!r.ok)throw Error('Download interrupted. Retry to resume.')
     if(!await target.match(key||file))await target.put(key||file,r)
    }
    done+=sizes[file]
    info.textContent=Math.round(done/1e6)+' / '+Math.round(total/1e6)+' MB saved. Keep SIB open.'
   }
  }
  // Finish the in-flight files before offering Retry. Keep completed packs.
  let failure
  const download=()=>next().catch(e=>{queue.length=0;failure??=e})
  await Promise.all([download(),download(),download()])
  if(failure)throw failure
  // Storage pressure can evict earlier packs during a large download. Check
  // both named caches again before promising the whole studio is available.
  const keys=async name=>new Set((await (await caches.open(name)).keys()).map(r=>r.url))
  const [saved,packs]=await Promise.all([keys(cacheName),keys(libraryName)])
  if(navigator.serviceWorker.controller!==worker||files.some(file=>{
   const url=new URL(file,location.href).href
   return assets[url]?!packs.has(assets[url]):!saved.has(url)
  }))throw Error('Some downloads are missing. Reopen SIB and retry.')
  info.textContent='Ready offline. This version and all instruments are saved on this device.'
 }catch(e){
  info.textContent=e.name==='QuotaExceededError'?'Device storage is full. Free space and retry to resume.':'Download paused. Retry to resume.'
  error(e)
 }finally{b.disabled=false}
}
