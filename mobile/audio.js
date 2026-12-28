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
  const ctx=new OfflineAudioContext(2,1,rate)
  const ids=[...new Set(events.map(x=>x.c.file_id))]
  for(const [idx,id] of ids.entries()){
    progress('Opening audio '+(idx+1)+' of '+ids.length,idx/ids.length)
    const file=resolveMedia(files,p.files[id]?.path,folder)
    if(!file||file.size>150e6)throw Error('Add the matching project audio or a smaller desktop preview.')
    const data=await ctx.decodeAudioData(await file.arrayBuffer())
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
export async function mono(file){
  if(file.size>80e6)throw Error('Choose an audio clip under 80 MB.')
  const rate=22050,ctx=new OfflineAudioContext(1,1,rate),data=await ctx.decodeAudioData(await file.arrayBuffer())
  const y=new Float32Array(Math.min(data.length,rate*120))
  for(let ch=0;ch<data.numberOfChannels;ch++){
    const a=data.getChannelData(ch)
    for(let i=0;i<y.length;i++)y[i]+=a[i]/data.numberOfChannels
  }
  return {audio:y.buffer,rate}
}
