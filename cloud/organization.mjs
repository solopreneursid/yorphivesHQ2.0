// Deterministic specialists share the existing journal. No external calls, inferred demand or execution authority.
import {SOURCES} from "./catalog.mjs";
export const SPECIALISTS=Object.freeze([
 ["market","Market researcher"],["technology","Technology researcher"],["opportunity","Opportunity analyst"],["competition","Competitive analyst"],["finance","Financial analyst"],["critic","Strategic critic"],["experiment","Experiment designer"],["risk","Risk analyst"],["evolution","Evolution engineer"],["memory","Knowledge manager"]
]);
const read=r=>r?JSON.parse(r.payload):null;
const DAY=86400000;
export function freshObservation(evidence,finished,now){
 const p=read(evidence),f=read(finished);
 if(!p||!p.signal||!p.signal_sha256)return false;
 const ts=f?.state==="duplicate"&&f.evidence_id===evidence.event_id&&f.signal_sha256===p.signal_sha256?finished.ts:p.retrieved_at;
 const age=now-Date.parse(ts);return Number.isFinite(age)&&age>=0&&age<=30*DAY;
}
export async function buildBriefing(storage,head,now,reviewAccepted){
 const sources=await Promise.all(Object.entries(SOURCES).map(async ([id,src])=>{
  const [policy,evidence,finished]=await Promise.all([storage.latestFor("research_policy","source_id",id),storage.latestFor("collected_evidence","source_id",id),storage.latestFor("research_finished","source_id",id)]);
  const p=read(evidence),f=read(finished),enabled=read(policy)?.enabled===true,valid=enabled&&freshObservation(evidence,finished,now)&&p.source===src.url&&p.signal.series===src.series&&p.signal.geo===src.geo&&p.signal.unit===src.unit&&p.signal.publisher===src.publisher;
  const review=valid?await storage.latestFor("review","evidence_id",evidence.event_id):null;
  return {id,enabled,valid,evidence,finish:finished,state:f?.state??"not_attempted",signal:valid?p.signal:null,reviewed:valid&&await reviewAccepted(storage,review)};
 }));
 const [cash,experiment,candidate,ai]=await Promise.all([storage.latest("cash_entry"),storage.latest("experiment_result"),storage.latest("evolution_candidate"),storage.latest("ai_policy")]);
 const ep=read(experiment),er=ep?.evidence_id?await storage.latestFor("review","evidence_id",ep.evidence_id):null;
 const outcomeCurrent=!!ep&&er?.event_id===ep.review_id&&await reviewAccepted(storage,er);
 const learning=outcomeCurrent?(ep.threshold_met?"Recorded threshold met; replicate before expanding.":"Recorded threshold missed; reassess the hypothesis before investing.") :experiment?"Experimental outcome needs a current supporting review.":"No experimental result recorded.";
 const enabled=sources.filter(x=>x.enabled),valid=sources.filter(x=>x.valid),failed=enabled.filter(x=>x.state==="failed_or_discarded"),tech=valid.filter(x=>["worldbank-internet","worldbank-broadband","worldbank-secure-servers"].includes(x.id));
 const roles=[],priorities=[],opportunities=[];
 const role=(id,state,summary,refs=[])=>roles.push({id,state,summary,refs:refs.filter(Boolean).slice(0,5)});
 const priority=(id,title,detail,refs=[])=>priorities.push({id,title,detail,refs:refs.filter(Boolean).slice(0,5)});
 role("market","completed",enabled.length+" authorized sources; "+valid.length+" with fresh validated observations.",enabled.map(x=>x.finish?.event_id??x.evidence?.event_id));
 role("technology",tech.length?"completed":"waiting","Digital-infrastructure observations: "+tech.length+". Technology product and competitive evidence not established.",tech.map(x=>x.evidence.event_id));
 for(const x of valid){
  const [latest,older]=x.signal.points??[];if(!latest||!older)continue;
  const direction=Number(latest.value)>Number(older.value)?"rose":Number(latest.value)<Number(older.value)?"fell":"was unchanged";
  const question={
   "worldbank-internet":"Which customer segments still lack useful or accessible digital services?",
   "worldbank-gdp":"Which specific buyer segments have changing needs that existing suppliers do not meet?",
   "worldbank-broadband":"Which connectivity-constrained workflows would benefit from lower-bandwidth or offline-first tools?",
   "worldbank-secure-servers":"Which underserved organizations face measurable barriers to securely operating online?",
   "bls-us-unemployment":"Which job-search or employer workflows have measurable unmet needs in the United States?"
  }[x.id];
  if(!question)continue;
  opportunities.push({source_id:x.id,evidence_id:x.evidence.event_id,observation:x.signal.metric+" "+direction+" from "+older.period+" to "+latest.period,question,evidence_checks:x.reviewed?3:2,checks_possible:5,reviewed:x.reviewed,demand_verified:false,validation:"Find comparable independent data, a narrowly defined buyer, existing alternatives and direct evidence of unmet need; test willingness to pay before investment."});
 }
 opportunities.sort((a,b)=>b.evidence_checks-a.evidence_checks||a.source_id.localeCompare(b.source_id));
 role("opportunity",opportunities.length?"completed":"waiting",opportunities.length+" research questions; no verified demand or investment recommendation.",opportunities.map(x=>x.evidence_id));
 role("competition","waiting","No verified competitor or segment-specific research pipeline is available; no competitive advantage claimed.");
 role("finance",cash?"completed":"waiting",cash?"Cash records exist; commercial viability and bank balances remain unverified.":"No recorded cash movements; profitability cannot be inferred.",[cash?.event_id]);
 role("critic","completed",valid.length?"Macro observations cannot establish causation, market demand or willingness to pay. Independent corroboration is still required.":"No fresh validated observations; strategic conclusions are premature.",valid.map(x=>x.evidence.event_id));
 role("experiment",opportunities.length||experiment?"completed":"waiting",experiment?learning:opportunities.length?"Desk-research validation sequence prepared; no external experiment executed.":"No evidence-bound question or experimental result yet.",[...opportunities.map(x=>x.evidence_id),experiment?.event_id]);
 role("risk","completed","External execution and spending authority remain disabled; managed inference requires separate authorization and deployment controls.",[ai?.event_id]);
 role("evolution",failed.length||candidate?"completed":"waiting",failed.length?"Investigate source transport and response diagnostics before changing adapters. This is a repair recommendation, not a validated deployment.":candidate?"An evolution candidate exists; independent release gates still required.":"No new repair evidence or evolution candidate.",[...failed.map(x=>x.finish?.event_id),candidate?.event_id]);
 role("memory","completed","Journal contains "+head.seq+" immutable records in "+(head.seq>16384?"two segments":"the original segment")+". No historical records are deleted.");
 if(failed.length)priority("repair","Resolve research acquisition failures","Inspect safe failure diagnostics; retry within the bounded source quota.",failed.map(x=>x.finish?.event_id));
 if(!valid.length)priority("collect","Collect first validated public observations","No strategic recommendation is supported yet.");
 if(opportunities.length)priority("validate","Investigate the strongest research questions","Ranked by evidence checks, not by commercial attractiveness. Direct customer evidence is missing.",opportunities.map(x=>x.evidence_id));
 if(experiment)priority("learning","Review the experimental outcome",learning,[experiment.event_id]);
 if(!read(ai)?.enabled)priority("ai","Keep AI activation separate","Managed inference requires explicit opt-in and a verified cost policy.");
 if(head.seq>=16000&&head.seq<=16384)priority("memory","Journal continuation approaching","The next immutable segment continues the existing hash chain; monitor verified backups.");
 if(head.seq>=32384)priority("memory","Journal capacity nearing its next hard limit","A further continuation migration and recovery test are required.");
 // Select the next lead from actual evidence gaps and reviewed outcomes; permissions stay fixed.
 const lead=failed.length?"evolution":!valid.length?"market":experiment&&outcomeCurrent?"experiment":opportunities.some(o=>!o.reviewed)?"critic":opportunities.length?"opportunity":"market";
 const coordination={lead,on_demand:roles.filter(r=>r.state==="waiting").map(r=>r.id),reason:failed.length?"source_failure":!valid.length?"missing_evidence":experiment&&outcomeCurrent?"reviewed_experiment_outcome":opportunities.some(o=>!o.reviewed)?"evidence_review_needed":"research_validation",authorization:"none"};
 return {version:1,coordination,basis_seq:head.seq,basis_hash:head.hash,mode:"deterministic_specialist_analysis",roles,priorities,opportunities,authorization:"none",external_spend_paise:0};
}
