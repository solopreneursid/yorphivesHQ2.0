// Provider boundary. Production uses only an explicitly enrolled separate free-plan account.
import {MODEL} from "./catalog.mjs";
import {DomainError,sha} from "./core.mjs";
export const SUITE="stage-one-v1";
const account=s=>typeof s==="string"&&/^[a-f0-9]{32}$/.test(s);
const bounded=s=>typeof s==="string"&&new TextEncoder().encode(s).length<=4096;
export function outputText(result){
 if(result?.tool_calls?.length||result?.choices?.some?.(x=>x.message?.tool_calls?.length))throw new DomainError("model tool calls prohibited");
 const value=result?.response;
 if(!bounded(value)||!value.trim())throw new DomainError("invalid model response");
 return value.trim();
}
export function modelInput(prompt){
 if(!bounded(prompt)||!prompt.trim())throw new DomainError("inference prompt exceeds budget");
 return {prompt,max_tokens:256,temperature:0.01,stream:false};
}
export function isolationState(env){
 const a=env.HQ2_AI_ISOLATED_ACCOUNT,p=env.HQ2_PRIMARY_ACCOUNT_ID,t=env.HQ2_AI_ISOLATED_TOKEN;
 if(!account(a)||!account(p)||a===p||typeof t!=="string"||!/^[A-Za-z0-9_-]{20,256}$/.test(t)||env.HQ2_AI_FREE_PLAN_ATTESTED!=="true")return "not_enrolled";
 return "separate_account_attested";
}
export class IsolatedAIProvider{
 constructor(env,fetcher=(u,o)=>globalThis.fetch(u,o)){
  if(isolationState(env)!=="separate_account_attested")throw new DomainError("isolated free-plan inference not enrolled");
  this.account=env.HQ2_AI_ISOLATED_ACCOUNT;this.token=env.HQ2_AI_ISOLATED_TOKEN;this.fetcher=fetcher;
 }
 async identity(){return "isolated:"+await sha(this.account+":"+MODEL+":"+SUITE);}
 async complete(prompt){
  const body=modelInput(prompt),controller=new AbortController(),timer=setTimeout(()=>controller.abort(),20000);
  try{
   const url="https://api.cloudflare.com/client/v4/accounts/"+this.account+"/ai/run/"+MODEL;
   const response=await this.fetcher(url,{method:"POST",redirect:"error",headers:{authorization:"Bearer "+this.token,"content-type":"application/json",accept:"application/json"},body:JSON.stringify(body),signal:controller.signal});
   if(!response.ok||response.redirected||!/^application\/json(?:;|$)/i.test(response.headers.get("content-type")??""))throw new DomainError("isolated inference unavailable");
   const reader=response.body?.getReader();if(!reader)throw new DomainError("missing model response");
   const parts=[];let n=0;try{while(true){const {done,value}=await reader.read();if(done)break;n+=value.length;if(n>32768){await reader.cancel();throw new DomainError("model response too large");}parts.push(value);}}finally{reader.releaseLock();}
   const bytes=new Uint8Array(n);let off=0;for(const part of parts){bytes.set(part,off);off+=part.length;}
   const envelope=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes));
   if(envelope.success!==true)throw new DomainError("model request refused");
   return outputText(envelope.result);
  }finally{clearTimeout(timer);}
 }
}
export function providerFor(env){return isolationState(env)==="separate_account_attested"?new IsolatedAIProvider(env):null;}
