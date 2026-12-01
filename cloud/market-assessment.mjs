// Bounded commercial-evidence triage. Labels and outcomes are owner declarations,
// not proof of independence, demand, viability, or a mandate to invest.
import {acceptedReview,Conflict} from "./core.mjs";
export const DIMENSIONS=Object.freeze(["buyer_problem","alternatives_gap","willingness_to_pay","distribution","delivery_economics"]);
const MAX_HYPOTHESES=8,MAX_EVIDENCE=32,MAX_AGE=180*86400000;
const read=r=>JSON.parse(r.payload);
export function assessMarket(rows,now){
 const result=DIMENSIONS.map(d=>{
  const matches=rows.filter(x=>x.market.dimension===d);
  const current=matches.filter(x=>x.review_current&&Number.isFinite(Date.parse(x.market.observed_on))&&Date.parse(x.market.observed_on)<=now&&now-Date.parse(x.market.observed_on)<=MAX_AGE);
  const supporting=current.filter(x=>x.market.outcome==="supports");
  const opposing=current.filter(x=>x.market.outcome==="contradicts");
  const lineages=new Set(supporting.map(x=>x.market.lineage));
  return {dimension:d,state:opposing.length?"contradiction":lineages.size>=2?"multiple_declared_origins":lineages.size===1?"single_declared_origin":"evidence_gap",supporting_ids:supporting.map(x=>x.id),contradicting_ids:opposing.map(x=>x.id),declared_supporting_origins:lineages.size,stale_or_unreviewed:matches.length-current.length,independence_verified:false};
 });
 return {dimensions:result,covered_dimensions:result.filter(x=>x.state==="single_declared_origin"||x.state==="multiple_declared_origins").length,contradictions:result.filter(x=>x.state==="contradiction").length,independence_verified:false,customer_demand_verified:false,commercial_viability_verified:false,authorization:"none"};
}
export async function marketAssessment(j,now=Date.now()){
 const s=j.storage,head=await s.head();
 const limits={hypotheses:MAX_HYPOTHESES,evidence:MAX_EVIDENCE,observation_age_days:180};
 if(!head)return {state:"uninitialized",limits,candidates:[],authorization:"none"};
 const [hypotheses,evidence]=await Promise.all([s.byKind("hypothesis",MAX_HYPOTHESES+1),s.marketEvidence(MAX_EVIDENCE+1)]);
 const hypothesisOverflow=hypotheses.length>MAX_HYPOTHESES,evidenceOverflow=evidence.length>MAX_EVIDENCE;
 const selected=hypotheses.slice(0,MAX_HYPOTHESES),ids=new Set(selected.map(x=>x.event_id)),selectedEvidence=evidence.slice(0,MAX_EVIDENCE).filter(x=>ids.has(read(x).market?.hypothesis_id));
 const prepared=await Promise.all(selectedEvidence.map(async row=>{
  const p=read(row),review=await s.latestFor("review","evidence_id",row.event_id);
  return {id:row.event_id,market:p.market,review_current:await acceptedReview(s,review)};
 }));
 const candidates=await Promise.all(selected.map(async row=>{
  const p=read(row),[review,critique]=await Promise.all([s.latestFor("review","evidence_id",p.evidence_id),s.latestFor("critique","hypothesis_id",row.event_id)]);
  const current=review?.event_id===p.review_id&&await acceptedReview(s,review);
  const verdict=critique?read(critique).verdict:null;
  const assessment=assessMarket(prepared.filter(x=>x.market.hypothesis_id===row.event_id),now);
  const state=verdict==="reject"?"rejected":!current?"review_required":assessment.contradictions?"contradictory_evidence":evidenceOverflow?"incomplete_scan":verdict==="revise"?"revision_required":assessment.covered_dimensions===DIMENSIONS.length?"review_validation_protocol":"collect_missing_evidence";
  return {hypothesis_id:row.event_id,title:p.title,state,primary_review_current:current,verdict,...assessment};
 }));
 // No commercial scores or global rankings are inferred from declared evidence.
 // Prefer documented validation-ready cases; keep contradictory/stale cases explicit.
 const order={review_validation_protocol:0,collect_missing_evidence:1,revision_required:2,contradictory_evidence:3,review_required:4,rejected:5,incomplete_scan:6};
 if(!evidenceOverflow)candidates.sort((a,b)=>order[a.state]-order[b.state]||b.covered_dimensions-a.covered_dimensions||a.hypothesis_id.localeCompare(b.hypothesis_id));
 if((await s.head())?.hash!==head.hash)throw new Conflict("journal changed during market assessment; refresh");
 return {state:evidenceOverflow?"incomplete_scan":"bounded_validation_queue",head_hash:head.hash,limits,hypothesis_scope_truncated:hypothesisOverflow,evidence_scope_truncated:evidenceOverflow,priority_basis:"reviewed_declared_evidence_coverage_not_commercial_attractiveness",candidates,authorization:"none",commercial_ranking_verified:false};
}
