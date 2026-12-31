const prefix='sib-studio-'+self.registration.scope+'-'
const cacheName=prefix+'__BUILD__'
const libraryName=prefix+'library'
const at=name=>new URL(name,self.registration.scope).href
// Only the Cache API sees these revision keys. Network URLs stay unchanged.
const revisions=/*__LIBRARY__*/{}
const assets=Object.fromEntries(Object.entries(revisions).map(([name,revision])=>[at(name),at(name)+'?sib='+revision]))
const shell=['./','index.html','studio.css','app.js','write.js','words.js','CMUDICT_LICENSE.txt','WORD_FREQ_LICENSE.txt','audio.js','ui.js','editor.js','notes.js','storage.js','app.webmanifest','icon.png','catalog.json','files.json','runtime/fflate.js','worker.js','notices.txt','Session-credits.txt','Cabinet-credits.txt']
shell.push('booth.webp','mic.webp','vinyl.webp','mark.webp','mist.webp','haze.webp','cd.png','tape.png')
shell.push('Studio-players-credits.txt','MuseScore-General-credits.txt')
self.addEventListener('install',event=>event.waitUntil((async()=>{
 const cache=await caches.open(cacheName)
 const files=[...shell]
 // Keep a previously used engine ready after updating. New installations
 // and people who only use the notebook still load the engines on demand.
 for(const file of ['engine.zip','writing.zip'])if(await caches.match(at(file)))files.push(file)
 await cache.addAll(files.map(name=>new Request(at(name),{cache:'reload'})))
})()))
self.addEventListener('activate',event=>event.waitUntil((async()=>{
 const library=await caches.open(libraryName),keep=new Set(Object.values(assets))
 for(const key of await library.keys())if(!keep.has(key.url))await library.delete(key)
 for(const name of await caches.keys())if(name.startsWith(prefix)&&name!==cacheName&&name!==libraryName)await caches.delete(name)
 await clients.claim()
})()))
self.addEventListener('fetch',event=>{
 const r=event.request
 if(r.method!=='GET'||!r.url.startsWith(self.registration.scope)||r.headers.has('authorization'))return
 const u=new URL(r.url)
 if(u.search||!r.url.startsWith(at('runtime/'))&&!r.url.startsWith(at('packs/'))&&r.url!==at('engine.zip')&&r.url!==at('writing.zip')&&!shell.some(s=>at(s)===r.url))return
 event.respondWith((async()=>{
  const key=assets[r.url]
  let cache
  try{
   cache=await caches.open(key?libraryName:cacheName)
   // Download all can rebuild an evicted cache from files.json, which
   // lists index.html but not the Home Screen launch URL, ./.
   const prior=await cache.match(key||r)||
    (r.url===at('./')&&await cache.match(at('index.html')))
   if(prior)return prior
  }catch{
   // Storage can become unavailable after installation. The online studio
   // should still open and allow sharing the current work.
   cache=null
  }
  const response=await fetch(r,{cache:'no-cache'})
  if(cache&&response.ok){try{await cache.put(key||r,response.clone())}catch{}}
  return response
 })())
})
self.addEventListener('message',event=>{
 if(event.data==='cache')event.ports[0].postMessage(cacheName)
 if(event.data==='offline-files')event.ports[0].postMessage({cacheName,libraryName,assets})
})
