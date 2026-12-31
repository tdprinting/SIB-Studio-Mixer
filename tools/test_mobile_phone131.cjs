// Run from a checkout with build/phone/site/catalog.json and playwright-core.
// No live site, Python worker, device inputs or user projects are used.
const assert=require('node:assert/strict')
const path=require('node:path')
const fs=require('node:fs')
const {chromium,webkit}=require('playwright-core')
const mobile=path.resolve(__dirname,'../mobile'),site=path.resolve(__dirname,'../build/phone/site')

async function previewChecks(){
 const source=fs.readFileSync(path.join(mobile,'audio.js'))
 const {resolveMedia,sources,preview,wav,filename}=await import('data:text/javascript;base64,'+source.toString('base64'))
 const audio=(name,values)=>Object.assign(wav([Float32Array.from(values)],24000),{name,projectPath:'Song/Audio/'+name})
 const a=audio('A.wav',[...Array(24).fill(.2),-.2,-.2])
 const b=audio('B.wav',Array(12).fill(.4))
 const other={name:'A.wav',projectPath:'Other/Audio/A.wav'}
 const print={name:'SIB preview.wav',projectPath:'Other/SIB preview.wav'}
 assert.equal(resolveMedia([other],'Audio/A.wav','song/'),null)
 assert.equal(resolveMedia([print],print.name,'song/'),null)
 assert.equal(resolveMedia([a,other],'Audio\\A.WAV','song/'),a)
 assert.equal(resolveMedia([a,a],'Audio/A.wav','song/'),null)
 const loose={name:'A.wav'}
 assert.equal(resolveMedia([other,loose],'Audio/A.wav','song/'),loose)
 const base={file_id:'a',start:0,length:24}
 const project={sr:24000,files:{a:{path:'Audio/A.wav'},b:{path:'Audio/B.wav'}},tracks:[
  {kind:'reference',solo:true,clips:[{...base,file_id:'ref'}]},
  {clips:[base,{file_id:'b',start:3,length:12,fade_in:5,fade_out:5},
    {...base,start:8,length:2,src_in:24},{...base,muted:true}]},
  {clips:[{...base,pan:0}],volume_db:-6},{mute:true,clips:[base]}
 ]}
 assert.deepEqual(sources(project).map(e=>e.c.file_id),['a','b','a','a'])
 const result=await preview(project,[a,b],'song/',()=>{})
 const samples=new DataView(await result.arrayBuffer())
 const low=6420/32768,high=12840/32768
 for(let i=0;i<24;i++){
  const blend=Math.sqrt(Math.max(0,Math.min(1,(i-3)/4,(14-i)/4)))
  const top=i===8||i===9?-low:low*(1-blend)+high*blend
  const expected=Math.round(32100*(top+low*10**(-6/20)))
  assert.equal(samples.getInt16(44+4*i,true),expected,'take layering at frame '+i)
 }
 project.tracks[2].solo=true
 assert.equal(sources(project).length,1)
 project.tracks=[{clips:[{...base,length:12,fade_in:12,fade_out:12}]}]
 const both=new DataView(await (await preview(project,[a],'song/',()=>{})).arrayBuffer())
 assert.equal(both.getInt16(44+4*5,true),Math.round(32100*low*Math.sqrt(5*6)/11))
 assert.ok(Buffer.byteLength(filename('夜'.repeat(90))+' - Lyrics.sibproj')<=255)
 assert.equal(filename('a'.repeat(89)+'🎹'),'a'.repeat(89))
 assert.equal(filename('Keys 🎹 ..'),'Keys 🎹')
 assert.equal(filename('PRN.txt'),'_PRN.txt')
 console.log('PASS project-local media, reference exclusion, takes across files, fades and solo')
 return Buffer.from(await a.arrayBuffer())
}

