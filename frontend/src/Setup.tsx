import {useRef, useState} from "react"
import {AudioLines, Building2, Check, CircleHelp, FileText, FlaskConical, Mic, Paperclip, ShieldCheck, UploadCloud} from "lucide-react"
import {API, Config} from "./types"

const defaults = {
  Manufacturing:{project:"Warehouse Management System",client:"Northstar Components",objective:"Understand receiving, stock visibility and inventory reconciliation."},
  IT:{project:"Employee Service Desk",client:"Alder Digital",objective:"Define ticket intake, routing and employee access."},
  Retail:{project:"Inventory and Order Management",client:"Juniper Retail",objective:"Clarify omnichannel stock visibility and order fulfilment."},
}
const industries=["Manufacturing","IT","Retail","Healthcare","Finance","Logistics","Other"]

export function Setup({config, busy, create}:{config:Config|null;busy:boolean;create:(data:FormData)=>void}) {
  const [mode,setMode]=useState<"demo"|"live">("demo")
  const [industry,setIndustry]=useState("Manufacturing")
  const [fields,setFields]=useState(defaults.Manufacturing)
  const [filename,setFilename]=useState("")
  const [sample,setSample]=useState(false)
  const upload=useRef<HTMLInputElement>(null)
  const scenarios:Config["scenarios"]=config?.scenarios||defaults
  function choose(next:"demo"|"live", selected:string){
    setMode(next)
    setIndustry(selected)
    setFields(next==="demo" ? scenarios[selected] : {project:"",client:"",objective:""})
  }
  const change=(field:keyof typeof fields,value:string)=>setFields({...fields,[field]:value})
  return <>
    <header className="hero setup-hero">
      <div className="hero-content"><h1>Meeting setup</h1><p>Set the context for your discovery session and the BRD it will produce.</p></div>
      <div className="hero-illustration" aria-hidden="true"><div className="hero-orbit"/><div className="hero-document"><FileText size={33}/><i/><i/></div><div className="hero-signal"><AudioLines size={25}/></div></div>
    </header>
    <form className="setup-grid" onSubmit={event=>{event.preventDefault();create(new FormData(event.currentTarget))}}>
      <div className="setup-main">
        <section className="card settings mode-panel">
          <div className="section-heading"><div className="small-icon"><Mic size={17}/></div><div><h2>Meeting mode</h2><p>Choose how to capture this session.</p></div></div>
          <div className="mode-grid" role="group" aria-label="Meeting mode">
            <button type="button" className="mode mode-demo" aria-pressed={mode==="demo"} onClick={()=>choose("demo","Manufacturing")}><span className="mode-icon"><FlaskConical size={22}/></span><span><strong>Demo meeting</strong><small>Explore with a fictional scenario</small></span><span className="mode-check" aria-hidden="true">{mode==="demo"&&<Check size={13}/>}</span></button>
            <button type="button" className="mode mode-live" aria-pressed={mode==="live"} disabled={config?.public_demo_only} onClick={()=>choose("live",industry)}><span className="mode-icon"><Mic size={22}/></span><span><strong>Live meeting</strong><small>{config?.public_demo_only?"Available in local deployments":"Transcribe from your microphone"}</small></span><span className="mode-check" aria-hidden="true">{mode==="live"&&<Check size={13}/>}</span></button>
          </div>
          <input type="hidden" name="mode" value={mode}/>
          {mode==="live"&&!config?.live&&<p className="notice">Live mode requires server configuration. Demo mode is available without API keys.</p>}
        </section>
        <section className="card settings detail-panel">
          <div className="section-heading"><div className="small-icon"><Building2 size={17}/></div><div><h2>Meeting details</h2><p>Give the analysis context about the client and project.</p></div></div>
          <div className="form-grid">
            <label>Project name<input name="project" required maxLength={120} value={fields.project} onChange={e=>change("project",e.target.value)}/></label>
            <label>Client or company<input name="client" required maxLength={120} value={fields.client} onChange={e=>change("client",e.target.value)}/></label>
            <label>{mode==="demo"?"Demo scenario":"Industry"}<select name="industry" value={industry} onChange={e=>mode==="demo"?choose("demo",e.target.value):setIndustry(e.target.value)}>{(mode==="demo"?Object.keys(scenarios):industries).map(name=><option key={name}>{name}</option>)}</select></label>
            <label>Participants <span className="optional">Optional</span><input name="participants" placeholder="e.g. Alex Chen, Jordan Patel" maxLength={500}/></label>
            <label className="wide">Meeting objective<textarea name="objective" required rows={3} maxLength={1500} value={fields.objective} onChange={e=>change("objective",e.target.value)}/></label>
          </div>
        </section>
      </div>
      <aside className="setup-aside">
        <section className="card settings guideline-panel">
          <div className="section-heading"><div className="small-icon"><FileText size={17}/></div><div><h2>BRD guidelines</h2><p>Optional company guidance</p></div></div>
          <p className="guideline-copy">Guidelines can set section names, ordering and required topics. The exported draft uses Briefline’s typography and layout.</p>
          {(config?.guidelines_upload ?? !config?.public_demo_only)&&<label className="upload"><UploadCloud size={22}/><strong>{filename||"Choose a PDF"}</strong><small>Text-based PDF · Up to 4 MB</small><input ref={upload} name="guidelines" type="file" accept="application/pdf,.pdf" onChange={e=>{const file=e.target.files?.[0];e.target.setCustomValidity(file&&file.size>4194304?"Choose a PDF up to 4 MB.":"");setFilename(file?.name||"");setSample(false)}}/></label>}
          <input type="hidden" name="sample" value={String(sample)}/>
          <div className="sample-controls">
            <button type="button" aria-pressed={sample} onClick={()=>{if(upload.current){upload.current.value="";upload.current.setCustomValidity("")}setFilename("");setSample(!sample)}}>{sample?"Remove sample guidelines":"Use sample guidelines"}</button>
            <a href={API+"/api/guidelines/sample"} download>Download sample PDF</a>
          </div>
          <p className="tip"><Paperclip size={14}/> {sample?"Sample selected · Includes an ERP integration section and a required follow-up topic.":"Briefline uses its standard outline when no guidelines are selected."}</p>
        </section>
        <section className="card settings consent">
          <div className="section-heading"><div className="small-icon"><ShieldCheck size={18}/></div><div><h2>Recording consent</h2><p>Confirm before opening the workspace.</p></div></div>
          <label className="check"><input name="consent" type="checkbox" value="true" required/><span>{mode==="demo"?"I understand this session uses a simulated transcript.":"All participants have agreed to recording and AI-assisted note-taking."}</span></label>
        </section>
        <button className="primary open" disabled={busy||(mode==="live"&&!config?.live)}><AudioLines size={19}/>{busy?"Creating meeting…":"Open meeting workspace"}</button>
        <p className="tip bottom-tip"><CircleHelp size={15}/> {mode==="demo"?"Demo mode uses no microphone or paid services.":"Microphone audio is streamed for transcription."}</p>
      </aside>
    </form>
  </>
}
