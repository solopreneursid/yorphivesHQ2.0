import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync,mkdtempSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {DatabaseSync} from "node:sqlite";
import {Journal,makeEvent,verify,FIRST_SEGMENT_LIMIT,MAX_EVENTS} from "../core.mjs";
import {D1Storage} from "../d1.mjs";
import {assembleArchive} from "../archive.mjs";
import {restore} from "../restore.mjs";
const schema=readFileSync(new URL("../schema.sql",import.meta.url),"utf8"),migration=readFileSync(new URL("../migrations/002-continuation.sql",import.meta.url),"utf8");
const binding=db=>({prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}});
test("additive migration preserves legacy data and supports a real hashed boundary and portable restore",async t=>{
 const db=new DatabaseSync(":memory:");t.after(()=>db.close());db.exec(schema.split("-- Additive continuation;")[0]);
 const original=new Journal(new D1Storage(binding(db)));
 // Seed a real legacy chain using the original table and actual hash function.
 const insert=db.prepare("INSERT INTO hq2_events_v4(seq,event_id,ts,kind,actor,payload,previous_hash,hash,idempotency_key) VALUES(?,?,?,?,?,?,?,?,?)");
 const {POLICY}=await import("../core.mjs");let head=null;
 db.exec("BEGIN");
 for(let i=1;i<=FIRST_SEGMENT_LIMIT;i++){
  head=await makeEvent(head,i===1?"genesis":"evidence",i===1?"system":"owner",i===1?POLICY:{source:"fixture",observation:"fixture",origin:"owner_supplied",verified:false},i===1?"genesis":"fixture-"+i);
  insert.run(head.seq,head.event_id,head.ts,head.kind,head.actor,head.payload,head.previous_hash,head.hash,head.idempotency_key);
 }
 db.exec("COMMIT");const boundary=head;
 db.exec(migration);db.exec(migration);
 assert.equal((await original.storage.head()).hash,boundary.hash);
 const next=await original.add("evidence",{source:"fixture",observation:"continuation"},"continued");
 assert.equal(next.event.seq,FIRST_SEGMENT_LIMIT+1);assert.equal(next.event.previous_hash,boundary.hash);
 assert.equal((await original.status()).capacity,MAX_EVENTS);assert.equal((await original.status()).memory_segment,2);
 assert.equal(db.prepare("SELECT count(*) n FROM hq2_events_v4").get().n,FIRST_SEGMENT_LIMIT);
 assert.equal(db.prepare("SELECT count(*) n FROM hq2_events_v4_continuation").get().n,1);
 assert.equal((await original.add("evidence",{source:"fixture",observation:"continuation"},"continued")).created,false);
 assert.throws(()=>db.exec("UPDATE hq2_events_v4_continuation SET actor='changed'"));
 assert.throws(()=>db.exec("DELETE FROM hq2_events_v4_continuation"));
 const duplicate=await makeEvent(next.event,"evidence","owner",{source:"fixture",observation:"fixture"},"fixture-2");
 assert.equal(await original.storage.append(duplicate),false);
 const page=await original.exportPage(FIRST_SEGMENT_LIMIT-1,2);assert.equal(page.rows.length,2);assert.equal(page.proof.head_hash,next.event.hash);
 const archive=await assembleArchive((a,l)=>original.exportPage(a,l),{events:next.event.seq,head_hash:next.event.hash});
 const root=mkdtempSync(join(tmpdir(),"hq2-cont-"));t.after(()=>rmSync(root,{recursive:true,force:true}));
 const result=await restore(archive,join(root,"restore"),next.event.hash);
 assert.equal(result.events,FIRST_SEGMENT_LIMIT+1);
 const restored=new DatabaseSync(join(root,"restore","hq2.sqlite3"),{readOnly:true});
 try{assert.equal((await verify(restored.prepare("SELECT * FROM hq2_journal_v4 ORDER BY seq").all())).head_hash,next.event.hash);}finally{restored.close();}
});
