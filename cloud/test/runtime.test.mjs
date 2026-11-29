import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {DatabaseSync} from "node:sqlite";
import {D1Storage} from "../d1.mjs";
import {Journal,verify,DomainError,Conflict,ZERO} from "../core.mjs";
import worker from "../worker.mjs";
const schema=readFileSync(new URL("../schema.sql",import.meta.url),"utf8");
function fixture(){
 const db=new DatabaseSync(":memory:");db.exec(schema);
 const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
 // node:sqlite returns null-prototype objects, as opposed to D1 JSON objects; canonical copies row fields.
 return {db,binding,j:new Journal(new D1Storage(binding))};
}
test("genesis, idempotency and immutable chain",async()=>{
 const {db,j}=fixture();await j.initialize();assert.equal((await j.initialize()).created,false);
 const a=await j.add("evidence",{source:"fixture",observation:"public test text"},"e");
 assert.equal((await j.add("evidence",{source:"fixture",observation:"public test text"},"e")).created,false);
 await assert.rejects(j.add("evidence",{source:"fixture",observation:"changed"},"e"),Conflict);
 const page=await j.exportPage(0,32);assert.equal((await verify(page.rows)).events,2);
 assert.throws(()=>db.exec("DELETE FROM hq2_events_v4"));assert.throws(()=>db.exec("UPDATE hq2_events_v4 SET actor='x'"));
 assert.equal(a.event.seq,2);db.close();
});
test("concurrent writes cannot fork",async()=>{
 const {db,j}=fixture();await j.initialize();
 const result=await Promise.allSettled([j.add("evidence",{source:"a",observation:"a"},"a"),j.add("evidence",{source:"b",observation:"b"},"b")]);
 assert.equal(result.filter(x=>x.status==="fulfilled").length,1);assert.equal((await j.exportPage(0,32)).proof.events,2);db.close();
});
test("review gate and hypothesis pinning",async()=>{
 const {db,j}=fixture();await j.initialize();
 const e=(await j.add("evidence",{source:"fixture",observation:"test"},"e")).event.event_id;
 const p={title:"hypothesis",evidence_id:e,counterargument:"uncertain",validation:"test"};
 await assert.rejects(j.add("hypothesis",p,"h"),DomainError);
 const r=(await j.add("review",{evidence_id:e,verdict:"accepted",rationale:"fixture"},"r")).event.event_id;
 const h=await j.add("hypothesis",p,"h");assert.equal(JSON.parse(h.event.payload).review_id,r);
 assert.equal((await j.add("hypothesis",p,"h")).created,false);
 await j.add("review",{evidence_id:e,verdict:"rejected",rationale:"reassessment"},"r2");
 await assert.rejects(j.add("hypothesis",p,"h2"),DomainError);db.close();
});
test("opt-in bounded scheduling with stable slot and worker routing",async()=>{
 const {db,j}=fixture();await j.initialize();assert.equal((await j.tick(3600000)).state,"disabled");
 await j.add("worker",{name:"fixture",role:"triage"},"w");
 await j.add("evidence",{source:"fixture",observation:"test"},"e");
 await j.add("schedule",{enabled:true},"s");
 const r=await j.tick(3600000);assert.equal(r.actions,1);assert.ok(r.worker_id);
 assert.equal((await j.tick(3600000)).state,"duplicate");
 await j.add("schedule",{enabled:false},"s2");assert.equal((await j.tick(7200000)).state,"disabled");db.close();
});
test("page verification detects tampering and links pages",async()=>{
 const {db,j}=fixture();await j.initialize();await j.add("evidence",{source:"fixture",observation:"test"},"e");
 const first=await j.exportPage(0,1),second=await j.exportPage(1,1);
 assert.equal(second.previous_hash,first.proof.head_hash);
 await assert.rejects(verify([{...second.rows[0],actor:"changed"}],first.proof.head_hash,2),DomainError);db.close();
});
test("HTTP fail closed and owner-only data",async()=>{
 const {db,binding}=fixture(),token="a".repeat(43),env={HQ2_DB:binding,HQ2_OWNER_TOKEN:token};
 const request=(path,opts={})=>new Request("https://hq.example"+path,opts);
 assert.equal((await worker.fetch(request("/api/status"),env)).status,401);
 assert.equal((await worker.fetch(request("/api/status",{headers:{authorization:"Bearer "+token}}),{})).status,401);
 const auth={authorization:"Bearer "+token};
 assert.equal((await worker.fetch(request("/api/init",{method:"POST",headers:auth}),env)).status,200);
 assert.equal((await worker.fetch(request("/api/status",{headers:auth}),env)).status,200);
 assert.equal((await worker.fetch(request("/api/status",{headers:{...auth,origin:"https://bad.example"}}),env)).status,403);
 assert.equal((await worker.fetch(request("/api/record",{method:"POST",headers:{...auth,"content-type":"application/json"},body:" ".repeat(8193)}),env)).status,400);
 await worker.scheduled({scheduledTime:3600000},env);
 assert.equal(db.prepare("SELECT count(*) n FROM hq2_events_v4").get().n,1);db.close();
});
