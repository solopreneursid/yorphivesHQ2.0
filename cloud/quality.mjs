// No model is trusted to invent factual statements. Facts are computed from typed evidence.
import {SOURCES,RESEARCH_TARGETS,DISCOVERY} from "./catalog.mjs";
const read=r=>r?JSON.parse(r.payload):null;
const validDate=t=>typeof t==="string"&&Number.isFinite(Date.parse(t));
export async function researchPlan(storage,now,dueAt){
 const results=await Promise.all(Object.entries(RESEARCH_TARGETS).map(async ([id,target])=>{
  const policy=await storage.latestFor("research_policy","source_id",id);
  if(!read(policy)?.enabled)return {source_id:id,eligible:false,reason:"authorization_required",metadata_only:Object.hasOwn(DISCOVERY,id)};
  const [last,finish,evidence]=await Promise.all([storage.latestFor("research_reserved","source_id",id),storage.latestFor("research_finished","source_id",id),storage.latestFor("collected_evidence","source_id",id)]);
  const ready=await dueAt(storage,id,last),metadata=Object.hasOwn(DISCOVERY,id),state=read(finish)?.state;
  const reason=state==="failed_or_discarded"?"repair_failed_collection":metadata?"discover_candidate_datasets":!evidence?"fill_observation_gap":"refresh_existing_observation";
  return {source_id:id,eligible:ready<=now,reason,metadata_only:metadata,last_attempt_ms:last&&validDate(last.ts)?Date.parse(last.ts):0,eligible_at_ms:ready};
 }));
 // Oldest eligible first is deliberate: persistent failures cannot starve other sources.
 return results.sort((a,b)=>Number(b.eligible)-Number(a.eligible)||(a.last_attempt_ms??0)-(b.last_attempt_ms??0)||a.source_id.localeCompare(b.source_id));
}
export function typedFacts(sources){
 const facts=[];
 for(const row of sources){
  const s=row.signal,c=SOURCES[row.source_id];
  if(!c||!row.enabled||!row.fresh||!row.integrity_checked||row.rejected||!s||!Array.isArray(s.points)||s.points.length<2)continue;
  const [a,b]=s.points;
  if(!Number.isFinite(Number(a.value))||!Number.isFinite(Number(b.value)))continue;
  const direction=Number(a.value)>Number(b.value)?"increased":Number(a.value)<Number(b.value)?"decreased":"unchanged";
  facts.push({source_id:row.source_id,evidence_id:row.evidence_id,metric:s.metric,geo:s.geo,unit:s.unit,latest:a,previous:b,direction,reviewed:row.reviewed,measurement_independence_verified:false});
 }
 return facts;
}
export function synthesize(facts,comparisons){
 const cross=facts.flatMap((a,i)=>facts.slice(i+1).filter(b=>a.geo===b.geo&&a.latest.period===b.latest.period&&a.previous.period===b.previous.period&&a.metric!==b.metric).map(b=>({evidence_ids:[a.evidence_id,b.evidence_id],period:a.latest.period,geo:a.geo,relationship:"coincident_observations_only",directions:[a.direction,b.direction],causal_claim:false}))).slice(0,6);
 return {facts,relationships:cross,comparison_conflicts:comparisons.filter(x=>x.state==="different_values").map(x=>({first:x.first,second:x.second})),confidence:facts.length?"observed_context_only":"insufficient_evidence",customer_demand_verified:false,authorization:"none",limitations:["Published statistics may be revised or share underlying data.","Matching trends do not establish causation.","Direct customer and competitive evidence is required before investment."]};
}
