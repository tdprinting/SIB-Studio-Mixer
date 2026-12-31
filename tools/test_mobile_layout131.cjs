// Tiny local fixtures only. Run with the built URL, optionally --webkit.
// --source overlays the current UI while testing an existing build.
const assert=require('node:assert/strict')
const path=require('node:path')
const {chromium,webkit}=require('playwright-core')
const url=process.argv.find(x=>/^https?:/.test(x))||'http://127.0.0.1:8766/'
const safari=process.argv.includes('--webkit')
const sizes=[[320,568],[375,667],[568,320],[667,375],[844,390]]

;(async()=>{
 const browser=safari?await webkit.launch():await chromium.launch({channel:'chrome',args:['--mute-audio','--disable-gpu']})
 try{
  const p=await browser.newPage({viewport:{width:320,height:568},isMobile:true,hasTouch:true,
   reducedMotion:'reduce',serviceWorkers:'block'})
  p.setDefaultTimeout(12000)
  const errors=[]
  p.on('pageerror',e=>errors.push(e.message))
  if(process.argv.includes('--source')){
   for(const file of ['app.js','audio.js','write.js','studio.css']){
    await p.route('**/'+file,r=>r.fulfill({path:path.resolve(__dirname,'../mobile',file)}))
   }
   await p.route(url,r=>r.fulfill({path:path.resolve(__dirname,'../mobile/index.html')}))
  }
  await p.addInitScript(()=>{
   window.Worker=class{
    constructor(name){this.name=name}
    postMessage(query){if(this.name==='words.js'){window.writer=this;this.query=query}}
    terminate(){this.closed=true}
   }
   window.AudioContext=window.webkitAudioContext=undefined
   navigator.canShare=()=>true
   navigator.share=async({files})=>window.shared=files[0]
  })
  const tap=s=>p.locator(s).tap()
  async function size(width,height){
   await p.setViewportSize({width,height})
   await p.evaluate(()=>{scrollTo(0,0);return new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))})
   assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,'page overflow at '+width)
  }
  async function hit(selector){
   const covered=await p.locator(selector).evaluate(el=>{
    const r=el.getBoundingClientRect(),top=document.elementFromPoint(r.left+r.width/2,r.top+r.height/2)
    return el.contains(top)?null:[innerWidth,innerHeight,el.id||el.textContent,Math.round(r.y),top?.id||top?.tagName]
   })
   assert.equal(covered,null,selector+' obstructed '+JSON.stringify(covered))
  }
  await p.goto(url)
  await p.waitForSelector('#generate:enabled')
  for(const dim of sizes.slice(0,2)){
   await size(...dim)
   await hit('#generate')
   assert.ok(await p.evaluate(()=>document.querySelector('#generate').getBoundingClientRect().bottom<=
     document.querySelector('nav').getBoundingClientRect().top))
  }
  await tap('#addAudio')
  const pad='[data-hit=kick]'
  await p.focus(pad)
  await p.keyboard.press('Space')
  assert.match(await p.innerText('#padInfo'),/^1 hit/)
  await tap(pad)
  assert.match(await p.innerText('#padInfo'),/^2 hits/)
  await tap('#resetCapture')
  console.log('PASS portrait Generate button and one pad hit per keyboard or touch activation')

  const files=[...'ABCDEFGH'].map(ch=>({name:ch.repeat(80)+'.sibbeat.json',buffer:Buffer.from('{}'),mimeType:'application/json'}))
  await p.setInputFiles('#files',files)
  await p.waitForSelector('#sheet[open]')
  for(const dim of [[320,568],[568,320]]){
   await size(...dim)
   assert.equal(await p.locator('#sheet').evaluate(el=>{el.scrollTop=el.scrollHeight;return el.scrollWidth-el.clientWidth}),0)
   await hit('#dismiss')
   await hit('#options button:last-child')
  }
  await tap('#dismiss')
  await p.evaluate(async()=>{
   const {wav}=await import('./audio.js')
   const data=new DataTransfer()
   data.items.add(new File([wav([new Float32Array(24000*12)],24000)],'Test.wav',{type:'audio/wav'}))
   const input=document.querySelector('#files')
   input.files=data.files
   input.dispatchEvent(new Event('change'))
  })
  await p.waitForSelector('#loaded:not([hidden])')
  await p.waitForFunction(()=>{const a=document.querySelector('#player');return a.readyState>=2||a.error})
  const failed=await p.evaluate(()=>!!document.querySelector('#player').error)
  if(failed){
   assert.ok(safari&&await p.isVisible('#alert'))
   console.log('Windows WebKit has no WAV backend. Checking the visible playback error and sharing controls.')
  }
  for(const dim of sizes){
   await size(...dim)
   if(failed)await p.locator('#play').evaluate(el=>el.scrollIntoView({block:'center'}))
   await hit('#play')
   await hit('#save')
   await hit('#share')
  }
  if(!failed){
   if(!await p.evaluate(()=>document.querySelector('#player').paused))await tap('#play')
   await p.waitForSelector('#play[aria-label=Play]')
   await tap('#play')
   await p.waitForSelector('#play[aria-label=Pause]')
   await tap('#play')
   await p.waitForSelector('#play[aria-label=Play]')
  }
  await tap('#save')
  await p.fill('#options input','Local check')
  await tap('#options button.main')
  await p.locator('#toast').filter({hasText:'Saved to Library'}).waitFor()
  await tap('#share')
  await tap('#options button:first-child')
  assert.deepEqual(await p.evaluate(async()=>[shared.name,shared.type,await shared.slice(0,4).text()]),['Local check.wav','audio/wav','RIFF'])
  console.log('PASS long project names, reachable player, library save and WAV share')

  await tap('nav [data-tab=write]')
  const lyrics='[Verse]\nI keep this flame alive for another city\nI hear the call\nI hear the sound'
  await p.fill('#lyrics',lyrics)
  for(const dim of sizes){
   await size(...dim)
   await hit('#miniPlay')
   if(!safari){
    await p.focus('#songTitle')
    for(let i=0;i<12;i++){
     await p.keyboard.press('Tab')
     await hit(':focus')
    }
   }
   await p.locator('#toWindows').evaluate(el=>el.scrollIntoView({block:'end'}))
   if(dim[0]===320){
    // The rhyme worker can return after a scroll. Its status and growing
    // results must never push the project buttons behind the mini player.
    await p.waitForFunction(()=>window.writer?.query)
    await hit('#toWindows');await hit('#getProject')
    const y=await p.locator('#toWindows').evaluate(el=>el.getBoundingClientRect().top)
    await p.evaluate(()=>writer.onmessageerror({}))
    await p.locator('#toolsState button').waitFor()
    await hit('#toWindows')
    assert.equal(await p.locator('#toWindows').evaluate(el=>el.getBoundingClientRect().top),y)
    await p.evaluate(()=>document.querySelector('#toolsState button').click())
    await p.waitForFunction(()=>window.writer?.query&&!writer.closed)
    await p.evaluate(()=>writer.onmessage({data:{id:writer.query.id,
     result:{lines:[],ideas:{tips:[],endings:[],sketches:[],target:'light',
       rhymes:{perfect:['night','flight','bright','right','sight','height'],multi:[],near:[]}},
       groups:{},stats:{bars:3,words:15},issues:{}}}}))
    await p.locator('#matches .chips').first().waitFor()
    assert.equal(await p.locator('#toWindows').evaluate(el=>el.getBoundingClientRect().top),y)
   }
   await hit('#toWindows');await hit('#getProject')
   await tap('#rehearse')
   const visible=await p.locator('#cues').evaluate(el=>{
    const box=el.getBoundingClientRect(),cue=el.firstChild.getBoundingClientRect()
    return cue.top>=box.top&&cue.bottom<=box.bottom
   })
   assert.ok(visible,'first line clipped at '+dim)
   await hit('#stamp');await hit('#exitStage')
   await tap('#exitStage')
  }
  await tap('#toWindows')
  await tap('#options button.main')
  assert.equal(await p.evaluate(async()=>JSON.parse(await shared.text()).lyrics.text),lyrics)
  assert.deepEqual(errors,[])
  console.log('PASS lyrics controls, rehearsal and Windows export at 320, 375, 568, 667 and 844 px')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
