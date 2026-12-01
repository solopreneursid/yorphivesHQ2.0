import test from "node:test";
import assert from "node:assert/strict";
import {Script} from "node:vm";
import {makeEvent,POLICY,DomainError} from "../core.mjs";
import {sealArchive,openArchive,portableScript,createPortableSnapshot} from "../portable.mjs";
const pass="Fixture only: portable recovery 2026";
test("encrypted archive round trip, wrong password and altered ciphertext refused",async()=>{
 const e=await makeEvent(null,"genesis","system",POLICY,"genesis"),archive={format:POLICY.format,rows:[e],head_hash:e.hash};
 const b=await sealArchive(archive,e.hash,pass);
 assert.equal(JSON.stringify(b).includes("genesis"),false);
 assert.deepEqual(await openArchive(b,e.hash,pass),archive);
 await assert.rejects(openArchive(b,e.hash,"wrong recovery password"),DomainError);
 const changed={...b,ciphertext:(b.ciphertext[0]==="A"?"B":"A")+b.ciphertext.slice(1)};
 await assert.rejects(openArchive(changed,e.hash,pass),DomainError);
 await assert.rejects(openArchive(b,"0".repeat(64),pass),DomainError);
 await assert.rejects(createPortableSnapshot(()=>{throw Error("unexpected page");},{events:1025,head_hash:e.hash},pass),DomainError);
 assert.doesNotThrow(()=>new Script(portableScript));
});
