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
const $=id=>controls[id]??={value:'',checked:false,options:[],parentElement:{},onchange(){}}
const C={defaults:{seed:'',bpm:''},presets:[
 {idea:'Piano',vocalIdea:'Piano and a vocal duet'},{idea:'Fiddle'}],
 vocalSounds:['live:voxair','sf:0:85','sf:0:121','synth:choir']}
for(const key of ['#lead','#harmony','#reply'])$(key).options=['live:grand',...C.vocalSounds].map(value=>({value}))
const env={$,C,all:()=>[],metadata(){},clearTheme(){},resetGuide(){},val:id=>$('#'+id).value}
const api=new Function(...Object.keys(env),'let initialPreset=true;\n'+
 grab('let inherited=','function clearTheme(')+grab('function values()','const submit=guard(')+
 grab('function resetSinger()','function clearTransport(')+
 '\nreturn {preset,values,resetSinger,resetLayers}')(...Object.values(env))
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
console.log('PASS instrumental startup, voice-only choices, opt-in duet, vocal styles and independent ambience')