async function phoneChecks(buffer){
 const browser=process.argv.includes('--webkit')?await webkit.launch():await chromium.launch({channel:'chrome',args:['--mute-audio','--disable-gpu']})
 try{
  const p=await browser.newPage({viewport:{width:390,height:844},isMobile:true,hasTouch:true,
   reducedMotion:'reduce',serviceWorkers:'block'})
  p.setDefaultTimeout(15000)
  const errors=[]
  p.on('pageerror',e=>errors.push(e.message))
  await p.route('**/*',route=>{
   const {origin,pathname}=new URL(route.request().url())
   if(origin!=='https://sib.test')return route.abort()
   const name=pathname==='/'?'index.html':pathname.slice(1)
   const file=path.join(['catalog.json','runtime/fflate.js','tape.png','cd.png','haze.webp'].includes(name)?site:mobile,name)
   return fs.existsSync(file)?route.fulfill({path:file}):route.abort()
  })
  await p.addInitScript(()=>{
   window.Worker=class{
    postMessage(data){
     window.lastQuery=data
     // Emulate Python str.splitlines() while keeping the test independent of Pyodide.
     const lines=data.text.split(/[\n\u2028\u2029]/).map((text,index)=>({text,index,bar:index+1,syllables:1}))
     const result={lines,ideas:{tips:[],endings:[],sketches:[]},groups:{},stats:{},issues:{}}
     queueMicrotask(()=>this.onmessage({data:{id:data.id,result}}))
    }
    terminate(){}
   }
   navigator.canShare=()=>true
   navigator.share=async({files})=>{window.shared=files[0]}
   window.requests=[]
   Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:()=>new Promise((resolve,reject)=>{
    const track={stop(){this.stopped=true}}
    requests.push({allow:()=>resolve({getTracks:()=>[track]}),reject,track})
   })}})
   window.recorders=[]
   window.MediaRecorder=class{
    constructor(){recorders.push(this)}
    start(){this.state='recording'}
    stop(){
     this.state='inactive'
     this.ondataavailable({data:document.querySelector('#clipFile')._fixture})
     this.onstop()
    }
   }
  })
  await p.goto('https://sib.test/')
  await p.waitForSelector('#generate:enabled')
  const tap=s=>p.locator(s).tap()
  const zipped=await p.evaluate(async()=>{
   const {unpack}=await import('./audio.js')
   const zip=fflate.zipSync({'Song/Audio/Original.M4A':new Uint8Array([1]),'Song/Demo.WAV':new Uint8Array([2])})
   return (await unpack([new File([zip],'Test.zip')])).map(f=>[f.name,f.type,f.projectPath])
  })
  assert.deepEqual(zipped,[['Original.M4A','audio/mp4','Song/Audio/Original.M4A'],['Demo.WAV','audio/wav','Song/Demo.WAV']])
  const group=['Drift.sibproj','North.sibproj','Drift.sibbeat.json','Spare.sibbeat.json']
  await p.setInputFiles('#files',group.map(name=>({name,mimeType:'application/octet-stream',
   buffer:Buffer.from(JSON.stringify({name,tracks:[],files:{},lyrics:{text:name}}))})))
  const choice=name=>p.locator('#options').getByRole('button',{name,exact:true})
  await choice('Spare.sibbeat.json').waitFor()
  assert.equal(await choice('Drift.sibbeat.json').count(),0)
  await choice('Drift.sibproj').tap()
  await choice('Open editable beat').waitFor()
  await tap('#dismiss')
  const edits=await p.evaluate(async()=>{
   const {noteEditor}=await import('./notes.js')
   const box=document.createElement('div'),updates=[]
   const notes={melody:[[.125,3.2,63,89]],bass:[[.123456789,5.25,40,70,44]]}
   noteEditor(box,{plan:{loop_bars:4},notes},{melody:'Melody',bass:'Bass'},
    changes=>updates.push(structuredClone(changes)),()=>{})
   const click=text=>[...box.querySelectorAll('button')].find(b=>b.textContent===text).click()
   const velocity=n=>{
    const input=box.querySelectorAll('input')[3]
    input.value=n
    input.dispatchEvent(new Event('change'))
   }
   click('Add note');click('Remove note');click('Apply notes')
   velocity(91);velocity(89)
   const track=box.querySelector('#noteTrack')
   track.value='bass'
   track.dispatchEvent(new Event('change'))
   velocity(85)
   click('Apply notes')
   return updates
  })
  assert.deepEqual(edits,[{notes:{bass:[[.123456789,5.25,40,85,44]]}}])
  console.log('PASS only net note edits freeze a player, retaining bass offsets and glide')
  await tap('#addAudio')
  await p.setInputFiles('#clipFile',{name:'Original.wav',mimeType:'audio/wav',buffer})
  const original=await p.evaluate(bytes=>{
   document.querySelector('#clipFile')._fixture=new Blob([new Uint8Array(bytes)],{type:'audio/wav'})
   return document.querySelector('#inputAudio').src
  },[...buffer])
  await tap('#record')
  assert.equal(await p.innerText('#record'),'Cancel')
  await tap('#record')
  await tap('#record')
  await p.evaluate(()=>{requests[1].allow();requests[0].allow()})
  assert.equal(await p.innerText('#record'),'Stop')
  assert.equal(await p.evaluate(()=>requests[0].track.stopped&&!requests[1].track.stopped),true)
  await p.evaluate(()=>recorders[0].onerror())
  assert.equal(await p.evaluate(()=>requests[1].track.stopped),true)
  assert.equal(await p.isEnabled('#source'),true)
  await tap('#pairDrums')
  await tap('#recordDrums')
  await p.evaluate(()=>requests[2].allow())
  await p.evaluate(()=>recorders[0].stop())
  assert.equal(await p.getAttribute('#inputAudio','src'),original)
  assert.equal(await p.innerText('#recordDrums'),'Stop')
  assert.equal(await p.evaluate(()=>document.body.classList.contains('quiet')),true)
  await tap('#recordDrums')
  assert.ok(await p.getAttribute('#drumAudio','src'))
  assert.equal(await p.evaluate(()=>requests[2].track.stopped),true)
  assert.equal(await p.isEnabled('#source'),true)
  console.log('PASS cancelled permission, late grants, recorder interruption, stale callback and drum recording')

  await tap('nav [data-tab=write]')
  await p.fill('#lyrics','Night\u2028Light\u2029Sky')
  await p.waitForFunction(()=>window.lastQuery?.text.includes('Sky'))
  assert.equal(await p.evaluate(()=>lastQuery.line),2)
  assert.equal(await p.evaluate(()=>lastQuery.text),'Night\nLight\nSky')
  assert.equal(await p.locator('#report .flowRow').count(),3)
  await tap('#rehearse')
  assert.deepEqual(await p.locator('#cues button').allTextContents(),['Night','Light','Sky'])
  await tap('#exitStage')
  await p.evaluate(async()=>{
   window.w=await import('./write.js')
   w.openWriting({name:'Refrain',bpm:120,time_sig:3,sr:48000,beat_offset_s:.25,
    lyrics:{text:'Verse 1\nI said:\n{2} Wait for me\n[Hook]\nAgain',section_bars:{3:7}}})
  })
  await tap('#rehearse')
  assert.deepEqual(await p.locator('#cues button').allTextContents(),['I said:','Wait for me','Again'])
  await tap('#exitStage')
  await tap('#sendLyrics')
  await p.getByText('Timed lyrics · LRC',{exact:true}).tap()
  assert.equal(await p.evaluate(()=>shared.text()),'[00:00.25]I said:\n[00:01.75]Wait for me\n[00:09.25]Again')
  await p.evaluate(()=>{
   w.openWriting({name:'Chorus',bpm:100,sr:44100,lyrics:{
    text:'[Hook]\n[Hook]\nAgain\nAgain',section_bars:{0:2,1:4},timings:{2:50000,3:95000}}})
  })
  async function cut(start,end){
   await p.locator('#lyrics').evaluate((el,[a,b])=>{el.focus();el.setSelectionRange(a,b)},[start,end])
   await p.keyboard.press('Backspace')
  }
  await cut(0,7)
  await cut(7,13)
  const edited=await p.evaluate(()=>w.windowsProject().lyrics)
  assert.equal(edited.text,'[Hook]\nAgain')
  assert.deepEqual(edited.section_bars,{0:4})
  assert.deepEqual(edited.timings,{1:95000})
  await tap('#structure')
  await p.getByRole('button',{name:'Verse',exact:true}).tap()
  await p.fill('#songTitle','Revised')
  await tap('#undoLine')
  assert.equal(await p.inputValue('#songTitle'),'Revised')
  assert.equal(await p.inputValue('#lyrics'),edited.text)
  console.log('PASS Windows section headings, LRC, repeated hooks, tap remapping and rewrite undo')

  await p.evaluate(()=>{
   window.backup=w.draftSnapshot()
   const save=Storage.prototype.setItem
   window.restoreSave=()=>Storage.prototype.setItem=save
   Storage.prototype.setItem=()=>{throw new DOMException('Full','QuotaExceededError')}
  })
  await p.fill('#lyrics','Latest words')
  await tap('#drafts')
  await p.getByText('New song',{exact:true}).tap()
  await tap('#drafts')
  await p.locator('#options button').filter({hasText:'Revised'}).tap()
  assert.equal(await p.inputValue('#lyrics'),'Latest words')
  assert.match(await p.innerText('#draftStatus'),/memory only/)
  await p.evaluate(()=>{restoreSave();w.attachWriting('Beat',120,backup.id,null,backup)})
  assert.equal(await p.inputValue('#lyrics'),'Latest words')
  await p.evaluate(()=>{window.newer=w.draftSnapshot();localStorage.clear()})
  await p.evaluate(()=>w.attachWriting('Beat',120,backup.id,null,backup))
  assert.equal(await p.inputValue('#lyrics'),edited.text)
  assert.deepEqual(await p.evaluate(()=>w.windowsProject().lyrics.timings),{1:95000})
  await p.evaluate(()=>w.attachWriting('Beat',120,newer.id,null,newer))
  assert.equal(await p.inputValue('#lyrics'),'Latest words')
  await p.evaluate(()=>{
   w.openWriting({name:'Passage',bpm:120,sr:48000,lyrics:{text:'My hook'}})
   const audio=document.querySelector('#player')
   audio.dataset.songOffset='24'
   Object.defineProperty(audio,'currentTime',{value:.5,writable:true})
  })
  await tap('#rehearse')
  await tap('#stamp')
  assert.deepEqual(await p.evaluate(()=>w.windowsProject().lyrics.timings),{0:24.5*48000})
  const beat=await p.evaluate(()=>w.windowsProject(44100,{plan:{bpm:131,root:0,scale:'harmonic minor'},
   markers:[[0,'Intro'],[4*240/131,'Verse 1']]}))
  assert.equal(beat.key_root,0)
  assert.equal(beat.key_scale,'Harmonic Minor')
  assert.deepEqual(beat.lyrics.timings,{0:24.5*44100})
  assert.deepEqual(beat.markers,[{pos:0,name:'Intro',kind:'section'},
   {pos:Math.round(4*240/131*44100),name:'Verse 1',kind:'section'}])
  await tap('#backStart')
  await tap('#cues button')
  assert.equal(await p.evaluate(()=>document.querySelector('#player').currentTime),.5)
  await tap('#exitStage')
  console.log('PASS draft recovery, newer draft priority and passage-relative seeking with full-song timestamps')

  // Exercise the actual Library save/load path after the localStorage copy is lost.
  await p.setInputFiles('#files',{name:'Sample.wav',mimeType:'audio/wav',buffer})
  await p.waitForSelector('#loaded:not([hidden])')
  await p.evaluate(()=>w.openWriting({name:'Linked lyrics',bpm:97,sr:32000,lyrics:{
   text:'My library draft',timings:{0:12345}}}))
  await tap('#save')
  await p.getByText('Save on device',{exact:true}).tap()
  await p.locator('#toast').filter({hasText:'Saved to Library'}).waitFor()
  await p.evaluate(()=>localStorage.clear())
  await p.reload()
  await p.waitForSelector('#generate:enabled')
  await tap('nav [data-tab=library]')
  await tap('#saved .item button:first-child')
  await p.waitForSelector('#loaded:not([hidden])')
  assert.equal(await p.inputValue('#lyrics'),'My library draft')
  assert.equal(await p.inputValue('#lyricBpm'),'97')
  assert.deepEqual(await p.evaluate(async()=>(await import('./write.js')).windowsProject().lyrics.timings),{0:12345})
  assert.deepEqual(errors,[])
  console.log('PASS Library restores its linked text, tempo and taps without localStorage')
 }finally{await browser.close()}
}
previewChecks().then(phoneChecks).catch(e=>{console.error(e);process.exitCode=1})
