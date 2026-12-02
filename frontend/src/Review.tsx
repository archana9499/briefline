import {useEffect,useState} from "react"
import {CheckCircle2, Download, Eye, FileCheck2, FileText, Plus, Save, Trash2} from "lucide-react"
import {Analysis, Meeting, PdfPreview, Requirement, Section} from "./types"
import {EvidenceList,QuestionBadges} from "./Workspace"

export function ReviewScreen({meeting,busy,analyse,save,previewPdf,downloadPdf}:{meeting:Meeting;busy:boolean;analyse:()=>void;save:(analysis:Analysis,sections:Section[])=>Promise<boolean>;previewPdf:()=>Promise<PdfPreview|null>;downloadPdf:()=>Promise<Blob|null>}) {
  const [analysis,setAnalysis]=useState(meeting.analysis)
  const [sections,setSections]=useState(meeting.sections)
  const [page,setPage]=useState("Requirements")
  const [preview,setPreview]=useState<PdfPreview|null>(null)
  const [download,setDownload]=useState("")
  useEffect(()=>()=>{if(download)URL.revokeObjectURL(download)},[download])
  useEffect(()=>setDownload(""),[meeting])
  const [drafting,setDrafting]=useState(false)
  const busyNow=busy||drafting
  const [dirty,setDirty]=useState(false)
  const update=(next:Analysis)=>{setAnalysis(next);setDirty(true)}
  function requirement(index:number, patch:Partial<Requirement>){
    update({...analysis,requirements:analysis.requirements.map((item,i)=>i===index?{...item,...patch}:item)})
  }
  function add(){
    const number=Math.max(0,...analysis.requirements.map(r=>Number(r.id.split("-").at(-1))||0))+1
    update({...analysis,requirements:[...analysis.requirements,{id:"REQ-"+String(number).padStart(3,"0"),title:"",description:"",category:"Functional",priority:null,evidence:[],status:"Unresolved",approved:false}]})
  }
  async function submit(){
    const synced=sections.map(s=>s.key==="summary"?{...s,text:analysis.summary}:s)
    const ok=await save(analysis,synced)
    if(ok)setDirty(false)
    return ok
  }
  async function exportPdf(open:boolean){
    setDrafting(true)
    try {
      if(dirty && !await submit())return
      if(open)setPreview(await previewPdf())
      else {
        const pdf=await downloadPdf()
        if(pdf)setDownload(URL.createObjectURL(pdf))
      }
    } finally {setDrafting(false)}
  }
  const total=analysis.requirements.length
  const approved=analysis.requirements.filter(requirement=>requirement.approved).length
  return <>
    <header className="hero review-hero">
      <div className="hero-content"><h1>Review & export</h1><p>{meeting.project} · {meeting.client}</p></div>
      <div className="approval-progress">
        <div className="approval-heading"><CheckCircle2 size={18}/><strong>Requirement approvals</strong></div>
        <label htmlFor="approval-progress"><strong>{approved} of {total}</strong> approved</label>
        <progress id="approval-progress" value={approved} max={Math.max(total,1)}/>
      </div>
    </header>
    <section className="card control-bar"><span className="badge amber"><i/>Draft · Stakeholder approval required</span><div className="actions">
      {meeting.analysed_count<meeting.transcript.length&&<button disabled={busyNow||dirty} onClick={analyse}>Retry final analysis</button>}
      <button disabled={busyNow||!dirty} onClick={submit}><Save size={15}/>Save changes</button>
      <button disabled={busyNow} onClick={()=>exportPdf(true)}><Eye size={15}/>Preview PDF</button>
      {download&&!dirty?<a className="primary download-link" href={download} download="business-requirements-draft.pdf"><Download size={15}/>Save PDF</a>:
        <button disabled={busyNow} className="primary" onClick={()=>exportPdf(false)}><Download size={15}/>{drafting?"Preparing PDF…":"Download PDF"}</button>}
    </div></section>
    {preview&&<section className="card preview"><div className="pane-head"><div className="pane-title"><span className="pane-icon insights-icon"><FileText size={19}/></span><div><h2>BRD preview</h2><p>{preview.page_count} {preview.page_count===1?"page":"pages"} · Draft</p></div></div><button onClick={()=>setPreview(null)}>Close preview</button></div>
      <div className="preview-pages">
        {preview.pages.length<preview.page_count&&<p>{`Showing the first ${preview.pages.length} of ${preview.page_count} pages. Download the complete PDF.`}</p>}
        {preview.pages.map((page,index)=><figure key={index}><img src={page} loading={index===0?"eager":"lazy"} alt={`Business requirements draft, page ${index+1}`}/><figcaption>Page {index+1} of {preview.page_count}</figcaption></figure>)}
      </div>
    </section>}
    <section className="card settings review">
      <label className="review-summary"><span><FileCheck2 size={17}/> Meeting summary</span><textarea rows={2} value={analysis.summary} maxLength={12000} onChange={e=>update({...analysis,summary:e.target.value})}/></label>
      <nav className="tabs" aria-label="Review sections">{["Requirements","Questions","BRD sections"].map(label=><button key={label} aria-pressed={page===label} onClick={()=>setPage(label)}>{label}</button>)}</nav>
      {page==="Requirements"&&<><div className="review-heading"><h2>Requirements</h2><button onClick={add}><Plus size={15}/>Add requirement</button></div>
        {analysis.requirements.map((r,i)=><article className={"review-item requirement-item "+(r.category==="Non-functional"?"violet-edge":"teal-edge")} key={r.id}>
          <div className="review-heading requirement-header"><div className="question-badges"><span className={"badge "+(r.category==="Non-functional"?"violet":"green")}>{r.category}</span><span className="requirement-id">{r.id} · {r.evidence.length?"Transcript supported":"Analyst entry"}</span></div><button className="icon-button danger" title="Remove requirement" aria-label={"Remove "+r.id} onClick={()=>update({...analysis,requirements:analysis.requirements.filter(item=>item.id!==r.id),questions:analysis.questions.map(q=>q.requirement===r.id?{...q,requirement:null}:q)})}><Trash2 size={15}/></button></div>
          <div className="form-grid"><label>Title<input value={r.title} onChange={e=>requirement(i,{title:e.target.value})}/></label>
            <label>Category<select value={r.category} onChange={e=>requirement(i,{category:e.target.value as Requirement["category"]})}><option>Functional</option><option>Non-functional</option></select></label>
            <label className="wide">Description<textarea rows={2} value={r.description} onChange={e=>requirement(i,{description:e.target.value})}/></label>
            <label>Status<select value={r.status} onChange={e=>requirement(i,{status:e.target.value as Requirement["status"]})}><option>Confirmed</option><option>Needs Clarification</option><option>Unresolved</option></select></label>
            <label>Explicit priority<input value={r.priority||""} onChange={e=>requirement(i,{priority:e.target.value||null})}/></label></div>
          <EvidenceList items={r.evidence} meeting={meeting}/><label className="check"><input type="checkbox" checked={r.approved} onChange={e=>requirement(i,{approved:e.target.checked})}/>Approve requirement</label>
        </article>)}
        {!analysis.requirements.length&&<p>No requirements have been recorded.</p>}
      </>}
      {page==="Questions"&&<><h2>Follow-up questions</h2>{analysis.questions.map(q=><article className="review-item" key={q.id}><QuestionBadges question={q}/><h3>{q.id} · {q.question}</h3><p>{q.reason}{q.requirement&&" · "+q.requirement}</p><EvidenceList items={q.evidence} meeting={meeting}/><label>Question status<select value={q.status} onChange={e=>update({...analysis,questions:analysis.questions.map(item=>item.id===q.id?{...item,status:e.target.value as typeof q.status}:item)})}><option>Open</option><option>Answered</option><option>Dismissed</option></select></label></article>)}
        {!!analysis.missing.length&&<><h3>Missing information</h3><ul>{analysis.missing.map((item,index)=><li key={index}>{item}</li>)}</ul></>}
        {!!analysis.contradictions.length&&<><h3>Contradictions</h3><ul>{analysis.contradictions.map((item,index)=><li key={index}>{item}</li>)}</ul></>}
        {!analysis.questions.length&&<p>No follow-up questions have been recorded.</p>}</>}
      {page==="BRD sections"&&<><h2>Document sections</h2>{sections.map((s,i)=><article className="review-item" key={s.key}><label>Section heading<input value={s.title} maxLength={120} onChange={e=>{setSections(sections.map((item,index)=>index===i?{...item,title:e.target.value}:item));setDirty(true)}}/></label><label>Section text<textarea rows={3} value={s.key==="summary"?analysis.summary:s.text} maxLength={12000} onChange={e=>{if(s.key==="summary")update({...analysis,summary:e.target.value});else {setSections(sections.map((item,index)=>index===i?{...item,text:e.target.value}:item));setDirty(true)}}}/></label></article>)}</>}
    </section>
  </>
}
