import test from "node:test";
import assert from "node:assert/strict";
import {Script} from "node:vm";
import worker from "../worker.mjs";
import {page,script} from "../console.mjs";
import {loginPage,appPage,founderScript} from "../founder.mjs";
test("browser console assets load without exposing state",async()=>{
 const response=await worker.fetch(new Request("https://hq.example/advanced"),{});
 assert.equal(response.status,200);assert.equal(response.headers.get("cache-control"),"no-store");assert.ok(response.headers.get("content-security-policy").includes("script-src 'self'"));
 assert.equal(await response.text(),page);
 const js=await worker.fetch(new Request("https://hq.example/console.js"),{});
 assert.equal(await js.text(),script);assert.doesNotThrow(()=>new Script(script));
 assert.ok(page.includes("Initialize empty journal"));
 assert.ok(page.includes("Generate private credential"));
 assert.ok(!/localStorage|sessionStorage|document\.cookie|innerHTML/.test(script));
 assert.equal((await worker.fetch(new Request("https://hq.example/api/status"),{})).status,401);
});

test("separate founder sign-in and workspace with human-readable navigation",async()=>{
 const login=await worker.fetch(new Request("https://hq.example/"),{}),app=await worker.fetch(new Request("https://hq.example/app"),{}),js=await worker.fetch(new Request("https://hq.example/founder.js"),{});
 assert.equal(await login.text(),loginPage);assert.equal(await app.text(),appPage);assert.equal(await js.text(),founderScript);
 assert.ok(loginPage.includes("Welcome back"));assert.ok(!loginPage.includes('id="workspace"'));
 assert.ok(appPage.includes("Market intelligence"));assert.ok(appPage.includes('id="workspace" hidden'));assert.ok(!appPage.includes('id="password"'));assert.ok(!appPage.includes('id="login"'));assert.ok(appPage.includes('type="password" id="recoveryPass"'));assert.ok(appPage.includes('type="password" id="recoveryConfirm"'));assert.ok(!appPage.includes("Record data (JSON)"));
 assert.doesNotThrow(()=>new Script(founderScript));assert.ok(!/localStorage|sessionStorage|document\.cookie|innerHTML/.test(founderScript));
 assert.equal((await worker.fetch(new Request("https://hq.example/api/founder/records"),{})).status,401);
});
