// Bounded record-only financial, experimental and adaptive governance.
import {DomainError,Conflict,exact,ref,str,acceptedReview,canonical,sha} from "./core.mjs";
const data=r=>JSON.parse(r.payload);
const number=(n,min,max)=>{if(!Number.isSafeInteger(n)||n<min||n>max)throw new DomainError("invalid integer");return n;};
const hash=v=>{if(typeof v!=="string"||!/^[a-f0-9]{64}$/.test(v))throw new DomainError("invalid SHA-256");return v;};
async function recordOf(s,id,kind){
 const r=await s.byId(ref(id));if(r?.kind!==kind)throw new DomainError("unknown "+kind);return r;
}
async function reviewed(s,id){
 const e=await s.byId(ref(id)),r=await s.latestFor("review","evidence_id",id);
 if(!e||!["evidence","collected_evidence"].includes(e.kind)||!await acceptedReview(s,r))throw new DomainError("current reviewed evidence required");
 return {evidence_id:id,review_id:r.event_id};
}
async function hypothesis(s,id){
 const h=await recordOf(s,id,"hypothesis"),p=data(h),r=await s.latestFor("review","evidence_id",p.evidence_id);
 if(r?.event_id!==p.review_id||!await acceptedReview(s,r))throw new DomainError("hypothesis evidence changed");
 const c=await s.latestFor("critique","hypothesis_id",id);if(c&&data(c).verdict==="reject")throw new DomainError("rejected hypothesis");
 return h;
}
export function project(p){
 exact(p,["monthly_units","price_paise","variable_cost_paise","monthly_fixed_paise","startup_paise","opening_cash_paise","months"]);
 const units=number(p.monthly_units,0,1000000),price=number(p.price_paise,0,100000000),variable=number(p.variable_cost_paise,0,100000000),fixed=number(p.monthly_fixed_paise,0,1000000000000),startup=number(p.startup_paise,0,1000000000000),opening=number(p.opening_cash_paise,0,1000000000000),months=number(p.months,1,36);
 const revenue=units*price,cost=units*variable+fixed,net=revenue-cost;
 const ending=opening-startup+months*net;if(!Number.isSafeInteger(ending))throw new DomainError("projection overflow");
 return {monthly_revenue_paise:revenue,monthly_cost_paise:cost,monthly_net_paise:net,ending_cash_paise:ending,break_even_units:price>variable?Math.ceil(fixed/(price-variable)):fixed===0?0:null,forecast_verified:false};
}
export async function business(j,kind,raw,key){
 const s=j.storage,head=await s.head();if(!head)throw new DomainError("initialize first");
 if(typeof key!=="string"||!key.trim()||key.length>128||key!==key.trim())throw new DomainError("invalid key");
 const old=await s.byKey(key);
 if(old){const p=data(old);if(old.kind!==kind||old.actor!=="owner"||canonical(p.input)!==canonical(raw))throw new Conflict("key reused");return {created:false,event:old};}
 let computed;
 switch(kind){
 case "projection":{
  exact(raw,["hypothesis_id","assumptions","evidence_id"]);
  await hypothesis(s,raw.hypothesis_id);
  computed={...project(raw.assumptions),...await reviewed(s,raw.evidence_id)};break;
 }
 case "cash_entry":{
  exact(raw,["direction","amount_paise","reference","evidence_id"]);
  if(!["in","out"].includes(raw.direction))throw new DomainError("invalid direction");
  number(raw.amount_paise,1,1000000000000);if(str(raw.reference,120)!==raw.reference)throw new DomainError("transaction reference must not have surrounding whitespace");
  // One evidence receipt per direction/reference pair is insufficient for bank verification.
  const prior=await s.byKind("cash_entry",128);
  if(prior.length>=128||prior.some(r=>data(r).input.reference.trim()===raw.reference))throw new DomainError("duplicate reference or cash capacity");
  computed={...await reviewed(s,raw.evidence_id),bank_reconciled:false};break;
 }
 case "experiment":{
  exact(raw,["hypothesis_id","metric","direction","threshold","protocol"]);
  await hypothesis(s,raw.hypothesis_id);
  str(raw.metric,120);str(raw.protocol,1000);
  if(!["at_least","at_most"].includes(raw.direction))throw new DomainError("invalid threshold direction");
  number(raw.threshold,-1000000000000,1000000000000);
  computed={independently_verified:false};break;
 }
 case "experiment_result":{
  exact(raw,["experiment_id","observed","evidence_id","limitations"]);
  const plan=await recordOf(s,raw.experiment_id,"experiment"),p=data(plan).input;
  await hypothesis(s,p.hypothesis_id);
  if(await s.latestFor("experiment_result","experiment_id",raw.experiment_id))throw new DomainError("result already recorded");
  const evidence=await s.byId(ref(raw.evidence_id));if(!evidence||evidence.seq<=plan.seq)throw new DomainError("new result evidence required");
  number(raw.observed,-1000000000000,1000000000000);str(raw.limitations,1000);
  computed={experiment_id:raw.experiment_id,...await reviewed(s,raw.evidence_id),threshold_met:p.direction==="at_least"?raw.observed>=p.threshold:raw.observed<=p.threshold,independently_verified:false};break;
 }
 case "worker_reduction":{
  exact(raw,["worker_id","rationale"]);
  await recordOf(s,raw.worker_id,"worker");str(raw.rationale,1000);
  const last=await s.latestFor("worker_reduction","worker_id",raw.worker_id);
  if(last&&!await s.latestFor("worker_rollback","reduction_id",last.event_id))throw new DomainError("worker already paused");
  computed={worker_id:raw.worker_id,active:false,authorization:"explicit_owner"};break;
 }
 case "worker_rollback":{
  exact(raw,["reduction_id","rationale"]);
  const r=await recordOf(s,raw.reduction_id,"worker_reduction"),p=data(r);
  if((await s.latestFor("worker_reduction","worker_id",p.worker_id))?.event_id!==r.event_id||await s.latestFor("worker_rollback","reduction_id",r.event_id))throw new DomainError("stale or already restored");
  str(raw.rationale,1000);computed={worker_id:p.worker_id,reduction_id:r.event_id,active:true,authorization:"explicit_owner"};break;
 }
 case "evolution_candidate":{
  exact(raw,["component","artifact_sha256","rationale","evidence_id"]);
  str(raw.component,120);hash(raw.artifact_sha256);str(raw.rationale,1000);
  computed={...await reviewed(s,raw.evidence_id),state:"candidate_only",execution_authorized:false};break;
 }
 default:throw new DomainError("unsupported business operation");
 }
 return j.record(kind,{input:raw,...computed,authorization:computed.authorization??"none"},key,"owner",head.hash);
}

