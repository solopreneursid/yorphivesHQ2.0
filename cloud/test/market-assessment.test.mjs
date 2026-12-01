import test from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";
import {Journal,DomainError,command} from "../core.mjs";
import {D1Storage} from "../d1.mjs";
import {marketAssessment,assessMarket,DIMENSIONS} from "../market-assessment.mjs";
import worker from "../worker.mjs";
const now=Date.parse("2026-01-10T12:00:00Z");
const date="2026-01-10";
const market=(hypothesis_id,dimension="buyer_problem",lineage="survey a",outcome="supports",observed_on=date)=>({hypothesis_id,dimension,lineage,outcome,observed_on});
const source={source:"Interview aggregate",observation:"Fixture, not market data"};
function fixture(t){const db=new DatabaseSync(":memory:");t.after(()=>db.close());db.exec(readFileSync(new URL("../schema.sql",import.meta.url),"utf8"));const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};return {j:new Journal(new D1Storage(binding)),binding};}
async function setup(j){
 await j.initialize();const e=(await j.add("evidence",source,"initial")).event;
 await j.add("review",{evidence_id:e.event_id,verdict:"accepted",rationale:"fixture"},"initial-review");
 return (await j.add("hypothesis",{title:"Fixture business hypothesis",evidence_id:e.event_id,counterargument:"Fixture counter",validation:"Fixture validation"},"h")).event;
}
async function add(j,h,key,dimension,lineage,outcome,observed_on=date,reviewed=true){
 const e=(await j.add("evidence",{...source,market:market(h.event_id,dimension,lineage,outcome,observed_on)},key)).event;
 if(reviewed)await j.add("review",{evidence_id:e.event_id,verdict:"accepted",rationale:"fixture"},key+"-review");return e;
}
test("typed market input preserves legacy record contract and rejects invalid fields or dates",async t=>{
 const {j}=fixture(t),h=await setup(j);
 assert.deepEqual(command("evidence",source),{...source,origin:"owner_supplied",verified:false});
 assert.equal(command("evidence",{...source,market:market(h.event_id,"buyer_problem","  Survey   A ")}).market.lineage,"survey a");
 for(const m of [market(h.event_id,"unknown"),market(h.event_id,"buyer_problem","a","invented"),market(h.event_id,"buyer_problem","a","supports","2026-02-30"),market(h.event_id,"buyer_problem","a","supports","2999-01-01")])assert.throws(()=>command("evidence",{...source,market:m}),DomainError);
 await assert.rejects(j.add("evidence",{...source,market:market("00000000-0000-4000-8000-000000000001")},"unknown"),DomainError);
});
test("coverage excludes stale and unreviewed observations; duplicate lineages do not create corroboration",async t=>{
 const {j}=fixture(t),h=await setup(j);
 await add(j,h,"a","buyer_problem","SURVEY A","supports");await add(j,h,"b","buyer_problem","survey a","supports");
 await add(j,h,"c","willingness_to_pay","survey b","supports","2025-01-01");
 await add(j,h,"d","distribution","survey c","supports",date,false);
 let r=(await marketAssessment(j,now)).candidates[0];assert.equal(r.covered_dimensions,1);assert.equal(r.dimensions[0].declared_supporting_origins,1);assert.equal(r.dimensions[0].state,"single_declared_origin");
 await add(j,h,"e","buyer_problem","survey b","supports");r=(await marketAssessment(j,now)).candidates[0];assert.equal(r.dimensions[0].state,"multiple_declared_origins");assert.equal(r.independence_verified,false);assert.equal(r.customer_demand_verified,false);
});
test("all dimensions only advance to validation protocol; contradictory reviewed evidence stops advancement",async t=>{
 const {j}=fixture(t),h=await setup(j);
 for(const d of DIMENSIONS)await add(j,h,d,d,"survey a","supports");
 let r=(await marketAssessment(j,now)).candidates[0];assert.equal(r.state,"review_validation_protocol");assert.equal(r.authorization,"none");
 const e=await add(j,h,"counter","buyer_problem","survey b","contradicts");r=(await marketAssessment(j,now)).candidates[0];assert.equal(r.state,"contradictory_evidence");
 await j.add("review",{evidence_id:e.event_id,verdict:"rejected",rationale:"fixture"},"reject-counter");
 r=(await marketAssessment(j,now)).candidates[0];assert.equal(r.state,"review_validation_protocol");
 await j.add("critique",{hypothesis_id:h.event_id,verdict:"reject",rationale:"fixture"},"reject-h");r=(await marketAssessment(j,now)).candidates[0];assert.equal(r.state,"rejected");
});
test("bounded scan never presents incomplete evidence as a ranked commercial decision",async t=>{
 const {j}=fixture(t),h=await setup(j);
 for(let n=0;n<33;n++)await add(j,h,"m"+n,"buyer_problem","survey a","supports",date,false);
 const r=await marketAssessment(j,now);assert.equal(r.state,"incomplete_scan");assert.equal(r.evidence_scope_truncated,true);assert.equal(r.candidates[0].state,"incomplete_scan");assert.equal(r.commercial_ranking_verified,false);
});
test("market evidence assessment is private and owner authenticated",async t=>{
 const {j,binding}=fixture(t);await setup(j);
 const env={HQ2_DB:binding,HQ2_OWNER_TOKEN:"MarketFixture2026"};
 const req=new Request("https://test.invalid/api/market/assessment");
 assert.equal((await worker.fetch(req,env)).status,401);
 const response=await worker.fetch(new Request(req.url,{headers:{Authorization:"HQ2 "+Buffer.from(env.HQ2_OWNER_TOKEN).toString("base64")}}),env);
 assert.equal(response.status,200);assert.equal((await response.json()).candidates.length,1);
});
