// Run with node tools/test_mobile_update.cjs [--webkit].
// Exercise a real service worker upgrade without transferring the full sound bank.
const {chromium,webkit}=require('playwright-core')
const assert=require('node:assert/strict')
const http=require('node:http')
const path=require('node:path')
const fs=require('node:fs')
const read=f=>fs.readFileSync(path.resolve(__dirname,'../mobile',f),'utf8')
const wk=process.argv.includes('--webkit')
const scope='/SIB-Studio-Mixer/'
let release='first'
const requests=[]
const library=()=>({'runtime/pyodide.js':'unchanged','packs/keys.zip':'unchanged','packs/drums.zip':release})
const server=http.createServer((req,res)=>{
 if(req.url==='/observer'){res.writeHead(200,{'Content-Type':'text/html'});res.end('<title>Update observer</title>');return}
 const name=req.url.slice(scope.length)
 if(!req.url.startsWith(scope)){res.writeHead(404);res.end();return}
 requests.push(name)
 res.setHeader('Cache-Control','no-store')
 res.setHeader('Content-Type',name.endsWith('.js')?'application/javascript':'text/html')
 if(name==='sw.js'){
  res.end(read(name).replace('__BUILD__',release).replace('/*__LIBRARY__*/{}',JSON.stringify(library())))
 }else if(!name||name==='index.html'){
  res.end(read('index.html').replace(/<script\b.*?<\/script>/g,''))
 }else if(['storage.js','ui.js','editor.js','notes.js'].includes(name))res.end(read(name))
 else if(name==='files.json'){
  res.end(JSON.stringify({'engine.zip':10,'writing.zip':10,'worker.js':10,
    ...Object.fromEntries(Object.keys(library()).map(k=>[k,10]))}))
 }else res.end(name+' '+(library()[name]||release))
})

;(async()=>{
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve))
 const url='http://127.0.0.1:'+server.address().port+scope
 const browser=wk?await webkit.launch():await chromium.launch({channel:'chrome',args:['--disable-gpu','--mute-audio']})
 try{
  const c=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width:390,height:844}})
  const errors=[]
  c.on('page',p=>p.on('pageerror',e=>errors.push(e.message)))
  let p=await c.newPage()
  await p.goto(url)
  await p.evaluate(async()=>{
   await navigator.serviceWorker.register('sw.js',{updateViaCache:'none'})
   await navigator.serviceWorker.ready
  })
  await p.waitForFunction(()=>!!navigator.serviceWorker.controller)
  assert.ok(!requests.some(n=>n.startsWith('packs/')||n==='engine.zip'))
  const locations=await p.evaluate(async()=>{
   const {previewLocations}=await import('./editor.js')
   const first={passages:['Opening hook','Hook','Final hook'],passageBars:{'Opening hook':4,Hook:56,'Final hook':56}}
   const next={passages:first.passages,passageBars:{'Opening hook':4,Hook:4,'Final hook':56}}
   return [previewLocations(first,[first],'Hook'),previewLocations(first,[first,next],'Hook')]
  })
  assert.deepEqual(locations[0],[{name:'Opening hook',label:'Opening hook'},{name:'Hook',label:'Final hook'}])
  assert.equal(locations[1].length,3)
  const download=async()=>{
   const result=await p.evaluate(async()=>{
    const {offline}=await import('./storage.js')
    await offline()
    return document.querySelector('#cacheState').textContent
   })
   assert.match(result,/Ready offline/)
  }
  await download()
  for(const name of Object.keys(library()))assert.equal(requests.filter(v=>v===name).length,1,name)
  release='second'
  requests.length=0
  await p.evaluate(async()=>{
   const reg=await navigator.serviceWorker.ready
   await reg.update()
  })
  const next=await c.newPage()
  // The observer must remain outside the scope. Otherwise a fast reopen
  // can keep the old worker controlling a page for the entire test.
  await next.goto(new URL('/observer',url).href)
  await p.close()
  p=next
  await p.evaluate(async url=>{
   const reg=await navigator.serviceWorker.getRegistration(url)
   const worker=reg.installing||reg.waiting||reg.active
   if(worker.state==='activated')return
   await new Promise((ok,no)=>{
    const timer=setTimeout(()=>no(Error('New service worker did not activate')),30000)
    worker.addEventListener('statechange',()=>{
     if(worker.state==='activated'){clearTimeout(timer);ok()}
     if(worker.state==='redundant'){clearTimeout(timer);no(Error('Worker failed during update'))}
    })
   })
  },url)
  await p.goto(url)
  const names=await p.evaluate(()=>caches.keys())
  assert.ok(names.some(k=>k.endsWith('-second'))&&!names.some(k=>k.endsWith('-first')),JSON.stringify(names))
  assert.ok(!requests.some(n=>n.startsWith('packs/')))
  await download()
  assert.deepEqual(requests.filter(v=>v.startsWith('packs/')||v==='runtime/pyodide.js'),['packs/drums.zip'])
  await c.setOffline(true)
  const saved=await p.evaluate(async()=>{
   const out={}
   for(const f of ['runtime/pyodide.js','packs/keys.zip','packs/drums.zip','engine.zip','writing.zip','worker.js']){
    out[f]=await (await fetch(f)).text()
   }
   return out
  })
  for(const [name,body] of Object.entries(saved))assert.equal(body,name+' '+(library()[name]||release))
  const keys=await p.evaluate(async()=>{
   const name=(await caches.keys()).find(k=>k.endsWith('-library'))
   return (await (await caches.open(name)).keys()).map(r=>r.url)
  })
  assert.equal(keys.length,3)
  assert.ok(!keys.some(k=>k.endsWith('=first')))
  assert.deepEqual(errors,[])
  console.log(wk?'WebKit':'Chrome','PASS updated engine, unchanged keys and runtime, replaced drums and offline playback assets')
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1}).finally(()=>server.close())
