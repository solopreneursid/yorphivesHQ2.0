import {Journal,DomainError,Conflict,RELEASE,sha,exact} from "./core.mjs";
import {D1Storage} from "./d1.mjs";
import {enroll,revoke,attest} from "./reviewers.mjs";
import {Intelligence,WorkersAIProvider} from "./intelligence.mjs";
function intelligence(j,env){return new Intelligence(j,{provider:env.HQ2_AI?new WorkersAIProvider(env.HQ2_AI):null,researchEnabled:env.HQ2_RESEARCH_ENABLED==="true",aiEnabled:env.HQ2_AI_ENABLED==="true",costApproved:env.HQ2_COST_APPROVED==="true"});}
const headers={"cache-control":"no-store","x-robots-tag":"noindex, nofollow","x-content-type-options":"nosniff","x-frame-options":"DENY","referrer-policy":"no-referrer","cross-origin-resource-policy":"same-origin","content-security-policy":"default-src 'none'; style-src 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"};
const json=(v,status=200)=>new Response(JSON.stringify(v),{status,headers:{...headers,"content-type":"application/json; charset=utf-8"}});
const page=`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>YorpHives HQ2</title><style>body{font:16px system-ui;background:#111b25;color:#edf4fa;max-width:800px;margin:40px auto;padding:16px}input,button{font:inherit;padding:10px}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#202d3b;padding:20px}</style><h1>YorpHives HQ2.0</h1><p>Private cloud runtime. No records are displayed before authentication.</p><label>Owner access token <input id="token" type="password" autocomplete="off"></label> <button id="read">Read status</button><pre id="result" aria-live="polite">Locked</pre><script src="/console.js"></script>`;
const script=`document.getElementById("read").onclick=async()=>{const t=document.getElementById("token");const out=document.getElementById("result");try{const r=await fetch("/api/status",{headers:{Authorization:"Bearer "+t.value},cache:"no-store"});out.textContent=JSON.stringify(await r.json(),null,2);}catch{out.textContent="Unavailable";}finally{t.value="";}};`;
async function authenticated(req,env){
 if(typeof env.HQ2_OWNER_TOKEN!=="string"||!/^[A-Za-z0-9_-]{43,128}$/.test(env.HQ2_OWNER_TOKEN))return false;
 const auth=req.headers.get("authorization")??"";
 if(!/^Bearer [A-Za-z0-9_-]{43,128}$/.test(auth))return false;
 const [a,b]=await Promise.all([sha(auth.slice(7)),sha(env.HQ2_OWNER_TOKEN)]);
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
export default {
 async fetch(req,env){
  const url=new URL(req.url),p=url.pathname;
  if(req.method==="GET"&&p==="/health")return json({service:"hq2",release:RELEASE,mode:"cloud_runtime",status:"endpoint_available",operational_readiness_verified:false});
  if(req.method==="GET"&&p==="/")return new Response(page,{headers:{...headers,"content-type":"text/html; charset=utf-8"}});
  if(req.method==="GET"&&p==="/console.js")return new Response(script,{headers:{...headers,"content-type":"text/javascript; charset=utf-8"}});
  if(!p.startsWith("/api/"))return json({error:"not found"},404);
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
  if(!await authenticated(req,env))return json({error:"owner authentication required"},401);
  if(!env.HQ2_DB)return json({error:"database binding unavailable"},503);
  const j=new Journal(new D1Storage(env.HQ2_DB));
  try{
   if(req.method==="GET"&&p==="/api/status")return json(await j.status());
   if(req.method==="GET"&&p==="/api/export")return json(await j.exportPage(Number(url.searchParams.get("after")??0),Number(url.searchParams.get("limit")??16)));
   if(req.method==="POST"&&p==="/api/init")return json(await j.initialize());
   if(req.method==="POST"&&p==="/api/reviewer/enroll"){const b=exact(await input(req),["payload","idempotency_key"]);return json(await enroll(j,b.payload,b.idempotency_key,env.HQ2_OWNER_TOKEN));}
   if(req.method==="POST"&&p==="/api/reviewer/revoke"){const b=exact(await input(req),["reviewer_id","idempotency_key"]);return json(await revoke(j,b.reviewer_id,b.idempotency_key));}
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
  const tick=await j.tick(slot);
  if(tick.state==="recorded")await intelligence(j,env).cycle(slot);
 }
};
