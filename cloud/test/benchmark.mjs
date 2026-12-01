// Same deterministic fixture for pinned baseline and candidate; no production data or network.
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {resolve,join} from "node:path";
import {pathToFileURL} from "node:url";
import {DatabaseSync} from "node:sqlite";
const root=resolve(process.argv[2]??".");
const load=name=>import(pathToFileURL(join(root,"cloud",name)).href);
const {Journal,verify,RELEASE}=await load("core.mjs"),{D1Storage}=await load("d1.mjs");
const db=new DatabaseSync(":memory:");db.exec(readFileSync(join(root,"cloud","schema.sql"),"utf8"));
const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
const j=new Journal(new D1Storage(binding)),start=process.cpuUsage(),wall=Date.now();
try{
 await j.initialize();
 for(let i=0;i<500;i++)await j.add("evidence",{source:"benchmark",observation:"fixture "+i},"fixture-"+i);
 await j.add("schedule",{enabled:true},"schedule");
 for(let i=1;i<=10;i++)assert.equal((await j.tick(i*3600000)).state,"recorded");
 let after=0,hash="0".repeat(64);while(after<512){const page=await j.exportPage(after,Math.min(32,512-after));const p=await verify(page.rows,hash,after+1);after=p.events;hash=p.head_hash;}
 assert.equal((await j.storage.head()).hash,hash);const cpu=process.cpuUsage(start);
 console.log(JSON.stringify({release:RELEASE,events:after,cpu_us:cpu.user+cpu.system,wall_ms:Date.now()-wall,peak_kib:process.resourceUsage().maxRSS}));
}finally{db.close();}
