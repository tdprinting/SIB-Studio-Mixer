const prefix='sib-studio-'+self.registration.scope+'-'
const cacheName=prefix+'__BUILD__'
const at=name=>new URL(name,self.registration.scope).href
const shell=['./','index.html','studio.css','app.js','write.js','words.js','CMUDICT_LICENSE.txt','WORD_FREQ_LICENSE.txt','audio.js','ui.js','editor.js','notes.js','storage.js','app.webmanifest','icon.png','catalog.json','files.json','runtime/fflate.js','worker.js','notices.txt','Session-credits.txt','Cabinet-credits.txt']
shell.push('booth.webp','mic.webp','vinyl.webp','mark.webp','mist.webp','haze.webp','cd.png','tape.png')
shell.push('Studio-players-credits.txt','MuseScore-General-credits.txt')
self.addEventListener('install',event=>event.waitUntil((async()=>{
 const cache=await caches.open(cacheName)
 await cache.addAll(shell.map(name=>new Request(at(name),{cache:'reload'})))
})()))
self.addEventListener('activate',event=>event.waitUntil((async()=>{
 for(const name of await caches.keys())if(name.startsWith(prefix)&&name!==cacheName)await caches.delete(name)
 await clients.claim()
})()))
self.addEventListener('fetch',event=>{
 const r=event.request
 if(r.method!=='GET'||!r.url.startsWith(self.registration.scope)||r.headers.has('authorization'))return
 const u=new URL(r.url)
 if(u.search||!r.url.startsWith(at('runtime/'))&&!r.url.startsWith(at('packs/'))&&r.url!==at('engine.zip')&&r.url!==at('writing.zip')&&!shell.some(s=>at(s)===r.url))return
 event.respondWith((async()=>{
  const cache=await caches.open(cacheName)
  const prior=await cache.match(r)
  if(prior)return prior
  const response=await fetch(r,{cache:'no-cache'})
  if(response.ok){try{await cache.put(r,response.clone())}catch{}}
  return response
 })())
})
self.addEventListener('message',event=>{
 if(event.data==='cache')event.ports[0].postMessage(cacheName)
})
