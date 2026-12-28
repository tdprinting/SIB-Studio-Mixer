export const $=s=>document.querySelector(s)
export const all=s=>[...document.querySelectorAll(s)]
export const el=(tag,text,cls='')=>Object.assign(document.createElement(tag),{textContent:text||'',className:cls})
export const btn=(s,fn,cls='')=>Object.assign(el('button',s,cls),{onclick:fn,type:'button'})
export function select(id,values,initial){
 const element=el('select')
 element.id=id
 for(const [key,value] of Object.entries(values))element.add(new Option(value,key))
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
 window.scrollTo(0,0)
}
const paths={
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
let last=0
function art(t){
 if(!$('#make').hidden&&!document.hidden&&(t-last>60||!t)){
  last=t
  const {ctx,w,h}=canvas($('#art')),p=t*.00055+$('#preset').selectedIndex
  const gradient=ctx.createLinearGradient(0,0,w,0)
  gradient.addColorStop(0,'#fb5238');gradient.addColorStop(.5,'#ff996f');gradient.addColorStop(.72,'#ff6f8b');gradient.addColorStop(1,'#83acff')
  ctx.strokeStyle=gradient
  for(let ring=0;ring<28;ring++){
   ctx.beginPath()
   ctx.lineWidth=ring===14?1.75:.85
   ctx.globalAlpha=.15+.6*Math.pow(Math.sin(Math.PI*ring/28),5)
   for(let x=0;x<=w+2;x+=2){
    const u=x/w,r=ring/27-.5
    const a=(.14+Math.pow(Math.sin(6*u+p*.5),4))*(.9-.36*Math.cos(u*7+p))
    ctx.lineTo(x,h*.425+Math.sin(u*12+p*.5)*6+(r*12+Math.sin(u*18+p+r*4)*21+Math.sin(u*41-p+r)*8)*a)
   }
   ctx.stroke()
  }
 }
 if(!reduced.matches)requestAnimationFrame(art)
}
export function repaint(){if(reduced.matches)art(0)}
art(0)
let waveId=0,peaks=[]
export function showWave(blob){
 // PCM WAV data is read directly. Other formats use the transport progress line.
 const id=++waveId;peaks=[]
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
   const frames=Math.floor((buffer.byteLength-start-8)/bits)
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
 for(let i=0;i<bars;i++){
  const height=Math.max(3,(peaks[Math.floor(i*160/bars)]||.06)*(h-7))
  ctx.fillStyle=i/bars<=f?'#ff795d':'#a68e94'
  ctx.fillRect(i*w/bars,(h-height)/2,2.6,height)
 }
}
addEventListener('resize',()=>{update();repaint()})
