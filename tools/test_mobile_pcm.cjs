// Exercise the project/clip WAV reader in a JS runtime without Web Audio.
// Run from the checkout with node tools/test_mobile_pcm.cjs.
const assert=require('node:assert/strict')
const fs=require('node:fs')
const path=require('node:path')
const source=fs.readFileSync(path.join(__dirname,'../mobile/audio.js'),'utf8')
const moduleURL='data:text/javascript;base64,'+Buffer.from(source).toString('base64')

function tone(rate,hz,bits=24,kind=1){
 const width=bits/8,n=rate,bytes=Buffer.alloc(54+n*width*2)
 bytes.write('RIFF')
 bytes.writeUInt32LE(bytes.length-8,4)
 bytes.write('WAVEJUNK',8)
 bytes.writeUInt32LE(1,16)
 bytes.write('fmt ',22)
 bytes.writeUInt32LE(16,26)
 bytes.writeUInt16LE(kind,30)
 bytes.writeUInt16LE(2,32)
 bytes.writeUInt32LE(rate,34)
 bytes.writeUInt32LE(rate*width*2,38)
 bytes.writeUInt16LE(width*2,42)
 bytes.writeUInt16LE(bits,44)
 bytes.write('data',46)
 bytes.writeUInt32LE(bytes.length-54,50)
 for(let i=0,k=54;i<n;i++){
  for(const gain of [.3,.7]){
   const s=gain*Math.sin(2*Math.PI*i*hz/rate)
   if(kind===3)bytes.writeFloatLE(s,k)
   else if(width===1)bytes[k]=Math.round(s*128)+128
   else bytes.writeIntLE(Math.round(s*2**(bits-1)),k,width)
   k+=width
  }
 }
 return bytes
}

;(async()=>{
 const {mono,preview,wav}=await import(moduleURL)
 assert.equal(typeof globalThis.OfflineAudioContext,'undefined')
 for(const [bits,kind] of [[8,1],[16,1],[24,1],[32,1],[32,3]]){
  const {audio,rate}=await mono(new Blob([tone(44100,330,bits,kind)]),22050)
  const line=new Float32Array(audio)
  assert.equal(line.length,22050)
  let error=0
  for(let i=50;i<line.length-50;i++)error=Math.max(error,Math.abs(line[i]-.5*Math.sin(2*Math.PI*i*330/rate)))
  assert.ok(error<(bits===8?.01:.001),bits+' bit, error '+error)
 }
 const high=new Float32Array((await mono(new Blob([tone(44100,17000)]))).audio)
 assert.ok(high.slice(30,-30).every(v=>Math.abs(v)<.002),'aliased high frequency')
 const same=await mono(wav([new Float32Array(22050).fill(.25)],22050),22050,.5)
 assert.equal(same.audio.byteLength,11025*4)
 assert.ok(Math.abs(new Float32Array(same.audio)[11024]-.245)<.001)
 const clips=[{start:12000,length:24000,src_in:0,file_id:'a'}]
 const project={sr:48000,tracks:[{clips}],files:{a:{path:'Audio/tone.wav'}}}
 const file=Object.assign(new Blob([tone(48000,500)]),{name:'tone.wav',projectPath:'Audio/tone.wav'})
 const out=await preview(project,[file],'',()=>{})
 const pcm=new DataView(await out.arrayBuffer())
 assert.equal(pcm.getUint32(24,true),24000)
 assert.equal(pcm.byteLength,44+4*18000)
 assert.equal(pcm.getInt16(44+4*5880,true),0)
 assert.ok(Math.abs(pcm.getInt16(44+4*6108,true)-9630)<22)
 assert.ok(Math.abs(pcm.getInt16(46+4*6108,true)-22470)<22)
 const corrupt=tone(22050,220)
 await assert.rejects(mono(new Blob([corrupt.subarray(0,-3)])),/PCM WAV/)
 corrupt.writeUInt32LE(0,34)
 await assert.rejects(mono(new Blob([corrupt])),/PCM WAV/)
 const broken=tone(22050,220,32,3)
 broken.writeFloatLE(NaN,58)
 await assert.rejects(mono(new Blob([broken])),/PCM WAV/)
 console.log('PASS 8/16/24/32-bit PCM, float, odd metadata, anti-aliasing, stereo project timing and invalid inputs')
})().catch(e=>{console.error(e);process.exitCode=1})
