import {acceptedReview,Conflict} from "./core.mjs";
const shape=r=>({seq:r.seq,event_id:r.event_id,kind:r.kind,actor:r.actor,ts:r.ts,payload:JSON.parse(r.payload)});
export async function founderRecords(j){
 const s=j.storage,head=await s.head();if(!head)return {recent:[],evidence:[],strategy:[],finance:[],workforce:[],cash:{in_paise:0,out_paise:0}};
 const recent=(await s.rows(Math.max(0,head.seq-12),12)).reverse().map(shape);
 const evidence=[];
 for(const r of await s.recentEvidence(12)){
  const review=await s.latestFor("review","evidence_id",r.event_id),accepted=await acceptedReview(s,review);
  evidence.push({...shape(r),review_state:accepted?"accepted":review&&JSON.parse(review.payload).verdict==="rejected"?"rejected":"unreviewed"});
 }
 const group=async kinds=>(await Promise.all(kinds.map(k=>s.byKind(k,8)))).flat().sort((a,b)=>b.seq-a.seq).slice(0,12).map(shape);
 const [strategy,finance,workforce,cashRows]=await Promise.all([group(["hypothesis","critique","experiment","experiment_result"]),group(["projection","cash_entry"]),group(["worker","worker_reduction","worker_rollback","lesson","evolution_candidate"]),s.byKind("cash_entry",128)]);
 const cash={in_paise:0,out_paise:0};for(const r of cashRows){const i=JSON.parse(r.payload).input;cash[i.direction+"_paise"]+=i.amount_paise;}
 if((await s.head())?.hash!==head.hash)throw new Conflict("journal changed during report; refresh");
 return {recent,evidence,strategy,finance,workforce,cash,head_hash:head.hash};
}
