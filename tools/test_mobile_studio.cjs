// Run against the bundled site with playwright-core and Chrome or Playwright WebKit.
const {chromium,webkit}=require('playwright-core')
const fs=require('node:fs')
const assert=require('node:assert/strict')
const url=process.argv[2]||'http://127.0.0.1:8766/'
const wk=process.argv.includes('--webkit')
const art=process.argv.includes('--art')
const name=wk?'webkit':'chrome'
const out='build/phone/qa/'+name+'-'
fs.mkdirSync('build/phone/qa',{recursive:true})
;(async()=>{
 const browser=wk?await webkit.launch({headless:true}):await chromium.launch({channel:'chrome',args:['--mute-audio','--disable-gpu']})
 const errors=[]
 try{
  const c=await browser.newContext({viewport:{width:390,height:844},deviceScaleFactor:1,isMobile:true,hasTouch:true,reducedMotion:'reduce'})
  const p=await c.newPage()
  p.on('pageerror',e=>errors.push(e.message))
  p.on('console',m=>{if(m.type()==='error')console.log('console',m.text().slice(-650))})
  await p.addInitScript(()=>{
   navigator.canShare=()=>true
   navigator.share=async d=>{window.shared=d.files[0]}
   // Capture the exact File sent to the native player, without a blob: network request.
   window.audioFiles=new Map()
   const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL)
   URL.createObjectURL=blob=>{
    const src=create(blob)
    if(blob.type==='audio/wav')audioFiles.set(src,blob)
    return src
   }
   URL.revokeObjectURL=src=>{audioFiles.delete(src);revoke(src)}
  })
  p.setDefaultTimeout(160000)
  const get=s=>p.locator(s)
  const tap=s=>get(s).tap()
  const tab=t=>tap(`nav [data-tab="${t}"]`)
  let nativePlayback=true
  const unavailable='This browser could not play the mix. You can still save it or share the WAV.'
  // Some Windows builds of Playwright WebKit have no media backend. Probe an
  // independent PCM file first, and only accept that specific failure there.
  async function checkPlayback(){
   const probe=await p.evaluate(async()=>{
    const {wav}=await import('./audio.js')
    const a=new Audio(),url=URL.createObjectURL(wav([new Float32Array(16000)],16000))
    try{
     return await new Promise(resolve=>{
      a.onloadedmetadata=()=>resolve({duration:a.duration})
      a.onerror=()=>resolve({error:a.error.code,context:typeof AudioContext})
      a.src=url
      a.load()
      setTimeout(()=>resolve({timeout:true}),5000)
     })
    }finally{URL.revokeObjectURL(url)}
   })
   if(wk&&probe.error===4&&probe.context==='undefined'){
    console.warn('Windows WebKit lacks PCM playback and Web Audio. Checking actual WAV files and the playback error UI; skipping transport timing.')
    nativePlayback=false
   }else assert.equal(probe.duration,1,JSON.stringify(probe))
  }
  const wavInfo=async()=>{
   const file=await get('#player').evaluate(async a=>{
    const b=await audioFiles.get(a.src).arrayBuffer(),d=new DataView(b)
    const tag=i=>String.fromCharCode(...new Uint8Array(b,i,4))
    let pos=12
    while(pos+8<b.byteLength&&tag(pos)!=='data'){
     const size=d.getUint32(pos+4,true)
     pos+=8+size+(size%2)
    }
    const bytes=d.getUint32(pos+4,true)
    let peak=0
    for(let i=pos+8;i<pos+8+bytes;i+=80)peak=Math.max(peak,Math.abs(d.getInt16(i,true)))
    return {signature:tag(0)+tag(8)+tag(pos),rate:d.getUint32(24,true),bits:d.getUint16(34,true),
      channels:d.getUint16(22,true),seconds:bytes/d.getUint32(28,true),peak}
   })
   assert.equal(file.signature,'RIFFWAVEdata')
   assert.equal(file.rate,24000)
   assert.equal(file.bits,16)
   assert.ok(file.peak>100&&file.seconds>3,JSON.stringify(file))
   return file
  }
  const snap=async (title,fullPage=false)=>{
   await p.evaluate(()=>Promise.all([...document.images].map(n=>n.decode())))
   await p.screenshot({path:out+title+'.png',animations:'disabled',fullPage})
   assert.equal(await p.evaluate(()=>document.documentElement.scrollWidth-innerWidth),0,title+' horizontal overflow')
  }
  const ready=async()=>{
   await p.waitForFunction(()=>document.querySelector('#status').hidden)
   if(await get('#alert').isVisible()){
    const message=await get('#alert').textContent()
    assert.ok(!nativePlayback&&message===unavailable,message)
   }
   assert.deepEqual(errors,[])
  }
  await p.goto(url)
  await get('#generate:enabled').waitFor({timeout:15000})
  assert.equal(await get('#takes').isChecked(),true)
  assert.equal(await get('#beatVocals').isChecked(),false)
  assert.equal(await get('#atmosphere').isChecked(),false)
  assert.equal(await get('#length').inputValue(),'')
  const presets=await get('#preset option').allTextContents()
  assert.ok(presets.length>=76)
  for(const title of ['Trap · Afterimage','Rap · Night ferry','Country · Daybreak'])assert.ok(presets.includes(title))
  const catalog=await p.evaluate(async()=>await (await fetch('catalog.json')).json())
  for(const [id,choices,min] of [['kit',catalog.kits,26],['lead',catalog.melodic,225],['low',catalog.bassSounds,18],
    ['harmony',catalog.melodic,225],['reply',catalog.melodic,225],['emotion',catalog.emotions,9],['arc',catalog.arcs,6]]){
   const ids=await get('#'+id+' option').evaluateAll(rows=>rows.map(r=>r.value))
   assert.ok(ids.length>min,id)
   assert.deepEqual(ids.sort(),['',...Object.keys(choices)].sort())
  }
  assert.equal(await get('#lead optgroup').count(),Object.keys(catalog.instrumentGroups).length)
  await get('#preset').selectOption({label:'Rap · Still here'})
  assert.equal(await get('#emotion').inputValue(),'heartbreak')
  assert.equal(await get('#arc').inputValue(),'recover')
  await get('#preset').selectOption('0')
  assert.equal(await get('#emotion').inputValue(),'')
  assert.equal(await get('#arc').inputValue(),'')
  const smoke=()=>get('.hero').evaluate(e=>{
   const s=getComputedStyle(e,'::before')
   return [s.animationName,s.animationPlayState,s.backgroundImage]
  })
  assert.equal((await smoke())[0],'none')
  await p.emulateMedia({reducedMotion:'no-preference'})
  const moving=await smoke()
  assert.match(moving[0],/plumeX.*plumeY/)
  assert.match(moving[2],/haze\.webp/)
  assert.deepEqual(await p.evaluate(async()=>{
   const i=new Image();i.src='haze.webp';await i.decode();return [i.naturalWidth,i.naturalHeight]
  }),[2304,1056])
  for(const [id,attr] of [['#record','class'],['#status','hidden']]){
   const toggle=()=>get(id).evaluate((e,a)=>a==='class'?e.classList.toggle('recording'):e.hidden=!e.hidden,attr)
   await toggle()
   assert.match((await smoke())[1],/^paused/)
   await toggle()
   assert.match((await smoke())[1],/^running/)
  }
  await p.emulateMedia({reducedMotion:'reduce'})
  await snap('create')
  await tap('#about')
  assert.match(await get('#credits').innerText().then(s=>s.replace(/\s+/g,' ')),/Red Eyes \(Tevin Dahl\).*Blue Eyes \(Erik Lewis\).*best friend Lewie.*whole new vibe/)
  await snap('credits')
  for(const section of ['library','write','session']){await tab(section);await snap(section)}
  await tab('make')
  await tap('#nextPreset');assert.equal(await get('#preset').inputValue(),'1')
  await tap('#prevPreset');assert.equal(await get('#preset').inputValue(),'0')
  for(const [width,height] of [[320,568],[430,932],[768,1024]]){
   await p.setViewportSize({width,height})
   await snap('create'+width)
   await get('#preset').selectOption('36')
   await tap('#beatVocals');await tap('#atmosphere')
   await snap('choices'+width)
   await tap('#beatVocals');await tap('#atmosphere')
  }
  await p.setViewportSize({width:390,height:844})
  await tap('#addAudio')
  await get('#capture[open]').waitFor()
  await tap('#capture summary')
  await get('#preset').selectOption('0')
  await get('#idea').fill('dark trap beat with a beat switch, deep 808 and piano')
  assert.equal(await get('#style').inputValue(),'')
  assert.equal(await get('#bpm').inputValue(),'')
  await tap('#producer summary')
  await get('#seed').fill('445')
  await tap('#producer summary')
  await ready()
  if(art){console.log(name,'art, credits, reduced motion and form checks passed');return}
  await checkPlayback()
  if(process.argv.includes('--exports')){
   await get('#preset').selectOption({label:'Trap · Afterimage'})
   await get('#length').selectOption('loop')
   await tap('#takes')
   await tap('#generate')
   await ready()
   await get('#loaded').waitFor()
   await wavInfo()
   for(const [label,hz] of [['Studio master',44100],['Recording mix',32000],['Stems, mix',24000]]){
    await tap('#share')
    await get('#options button').filter({hasText:label}).tap()
    assert.equal(await get('#wavRate option:checked').textContent(),'44.1 kHz')
    await get('#wavRate').selectOption({label:hz/1000+' kHz'})
    await snap('export-'+hz)
    await get('#options button.main').tap()
    await ready()
    assert.match(await get('#options p').innerText(),new RegExp(`${hz} Hz`))
    await get('#options button.main').tap()
    const stats=await p.evaluate(async()=>{
     const bytes=new Uint8Array(await shared.arrayBuffer())
     const files=shared.name.endsWith('.zip')?fflate.unzipSync(bytes):{[shared.name]:bytes}
     const wavs=Object.keys(files).filter(k=>k.toLowerCase().endsWith('.wav')).map(name=>{
      const b=files[name],d=new DataView(b.buffer,b.byteOffset,b.length)
      let pos=12,peak=0
      while(d.getUint32(pos)!==0x64617461){const n=d.getUint32(pos+4,true);pos+=8+n+n%2}
      const n=d.getUint32(pos+4,true)
      for(let i=pos+8;i<pos+8+n;i+=3)peak=Math.max(peak,Math.abs(d.getInt16(i+1,true))/32768)
      return {hz:d.getUint32(24,true),bits:d.getUint16(34,true),frames:n/6,peak}
     })
     const byExt=ext=>files[Object.keys(files).find(k=>k.endsWith(ext))]
     return {wavs,name:shared.name,seed:byExt('.json')?JSON.parse(fflate.strFromU8(byExt('.json'))).seed:null,
      midi:byExt('.mid')?fflate.strFromU8(byExt('.mid').slice(0,4)):null,
      notes:byExt('.txt')?fflate.strFromU8(byExt('.txt')):null}
    })
    assert.ok(stats.wavs[0].peak>.05&&stats.wavs[0].peak<.86)
    for(const wav of stats.wavs){
     assert.equal(wav.hz,hz)
     assert.equal(wav.bits,24)
     assert.equal(wav.frames,Math.round(4*240*hz/136))
    }
    if(hz===32000)assert.ok(stats.wavs[0].peak<=.502)
    if(hz===24000){
     assert.ok(stats.wavs.length>=6)
     assert.equal(stats.midi,'MThd')
     assert.equal(stats.seed,445)
     assert.match(stats.notes,/Granular chords/)
    }
    console.log(name,label,stats.wavs.length+' WAVs',stats.wavs[0])
   }
   return
  }
  await tap('#generate')
  await ready()
  await get('#loaded').waitFor()
  await p.waitForFunction(()=>{const a=document.querySelector('#player');return a.error||a.duration>3})
  const wav=await wavInfo()
  assert.equal(wav.channels,2)
  if(nativePlayback){
   assert.equal(await get('#player').evaluate(a=>a.error?.code||0),0)
   assert.ok(Math.abs(await get('#player').evaluate(a=>a.duration)-wav.seconds)<.001)
   await p.emulateMedia({reducedMotion:'no-preference'})
   if(await get('#player').evaluate(a=>a.paused))await tap('#play')
   await p.waitForFunction(()=>getComputedStyle(document.querySelector('.player .vinyl')).animationPlayState==='running')
   await tap('#play')
   await p.waitForFunction(()=>getComputedStyle(document.querySelector('.player .vinyl')).animationPlayState==='paused')
   await p.emulateMedia({reducedMotion:'reduce'})
  }else{
   assert.equal(await get('#player').evaluate(a=>a.error?.code),4)
   assert.equal(await get('#alert').textContent(),unavailable)
  }
  await snap('takes')
  assert.equal(await get('#takeTabs button').count(),3)
  assert.equal(await get('#monitor button').count(),3)
  const before=await p.evaluate(()=>{
   const a=document.querySelector('#player');a.pause();if(!a.error)a.currentTime=1.3
   return a.duration
  })
  for(const id of ['#takeTabs button:nth-child(3)','#monitor button:nth-child(2)','#monitor button:nth-child(3)']){
   await tap(id)
   const current=await wavInfo()
   assert.equal(current.channels,id.startsWith('#monitor')?1:2)
   assert.equal(current.seconds,wav.seconds)
   if(!nativePlayback)continue
   await p.waitForFunction(()=>document.querySelector('#player').readyState>=1)
   const timing=await get('#player').evaluate(a=>[a.currentTime,a.duration,a.paused])
   assert.ok(timing[0]>1.23&&timing[0]<1.42,JSON.stringify(timing))
   assert.ok(Math.abs(timing[1]-before)<.001)
   assert.equal(timing[2],true)
  }
  await tap('#share')
  await get('#options button').filter({hasText:'Editable SIB beat'}).tap()
  const plan=await p.evaluate(async()=>JSON.parse(await shared.text()))
  assert.equal(plan.take,'Bounce')
  assert.equal(plan.session_seed,445)
  assert.equal(plan.length,'auto_song')
  assert.equal(plan.design.lead_register,1)
  fs.writeFileSync(out+'take.json',JSON.stringify(plan))
  await tap('#share')
  await get('#options button').filter({hasText:'Timestamped chords'}).tap()
  await ready()
  await get('#options button').filter({hasText:'Share or save'}).tap()
  assert.match(await p.evaluate(()=>shared.text()),/0:00\.000/)
  await get('#locations button').filter({hasText:/^Beat switch$/}).first().tap()
  await ready()
  assert.match(await get('#playTag').textContent(),/BEAT SWITCH/)
  await get('#edits summary').filter({hasText:'Drums & 808'}).first().tap()
  const choose=async (id,text)=>get('#edit-'+id).selectOption({label:text})
  await choose('hats','Off')
  assert.equal(await get('#edit-timing').isVisible(),false)
  assert.equal(await get('#edit-pitch').isVisible(),false)
  await choose('hats','Steady eighths')
  assert.equal(await get('#edit-timing').isVisible(),true)
  assert.equal(await get('#edit-pitch').isVisible(),false)
  await choose('hats','Triplet rolls')
  assert.equal(await get('#edit-pitch').isVisible(),true)
  await choose('pitch','Falling')
  await choose('hats','Steady eighths')
  await choose('tone','Classic')
  assert.equal(await get('#edit-presence').isVisible(),false)
  await choose('tone','Round')
  assert.equal(await get('#edit-presence').isVisible(),true)
  await choose('backbeat','Snare + clap')
  await snap('drums')
  await get('#edits button').filter({hasText:/Apply drums/}).tap()
  await ready()
  await tap('#share')
  await get('#options button').filter({hasText:'Editable SIB beat'}).tap()
  const changed=await p.evaluate(async()=>JSON.parse(await shared.text()))
  assert.equal(changed.design.sub_voice,'round')
  assert.equal(changed.design.backbeat,'stack')
  assert.equal(changed.design.hat_style,'eighths')
  assert.equal(changed.design.hat_pitch,plan.design.hat_pitch)
  await get('#songActions button').filter({hasText:'Undo'}).tap()
  await ready()
  await get('#edits summary').filter({hasText:'Effects & sends'}).tap()
  await choose('effect','No extra effect')
  assert.equal(await get('#edit-effect_amount').isVisible(),false)
  assert.equal(await get('#edit-effect_placement').isVisible(),false)
  await choose('effect','Granular chords')
  await choose('effect_amount','50%')
  await choose('effect_placement','Hooks only')
  await get('#edits button').filter({hasText:/Apply effects/}).tap()
  await ready()
  await tap('#share')
  await get('#options button').filter({hasText:'Editable SIB beat'}).tap()
  const printed=await p.evaluate(async()=>JSON.parse(await shared.text()))
  assert.equal(printed.effect.mode,'granular')
  assert.equal(printed.effect.amount,50)
  assert.equal(printed.effect.placement,'hooks')
  assert.deepEqual(printed.sounds,plan.sounds)
  assert.deepEqual(printed.melody,plan.melody)
  await get('#edits summary').filter({hasText:'Edit notes'}).tap()
  await get('#edits button').filter({hasText:'Add note'}).tap()
  if(nativePlayback){
   await get('#edits button').filter({hasText:'Hear note'}).tap()
   await ready()
  }
  await get('#edits button').filter({hasText:'Apply notes'}).tap()
  await ready()
  await tap('#share')
  await get('#options button').filter({hasText:'Editable SIB beat'}).tap()
  assert.ok((await p.evaluate(async()=>JSON.parse(await shared.text()))).edited_parts.includes('melody'))
  await get('#edits summary').filter({hasText:'Mixer & variations'}).tap()
  const oldSrc=await get('#player').evaluate(a=>a.src)
  let prompt
  p.once('dialog',async d=>{prompt=d.message();await d.dismiss()})
  await get('#edits button').filter({hasText:/^Vary melody$/}).tap()
  assert.match(prompt,/Replace your melody edits/)
  assert.equal(await get('#player').evaluate(a=>a.src),oldSrc)
  assert.equal(await get('#status').isVisible(),false)
  await snap('edited',true)
  console.log(name,'matched takes, monitors, beat switch, settings, chord chart, undo and notes passed')
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
