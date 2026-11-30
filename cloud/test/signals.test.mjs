import test from "node:test";
import assert from "node:assert/strict";
import {normalize,compareSignals,intelligenceReport} from "../signals.mjs";
import {Journal,DomainError} from "../core.mjs";
import {Intelligence} from "../intelligence.mjs";
import {D1Storage} from "../d1.mjs";
import {DatabaseSync} from "node:sqlite";
import {readFileSync} from "node:fs";
const sample=[{},[{indicator:{id:"IT.NET.USER.ZS"},countryiso3code:"WLD",date:"2024",value:67.25},{indicator:{id:"IT.NET.USER.ZS"},countryiso3code:"WLD",date:"2023",value:65}]];
test("typed observations use exact series, scope and periods; decimal stored as string",()=>{
 const s=normalize("worldbank-internet",sample);assert.equal(s.points[0].value,"67.25");
 assert.throws(()=>normalize("worldbank-gdp",sample),DomainError);
 assert.throws(()=>normalize("worldbank-internet",[{},[...sample[1],sample[1][0]]]),DomainError);
 const b=normalize("bls-us-unemployment",{status:"REQUEST_SUCCEEDED",Results:{series:[{seriesID:"LNS14000000",data:[{year:"2026",period:"M10",value:"4.1"},{year:"2026",period:"M09",value:"4.2"}]}]}});
 assert.equal(b.points[0].period,"2026-10");assert.equal(compareSignals(s,b).state,"not_comparable");
 assert.equal(compareSignals(s,{...s,publisher:"Other"}).state,"shared_lineage");
 assert.equal(compareSignals(s,{...s,publisher:"Other",origin:"Other"}).independence_verified,false);
});
test("report produces questions without converting macro signals to verified demand",async t=>{
 const db=new DatabaseSync(":memory:");t.after(()=>db.close());db.exec(readFileSync(new URL("../schema.sql",import.meta.url),"utf8"));
 const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
 const j=new Journal(new D1Storage(binding));await j.initialize();
 await j.add("research_policy",{source_id:"worldbank-internet",enabled:true},"on");
 const i=new Intelligence(j,{researchEnabled:true,costApproved:true,fetcher:async()=>new Response(JSON.stringify(sample),{headers:{"content-type":"application/json"}})});
 const collected=await i.collect("worldbank-internet","request-0000000001");assert.equal(collected.state,"collected");
 let report=await intelligenceReport(j);assert.equal(report.opportunities.length,1);assert.equal(report.opportunities[0].verified_demand,false);assert.equal(report.opportunities[0].reviewed,false);assert.equal(report.corroboration.length,0);
 await j.add("research_policy",{source_id:"worldbank-internet",enabled:false},"off");
 report=await intelligenceReport(j);assert.equal(report.opportunities.length,0);
});
