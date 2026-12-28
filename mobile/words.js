let py
async function start(){
 const indexURL=new URL('runtime/',self.location.href).href
 importScripts(indexURL+'pyodide.js')
 const [runtime,zip]=await Promise.all([loadPyodide({indexURL}),fetch('writing.zip')])
 if(!zip.ok)throw Error('Missing word bank')
 runtime.unpackArchive(await zip.arrayBuffer(),'zip')
 runtime.runPython('import notebook')
 return runtime
}
self.onmessage=async({data})=>{
 try{
  py??=await start()
  py.globals.set('query',JSON.stringify(data))
  const result=JSON.parse(py.runPython('notebook.analyze(query)'))
  postMessage({id:data.id,result})
 }catch(e){console.error(String(e));postMessage({id:data.id,failed:true})}
}
