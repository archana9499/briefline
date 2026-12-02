export type Evidence = {segment:number; quote:string}
export type Requirement = {id:string; title:string; description:string; category:"Functional"|"Non-functional"; priority:string|null; evidence:Evidence[]; status:"Confirmed"|"Needs Clarification"|"Unresolved"; approved:boolean}
export type Question = {id:string; question:string; reason:string; requirement:string|null; priority:string; status:"Open"|"Answered"|"Dismissed"; evidence:Evidence[]; guideline_topic?:string|null}
export type Analysis = {summary:string; objectives:string[]; requirements:Requirement[]; rules:string[]; constraints:string[]; dependencies:string[]; assumptions:string[]; acceptance:string[]; missing:string[]; contradictions:string[]; questions:Question[]}
export type Segment = {id:number; speaker:number; at:number; text:string}
export type Section = {key:string; title:string; text:string}
export type PdfPreview = {pages:string[];page_count:number}
export type Meeting = {id:string; project:string; client:string; industry:string; objective:string; participants:string; mode:"demo"|"live"; status:"ready"|"running"|"paused"|"ended"; transcript:Segment[]; speakers:Record<string,string>; analysis:Analysis; sections:Section[]; guideline_name:string; guideline_outline?:string[]; guideline_topics?:string[]; demo_count?:number; analysed_count:number; elapsed:number; running_since:number|null}
export type Config = {live:boolean; public_demo_only:boolean; guidelines_upload:boolean; scenarios:Record<string,{project:string;client:string;objective:string}>}
export type Session = {id:string; token:string}
export const API = (import.meta.env.VITE_API_URL || "").replace(/\/$/,"")
export async function request<T>(path:string, options:RequestInit={}, token?:string):Promise<T> {
  const headers = new Headers(options.headers)
  if (token) headers.set("Authorization", "Bearer "+token)
  const response = await fetch(API+"/api"+path, {...options, headers, signal:options.signal||AbortSignal.timeout(90000)})
  if (!response.ok) {
    const body = await response.json().catch(()=>null)
    throw Error(typeof body?.detail==="string" ? body.detail : "Request failed. Check the details and try again.")
  }
  if (response.status===204) return undefined as T
  if (response.headers.get("content-type")?.includes("application/pdf")) return await response.blob() as T
  return response.json()
}
export const json = (body:unknown):RequestInit => ({method:"PUT",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)})
export const timecode = (seconds:number) => {
  const value=Math.max(0,Math.floor(seconds))
  return [Math.floor(value/60),value%60].map(n=>String(n).padStart(2,"0")).join(":")
}
export const speakerName = (meeting:Meeting,speaker:number) => meeting.speakers[speaker] || (meeting.mode==="demo" ? ["Analyst","Client lead","Operations specialist"][speaker-1] : undefined) || "Speaker "+speaker
