import assert from "node:assert/strict"
import {test} from "node:test"
import {playDemoLine} from "../src/demoSpeech.ts"

const line={speaker:2,text:"Confirm the pilot scope."}

function engine(context){
  const utterances=[]
  const activities=[]
  let cancelled=0
  context.mock.timers.enable({apis:["setTimeout"]})
  const previousSynth=globalThis.speechSynthesis
  const previousUtterance=globalThis.SpeechSynthesisUtterance
  globalThis.SpeechSynthesisUtterance=class {constructor(text){this.text=text}}
  globalThis.speechSynthesis={
    getVoices:()=>[
      {name:"Network",lang:"en-GB",localService:false},
      {name:"Analyst",lang:"en-GB",localService:true},
      {name:"Client",lang:"en-GB",localService:true},
    ],
    speak:line=>{utterances.push(line);line.onstart()},
    cancel:()=>{cancelled+=1},
  }
  context.after(()=>{
    globalThis.speechSynthesis=previousSynth
    globalThis.SpeechSynthesisUtterance=previousUtterance
  })
  return {utterances,activities,activity:value=>activities.push(value),cancelled:()=>cancelled}
}

test("local speaker voice and speed are applied and completion waits for audio",context=>{
  const mock=engine(context)
  let advanced=0
  playDemoLine(line,2,false,mock.activity,()=>advanced++,()=>assert.fail("audio unavailable"))
  assert.equal(mock.utterances[0].voice.name,"Client")
  assert.equal(mock.utterances[0].rate,2)
  context.mock.timers.tick(4000)
  assert.equal(advanced,0)
  mock.utterances[0].onend()
  assert.equal(advanced,1)
  assert.deepEqual(mock.activities,[true,false])
})

test("pausing or leaving cancels speech and stale callbacks, then resume speaks the same row",context=>{
  const mock=engine(context)
  let advanced=0
  const play=()=>playDemoLine(line,4,false,mock.activity,()=>advanced++,()=>assert.fail("audio unavailable"))
  const stop=play()
  stop()
  mock.utterances[0].onend()
  context.mock.timers.tick(10000)
  assert.equal(mock.cancelled(),1)
  assert.equal(advanced,0)
  play()
  assert.equal(mock.utterances[1].text,line.text)
  mock.utterances[1].onend()
  context.mock.timers.tick(2000)
  assert.equal(advanced,1)
})

test("mute and unavailable voices both advance in transcript-only mode",context=>{
  const mock=engine(context)
  let advanced=0
  let unavailable=0
  playDemoLine(line,4,true,mock.activity,()=>advanced++,()=>unavailable++)
  context.mock.timers.tick(2000)
  assert.equal(unavailable,0)
  globalThis.speechSynthesis=undefined
  playDemoLine(line,4,false,mock.activity,()=>advanced++,()=>unavailable++)
  context.mock.timers.tick(2000)
  assert.equal(unavailable,1)
  assert.equal(advanced,2)
  assert.equal(mock.utterances.length,0)
})
