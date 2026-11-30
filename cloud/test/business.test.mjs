import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {DatabaseSync} from "node:sqlite";
import {D1Storage} from "../d1.mjs";
import {Journal,DomainError,Conflict} from "../core.mjs";
import {business,project,reconcile} from "../business.mjs";
const schema=readFileSync(new URL("../schema.sql",import.meta.url),"utf8");
async function fixture(t){
 const db=new DatabaseSync(":memory:");t.after(()=>db.close());db.exec(schema);
 const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
 const j=new Journal(new D1Storage(binding));await j.initialize();return j;
}
async function accepted(j,k){
 const id=(await j.add("evidence",{source:"fixture",observation:"fixture"},k)).event.event_id;
 await j.add("review",{evidence_id:id,verdict:"accepted",rationale:"fixture"},k+"-review");return id;
}
async function hypothesis(j,e){return (await j.add("hypothesis",{title:"fixture",evidence_id:e,counterargument:"unknown",validation:"test"},"h")).event.event_id;}
test("integer financial projections and receipt-linked cash",async t=>{
 const j=await fixture(t),e=await accepted(j,"e"),h=await hypothesis(j,e);
 const assumptions={monthly_units:100,price_paise:1000,variable_cost_paise:200,monthly_fixed_paise:5000,startup_paise:10000,opening_cash_paise:20000,months:2};
 assert.equal(project(assumptions).ending_cash_paise,160000);
 const p=await business(j,"projection",{hypothesis_id:h,assumptions,evidence_id:e},"p");
 assert.equal(JSON.parse(p.event.payload).forecast_verified,false);
 const cash={direction:"in",amount_paise:200,reference:"receipt-1",evidence_id:e};
 await business(j,"cash_entry",cash,"c");
 assert.equal((await business(j,"cash_entry",cash,"c")).created,false);
 await assert.rejects(business(j,"cash_entry",cash,"c2"),DomainError);
 await assert.rejects(business(j,"cash_entry",{...cash,amount_paise:3},"c"),Conflict);
});
test("experiment result requires later reviewed evidence and immutable result",async t=>{
 const j=await fixture(t),e=await accepted(j,"e"),h=await hypothesis(j,e);
 const p=(await business(j,"experiment",{hypothesis_id:h,metric:"count",direction:"at_least",threshold:4,protocol:"test"},"p")).event.event_id;
 const result={experiment_id:p,observed:5,evidence_id:e,limitations:"fixture"};
 await assert.rejects(business(j,"experiment_result",result,"r"),DomainError);
 result.evidence_id=await accepted(j,"later");
 const r=await business(j,"experiment_result",result,"r");assert.equal(JSON.parse(r.event.payload).threshold_met,true);
 await assert.rejects(business(j,"experiment_result",result,"r2"),DomainError);
});
test("worker pause and exact reduction rollback affect routing",async t=>{
 const j=await fixture(t),w=(await j.add("worker",{name:"fixture",role:"triage"},"w")).event.event_id;
 const r=(await business(j,"worker_reduction",{worker_id:w,rationale:"fixture"},"r")).event.event_id;
 assert.equal((await j.storage.workers()).length,0);
 await business(j,"worker_rollback",{reduction_id:r,rationale:"restore"},"b");
 assert.equal((await j.storage.workers()).length,1);
 await assert.rejects(business(j,"worker_rollback",{reduction_id:r,rationale:"again"},"b2"),DomainError);
});
test("evolution candidate has no execution authority",async t=>{
 const j=await fixture(t),e=await accepted(j,"e");
 const r=await business(j,"evolution_candidate",{component:"runtime",artifact_sha256:"a".repeat(64),rationale:"fixture",evidence_id:e},"c");
 assert.equal(JSON.parse(r.event.payload).execution_authorized,false);
});

test("owner statement comparison matches references, amounts, direction and active review",async t=>{
 const j=await fixture(t),e=await accepted(j,"e");
 const entry={direction:"in",amount_paise:200,reference:"receipt-1",evidence_id:e};
 await business(j,"cash_entry",entry,"cash");
 const head=await j.storage.head(),raw={head_hash:head.hash,from_seq:1,to_seq:head.seq,statement:[{reference:"receipt-1",direction:"in",amount_paise:200}]};
 const report=await reconcile(j,raw);
 assert.equal(report.exact_match,true);assert.equal(report.bank_verified,false);assert.equal(report.recorded,false);
 const mismatch=await reconcile(j,{...raw,statement:[{reference:"receipt-1",direction:"out",amount_paise:200}]});
 assert.equal(mismatch.exact_match,false);assert.equal(mismatch.mismatched.length,1);assert.equal(mismatch.difference_paise,400);
 await assert.rejects(reconcile(j,{...raw,statement:[...raw.statement,...raw.statement]}),DomainError);
 await j.add("review",{evidence_id:e,verdict:"rejected",rationale:"reassessment"},"revoke");
 await assert.rejects(reconcile(j,raw),Conflict);
 const next=await j.storage.head(),invalid=await reconcile(j,{...raw,head_hash:next.hash,to_seq:next.seq});
 assert.equal(invalid.exact_match,false);assert.deepEqual(invalid.review_invalid,["receipt-1"]);
});
