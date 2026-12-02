import {useEffect,useRef,useState} from "react"
import {createRoot} from "react-dom/client"
import {AudioLines, Check, ChevronRight, FileCheck2, FlaskConical, Mic, Moon, Settings2, Sun, Trash2} from "lucide-react"
import {Setup} from "./Setup"
import {Workspace} from "./Workspace"
import {ReviewScreen} from "./Review"
import {capture, Recorder} from "./live"
import {playDemoLine} from "./demoSpeech"
import {Analysis, Config, Meeting, PdfPreview, Section, Session, json, request} from "./types"
import "./style.css"
import "./refinements.css"

const storageKey="briefline-meeting"
const steps=[
  {name:"Meeting setup",detail:"Project and session details",icon:Settings2},
  {name:"Meeting workspace",detail:"Transcript and insights",icon:AudioLines},
  {name:"Review & export",detail:"Edit and generate BRD",icon:FileCheck2},
]
function App(){
  const [dark,setDark]=useState(()=>localStorage.getItem("briefline-theme")==="dark")
  const [session,setSession]=useState<Session|null>(()=>{
    try{return JSON.parse(sessionStorage.getItem(storageKey)||"null")}catch{return null}
  })
  const [meeting,setMeeting]=useState<Meeting|null>(null)
  const current=useRef<Meeting|null>(null)
  const recorder=useRef<Recorder|null>(null)
  const [config,setConfig]=useState<Config|null>(null)
  const [error,setError]=useState("")
  const [info,setInfo]=useState("")
  const [busy,setBusy]=useState(false)
  const [loading,setLoading]=useState(Boolean(session))
  const [analysing,setAnalysing]=useState(false)
  const analysisLock=useRef(false)
  const mutationLock=useRef(false)
  const [speed,setSpeed]=useState(1)
  const [muted,setMuted]=useState(false)
  const [speaking,setSpeaking]=useState(false)
  const [speechUnavailable,setSpeechUnavailable]=useState(false)
  const stopSpeech=useRef<()=>void>(()=>{})
  const advancing=useRef(false)
  const [mic,setMic]=useState(false)

  function update(next:Meeting){
    const previous=current.current
    if(previous?.id===next.id){
      if(previous.transcript.length>next.transcript.length)next={...next,transcript:previous.transcript}
      if(previous.analysed_count>next.analysed_count)next={...next,analysis:previous.analysis,analysed_count:previous.analysed_count}
    }
    current.current=next
    setMeeting(next)
  }
  function problem(value:unknown){setError(value instanceof Error?value.message:"Something went wrong.")}
  function forget(){
    sessionStorage.removeItem(storageKey)
    setSession(null)
    current.current=null
    setMeeting(null)
  }
  useEffect(()=>{document.documentElement.dataset.theme=dark?"dark":"light";localStorage.setItem("briefline-theme",dark?"dark":"light")},[dark])
  useEffect(()=>{
    request<Config>("/config").then(setConfig).catch(problem)
    const stop=()=>stopSpeech.current()
    window.addEventListener("pagehide",stop)
    return ()=>{window.removeEventListener("pagehide",stop);stop();recorder.current?.close()}
  },[])
  useEffect(()=>{
    if(!session || current.current?.id===session.id)return
    request<Meeting>("/meetings/"+session.id,{},session.token).then(update).catch(error=>{problem(error);forget()}).finally(()=>setLoading(false))
  },[session])

  async function mutate(work:()=>Promise<void>){
    if(mutationLock.current)return
    mutationLock.current=true
    setBusy(true);setError("");setInfo("")
    try{await work()}catch(error){problem(error)}finally{mutationLock.current=false;setBusy(false)}
  }
  function endpoint<T>(path:string,options:RequestInit={}){
    if(!session)throw Error("Create a meeting first.")
    return request<T>("/meetings/"+session.id+path,options,session.token)
  }
  async function analyse(force=false){
    const snapshot=current.current
    if(!session||!snapshot||analysisLock.current||(!force&&snapshot.transcript.length<=snapshot.analysed_count))return
    analysisLock.current=true
    setAnalysing(true);setError("")
    try{
      const result=await endpoint<Meeting>("/analyse",{method:"POST"})
      const latest=current.current
      if(latest?.id===result.id)update({...latest,analysis:result.analysis,analysed_count:result.analysed_count,
        sections:latest.status==="ended"?result.sections:latest.sections})
    }catch(error){problem(error)}finally{analysisLock.current=false;setAnalysing(false)}
  }

  useEffect(()=>{
    if(!session||meeting?.mode!=="live"||meeting.status!=="running")return
    const interval=setInterval(()=>{if(!mutationLock.current)void analyse()},20000)
    return()=>clearInterval(interval)
  },[session,meeting?.mode,meeting?.status])
  useEffect(()=>{
    if(!session||meeting?.mode!=="demo"||meeting.status!=="running"||busy)return
    const playback=playDemoLine(meeting.transcript.at(-1),speed,muted,value=>{
      if(value)setSpeechUnavailable(false)
      setSpeaking(value)
    },async ()=>{
      if(mutationLock.current||advancing.current)return
      advancing.current=true
      try{
        if(meeting.transcript.length===meeting.demo_count){
          action("end")
          return
        }
        const next=await endpoint<Meeting>("/demo",{method:"POST"})
        const latest=current.current
        if(latest?.id===next.id&&latest.status!=="ended"&&latest.transcript.length<next.transcript.length){
          update({...latest,transcript:next.transcript,analysis:next.analysis,analysed_count:next.analysed_count})
        }
      }catch(error){problem(error)}finally{advancing.current=false}
    },()=>setSpeechUnavailable(true))
    stopSpeech.current=playback
    return playback
  },[session,meeting?.mode,meeting?.status,meeting?.transcript.length,speed,muted,busy])

  async function connectMic(){
    if(!session||recorder.current)return
    recorder.current=await capture(session.id,session.token,rows=>{
      const latest=current.current
      if(latest?.id===session.id)update({...latest,transcript:[...latest.transcript,...rows.filter(row=>!latest.transcript.some(old=>old.id===row.id))]})
    },message=>{recorder.current=null;setMic(false);setError(message)},setInfo)
    setMic(true)
  }
  function action(name:"start"|"pause"|"resume"|"end"){
    if(name==="pause"||name==="end")stopSpeech.current()
    void mutate(async ()=>{
      if(meeting?.mode==="live"&&name==="end"&&recorder.current){
        await recorder.current.finish()
        recorder.current=null
        setMic(false)
      }
      const result=await endpoint<Meeting>("/state/"+name,{method:"POST"})
      update(result)
      if(result.mode==="live"){
        if(name==="start")await connectMic()
        if(name==="pause"){recorder.current?.pause();setMic(false)}
        if(name==="resume"){if(recorder.current){recorder.current.resume();setMic(true)}else await connectMic()}
      }
      if(name==="end")await analyse(true)
    })
  }
  function create(data:FormData){
    if(!(data.get("guidelines") as File)?.size)data.delete("guidelines")
    void mutate(async ()=>{
      const result=await request<{meeting:Meeting;token:string}>("/meetings",{method:"POST",body:data})
      const next={id:result.meeting.id,token:result.token}
      sessionStorage.setItem(storageKey,JSON.stringify(next))
      update(result.meeting)
      setSession(next)
    })
  }
  async function save(analysis:Analysis,sections:Section[]){
    try{
      setError("")
      const updated=await endpoint<Meeting>("",json({analysis,sections}))
      update(updated)
      setInfo("Review saved.")
      return true
    }catch(error){problem(error);return false}
  }
  async function previewPdf(){
    try{
      setError("")
      return await endpoint<PdfPreview>("/brd/preview")
    }catch(error){problem(error);return null}
  }
  async function downloadPdf(){
    try{
      setError("")
      return await endpoint<Blob>("/brd")
    }catch(error){problem(error);return null}
  }
  const step=meeting?.status==="ended"?2:meeting?1:0
  return <div className="app">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon" aria-hidden="true"><i/><i/><i/></div><div><strong>Briefline<span className="brand-dot">.</span></strong><span className="brand-caption">Requirements intelligence</span></div></div>
      <nav className="step-list" aria-label="Meeting workflow">{steps.map(({name,detail,icon:Icon},index)=><div key={name} aria-current={step===index?"step":undefined} className={"step "+(step===index?"active":"")}><div className="step-icon">{step>index?<Check size={17}/>:<Icon size={17}/>}</div><div><strong>{name}</strong><small>{detail}</small></div>{step===index&&<ChevronRight className="step-arrow" size={15}/>}</div>)}</nav>
      <div className="sidebar-footer"><div className="sidebar-note">{meeting?.mode==="live"?<Mic size={17}/>:<FlaskConical size={17}/>}<div><strong>{meeting?.mode==="live"?"Live workspace":"Demo workspace"}</strong><span>{meeting?.mode==="live"?"Microphone transcription":"Fictional scenarios"}</span></div></div><button className="theme" aria-label={dark?"Light mode":"Dark mode"} onClick={()=>setDark(!dark)}>{dark?<Sun size={17}/>:<Moon size={17}/>}<span>{dark?"Light mode":"Dark mode"}</span></button></div>
    </aside>
    <div className="shell">
      <header className="topbar"><span>Discovery workspace <ChevronRight size={14}/> <strong>{steps[step].name}</strong></span>
        {meeting&&<button className="danger subtle" disabled={busy||analysing} onClick={()=>{if(window.confirm("Permanently delete this meeting and its transcript?"))void mutate(async()=>{recorder.current?.close();recorder.current=null;setMic(false);await endpoint("",{method:"DELETE"});forget()})}}><Trash2 size={15}/>Delete meeting</button>}
      </header>
      <main>
        {error&&<div className="alert" role="alert">{error}<button aria-label="Dismiss error" onClick={()=>setError("")}>×</button></div>}
        {info&&<div className="alert success" role="status">{info}<button aria-label="Dismiss status" onClick={()=>setInfo("")}>×</button></div>}
        {loading?<div className="card empty">Loading meeting…</div>:!meeting?<Setup config={config} busy={busy} create={create}/>:meeting.status==="ended"?
          <ReviewScreen key={meeting.id+":"+meeting.analysed_count} meeting={meeting} busy={busy||analysing} analyse={()=>void analyse(true)} save={save} previewPdf={previewPdf} downloadPdf={downloadPdf}/>:
          <Workspace meeting={meeting} busy={busy} analysing={analysing} speed={speed} mic={mic} action={action} setSpeed={setSpeed} analyse={()=>void analyse(true)} reconnect={()=>void mutate(connectMic)}
            muted={muted} setMuted={setMuted} speaking={speaking} speechUnavailable={speechUnavailable}
            rename={(speaker,name)=>void mutate(async()=>update(await endpoint<Meeting>("/speakers/"+speaker,json({name}))))}/>}
      </main>
    </div>
  </div>
}
createRoot(document.getElementById("root")!).render(<App/>)
