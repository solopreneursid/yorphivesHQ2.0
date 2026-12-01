import test from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";
import {Journal,sha,canonical} from "../core.mjs";
import {D1Storage} from "../d1.mjs";
import {Intelligence} from "../intelligence.mjs";
import {runCycle} from "../worker.mjs";
import {verifyLatestBackup} from "../backup.mjs";
import {SOURCES} from "../catalog.mjs";
function fixture(t){const db=new DatabaseSync(":memory:");t.after(()=>db.close());db.exec(readFileSync(new URL("../schema.sql",import.meta.url),"utf8"));
 const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
 const objects=new Map();let version=0;
 const bucket={async get(k){const o=objects.get(k);return o?{size:Buffer.byteLength(o.body),etag:o.etag,text:async()=>o.body}:null;},async put(k,body,opts){const o=objects.get(k),c=opts.onlyIf;if(c.etagDoesNotMatch==="*"&&o||c.etagMatches!==undefined&&o?.etag!==c.etagMatches)return null;const e={body,etag:String(++version)};objects.set(k,e);return e;}};
 return {j:new Journal(new D1Storage(binding)),bucket,objects};
}
function sample(id){const src=SOURCES[id];return new Response(JSON.stringify(src.format==="bls"?{status:"REQUEST_SUCCEEDED",Results:{series:[{seriesID:src.series,data:[{year:"2025",period:"M12",value:"4.1"},{year:"2025",period:"M11",value:"4.2"}]}]}}:[{},[2025,2024].map((year,i)=>({indicator:{id:src.series},countryiso3code:src.geo,date:String(year),value:10+i}))]),{headers:{"content-type":"application/json"}});}
test("interrupted tick resumes once, verifies actual backup, respects schedule pause",async t=>{
 const {j,bucket,objects}=fixture(t);await j.initialize();await j.add("schedule",{enabled:true},"s");
 for(const id of ["worldbank-internet","worldbank-gdp"])await j.add("research_policy",{source_id:id,enabled:true},id);
 const slot=Math.floor(Date.now()/3600000)*3600000;await j.tick(slot);
 let calls=0;const service=new Intelligence(j,{researchEnabled:true,costApproved:true,fetcher:async url=>{calls++;return sample(Object.keys(SOURCES).find(id=>SOURCES[id].url===url));}});
 const env={HQ2_BACKUP:bucket,HQ2_BACKUP_ENABLED:"true"};
 const a=await runCycle(j,env,slot,service);assert.equal(a.state,"duplicate");assert.equal(a.research.state,"collected");
 const b=await runCycle(j,env,slot,service);assert.equal(b.research.state,"slot_already_reserved");assert.equal(calls,1);
 const proof=await verifyLatestBackup(j,bucket);assert.equal(proof.latest_segment_verified,true);assert.equal(proof.lag_events,0);
 const o=objects.get(proof.segment),p=JSON.parse(o.body);p.rows[0].actor="tampered";o.body=JSON.stringify(p);await assert.rejects(verifyLatestBackup(j,bucket));
 await j.add("schedule",{enabled:false},"off");assert.equal((await runCycle(j,env,slot,service)).state,"schedule_changed");assert.equal(calls,1);
});
test("revocation during a scheduled fetch prevents collection",async t=>{
 const {j}=fixture(t);await j.initialize();const s=await j.add("schedule",{enabled:true},"s");await j.add("research_policy",{source_id:"worldbank-internet",enabled:true},"r");
 const i=new Intelligence(j,{researchEnabled:true,costApproved:true,fetcher:async()=>{await j.add("schedule",{enabled:false},"off");return sample("worldbank-internet");}});
 const r=await i.collect("worldbank-internet","request-0000000001",s.event.event_id);
 assert.equal(r.state,"failed_or_discarded");assert.equal(await j.storage.count("collected_evidence"),0);
});
test("all five source observations and sixteen triage actions fit the journal limit",async t=>{
 const {j}=fixture(t);await j.initialize();await j.add("schedule",{enabled:true},"s");
 for(const [id,src] of Object.entries(SOURCES)){
  await j.add("research_policy",{source_id:id,enabled:true},id);
  const signal={series:src.series,metric:src.metric,geo:src.geo,unit:src.unit,frequency:src.frequency,origin:src.origin,publisher:src.publisher,points:[{period:src.frequency==="annual"?"2025":"2025-02",value:"10"},{period:src.frequency==="annual"?"2024":"2025-01",value:"9"}]};
  const e=await j.record("collected_evidence",{source:SOURCES[id].url,source_id:id,signal_sha256:await sha(canonical(signal)),retrieved_at:new Date().toISOString(),signal},id+"-fixture","intelligence");
  await j.add("review",{evidence_id:e.event.event_id,verdict:"accepted",rationale:"fixture"},id+"-review");
 }
 for(let i=0;i<11;i++){const e=await j.add("evidence",{source:"fixture",observation:"fixture"},"e"+i);await j.add("review",{evidence_id:e.event.event_id,verdict:"accepted",rationale:"fixture"},"r"+i);}
 await j.tick(3600000);const tick=await j.storage.latest("tick"),p=JSON.parse(tick.payload);
 assert.equal(p.actions.length,16);assert.equal(p.briefing.opportunities.length,5);assert.ok(Buffer.byteLength(tick.payload)<=8192);
});
