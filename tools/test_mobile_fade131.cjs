// Synthetic project previews via the offline PCM reader. Run with Node 22+.
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const source=fs.readFileSync(path.resolve(__dirname,'../mobile/audio.js'),'utf8')
const {preview,wav}=new Function(source.replace(/^export /gm,'')+'\nreturn {preview,wav}')()

function session(sr,signal){
 const files=[['base',()=>.1],['take',signal]].map(([name,f])=>
  new File([wav([Float32Array.from({length:1024},(_,i)=>f(i))],sr)],name+'.wav'))
 const base={file_id:'base',start:0,length:620}
 return async clips=>{
  const p={sr,files:{base:{path:'base.wav'},take:{path:'take.wav'}},tracks:[{clips:[base,...clips]}]}
  const before=JSON.stringify(p)
  const result=await preview(p,files,'',()=>{})
  assert.equal(JSON.stringify(p),before,'Opening a preview should preserve the project')
  return new Int16Array(await result.arrayBuffer(),44)
 }
}

async function split(sr,start){
 const mix=session(sr,i=>.35*Math.sin(i/4)+.2*Math.cos(i/17))
 // Cut inside overlapping fades, keeping a non-zero source trim.
 const full={file_id:'take',start,src_in:42,length:401,fade_in:270,fade_out:290}
 const left={...full,length:203,fade_in:203,fade_out:92,fade_in_curve:[0,270],fade_out_curve:[198,290]}
 const right={...full,start:start+203,src_in:245,length:198,fade_in:67,fade_out:198,
  fade_in_curve:[203,270],fade_out_curve:[0,290]}
 const expected=await mix([full])
 assert.deepEqual(await mix([left,right]),expected,'Split at '+sr+' Hz, start '+start)
 // Keep only a middle fragment, inside both fades.
 const part={...full,start:start+131,src_in:173,length:108,fade_in:108,fade_out:108,
  fade_in_curve:[131,270],fade_out_curve:[162,290]}
 const trim=await mix([part]),base=await mix([])
 const first=Math.round(part.start*(24000/sr)),end=Math.round((part.start+part.length)*(24000/sr))
 for(let i=0;i<trim.length;i++){
  const inClip=i>=2*first&&i<2*end
  assert.equal(trim[i],(inClip?expected:base)[i],'Trim at '+sr+' Hz, sample '+i)
 }
}

;(async()=>{
 for(const sr of [22050,24000,44100,48000,96000]){
  for(const start of [13,-31])await split(sr,start)
 }
 const mix=session(24000,()=>.6)
 const clip={file_id:'take',start:9,length:5,fade_in:5,fade_out:5,fade_in_curve:[3,11],fade_out_curve:[7,15]}
 const pcm=await mix([clip])
 for(let i=0;i<5;i++){
  const weight=Math.sqrt((3+i)/10*(7+4-i)/14)
  const expected=32100*(.6*weight+.1*(1-weight))*32100/32768
  assert.ok(Math.abs(pcm[(9+i)*2]-expected)<1)
 }
 const plain={...clip,fade_in_curve:undefined,fade_out_curve:undefined}
 assert.deepEqual(await mix([{...plain,fade_in_curve:[-1,10],fade_out_curve:[4,6]}]),await mix([plain]))
 // A desktop user changed the fade length after cutting. Ignore stale curves.
 const edited={...plain,fade_in:3,fade_out:2}
 assert.deepEqual(await mix([{...clip,fade_in:3,fade_out:2}]),await mix([edited]))
 console.log('PASS split and trimmed clips, crossfades, overlap and source offsets at five sample rates')
})().catch(e=>{console.error(e);process.exitCode=1})
