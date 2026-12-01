import test from "node:test";
import assert from "node:assert/strict";
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";
import {Journal,DomainError} from "../core.mjs";
import {D1Storage} from "../d1.mjs";
import {Intelligence} from "../intelligence.mjs";
import {DISCOVERY} from "../catalog.mjs";
import {discoverCandidates,catalogPageURL,catalogPageLimit,nextCatalogPage} from "../discovery.mjs";
import {intelligenceReport} from "../signals.mjs";
const doc=[{},[{id:"IT.NET.USER.ZS",name:"Existing",source:{id:"2"},sourceOrganization:"ITU"},{id:"GB.XPD.RSDV.GD.ZS",name:"Research and development expenditure",source:{id:"2"},sourceOrganization:"UNESCO Institute for Statistics",url:"https://untrusted.example/"},{id:"UNKNOWN",name:"Other dataset",source:{id:"99"},sourceOrganization:"unknown"}]];
function fixture(t){const db=new DatabaseSync(":memory:");t.after(()=>db.close());db.exec(readFileSync(new URL("../schema.sql",import.meta.url),"utf8"));
 const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
 return new Journal(new D1Storage(binding));
}
test("catalog candidates are bounded metadata, never automatically collected evidence",async t=>{
 const j=fixture(t);await j.initialize();const id="worldbank-catalog";let calls=0;
 const i=new Intelligence(j,{researchEnabled:true,costApproved:true,fetcher:async url=>{assert.equal(url,DISCOVERY[id].url);calls++;return new Response(JSON.stringify(doc),{headers:{"content-type":"application/json"}});}});
 await assert.rejects(i.collect(id,"request-0000000001"),DomainError);assert.equal(calls,0);
 await j.add("research_policy",{source_id:id,enabled:true},"on");
 const r=await i.collect(id,"request-0000000002");assert.equal(r.state,"discovered");assert.equal(r.candidates.length,1);assert.equal(r.candidates[0].id,"GB.XPD.RSDV.GD.ZS");assert.equal(r.candidates[0].url,undefined);
 assert.equal(await j.storage.count("collected_evidence"),0);assert.equal(await j.storage.count("research_policy"),1);
 let report=await intelligenceReport(j);assert.equal(report.opportunities.length,0);assert.equal(report.discovery.find(x=>x.source_id===id).candidates.length,1);
 await assert.rejects(i.collect(id,"request-0000000003"),DomainError);assert.equal(calls,1);
 await j.add("research_policy",{source_id:id,enabled:false},"off");report=await intelligenceReport(j);assert.equal(report.discovery.find(x=>x.source_id===id).candidates.length,0);
});
test("Canada metadata strips links and excludes private records",()=>{
 const base={id:"a".repeat(36),title:"Business technology",organization:{title:"Statistics Canada"},license_id:"ca-ogl-lgo",resources:[{url:"https://untrusted.example"}]};
 const rows=discoverCandidates("canada-catalog",{success:true,result:{results:[base,{...base,id:"b".repeat(36),private:true}]}});
 assert.equal(rows.length,1);assert.equal(rows[0].resources,undefined);
 assert.throws(()=>discoverCandidates("canada-catalog",{success:false}),DomainError);
});

test("catalog pagination stays within approved endpoints and five-page bound",()=>{
 assert.equal(catalogPageURL("worldbank-catalog",1),DISCOVERY["worldbank-catalog"].url);
 assert.match(catalogPageURL("worldbank-catalog",5),/page=5$/);
 assert.match(catalogPageURL("canada-catalog",3),/&start=6$/);
 assert.equal(catalogPageLimit("worldbank-catalog",[{pages:"90"},[]]),5);
 assert.equal(catalogPageLimit("canada-catalog",{result:{count:4}}),2);
 assert.equal(nextCatalogPage({payload:JSON.stringify({state:"discovered",catalog_page:5,catalog_pages:5})}),1);
 assert.equal(nextCatalogPage({payload:JSON.stringify({state:"discovered",catalog_page:1,catalog_pages:3})}),2);
 assert.throws(()=>catalogPageURL("worldbank-catalog",6),DomainError);
 assert.throws(()=>catalogPageURL("https://untrusted.example",1),DomainError);
});
