// Exercise the Library before any catalog or Pyodide request has returned.
const assert=require('node:assert/strict')
const {chromium,webkit}=require('playwright-core')
const url=process.argv.find(v=>/^https?:/.test(v))||'http://127.0.0.1:8766/'
const wk=process.argv.includes('--webkit')
;(async()=>{
 const browser=wk?await webkit.launch():await chromium.launch({channel:'chrome',args:['--mute-audio','--disable-gpu']})
 try{
  const errors=[]
  const page=await browser.newPage({isMobile:true,hasTouch:true,serviceWorkers:'block',reducedMotion:'reduce',
   viewport:{width:375,height:667}})
  page.setDefaultTimeout(45000)
  page.on('pageerror',e=>errors.push(e.message))
  await page.addInitScript(()=>{
   window.jobs=[]
   window.Worker=class{
    constructor(path){this.path=path}
    postMessage(m){if(this.path==='worker.js')window.jobs.push(this)}
    terminate(){this.ended=true}
   }
  })
  let release,attempts=0
  const delay=new Promise(ok=>release=ok)
  await page.route('**/catalog.json',async route=>{
   if(!attempts++)await delay
   if(attempts<3)return route.fulfill({status:attempts===1?503:200,json:{version:'partial'}})
   return route.continue()
  })
  const tab=t=>page.locator('nav [data-tab="'+t+'"]').tap()
  const choice=t=>page.locator('#options').getByRole('button',{name:t,exact:true})
  const item=name=>page.locator('#saved .item').filter({hasText:name}).locator('button').first().tap()
  const title=name=>page.waitForFunction(t=>document.querySelector('#title').textContent===t,name)
  const ready=()=>page.waitForSelector('#generate:enabled')
  await page.goto(url,{waitUntil:'domcontentloaded'})
  await page.waitForSelector('nav [aria-current=page]')
  await page.evaluate(async()=>{
   const {save}=await import('./storage.js')
   const {wav}=await import('./audio.js')
   const line=()=>wav([Float32Array.from({length:9000},(_,i)=>.2*Math.sin(i*.2))],24000)
   const name='First night'
   const plan={title:name,bpm:120,style:'trap',seed:331,root:0,scale:'minor',loop_bars:4,length:'auto_song',gains:{},
    progression:[0,4,2,4],sounds:{melody:'live:grand',chords:'live:nylon',drums:'kit:trap',bass:'synth:808',counter:'live:harp'}}
   const editor={passages:['Verse'],passageBars:{Verse:2},markers:[[0,'Intro'],[4,'Verse']],
    parts:[['Intro',2,1,['chords']],['Verse',4,1,['melody','chords','bass','drums']]],vocalParts:[]}
   await save({name:'Old print',audio:line(),part:'full'})
   await save({name,plan,editor,audio:line(),part:'Verse',draftId:'night-a',snapshot:{id:'night-a',text:'Waiting for the dawn',songTitle:name,lyricBpm:120,modified:1}})
  })
  assert.ok(await page.locator('#compose').evaluate(f=>f.inert))
  await tab('library');await item('Old print');await title('Old print')
  const before=await page.locator('#player').getAttribute('src')
  await tab('library');await item('First night');await title('First night')
  assert.notEqual(await page.locator('#player').getAttribute('src'),before)
  assert.equal(await page.locator('#player').getAttribute('data-song-offset'),'4')
  await page.locator('#share').tap()
  await choice('Editable SIB beat').waitFor()
  await page.locator('#dismiss').tap()
  release()
  await page.waitForFunction(()=>!document.querySelector('#retryCatalog').hidden)
  assert.ok(await page.locator('#session').isVisible())
  await tab('make')
  await page.locator('#retryCatalog').tap()
  await page.waitForFunction(()=>!document.querySelector('#retryCatalog').hidden)
  assert.equal(await page.locator('#preset option').count(),0)
  await page.locator('#retryCatalog').tap()
  await ready()
  assert.ok(await page.locator('#preset option').count()>1)
  assert.equal(await page.locator('#compose').evaluate(f=>f.inert),false)
  await tab('session')
  await page.getByRole('button',{name:'Open editor',exact:true}).tap()
  await page.waitForSelector('#change-melody',{state:'attached'})
  assert.equal(await page.evaluate(()=>jobs.length),0)
  await page.getByRole('button',{name:'Render full song',exact:true}).tap()
  await page.waitForFunction(()=>jobs.length===1)
  assert.ok(await page.locator('#edits').evaluate(f=>f.inert))
  await page.evaluate(()=>jobs[0].onmessageerror(new MessageEvent('messageerror')))
  await page.waitForSelector('#status',{state:'hidden'})
  assert.ok(await page.evaluate(()=>jobs[0].ended))
  assert.equal(await page.locator('#edits').evaluate(f=>f.inert),false)
  assert.equal(await page.innerText('#title'),'First night')
  await tab('write')
  assert.equal(await page.inputValue('#lyrics'),'Waiting for the dawn')
  console.log('PASS slow catalog, offline preview and lyrics, retry after invalid data, restored editor and worker message failure')
  const zip=await page.evaluate(async()=>{
   const {wav}=await import('./audio.js')
   const print=new Uint8Array(await wav([new Float32Array(5000)],24000).arrayBuffer())
   const json=fflate.strToU8('{"title":"First night"}')
   return Array.from(fflate.zipSync({'Tracks/01 Night.wav':print,'Tracks/02 Dawn.wav':print,
    'Editable beats/01 Night.sibbeat.json':json,'Editable beats/02 Dawn.sibbeat.json':json}))
  })
  await page.setInputFiles('#files',{name:'Listening set.zip',mimeType:'application/zip',buffer:Buffer.from(zip)})
  await choice('Editable beats/01 Night.sibbeat.json').waitFor()
  await choice('Listen to audio files').tap()
  await choice('Tracks/02 Dawn.wav').tap()
  await title('02 Dawn.wav')
  assert.equal(await page.evaluate(()=>jobs.length),1)
  assert.equal(await page.locator('#change-melody').count(),0)
  assert.deepEqual(errors,[])
  console.log('PASS studio masters and editable plans in one ZIP without rendering')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