// Comparison of a founder-supplied statement, not a bank attestation.
export async function reconcile(j,raw){
 exact(raw,["head_hash","from_seq","to_seq","statement"]);
 const s=j.storage,head=await s.head();
 if(!head||hash(raw.head_hash)!==head.hash)throw new Conflict("journal head changed; refresh");
 const from=number(raw.from_seq,1,head.seq),to=number(raw.to_seq,from,head.seq);
 if(!Array.isArray(raw.statement)||raw.statement.length>128)throw new DomainError("statement exceeds 128 entries");
 const expected=new Map();
 for(const item of raw.statement){
  exact(item,["reference","direction","amount_paise"]);
  const reference=str(item.reference,120);
  if(reference!==item.reference||expected.has(reference)||!["in","out"].includes(item.direction))throw new DomainError("invalid or duplicate statement reference");
  number(item.amount_paise,1,1000000000000);expected.set(reference,item);
 }
 const cash=await s.byKind("cash_entry",128),matched=[],mismatched=[],ledger_only=[],review_invalid=[];
 let ledger_net=0,statement_net=0;
 for(const item of expected.values())statement_net+=(item.direction==="in"?1:-1)*item.amount_paise;
 for(const row of cash){
  if(row.seq<from||row.seq>to)continue;
  const p=data(row),item=p.input;
  ledger_net+=(item.direction==="in"?1:-1)*item.amount_paise;
  const review=await s.latestFor("review","evidence_id",p.evidence_id);
  if(review?.event_id!==p.review_id||!await acceptedReview(s,review))review_invalid.push(item.reference);
  const actual=expected.get(item.reference);
  if(!actual)ledger_only.push(item.reference);
  else{
   expected.delete(item.reference);
   if(actual.direction===item.direction&&actual.amount_paise===item.amount_paise)matched.push(item.reference);
   else mismatched.push({reference:item.reference,ledger_direction:item.direction,ledger_amount_paise:item.amount_paise,statement_direction:actual.direction,statement_amount_paise:actual.amount_paise});
  }
 }
 const statement_only=[...expected.keys()];
 if((await s.head())?.hash!==head.hash)throw new Conflict("journal changed during comparison");
 return {head_hash:head.hash,scope:{from_seq:from,to_seq:to},statement_sha256:await sha(canonical(raw.statement)),ledger_net_paise:ledger_net,statement_net_paise:statement_net,difference_paise:ledger_net-statement_net,matched,mismatched,ledger_only,statement_only,review_invalid,exact_match:mismatched.length===0&&ledger_only.length===0&&statement_only.length===0&&review_invalid.length===0,statement_origin:"owner_supplied",bank_verified:false,recorded:false};
}
