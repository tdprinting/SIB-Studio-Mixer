// Exercise the bundled fflate with synthetic Files. Large members reuse the
// same small Blob so that these tests never need a whole stem pack in RAM.
const assert=require('node:assert/strict')
const fs=require('node:fs'),path=require('node:path')
const fflate=require('../build/phone/site/runtime/fflate.js')
const code=fs.readFileSync(path.resolve(__dirname,'../mobile/audio.js'),'utf8').replace(/^export /gm,'')
const {unpack,resolveMedia,projectDir}=new Function('fflate',code+'\nreturn {unpack,resolveMedia,projectDir}')(fflate)
const text=fflate.strToU8
class Probe extends File{
 reads=[]
 arrayBuffer(){throw Error('Read the entire ZIP')}
 slice(...args){
  const part=super.slice(...args)
  const read=part.arrayBuffer.bind(part)
  part.arrayBuffer=()=>{this.reads.push(part.size);return read()}
  return part
 }
}

// Non-seekable output, like the phone ZIP writer. Keep ZIP signatures
// inside a stored track to detect accidental searches for data descriptors.
const block=new Uint8Array(65536),copies=128
block.set([80,75,7,8,80,75,3,4,80,75,1,2])
const repeat=new Blob([block])
function phoneZip(name,entries){
 const parts=[]
 const writer=new fflate.Zip((error,data)=>{
  if(error)throw error
  parts.push(data===block?repeat:data)
 })
 const stem=new fflate.ZipPassThrough('Album 🎹/Audio/Piano.wav')
 writer.add(stem)
 for(let i=0;i<copies;i++)stem.push(block,i===copies-1)
 for(const [title,data,Member=fflate.ZipPassThrough] of entries){
  const file=new Member(title)
  writer.add(file)
  file.push(data,true)
 }
 writer.end()
 return new Probe(parts,name)
}

// A compact seekable desktop ZIP with a sparse preamble. Relocate the
// directory offsets so the real large-file path is used without allocating
// 8 MB of unrelated audio. Keep the local sizes and DEFLATE data unchanged.
function desktopZip(entries,edit){
 const data=fflate.zipSync(entries,{level:2})
 const view=new DataView(data.buffer,data.byteOffset,data.byteLength)
 const eocd=data.length-22,base=block.length*copies
 let pos=view.getUint32(eocd+16,true)
 view.setUint32(eocd+16,pos+base,true)
 for(let i=0;i<view.getUint16(eocd+10,true);i++){
  view.setUint32(pos+42,view.getUint32(pos+42,true)+base,true)
  edit?.(view,pos,i)
  pos+=46+view.getUint16(pos+28,true)+view.getUint16(pos+30,true)+view.getUint16(pos+32,true)
 }
 return new Probe([...Array(copies).fill(repeat),data],'Desktop.zip')
}

