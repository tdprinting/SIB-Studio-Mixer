// Read a project entirely on the device. Never interpret a path as a URL.
const normalize=s=>String(s).replaceAll('\\','/').replace(/^\.\//,'').toLowerCase()
const basename=s=>normalize(s).split('/').at(-1)
export function filename(s){return String(s || 'SIB beat').replace(/[\\/:*?"<>|\x00-\x1f]/g,' ').trim().slice(0,90)||'SIB beat'}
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
export async function unpack(files) {
  const zip=files.find(f=>/\.zip$/i.test(f.name))
  if(!zip)return files
  if(zip.size>270e6)throw Error('Choose a project ZIP under 270 MB or the desktop preview.')
  let total=0,count=0
  const result=fflate.unzipSync(new Uint8Array(await zip.arrayBuffer()),{filter:entry=>{
    if(!/\.(wav|flac|mp3|m4a|ogg|aiff?|aac|sibproj|sibbeat\.json)$/i.test(entry.name)||entry.name.startsWith('__MACOSX'))return false
    total+=entry.originalSize
    if(++count>350||total>300e6||entry.originalSize>150e6)throw Error('This ZIP is too large. Export a desktop preview instead.')
    return true
  }})
  return Object.entries(result).map(([path,bytes])=>Object.assign(new File([bytes],basename(path)),{projectPath:path}))
}
export function resolveMedia(files,name,folder='') {
  const path=normalize(name)
  const exact=files.filter(f=>normalize(f.projectPath||f.name)===normalize(folder)+path)
  if(exact.length===1)return exact[0]
  const matches=files.filter(f=>basename(f.name)===basename(path))
  return matches.length===1?matches[0]:null
}
export const projectDir=file=>normalize(file.projectPath||'').replace(/[^/]*$/,'')
export function sources(p){
  const solo=p.tracks.some(t=>t.solo)
  return p.tracks.filter(t=>solo?t.solo:!t.mute).flatMap(t=>t.clips.filter(c=>!c.muted&&c.length>0).map(c=>({t,c})))
}
export async function preview(p,files,folder,progress){
  const sr=Number(p.sr), events=sources(p)
  if(!events.length)throw Error('There are no audible clips in this project.')
  const rate=24000, scale=rate/sr, len=Math.ceil(events.reduce((n,{c})=>Math.max(n,c.start+c.length),0)*scale)
  if(!Number.isSafeInteger(len)||len<1||len>rate*600||events.length>5000||sr<4000||sr>384000)throw Error('Use a printed desktop preview for a large session.')
  const left=new Float32Array(len),right=new Float32Array(len)
  const decode=decoder(2,rate)
  const ids=[...new Set(events.map(x=>x.c.file_id))]
  for(const [idx,id] of ids.entries()){
    progress('Opening audio '+(idx+1)+' of '+ids.length,idx/ids.length)
    const file=resolveMedia(files,p.files[id]?.path,folder)
    if(!file||file.size>150e6)throw Error('Add the matching project audio or a smaller desktop preview.')
    const data=await decode(file)
    const a=data.getChannelData(0), b=data.getChannelData(data.numberOfChannels>1?1:0)
    for(const {c,t} of events.filter(row=>row.c.file_id===id)){
      const start=Math.round(c.start*scale),offset=Math.round((c.src_in||0)*scale)
      const n=Math.min(len-start,Math.round(c.length*scale),a.length-offset)
      if(start<0||offset<0||n<=0)continue
      const angle=(1+Math.max(-1,Math.min(1,t.pan||0)))*Math.PI/4
      const gain=db(t.volume_db)*db(c.gain_db)*db(p.master_volume_db)*Math.SQRT2
      const l=gain*Math.cos(angle),r=gain*Math.sin(angle)
      const fi=c.fade_in*scale,fo=c.fade_out*scale, curve=(t.automation||[]).slice().sort((a,b)=>a[0]-b[0])
      let node=0
      for(let i=0;i<n;i++){
        let x=Math.min(1,fi>0?i/fi:1,fo>0?(n-1-i)/fo:1)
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
  if(file.size>80e6)throw Error('Choose an audio clip under 80 MB.')
  const data=await decoder(1,rate)(file,seconds)
  const y=new Float32Array(Math.min(data.length,rate*seconds))
  for(let ch=0;ch<data.numberOfChannels;ch++){
    const a=data.getChannelData(ch)
    for(let i=0;i<y.length;i++)y[i]+=a[i]/data.numberOfChannels
  }
  return {audio:y.buffer,rate}
}
