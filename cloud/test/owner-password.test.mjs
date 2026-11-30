import test from "node:test";
import assert from "node:assert/strict";
import {validOwnerPassword,ownerAuthorization,decodeOwnerAuthorization} from "../auth.mjs";
import worker from "../worker.mjs";
import {Script} from "node:vm";
import {script,page} from "../console.mjs";
const request=authorization=>new Request("https://hq.example/api/status",{headers:{authorization}});
test("minimum ten characters, printable special characters, exact spaces and Unicode",()=>{
 for(const password of ["abcdefghij","Fixture!2#xy","  aB!cd12  ","試験用password🙂","a".repeat(128)]){
  assert.equal(validOwnerPassword(password),true);
  assert.equal(decodeOwnerAuthorization(ownerAuthorization(password)),password);
 }
 for(const password of ["123456789","a".repeat(129)," ".repeat(12),"abcdefghij\n","abcdefghij\ud800"])assert.equal(validOwnerPassword(password),false);
 assert.equal(decodeOwnerAuthorization("HQ2 !"),null);
 assert.equal(decodeOwnerAuthorization("HQ2 /w=="),null);
});
test("owner password accepted, incorrect and undersized passwords fail closed",async()=>{
 const password="Fixture!2#xy",env={HQ2_OWNER_TOKEN:password};
 // No DB binding: 503 demonstrates authentication succeeded; wrong credentials return 401.
 assert.equal((await worker.fetch(request(ownerAuthorization(password)),env)).status,503);
 assert.equal((await worker.fetch(request(ownerAuthorization("Fixture!2#XZ")),env)).status,401);
 assert.equal((await worker.fetch(request("HQ2 "+btoa("123456789")),{HQ2_OWNER_TOKEN:"123456789"})).status,401);
 assert.equal((await worker.fetch(request(ownerAuthorization(password)),{})).status,401);
 assert.equal((await worker.fetch(request("Bearer "+"a".repeat(43)),{HQ2_OWNER_TOKEN:"a".repeat(43)})).status,503);
 assert.equal((await worker.fetch(request(ownerAuthorization("  aB!cd12  ")),{HQ2_OWNER_TOKEN:"aB!cd12"})).status,401);
});
test("browser and server share password format, reviewer token format unchanged",()=>{
 assert.doesNotThrow(()=>new Script(script));
 assert.ok(page.includes("10–128 characters"));
 assert.ok(script.includes("headers.Authorization=ownerAuthorization(password)"));
 assert.ok(script.includes('credentials:"same-origin"'));
 assert.ok(!script.includes('by("token").value.trim()'));
});
