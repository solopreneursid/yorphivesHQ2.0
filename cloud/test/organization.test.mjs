import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {DatabaseSync} from "node:sqlite";
import {D1Storage} from "../d1.mjs";
import {Journal,verify} from "../core.mjs";
import {Intelligence} from "../intelligence.mjs";
import {freshObservation,SPECIALISTS} from "../organization.mjs";
const schema=readFileSync(new URL("../schema.sql",import.meta.url),"utf8");
function fixture(t){const db=new DatabaseSync(":memory:");t.after(()=>db.close());db.exec(schema);
 const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
 return new Journal(new D1Storage(binding));
}
test("scheduled specialist briefing is durable, bounded and does not invent evidence",async t=>{
 const j=fixture(t);await j.initialize();await j.add("schedule",{enabled:true},"schedule");await j.tick(3600000);
 const tick=await j.storage.latest("tick"),b=JSON.parse(tick.payload).briefing;
 assert.equal(b.roles.length,SPECIALISTS.length);assert.equal(b.opportunities.length,0);assert.equal(b.basis_seq,2);assert.equal(b.basis_hash,tick.previous_hash);
 assert.equal(b.roles.find(r=>r.id==="opportunity").state,"waiting");assert.equal(b.authorization,"none");assert.equal(b.external_spend_paise,0);assert.equal((await j.tick(3600000)).state,"duplicate");
 assert.equal((await verify((await j.exportPage(0,32)).rows)).events,3);
});
test("authorized typed evidence yields a bounded question, not demand; revocation removes it",async t=>{
 const j=fixture(t);await j.initialize();await j.add("schedule",{enabled:true},"schedule");const id="worldbank-broadband";await j.add("research_policy",{source_id:id,enabled:true},"on");
 const sample=[{},[{indicator:{id:"IT.NET.BBND.P2"},countryiso3code:"WLD",date:"2024",value:110},{indicator:{id:"IT.NET.BBND.P2"},countryiso3code:"WLD",date:"2023",value:100}]];
 const i=new Intelligence(j,{researchEnabled:true,costApproved:true,fetcher:async()=>new Response(JSON.stringify(sample),{headers:{"content-type":"application/json"}})});
 const result=await i.collect(id,"request-0000000001");assert.equal(result.state,"collected");
 await j.tick(3600000);let b=JSON.parse((await j.storage.latest("tick")).payload).briefing;
 assert.equal(b.opportunities.length,1);assert.equal(b.opportunities[0].evidence_id,result.evidence_id);assert.equal(b.opportunities[0].demand_verified,false);assert.equal(b.opportunities[0].evidence_checks,2);
 await j.add("review",{evidence_id:result.evidence_id,verdict:"accepted",rationale:"fixture"},"r");await j.tick(7200000);b=JSON.parse((await j.storage.latest("tick")).payload).briefing;assert.equal(b.opportunities[0].evidence_checks,3);
 await j.add("research_policy",{source_id:id,enabled:false},"off");await j.tick(10800000);b=JSON.parse((await j.storage.latest("tick")).payload).briefing;assert.equal(b.opportunities.length,0);
});
test("duplicate observation only refreshes age when it pins the identical evidence",()=>{
 const now=Date.now(),e={event_id:"e",payload:JSON.stringify({signal:{},signal_sha256:"h",retrieved_at:new Date(now-31*86400000).toISOString()})};
 const f={ts:new Date(now).toISOString(),payload:JSON.stringify({state:"duplicate",evidence_id:"e",signal_sha256:"h"})};
 assert.equal(freshObservation(e,null,now),false);assert.equal(freshObservation(e,f,now),true);assert.equal(freshObservation(e,{...f,payload:JSON.stringify({state:"duplicate",evidence_id:"other",signal_sha256:"h"})},now),false);
});
