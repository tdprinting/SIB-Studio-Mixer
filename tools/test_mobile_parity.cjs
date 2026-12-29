// Compare live Pyodide generation and MIDI/PCM with the same checkout on Windows.
// node tools/test_mobile_parity.cjs http://127.0.0.1:8766/ [--webkit] [--all]
const {chromium,webkit}=require('playwright-core')
const {spawn}=require('node:child_process')
const {createInterface}=require('node:readline')
const assert=require('node:assert/strict')
const path=require('node:path')
const url=process.argv[2]||'http://127.0.0.1:8766/'
const wk=process.argv.includes('--webkit')

;(async()=>{
 const browser=wk?await webkit.launch():await chromium.launch({channel:'chrome',args:['--mute-audio','--disable-gpu']})
 const native=spawn(process.env.SIB_PYTHON||'python',['-X','utf8','-u',path.join(__dirname,'verify_mobile_take.py'),'--stream'],
  {windowsHide:true,stdio:['pipe','pipe','inherit']})
 const responses=createInterface({input:native.stdout,crlfDelay:Infinity})[Symbol.asyncIterator]()
 let failure
 native.on('error',e=>{failure=e})
 native.stdin.on('error',e=>{failure=e})
 async function check(request){
  if(failure)throw failure
  native.stdin.write(JSON.stringify(request)+'\n')
  const response=await responses.next()
  if(response.done)throw failure||Error('Native verifier exited before returning a result')
  return JSON.parse(response.value)
 }
 try{
  const page=await browser.newPage({isMobile:true,hasTouch:true,viewport:{width:390,height:844},reducedMotion:'reduce'})
  const errors=[]
  page.on('pageerror',e=>errors.push(e.message))
  await page.goto(url,{timeout:120000})
  await page.locator('#generate:enabled').waitFor({timeout:120000})
  const catalog=await page.evaluate(async()=>{
   const c=await (await fetch('catalog.json')).json()
   const w=new Worker('worker.js')
   window.workerRequest=data=>new Promise((resolve,reject)=>{
    let step=data.action
    const t=setTimeout(()=>reject(Error('Worker timed out during '+step)),300000)
    w.onerror=e=>{clearTimeout(t);reject(Error(e.message))}
    w.onmessage=({data})=>{
     if(data.message)step=data.message
     if(!data.error&&!data.result)return
     clearTimeout(t)
     if(data.error)reject(Error(data.error))
     else resolve(data.result)
    }
    w.postMessage(data)
   })
   return c
  })
  const chosen=process.argv.includes('--all')?catalog.presets:catalog.presets.slice(-5)
  const cases=chosen.map((row,i)=>{
   const spec={...catalog.defaults,...row}
   const options={idea:row.idea,seed:3200+i,beat_vocals:false,environment:'off',palette:'session',
    vocal_pocket:true,density:'balanced',length:'auto_song'}
   for(const k of ['style','mood','emotion','arc','flow','progression','chord_rhythm','bpm']){
    if(spec[k])options[k]=spec[k]
   }
   for(const k of ['humanize','glide','swing','drive','energy']){
    if(spec[k]>=0&&!(k==='energy'&&spec[k]===100))options[k==='drive'?'bass_drive':k]=spec[k]/100
   }
   return [row.name,options]
  })
  cases.push(['Vocal loop with ambience',{idea:'dark melodic trap with a sung hook',style:'melodic_trap',
   length:'loop',seed:704,flow:'auto',bpm:136,beat_vocals:true,environment:'rain'}])
  assert.equal(catalog.songbook.length,7)
  const themes=process.argv.includes('--all') ?
   catalog.songbook.flatMap(s=>Object.keys(catalog.themeModes).map(mode=>[s.id,mode])) :
   [['elise','replay'],['memphis_blues','flip']]
  for(const [theme_id,theme_mode] of themes){
   cases.push(['Songbook '+theme_id+' / '+theme_mode,{theme_id,theme_mode,seed:3214,beat_vocals:false,
    environment:'off',length:'auto_song',flow:'auto'}])
  }
  for(const full_song of [false,true]){
   const score=await check({get_fixture:full_song})
   if(full_song)assert.ok(score.vocal_fit.call.length)
   cases.push([full_song?'Instrumental return after a desktop vocal':'Backing for a desktop vocal',
    {vocal_fixture:true,full_song,score}])
  }
  for(const [name,options] of cases){
   const data=await page.evaluate(async options=>{
    const b64=bytes=>{
     let s=''
     for(let i=0;i<bytes.length;i+=16384)s+=String.fromCharCode(...bytes.subarray(i,i+16384))
     return btoa(s)
    }
    const first=await workerRequest(options.vocal_fixture?
     {action:'render',plan:options.score,part:options.full_song?'Final hook':'full'}:
     {action:'compose',options,part:options.length==='loop'?'full':'Hook'})
    const {plan,substitutions}=first.takes[0]
    if(Object.keys(substitutions).length)throw Error(JSON.stringify(substitutions))
    const midi=await workerRequest({action:'midi',plan})
    return {options,plan,part:first.part,midi:b64(midi.bytes),wav:b64(first.bytes)}
   },options)
   console.log(wk?'WebKit':'Chrome',name,await check(data))
  }
  assert.deepEqual(errors,[])
 }finally{
  native.stdin.end()
  await browser.close()
 }
})().catch(e=>{console.error(e);process.exitCode=1})
