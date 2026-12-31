// Exercise actual phone renders, including the editable beat stored in Library.
// Usage: node tools/test_mobile_layers.cjs http://127.0.0.1:8766/ [--webkit]
const {chromium,webkit}=require('playwright-core')
const assert=require('node:assert/strict')
const {captureWav,checkPlayback,unavailable}=require('./mobile_media_probe.cjs')
const wk=process.argv.includes('--webkit'),name=wk?'WebKit':'Chrome'
const url=process.argv[2]||'http://127.0.0.1:8766/'

async function run(p){
 const errors=[]
 p.on('pageerror',e=>errors.push(e.message))
 await p.addInitScript(captureWav)
 await p.addInitScript(()=>{
  document.addEventListener('play',e=>{e.target.muted=true},true)
  // No permission prompt or real input even on a regression.
  if(navigator.mediaDevices)navigator.mediaDevices.getUserMedia=async()=>{
   console.error('Unexpected media capture')
   throw Error('The beat generator must not open a microphone')
  }
 })
 p.on('console',m=>{if(m.text()==='Unexpected media capture')errors.push(m.text())})
 p.setDefaultTimeout(Number(process.env.SIB_BROWSER_TIMEOUT)||150000)
 const $=s=>p.locator(s),tap=s=>$(s).tap(),tab=id=>tap('nav [data-tab="'+id+'"]')
 const toggle='#voiceControl button[role="switch"]'
 await p.goto(url)
 await $('#generate:enabled').waitFor()
 const backend=await checkPlayback(p,wk)

 async function layers(sing,atmo){
  assert.equal(await $('#beatVocals').isChecked(),sing)
  assert.equal(await $('#atmosphere').isChecked(),atmo)
  assert.equal(await $('#voice').isVisible(),sing)
  assert.equal(await $('#environment').isVisible(),atmo)
 }
 async function seed(n){
  await tap('#producer summary')
  await $('#seed').fill(String(n))
  await tap('#producer summary')
 }
 async function audio(){
  return $('#player').evaluate(async a=>{
   a.pause()
   const file=audioFiles.get(a.src)
   if(!file||file.size<24000)throw Error('Missing WAV preview')
   const hash=await crypto.subtle.digest('SHA-256',await file.arrayBuffer())
   return Array.from(new Uint8Array(hash))
  })
 }
 async function render(selector,on,value){
  const current=await $('#player').getAttribute('src')
  if(value===undefined)await tap(selector)
  else await $(selector).selectOption(value)
  await p.waitForFunction(()=>document.querySelector('#status').hidden)
  if(await $('#alert').isVisible()){
   const message=await $('#alert').innerText()
   assert.ok(!backend&&message===unavailable,message)
  }
  await $(toggle+'[aria-checked="'+on+'"]').waitFor()
  const updated=await $('#player').getAttribute('src')
  assert.ok(updated&&updated!==current)
  assert.deepEqual(errors,[])
  return audio()
 }

 await layers(false,false)
 await tap('#blank')
 await tap('#takes')
 await $('#style').selectOption('trap')
 await $('#length').selectOption('loop')
 await seed(0)
 await tap('#beatVocals')
 await $('#voice').selectOption('duet')
 await tap('#atmosphere')
 await layers(true,true)
 const duet=await render('#generate',true)
 assert.equal(await $('#sessionVoice').inputValue(),'duet')
 const muted=await render(toggle,false)
 assert.notDeepEqual(duet,muted)
 assert.deepEqual(await render(toggle,true),duet)
 console.log(name,'PASS singer mute changes audio and unmute restores the exact duet')

 await tab('make')
 await layers(true,false)
 assert.equal(await $('#voice').inputValue(),'duet')
 await seed(501)
 await layers(false,false)
 assert.equal(await $('#voice').inputValue(),'')
 console.log(name,'PASS retry of seed zero keeps singing, different seed clears, ambience separate')

 const instrumental=await render('#generate',false)
 assert.equal(await $('#restoreReply').count(),0)
 const added=await render(toggle,true)
 assert.notDeepEqual(added,instrumental)
 const silent=await render(toggle,false)
 assert.notDeepEqual(silent,added)
 await tap('#save')
 await $('#options input').fill('Restoring a reply')
 await tap('#options button.main')
 await $('#toast').filter({hasText:'Saved to Library'}).waitFor()
 await p.reload()
 await $('#generate:enabled').waitFor()
 await layers(false,false)
 await tab('library')
 await tap('#saved .item button:first-child')
 await $('#restoreReply').waitFor()
 assert.deepEqual(await audio(),silent)
 assert.deepEqual(await render('#restoreReply',false),instrumental)
 assert.equal(await $('#restoreReply').count(),0)
 console.log(name,'PASS saved muted singer, reopened Library, restored original instrument WAV')

 const surface=await render('#sessionScene',false,'vinyl')
 assert.notDeepEqual(surface,instrumental)
 const subtle=await render('#sessionSceneLevel',false,'low')
 assert.notDeepEqual(surface,subtle)
 assert.deepEqual(await render('#sessionScene',false,'off'),instrumental)
 await tab('make')
 await layers(false,false)
 await tap('#beatVocals')
 await tap('#nextPreset')
 await layers(false,false)
 assert.deepEqual(errors,[])
 console.log(name,'PASS Vinyl amount and clean return, no singing carried into new presets')
}

;(async()=>{
 const browser=wk?await webkit.launch({headless:true}):await chromium.launch({channel:'chrome',args:['--mute-audio','--disable-gpu']})
 try{
  const p=await browser.newPage({isMobile:true,hasTouch:true,viewport:{width:390,height:844},reducedMotion:'reduce'})
  await run(p)
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
