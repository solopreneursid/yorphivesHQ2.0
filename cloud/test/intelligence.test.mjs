import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {DatabaseSync} from "node:sqlite";
import {D1Storage} from "../d1.mjs";
import {Journal,DomainError} from "../core.mjs";
import {Intelligence,WorkersAIProvider} from "../intelligence.mjs";
import {MODEL,SOURCES} from "../catalog.mjs";
const schema=readFileSync(new URL("../schema.sql",import.meta.url),"utf8");
async function fixture(){
 const db=new DatabaseSync(":memory:");db.exec(schema);
 const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
 const j=new Journal(new D1Storage(binding));await j.initialize();return {db,j};
}
const id="worldbank-internet",body='[{"page":1},[{"indicator":{"id":"IT.NET.USER.ZS","value":"Public market research excerpt"},"countryiso3code":"WLD","date":"2024","value":67},{"indicator":{"id":"IT.NET.USER.ZS"},"countryiso3code":"WLD","date":"2023","value":65}]]';
const response=()=>new Response(body,{headers:{"content-type":"application/json"}});
const opts={researchEnabled:true,aiEnabled:true,costApproved:true};
test("disabled gates and fixed URL restriction",async()=>{
 const {db,j}=await fixture();let calls=0;
 const i=new Intelligence(j,{fetcher:async()=>{calls++;return response();}});
 await assert.rejects(i.collect(id,"request-0000000001"),DomainError);
 await assert.rejects(new Intelligence(j,{...opts,fetcher:async()=>response()}).collect("https://127.0.0.1","request-0000000001"),DomainError);
 assert.equal(calls,0);db.close();
});
test("public collection and cooldown",async()=>{
 const {db,j}=await fixture();await j.add("research_policy",{source_id:id,enabled:true},"on");
 const i=new Intelligence(j,{...opts,fetcher:async(url,options)=>{assert.equal(url,SOURCES[id].url);assert.equal(options.redirect,"manual");return response();}});
 const r=await i.collect(id,"request-0000000001");assert.equal(r.state,"collected");
 await j.add("review",{evidence_id:r.evidence_id,verdict:"accepted",rationale:"fixture"},"review");
 await assert.rejects(i.collect(id,"request-0000000002"),DomainError);db.close();
});
test("revocation during collection discards result",async()=>{
 const {db,j}=await fixture();await j.add("research_policy",{source_id:id,enabled:true},"on");
 const i=new Intelligence(j,{...opts,fetcher:async()=>{await j.add("research_policy",{source_id:id,enabled:false},"off");return response();}});
 assert.equal((await i.collect(id,"request-0000000001")).state,"failed_or_discarded");
 assert.equal(await j.storage.count("collected_evidence"),0);assert.equal(await j.storage.count("research_reserved"),1);db.close();
});
test("qualification, public-only AI and daily budget",async()=>{
 const {db,j}=await fixture();await j.add("research_policy",{source_id:id,enabled:true},"research-on");await j.add("ai_policy",{enabled:true},"ai-on");
 const answers=["43","18","UNKNOWN",JSON.stringify({quote:"Public market research excerpt",hypothesis:"fixture",counterargument:"not verified",validation:"fixture"})];
 const provider=new WorkersAIProvider({async run(model,input){assert.equal(model,MODEL);assert.equal(input.max_tokens,256);assert.ok(answers.length);return {response:answers.shift()};}});
 const i=new Intelligence(j,{...opts,fetcher:async()=>response(),provider});
 const privateId=(await j.add("evidence",{source:"private",observation:"private fixture"},"private")).event.event_id;
 await assert.rejects(i.infer("draft",privateId,"request-0000000000"),DomainError);
 for(const [index,c] of ["arithmetic","extraction","unknown"].entries())assert.equal((await i.infer("qualification",c,"qualification-00000"+index)).passed,true);
 await assert.rejects(i.infer("draft",privateId,"request-0000000000"),DomainError);
 const e=await i.collect(id,"request-0000000001");await j.add("review",{evidence_id:e.evidence_id,verdict:"accepted",rationale:"fixture"},"review");
 const d=await i.infer("draft",e.evidence_id,"request-0000000002");assert.equal(d.state,"draft_recorded");assert.equal(d.verified,false);
 assert.equal((await i.infer("draft",e.evidence_id,"request-0000000003")).state,"duplicate");
 await assert.rejects(i.infer("qualification","arithmetic","request-0000000004"),DomainError);
 assert.equal(await j.storage.count("ai_reserved"),4);db.close();
});

