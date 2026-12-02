import {useEffect, useRef, useState} from "react"
import {AudioLines, CheckCircle2, CircleStop, Clock3, FileText, Flag, ListChecks, MessageCircle, Mic, Pause, Pencil, Play, Quote, Sparkles, Volume2, VolumeX} from "lucide-react"
import {Evidence, Meeting, Question, speakerName, timecode} from "./types"

export function EvidenceList({items,meeting}:{items:Evidence[];meeting:Meeting}) {
  return <>{items.map((item,index)=>{
    const row=meeting.transcript.find(segment=>segment.id===item.segment)
    return <blockquote key={index}><span><Quote size={13} aria-hidden="true"/>{row ? speakerName(meeting,row.speaker)+" · "+timecode(row.at) : "Transcript evidence"}</span>{item.quote}</blockquote>
  })}</>
}

type Controls={
  meeting:Meeting; busy:boolean; analysing:boolean; speed:number; mic:boolean;
  muted:boolean; setMuted:(value:boolean)=>void; speaking:boolean; speechUnavailable:boolean;
  action:(action:"start"|"pause"|"resume"|"end")=>void; analyse:()=>void;
  setSpeed:(value:number)=>void; rename:(speaker:number,name:string)=>void; reconnect:()=>void
}

export function QuestionBadges({question}:{question:Question}) {
  return <div className="question-badges"><span className={"badge question-"+question.status.toLowerCase()}>{question.status}</span>{question.priority.toLowerCase()==="high"&&<span className="badge priority"><Flag size={12}/>High priority</span>}{question.guideline_topic&&<span className="badge violet">Required by guidelines · {question.guideline_topic}</span>}</div>
}

