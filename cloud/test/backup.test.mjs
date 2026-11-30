import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {DatabaseSync} from "node:sqlite";
import {D1Storage} from "../d1.mjs";
import {Journal,DomainError} from "../core.mjs";
import {backupStep,backupStatus,recoverArchive} from "../backup.mjs";
const schema=readFileSync(new URL("../schema.sql",import.meta.url),"utf8");
async function fixture(t){
 const db=new DatabaseSync(":memory:");t.after(()=>db.close());db.exec(schema);
 const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
 const j=new Journal(new D1Storage(binding));await j.initialize();
 const objects=new Map();let next=0;
 const bucket={async get(k){const o=objects.get(k);return o?{size:Buffer.byteLength(o.body),etag:o.etag,text:async()=>o.body}:null;},async put(k,body,opts){const o=objects.get(k),c=opts.onlyIf;if(c.etagDoesNotMatch==="*"&&o||c.etagMatches!==undefined&&o?.etag!==c.etagMatches)return null;const e={body,etag:String(++next)};objects.set(k,e);return e;}};
 return {j,bucket,objects};
}
test("bounded incremental backups and immutable readback",async t=>{
 const {j,bucket,objects}=await fixture(t);
 for(let n=0;n<17;n++)await j.add("evidence",{source:"fixture",observation:"fixture"},"e"+n);
 assert.equal((await backupStep(j,bucket)).seq,16);
 assert.equal((await backupStep(j,bucket)).seq,18);
 assert.equal((await backupStep(j,bucket)).state,"current");
 assert.equal(objects.size,3);assert.equal((await backupStatus(bucket)).seq,18);
});
test("backup refuses diverged checkpoint",async t=>{
 const {j,bucket,objects}=await fixture(t);await backupStep(j,bucket);
 const o=objects.get("hq2/v4/checkpoint.json"),p=JSON.parse(o.body);p.head_hash="f".repeat(64);o.body=JSON.stringify(p);
 await assert.rejects(backupStep(j,bucket),DomainError);
});

test("recovery traverses multiple immutable segments and validates external head",async t=>{
 const {j,bucket,objects}=await fixture(t);
 for(let n=0;n<20;n++)await j.add("evidence",{source:"fixture",observation:"fixture"},"e"+n);
 await backupStep(j,bucket);const p=await backupStep(j,bucket);
 const archive=await recoverArchive(bucket,{seq:p.seq,head_hash:p.head_hash});
 assert.equal(archive.rows.length,21);assert.equal(archive.head_hash,(await j.storage.head()).hash);
 const last=objects.get(p.segment),data=JSON.parse(last.body);data.rows[0].actor="tampered";last.body=JSON.stringify(data);
 await assert.rejects(recoverArchive(bucket,{seq:p.seq,head_hash:p.head_hash}),DomainError);
});
