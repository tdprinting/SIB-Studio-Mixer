// Dedicated worker keeps the mixer, file access and progress off the UI thread.
const base = new URL('./runtime/', self.location.href).href
let py
self.report = (message, progress) => postMessage({message, progress})
self.loadPack = name => {
  if (!/^[a-zA-Z0-9_-]+$/.test(name)) throw Error('Invalid instrument group')
  const xhr = new XMLHttpRequest()
  xhr.open('GET','packs/'+name+'.zip',false)
  xhr.responseType = 'arraybuffer'
  xhr.send()
  if (xhr.status !== 200) throw Error('This instrument is not downloaded. Connect to the internet and try again.')
  return new Uint8Array(xhr.response)
}
async function boot() {
  report('Starting the studio',.01)
  importScripts(base+'pyodide.js')
  const runtime=await loadPyodide({indexURL:base})
  report('Loading the audio engine',.025)
  await runtime.loadPackage(['numpy','scipy','soundfile'])
  const zip=await fetch('engine.zip')
  if (!zip.ok) throw Error('Connect to download the beat engine.')
  runtime.unpackArchive(await zip.arrayBuffer(),'zip')
  runtime.runPython('import studio')
  return runtime
}
self.onmessage=async({data})=>{
  try {
    py ??= await boot()
    if(data.audio) {
      py.FS.writeFile('/tmp/phrase',new Uint8Array(data.audio))
      delete data.audio
    }
    py.globals.set('payload',JSON.stringify(data))
    const result=JSON.parse(py.runPython('studio.run(payload)'))
    const path=data.action==='midi'?'/tmp/song.mid':data.action==='stems'?'/tmp/stems.zip':'/tmp/output.wav'
    if(data.action!=='inspect') {
      result.bytes=py.FS.readFile(path)
      py.FS.unlink(path)
    }
    py.globals.delete('payload')
    postMessage({result},result.bytes?[result.bytes.buffer]:[])
  } catch(e) {
    console.error(String(e))
    postMessage({error:String(e).trim().split('\n').slice(-1)[0]})
  }
}