export function Workspace({meeting,busy,analysing,speed,mic,muted,setMuted,speaking,speechUnavailable,action,analyse,setSpeed,rename,reconnect}:Controls) {
  const [tab,setTab]=useState("Notes")
  const [now,setNow]=useState(Date.now()/1000)
  const [editing,setEditing]=useState<number|null>(null)
  const [name,setName]=useState("")
  const stream=useRef<HTMLDivElement>(null)
  useEffect(()=>{const id=setInterval(()=>setNow(Date.now()/1000),500);return()=>clearInterval(id)},[])
  useEffect(()=>{const node=stream.current;if(node)node.scrollTop=node.scrollHeight},[meeting.transcript.length])
  const data=meeting.analysis
  const demo=meeting.mode==="demo"
  const tabs=[["Notes",FileText],["Requirements",ListChecks],["Questions",MessageCircle]] as const
  const status=meeting.status==="ready"?"Ready to start":meeting.status==="running"?"In progress":"Paused"
  const duration=meeting.elapsed+(meeting.running_since?Math.max(0,now-meeting.running_since):0)
  const metrics=[
    {label:"Requirements", value:data.requirements.length, icon:ListChecks, tone:"violet"},
    {label:"Open questions", value:data.questions.filter(q=>q.status==="Open").length, icon:MessageCircle, tone:"amber"},
    {label:"Answered questions", value:data.questions.filter(q=>q.status==="Answered").length, icon:CheckCircle2, tone:"teal"},
  ]
  return <>
    <header className="hero workspace-hero">
      <div className="hero-content"><h1>{meeting.project}</h1><p>{meeting.client} · {meeting.industry}</p></div>
      <dl className="session-metrics" aria-label="Session summary">{metrics.map(({label,value,icon:Icon,tone})=><div className={"metric "+tone} key={label}>
        <dt><Icon size={16} aria-hidden="true"/>{label}</dt><dd>{value}</dd>
      </div>)}</dl>
    </header>
    <section className="card control-bar" aria-label="Meeting controls">
      <div className="status-line"><span className={"badge "+(meeting.status==="running"?"green":"")}><i/>{status}</span><span className="meeting-timer"><Clock3 size={15}/>{timecode(duration)}</span><span className={"audio-status "+(speaking||mic?"audio-connected":"")}>{demo?<AudioLines size={16} className={speaking?"audio-active":""}/>:<Mic size={15}/>}{
        demo?(muted?"Demo audio muted":speaking?"Demo audio playing":speechUnavailable?"Transcript only":"Demo audio ready"):mic?"Mic connected":"Mic inactive"}</span></div>
      <div className="actions">
        {demo&&<label className="speed">Speed<select aria-label="Demo playback speed" value={speed} onChange={e=>setSpeed(Number(e.target.value))}><option value={1}>1×</option><option value={2}>2×</option><option value={4}>4×</option></select></label>}
        {demo&&<button onClick={()=>setMuted(!muted)}>{muted?<VolumeX size={16}/>:<Volume2 size={16}/>} {muted?"Unmute":"Mute"}</button>}
        {!demo&&meeting.status==="running"&&!mic&&<button disabled={busy} onClick={reconnect}>Reconnect mic</button>}
        {meeting.status==="ready"&&<button disabled={busy} className="primary" onClick={()=>action("start")}><Play size={15}/>Start meeting</button>}
        {meeting.status==="running"&&<button disabled={busy} onClick={()=>action("pause")}><Pause size={15}/>Pause</button>}
        {meeting.status==="paused"&&<button disabled={busy} className="primary" onClick={()=>action("resume")}><Play size={15}/>Resume</button>}
        {meeting.status!=="ready"&&<button disabled={busy||analysing} className="danger" onClick={()=>action("end")}><CircleStop size={15}/>End meeting</button>}
      </div>
    </section>
    {meeting.guideline_name&&<details className="card guideline-status"><summary><CheckCircle2 size={16}/> Guidelines processed <span>{meeting.guideline_name}</span></summary>
      {!!meeting.guideline_topics?.length&&<p>Required topics · {meeting.guideline_topics.join(", ")}</p>}
      {!!meeting.guideline_outline?.length&&<ol>{meeting.guideline_outline.map((title,index)=><li key={index}>{title}</li>)}</ol>}
      <p>Supported sections and topics are reflected in the draft. PDF layout and formatting use Briefline’s template.</p>
    </details>}
    <div className="workspace-grid">
      <section className="card pane">
        <div className="pane-head"><div className="pane-title"><span className="pane-icon transcript-icon"><AudioLines size={19}/></span><div><h2>Transcript</h2><p>{demo?"Simulated dialogue":"Final transcription segments"}</p></div></div><span className="badge">{meeting.transcript.length} segments</span></div>
        <div className="pane-body transcript" ref={stream} aria-live="polite">
          {!meeting.transcript.length&&<div className="empty"><AudioLines/><strong>Waiting for dialogue</strong><p>Transcript segments will appear here as the meeting progresses.</p></div>}
          {meeting.transcript.map(row=><article className={`utterance speaker-${(row.speaker-1)%6} ${speaking&&row.id===meeting.transcript.at(-1)?.id?"speaking":""}`} key={row.id}>
            <div className="avatar" aria-hidden="true">{speakerName(meeting,row.speaker).split(/\s+/).slice(0,2).map(part=>part.charAt(0)).join("").toUpperCase()}</div>
            <div><div className="utterance-head"><strong>{speakerName(meeting,row.speaker)}</strong><time>{timecode(row.at)}</time>{speaking&&row.id===meeting.transcript.at(-1)?.id&&<span className="badge green">Speaking</span>}<button className="icon-button" title="Rename speaker" aria-label={"Rename "+speakerName(meeting,row.speaker)} onClick={()=>{setEditing(row.speaker);setName(speakerName(meeting,row.speaker))}}><Pencil size={13}/></button></div>
              {editing===row.speaker&&meeting.transcript.find(item=>item.speaker===row.speaker)?.id===row.id&&<form className="rename" onSubmit={e=>{e.preventDefault();rename(row.speaker,name);setEditing(null)}}><input aria-label="Speaker name" value={name} maxLength={60} required onChange={e=>setName(e.target.value)}/><button>Save</button><button type="button" onClick={()=>setEditing(null)}>Cancel</button></form>}
              <p>{row.text}</p></div>
          </article>)}
        </div>
      </section>
      <section className="card pane">
        <div className="pane-head"><div className="pane-title"><span className="pane-icon insights-icon"><Sparkles size={19}/></span><div><h2>Meeting insights</h2><p>{demo?"Simulated analysis":"AI-assisted analysis"}</p></div></div><button disabled={busy||analysing||!meeting.transcript.length} onClick={analyse}><Sparkles size={14}/>{analysing?"Analysing…":"Analyse now"}</button></div>
        <nav className="tabs" aria-label="Insights">{tabs.map(([label,Icon])=><button key={label} aria-pressed={tab===label} onClick={()=>setTab(label)}><Icon size={14}/>{label}{label==="Requirements"&&<small>{data.requirements.length}</small>}{label==="Questions"&&<small>{data.questions.filter(q=>q.status==="Open").length}</small>}</button>)}</nav>
        <div className="pane-body insights">
          {tab==="Notes"&&(data.summary?<><h3>Meeting summary</h3><p>{data.summary}</p>
            {([["Business objectives",data.objectives],["Business rules",data.rules],["Constraints",data.constraints],["Dependencies",data.dependencies],["Assumptions",data.assumptions],["Acceptance criteria",data.acceptance],["Missing information",data.missing],["Contradictions",data.contradictions]] as const).map(([label,values])=>values.length>0&&<section className={label==="Business rules"?"business-rules":""} key={label}><h3>{label}</h3><ul>{values.map((item,index)=><li key={index}>{item}</li>)}</ul></section>)}</>:<div className="empty"><Sparkles/><strong>Insights will appear here</strong><p>Final transcript segments are analysed automatically during the meeting.</p></div>)}
          {tab==="Requirements"&&(data.requirements.length?data.requirements.map(r=><article className={"insight "+(r.category==="Non-functional"?"violet-edge":"teal-edge")} key={r.id}><div className="meta"><span className={"badge "+(r.category==="Non-functional"?"violet":"green")}>{r.id} · {r.category}</span><span className={"badge "+(r.status==="Confirmed"?"green":"amber")}>{r.status}</span></div><h3>{r.title}</h3><p>{r.description}</p><EvidenceList items={r.evidence} meeting={meeting}/></article>):<div className="empty"><ListChecks/><strong>No requirements yet</strong></div>)}
          {tab==="Questions"&&(data.questions.length?data.questions.map(q=><article className={"insight question-card "+(q.status==="Answered"?"teal-edge":q.status==="Open"?"amber-edge":"")} key={q.id}><div className="meta"><span>{q.id}{q.priority.toLowerCase()!=="high"&&" · "+q.priority+" priority"}</span><QuestionBadges question={q}/></div><h3>{q.question}</h3><p>{q.reason}{q.requirement&&" · "+q.requirement}</p><EvidenceList items={q.evidence} meeting={meeting}/></article>):<div className="empty"><MessageCircle/><strong>No suggested questions yet</strong></div>)}
        </div>
      </section>
    </div>
  </>
}
