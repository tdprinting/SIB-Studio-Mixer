export const $=s=>document.querySelector(s)
export const all=s=>[...document.querySelectorAll(s)]
export const el=(tag,text,cls='')=>Object.assign(document.createElement(tag),{textContent:text||'',className:cls})
export const btn=(s,fn,cls='')=>Object.assign(el('button',s,cls),{onclick:fn,type:'button'})
export function select(id,values,initial,groups){
 const element=el('select')
 element.id=id
 const grouped=new Set(Object.values(groups||{}).flat())
 for(const [key,value] of Object.entries(values))if(!grouped.has(key))element.add(new Option(value,key))
 for(const [name,keys] of Object.entries(groups||{})){
  const group=el('optgroup')
  group.label=name
  for(const k of keys)if(values[k])group.append(new Option(values[k],k))
  if(group.children.length)element.append(group)
 }
 if(initial!==undefined)element.value=initial
 return element
}
export function label(caption,control,cls=''){
 const item=el('label',caption,cls)
 item.append(control);return item
}
export function tabs(name){
 all('section.tab').forEach(e=>e.hidden=e.id!==name)
 all('nav button').forEach(e=>e.dataset.tab===name?e.setAttribute('aria-current','page'):e.removeAttribute('aria-current'))
 const active=all('nav button').findIndex(b=>b.dataset.tab===name)
 $('nav').style.setProperty('--tab',Math.max(0,active))
 window.scrollTo(0,0)
}
const paths={
 left:'M15 5l-7 7 7 7',right:'M9 5l7 7-7 7',
 pen:'M4 16 16 4q4-3 5 3L9 19l-6 2Z M14 6l5 5',
 heart:'M12 21 3.7 12.6C-1 7 5 0 10.2 4.6L12 6.4l1.8-1.8C19 0 25 7 20.3 12.6Z',
 wave:'M2 10v4m4-9v14m4-16v18m4-14v10m4-13v16m4-11v6',
 cloud:'M7 19h11a5 5 0 0 0 0-10A7 7 0 0 0 4 11a4.2 4.2 0 0 0 3 8Z',
 folder:'M2 7V5a1 1 0 0 1 1-1h6l3 3h9a1 1 0 0 1 1 1v11H2ZM2 10h20',
 shuffle:'M3 6h3c6 0 6 12 12 12h3m-3-3 3 3-3 3M3 18h3q2 0 4-3m4-6q2-3 4-3h3m-3-3 3 3-3 3',
 down:'m6 9 6 6 6-6',close:'M5 5l14 14M19 5 5 19',
 mic:'M9 5a3 3 0 0 1 6 0v6a3 3 0 0 1-6 0ZM5 10v1a7 7 0 0 0 14 0v-1m-7 8v4m-4 0h8',
 keys:'M2 5h20v14H2ZM7 5v8m5-8v8m5-8v8M9.5 13v6m5-6v6',
 sliders:'M5 3v9m0 4v5m7-18v3m0 4v11m7-18v9m0 4v5M3 12h4v4H3ZM10 6h4v4h-4Zm7 6h4v4h-4Z',
 spark:'M11 3c0 6 3 9 9 9-6 0-9 3-9 9 0-6-3-9-9-9 6 0 9-3 9-9ZM19 2v5m-2.5-2.5h5',
 play:'M7 4v16l13-8Z',pause:'M8 5v14m8-14v14',
 restart:'M5 5v14m14-14v14L8 12Z',loop:'M4 11V9q0-3 3-3h13l-3-3m3 3-3 3m3 4v2q0 3-3 3H4l3-3m-3 3 3 3',
 save:'M4 3h13l3 3v15H4ZM8 3v6h8V3m0 18v-7H8v7',share:'M12 16V2M7 7l5-5 5 5M5 10H3v11h18V10h-2',
 stack:'m12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5M2 16l10 5 10-5',
 vinyl:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0M6 11q.5-4 5-5m2 12q4-.5 5-5',
 dots:'M5 12a1.3 1.3 0 1 1-2.6 0 1.3 1.3 0 1 1 2.6 0m8.3 0a1.3 1.3 0 1 1-2.6 0 1.3 1.3 0 1 1 2.6 0m8.3 0a1.3 1.3 0 1 1-2.6 0 1.3 1.3 0 1 1 2.6 0',
 download:'M12 3v13m-5-5 5 5 5-5M3 16v5h18v-5'
}
export function icon(node,name){
 node.querySelector('svg')?.remove()
 const svg=document.createElementNS('http://www.w3.org/2000/svg','svg')
 svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true')
 const path=document.createElementNS(svg.namespaceURI,'path')
 path.setAttribute('d',paths[name])
 if(name==='play')path.setAttribute('fill','currentColor')
 if(name==='pause')path.setAttribute('stroke-width','4')
 svg.append(path);node.prepend(svg)
}
all('[data-icon]').forEach(n=>icon(n,n.dataset.icon))
let timer
export function toast(text){
 clearTimeout(timer);$('#toast').textContent=text;$('#toast').hidden=false
 timer=setTimeout(()=>$('#toast').hidden=true,4200)
}
export function error(e){
 $('#alert').hidden=false
 $('#alert').textContent=e.message||String(e)
 window.scrollTo(0,0)
}
export function sheet(title,...items){
 $('#sheetTitle').textContent=title
 $('#options').replaceChildren(...items)
 if(!$('#sheet').open)$('#sheet').showModal()
}
export const close=()=>$('#sheet').close()
// A closed chooser must not retain every File in a large desktop project.
// A button can open the next sheet before this close event arrives.
$('#sheet').onclose=()=>{if(!$('#sheet').open)$('#options').replaceChildren()}
$('#dismiss').onclick=close
export const pretty=s=>s.charAt(0).toUpperCase()+s.slice(1).replaceAll('_',' ')
export const clock=t=>Math.floor((t||0)/60)+':'+String(Math.floor((t||0)%60)).padStart(2,'0')
function canvas(c){
 const ratio=Math.min(2,devicePixelRatio||1),w=c.clientWidth,h=c.clientHeight
 if(c.width!==Math.round(w*ratio)||c.height!==Math.round(h*ratio)){
  c.width=w*ratio;c.height=h*ratio
 }
 const ctx=c.getContext('2d')
 ctx.setTransform(ratio,0,0,ratio,0,0)
 ctx.clearRect(0,0,w,h)
 return {ctx,w,h}
}
const reduced=matchMedia('(prefers-reduced-motion: reduce)')
let cover=-1
export function repaint(){
 const i=$('#preset').selectedIndex
 if(i===cover||i<0)return
 cover=i
 $('#presetName').classList.toggle('long',$('#presetName').textContent.length>10)
 if(!reduced.matches){
  $('#presetName').animate([{opacity:0,transform:'translateY(6px)'},{opacity:1,transform:'none'}],{duration:250})
 }
}
// Sample the existing PCM for a small rolling display without opening a second audio graph.
const player=$('#player'),levels=all('.meter i')
let waveId=0,peaks=[],envelope=null,meterTimer
function refreshMeter(){
 clearInterval(meterTimer)
 const moving=!reduced.matches&&!document.hidden&&!$('#session').hidden&&!player.paused&&envelope
 const draw=()=>{
  const frame=Math.floor(player.currentTime*24)
  levels.forEach((node,i)=>{
   node.style.transform=moving?'scaleY('+(.12+1.09*(envelope[frame-4+i]||0))+')':''
  })
 }
 draw()
 if(moving)meterTimer=setInterval(draw,1000/24)
}
for(const event of ['play','pause','ended'])player.addEventListener(event,refreshMeter)
document.addEventListener('visibilitychange',refreshMeter)
function quiet(){
 document.body.classList.toggle('quiet',document.hidden||!$('#status').hidden||!!$('#capture .recording'))
}
document.addEventListener('visibilitychange',quiet)
new MutationObserver(quiet).observe($('#capture'),{subtree:true,attributes:true,attributeFilter:['class']})
new MutationObserver(quiet).observe($('#status'),{attributes:true,attributeFilter:['hidden']})
quiet()
reduced.addEventListener('change',refreshMeter)
new MutationObserver(refreshMeter).observe($('#session'),{attributes:true,attributeFilter:['hidden']})
export function showWave(blob){
 // PCM WAV data is read directly. Other formats use the transport progress line.
 const id=++waveId;peaks=[];envelope=null;refreshMeter()
 if(blob?.type.includes('wav')){
  blob.arrayBuffer().then(buffer=>{
   if(id!==waveId)return
   const view=new DataView(buffer)
   if(view.byteLength<44||view.getUint32(0)!==0x52494646)return
   let start=12
   while(start+8<buffer.byteLength&&view.getUint32(start)!==0x64617461){
     const n=view.getUint32(start+4,true);start+=8+n+n%2
   }
   if(start+8>=buffer.byteLength)return
   const bits=view.getUint16(34,true)/8
   if(![2,3].includes(bits))return
   const frames=Math.floor(Math.min(buffer.byteLength-start-8,view.getUint32(start+4,true))/bits)
   const stride=view.getUint32(24,true)*view.getUint16(22,true)/24
   if(stride>=100&&frames/stride<86400){
    envelope=new Float32Array(Math.ceil(frames/stride))
    for(let i=0;i<envelope.length;i++){
     let sum=0
     for(let k=0;k<48;k++){
      const j=Math.floor((i+k/48)*stride)
      if(j>=frames)break
      const v=view.getInt16(start+8+j*bits+bits-2,true)/32768
      sum+=v*v
     }
     envelope[i]=Math.min(1,Math.sqrt(sum/48)*3.1)
    }
    refreshMeter()
   }
   const size=Math.max(1,Math.floor(frames/160))
   peaks=Array.from({length:160},(_,i)=>{
    let peak=0
    for(let j=i*size;j<Math.min(frames,(i+1)*size);j+=Math.max(1,Math.floor(size/250)))peak=Math.max(peak,Math.abs(view.getInt16(start+8+j*bits+bits-2,true)))
    return Math.sqrt(peak/32768)
   })
   update()
  })
 }
 update()
}
export function update(){
 const a=$('#player'),f=a.duration?a.currentTime/a.duration:0
 $('#elapsed').textContent=clock(a.currentTime);$('#duration').textContent=clock(a.duration)
 $('#seek').value=f*1000
 $('#nowTime').textContent=clock(a.currentTime)+' / '+clock(a.duration)
 $('#mini').style.setProperty('--progress',f*100+'%')
 const markers=all('#locations [data-start]')
 const current=markers.filter(b=>Number(b.dataset.start)<=a.currentTime+.02).at(-1)
 for(const b of markers){
  if(b===current){
   if(!b.hasAttribute('aria-current')){
    b.setAttribute('aria-current','true')
    if(!$('#session').hidden)$('#locations').scrollLeft=b.offsetLeft-12
   }
  }else b.removeAttribute('aria-current')
 }
 if($('#session').hidden)return
 const {ctx,w,h}=canvas($('#wave')),bars=Math.max(1,Math.floor(w/4))
 const gradient=ctx.createLinearGradient(0,0,w,0)
 gradient.addColorStop(0,'#ff384a');gradient.addColorStop(.43,'#ff8396');gradient.addColorStop(.57,'#8dc4ff');gradient.addColorStop(1,'#3285ff')
 for(let i=0;i<bars;i++){
  const height=Math.max(3,(peaks[Math.floor(i*160/bars)]||.06)*(h-7))
  ctx.fillStyle=gradient
  ctx.globalAlpha=i/bars<=f?1:.5
  ctx.fillRect(i*w/bars,(h-height)/2,2.6,height)
 }
 ctx.globalAlpha=1
 ctx.fillStyle='#fff'
 ctx.fillRect(Math.min(w-2,f*w),2,2,h-4)
}
addEventListener('resize',()=>{update();repaint()})
