// Exercise the actual phone input handlers with UTF-16 textarea selections.
// No browser, word-bank download or existing user drafts are needed.
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const source=fs.readFileSync(path.resolve(__dirname,'../mobile/write.js'),'utf8')
 .replace(/^import .*$/gm,'').replace(/^export /gm,'')
const items=new Map(),elements={}
const localStorage={getItem:k=>items.get(k)??null,setItem:(k,v)=>items.set(k,v)}
function $(key){
 return elements[key]??={hidden:true,value:'',selectedIndex:0,options:[{value:'previous'}],dataset:{},children:[],
  setAttribute(name,value){this[name]=String(value)},
  setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b},
  setRangeText(text,a,b){
   this.value=this.value.slice(0,a)+text+this.value.slice(b)
   this.setSelectionRange(a+text.length,a+text.length)
  },
  replaceChildren(){this.children=[]},focus(){}}
}
let menu
const mock={window:{},$,all:()=>[],filename:s=>s,localStorage,crypto:require('node:crypto').webcrypto,
 btn:(name,onclick)=>({name,onclick}),sheet:(_, ...items)=>menu=items,close(){}}
const api=new Function(...Object.keys(mock),source+
 '\nreturn {openWriting,windowsProject,draftSnapshot,attachWriting,canRecoverWriting,recoverWriting,cues,stamp,replace}')(...Object.values(mock))
const pad=$('#lyrics'),sheet=()=>api.windowsProject().lyrics
function open(text,timings,section_bars={},other={}){
 api.openWriting({name:'Write',sr:48000,bpm:120,time_sig:3,lyrics:{text,timings,section_bars},...other})
}
function edit(a,b,s,inputType='insertFromPaste'){
 pad.setSelectionRange(a,b);pad.onbeforeinput({inputType})
 pad.setRangeText(s,a,b);pad.oninput({inputType})
}
function history(text,inputType='historyUndo'){
 pad.onbeforeinput({inputType});pad.value=text;pad.oninput({inputType})
}

const prefix='[Hook]\nPocket💨\nAgain\n'
const original=prefix+'Again\n[Verse]\nCafé'
open(original,{1:0,2:12000,3:24000,5:48000},{0:1,4:9})
const initial=sheet()
edit(prefix.length,prefix.length,'Again\n')
assert.deepEqual(sheet().timings,{1:0,2:12000,4:24000,6:48000})
assert.deepEqual(sheet().section_bars,{0:1,5:9})
const duplicated=sheet()
history(original)
assert.deepEqual(sheet(),initial)
history(duplicated.text,'historyRedo')
assert.deepEqual(sheet(),duplicated)
edit(0,prefix.length,'','deleteByCut')
assert.deepEqual(sheet().timings,{1:24000,3:48000})
assert.deepEqual(sheet().section_bars,{2:9})
const cut=sheet()
history(duplicated.text)
assert.deepEqual(sheet(),duplicated)
history(cut.text,'historyRedo')
assert.deepEqual(sheet(),cut)
console.log('PASS repeated hooks, emoji positions, Cut and native Undo/Redo')

open('First\nSame line\nLast',{0:100,1:200,2:300})
edit(6,6,'Intro\nword ')
assert.deepEqual(sheet().timings,{0:100,2:200,3:300})
const pasted=sheet()
edit(6,11,'Río')
assert.deepEqual(sheet().timings,pasted.timings)
edit(0,5,'[Hook]')
assert.deepEqual(sheet().timings,{2:200,3:300})
history(pasted.text) // An editor can undo multiple keystrokes at once.
assert.deepEqual(sheet(),pasted)
edit(0,5,'First rewrite')
assert.deepEqual(sheet().timings,pasted.timings)
pad.setSelectionRange(0,0)
$('#structure').onclick();menu.find(x=>x.name==='Bridge').onclick()
assert.deepEqual(sheet().timings,{1:100,3:200,4:300})
$('#songTitle').value='New title';$('#songTitle').oninput()
$('#undoLine').onclick()
assert.equal(sheet().title,'New title')
assert.deepEqual(sheet().timings,pasted.timings)
open('Once\nMore\nAgain',{0:123,1:456,2:789})
api.replace('Once more',0,'Once\nMore'.length)
assert.deepEqual(sheet().timings,{0:123,1:789})
$('#undoLine').onclick()
assert.deepEqual(sheet().timings,{0:123,1:456,2:789})
open('[Hook]\n[Hook]\nAgain\nAgain',{2:50000,3:95000},{0:2,1:4})
edit(0,7,'','deleteContentBackward')
edit(7,13,'','deleteContentBackward')
assert.deepEqual(sheet().timings,{1:95000})
assert.deepEqual(sheet().section_bars,{0:4})
console.log('PASS surviving words after paste, line types, grouped Undo and Undo rewrite')

const header='['+'🎵'.repeat(20)+']'
open(header+'\u2028Verseñ\nÉté\nNight',{1:0,2:18000,3:null},{0:4},{beat_offset_s:-.5})
assert.deepEqual(api.cues().map(c=>c.text),['Verseñ','Été','Night'])
assert.deepEqual(sheet().timings,{1:0,2:18000})
assert.deepEqual(api.windowsProject(44100).lyrics.timings,{1:0,2:16538})
assert.equal(sheet().text,header+'\nVerseñ\nÉté\nNight')
edit(0,header.length,'A new lyric')
assert.deepEqual(sheet().section_bars,{})
open('Early\nOn time',{}, {},{beat_offset_s:-.5})
const [early,next]=api.cues()
assert.equal(early.t+early.duration,1)
assert.equal(next.t,1)
assert.equal(api.stamp(early.t),'[00:00.00]')
assert.equal(api.windowsProject().beat_offset_s,-.5)
console.log('PASS Unicode headings, real zero vs missing taps, negative offset and rate conversion')

open('[Verse]\nI remember',{1:38400},{0:9})
const saved=api.draftSnapshot()
const newer={...saved,sections:{0:11}}
localStorage.setItem('sib-draft-'+saved.id,JSON.stringify(newer))
api.attachWriting('Beat',120,saved.id,null,saved)
assert.equal(sheet().section_bars[0],11)
assert.ok(api.canRecoverWriting(saved.id,saved))
api.recoverWriting(saved)
assert.notEqual(api.draftSnapshot().id,saved.id)
assert.deepEqual(sheet().timings,{1:38400})
assert.equal(sheet().section_bars[0],9)
assert.equal(JSON.parse(localStorage.getItem('sib-draft-'+saved.id)).sections[0],11)
console.log('PASS separate recovery of a section-only revision, without changing the newer draft')
