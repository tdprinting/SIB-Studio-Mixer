// Exercise the actual worker, Pyodide decoders and offline pack URLs.
// node tools/test_mobile_sounds.cjs http://127.0.0.1:8766/ [--webkit] [--all]
const {chromium,webkit}=require('playwright-core')
const assert=require('node:assert/strict')
const url=process.argv[2]||'http://127.0.0.1:8766/'
const wk=process.argv.includes('--webkit'),all=process.argv.includes('--all')

;(async()=>{
 const browser=wk?await webkit.launch({headless:true}):await chromium.launch({channel:'chrome',args:['--disable-gpu','--mute-audio']})
 try{
  const c=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width:390,height:844},reducedMotion:'reduce'})
  const page=await c.newPage()
  const errors=[],packs=new Set()
  c.on('requestfailed',r=>console.log('Request failed',r.url(),r.failure()?.errorText))
  page.on('pageerror',e=>errors.push(e.message))
  page.on('console',m=>{if(m.type()==='error')console.log(m.text().slice(-500))})
  c.on('response',r=>{if(r.url().includes('/packs/')){
   packs.add(r.url())
   if(r.status()>=400)errors.push(r.url()+': '+r.status())
  }})
  await page.goto(url)
  await page.locator('#generate:enabled').waitFor()
  assert.equal(packs.size,0,'the instrument list must not download samples')
  await page.evaluate(()=>navigator.serviceWorker.ready.then(()=>true))
  await page.reload()
  await page.locator('#generate:enabled').waitFor()
  const count=await page.evaluate(async ({all,timeout})=>{
   const catalog=await (await fetch('catalog.json')).json()
   window.openPlayer=()=>{
    const worker=new Worker('worker.js')
    window.playReq=data=>new Promise((resolve,reject)=>{
     const timer=setTimeout(()=>reject(Error('Worker timed out: '+JSON.stringify(data).slice(0,80))),timeout)
     worker.onerror=e=>{clearTimeout(timer);reject(Error(e.message||'Could not start worker for '+data.action+' '+(data.sound||'')))}
     worker.onmessage=({data})=>{
      if(data.error||data.result){
       clearTimeout(timer)
       if(data.error)reject(Error(data.error))
       else resolve(data.result)
      }
     }
     worker.postMessage(data)
    })
    window.endPlayer=()=>worker.terminate()
   }
   openPlayer()
   window.checkAudio=bytes=>{
    const d=new DataView(bytes.buffer,bytes.byteOffset,bytes.length)
    if(d.getUint32(0)!==0x52494646||d.getUint32(8)!==0x57415645||d.getUint16(22,true)!==2
      ||d.getUint32(24,true)!==24000||d.getUint16(34,true)!==16)throw Error('Invalid WAV header')
    let i=12
    while(d.getUint32(i)!==0x64617461){const n=d.getUint32(i+4,true);i+=8+n+n%2}
    const n=d.getUint32(i+4,true)
    let peak=0,power=0
    for(let j=i+8;j<i+8+n;j+=2){
     const v=d.getInt16(j,true)
     peak=Math.max(peak,Math.abs(v));power+=v*v
    }
    if(n<48000||peak<150||power/(n/2)<10)throw Error(`Quiet WAV: ${peak}, ${n}`)
    return [peak,Math.round(Math.sqrt(power/(n/2))),n]
   }
   const chosen=['dexed:1','dexed:14','dexed:29','surge:pad','surge:lead','surge:pluck','surge:whine','surge:bass',
    'sf:0:0','sf:0:33','sf:0:52','sf:0:73','sf:0:110','kit:808','kit:standard','kit:electronic',
    'live:cp80','live:wurli','live:mando','live:drawbar','live:pianet','synth:alloy','synth:vapor',
    'live:c5grand','live:bridgegtr','live:handpan','live:chimes','live:pickbass',
    'kit:flashpop','kit:dustcut','kit:nightwire','kit:brushroom','kit:crossstick','kit:livesticks']
   const ids=all?[...new Set([...chosen,...Object.keys(catalog.sounds),...Object.keys(catalog.kits)])]:chosen
   window.measures={}
   for(const sound of ids){
    try{
     const {bytes}=await playReq({action:'audition',sound,root:2})
     measures[sound]=checkAudio(bytes)
    }catch(e){throw Error(sound+': '+e.message)}
   }
   return {sounds:ids.length,unique:new Set(Object.values(measures).map(JSON.stringify)).size}
  },{all,timeout:Number(process.env.SIB_BROWSER_TIMEOUT)||180000})
  console.log(wk?'WebKit':'Chrome',count,'packs requested',packs.size)
  assert.ok(count.unique>count.sounds*.75)
  const compare=await page.evaluate(async()=>{
   const sounds={melody:'dexed:22',chords:'live:pianet',counter:'surge:pluck',bass:'sf:0:33',drums:'kit:room'}
   const options={sounds,style:'rnb',idea:'R&B instrumental',length:'loop',emotion:'nostalgia',arc:'build',bpm:96,seed:43}
   const {takes:[a],bytes}=await playReq({action:'compose',options})
   const {takes:[b]}=await playReq({action:'inspect',plan:a.plan,edit:{settings:{emotion:'hope',arc:'recover'}}})
   // The new upright is chosen by saved song design. Auditioning live:upright
   // alone deliberately uses the original patch for older arrangements.
   const take=await playReq({action:'compose',options:{style:'country',country_feel:'train',
    length:'loop',seed:35562,sounds:{bass:'live:upright'},beat_vocals:false},part:'full'})
   const plan=take.takes[0].plan
   if(plan.design?.country_plucks!==1||plan.sounds.bass!=='live:upright')throw Error('Missing Country upright')
   window.wavHash=async data=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data))).join(',')
   window.train={plan,digest:await wavHash(take.bytes)}
   endPlayer()
   return {picks:a.plan.sounds,expected:sounds,substitutions:a.substitutions,signal:checkAudio(bytes),
    first:a.plan.design.expression,second:b.plan.design.expression,changed:JSON.stringify(a.notes)!==JSON.stringify(b.notes)}
  })
  assert.deepEqual(compare.picks,compare.expected)
  assert.deepEqual(compare.substitutions,{})
  assert.equal(compare.first.emotion,'nostalgia')
  assert.equal(compare.second.arc,'recover')
  assert.equal(compare.changed,true)
  assert.ok([...packs].some(p=>p.endsWith('/packs/country-upright_pluck.zip')), 'Missing upright pack')
  await page.evaluate(async()=>{
   if(!navigator.serviceWorker.controller)throw Error('Page has no active service worker')
   for(const file of ['worker.js','engine.zip']){
    if(!(await caches.match(file)))throw Error('Missing offline file '+file)
   }
  })
  await c.setOffline(true)
  const res=await page.evaluate(async()=>{
   openPlayer()
   for(const sound of ['sf:0:52','surge:lead','live:mando','live:pianet','dexed:29','kit:808','kit:brushroom','kit:crossstick','kit:livesticks']){
    const {bytes}=await playReq({action:'audition',sound,root:2})
    if(String(checkAudio(bytes))!==String(measures[sound]))throw Error('Offline mismatch: '+sound)
   }
   const {bytes}=await playReq({action:'render',plan:train.plan,part:'full'})
   if(await wavHash(bytes)!==train.digest)throw Error('Saved Country bass changed offline')
   endPlayer()
   return true
  })
  assert.ok(res)
  assert.deepEqual(errors,[])
  console.log('All sampled banks, MIDI choices, reinterpretation and offline worker including saved upright passed.')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
