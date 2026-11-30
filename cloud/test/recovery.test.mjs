import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync,mkdtempSync,rmSync,existsSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {DatabaseSync} from "node:sqlite";
import {D1Storage} from "../d1.mjs";
import {Journal,sha,DomainError,verify} from "../core.mjs";
import {assembleArchive,validateArchive} from "../archive.mjs";
import {restore} from "../restore.mjs";
import {enroll,attest,revoke} from "../reviewers.mjs";
import worker from "../worker.mjs";
import {Intelligence} from "../intelligence.mjs";
const schema=readFileSync(new URL("../schema.sql",import.meta.url),"utf8");
async function fixture(){
 const db=new DatabaseSync(":memory:");db.exec(schema);
 const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
 const j=new Journal(new D1Storage(binding));await j.initialize();return {db,j,binding};
}
const owner="a".repeat(43),token="b".repeat(43);
const evidence=async(j,key="e")=>(await j.add("evidence",{source:"fixture",observation:"fixture text"},key)).event.event_id;
async function reviewer(j){return (await enroll(j,{name:"fixture reviewer",credential_sha256:await sha(token)},"enroll",owner)).event.event_id;}
const review=id=>({evidence_id:id,verdict:"accepted",rationale:"fixture"});
test("reviewer scope and revocation block hypothesis admission",async t=>{
 const {db,j,binding}=await fixture();t.after(()=>db.close());
 const id=await evidence(j),rid=await reviewer(j);
 await assert.rejects(enroll(j,{name:"owner",credential_sha256:await sha(owner)},"bad",owner),DomainError);
 await assert.rejects(attest(j,rid,owner,review(id),"r"),DomainError);
 const headers={authorization:"Bearer "+token,"content-type":"application/json"};
 const env={HQ2_DB:binding,HQ2_OWNER_TOKEN:owner};
 assert.equal((await worker.fetch(new Request("https://hq.example/api/status",{headers}),env)).status,401);
 const res=await worker.fetch(new Request("https://hq.example/api/reviewer/attest",{method:"POST",headers,body:JSON.stringify({reviewer_id:rid,payload:review(id),idempotency_key:"r"})}),env);
 assert.equal(res.status,200);assert.equal(JSON.parse((await res.json()).event.payload).assurance,"authenticated_reviewer_attestation");
 const h={title:"fixture",evidence_id:id,counterargument:"unverified",validation:"test"};
 await j.add("hypothesis",h,"h");
 await revoke(j,rid,"revoke");
 await assert.rejects(attest(j,rid,token,review(id),"r2"),DomainError);
 await assert.rejects(j.add("hypothesis",h,"h2"),DomainError);
});
test("reviewer rolling quota and idempotent replay",async t=>{
 const {db,j}=await fixture();t.after(()=>db.close());
 const id=await evidence(j),rid=await reviewer(j);
 for(let n=0;n<24;n++)await attest(j,rid,token,review(id),"review-"+n);
 assert.equal((await attest(j,rid,token,review(id),"review-0")).created,false);
 await assert.rejects(attest(j,rid,token,review(id),"overflow"),DomainError);
});
test("rotating triage visits older and newer evidence",async t=>{
 const {db,j}=await fixture();t.after(()=>db.close());
 const ids=[];for(let n=0;n<19;n++)ids.push(await evidence(j,"e"+n));
 await j.add("schedule",{enabled:true},"schedule");
 await j.tick(3600000);
 const first=JSON.parse((await j.storage.latest("tick")).payload);
 assert.equal(first.actions.length,16);assert.equal(first.actions[0].record_id,ids[0]);
 await j.tick(7200000);
 const second=JSON.parse((await j.storage.latest("tick")).payload);
 assert.equal(second.actions.length,3);assert.equal(second.actions[2].record_id,ids[18]);
 await j.tick(10800000);
 assert.equal(JSON.parse((await j.storage.latest("tick")).payload).actions[0].record_id,ids[0]);
});
test("fixed anchor archive and isolated restore, concurrent append excluded",async t=>{
 const {db,j}=await fixture();t.after(()=>db.close());
 for(let n=0;n<34;n++)await evidence(j,"e"+n);
 const head=await j.storage.head(),anchor={events:head.seq,head_hash:head.hash};
 let calls=0;
 const archive=await assembleArchive(async(a,l)=>{if(++calls===1)await evidence(j,"later");return j.exportPage(a,l);},anchor);
 assert.equal(archive.rows.length,35);assert.equal((await validateArchive(archive,head.hash)).head_hash,head.hash);
 const root=mkdtempSync(join(tmpdir(),"hq2-restore-"));t.after(()=>rmSync(root,{recursive:true,force:true}));
 const dest=join(root,"restored");
 await assert.rejects(restore(archive,dest,"0".repeat(64)),DomainError);assert.equal(existsSync(dest),false);
 assert.equal((await restore(archive,dest,head.hash)).events,35);
 const restored=new DatabaseSync(join(dest,"hq2.sqlite3"),{readOnly:true});t.after(()=>restored.close());
 assert.equal((await verify(restored.prepare("SELECT * FROM hq2_events_v4 ORDER BY seq").all())).head_hash,head.hash);
 await assert.rejects(restore(archive,dest,head.hash));
 const changed=structuredClone(archive);changed.rows[2].actor="tampered";
 await assert.rejects(validateArchive(changed,head.hash),DomainError);
 assert.equal((await j.storage.head()).seq,36);
});
test("revocation during managed inference discards draft",async t=>{
 const {db,j}=await fixture();t.after(()=>db.close());const rid=await reviewer(j);
 const source="worldbank-internet";
 await j.add("research_policy",{source_id:source,enabled:true},"source");
 await j.add("ai_policy",{enabled:true},"ai");
 const opts={researchEnabled:true,aiEnabled:true,costApproved:true};
 const answers=["43","18","UNKNOWN"];
 const i=new Intelligence(j,{...opts,fetcher:async()=>new Response('[{"page":1},[{"indicator":{"id":"IT.NET.USER.ZS","value":"Public market fixture excerpt"},"countryiso3code":"WLD","date":"2024","value":67},{"indicator":{"id":"IT.NET.USER.ZS"},"countryiso3code":"WLD","date":"2023","value":65}]]',{headers:{"content-type":"application/json"}}),provider:{async complete(){if(answers.length)return answers.shift();await revoke(j,rid,"revoke");return JSON.stringify({quote:"Public market fixture excerpt",hypothesis:"fixture",counterargument:"fixture",validation:"fixture"});}}});
 for(const [n,c] of ["arithmetic","extraction","unknown"].entries())await i.infer("qualification",c,"qualification-00000"+n);
 const e=await i.collect(source,"request-0000000001");await attest(j,rid,token,review(e.evidence_id),"r");
 const d=await i.infer("draft",e.evidence_id,"request-0000000002");assert.equal(d.state,"failed_or_discarded");assert.equal(d.draft_id,null);
});
