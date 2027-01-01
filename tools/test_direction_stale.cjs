// Exercise the real mobile callbacks with a deferred worker and local controls.
// Run from the project root, passing a staged app.js as an optional argument.
const fs=require('node:fs')
const assert=require('node:assert/strict')
const vm=require('node:vm')
const code=fs.readFileSync(process.argv[2]||'mobile/app.js','utf8')
function section(start,end){
 const i=code.indexOf(start),j=code.indexOf(end,i)
 assert.ok(i>=0&&j>i,start)
 return code.slice(i,j)
}
const methods=section('const audition=guard','const control=')+
              section('function directionDesk(','function showDirector(')
const flush=()=>new Promise(resolve=>setImmediate(resolve))
function setup(saved=false){
 const nodes=[],renders=[],checks=[]
 function el(tag,text){
  const node={tag,textContent:text||'',value:'',children:[],blur(){},scrollIntoView(){},setAttribute(){},
   append(...a){this.children.push(...a)},replaceChildren(...a){this.children=a}}
  nodes.push(node)
  return node
 }
 const host=el('div'),get=id=>nodes.find(n=>n.id===id),button=text=>nodes.find(n=>n.textContent===text)
 const main={paused:true,pause(){this.paused=true}},sample={...main,dataset:{},starts:0}
 const plan=saved?{directions:{moves:[{}]}}:{}
 let complete
 const ctx={
  session:{index:0,part:'Hook',info:{plan,passages:['Hook','Verse'],passageBars:{Hook:0,Verse:4}}},
  busy:false,C:{},hasEditor:()=>true,el,label:(text,item)=>item,$:()=>host,
  btn:(text,onclick)=>Object.assign(el('button',text),{onclick}),
  select:(id,values,value)=>Object.assign(el('select'),{id,value}),
  guard:f=>f,player:main,samplePlayer:sample,auditionUrl:null,
  URL:{createObjectURL:()=>'',revokeObjectURL(){}},Blob:class {},
  playAudio:async audio=>{audio.starts++;audio.paused=false},
  request:async data=>{
   if(data.action==='inspect'){
    checks.push(data)
    return {proposal:{label:'Lower bass',detail:'First hook',first:0,part:'Hook'}}
   }
   ctx.busy=true
   try{return await new Promise(resolve=>{complete=()=>resolve({bytes:[]})})}
   finally{ctx.busy=false}
  },
  rerender:(...args)=>renders.push(args)
 }
 vm.runInNewContext(methods+'\ndirectionDesk(session.info.plan,{})',ctx)
 const input=get('directionEdit')
 function type(text){input.value=text;input.oninput()}
 async function checked(){
  type('lower bass in first hook')
  await get('reviewDirection').onclick()
  assert.equal(get('acceptDirection').hidden,false)
 }
 async function finish(){complete();await flush()}
 return {ctx,button,get,type,input,checked,finish,sample,main,renders,checks}
}
const tests={
 async 'editing the request invalidates an in-flight A/B'(){
  const f=setup();await f.checked()
  f.get('hearDirection').onclick();f.type('raise bass');await f.finish()
  assert.equal(f.sample.starts,0)
 },
 async 'changing the phrase invalidates an in-flight Listen'(){
  const f=setup();f.get('hearPhrase').onclick()
  const select=f.get('mixPassage');select.value='Verse';select.onchange()
  await f.finish();assert.equal(f.sample.starts,0)
 },
 async 'an older preview cannot interrupt a restarted track or a different take'(){
  for(const mode of ['transport','take']){
   const f=setup();await f.checked()
   f.get('hearDirection').onclick()
   if(mode==='transport')f.main.paused=false
   else f.ctx.session={...f.ctx.session}
   await f.finish();assert.equal(f.sample.starts,0)
  }
 },
 async 'current preview plays and typing stops it'(){
  const f=setup();await f.checked();f.get('hearDirection').onclick();await f.finish()
  assert.equal(f.sample.starts,1);assert.equal(f.sample.paused,false)
  f.type('less busy drums');assert.equal(f.sample.paused,true)
 },
 async 'unannounced input replacement cannot apply the old request'(){
  const f=setup();await f.checked()
  f.input.value='raise bass';f.get('acceptDirection').onclick()
  assert.equal(f.renders.length,0)
 },
 async 'dismiss retains the text and rejects the proposal'(){
  const f=setup();await f.checked()
  f.button('Dismiss').onclick();assert.equal(f.get('acceptDirection').hidden,true)
  f.get('acceptDirection').onclick();assert.equal(f.renders.length,0)
  assert.equal(f.input.value,'lower bass in first hook')
 },
 async 'save and rename still allow a reviewed direction'(){
  const f=setup();await f.checked()
  f.ctx.session.info.plan={...f.ctx.session.info.plan,title:'New title'}
  f.get('acceptDirection').onclick()
  assert.equal(f.renders.length,1);assert.equal(f.renders[0][0].directionEdit,f.input.value)
 },
 async 'a cached plan with directions and no advice still offers a reviewed undo'(){
  const f=setup(true);await f.button('Undo last direction').onclick()
  assert.equal(f.checks[0].checkDirection,'undo last direction')
  assert.equal(f.renders.length,0)
 }
}
;(async()=>{
 let passed=0
 for(const [name,run] of Object.entries(tests)){
  try{await run();passed++}
  catch(e){process.exitCode=1;console.error('FAILED',name,e.message)}
 }
 console.log(passed+'/'+Object.keys(tests).length,'mobile callback tests passed')
})()