async function restore(){
 const small=new File([fflate.zipSync({'Quick.mp3':text('mp3'),'Quick.sibbeat.json':text('{}')})],'Quick.zip')
 const quick=await unpack([small])
 assert.deepEqual(quick.map(f=>[f.name,f.type]),[['Quick.mp3','audio/mpeg'],['Quick.sibbeat.json','application/json']])
 const song='Album 🎹/Été.sibproj',beat='Album 🎹/Été.sibbeat.json'
 const document=text(JSON.stringify({lyrics:{text:'Nuit 🌛'},files:{piano:{path:'Audio/Piano.wav'}}}))
 const stems=phoneZip('Stems.zip',[[song,document],[beat,text('{"take":1}'),fflate.ZipDeflate],
  ['Album 🎹/._Ghost.wav',block],['__MACOSX/Take.wav',block],
  ['Album 🎹/Revised.mp3',text('old')],['Album 🎹/Revised.mp3',text('new')]])
 const wav=new Uint8Array(550000)
 let v=77
 for(let i=0;i<wav.length;i++){v=(v*48271)%2147483647;wav[i]=v&255}
 const desktop=desktopZip({[song]:document,[beat]:text('{"take":2}'),
  'Album 🎹/SIB preview.wav':[wav,{extra:{1194:new Uint8Array([7,9])},comment:'Print 🎤'}],
  'Album 🎹/Audio/Piano.wav':text('different')})
 const files=await unpack([stems,desktop])
 assert.equal(files.length,8)
 const docs=files.filter(f=>f.name.endsWith('.sibproj'))
 assert.deepEqual(docs.map(f=>f.projectPath),['1 · Stems.zip/'+song,'2 · Desktop.zip/'+song])
 assert.deepEqual(docs.map(f=>f.archiveIndex),[0,1])
 const [first,second]=docs.map(projectDir)
 const opened=JSON.parse(await docs[0].text())
 assert.equal(opened.lyrics.text,'Nuit 🌛')
 const stem=resolveMedia(files,opened.files.piano.path,first)
 assert.equal(stem.type,'audio/wav')
 assert.equal(stem.size,copies*block.length)
 assert.deepEqual(new Uint8Array(await stem.slice(-block.length).arrayBuffer()),block)
 assert.equal(await resolveMedia(files,'Audio/Piano.wav',second).text(),'different')
 assert.equal(await resolveMedia(files,'Revised.mp3',first).text(),'new')
 assert.equal(resolveMedia(files,'SIB preview.wav',first),null)
 assert.deepEqual(new Uint8Array(await resolveMedia(files,'SIB preview.wav',second).arrayBuffer()),wav)
 for(const [index,folder] of [first,second].entries()){
  const plan=resolveMedia(files,'Été.sibbeat.json',folder)
  assert.equal(JSON.parse(await plan.text()).take,index+1)
 }
 const total=stems.reads.reduce((a,b)=>a+b,0)
 assert.ok(total<70000)
 assert.ok(Math.max(...desktop.reads)<=524288)
 console.log('PASS small ZIP, nested projects, duplicate paths, non-ASCII, data descriptors and DEFLATE')
 console.log('Stored ZIP bytes',stems.size,'read into JS',total,'largest desktop read',Math.max(...desktop.reads))
}

async function fallback(){
 // Keep a tiny valid ZIP64 body while taking the large-file branch.
 const zip=fflate.zipSync({'Hit.mp3':text('sound')})
 const pos=zip.length-22,footer=new DataView(zip.buffer,zip.byteOffset+pos,22)
 const extra=new DataView(new ArrayBuffer(76))
 extra.setUint32(0,0x06064b50,true)
 extra.setUint32(4,44,true)
 extra.setUint16(12,45,true)
 extra.setUint16(14,45,true)
 extra.setUint32(24,1,true)
 extra.setUint32(32,1,true)
 extra.setUint32(40,footer.getUint32(12,true),true)
 extra.setUint32(48,footer.getUint32(16,true),true)
 extra.setUint32(56,0x07064b50,true)
 extra.setUint32(64,pos,true)
 extra.setUint32(72,1,true)
 footer.setUint16(8,65535,true)
 footer.setUint16(10,65535,true)
 footer.setUint32(16,0xffffffff,true)
 const body=new Blob([zip.subarray(0,pos),extra,footer])
 let sliced=false,full=false
 const [file]=await unpack([{name:'Desktop.zip',size:8*1024*1024,
  slice(...args){sliced=true;return body.slice(...args)},
  arrayBuffer(){full=true;return body.arrayBuffer()}}])
 assert.ok(sliced&&full)
 assert.equal(await file.text(),'sound')
 console.log('PASS ZIP64 uses the existing fflate reader')
}

async function limits(){
 const zip=(size,method=8)=>desktopZip({'Mix.wav':[text('tone'),{level:method?2:0}]},
  (view,p)=>view.setUint32(p+24,size,true))
 for(const size of [3,5]){
  await assert.rejects(unpack([zip(size)]),/Could not read the ZIP/)
  await assert.rejects(unpack([zip(size,0)]),/Could not read the ZIP/)
 }
 await assert.rejects(unpack([zip(150000001)]),/too large/)
 await assert.rejects(unpack([zip(140000000),{name:'Take.wav',size:160000001}]),/too large/)
 await assert.rejects(unpack([{name:'Large.zip',size:270000001}]),/under 270 MB/)
 const many=desktopZip(Object.fromEntries(Array.from({length:351},(_,i)=>[i+'.wav',text('x')])))
 await assert.rejects(unpack([many]),/too large/)
 assert.equal(many.reads.length,2,'Reject on metadata before extracting any files')
 console.log('PASS short and long decoded sizes, per-file, aggregate, selection and entry limits')
}

;(async()=>{await restore();await fallback();await limits()})().catch(e=>{console.error(e);process.exitCode=1})
