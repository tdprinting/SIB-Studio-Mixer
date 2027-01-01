// Compare live Pyodide generation and MIDI/PCM with the same checkout on Windows.
// node tools/test_mobile_parity.cjs http://127.0.0.1:8766/ [--webkit] [--all | --ranked | --country | --masters | --phrasing] [--director]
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
  const catalog=await page.evaluate(async timeout=>{
   const c=await (await fetch('catalog.json')).json()
   const w=new Worker('worker.js')
   window.workerRequest=data=>new Promise((resolve,reject)=>{
    let step=data.action
    const t=setTimeout(()=>reject(Error('Worker timed out during '+step)),timeout)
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
  },Number(process.env.SIB_BROWSER_TIMEOUT)||300000)
  const chosen=process.argv.includes('--all')?catalog.presets:catalog.presets.slice(-8)
  function presetOptions(row,seed){
   const spec={...catalog.defaults,...row}
   const options={idea:row.idea,seed,beat_vocals:false,environment:'off',palette:'session',
    vocal_pocket:true,density:'balanced',length:'auto_song'}
   for(const k of ['style','mood','emotion','arc','flow','progression','chord_rhythm','bpm']){
    if(spec[k])options[k]=spec[k]
   }
   for(const k of ['humanize','glide','swing','drive','energy']){
    if(spec[k]>=0&&!(k==='energy'&&spec[k]===100))options[k==='drive'?'bass_drive':k]=spec[k]/100
   }
   return options
  }
  const cases=chosen.map((row,i)=>[row.name,presetOptions(row,3200+i)])
  cases.push(['Vocal loop with ambience',{idea:'dark melodic trap with a sung hook',style:'melodic_trap',
   length:'loop',seed:704,flow:'auto',bpm:136,beat_vocals:true,environment:'rain'}])
  cases.push(['Lo-fi instrumental with Vinyl',{idea:'quiet jazz guitar',style:'lofi',
   length:'loop',seed:310,flow:'auto',bpm:86,beat_vocals:false,environment:'vinyl'}])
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
   assert.equal(score.design.mix_pass,1)
   assert.equal(score.finisher.profile,'vocal_ready')
   cases.push([full_song?'Instrumental return after a desktop vocal':'Backing for a desktop vocal',
    {vocal_fixture:true,full_song,score}])
  }
  if(process.argv.includes('--ranked')||process.argv.includes('--country'))cases.length=0
  if(process.argv.includes('--country')||process.argv.includes('--all')){
   assert.equal(Object.keys(catalog.countryFeels).length,8)
   assert.equal(Object.keys(catalog.countryTakeLabels).length,7)
   cases.push(['Auto Producer genre only',{style:'country',seed:10432,bpm:104},'Hook ending'])
   for(const [i,feel] of Object.keys(catalog.countryFeels).filter(k=>k!=='auto').entries()){
    cases.push(['Country · '+catalog.countryFeels[feel],{style:'country',country_feel:feel,
     idea:'Full country instrumental',seed:8510+i,length:'auto_song',flow:'auto',environment:'off',beat_vocals:false}])
   }
   cases.push(['Country · June Hill',{style:'country',country_feel:'porch',seed:465298576,bpm:88,
    mood:'happy',root:2,scale:'major',length:'auto_song',flow:'auto',environment:'off',beat_vocals:false}])
   cases.push(['Auto Producer · Brush ballad',{style:'country',country_feel:'brushes',seed:1323,
    length:'auto_song',flow:'auto',environment:'off',beat_vocals:false},'Hook'])
   for(const feel of ['brushes','highway','trap']){
    cases.push(['Acoustic country · '+catalog.countryFeels[feel],{style:'country',country_feel:feel,
     idea:'Country instrumental',palette:'acoustic',seed:62980473,length:'auto_song',flow:'auto',
     environment:'off',beat_vocals:false}])
   }
   for(const part of ['Verse','Hook']){
    cases.push(['Country · Live sticks '+part,{style:'country',country_feel:'highway',bpm:116,seed:1125,
     sounds:{drums:'kit:livesticks',melody:'live:twang',chords:'live:steelgtr'},length:'auto_song',
     idea:'An open road country rock instrumental',flow:'auto',environment:'off',beat_vocals:false},part])
   }
   cases.push(['Auto Producer train verse',{style:'country',country_feel:'train',idea:'Full country instrumental with banjo and steel-string acoustic guitar',
    seed:4418,length:'auto_song',flow:'auto',environment:'off',beat_vocals:false},'Verse'])
   cases.push(['Auto Producer steel hook',{style:'country',country_feel:'brushes',idea:'Country ballad instrumental with pedal steel melody and acoustic guitar',
    seed:61084,length:'auto_song',flow:'auto',environment:'off',beat_vocals:false},'Hook'])
  }
  if(process.argv.includes('--ranked')||process.argv.includes('--all')){
   for(const [label,part,options] of [
    ['Strings','Hook',{style:'trap',idea:'dark strings and low piano chords. Cross stick kit',seed:61375,bpm:138,root:5,sounds:{melody:'live:strings'}}],
    ['Drill','Verse',{style:'drill',idea:'UK drill with sliding 808s and icy piano',seed:8392,bpm:142,root:6}],
    ['Guitar','Hook',{style:'country',idea:'fingerpicked country ballad with fiddle and brush room drums',seed:73019,bpm:87,root:4}],
    ['Slow verse','Verse',{style:'boombap',idea:'Reflective boom bap beat. Dusty upright piano and double bass, with a little guitar answering the hook.',mood:'emotional',seed:75393,bpm:87,root:0}],
    ['West Coast reply','Verse',{idea:'low key west coast rap beat',style:'westcoast',mood:'chill',seed:70416,bpm:97,sounds:{chords:'live:clavi'}}],
    ['R&B guitar','Verse',{idea:'hushed electric piano and a warm bass groove',style:'rnb',mood:'romantic',seed:13057,bpm:67,sounds:{chords:'live:jazzgtr'}}],
    ['Singer','Hook',{style:'melodic_trap',idea:'female vocals, strings and soft keys',seed:73192,bpm:148,root:0,beat_vocals:true}]
   ])cases.push(['Auto Producer '+label,{scale:'minor',length:'auto_song',flow:'auto',environment:'off',beat_vocals:false,...options},part])
  }
  if(process.argv.includes('--masters'))cases.length=0
  if(process.argv.includes('--masters')||process.argv.includes('--all')){
   // Held notes expose tiny cross-platform pitch errors hidden by short
   // 24 kHz previews. Print both tracks through the regular WAV exporter.
   for(const [name,options] of [
    ['Country steel',{style:'country',idea:'Country ballad with pedal steel and fingerpicked steel-string guitar',
     country_feel:'brushes',seed:31409,root:7,bpm:81,sounds:{chords:'live:steelgtr',melody:'live:pedalsteel'}}],
    ['Cello anthem',{style:'melodic_trap',idea:'Full melodic guitar trap anthem with steel-string acoustic guitar',
     bpm:124,seed:3842,root:3,sounds:{melody:'live:cello',chords:'live:steelgtr'}}]
   ])cases.push(['24-bit master · '+name,{length:'loop8',scale:'minor',beat_vocals:false,environment:'off',...options},null,true])
  }
  if(process.argv.includes('--phrasing'))cases.length=0
  if(process.argv.includes('--phrasing')||process.argv.includes('--all')){
   // Exact starting seeds from the listening comparison. Keep the 808 key
   // wrap, shared upbeats, piano fold-down and independent steel channels
   // under test even when the preset list is reordered.
   for(const [name,seed,rankedPart,part] of [
    ['Trap · Night orbit',570445],['Rap · Rearview',570219],['Country · Daybreak',570075],
    ['Late Night Lo-Fi',570090],['Trap · Rain Check',570321],['R&B · Slow sway',570139],
    ['Trap · Exit Signs',570023,null,'Final hook'],['Rap · Side street',570132],
    ['Country · Neon two-step',570103],['Trap · Black Ice',570618],
    ['Trap · Slow Flood',780317,'Hook'],['Trap · Cut time',780344,'Hook']
   ]){
    const row=catalog.presets.find(item=>item.name===name)
    assert.ok(row,name)
    cases.push(['Phrasing · '+name,presetOptions(row,seed),rankedPart,false,part])
   }
   for(const [name,seed,melody,chords] of [
    ['Trap · Night orbit',570445,'live:clean','live:nylon'],
    ['Trap · Black Ice',570618,'live:grand','live:strings']
   ]){
    const row=catalog.presets.find(item=>item.name===name)
    const options={...presetOptions(row,seed),length:'loop8',sounds:{melody,chords}}
    cases.push(['24-bit master · '+name,options,null,true])
   }
  }
  if(process.argv.includes('--director')){
   for(const [,options] of cases)if(!options.vocal_fixture)options.director='auto'
   for(const [director,idea] of [
    ['space','Dark trap. Clavinet lead, plucked string answers. Three repeated notes and room to rap.'],
    ['lift','A four-note falling piano hook with tenor sax answers. Save the hats for the hook.'],
    ['pulse','Rap beat with a picked guitar lead and punchy drums. Add a two-stage hook.']
   ])cases.push(['Beat Director · '+director,{idea,director,seed:3425,style:'trap',flow:'auto',
    length:'auto_song',beat_vocals:false,environment:'off'},'Hook'])
   const pin={
    bpm:136,root:7,scale:'minor',style:'trap',half:true,
    shape:{version:1,bars:Array.from({length:32},(_,i)=>i<2?[0,0,0,2,0]:[6,5,4,5,0]),
     sections:[[0,4,0,0],[4,8,2,1],[12,8,1,0],[20,8,2,1],[28,4,4,0]]},
    music:{pace:'pair',accents:Array(32).fill(1),low:[1,2,1]},
    kit_profile:{kick:[2,-4],hand:[1,2,-12],hat:[-5]},
    balance:[2,3,0,-4,-8,4],
    staging:{version:1,kind:'handoff',cues:[[0,4,'expose'],[12,4,'distant'],[24,4,'double']]}
   }
   const directorSong={style:'trap',director:'auto',length:'auto_song',palette:'session',seed:143,
    beat_vocals:false,environment:'off'}
   cases.push(['Director · pinned verse',{...directorSong,
    idea:'Full trap. Three note falling one-bar piano riff. Grand piano lead and long 808.'},
    null,false,'Verse',{pin}])
   for(const edit of ['Trade the lead in the last hook','Vary melody in the last hook',
      'Lower bass 2 dB and filter chords in the last hook'])
    cases.push(['Director · '+edit,{...directorSong,
     idea:'full song, grand piano lead, clean electric guitar answers'},null,false,'Final hook',{edit}])
   for(const [mode,idea,part] of [
    [1,'Chop the lead in the last hook','Final hook'],
    [2,'Pitch drop on the lead in hooks','Opening hook'],
    [3,'Scratch the lead in the first hook','Opening hook']
   ])cases.push(['Director · '+idea,{...directorSong,seed:7294,idea:'Dark trap song. '+idea+'.'},
                null,false,part,{cut:mode}])
   cases.push(['Director · jazz',{...directorSong,
    idea:'Swinging jazz piano lead, Stage 73 chords, tenor sax replies.'},null,false,'Final hook'])
   cases.push(['Director · horns',{...directorSong,
    idea:'Short brass stabs, open trumpet lead. Snare on 3.'},null,false,'Hook'])
  }
  for(const [name,options,rankedPart,master,part,recipe] of cases){
   const data=await page.evaluate(async ({options,rankedPart,master,part,recipe})=>{
    const b64=bytes=>{
     let s=''
     for(let i=0;i<bytes.length;i+=16384)s+=String.fromCharCode(...bytes.subarray(i,i+16384))
     return btoa(s)
    }
    if(rankedPart){
     const first=await workerRequest({action:'compose',options,takes:true,part:rankedPart})
     if(first.part!==rankedPart||first.takes.length!==3||!first.clips?.stereo)throw Error('No matched '+rankedPart)
     const ranked=[]
     for(const [i,{plan,substitutions}] of first.takes.entries()){
      if(Object.keys(substitutions).length)throw Error(JSON.stringify(substitutions))
      if(options.country_feel&&plan.playing?.country!==options.country_feel)throw Error('Wrong band on '+plan.take)
      if(options.style==='country'&&options.seed===10432){
       if(plan.length!=='auto_song'||plan.playing.country!==['shuffle','highway','radio'][i])
        throw Error('Wrong automatic Country form or band on '+plan.take)
       if(ranked.some(t=>t.plan.title===plan.title))throw Error('Duplicate take name')
      }
      const midi=await workerRequest({action:'midi',plan})
      ranked.push({plan,midi:b64(midi.bytes),wav:b64(first.clips.stereo[i])})
     }
     return {options,part:rankedPart,ranked}
    }
    const settings={}
    if(recipe?.pin){
     const book=await workerRequest({action:'study',op:'save',value:recipe.pin})
     settings.memory=book.memory
     settings.study=1
     settings.studyExpected=book.memory.guides[0]
    }
    if(recipe?.edit)settings.edit={directionEdit:recipe.edit}
    const first=await workerRequest(options.vocal_fixture?
     {action:'render',plan:options.score,part:options.full_song?'Final hook':'full'}:
     {action:'compose',options,...settings,part:part||(options.length==='loop'?'full':'Hook')})
    if(part&&first.part!==part)throw Error('Missing section '+part)
    const {plan,substitutions}=first.takes[0]
    if(Object.keys(substitutions).length)throw Error(JSON.stringify(substitutions))
    if(options.country_feel&&plan.playing?.country!==options.country_feel)throw Error('Wrong country band')
    if(options.country_feel==='porch'&&options.seed===465298576){
     if(plan.title!=='June Hill'||plan.sounds.bass!=='live:upright'||plan.sounds.melody!=='live:banjo'||
        plan.design.country_plucks!==1||plan.design.country_release!==1)throw Error('Wrong porch performance')
    }
    const midi=await workerRequest({action:'midi',plan})
    if(master){
     if(plan.sounds.melody!==options.sounds.melody||plan.sounds.chords!==options.sounds.chords)
      throw Error('Explicit string players changed')
     const file=await workerRequest({action:'master',plan,part:'full',sr:44100})
     return {options,plan,master:true,part:'full',midi:b64(midi.bytes),wav:b64(file.bytes)}
    }
    if(recipe?.pin&&(!plan.director.form||!plan.director.breaks||!plan.director.riff))throw Error('Missed study')
    if(recipe?.edit&&!plan.directions?.moves?.length)throw Error('Missed direction')
    if(recipe?.cut){
     const slot=plan.directions?.moves?.find(m=>m.action==='chop'&&m.amount===recipe.cut)
     if(!slot?.slices?.length||plan.beat_vocals)throw Error('Missed sample cut')
    }
    return {options,recipe,plan,part:first.part,midi:b64(midi.bytes),wav:b64(first.bytes)}
   },{options,rankedPart,master,part,recipe})
   console.log(wk?'WebKit':'Chrome',name,await check(data))
  }
  assert.deepEqual(errors,[])
 }finally{
  native.stdin.end()
  await browser.close()
 }
})().catch(e=>{console.error(e);process.exitCode=1})
