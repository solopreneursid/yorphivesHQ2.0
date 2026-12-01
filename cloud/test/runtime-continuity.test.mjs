import test from "node:test";
import assert from "node:assert/strict";
import {runtimeContinuity} from "../runtime-continuity.mjs";
const H=3600000, now=100*H+300000;
const policy={event_id:"active",ts:new Date(70*H).toISOString(),payload:'{"enabled":true}'};
const tick=(slot,overrides={})=>({kind:"tick",actor:"scheduler",ts:new Date(slot+1000).toISOString(),idempotency_key:"tick:"+slot,payload:JSON.stringify({slot,policy_id:"active"}),...overrides});
const complete=()=>Array.from({length:24},(_,i)=>tick((77+i)*H));
test("24 complete slots establish journal continuity, not cron or release approval",()=>{
 const r=runtimeContinuity(policy,complete(),now);assert.equal(r.state,"continuous_window_observed");assert.equal(r.observed_slots,24);assert.equal(r.cron_proven,false);assert.equal(r.production_approved,false);
});
test("missing slot, duplicate, delayed entry and wrong policy never satisfy the gate",()=>{
 const a=complete();a.splice(4,1);assert.deepEqual(runtimeContinuity(policy,a,now).missing_slots,[81*H]);
 assert.equal(runtimeContinuity(policy,[...complete(),tick(77*H)],now).state,"invalid_records");
 const b=complete();b[0]=tick(77*H,{ts:new Date(78*H).toISOString()});assert.equal(runtimeContinuity(policy,b,now).state,"invalid_records");
 const c=complete();c[0]=tick(77*H,{payload:JSON.stringify({slot:77*H,policy_id:"old"})});assert.equal(runtimeContinuity(policy,c,now).state,"gaps_detected");
});
test("grace period, newly enrolled policy and disabled schedule",()=>{
 const p={...policy,ts:new Date(99*H+1).toISOString()};
 assert.equal(runtimeContinuity(p,[],100*H+1000).state,"collecting_evidence");
 assert.equal(runtimeContinuity(p,[tick(100*H)],now).state,"collecting_evidence");
 assert.equal(runtimeContinuity({...policy,payload:'{"enabled":false}'},complete(),now).state,"disabled");
 assert.equal(runtimeContinuity(null,[],now).state,"not_configured");
});
test("malformed tick and timestamp are not counted",()=>{
 const a=complete();a[0]=tick(77*H,{payload:"not json"});assert.equal(runtimeContinuity(policy,a,now).invalid_records,1);
 const b=complete();b[0]=tick(77*H,{ts:"invalid"});assert.equal(runtimeContinuity(policy,b,now).state,"invalid_records");
});
