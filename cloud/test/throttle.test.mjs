import test from "node:test";
import assert from "node:assert/strict";
import worker from "../worker.mjs";
test("production API fails closed without required limiter",async()=>{
 const r=await worker.fetch(new Request("https://hq.example/api/status"),{HQ2_REQUIRE_RATE_LIMIT:"true"});
 assert.equal(r.status,503);
});
test("rate limiter applied before auth and database",async()=>{
 let calls=0;const env={HQ2_REQUIRE_RATE_LIMIT:"true",HQ2_RATE_LIMIT:{async limit({key}){assert.equal(key,"hq2-staging-private-api");return {success:++calls===1};}}};
 assert.equal((await worker.fetch(new Request("https://hq.example/api/status"),env)).status,401);
 assert.equal((await worker.fetch(new Request("https://hq.example/api/init",{method:"POST"}),env)).status,429);
 assert.equal((await worker.fetch(new Request("https://hq.example/health"),env)).status,200);
 assert.equal(calls,2);
});
test("rate service failure does not fall back to unthrottled API",async()=>{
 const r=await worker.fetch(new Request("https://hq.example/api/status"),{HQ2_RATE_LIMIT:{async limit(){throw new Error("fixture");}}});
 assert.equal(r.status,503);
});
