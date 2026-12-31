// Exercise the real mobile worker using generated test tones, taps and a local ZIP.
// NODE_PATH must include playwright-core. Run with the built app URL as argv[2].
const {chromium,webkit}=require('playwright-core')
const {captureWav,checkPlayback,wavInfo:verifyWav,unavailable}=require('./mobile_media_probe.cjs')
const assert=require('node:assert/strict')
const url=process.argv[2]||'http://127.0.0.1:8766/'

function strikes(taps){
 const rate=22050,size=rate*10,bytes=Buffer.alloc(44+size*2)
 bytes.write('RIFF');bytes.writeUInt32LE(bytes.length-8,4);bytes.write('WAVEfmt ',8)
 bytes.writeUInt32LE(16,16);bytes.writeUInt16LE(1,20);bytes.writeUInt16LE(1,22)
 bytes.writeUInt32LE(rate,24);bytes.writeUInt32LE(rate*2,28)
 bytes.writeUInt16LE(2,32);bytes.writeUInt16LE(16,34)
 bytes.write('data',36);bytes.writeUInt32LE(size*2,40)
 for(let n=0;n<16;n++){
  const start=Math.round(rate*(.05+n*(taps?.6:.5)))
  const freq=taps?150:n%2?330:220
  for(let i=0;i<rate*(taps?.13:.39);i++){
   const t=i/rate
   const value=Math.sin(t*2*Math.PI*freq)*Math.exp(-(taps?48:5)*t)*Math.min(1,t*600)
   bytes.writeInt16LE(Math.round(value*23000),44+2*(start+i))
  }
 }
 return {name:taps?'Taps.wav':'Notes.wav',mimeType:'audio/wav',buffer:bytes}
}

