// Portable, provider-neutral journal and record-only intelligence domain.
import {runtimeContinuity} from "./runtime-continuity.mjs";
import {RESEARCH_TARGETS} from "./catalog.mjs";
import {buildBriefing} from "./organization.mjs";
export const RELEASE="0.28.0";
export const FIRST_SEGMENT_LIMIT=16384;
export const MAX_EVENTS=32768;
export const ZERO="0".repeat(64);
export const POLICY=Object.freeze({project:"yorphivesHQ2.0",format:"cloud-journal-v4",autonomy:2,external_budget_paise:0,external_execution:false,managed_inference:"public_only_explicit_opt_in"});
const encoder=new TextEncoder();
export class DomainError extends Error {}
export class Conflict extends DomainError {}
export function canonical(value){
 if(value===null||typeof value==="boolean"||typeof value==="string")return JSON.stringify(value);
 if(typeof value==="number"&&Number.isSafeInteger(value))return JSON.stringify(value);
 if(Array.isArray(value))return "["+value.map(canonical).join(",")+"]";
 if(value&&typeof value==="object"&&Object.getPrototypeOf(value)===Object.prototype)return "{"+Object.keys(value).sort().map(k=>JSON.stringify(k)+":"+canonical(value[k])).join(",")+"}";
 throw new DomainError("invalid canonical value");
}
export async function sha(value){return [...new Uint8Array(await crypto.subtle.digest("SHA-256",encoder.encode(value)))].map(x=>x.toString(16).padStart(2,"0")).join("");}
export function str(v,max=1000){if(typeof v!=="string"||!v.trim()||v.length>max)throw new DomainError("invalid text");return v.trim();}
export function exact(o,keys){if(!o||typeof o!=="object"||Array.isArray(o)||Object.keys(o).sort().join("|")!==[...keys].sort().join("|"))throw new DomainError("invalid fields");return o;}
export function ref(v){if(typeof v!=="string"||!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(v))throw new DomainError("invalid record ID");return v;}
export function command(kind,p){
 switch(kind){
 case "evidence":{
  const typed=Object.hasOwn(p??{},"market");exact(p,typed?["source","observation","market"]:["source","observation"]);
  const base={source:str(p.source,500),observation:str(p.observation,2000),origin:"owner_supplied",verified:false};
  if(!typed)return base;
  const m=exact(p.market,["hypothesis_id","dimension","lineage","observed_on","outcome"]);
  if(!["buyer_problem","alternatives_gap","willingness_to_pay","distribution","delivery_economics"].includes(m.dimension)||!["supports","contradicts","unclear"].includes(m.outcome))throw new DomainError("invalid market evidence classification");
  const day=m.observed_on,ms=typeof day==="string"?Date.parse(day):NaN;
  if(typeof day!=="string"||!/^\d{4}-\d{2}-\d{2}$/.test(day)||!Number.isFinite(ms)||new Date(ms).toISOString().slice(0,10)!==day||ms>Date.now())throw new DomainError("invalid observation date");
  const lineage=str(m.lineage,160).normalize("NFKC").toLowerCase().replace(/\s+/g," ").trim();
  if(!lineage||lineage.length>160)throw new DomainError("invalid declared lineage");
  return {...base,market:{hypothesis_id:ref(m.hypothesis_id),dimension:m.dimension,lineage,observed_on:day,outcome:m.outcome}};
 }
 case "review":exact(p,["evidence_id","verdict","rationale"]);if(!["accepted","rejected"].includes(p.verdict))throw new DomainError("invalid verdict");return {evidence_id:ref(p.evidence_id),verdict:p.verdict,rationale:str(p.rationale),assurance:"authenticated_owner_attestation",independence_verified:false};
 case "worker":exact(p,["name","role"]);return {name:str(p.name,80),role:str(p.role,200),capabilities:["intelligence_review"],mode:"deterministic_only"};
 case "research_policy":exact(p,["source_id","enabled"]);if(typeof p.source_id!=="string"||!Object.hasOwn(RESEARCH_TARGETS,p.source_id)||typeof p.enabled!=="boolean")throw new DomainError("unknown source or switch");return {source_id:p.source_id,enabled:p.enabled,authorization:"owner_opt_in"};
 case "ai_policy":exact(p,["enabled"]);if(typeof p.enabled!=="boolean")throw new DomainError("invalid switch");return {enabled:p.enabled,scope:"collected_public_evidence_only",authorization:"owner_opt_in"};
 case "schedule":exact(p,["enabled"]);if(typeof p.enabled!=="boolean")throw new DomainError("invalid switch");return {enabled:p.enabled,interval_seconds:3600,authorization:"owner_opt_in"};
 case "hypothesis":exact(p,["title","evidence_id","counterargument","validation"]);return {title:str(p.title,160),evidence_id:ref(p.evidence_id),counterargument:str(p.counterargument),validation:str(p.validation),verified:false,authorization:"none"};
 case "critique":exact(p,["hypothesis_id","verdict","rationale"]);if(!["revise","reject","consider"].includes(p.verdict))throw new DomainError("invalid critique");return {hypothesis_id:ref(p.hypothesis_id),verdict:p.verdict,rationale:str(p.rationale),independence_verified:false,authorization:"none"};
 case "lesson":exact(p,["hypothesis_id","observation","limitations"]);return {hypothesis_id:ref(p.hypothesis_id),observation:str(p.observation),limitations:str(p.limitations),verified:false};
 default:throw new DomainError("unsupported command");
 }
}
export async function makeEvent(head,kind,actor,payload,key,now=new Date()){
 const body={seq:(head?.seq??0)+1,event_id:crypto.randomUUID(),ts:now.toISOString(),kind,actor,payload:canonical(payload),previous_hash:head?.hash??ZERO,idempotency_key:str(key,128)};
 if(body.seq>MAX_EVENTS||encoder.encode(body.payload).length>8192)throw new DomainError("journal capacity reached");
 return {...body,hash:await sha(canonical(body))};
}
export async function verify(rows,anchor=ZERO,start=1){
 let prev=anchor,seq=start;
 for(const row of rows){
  const {hash,...body}=row;
  if(body.seq!==seq||body.previous_hash!==prev||hash!==await sha(canonical(body)))throw new DomainError("journal integrity mismatch");
  const p=JSON.parse(body.payload);
  if(canonical(p)!==body.payload)throw new DomainError("noncanonical payload");
  if(seq===1&&(body.kind!=="genesis"||canonical(p)!==canonical(POLICY)))throw new DomainError("wrong genesis");
  if(seq!==1&&body.kind==="genesis")throw new DomainError("duplicate genesis");
  prev=hash;seq++;
 }
 return {events:seq-1,head_hash:prev};
}
// Contract: head(), byKey(key), byId(id), latest(kind), rows(after,limit), append(event) -> boolean.
export class Journal {
 constructor(storage){this.storage=storage;}
 async checkPolicy(){const genesis=await this.storage.at(1);if(!genesis)throw new DomainError("missing genesis");await verify([genesis]);return genesis;}
 async initialize(){
  const h=await this.storage.head();
  if(h){await this.checkPolicy();return {created:false,head:h};}
  const row=await makeEvent(null,"genesis","system",POLICY,"genesis");
  if(!await this.storage.append(row))throw new Conflict("retry initialization");
  return {created:true,head:row};
 }
 async add(kind,raw,key){
  const payload=command(kind,raw);
  return this.record(kind,payload,key,"owner");
 }
 async record(kind,payload,key,actor,expectedHead=undefined){
  const head=await this.storage.head();
  if(!head)throw new DomainError("initialize first");
  await this.checkPolicy();
  const existing=await this.storage.byKey(key);
  if(existing){
   const prior=JSON.parse(existing.payload);
   if(kind==="hypothesis")delete prior.review_id;
   if(existing.kind!==kind||existing.actor!==actor||canonical(prior)!==canonical(payload))throw new Conflict("idempotency key reused");
   return {created:false,event:existing};
  }
  if(expectedHead!==undefined&&head.hash!==expectedHead)throw new Conflict("state changed; retry");
  if(kind==="review"||kind==="hypothesis"){
   const e=await this.storage.byId(payload.evidence_id);
   if(!e||!["evidence","collected_evidence"].includes(e.kind))throw new DomainError("unknown evidence");
   if(kind==="hypothesis"){
    const review=await this.storage.latestFor("review","evidence_id",e.event_id);
    if(!await acceptedReview(this.storage,review))throw new DomainError("reviewed evidence required");
    payload={...payload,review_id:review.event_id};
   }
  }
  if(kind==="evidence"&&payload.market){
   const h=await this.storage.byId(payload.market.hypothesis_id);
   if(h?.kind!=="hypothesis")throw new DomainError("unknown market hypothesis");
  }
  if(kind==="critique"||kind==="lesson"){
   const h=await this.storage.byId(payload.hypothesis_id);
   if(!h||h.kind!=="hypothesis")throw new DomainError("unknown hypothesis");
  }
  if(kind==="worker"&&await this.storage.count("worker")>=16)throw new DomainError("worker capacity reached");
  const event=await makeEvent(head,kind,actor,payload,key);
  if(!await this.storage.append(event))throw new Conflict("concurrent write; retry");
  return {created:true,event};
 }
 async tick(slot){
  if(!Number.isSafeInteger(slot)||slot<0||slot%3600000!==0)throw new DomainError("invalid hourly slot");
  const key="tick:"+slot;
  if(await this.storage.byKey(key))return {state:"duplicate"};
  const head=await this.storage.head(),policy=await this.storage.latest("schedule");
  if(!head||!policy||!JSON.parse(policy.payload).enabled)return {state:"disabled"};
  if(head.seq>=MAX_EVENTS-128)return {state:"capacity_guard"};
  const prior=await this.storage.latest("tick");
  let cursor=prior?JSON.parse(prior.payload).next_cursor??0:0;
  let rows=await this.storage.evidenceAfter(cursor,16);
  if(!rows.length&&cursor)rows=await this.storage.evidenceAfter(0,16);
  const actions=[];
  for(const e of rows){
   const r=await this.storage.latestFor("review","evidence_id",e.event_id);
   if(!r||(JSON.parse(r.payload).reviewer_id&&!await reviewerActive(this.storage,JSON.parse(r.payload).reviewer_id)))actions.push({kind:"review_evidence",record_id:e.event_id});
   else if(JSON.parse(r.payload).verdict==="accepted")actions.push({kind:"consider_hypothesis",record_id:e.event_id,review_id:r.event_id});
  }
  const workers=await this.storage.workers();
  const assigned=workers.length?workers[Math.floor(slot/3600000)%workers.length].event_id:null;
  const briefing=await buildBriefing(this.storage,head,Date.now(),acceptedReview);
  // Reorder the bounded worklist based on the current lead; preserve its complete membership.
  if(briefing.coordination.lead==="critic"||briefing.coordination.lead==="market")actions.sort((a,b)=>Number(a.kind!=="review_evidence")-Number(b.kind!=="review_evidence"));
  else if(briefing.coordination.lead==="opportunity"||briefing.coordination.lead==="experiment")actions.sort((a,b)=>Number(a.kind!=="consider_hypothesis")-Number(b.kind!=="consider_hypothesis"));
  const payload={briefing,slot,next_cursor:rows.at(-1)?.seq??0,policy_id:policy.event_id,worker_id:assigned,actions,mode:"deterministic_triage",authorization:"none",external_spend_paise:0};
  const written=await this.record("tick",payload,key,"scheduler",head.hash);
  if(!written.created)return {state:"duplicate"};
  return {state:"recorded",actions:actions.length,worker_id:assigned};
 }
 async status(){
  const head=await this.storage.head(),schedule=await this.storage.latest("schedule"),ticks=await this.storage.byKind("tick",48),tick=ticks[0]??null;
  const runtime_continuity=runtimeContinuity(schedule,ticks);
  return {release:RELEASE,mode:"cloud_runtime",initialized:!!head,events:head?.seq??0,head_hash:head?.hash??ZERO,schedule_enabled:schedule?JSON.parse(schedule.payload).enabled:false,last_tick:tick?JSON.parse(tick.payload):null,runtime_continuity,capacity:MAX_EVENTS,memory_segment:head?.seq>FIRST_SEGMENT_LIMIT?2:1,first_segment_limit:FIRST_SEGMENT_LIMIT,policy:POLICY,live_inference_verified:false,full_chain_verified:false};
 }
 async exportPage(after,limit){
  if(!Number.isSafeInteger(after)||after<0||!Number.isSafeInteger(limit)||limit<1||limit>32)throw new DomainError("invalid page");
  const previous=after?await this.storage.at(after):null;
  if(after&&!previous)throw new DomainError("invalid cursor");
  const rows=await this.storage.rows(after,limit);
  const proof=await verify(rows,previous?.hash??ZERO,after+1);
  return {format:POLICY.format,after,previous_hash:previous?.hash??ZERO,rows,proof,next_cursor:rows.length?proof.events:after,more:rows.length===limit};
 }
}

export async function reviewerActive(storage,id){
 const r=await storage.byId(id);
 return !!(r?.kind==="reviewer_enrolled"&&!await storage.latestFor("reviewer_revoked","reviewer_id",id));
}
export async function acceptedReview(storage,row){
 if(!row||row.kind!=="review")return false;
 const p=JSON.parse(row.payload);
 return p.verdict==="accepted"&&(!p.reviewer_id||await reviewerActive(storage,p.reviewer_id));
}
