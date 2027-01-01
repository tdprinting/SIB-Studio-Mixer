// No browser or audio engine required. Drive the actual creation controls.
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const read=f=>fs.readFileSync(path.resolve(__dirname,'../mobile',f),'utf8')
const app=read('app.js'),html=read('index.html')
const grab=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)))
const toggle=html.match(/<input id="beatVocals"[^>]+>/)[0]
assert.match(toggle,/aria-label="Add synthetic singing to this beat"/)
assert.doesNotMatch(toggle,/\bchecked\b/)
const controls={}
const $=id=>controls[id]??={value:'',checked:false,options:[],parentElement:{},onchange(){},pause(){},replaceChildren(){}}
const C={defaults:{seed:'',bpm:''},presets:[
 {idea:'Piano',vocalIdea:'Piano and a vocal duet'},{idea:'Fiddle'}],
 vocalSounds:['live:voxair','sf:0:85','sf:0:121','synth:choir']}
for(const key of ['#lead','#harmony','#reply'])$(key).options=['live:grand',...C.vocalSounds].map(value=>({value}))
const sent=[]
const env={$,C,clearStudy(){},all:()=>[],metadata(){},clearTheme(){$('#themeId').value=''},val:id=>$('#'+id).value,
 audioSource(){},Option:class{},guard:f=>f,leaveEditor:()=>true,attachWriting(){},takeTitle(){},playResult(){},
 async request(data){sent.push(data);return {takes:[{plan:{bpm:100}}]}}}
const api=new Function(...Object.keys(env),
 'let initialPreset=true,clip,drumClip,pads=[],phraseRevision=0,rec,micPending,busy=false,history=[];\n'+
 grab('function bandClock(', 'function metadata(')+
 grab('let inherited=','function clearTheme(')+grab('function values()',"$('#compose').onsubmit=")+
 grab('function resetSinger()','function clearTransport(')+grab('function resetGuide()','async function phraseData()')+
 '\nreturn {preset,values,countryControls,resetSinger,resetLayers,submit,attach,setPads(v){pads=v;captureFields()}}')(...Object.values(env))
const singing=on=>{$('#beatVocals').checked=on;$('#beatVocals').onchange()}
api.preset('');api.preset('0');api.resetLayers()
assert.equal(api.values().options.beat_vocals,false)
assert.equal(api.values().options.idea,'Piano')
assert.ok($('#voice').parentElement.hidden)
assert.ok($('#singerHint').hidden)
assert.ok($('#lead').options.slice(1).every(o=>o.disabled))
assert.ok(!$('#lead').options[0].disabled)
singing(true)
assert.equal($('#singerHint').hidden,false)
assert.equal(api.values().options.idea,'Piano and a vocal duet')
assert.ok($('#lead').options.every(o=>!o.disabled))
$('#harmony').value='sf:0:85'
$('#lead').value='live:grand'
$('#voice').value='hum'
assert.equal(api.values().edit.voice,'hum')
api.resetLayers(true)
$('#seed').value='829'
assert.equal(api.values().options.beat_vocals,true)
assert.equal(api.values().edit.voice,'hum')
assert.equal(api.values().options.sounds.chords,'sf:0:85')
$('#atmosphere').checked=true
singing(false)
assert.deepEqual(api.values().options.sounds,{melody:'live:grand'})
assert.equal(api.values().edit.voice,undefined)
assert.equal(api.values().options.environment,'rain')
$('#idea').value='A vocal duet with choir'
assert.equal(api.values().options.beat_vocals,false)
singing(true)
api.preset('1')
assert.equal(api.values().options.beat_vocals,false)
assert.equal(api.values().options.environment,'rain')
assert.equal($('#voice').value,'')
singing(true)
api.resetSinger()
assert.equal(api.values().options.beat_vocals,false)
assert.equal(api.values().options.environment,'rain')
singing(true)
api.resetLayers()
assert.equal(api.values().options.beat_vocals,false)
assert.equal(api.values().options.environment,'off')
api.preset('')
$('#style').value='country'
$('#direction').value='late'
for(const feel of ['brushes','highway','trap']){
 $('#country_feel').value=feel
 api.countryControls()
 const {options,edit}=api.values()
 assert.equal(options.country_feel,feel)
 assert.equal(options.beat_vocals,false)
 assert.equal(options.environment,'off')
 assert.equal(edit.voice,undefined)
 assert.equal(options.direction,undefined)
}
$('#style').value='rap'
api.countryControls()
assert.equal($('#country_feel').value,'auto')
assert.equal(api.values().options.country_feel,undefined)
assert.equal(api.values().options.direction,'late')
async function retries(){
 async function sameIdea(){
  singing(true)
  $('#voice').value='duet'
  $('#atmosphere').checked=true
  await api.submit()
  await api.submit()
  const [first,retry]=sent.slice(-2)
  assert.equal(first.options.environment,'rain')
  assert.equal(retry.options.environment,'off')
  assert.equal(retry.options.beat_vocals,true)
  assert.equal(retry.edit.voice,'duet')
  assert.ok(!Object.hasOwn(retry,'brief'))
 }
 for(const seed of ['0','500']){
  api.preset('')
  $('#seed').value=seed
  $('#takes').checked=seed==='0'
  await sameIdea()
  assert.equal(sent.at(-1).options.seed,+seed)
  assert.equal(sent.at(-1).takes,seed==='0')
  $('#seed').value=seed==='0'?'':'501'
  assert.equal(api.values().options.beat_vocals,false)
  assert.equal(api.values().edit.voice,undefined)
 }
 api.preset('')
 $('#style').value='trap'
 $('#mood').value='dark'
 singing(true)
 await api.submit()
 assert.equal(sent.at(-1).options.beat_vocals,true)
 await api.submit()
 assert.equal(sent.at(-1).options.beat_vocals,false)
 $('#seed').value='500'
 await sameIdea()
 $('#style').value='country'
 assert.equal(api.values().options.beat_vocals,false)
 $('#country_feel').value='highway'
 api.countryControls()
 await sameIdea()
 assert.equal(sent.at(-1).options.country_feel,'highway')
 $('#country_feel').value='brushes'
 assert.equal(api.values().options.beat_vocals,false)
 assert.equal(api.values().edit.voice,undefined)
 await sameIdea()
 $('#mood').value='bright'
 assert.equal(api.values().options.beat_vocals,false)
 await sameIdea()
 $('#idea').value='New song'
 assert.equal(api.values().options.beat_vocals,false)
 $('#idea').value=''
 singing(true)
 const pending=api.submit()
 $('#seed').value='501'
 await pending
 assert.equal($('#beatVocals').checked,false)

 api.preset('')
 $('#source').value='replay'
 api.attach({name:'melody.wav'})
 await sameIdea()
 api.attach({name:'melody.wav'}) // a replacement can have the same filename
 assert.equal($('#beatVocals').checked,false)
 await sameIdea()
 api.attach(null)
 assert.equal(api.values().options.beat_vocals,false)
 api.setPads([[0,'kick',108]])
 await sameIdea()
 api.setPads([])
 assert.equal(api.values().options.beat_vocals,false)
}
retries().then(()=>console.log('PASS instrumental startup, explicit singing, seed and recording retries, Country band changes, independent ambience'))
 .catch(error=>{console.error(error);process.exitCode=1})