;(async()=>{
 const browser=process.argv.includes('--webkit')?await webkit.launch():await chromium.launch({channel:'chrome',args:['--mute-audio','--disable-gpu']})
 try{
  const p=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true,reducedMotion:'reduce'})
  p.setDefaultTimeout(Number(process.env.SIB_BROWSER_TIMEOUT)||300000)
  const errors=[]
  p.on('pageerror',e=>errors.push(e.message))
  await p.addInitScript(captureWav)
  await p.addInitScript(()=>{
   navigator.canShare=()=>true
   navigator.share=async d=>{window.shared=d.files[0]}
   const read=File.prototype.arrayBuffer
   File.prototype.arrayBuffer=async function(){
    if(this.name==='Notes.wav'&&window.holdRecording){
     await new Promise(resolve=>{window.releaseRecording=resolve})
    }
    return read.call(this)
   }
  })
  const tap=s=>p.locator(s).tap()
  const wait=async selector=>{
   try{
    await p.waitForFunction(s=>document.querySelector('#status').hidden&&
        (document.querySelector(s)||!document.querySelector('#alert').hidden),selector)
   }catch(e){
    console.error('Waiting for',selector,await p.evaluate(()=>({
     status:document.querySelector('#status')?.textContent.trim(),
     tab:document.querySelector('nav [aria-selected=true]')?.textContent,
     errors:document.querySelector('#alert')?.textContent
    })),errors)
    throw e
   }
   if(await p.isVisible('#alert')){
    const message=await p.innerText('#alert')
    assert.ok(!nativePlayback&&message===unavailable,message)
   }
   assert.ok(await p.locator(selector).count(),selector)
   if(selector.startsWith('#loaded')||selector.startsWith('#edit-'))await verifyWav(p)
   assert.deepEqual(errors,[])
  }
  const savePlan=async()=>{
   await p.evaluate(()=>{window.shared=null})
   await tap('#share')
   await p.getByText('Editable SIB beat',{exact:true}).tap()
   await p.waitForFunction(()=>window.shared?.name.endsWith('.sibbeat.json'))
   return p.evaluate(async()=>JSON.parse(await shared.text()))
  }
  await p.goto(url)
  const nativePlayback=await checkPlayback(p,process.argv.includes('--webkit'))
  await wait('#generate:enabled')
  await tap('#songbook summary')
  assert.equal(await p.locator('#themeId option').count(),8)
  await p.selectOption('#themeId','elise')
  assert.equal(await p.inputValue('#idea'),'')
  assert.equal(await p.inputValue('#themeMode'),'replay')
  assert.match(await p.innerText('#themeNote'),/Beethoven/)
  assert.ok(await p.evaluate(()=>document.body.scrollWidth<=innerWidth))
  await p.selectOption('#themeMode','flip')
  await p.selectOption('#length','loop')
  await tap('#takes')
  if(process.argv.includes('--interrupt')){
   // The app shell works before the optional engine has been downloaded.
   // Make the first boot fail, then retry the identical job in the same tab.
   await p.evaluate(()=>navigator.serviceWorker.ready.then(()=>true))
   let started=0
   p.on('worker',()=>started++)
   await p.context().setOffline(true)
   try{
    await tap('#generate')
    await p.locator('#alert:not([hidden])').waitFor({timeout:30000})
    assert.equal(await p.isEnabled('#generate'),true)
    assert.equal(await p.inputValue('#themeId'),'elise')
    assert.equal(await p.inputValue('#themeMode'),'flip')
   }finally{await p.context().setOffline(false)}
   await tap('#generate')
   await wait('#loaded:not([hidden])')
   assert.equal(started,2)
   console.log('PASS interrupted first boot, preserved settings and new worker')
  }else{
   await tap('#generate')
   await wait('#loaded:not([hidden])')
  }
  const themed=await savePlan()
  assert.equal(themed.songbook.id,'elise')
  assert.equal(themed.songbook.mode,'flip')
  assert.equal(themed.root,9)
  assert.equal(themed.bpm,112)
  await tap('nav [data-tab=make]')
  await tap('#blank')
  assert.equal(await p.inputValue('#themeId'),'')
  assert.equal(await p.isVisible('#themeMode'),false)
  await tap('#takes')
  console.log('PASS Songbook selection, generation, editable save and reset')
  assert.equal(await p.locator('#environment option[value=auto],#environment option[value=off]').count(),0)
  await p.selectOption('#preset','')
  await p.fill('#idea','soft trap instrumental')
  await p.selectOption('#length','loop')
  await tap('#takes')
  await tap('#addAudio')
  assert.equal(await p.isVisible('#phraseFields'),false)
  await p.setInputFiles('#clipFile',strikes(false))
  await p.selectOption('#clipPlayer','live:grand')
  await p.selectOption('#phraseBars','1')
  await tap('#pairDrums')
  await p.selectOption('#drumSource','taps')
  await p.setInputFiles('#drumFile',strikes(true))
  await p.selectOption('#rhythmBars','2')
  // Cancel during the first file read, before any work reaches the worker.
  await p.evaluate(()=>{window.holdRecording=true})
  await tap('#previewPhrase')
  await p.waitForFunction(()=>!!window.releaseRecording)
  assert.equal(await p.isEnabled('#generate'),false)
  assert.equal(await p.isEnabled('#previewPhrase'),false)
  assert.equal(await p.isVisible('#alert'),false)
  await tap('#cancel')
  await p.locator('#alert:not([hidden])').waitFor()
  assert.match(await p.innerText('#alert'),/cancelled/i)
  await p.evaluate(()=>{window.holdRecording=false;window.releaseRecording()})
  assert.equal(await p.isEnabled('#previewPhrase'),true)
  assert.equal(await p.isVisible('#phraseAudio'),false)
  await tap('#previewPhrase')
  await wait('#phraseAudio[src]')
  assert.match(await p.innerText('#phraseInfo'),/100 BPM.*notes.*hits/)
  assert.ok(await p.locator('#phraseStart option').count()>=3)
  assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0)
  await p.selectOption('#phraseStart',{index:2})
  assert.equal(await p.isVisible('#phraseAudio'),false)
  await p.selectOption('#source','sample')
  await p.uncheck('#cleanClip')
  await tap('#generate')
  await wait('#loaded:not([hidden])')
  const plan=await savePlan()
  assert.equal(plan.bpm,100)
  assert.equal(plan.sketch.melody_bars,1)
  assert.equal(plan.sketch.drum_bars,2)
  assert.ok(plan.instrument_clip.enabled&&!plan.instrument_clip.cleanup)
  await p.getByText('Sounds & rhythm',{exact:true}).tap()
  const player=plan.sounds.melody==='live:nylon'?'live:grand':'live:nylon'
  await p.selectOption('#change-melody',player)
  await p.getByText('Apply sounds',{exact:true}).tap()
  await wait('#edit-clip_enabled:not(:checked)')
  const edited=await savePlan()
  assert.equal(edited.sounds.melody,player)
  assert.equal(edited.instrument_clip.enabled,false)
  assert.equal(edited.instrument_clip.audio,plan.instrument_clip.audio)
  // Create a project and a matched beat in the same archive, preserving lyrics and tempo.
  await p.evaluate(async()=>{
   const beat=JSON.parse(await shared.text())
   const project={name:'Exchange',tracks:[],files:{},bpm:beat.bpm,sr:44100,
    lyrics:{text:'Test verse',title:'Exchange',timings:{0:44100}}}
   const zip=fflate.zipSync({'Project/Song.sibproj':fflate.strToU8(JSON.stringify(project)),
    'Project/Beat.sibbeat.json':fflate.strToU8(JSON.stringify(beat))})
   const dt=new DataTransfer()
   dt.items.add(new File([zip],'Exchange.zip',{type:'application/zip'}))
   const input=document.querySelector('#files')
   input.files=dt.files
   input.dispatchEvent(new Event('change'))
  })
  await p.getByText('Open editable beat',{exact:true}).tap()
  await p.waitForFunction(()=>document.querySelector('#lyrics').value==='Test verse'||!document.querySelector('#alert').hidden)
  await wait('#loaded:not([hidden])')
  assert.equal(await p.inputValue('#songTitle'),'Exchange')
  assert.equal(await p.inputValue('#lyricBpm'),'100')
  assert.deepEqual(await savePlan(),edited)
  // A lyric sheet can use a different grid than the full beat playing in Session.
  const sheet={app:'SIB Studio Mixer',name:'Second grid',sr:48000,bpm:93,time_sig:3,beat_offset_s:.375,
   lyrics:{title:'Second grid',text:'[Hook]\nTest verse',timings:{1:36000},section_bars:{0:2}}}
  await p.setInputFiles('#lyricFile',{name:'Words.sibproj',mimeType:'application/octet-stream',buffer:Buffer.from(JSON.stringify(sheet))})
  await p.waitForFunction(()=>document.querySelector('#songTitle').value==='Second grid')
  const markers=await p.locator('#locations [data-start]').evaluateAll(buttons=>buttons.map(b=>({
   pos:Math.round(Number(b.dataset.start)*44100),name:b.textContent.split(' · ')[0],kind:'section'
  })))
  assert.ok(markers.length)
  const windows=async()=>{
   await tap('#share')
   await p.getByText('Windows project with lyrics',{exact:true}).tap()
  }
  await windows()
  await p.getByText('Beat and lyrics · ZIP',{exact:true}).tap()
  await p.getByText('Share or save ZIP',{exact:true}).tap()
  await p.waitForFunction(()=>window.shared?.name.endsWith('.zip'))
  const combined=await p.evaluate(async()=>{
   const files=fflate.unzipSync(new Uint8Array(await shared.arrayBuffer()))
   return JSON.parse(fflate.strFromU8(files['Song.sibproj']))
  })
  assert.deepEqual([combined.sr,combined.bpm,combined.time_sig,combined.beat_offset_s],[44100,edited.bpm,4,0])
  assert.equal(combined.key_root,edited.root)
  assert.equal(combined.key_scale,edited.scale.replace(/\b[a-z]/g,c=>c.toUpperCase()))
  assert.deepEqual(combined.markers,markers)
  assert.deepEqual(combined.lyrics.timings,{1:33075})
  assert.deepEqual(combined.lyrics.section_bars,sheet.lyrics.section_bars)
  await windows()
  await p.getByText('Lyrics project · .sibproj',{exact:true}).tap()
  await p.waitForFunction(()=>window.shared?.name.endsWith('.sibproj'))
  const standalone=await p.evaluate(async()=>JSON.parse(await shared.text()))
  assert.deepEqual([standalone.sr,standalone.bpm,standalone.time_sig,standalone.beat_offset_s],[48000,93,3,.375])
  assert.deepEqual(standalone.lyrics.timings,sheet.lyrics.timings)
  assert.equal(standalone.lyrics.text,sheet.lyrics.text)
  console.log('PASS beat ZIP uses the song grid and markers, standalone lyrics retain their original grid')
  await tap('nav [data-tab=make]')
  await tap('#resetCapture')
  assert.equal(await p.isVisible('#phraseFields'),false)
  assert.equal(await p.locator('#capture audio[src]').count(),0)
  console.log('PASS clip guide, drum pairing, melody replacement, editable ZIP round trip')
  await p.selectOption('#source','reference')
  assert.equal(await p.isChecked('#refKit'),false)
  assert.equal(await p.isChecked('#refTempo'),true)
  assert.equal(await p.isVisible('#pads'),false)
  await p.setInputFiles('#clipFile',strikes(true))
  await p.check('#refKit')
  await tap('#previewPhrase')
  await wait('#phraseAudio[src]')
  assert.match(await p.innerText('#phraseInfo'),/BPM.*Found/)
  await tap('#generate')
  await p.waitForFunction(()=>document.querySelector('#loaded')?.offsetWidth>0||!document.querySelector('#alert').hidden)
  await wait('#loaded:not([hidden])')
  const sampled=await savePlan()
  assert.equal(sampled.sounds.drums,'kit:ref')
  assert.ok(sampled.embedded_kit.hits.kick||sampled.embedded_kit.hits.snare)
  assert.equal(sampled.embedded_kit.kit_id,sampled.reference.kit_id)
  await tap('nav [data-tab=make]')
  await p.uncheck('#refKit')
  await tap('#generate')
  await p.waitForFunction(()=>document.querySelector('#loaded')?.offsetWidth>0||!document.querySelector('#alert').hidden)
  await wait('#loaded:not([hidden])')
  const analyzed=await savePlan()
  assert.equal(analyzed.reference.bpm,sampled.reference.bpm)
  assert.notEqual(analyzed.sounds.drums,'kit:ref')
  assert.equal(analyzed.embedded_kit,undefined)
  assert.equal(analyzed.reference.samples,undefined)
  await tap('nav [data-tab=make]')
  await tap('#resetCapture')
  assert.equal(await p.inputValue('#source'),'replay')
  assert.equal(await p.locator('#capture audio[src]').count(),0)
  console.log('PASS reference groove, opt-in drum hits and analysis-only exchange')
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exitCode=1})
