import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {DatabaseSync} from "node:sqlite";
import {ownerAuthorization} from "../auth.mjs";
import {issueSession,sessionValid,readSessionCookie} from "../session.mjs";
import {Journal} from "../core.mjs";
import {D1Storage} from "../d1.mjs";
import worker from "../worker.mjs";
const origin="https://hq.example",password="Fixture!2#xy",authorization=ownerAuthorization(password);
function fixture(t){
 const db=new DatabaseSync(":memory:");t.after(()=>db.close());db.exec(readFileSync(new URL("../schema.sql",import.meta.url),"utf8"));
 const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
 return {db,binding,env:{HQ2_DB:binding,HQ2_OWNER_TOKEN:password}};
}
const req=(path,method="GET",headers={})=>new Request(origin+path,{method,headers});
test("login persists across requests, stores digest only, expires, and logout revokes",async t=>{
 const {db,binding,env}=fixture(t);await new Journal(new D1Storage(binding)).initialize();
 const login=await worker.fetch(req("/api/session/login","POST",{origin,authorization}),env);
 assert.equal(login.status,200);const set=login.headers.get("set-cookie");
 assert.match(set,/^__Host-hq2_session=[a-f0-9]{64}; Path=\/; Secure; HttpOnly; SameSite=Strict; Max-Age=604800$/);
 const cookie=set.split(";")[0],token=cookie.split("=")[1];
 assert.notEqual(db.prepare("SELECT digest FROM hq2_owner_sessions_v1").get().digest,token);
 assert.equal((await worker.fetch(req("/api/status","GET",{cookie}),env)).status,200);
 assert.equal((await worker.fetch(req("/api/status","GET",{cookie}),{...env,HQ2_OWNER_TOKEN:"Different!12"})).status,401);
 assert.equal((await worker.fetch(req("/api/session/login","POST",{origin,cookie}),env)).status,401);
 assert.equal(await sessionValid(binding,req("/api/status","GET",{cookie}),password,Date.now()+604801000),false);
 assert.equal((await worker.fetch(req("/api/session/logout","POST",{cookie}),env)).status,403);
 assert.equal((await worker.fetch(req("/api/tick","POST",{origin:"https://evil.example",cookie}),env)).status,403);
 const logout=await worker.fetch(req("/api/session/logout","POST",{origin,cookie}),env);
 assert.equal(logout.status,200);assert.match(logout.headers.get("set-cookie"),/Max-Age=0/);
 assert.equal((await worker.fetch(req("/api/status","GET",{cookie}),env)).status,401);
 assert.equal(db.prepare("SELECT count(*) n FROM hq2_events_v4").get().n,1);
});
test("bounded sessions and no duplicate cookie ambiguity",async t=>{
 const {db,binding}=fixture(t),r=req("/api/session/login","POST",{origin});
 for(let i=0;i<16;i++)await issueSession(binding,r,password,1000);
 await assert.rejects(issueSession(binding,r,password,1000));
 assert.equal(db.prepare("SELECT count(*) n FROM hq2_owner_sessions_v1").get().n,16);
 const issued=await issueSession(binding,r,password,604802000);const cookie=issued.cookie.split(";")[0];
 assert.equal(db.prepare("SELECT count(*) n FROM hq2_owner_sessions_v1").get().n,1);
 assert.equal(readSessionCookie(req("/api/status","GET",{cookie:cookie+"; "+cookie})),null);
});
test("login requires correct password and same origin",async t=>{
 const {env}=fixture(t);
 assert.equal((await worker.fetch(req("/api/session/login","POST",{authorization}),env)).status,403);
 assert.equal((await worker.fetch(req("/api/session/login","POST",{origin,authorization:ownerAuthorization("Wrong!password")}),env)).status,401);
 assert.equal((await worker.fetch(req("/api/session/login","POST",{origin,authorization}),{...env,HQ2_DB:undefined})).status,503);
});
