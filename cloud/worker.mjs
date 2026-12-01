import {Journal,DomainError,Conflict,RELEASE,sha,exact} from "./core.mjs";
import {D1Storage} from "./d1.mjs";
import {validOwnerPassword,decodeOwnerAuthorization} from "./auth.mjs";
import {business,reconcile} from "./business.mjs";
import {issueSession,sessionValid,revokeSession,clearSessionCookie,readSessionCookie} from "./session.mjs";
import {backupStep,backupStatus,verifyLatestBackup} from "./backup.mjs";
import {intelligenceReport} from "./signals.mjs";
import {marketAssessment} from "./market-assessment.mjs";
import {page,script} from "./console.mjs";
import {loginPage,appPage,founderScript} from "./founder.mjs";
import {founderRecords} from "./founder-records.mjs";
import {portableScript} from "./portable.mjs";
import {enroll,revoke,attest} from "./reviewers.mjs";
import {Intelligence} from "./intelligence.mjs";
import {providerFor,isolationState,SUITE} from "./inference-provider.mjs";
function intelligence(j,env){return new Intelligence(j,{provider:providerFor(env),researchEnabled:env.HQ2_RESEARCH_ENABLED==="true",aiEnabled:env.HQ2_AI_ENABLED==="true",costApproved:env.HQ2_COST_APPROVED==="true"});}
const headers={"cache-control":"no-store","x-robots-tag":"noindex, nofollow","x-content-type-options":"nosniff","x-frame-options":"DENY","referrer-policy":"no-referrer","cross-origin-resource-policy":"same-origin","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"};
const json=(v,status=200,extra={})=>new Response(JSON.stringify(v),{status,headers:{...headers,"content-type":"application/json; charset=utf-8",...extra}});
async function throttle(env){
 if(!env.HQ2_RATE_LIMIT)return env.HQ2_REQUIRE_RATE_LIMIT==="true"?503:0;
 try{const result=await env.HQ2_RATE_LIMIT.limit({key:"hq2-staging-private-api"});return result?.success===true?0:429;}catch{return 503;}
}
async function authenticated(req,env){
 if(!validOwnerPassword(env.HQ2_OWNER_TOKEN))return false;
 const supplied=decodeOwnerAuthorization(req.headers.get("authorization")??"");
 if(supplied===null)return false;
 const [a,b]=await Promise.all([sha(supplied),sha(env.HQ2_OWNER_TOKEN)]);
 let diff=0;for(let i=0;i<64;i++)diff|=a.charCodeAt(i)^b.charCodeAt(i);
 return diff===0;
}
async function input(req){
 if(req.headers.get("content-type")?.split(";")[0]!=="application/json")throw new DomainError("JSON required");
 const reader=req.body?.getReader();if(!reader)throw new DomainError("body required");
 const chunks=[];let size=0;
 try{while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>8192){await reader.cancel();throw new DomainError("body too large");}chunks.push(value);}}
 finally{reader.releaseLock();}
 const all=new Uint8Array(size);let off=0;for(const chunk of chunks){all.set(chunk,off);off+=chunk.length;}
 try{return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(all));}catch{throw new DomainError("invalid JSON");}
}
// Both entry points share the same resumable slot and quotas. A consumed reservation is never retried.
export async function runCycle(j,env,slot,service=intelligence(j,env)){
 const tick=await j.tick(slot);
 const backup=async()=>env.HQ2_BACKUP&&env.HQ2_BACKUP_ENABLED==="true"?backupStep(j,env.HQ2_BACKUP):{state:"disabled"};
 if(tick.state==="capacity_guard")return {...tick,backup:await backup()};
 if(!["recorded","duplicate"].includes(tick.state))return tick;
 const row=await j.storage.byKey("tick:"+slot),policy=await j.storage.latest("schedule");
 if(!row||!policy||!JSON.parse(policy.payload).enabled||JSON.parse(row.payload).policy_id!==policy.event_id)return {state:"schedule_changed"};
 let result,copy;
 try{result=await service.cycle(slot,policy.event_id);}finally{copy=await backup();}
 return {...tick,research:result.research,ai:result.ai,backup:copy};
}
export default {
 async fetch(req,env){
  const url=new URL(req.url),p=url.pathname;
  if(req.method==="GET"&&p==="/health")return json({service:"hq2",release:RELEASE,mode:"cloud_runtime",status:"endpoint_available",operational_readiness_verified:false});
  if(req.method==="GET"&&(p==="/"||p==="/login"))return new Response(loginPage,{headers:{...headers,"content-type":"text/html; charset=utf-8"}});
  if(req.method==="GET"&&p==="/app")return new Response(appPage,{headers:{...headers,"content-type":"text/html; charset=utf-8"}});
  if(req.method==="GET"&&p==="/portable.js")return new Response(portableScript,{headers:{...headers,"content-type":"text/javascript; charset=utf-8"}});
  if(req.method==="GET"&&p==="/founder.js")return new Response(founderScript,{headers:{...headers,"content-type":"text/javascript; charset=utf-8"}});
  if(req.method==="GET"&&p==="/advanced")return new Response(page,{headers:{...headers,"content-type":"text/html; charset=utf-8"}});
  if(req.method==="GET"&&p==="/console.js")return new Response(script,{headers:{...headers,"content-type":"text/javascript; charset=utf-8"}});
  if(!p.startsWith("/api/"))return json({error:"not found"},404);
  const limited=await throttle(env);if(limited)return json({error:limited===429?"Request rate exceeded":"Rate limiter unavailable"},limited);
  if(req.headers.get("sec-fetch-site")==="cross-site"||(req.headers.has("origin")&&req.headers.get("origin")!==url.origin))return json({error:"cross-origin refused"},403);
  if(p==="/api/reviewer/attest"&&req.method==="POST"){
   if(!env.HQ2_DB||!env.HQ2_OWNER_TOKEN)return json({error:"review service unavailable"},503);
   try{
    const auth=req.headers.get("authorization")??"";
    if(!/^Bearer [A-Za-z0-9_-]{43,128}$/.test(auth))return json({error:"review refused"},403);
    const b=exact(await input(req),["reviewer_id","payload","idempotency_key"]);
    return json(await attest(new Journal(new D1Storage(env.HQ2_DB)),b.reviewer_id,auth.slice(7),b.payload,b.idempotency_key));
   }catch(e){return json({error:"review refused"},e instanceof Conflict?409:403);}
  }
  try{
   const login=p==="/api/session/login"&&req.method==="POST",logout=p==="/api/session/logout"&&req.method==="POST";
   const cookie=readSessionCookie(req);
   if((login||logout||cookie&&req.method!=="GET")&&req.headers.get("origin")!==url.origin)return json({error:"same-origin request required"},403);
   if(logout){
    if(!env.HQ2_DB)return json({error:"session service unavailable"},503);
    await revokeSession(env.HQ2_DB,req,env.HQ2_OWNER_TOKEN);
    return json({signed_out:true},200,{"set-cookie":clearSessionCookie()});
   }
   const passwordOK=await authenticated(req,env);
   if(login){
    if(!passwordOK)return json({error:"owner authentication required"},401);
    if(!env.HQ2_DB)return json({error:"session service unavailable"},503);
    const issued=await issueSession(env.HQ2_DB,req,env.HQ2_OWNER_TOKEN);
    return json({authenticated:true,expires_at:issued.expires_at},200,{"set-cookie":issued.cookie});
   }
   if(!passwordOK&&!await sessionValid(env.HQ2_DB,req,env.HQ2_OWNER_TOKEN))return json({error:"owner authentication required"},401);
   if(!env.HQ2_DB)return json({error:"database binding unavailable"},503);
   const j=new Journal(new D1Storage(env.HQ2_DB));
   if(req.method==="GET"&&p==="/api/status"){const service=intelligence(j,env),policy=await j.storage.latest("ai_policy"),qualified=!!service.provider&&service.aiEnabled&&service.costApproved&&!!policy&&JSON.parse(policy.payload).enabled&&await service.qualified(policy);return json({...await j.status(),live_inference_verified:qualified,ai_qualification_suite:SUITE,deployment:{rate_limit_required:env.HQ2_REQUIRE_RATE_LIMIT==="true",rate_limit_bound:!!env.HQ2_RATE_LIMIT,scheduling_enabled:env.HQ2_SCHEDULE_ENABLED==="true",research_enabled:env.HQ2_RESEARCH_ENABLED==="true",ai_enabled:env.HQ2_AI_ENABLED==="true",ai_bound:!!service.provider,ai_isolation:isolationState(env),cost_approved:env.HQ2_COST_APPROVED==="true"}});}
   if(req.method==="GET"&&p==="/api/founder/records")return json(await founderRecords(j));
   if(req.method==="GET"&&p==="/api/intelligence/report")return json(await intelligenceReport(j));
   if(req.method==="GET"&&p==="/api/market/assessment")return json(await marketAssessment(j));
   if(req.method==="GET"&&p==="/api/backup/verify"){if(!env.HQ2_BACKUP)return json({state:"not_bound",latest_segment_verified:false});return json(await verifyLatestBackup(j,env.HQ2_BACKUP));}
   if(req.method==="GET"&&p==="/api/backup/status"){if(!env.HQ2_BACKUP)return json({state:"not_bound"});return json(await backupStatus(env.HQ2_BACKUP));}
   if(req.method==="POST"&&p==="/api/backup"){if(!env.HQ2_BACKUP||env.HQ2_BACKUP_ENABLED!=="true")throw new DomainError("backup gate closed");return json(await backupStep(j,env.HQ2_BACKUP));}
   if(req.method==="POST"&&p==="/api/tick"){
    if(env.HQ2_SCHEDULE_ENABLED!=="true"||env.HQ2_COST_APPROVED!=="true")throw new DomainError("schedule deployment gate closed");
    return json(await runCycle(j,env,Math.floor(Date.now()/3600000)*3600000));
   }
   if(req.method==="GET"&&p==="/api/export")return json(await j.exportPage(Number(url.searchParams.get("after")??0),Number(url.searchParams.get("limit")??16)));
   if(req.method==="POST"&&p==="/api/init")return json(await j.initialize());
   if(req.method==="POST"&&p==="/api/reviewer/enroll"){const b=exact(await input(req),["payload","idempotency_key"]);return json(await enroll(j,b.payload,b.idempotency_key,env.HQ2_OWNER_TOKEN));}
   if(req.method==="POST"&&p==="/api/reviewer/revoke"){const b=exact(await input(req),["reviewer_id","idempotency_key"]);return json(await revoke(j,b.reviewer_id,b.idempotency_key));}
   if(req.method==="POST"&&p==="/api/reconcile")return json(await reconcile(j,await input(req)));
   if(req.method==="POST"&&p==="/api/business"){const b=exact(await input(req),["kind","payload","idempotency_key"]);return json(await business(j,b.kind,b.payload,b.idempotency_key));}
   if(req.method==="POST"&&p==="/api/record"){
    const b=exact(await input(req),["kind","payload","idempotency_key"]);
    return json(await j.add(b.kind,b.payload,b.idempotency_key));
   }
   if(req.method==="POST"&&p==="/api/research"){
    const b=exact(await input(req),["source_id","request_id"]);return json(await intelligence(j,env).collect(b.source_id,b.request_id));
   }
   if(req.method==="POST"&&p==="/api/inference"){
    const b=exact(await input(req),["mode","target","request_id"]);return json(await intelligence(j,env).infer(b.mode,b.target,b.request_id));
   }
   return json({error:"unsupported route or method"},405);
  }catch(e){if(e instanceof Conflict)return json({error:e.message},409);if(e instanceof DomainError)return json({error:e.message},400);return json({error:"runtime operation failed"},503);}
 },
 async scheduled(controller,env){
  // Deployment AND database owner opt-ins required; research separately gated.
  if(env.HQ2_SCHEDULE_ENABLED!=="true"||env.HQ2_COST_APPROVED!=="true"||!env.HQ2_DB)return;
  const slot=Math.floor(controller.scheduledTime/3600000)*3600000;
  const j=new Journal(new D1Storage(env.HQ2_DB));
  await runCycle(j,env,slot);
 }
};
