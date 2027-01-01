// Dedicated worker keeps the mixer, file access and progress off the UI thread.
const base = new URL('./runtime/', self.location.href).href
let py
let archive
self.archiveChunk = chunk => {
  // Copy the live Pyodide memory view exactly once, then give it back.
  const view=chunk.getBuffer('u8')
  try{archive.push(new Blob([view.data]))}finally{view.release()}
}
self.report = (message, progress) => postMessage({message, progress})
self.loadPack = name => {
  if (!/^[a-zA-Z0-9_-]+$/.test(name)) throw Error('Invalid instrument group')
  const xhr = new XMLHttpRequest()
  xhr.open('GET','packs/'+name+'.zip',false)
  xhr.responseType = 'arraybuffer'
  const unavailable='This instrument is not downloaded. Connect to the internet and try again.'
  // A synchronous offline miss can throw before a status is available.
  try{xhr.send()}catch{throw Error(unavailable)}
  if (xhr.status !== 200 || !xhr.response?.byteLength) throw Error(unavailable)
  return new Uint8Array(xhr.response)
}
async function boot() {
  report('Starting the studio',.01)
  importScripts(base+'pyodide.js')
  const runtime=await loadPyodide({indexURL:base})
  report('Loading the audio engine',.025)
  // Download the score and sample index while WebKit prepares the DSP
  // libraries. No instruments are requested until a take needs them.
  const [zip]=await Promise.all([
    fetch('engine.zip').then(r=>{
      if(!r.ok)throw Error('Connect to download the beat engine.')
      return r.arrayBuffer()
    }),
    runtime.loadPackage(['numpy','scipy','soundfile'])
  ])
  report('Opening the instrument library',.04)
  runtime.unpackArchive(zip,'zip')
  runtime.runPython('import studio')
  return runtime
}
self.onmessage=async({data})=>{
  try {
    if(data.action==='stems')archive=[]
    py ??= await boot()
    if(data.audio) {
      if(data.source==='reference' && data.audio.byteLength>4*480*48000)
        throw Error('Choose up to eight minutes of music.')
      py.FS.writeFile('/tmp/phrase',new Uint8Array(data.audio))
      delete data.audio
    }
    if(data.drumAudio) {
      py.FS.writeFile('/tmp/rhythm',new Uint8Array(data.drumAudio))
      delete data.drumAudio
    }
    py.globals.set('payload',JSON.stringify(data))
    const result=JSON.parse(py.runPython('studio.run(payload)'))
    const transfer=[]
    function read(name){
      const bytes=py.FS.readFile('/tmp/'+name)
      py.FS.unlink('/tmp/'+name)
      transfer.push(bytes.buffer)
      return bytes
    }
    if(result.matched){
      result.clips={}
      for(const mode of result.matched)result.clips[mode]=result.takes.map((_,i)=>read(`${mode}-${i}.wav`))
    }else if(data.action==='stems'){
      if(!archive.length)throw Error('No stems were written.')
      result.bytes=new Blob(archive,{type:'application/zip'})
    }else if(!['inspect','chart','rate','study','lesson'].includes(data.action)){
      result.bytes=read(data.action==='midi'?'song.mid':'output.wav')
    }
    postMessage({result},transfer)
  } catch(e) {
    console.error(String(e))
    let error=String(e).trim().split('\n').slice(-1)[0]||'The audio engine stopped. Please retry.'
    // A trapped WASM runtime cannot reliably run the next job, including
    // file cleanup. Reclaim its heap before retrying a smaller render.
    if(py&&e instanceof WebAssembly.RuntimeError)py=null
    if(/^(?:\w+\.)*MemoryError\b/.test(error)){
      py=null
      error='The phone ran out of memory. Try a lower sample rate or a shorter arrangement.'
    }
    postMessage({error,restart:!py})
  } finally {
    archive=null
    if(py){
      py.globals.delete('payload')
      // A failed or cancelled export must never be used for the next request.
      for(const name of py.FS.readdir('/tmp')){
        if(/^(phrase|rhythm|output\.wav|song\.mid|stems\.zip|(?:stereo|mono|speaker)-\d+\.wav)$/.test(name))py.FS.unlink('/tmp/'+name)
      }
    }
  }
}
