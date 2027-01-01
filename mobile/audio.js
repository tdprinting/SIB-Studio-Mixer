// Read a project entirely on the device. Never interpret a path as a URL.
const normalize=s=>String(s).replaceAll('\\','/').replace(/^\.\//,'').toLowerCase()
const basename=s=>normalize(s).split('/').at(-1)
export function filename(s){
  // Leave room for export suffixes on 255-byte filesystems. Keep an emoji
  // together at the 90-unit input limit and avoid Windows device filenames.
  const clean=String(s||'').trim().slice(0,90).replace(/[\\/:*?"<>|\x00-\x1f\ud800-\udfff]/gu,' ').trim()
  const chars=[...clean],encoder=new TextEncoder()
  while(encoder.encode(chars.join('')).length>220)chars.pop()
  const name=chars.join('').replace(/[. ]+$/,'')||'SIB beat'
  return /^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(name)?'_'+name:name
}
const db=n=>Math.pow(10,Math.max(-100,Math.min(18,Number(n||0)))/20)
export function wav(samples,rate) {
  const n=samples[0].length, ch=samples.length
  const bytes=new ArrayBuffer(44+n*ch*2), d=new DataView(bytes)
  const tag=(p,s)=>[...s].forEach((c,i)=>d.setUint8(p+i,c.charCodeAt(0)))
  tag(0,'RIFF');d.setUint32(4,bytes.byteLength-8,true);tag(8,'WAVEfmt ');d.setUint32(16,16,true)
  d.setUint16(20,1,true);d.setUint16(22,ch,true);d.setUint32(24,rate,true);d.setUint32(28,rate*ch*2,true)
  d.setUint16(32,ch*2,true);d.setUint16(34,16,true);tag(36,'data');d.setUint32(40,n*ch*2,true)
  let peak=1
  for(const row of samples)for(let i=0;i<n;i++) peak=Math.max(peak,Math.abs(row[i]))
  for(let i=0,k=44;i<n;i++)for(let j=0;j<ch;j++,k+=2)d.setInt16(k,Math.round(samples[j][i]*32100/peak),true)
  return new Blob([bytes],{type:'audio/wav'})
}

// A saved SIB session may be opened offline before the engine is installed.
// Read its PCM directly if Web Audio is missing or refuses the WAV container.
function pcmWave(buffer,rate,limit){
  const view=new DataView(buffer),size=buffer.byteLength
  const invalid=()=>{throw Error('This browser could not read the audio. Choose a mono or stereo PCM WAV.')}
  if(size<44||view.getUint32(0)!==0x52494646||view.getUint32(8)!==0x57415645)invalid()
  let fmt=0,start=0,bytes=0
  for(let i=12;i+8<=size;){
    const tag=view.getUint32(i),n=view.getUint32(i+4,true),p=i+8
    if(p+n>size)invalid()
    if(tag===0x666d7420&&n>=16){
      fmt=p
      if(view.getUint16(p,true)===65534&&n<40)invalid()
    }
    if(tag===0x64617461){start=p;bytes=n;break}
    i=p+n+n%2
  }
  if(!fmt||!start||!bytes)invalid()
  const channels=view.getUint16(fmt+2,true),source=view.getUint32(fmt+4,true)
  const width=view.getUint16(fmt+14,true)/8,stride=channels*width
  let kind=view.getUint16(fmt,true)
  if(kind===65534)kind=view.getUint16(fmt+24,true)
  if((kind!==1&&!(kind===3&&width===4))||![1,2,3,4].includes(width)
     ||![1,2].includes(channels)||view.getUint16(fmt+12,true)!==stride||bytes%stride
     ||source<4000||source>384000)invalid()
  const total=bytes/stride
  if(!limit&&total>source*600)throw Error('Use a desktop preview for audio longer than ten minutes.')
  const frames=limit?Math.min(total,source*limit):total
  const length=Math.round(frames*rate/source)
  const sample=kind===3?p=>view.getFloat32(p,true):
    width===1?p=>(view.getUint8(p)-128)/128:
    width===2?p=>view.getInt16(p,true)/32768:
    width===3?p=>(view.getUint16(p,true)+65536*view.getInt8(p+2))/8388608:
    p=>view.getInt32(p,true)/2147483648
  const table=source===rate?null:resampleTable(rate/source)
  const tracks=[]
  for(let c=0;c<channels;c++){
    const out=new Float32Array(length)
    // A rolling window bounds memory even for high-rate masters.
    const ring=new Float32Array(64)
    let loaded=0
    for(let i=0;i<length;i++){
      if(!table)out[i]=sample(start+i*stride+c*width)
      else{
        const pos=i*source/rate,center=Math.floor(pos)
        const weights=table[Math.round((pos-center)*128)]
        const end=Math.min(frames,center+17)
        for(;loaded<end;loaded++)ring[loaded&63]=sample(start+loaded*stride+c*width)
        let sum=0
        for(let j=Math.max(0,center-15);j<end;j++)sum+=ring[j&63]*weights[j-center+15]
        out[i]=sum
      }
      if(!Number.isFinite(out[i]))invalid()
    }
    tracks.push(out)
  }
  return {length,numberOfChannels:channels,getChannelData:i=>tracks[i]}
}

function resampleTable(ratio){
  // Windowed sinc keeps cymbals above the analysis Nyquist frequency
  // from folding back into the melody. Each phase has unity DC gain.
  const cutoff=.92*Math.min(1,ratio)
  return Array.from({length:129},(_,step)=>{
    const row=new Float32Array(32)
    let sum=0
    for(let i=0;i<32;i++){
      const x=i-15-step/128
      const sinc=x?Math.sin(Math.PI*cutoff*x)/(Math.PI*x):cutoff
      row[i]=sinc*(.5+.5*Math.cos(Math.PI*x/16))
      sum+=row[i]
    }
    return row.map(x=>x/sum)
  })
}

function decoder(channels,rate){
  const Offline=globalThis.OfflineAudioContext||globalThis.webkitOfflineAudioContext
  let context
  try{if(Offline)context=new Offline(channels,1,rate)}catch{}
  return async(file,limit)=>{
    if(context){
      try{return await context.decodeAudioData(await file.arrayBuffer())}catch{}
    }
    return pcmWave(await file.arrayBuffer(),rate,limit)
  }
}
// Windows previews use DEFLATE. Phone stems are stored with trailing data
// descriptors, so get their sizes from the directory, never from WAV data.
// Let fflate handle small archives, ZIP64 and unusual directory layouts.
async function zipDirectory(zip){
  if(zip.size<8*1024*1024)return null
  const tail=new DataView(await zip.slice(-65557).arrayBuffer())
  let i=tail.byteLength-22
  while(i>=0&&(tail.getUint32(i,true)!==0x06054b50||i+22+tail.getUint16(i+20,true)!==tail.byteLength))i--
  if(i<0||tail.getUint32(i+4,true))return null
  const count=tail.getUint16(i+10,true),size=tail.getUint32(i+12,true),start=tail.getUint32(i+16,true)
  if(count===65535||count!==tail.getUint16(i+8,true)||size>2e6||start+size!==zip.size-tail.byteLength+i)return null
  const dir=new DataView(await zip.slice(start,start+size).arrayBuffer()),entries=[]
  let p=0
  for(let n=0;n<count;n++){
    if(p+46>size||dir.getUint32(p,true)!==0x02014b50)return null
    const flags=dir.getUint16(p+8,true),compression=dir.getUint16(p+10,true)
    const packed=dir.getUint32(p+20,true),originalSize=dir.getUint32(p+24,true),offset=dir.getUint32(p+42,true)
    const length=dir.getUint16(p+28,true),next=p+46+length+dir.getUint16(p+30,true)+dir.getUint16(p+32,true)
    if(next>size||dir.getUint16(p+34,true)||[packed,originalSize,offset].includes(0xffffffff))return null
    const name=fflate.strFromU8(new Uint8Array(dir.buffer,p+46,length),!(flags&0x800))
    entries.push({name,flags,compression,packed,originalSize,offset})
    p=next
  }
  return {entries,start}
}

async function zipParts(zip,{flags,compression,packed,originalSize,offset},limit){
  const invalid=()=>{throw Error('Could not read the ZIP. Choose a complete, unencrypted archive.')}
  if(offset+30>limit||flags&1||![0,8].includes(compression))invalid()
  const header=new DataView(await zip.slice(offset,offset+30).arrayBuffer())
  if(header.getUint32(0,true)!==0x04034b50||header.getUint16(6,true)&1||header.getUint16(8,true)!==compression)invalid()
  const start=offset+30+header.getUint16(26,true)+header.getUint16(28,true),end=start+packed
  if(end>limit)invalid()
  if(!compression){
    if(packed!==originalSize)invalid()
    return [zip.slice(start,end)]
  }
  if(!packed)invalid()
  let decoded=0
  const parts=[]
  const stream=new fflate.Inflate(chunk=>{
    decoded+=chunk.length
    if(decoded>originalSize)invalid()
    if(chunk.length)parts.push(new Blob([chunk]))
  })
  // Read in batches, then feed smaller chunks to the inflater so that
  // highly compressed audio doesn't expand into a song-sized JS array.
  for(let pos=start;pos<end;){
    const next=Math.min(pos+524288,end)
    const bytes=new Uint8Array(await zip.slice(pos,next).arrayBuffer())
    for(let j=0;j<bytes.length;j+=32768)stream.push(bytes.subarray(j,j+32768),next===end&&j+32768>=bytes.length)
    pos=next
  }
  if(decoded!==originalSize)invalid()
  return parts
}

export async function unpack(files) {
  const archives=files.filter(f=>/\.zip$/i.test(f.name))
  if(!archives.length)return files
  if(archives.reduce((size,f)=>size+f.size,0)>270e6)throw Error('Choose fewer ZIPs or a desktop preview under 270 MB.')
  const items=files.filter(f=>!archives.includes(f))
  let total=items.reduce((size,f)=>size+f.size,0),count=items.length
  const types={wav:'audio/wav',flac:'audio/flac',mp3:'audio/mpeg',m4a:'audio/mp4',ogg:'audio/ogg',
    aif:'audio/aiff',aiff:'audio/aiff',aac:'audio/aac',json:'application/json'}
  for(const [index,zip] of archives.entries()){
    function filter(entry){
      if(!/\.(wav|flac|mp3|m4a|ogg|aiff?|aac|sibproj|sibbeat\.json)$/i.test(entry.name)||
         /(^|[\\/])(__MACOSX[\\/]|\._)/i.test(entry.name))return false
      total+=entry.originalSize
      if(++count>350||total>300e6||entry.originalSize>150e6)throw Error('These files are too large. Open one song or use a desktop preview.')
      return true
    }
    // Keep Song.sibproj, its plan and its Audio folder together even when
    // Files supplies more than one ZIP with identical internal filenames.
    const prefix=archives.length>1?(index+1)+' · '+zip.name+'/':''
    function add(path,parts){
      const name=path.split(/[\\/]/).at(-1),type=types[name.toLowerCase().split('.').at(-1)]||''
      items.push(Object.assign(new File(parts,name,{type}),{archiveIndex:index,projectPath:prefix+path.replace(/^\.[\\/]/,'')}))
    }
    const directory=await zipDirectory(zip)
    if(directory){
      // Check every selected entry before reading a track. As in fflate,
      // the last entry for an identical path supplies the file's contents.
      const selected=new Map()
      for(const entry of directory.entries)if(filter(entry))selected.set(entry.name,entry)
      for(const [path,entry] of selected)add(path,await zipParts(zip,entry,directory.start))
    }else{
      const result=fflate.unzipSync(new Uint8Array(await zip.arrayBuffer()),{filter})
      for(const [path,bytes] of Object.entries(result))add(path,[bytes])
    }
  }
  return items
}
export function resolveMedia(files,name,folder='') {
  if(!name)return null
  const path=normalize(name),dir=normalize(folder)
  const exact=files.filter(f=>normalize(f.projectPath||f.name)===dir+path)
  if(exact.length)return exact.length===1?exact[0]:null
  // iOS Files picks have no directory information. A ZIP does, so don't borrow
  // another project's print or recording just because its filename matches.
  const matches=files.filter(f=>basename(f.name)===basename(path)&&
    (!f.projectPath||projectDir(f)===dir||projectDir(f)===dir+'audio/'))
  return matches.length===1?matches[0]:null
}
export const projectDir=file=>normalize(file.projectPath||'').replace(/[^/]*$/,'')
export function sources(p){
  const mix=p.tracks.filter(t=>t.kind!=='reference'),solo=mix.some(t=>t.solo)
  return mix.filter(t=>solo?t.solo:!t.mute).flatMap(t=>t.clips.filter(c=>!c.muted&&c.length>0).map(c=>({t,c})))
}
// Splitting or trimming a clip can retain just a slice of the desktop fade.
// Round timeline positions, including the original fade boundaries, so
// adjacent slices stay on the same curve when downsampled to the phone.
function fade(c,scale,out){
  const edge=out?c.start+c.length:c.start,sign=out?-1:1
  const length=(out?c.fade_out:c.fade_in)||0
  const visible=Math.max(0,Math.min(c.length,length))
  const curve=out?c.fade_out_curve:c.fade_in_curve
  const valid=Array.isArray(curve)&&curve.length===2&&curve.every(Number.isSafeInteger)
    &&curve[0]>=0&&length>0&&length<curve[1]&&length===Math.min(c.length,curve[1]-curve[0])
  const [offset,full]=valid?curve:[0,visible]
  const pos=n=>sign*Math.round((edge+sign*n)*scale)
  const origin=pos(-offset)
  return {length:pos(visible)-pos(0),offset:pos(0)-origin,span:Math.max(1,pos(full-offset)-origin-1)}
}
// Match desktop dsp.apply_fade("log"). Both fades apply where they overlap.
function weight(clip,frame){
  const a=frame-clip.start,b=clip.end-1-frame
  const x=a<clip.fi.length?(clip.fi.offset+a)/clip.fi.span:1
  const y=b<clip.fo.length?(clip.fo.offset+b)/clip.fo.span:1
  return Math.sqrt(x*y)
}
export async function preview(p,files,folder,progress){
  const sr=Number(p.sr), events=sources(p)
  if(!events.length)throw Error('There are no audible clips in this project.')
  const rate=24000, scale=rate/sr, len=Math.ceil(events.reduce((n,{c})=>Math.max(n,c.start+c.length),0)*scale)
  if(!Number.isSafeInteger(len)||len<1||len>rate*600||events.length>5000||sr<4000||sr>384000)throw Error('Use a printed desktop preview for a large session.')
  const left=new Float32Array(len),right=new Float32Array(len)
  const decode=decoder(2,rate)
  const tracks=new Map()
  for(const event of events){
    const {c,t}=event
    if(!tracks.has(t))tracks.set(t,[])
    const track=tracks.get(t)
    // Round boundaries together so that adjacent clips share a frame boundary.
    const start=Math.round(c.start*scale),end=Math.round((c.start+c.length)*scale)
    Object.assign(event,{start,end,fi:fade(c,scale,false),fo:fade(c,scale,true),layer:track.length})
    track.push(event)
  }
  const ids=[...new Set(events.map(x=>x.c.file_id))]
  for(const [idx,id] of ids.entries()){
    progress('Opening audio '+(idx+1)+' of '+ids.length,idx/ids.length)
    const file=resolveMedia(files,p.files[id]?.path,folder)
    if(!file||file.size>150e6)throw Error('Add the matching project audio or a smaller desktop preview.')
    const data=await decode(file)
    const a=data.getChannelData(0), b=data.getChannelData(data.numberOfChannels>1?1:0)
    for(const event of events.filter(row=>row.c.file_id===id)){
      const {c,t,start,end,layer}=event
      // Both halves of a split share the source's timeline origin.
      const offset=start-Math.round((c.start-(c.src_in||0))*scale)
      const n=Math.min(len-start,end-start,a.length-offset)
      if(offset<0||n<=0)continue
      // Later takes cover earlier takes on the same track, even across files.
      // Apply the remaining weight here to keep just one decoded file in memory.
      const above=tracks.get(t).slice(layer+1).filter(v=>v.start<end&&v.end>start)
      if(above.some(v=>v.start+v.fi.length<=start&&v.end-v.fo.length>=end))continue
      above.sort((a,b)=>a.start-b.start)
      const angle=(1+Math.max(-1,Math.min(1,t.pan||0)))*Math.PI/4
      const gain=db(t.volume_db)*db(c.gain_db)*db(p.master_volume_db)*Math.SQRT2
      const l=gain*Math.cos(angle),r=gain*Math.sin(angle)
      const curve=(t.automation||[]).slice().sort((a,b)=>a[0]-b[0]||a[1]-b[1])
      let node=0,first=0
      for(let i=Math.max(0,-start);i<n;i++){
        const frame=start+i
        let x=event.fi.length||event.fo.length?weight(event,frame):1
        while(first<above.length&&above[first].end<=frame)first++
        for(let j=first;j<above.length&&above[j].start<=frame;j++){
          if(frame<above[j].end)x*=1-weight(above[j],frame)
          if(!x)break
        }
        if(!x)continue
        if(curve.length){
          const t=(start+i)/scale
          while(node+1<curve.length&&curve[node+1][0]<=t)node++
          const u=curve[node],v=curve[node+1]||u
          x*=db(u[1]+(v[1]-u[1])*Math.max(0,(t-u[0])/Math.max(1,v[0]-u[0])))
        }
        left[start+i]+=a[offset+i]*l*x
        right[start+i]+=b[offset+i]*r*x
      }
    }
  }
  return wav([left,right],rate)
}
export async function mono(file,rate=22050,seconds=120){
  const fullSong=seconds===480,limit=fullSong?128:80
  if(file.size>limit*1e6)throw Error('Choose an audio file under '+limit+' MB.')
  // One extra second distinguishes an exact eight-minute take from
  // a clipped WAV, including the offline PCM decoder.
  const data=await decoder(1,rate)(file,fullSong?seconds+1:seconds)
  const y=new Float32Array(Math.min(data.length,rate*seconds))
  for(let ch=0;ch<data.numberOfChannels;ch++){
    const a=data.getChannelData(ch)
    for(let i=0;i<y.length;i++)y[i]+=a[i]/data.numberOfChannels
  }
  return {audio:y.buffer,rate,...(fullSong?{truncated:data.length>y.length}:{})}
}
