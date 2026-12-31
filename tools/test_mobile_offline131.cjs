// No browser, network or real device storage. Simulate interrupted downloads,
// Safari closing an idle database, and browsers without file sharing.
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const read=file=>fs.readFileSync(path.resolve(__dirname,'../mobile',file),'utf8')
const source=read('storage.js').replace(/^import .*$/gm,'').replace(/^export /gm,'')
function storage(mock){
 const fields={},errors=[],messages=[]
 const env={$:id=>fields[id]??={},error:e=>errors.push(e),toast:m=>messages.push(m),...mock}
 const api=new Function(...Object.keys(env),source+'\nreturn {save,loadAudio,share,offline}')(...Object.values(env))
 return {...api,fields,errors,messages}
}

async function downloads(){
 const scope='https://example.invalid/studio/',events={},requests=[]
 const self={registration:{scope},addEventListener:(k,v)=>events[k]=v}
 const at=r=>new URL(r.url||r,scope).href
 const sizes={'engine.zip':5,'writing.zip':5,'worker.js':5,'index.html':5,
  'runtime/pyodide.js':5,'packs/drums.zip':5}
 const revisions={'runtime/pyodide.js':'r1','packs/drums.zip':'r2'}
 const drum=at('packs/drums.zip')+'?sib=r2'
 let online=true,evict=false,full=false
 const stores=new Map()
 const caches={async open(name){
  if(!stores.has(name))stores.set(name,new Map())
  const entries=stores.get(name)
  return {
   async match(r){return entries.get(at(r))?.clone()},
   async put(r,item){
    if(full&&at(r)===drum)throw new DOMException('Full','QuotaExceededError')
    entries.set(at(r),item)
   },
   async keys(){
    if(evict)entries.delete(drum)
    return [...entries.keys()].map(url=>({url}))
   }
  }
 }}
 const network=async r=>{
  if(!online)throw Error('Offline')
  const file=at(r).slice(scope.length)
  requests.push(file)
  return new Response(file==='files.json'?JSON.stringify(sizes):file)
 }
 new Function('self','caches','fetch',read('sw.js').replace('/*__LIBRARY__*/{}',
  JSON.stringify(revisions)))(self,caches,network)
 function fetch(file){
  let response
  events.fetch({request:new Request(at(file)),respondWith:r=>response=r})
  return response||network(file)
 }
 const worker={postMessage:(data,ports)=>events.message({data,ports})}
 const {offline,fields,errors}=storage({fetch,caches,location:{href:scope},navigator:{serviceWorker:{controller:worker}}})
 const check=async message=>{
  await offline()
  assert.match(fields['#cacheState'].textContent,message)
  assert.equal(fields['#offline'].disabled,false)
 }
 // Start with an active worker whose caches have already been evicted.
 evict=true
 await check(/paused/)
 assert.match(errors.pop().message,/missing/)
 evict=false;full=true
 await check(/storage is full/)
 assert.equal(errors.pop().name,'QuotaExceededError')
 full=false;requests.length=0
 await check(/Ready offline/)
 assert.deepEqual(requests,['packs/drums.zip'],'Only missing data should download')
 online=false
 assert.equal(await (await fetch('./')).text(),'index.html','Launch from the Home Screen')
 for(const file of Object.keys(sizes))assert.equal(await (await fetch(file)).text(),file)
 await check(/Ready offline/)
 stores.clear();online=true
 delete sizes['packs/drums.zip']
 await check(/paused/)
 assert.match(errors.pop().message,/instrument list/)
 console.log('PASS offline launch after eviction, interrupted pack, quota, resume and incomplete manifest')
}

async function reconnect(){
 const connections=[],items=new Map()
 let writes=0,full=false
 const indexedDB={open(){
  const db={
   close(){db.closed=true},
   transaction(){
    if(db.closed)throw new DOMException('Closed','InvalidStateError')
    const pending=[]
    const tx={objectStore:()=>({
     get:id=>({result:items.get(id)}),
     put:item=>{writes++;pending.push(item);return {result:item.id}}
    })}
    queueMicrotask(()=>{
     if(full){tx.error=new DOMException('Full','QuotaExceededError');tx.onabort();return}
     for(const item of pending)items.set(item.id,item)
     tx.oncomplete()
    })
    return tx
   }
  }
  const r={result:db}
  connections.push(db)
  queueMicrotask(()=>r.onsuccess())
  return r
 }}
 const {loadAudio,save}=storage({indexedDB})
 const beat={name:'Beat',audio:new File(['music'],'beat.wav')}
 const id=await save(beat)
 assert.equal(connections.length,1)
 connections[0].close()
 const audio=await loadAudio(id)
 assert.equal(new TextDecoder().decode(audio.data),'music')
 assert.equal(connections.length,2)
 connections[0].onclose() // Delayed close event must not discard the new handle.
 await loadAudio(id)
 assert.equal(connections.length,2)
 connections[1].onversionchange()
 await loadAudio(id)
 assert.equal(connections.length,3)
 full=true
 await assert.rejects(save(beat),/storage is full/)
 assert.equal(writes,4,'Never retry a transaction once writes have begun')
 assert.equal(items.size,2)
 console.log('PASS reopen old Library, delayed close, version change and no duplicate save on quota error')
}

async function sharing(){
 const clicks=[],navigator={}
 let supported=false
 const document={body:{append(){}},createElement:()=>({
  ...(supported?{download:''}:{}),click(){clicks.push(this)},remove(){}
 })}
 const {share,messages}=storage({document,navigator,setTimeout:fn=>fn()})
 const audio=new File(['music'],'beat.wav')
 await share(audio)
 assert.equal(clicks[0].target,'_blank')
 assert.equal(clicks[0].rel,'noopener')
 assert.match(messages[0],/new tab/)
 supported=true
 navigator.canShare=()=>true
 navigator.share=async()=>{throw new DOMException('Denied','NotAllowedError')}
 await share(audio)
 assert.equal(clicks[1].download,audio.name)
 navigator.share=async()=>{throw new DOMException('Cancelled','AbortError')}
 await share(audio)
 assert.equal(clicks.length,2,'Respect dismissal of the share sheet')
 console.log('PASS unsupported download attribute, share fallback and cancellation')
}

;(async()=>{await downloads();await reconnect();await sharing()})().catch(e=>{console.error(e);process.exitCode=1})
