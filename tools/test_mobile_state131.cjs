// Pure Node checks for mobile state transitions. No browser, device files or engine.
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const read=file=>fs.readFileSync(path.resolve(__dirname,'../mobile',file),'utf8')

function edits(){
 const nodes=[],fields={},writes=[]
 function el(tag,text='',cls=''){
  const b={tag,text,cls,children:[],style:{},classList:{add(){}},
   setAttribute(k,v){this[k]=v},append(...items){this.children.push(...items)},
   replaceChildren(){this.children=[]}}
  nodes.push(b)
  return b
 }
 const $=s=>fields[s]??=el('div')
 const btn=(name,onclick,cls)=>Object.assign(el('button',name,cls),{onclick})
 const select=(id,choices,initial)=>fields[id]=Object.assign(el('select'),{value:String(initial??Object.keys(choices)[0])})
 const label=(name,field)=>Object.assign(el('label',name),{field})
 const mock={$,el,btn,label,select,document:{createTextNode:s=>s},icon(){},toast(){},pretty:String}
 const source=read('editor.js').replace(/^import .*$/gm,'').replace(/^export /gm,'')
 const editor=new Function(...Object.keys(mock),source+'\nreturn editor')(...Object.values(mock))
 const sounds={drums:'kit',bass:'sub',melody:'keys',chords:'keys',counter:'keys'}
 const plan={sounds,loop_bars:1,length:'loop',progression:[0],gains:{},instrument_clip:{enabled:true}}
 const catalog={sounds:{},kits:{kit:'Kit'},bassSounds:{sub:'Sub',bass:'Bass'},melodic:{keys:'Keys',guitar:'Guitar'},
  ambience:{off:'Off'},vocals:{off:'Off'},fills:{auto:'Auto'},bass:{auto:'Auto'},qualities:{auto:'Auto'}}
 const grid=[{kick:[{on:false,vel:85,div:1}]}]
 editor({plan,grid,parts:[],passages:[],canHook:true},catalog,x=>writes.push(structuredClone(x)),null,'Verse',null,()=>{})
 const choose=(id,value)=>{fields[id].value=value;fields[id].onchange?.()}
 const press=name=>nodes.find(b=>b.text===name).onclick()
 choose('change-melody','guitar');choose('change-melody','keys');press('Apply sounds')
 assert.equal(writes.length,0)
 choose('change-bass','bass');press('Apply sounds')
 assert.deepEqual(writes.pop(),{sounds:{bass:'bass'}})
 choose('change-melody','guitar');press('Apply sounds')
 assert.equal(writes.pop().sounds.melody,'guitar')
 const pad=nodes.find(b=>b['aria-label']==='kick step 1')
 press('Apply pattern')
 choose('hitType','2');pad.onclick()
 choose('hitType','0');pad.onclick();press('Apply pattern')
 assert.equal(writes.length,0)
 pad.onclick();press('Apply pattern')
 assert.deepEqual(writes.pop(),{grid:[{kick:[{on:true,vel:115,div:1}]}],hooksOnly:true})
 assert.equal(grid[0].kick[0].on,false)
 pad.onclick()
 const scope=nodes.find(b=>b.children.includes('Change hooks only')).children[0]
 scope.checked=false;scope.onchange();press('Apply pattern')
 assert.equal(writes.pop().hooksOnly,false)
 console.log('PASS reverted clip choice, real player changes, drum steps and hook scope')
}

async function offline(){
 const scope='https://example.invalid/studio/',events={}
 const self={registration:{scope},addEventListener:(k,v)=>events[k]=v}
 let fault,calls=0
 const caches={async open(){
  if(fault==='open')throw Error('Unavailable')
  return {async match(){
   if(fault==='read')throw Error('Unavailable')
   if(!fault)return 'saved'
  },async put(){throw Error('Storage full')}}
 }}
 const fetch=async()=>{calls++;return {ok:true,clone(){return this},source:'online'}}
 new Function('self','caches','fetch',read('sw.js'))(self,caches,fetch)
 function request(){
  let promise
  events.fetch({request:new Request(scope+'catalog.json'),respondWith:p=>promise=p})
  return promise
 }
 assert.equal(await request(),'saved')
 assert.equal(calls,0)
 for(fault of ['open','read','write'])assert.equal((await request()).source,'online')
 assert.equal(calls,3)
 console.log('PASS offline cache hits and network fallback after cache errors')
}

async function engine(){
 const self={location:{href:'https://example.invalid/studio/worker.js'}}
 const files=new Map(),messages=[]
 let job,boots=0
 class XHR{open(){} send(){throw Error('NetworkError')}}
 const mock={self,console:{error(){}},report(){},postMessage:m=>messages.push(m),
  XMLHttpRequest:XHR,importScripts(){},fetch:async()=>({ok:true,arrayBuffer(){}}),
  loadPyodide:async()=>{
   boots++
   return {loadPackage(){},unpackArchive(){},globals:{set(){},delete(){}},
    FS:{writeFile:(k,v)=>files.set(k,v),readFile:k=>files.get(k),unlink:k=>files.delete(k),
     readdir:()=>[...files.keys()].map(k=>k.slice(5))},
    runPython:text=>text==='import studio'?null:job()}
  }}
 new Function(...Object.keys(mock),read('worker.js'))(...Object.values(mock))
 assert.throws(()=>self.loadPack('keys'),/Connect to the internet/)
 async function run(data,fn){
  job=fn
  await self.onmessage({data})
  assert.equal(messages.length,1)
  return messages.pop()
 }
 const fail=await run({action:'render',audio:new ArrayBuffer(2)},()=>{
  files.set('/tmp/output.wav',new Uint8Array([9]))
  files.set('/tmp/mono-1.wav',new Uint8Array([8]))
  throw Error('Invalid plan')
 })
 assert.equal(fail.restart,false)
 assert.equal(files.size,0)
 for(const sr of [48000,24000]){
  const result=await run({action:'master',sr},()=>{
   files.set('/tmp/output.wav',new Uint8Array([sr/1000]))
   return JSON.stringify({sr})
  })
  assert.equal(result.result.sr,sr)
  assert.deepEqual([...result.result.bytes],[sr/1000])
  assert.equal(files.size,0)
 }
 assert.equal(boots,1)
 for(const failure of [new WebAssembly.RuntimeError('unreachable'),'Traceback\nMemoryError: cannot allocate']){
  const result=await run({action:'inspect'},()=>{throw failure})
  assert.ok(result.restart&&result.error)
 }
 assert.equal(boots,2)
 console.log('PASS missing packs, failed render cleanup, consecutive exports and fatal worker restart')
}
;(async()=>{edits();await offline();await engine()})().catch(e=>{console.error(e);process.exitCode=1})
