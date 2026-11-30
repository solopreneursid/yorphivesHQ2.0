import {DomainError,ref,str,sha,exact,reviewerActive} from "./core.mjs";
import {validOwnerPassword} from "./auth.mjs";
const validToken=v=>typeof v==="string"&&/^[A-Za-z0-9_-]{43,128}$/.test(v);
const data=r=>JSON.parse(r.payload);
export async function enroll(j,raw,key,ownerToken){
 const p=exact(raw,["name","credential_sha256"]);
 if(typeof p.credential_sha256!=="string"||!/^[a-f0-9]{64}$/.test(p.credential_sha256)||!validOwnerPassword(ownerToken)||p.credential_sha256===await sha(ownerToken))throw new DomainError("separate reviewer credential digest required");
 const head=await j.storage.head();
 if(!head)throw new DomainError("initialize first");
 const rows=await j.storage.byKind("reviewer_enrolled",32);
 if(rows.length>=32||rows.some(r=>data(r).credential_sha256===p.credential_sha256))throw new DomainError("reviewer limit or duplicate credential");
 return j.record("reviewer_enrolled",{name:str(p.name,80),credential_sha256:p.credential_sha256,independence_verified:false},key,"owner",head.hash);
}
export async function revoke(j,id,key){
 ref(id);
 const head=await j.storage.head();
 if(!head||!await reviewerActive(j.storage,id))throw new DomainError("active reviewer required");
 return j.record("reviewer_revoked",{reviewer_id:id},key,"owner",head.hash);
}
export async function attest(j,id,token,raw,key){
 ref(id);
 if(!validToken(token))throw new DomainError("reviewer authentication required");
 const head=await j.storage.head(),row=await j.storage.byId(id);
 if(!head||row?.kind!=="reviewer_enrolled"||!await reviewerActive(j.storage,id))throw new DomainError("reviewer authentication required");
 const a=await sha(token),b=data(row).credential_sha256;
 let diff=0;for(let n=0;n<64;n++)diff|=a.charCodeAt(n)^b.charCodeAt(n);
 if(diff)throw new DomainError("reviewer authentication required");
 const previous=await j.storage.byKey(key);
 if(!previous&&await j.storage.countActorSince("review","reviewer:"+id,new Date(Date.now()-86400000).toISOString())>=24)throw new DomainError("reviewer daily quota reached");
 const p=exact(raw,["evidence_id","verdict","rationale"]);
 if(!["accepted","rejected"].includes(p.verdict))throw new DomainError("invalid verdict");
 return j.record("review",{evidence_id:ref(p.evidence_id),verdict:p.verdict,rationale:str(p.rationale),assurance:"authenticated_reviewer_attestation",reviewer_id:id,independence_verified:false},key,"reviewer:"+id,head.hash);
}
