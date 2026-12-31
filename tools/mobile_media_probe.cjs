// Check the actual PCM if a WebKit build has no platform media backend.
const assert=require('node:assert/strict')
function captureWav(){
 // Capture the exact File sent to the native player, without a blob: network request.
 window.audioFiles=new Map()
 const create=URL.createObjectURL.bind(URL),revoke=URL.revokeObjectURL.bind(URL)
 URL.createObjectURL=blob=>{
  const src=create(blob)
  if(blob.type==='audio/wav')audioFiles.set(src,blob)
  return src
 }
 URL.revokeObjectURL=src=>{audioFiles.delete(src);revoke(src)}
}
const unavailable='This browser could not play the mix. You can still save it or share the WAV.'
// Some Windows builds of Playwright WebKit have no media backend. Probe an
// independent PCM file first, and only accept that specific failure there.
async function checkPlayback(p,wk){
 const probe=await p.evaluate(async()=>{
  const {wav}=await import('./audio.js')
  const a=new Audio(),url=URL.createObjectURL(wav([new Float32Array(16000)],16000))
  try{
   return await new Promise(resolve=>{
    a.onloadedmetadata=()=>resolve({duration:a.duration})
    a.onerror=()=>resolve({error:a.error.code,context:typeof AudioContext})
    a.src=url
    a.load()
    setTimeout(()=>resolve({timeout:true}),5000)
   })
  }finally{URL.revokeObjectURL(url)}
 })
 if(wk&&probe.error===4&&probe.context==='undefined'){
  console.warn('Windows WebKit lacks PCM playback and Web Audio. Checking actual WAV files and the playback error UI; skipping transport timing.')
  return false
 }else assert.equal(probe.duration,1,JSON.stringify(probe))
 return true
}
async function wavInfo(p){
 const file=await p.locator('#player').evaluate(async a=>{
  const b=await audioFiles.get(a.src).arrayBuffer(),d=new DataView(b)
  const tag=i=>String.fromCharCode(...new Uint8Array(b,i,4))
  let pos=12
  while(pos+8<b.byteLength&&tag(pos)!=='data'){
   const size=d.getUint32(pos+4,true)
   pos+=8+size+(size%2)
  }
  const bytes=d.getUint32(pos+4,true)
  let peak=0
  for(let i=pos+8;i<pos+8+bytes;i+=80)peak=Math.max(peak,Math.abs(d.getInt16(i,true)))
  return {signature:tag(0)+tag(8)+tag(pos),rate:d.getUint32(24,true),bits:d.getUint16(34,true),
    channels:d.getUint16(22,true),seconds:bytes/d.getUint32(28,true),peak}
 })
 assert.equal(file.signature,'RIFFWAVEdata')
 assert.equal(file.rate,24000)
 assert.equal(file.bits,16)
 assert.ok(file.peak>100&&file.seconds>3,JSON.stringify(file))
 return file
}
module.exports={captureWav,checkPlayback,wavInfo,unavailable}
