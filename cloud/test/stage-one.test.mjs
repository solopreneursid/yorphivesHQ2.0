import test from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";
import {Journal,DomainError} from "../core.mjs";
import {D1Storage} from "../d1.mjs";
import {Intelligence,CASES} from "../intelligence.mjs";
import {providerFor,IsolatedAIProvider,SUITE,isolationState} from "../inference-provider.mjs";
import {intelligenceReport} from "../signals.mjs";
import {MODEL,SOURCES} from "../catalog.mjs";
function fixture(t){const db=new DatabaseSync(":memory:");t.after(()=>db.close());db.exec(readFileSync(new URL("../schema.sql",import.meta.url),"utf8"));const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};return new Journal(new D1Storage(binding));}
test("paid binding cannot be used as a fallback; separate free-plan enrollment is required",async()=>{
 const env={HQ2_PRIMARY_ACCOUNT_ID:"a".repeat(32),HQ2_AI_ISOLATED_ACCOUNT:"b".repeat(32),HQ2_AI_ISOLATED_TOKEN:"x".repeat(40),HQ2_AI_FREE_PLAN_ATTESTED:"true"};
 assert.equal(providerFor({HQ2_AI:{run(){throw Error("paid fallback");}}}),null);
 assert.equal(isolationState({...env,HQ2_AI_ISOLATED_ACCOUNT:env.HQ2_PRIMARY_ACCOUNT_ID}),"not_enrolled");
 assert.equal(providerFor({...env,HQ2_AI_FREE_PLAN_ATTESTED:"false"}),null);
 let calls=0;const p=new IsolatedAIProvider(env,async(url,opts)=>{calls++;assert.ok(url.includes(env.HQ2_AI_ISOLATED_ACCOUNT));assert.equal(opts.redirect,"error");assert.equal(JSON.parse(opts.body).max_tokens,256);return new Response(JSON.stringify({success:true,result:{response:"43"}}),{headers:{"content-type":"application/json"}});});
 assert.equal(await p.complete("fixture"),"43");assert.equal(calls,1);
 await assert.rejects(p.complete("x".repeat(4097)),DomainError);assert.equal(calls,1);
 const no=new IsolatedAIProvider(env,async()=>new Response("quota exhausted",{status:429}));await assert.rejects(no.complete("fixture"),DomainError);
});
test("qualification pins provider identity and suite",async t=>{
 const j=fixture(t);await j.initialize();await j.add("ai_policy",{enabled:true},"ai");
 const provider={async identity(){return "fixture-A";},async complete(prompt){return Object.values(CASES).find(c=>c[0]===prompt)[1];}};
 const i=new Intelligence(j,{aiEnabled:true,costApproved:true,provider}),policy=await j.storage.latest("ai_policy");
 for(const [n,k] of Object.keys(CASES).entries())assert.equal((await i.infer("qualification",k,"qualification-fixture-"+n)).passed,true);
 assert.equal(await i.qualified(policy),true);
 const swapped=new Intelligence(j,{aiEnabled:true,costApproved:true,provider:{...provider,async identity(){return "fixture-B";}}});
 assert.equal(await swapped.qualified(policy),false);
 assert.equal(JSON.parse((await j.storage.latest("ai_finished")).payload).suite,SUITE);
});
test("research planning records rationale; synthesis excludes rejected evidence",async t=>{
 const j=fixture(t);await j.initialize();const id="worldbank-internet";await j.add("research_policy",{source_id:id,enabled:true},"on");
 const sample=[{},[{indicator:{id:"IT.NET.USER.ZS"},countryiso3code:"WLD",date:"2024",value:67.25},{indicator:{id:"IT.NET.USER.ZS"},countryiso3code:"WLD",date:"2023",value:65}]];
 const i=new Intelligence(j,{researchEnabled:true,costApproved:true,fetcher:async url=>{assert.equal(url,SOURCES[id].url);return new Response(JSON.stringify(sample),{headers:{"content-type":"application/json"}});}});
 const report=await intelligenceReport(j);assert.equal(report.plan[0].reason,"fill_observation_gap");assert.equal(report.plan[0].eligible,true);
 const r=await i.researchCycle(Math.floor(Date.now()/3600000)*3600000);assert.equal(r.state,"collected");assert.equal(JSON.parse((await j.storage.latest("research_reserved")).payload).plan_reason,"fill_observation_gap");
 const after=await intelligenceReport(j);assert.equal(after.synthesis.facts.length,1);assert.equal(after.synthesis.customer_demand_verified,false);
 await j.add("review",{evidence_id:r.evidence_id,verdict:"rejected",rationale:"fixture"},"reject");
 const final=await intelligenceReport(j);assert.equal(final.synthesis.facts.length,0);assert.equal(final.opportunities.length,0);
 await j.add("schedule",{enabled:true},"s");await j.tick(Math.floor(Date.now()/3600000)*3600000);assert.equal(JSON.parse((await j.storage.latest("tick")).payload).briefing.opportunities.length,0);
});

test("daily quota blocks all authorized research plans even when cooldown is clear",async t=>{
 const j=fixture(t);await j.initialize();const id="worldbank-internet";await j.add("research_policy",{source_id:id,enabled:true},"on");
 for(let n=0;n<4;n++)await j.record("research_reserved",{source_id:"worldbank-gdp"},"fixture-quota-"+n,"intelligence");
 const report=await intelligenceReport(j),p=report.plan.find(x=>x.source_id===id);
 assert.equal(p.eligible,false);assert.equal(p.blocker,"daily_quota_reached");assert.equal(p.remaining_daily_reservations,0);
 let calls=0;const i=new Intelligence(j,{researchEnabled:true,costApproved:true,fetcher:async()=>{calls++;throw Error("unexpected fetch");}});
 assert.equal((await i.researchCycle(Math.floor(Date.now()/3600000)*3600000)).state,"daily_quota_reached");assert.equal(calls,0);
});
