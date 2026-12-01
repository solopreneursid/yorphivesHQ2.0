import {SOURCES,DISCOVERY} from "./catalog.mjs";
import {freshObservation} from "./organization.mjs";
import {DomainError,Conflict,acceptedReview,MAX_EVENTS,canonical,sha} from "./core.mjs";
import {researchPlan,typedFacts,synthesize} from "./quality.mjs";
import {dueAt} from "./intelligence.mjs";
const read=r=>r?JSON.parse(r.payload):null;
function point(period,value,source){
 if(typeof value==="string"&&!/^-?\d+(?:\.\d+)?$/.test(value))return null;
 if(typeof value!=="number"&&typeof value!=="string")return null;
 const n=Number(value);
 if(!Number.isFinite(n)||n<0||(source.unit==="percent"&&n>100))return null;
 return {period,value:String(n)};
}
export function normalize(sourceId,document){
 const source=SOURCES[sourceId];
 if(!Object.hasOwn(SOURCES,sourceId))throw new DomainError("unknown source");
 let points=[];
 if(source.format==="wdi"){
  if(!Array.isArray(document)||!Array.isArray(document[1])||document[1].length>5)throw new DomainError("unexpected WDI schema");
  for(const row of document[1]){
   if(row?.indicator?.id!==source.series||row.countryiso3code!==source.geo||!/^\d{4}$/.test(row.date))throw new DomainError("WDI series mismatch");
   if(row.value===null)continue;
   const p=point(row.date,row.value,source);if(!p)throw new DomainError("invalid WDI observation");points.push(p);
  }
 }else if(source.format==="bls"){
  const series=document?.Results?.series;
  if(document?.status!=="REQUEST_SUCCEEDED"||!Array.isArray(series)||series.length!==1||series[0]?.seriesID!==source.series||!Array.isArray(series[0].data)||series[0].data.length>48)throw new DomainError("unexpected BLS schema");
  for(const row of series[0].data){
   if(!/^\d{4}$/.test(row.year)||!/^M(0[1-9]|1[0-3])$/.test(row.period))throw new DomainError("invalid BLS period");
   if(row.period==="M13"||row.value==="-")continue;
   const p=point(row.year+"-"+row.period.slice(1),row.value,source);if(!p)throw new DomainError("invalid BLS observation");points.push(p);
  }
 }
 if(!points.length||new Set(points.map(p=>p.period)).size!==points.length)throw new DomainError("missing or duplicate observation periods");
 points=points.sort((a,b)=>b.period.localeCompare(a.period)).slice(0,5);
 return {series:source.series,metric:source.metric,geo:source.geo,unit:source.unit,frequency:source.frequency,publisher:source.publisher,origin:source.origin,points};
}
export function compareSignals(a,b){
 if(!a||!b||a.metric!==b.metric||a.geo!==b.geo||a.unit!==b.unit||a.frequency!==b.frequency)return {state:"not_comparable",independence_verified:false};
 if(a.publisher===b.publisher||a.origin===b.origin)return {state:"shared_lineage",independence_verified:false};
 const common=a.points.filter(p=>b.points.some(q=>q.period===p.period));
 if(!common.length)return {state:"no_overlap",independence_verified:false};
 const comparisons=common.map(p=>({period:p.period,first:p.value,second:b.points.find(q=>q.period===p.period).value}));
 return {state:comparisons.every(p=>Number(p.first)===Number(p.second))?"matching_values":"different_values",comparisons,independence_verified:false,limitation:"Distinct declared publishers and origins are not proof of independent measurement."};
}
export async function intelligenceReport(j){
 const s=j.storage,head=await s.head(),now=Date.now(),sources=[],signals=[],opportunities=[];
 if(!head)return {state:"uninitialized"};
 for(const [id,source] of Object.entries(SOURCES)){
  const policy=await s.latestFor("research_policy","source_id",id);
  const evidence=await s.latestFor("collected_evidence","source_id",id);
  const finish=await s.latestFor("research_finished","source_id",id);
  const p=read(evidence),enabled=read(policy)?.enabled===true;
  const review=evidence?await s.latestFor("review","evidence_id",evidence.event_id):null;
  const fresh=freshObservation(evidence,finish,now);
  const signal=p?.signal;
  const accepted=await acceptedReview(s,review),rejected=read(review)?.verdict==="rejected";
  const integrity_checked=!!signal&&p.source===source.url&&signal.series===source.series&&signal.geo===source.geo&&signal.unit===source.unit&&signal.frequency===source.frequency&&signal.origin===source.origin&&await sha(canonical(signal))===p.signal_sha256;
  sources.push({source_id:id,publisher:source.publisher,origin:source.origin,terms:source.terms,attribution:source.attribution,enabled,last_collection:read(finish)?.state??"not_attempted",last_reason:read(finish)?.reason??null,last_failure_type:read(finish)?.failure_type??null,evidence_id:evidence?.event_id??null,fresh,reviewed:accepted,rejected,integrity_checked,signal:signal??null});
  if(!enabled||!fresh||!integrity_checked||rejected||!signal||signal.metric!==source.metric||signal.publisher!==source.publisher)continue;
  signals.push({id,signal});
  if(signal.points.length<2)continue;
  const [latest,previous]=signal.points;
  const direction=Number(latest.value)>Number(previous.value)?"increased":Number(latest.value)<Number(previous.value)?"decreased":"unchanged";
  opportunities.push({evidence_id:evidence.event_id,source_id:id,observation:source.metric+" "+direction+" between "+previous.period+" and "+latest.period,values:[previous,latest],state:"research_question_only",question:"Does this change coincide with an underserved customer problem in a specific segment?",counterargument:"Macro indicators cannot establish customer demand, willingness to pay, or causality.",validation:"Find independent comparable data, segment-level evidence, alternatives and directly observed demand.",reviewed:accepted,verified_demand:false,authorization:"none"});
 }
 const corroboration=[];
 for(let i=0;i<signals.length;i++)for(let k=i+1;k<signals.length;k++)corroboration.push({first:signals[i].id,second:signals[k].id,...compareSignals(signals[i].signal,signals[k].signal)});
 const discovery=[];
 for(const [id,source] of Object.entries(DISCOVERY)){
  const policy=await s.latestFor("research_policy","source_id",id),finish=await s.latestFor("research_finished","source_id",id),p=read(finish),enabled=read(policy)?.enabled===true;
  const age=finish?now-Date.parse(finish.ts):Infinity;
  discovery.push({source_id:id,publisher:source.publisher,origin:source.origin,terms:source.terms,enabled,last_collection:p?.state??"not_attempted",last_reason:p?.reason??null,metadata_only:true,candidates:enabled&&p?.state==="discovered"&&age>=0&&age<=30*86400000?p.candidates:[],authorization:"none"});
 }
 const aiPolicy=await s.latest("ai_policy"),ai=await s.byKind("ai_finished",8),plan=await researchPlan(s,now,dueAt),synthesis=synthesize(typedFacts(sources),corroboration);
 const experiments=await s.byKind("experiment_result",8),learning=[];
 for(const r of experiments){
  const p=read(r),e=p.evidence_id?await s.latestFor("review","evidence_id",p.evidence_id):null;
  const usable=e?.event_id===p.review_id&&await acceptedReview(s,e);
  learning.push({result_id:r.event_id,experiment_id:p.experiment_id,threshold_met:p.threshold_met,review_current:usable,recommendation:usable?(p.threshold_met?"Investigate replication before expanding":"Reassess hypothesis before further investment"):"Reassess result evidence",independently_verified:false});
 }
 const active=await s.workers();
 const capacity=MAX_EVENTS-head.seq;
 if((await s.head())?.hash!==head.hash)throw new Conflict("journal changed during report; refresh");
 return {state:"bounded_intelligence_report",head_hash:head.hash,events:head.seq,sources,discovery,corroboration,opportunities,learning,plan,synthesis,workforce:{active_registered_workers:active.length,proposed_action:active.length?"Review workload and experiment evidence before restructuring":"Register a deterministic worker if triage workload warrants it",automatic_restructure:false},ai:{owner_enabled:read(aiPolicy)?.enabled===true,recent_results:ai.map(r=>({event_id:r.event_id,...read(r)}))},memory:{remaining_events:capacity,rollover_required:capacity<=128},production_approved:false};
}
