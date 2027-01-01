// node --expose-gc tools/test_mobile_large131.cjs
// Exercise the real handlers with tiny stand-ins for full WAVs and stem ZIPs.
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const read=name=>fs.readFileSync(path.resolve(__dirname,'../mobile',name),'utf8')
const app=read('app.js')
const grab=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)))
const evaluate=(env,code)=>new Function(...Object.keys(env),code)(...Object.values(env))

async function renders(){
 const workers=[],controls={replaceChildren(){},hidden:true}
 let releases=0,failure=null
 class Worker{
  constructor(){workers.push(this)}
  terminate(){this.ended=true}
  postMessage({action}){
   queueMicrotask(()=>{
    if(failure)return this.onmessage({data:{error:'Interrupted',restart:failure==='fatal'}})
    const bytes=action==='stems'?new Blob(['stems']):new Uint8Array([1,2,3])
    this.onmessage({data:{result:{bytes}}})
   })
  }
 }
 // Include the actual finisher callbacks in the GC check. They may keep
 // the finished Blob, but must not close over the original worker result.
 const el=()=>({children:[],append(...items){this.children.push(...items)},prepend(item){this.children.unshift(item)},
  setAttribute(){},replaceChildren(){this.children=[]},style:{},classList:{remove(){}}})
 const finisherHost=el()
 const env={learnTakes(){},window:{SIBWriter:{setBeatMap(){}}},el,icon(){},btn:(label,onclick)=>({...el(),onclick}),Worker,C:{styles:{}},player:{dataset:{}},history:[],keys:['C'],cacheReady:false,
  takeTitle:()=> 'Beat',$:id=>id==='#finisherHost'?finisherHost:controls,guard:fn=>fn,editor:(...args)=>()=>args,transport(){},
  releaseWriting(){releases++}}
 const api=evaluate(env,'let session,cancelJob,worker,busy=false;function work(on){busy=on}\n'+
  grab('function idleWorkerError(',"$('#cancel').onclick")+
  grab('function hasEditor(','function leaveEditor(')+
  grab('function renderFinisherCard(','function clearEditor(')+
  '\nreturn {request,playResult,session:()=>session}')
 function play(){
  const bytes=new Uint8Array([5,6,7])
  api.playResult({takes:[{plan:{bpm:100,length:'song'},passages:['Verse'],passageBars:{Verse:2}}],
   shared:['Verse'],bytes,finisher:{active:true,autoMix:true,unmask:true,lufs:-13,bands:[{name:'Mid'}]}},0,'full')
  return new WeakRef(bytes)
 }
 async function exportStems(){
  const data=await api.request({action:'stems'})
  assert.equal(await data.bytes.text(),'stems')
  return new WeakRef(data.bytes)
 }
 const wav=play(),current=api.session(),zip=await exportStems()
 assert.equal(workers[0].onmessage,null)
 assert.equal(releases,1)
 if(global.gc){
  for(let i=0;i<4;i++){await new Promise(ok=>setImmediate(ok));global.gc()}
  assert.equal(wav.deref(),undefined,'Editor retained a second copy of the current WAV')
  assert.equal(zip.deref(),undefined,'Idle worker retained the completed stem ZIP')
  console.log('PASS editor and idle worker release the source WAV and completed ZIP')
 }else console.log('Use --expose-gc to also check memory retention')
 failure='recoverable'
 await assert.rejects(api.request({action:'master'}),/Interrupted/)
 assert.equal(workers[0].onmessage,null)
 assert.equal(workers.length,1)
 failure='fatal'
 await assert.rejects(api.request({action:'recording'}),/Interrupted/)
 assert.equal(workers[0].ended,true)
 assert.equal(releases,3)
 assert.equal(api.session(),current)
 assert.deepEqual(current.shared,['Verse'])
 assert.equal(current.info.passageBars.Verse,2)
 assert.equal(current.meter.lufs,-13)
 assert.equal(finisherHost.children.length,1)
 current.finisherMonitor("stereo")
 assert.deepEqual([...new Uint8Array(await current.audio.arrayBuffer())],[5,6,7])
 failure=null;controls.hidden=false
 await exportStems()
 assert.equal(releases,3,'Do not stop the visible lyric editor')
 assert.equal(workers.length,2)
 workers[1].onerror({currentTarget:workers[1]})
 assert.equal(workers[1].ended,true)
 await api.request({action:'master'})
 assert.equal(workers.length,3)
 assert.equal(api.session(),current)
 console.log('PASS active lyrics, idle failures, retries, saved audio and passage metadata')
}

async function sharing(){
 let closes=0,mode='abort',download,link
 const errors=[],files=[]
 const gate=Promise.withResolvers()
 const navigator={canShare:()=>true,share:async({files:[file]})=>{
  files.push(file)
  if(mode==='abort')throw new DOMException('Cancelled','AbortError')
  if(mode==='delay')return gate.promise
  if(mode!=='sent')throw new DOMException('Unavailable','NotAllowedError')
 }}
 const document={body:{append(){}},createElement(){
  if(mode==='failure')throw Error('Download failed')
  return {download:'',click(){download=this.download;link=this.href},remove(){}}
 }}
 const env={navigator,document,toast(){},setTimeout:fn=>fn(),error:e=>errors.push(e.message),
  close(){closes++},btn:(textContent,onclick)=>({textContent,onclick,isConnected:true})}
 const storage=read('storage.js')
 const shareExport=evaluate(env,storage.slice(storage.indexOf('async function share('),
  storage.indexOf('export async function offline('))+grab('function shareExport(','async function chooseRate(')+
  '\nreturn shareExport')
 const file=new File(['track'],'Song - Stems.zip',{type:'application/zip'})
 const button=shareExport(file,'Share or save to Files')
 await button.onclick()
 assert.equal(closes,0)
 assert.equal(download,undefined)
 mode='failure'
 await button.onclick()
 assert.equal(closes,0)
 assert.deepEqual(errors,['Download failed'])
 assert.equal(button.disabled,false)
 mode='sent'
 await button.onclick()
 assert.equal(closes,1)
 assert.equal(files.length,3)
 assert.ok(files.every(f=>f===file),'Retry the same export without another render')
 mode='fallback'
 await shareExport(file,'Share or save ZIP').onclick()
 assert.equal(download,file.name)
 assert.match(link,/^blob:/)
 assert.equal(closes,2)
 mode='delay'
 const stale=shareExport(file,'Share or save ZIP')
 const pending=stale.onclick()
 await stale.onclick()
 assert.equal(files.length,5,'One native share per attempt')
 stale.isConnected=false
 gate.resolve()
 await pending
 assert.equal(closes,2,'A delayed share must not dismiss a different sheet')
 console.log('PASS same-file share retry, native success, download fallback and stale sheet dismissal')
}

;(async()=>{await renders();await sharing()})().catch(e=>{console.error(e);process.exitCode=1})
