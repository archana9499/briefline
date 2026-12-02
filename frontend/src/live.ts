import {API, Segment} from "./types"

export type Recorder = {pause:()=>void; resume:()=>void; finish:()=>Promise<void>; close:()=>void}

export async function capture(id:string, token:string, onRows:(rows:Segment[])=>void, onError:(message:string)=>void, onWarning:(message:string)=>void):Promise<Recorder> {
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) throw Error("Use a browser with microphone support on HTTPS or localhost.")
  const mimeType = ["audio/webm;codecs=opus","audio/ogg;codecs=opus"].find(type=>MediaRecorder.isTypeSupported(type))
  if (!mimeType) throw Error("This browser cannot stream Opus microphone audio. Try Chrome or Firefox.")
  let media:MediaStream
  try {media = await navigator.mediaDevices.getUserMedia({audio:true})}
  catch {throw Error("Microphone access was unavailable. Check your browser permissions and reconnect.")}
  const recorder = new MediaRecorder(media,{mimeType})
  const url = new URL(API+"/api/meetings/"+id+"/audio",location.href)
  url.protocol = url.protocol==="https:" ? "wss:" : "ws:"
  const socket = new WebSocket(url)
  let closed = false
  let finishing = false
  let resolveFinish:()=>void = ()=>{}
  const stopTracks = ()=>media.getTracks().forEach(track=>track.stop())
  const close = ()=>{
    closed=true
    if (recorder.state!=="inactive") recorder.stop()
    stopTracks()
    socket.close()
  }
  return new Promise((resolve,reject)=>{
    let started=false
    const timer=window.setTimeout(()=>{close();reject(Error("Transcription connection timed out."))},12000)
    socket.onopen=()=>socket.send(JSON.stringify({token}))
    socket.onclose=()=>{
      window.clearTimeout(timer)
      const unexpected=!closed
      closed=true
      if (recorder.state!=="inactive") recorder.stop()
      stopTracks()
      resolveFinish()
      if (!started) reject(Error("Could not connect to live transcription."))
      else if (unexpected && !finishing) onError("Transcription disconnected. Reconnect to continue.")
    }
    recorder.ondataavailable=(event)=>{
      if (event.data.size && socket.readyState===WebSocket.OPEN) {
        if(socket.bufferedAmount>1_000_000){
          close()
          onError("The connection could not keep up with audio. Reconnect to continue.")
        } else socket.send(event.data)
      }
    }
    recorder.onstop=()=>{
      stopTracks()
      if (finishing && socket.readyState===WebSocket.OPEN) socket.send("finish")
    }
    socket.onmessage=(event)=>{
      const message=JSON.parse(event.data)
      if(message.type==="ready"){
        window.clearTimeout(timer)
        recorder.start(250)
        started=true
        resolve({
          pause:()=>{if(recorder.state==="recording") recorder.pause()},
          resume:()=>{if(recorder.state==="paused") recorder.resume()},
          finish:()=>new Promise<void>(done=>{
            finishing=true
            if(closed){done();return}
            const timeout=window.setTimeout(()=>{close();done()},12000)
            resolveFinish=()=>{window.clearTimeout(timeout);done()}
            recorder.stop()
          }),
          close
        })
      } else if(message.type==="transcript") onRows(message.segments)
      else if(message.type==="warning") onWarning(message.message)
      else if(message.type==="error"){
        if (!started) reject(Error(message.message))
        else onError(message.message)
        close()
      }
    }
  })
}