test("scheduled AI qualifies incrementally then creates reviewed public drafts only",async()=>{
 const {db,j}=await fixture();await j.add("research_policy",{source_id:id,enabled:true},"source");
 await j.add("ai_policy",{enabled:true},"ai");
 const answers=["43","18","UNKNOWN",JSON.stringify({quote:"Public market research excerpt",hypothesis:"fixture",counterargument:"unknown",validation:"test"})];
 const i=new Intelligence(j,{...opts,fetcher:async()=>response(),provider:{async complete(){return answers.shift();}}});
 const e=await i.collect(id,"request-0000000001");
 const slot=Math.floor(Date.now()/3600000)*3600000;
 for(let n=0;n<3;n++)assert.equal((await i.aiCycle(slot+n*3600000)).passed,true);
 assert.equal((await i.aiCycle(slot+3*3600000)).state,"no_reviewed_candidate");
 await j.add("review",{evidence_id:e.evidence_id,verdict:"accepted",rationale:"fixture"},"r");
 assert.equal((await i.aiCycle(slot+3*3600000)).state,"draft_recorded");
 assert.equal((await i.aiCycle(slot+4*3600000)).state,"no_reviewed_candidate");
 assert.equal(await j.storage.count("ai_reserved"),4);db.close();
});

test("a malformed success response is not stored as research evidence",async()=>{
 const {db,j}=await fixture();await j.add("research_policy",{source_id:id,enabled:true},"on");
 const i=new Intelligence(j,{...opts,fetcher:async()=>new Response('{"error":"unavailable"}',{headers:{"content-type":"application/json"}})});
 const result=await i.collect(id,"request-0000000001");
 assert.equal(result.state,"failed_or_discarded");assert.equal(result.reason,"response_validation");assert.equal(await j.storage.count("collected_evidence"),0);db.close();
});
test("scheduled source selection ignores disabled catalog entries and respects cooldown",async()=>{
 const {db,j}=await fixture();await j.add("research_policy",{source_id:id,enabled:true},"on");
 const i=new Intelligence(j,{...opts,fetcher:async(url)=>{assert.equal(url,SOURCES[id].url);return response();}});
 const slot=Math.floor(Date.now()/3600000)*3600000;
 assert.equal((await i.researchCycle(slot)).state,"collected");assert.equal((await i.researchCycle(slot+3600000)).state,"no_due_source");db.close();
});

test("native fetch is invoked with the global receiver and never follows redirects",async t=>{
 const {db,j}=await fixture();t.after(()=>db.close());await j.add("research_policy",{source_id:id,enabled:true},"on");
 const old=globalThis.fetch;let calls=0;
 globalThis.fetch=async function(url,options){assert.equal(this,globalThis);assert.equal(url,SOURCES[id].url);assert.equal(options.redirect,"manual");assert.ok(options.signal instanceof AbortSignal);calls++;return response();};
 t.after(()=>{globalThis.fetch=old;});
 const i=new Intelligence(j,{...opts});assert.equal((await i.collect(id,"request-0000000001")).state,"collected");assert.equal(calls,1);
});
test("redirects are recorded as HTTP failures, never followed",async t=>{
 const {db,j}=await fixture();t.after(()=>db.close());await j.add("research_policy",{source_id:id,enabled:true},"on");
 let calls=0;const i=new Intelligence(j,{...opts,fetcher:async()=>{calls++;return new Response("",{status:302,headers:{location:"https://example.org"}});}});
 const r=await i.collect(id,"request-0000000001");assert.equal(r.reason,"http_302");assert.equal(calls,1);assert.equal(await j.storage.count("collected_evidence"),0);
});
