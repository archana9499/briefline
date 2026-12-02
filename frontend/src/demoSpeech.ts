export function playDemoLine(
  line: {text:string;speaker:number}|undefined,
  speed:number,
  muted:boolean,
  activity:(speaking:boolean)=>void,
  advance:()=>void,
  unavailable:()=>void,
) {
  const slot = (line ? 8000 : 450) / speed
  const synth = globalThis.speechSynthesis
  let elapsed = false
  let settled = false
  let stopped = false
  let utterance:SpeechSynthesisUtterance|undefined
  const timers:ReturnType<typeof setTimeout>[]=[]
  const complete = ()=>{
    if(!stopped && elapsed && settled){
      stopped=true
      timers.forEach(clearTimeout)
      advance()
    }
  }
  const settledSpeech = ()=>{
    settled=true
    activity(false)
    complete()
  }
  const voices = synth?.getVoices().filter(voice=>voice.localService && /^en(?:-|$)/i.test(voice.lang)) || []
  if(line && !muted && voices.length && globalThis.SpeechSynthesisUtterance){
    utterance = new SpeechSynthesisUtterance(line.text)
    utterance.voice = voices[(line.speaker-1)%voices.length]
    utterance.rate = speed
    utterance.onstart=()=>{if(!stopped)activity(true)}
    utterance.onend=()=>{if(!stopped)settledSpeech()}
    utterance.onerror=()=>{if(!stopped){unavailable();settledSpeech()}}
    try{synth.speak(utterance)}catch{unavailable();settledSpeech()}
    timers.push(setTimeout(()=>{
      if(!settled && !stopped){synth.cancel();unavailable();settledSpeech()}
    }, Math.max(2*slot,4000)))
  }else{
    if(line && !muted)unavailable()
    settled=true
  }
  timers.push(setTimeout(()=>{elapsed=true;complete()},slot))
  return ()=>{
    if(stopped)return
    stopped=true
    timers.forEach(clearTimeout)
    if(utterance && !settled)synth.cancel()
    activity(false)
  }
}
