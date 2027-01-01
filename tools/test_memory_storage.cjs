// Run only the real storage/request callbacks with synthetic browser objects.
const source=require('node:fs').readFileSync('mobile/app.js','utf8')
const vm=require('node:vm'),assert=require('node:assert/strict')
function part(a,b){
 const start=source.indexOf(a),end=source.indexOf(b,start)
 assert.ok(start>=0&&end>start)
 return source.slice(start,end)
}
const callbacks=part('const memoryKey=','function selectedStudy()')+
 part('async function saveStudies(','async function importStudies(')+
 part('async function request(data)',"$('#cancel').onclick=")
const library=n=>({version:1,ratings:2,guides:Array.from({length:n},(_,i)=>({bpm:90+i}))})
const saved=JSON.stringify(library(21))
function fixture(mode='normal',initial=saved){
 let raw=initial,writes=0
 const messages=[]
 const ctx={
  busy:false,C:true,memory:null,worker:null,cacheReady:null,clip:null,pads:[],
  $:()=>({hidden:false}),work:on=>{ctx.busy=on},idleWorkerError(){},toast:m=>messages.push(m),
  memoryStatus(){},setTimeout,
  localStorage:{
   getItem(){if(mode==='denied')throw Error('read denied');return raw},
   setItem(k,s){
    writes++
    if(mode==='full'||(mode==='labels'&&s.includes('studyCards')))
     throw Object.assign(Error('full'),{name:'QuotaExceededError'})
    raw=s
   }
  },
  Worker:class{
   postMessage(request){
    if(mode==='race')raw=JSON.stringify(library(23))
    const result={memory:library(22),studyCards:['card'],added:1}
    this.onmessage({data:{result}})
   }
  }
 }
 vm.runInNewContext(callbacks+'\nreadMemory()',ctx)
 return {ctx,messages,raw:()=>raw,writes:()=>writes}
}
const tests={
 async 'a normal private import commits and reports success'(){
  const f=fixture()
  await f.ctx.saveStudies('import','mock')
  assert.equal(JSON.parse(f.raw()).guides.length,22)
  assert.match(f.messages[0],/Studies saved/)
 },
 async 'failed study import reports no success and leaves existing studies selected'(){
  const f=fixture('full')
  await assert.rejects(f.ctx.saveStudies('import','mock'),/storage/)
  assert.equal(f.raw(),saved);assert.equal(f.ctx.memory.guides.length,21)
  assert.ok(!f.messages.some(s=>s.includes('saved')))
 },
 async 'a quota error cannot advance the rating or comparison receipt'(){
  for(const action of ['rate','lesson']){
   const f=fixture('full')
   await assert.rejects(f.ctx.request({action,op:'undo'}),/storage/)
   assert.equal(f.raw(),saved);assert.equal(f.ctx.memory.guides.length,21)
  }
 },
 async 'a smaller retry drops rebuildable cards and persists all measurements'(){
  const f=fixture('labels')
  await f.ctx.saveStudies('import','mock')
  assert.deepEqual(JSON.parse(f.raw()),library(22))
 },
 async 'a denied read cannot authorize overwriting a library'(){
  const f=fixture('denied')
  await assert.rejects(f.ctx.request({action:'rate'}),/storage/)
  assert.equal(f.writes(),0);assert.equal(f.raw(),saved)
 },
 async 'malformed or newer memory survives an automatic history save'(){
  for(const old of ['{"version":1,"guides":[','{"version":2}']){
   const f=fixture('normal',old)
   await f.ctx.request({action:'compose',study:1})
   assert.equal(f.raw(),old);assert.equal(f.writes(),0)
  }
 },
 async 'composition still returns a take when storage is full'(){
  const f=fixture('full')
  const result=await f.ctx.request({action:'compose',study:1})
  assert.ok(result);assert.equal(f.raw(),saved);assert.equal(f.ctx.busy,false)
 },
 async 'a later change in another tab wins'(){
  const f=fixture('race')
  await assert.rejects(f.ctx.saveStudies('import','mock'),/changed/)
  assert.equal(JSON.parse(f.raw()).guides.length,23);assert.equal(f.writes(),0)
 }
}
;(async()=>{
 let passed=0
 for(const [name,test] of Object.entries(tests)){
  try{await test();passed++}
  catch(e){console.error('FAILED',name,e.message);process.exitCode=1}
 }
 console.log(passed+'/'+Object.keys(tests).length,'memory callback tests passed')
})()
