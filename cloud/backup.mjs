// Incremental provider-separated storage adapter. R2 is not independent of Cloudflare.
import {DomainError,verify,ZERO,MAX_EVENTS,canonical,sha} from "./core.mjs";
const CURSOR="hq2/v4/checkpoint.json",PREFIX="hq2/v4/segments/";
const digest=s=>typeof s==="string"&&/^[a-f0-9]{64}$/.test(s);
const key=(seq,hash)=>PREFIX+String(seq).padStart(5,"0")+"-"+hash+".json";
async function jsonObject(bucket,name,max){
 const obj=await bucket.get(name);if(!obj)return null;
 if(!Number.isSafeInteger(obj.size)||obj.size>max)throw new DomainError("backup object exceeds limit");
 const data=JSON.parse(await obj.text());return {data,etag:obj.etag};
}
export async function backupStep(j,bucket){
 const head=await j.storage.head();if(!head)return {state:"uninitialized"};
 const current=await jsonObject(bucket,CURSOR,2048);
 const old=current?.data??{seq:0,head_hash:ZERO,segment:null};
 if(!Number.isSafeInteger(old.seq)||old.seq<0||old.seq>head.seq||old.seq>MAX_EVENTS||!digest(old.head_hash)||old.segment!==(old.seq?key(old.seq,old.head_hash):null))throw new DomainError("backup checkpoint invalid");
 if(old.seq){
  const row=await j.storage.at(old.seq);
  if(row?.hash!==old.head_hash)throw new DomainError("backup checkpoint diverges from journal");
 }
 if(old.seq===head.seq)return {state:"current",seq:old.seq,head_hash:old.head_hash};
 const rows=(await j.storage.rows(old.seq,Math.min(16,head.seq-old.seq))).map(row=>({...row}));
 if(!rows.length)throw new DomainError("journal page missing");
 const proof=await verify(rows,old.head_hash,old.seq+1);
 const segment={format:"cloud-journal-v4",after:old.seq,previous_hash:old.head_hash,previous_segment:old.segment,rows,head_hash:proof.head_hash};
 const target=key(proof.events,proof.head_hash),body=canonical(segment);
 if(new TextEncoder().encode(body).length>262144)throw new DomainError("backup segment exceeds limit");
 const put=await bucket.put(target,body,{onlyIf:{etagDoesNotMatch:"*"},httpMetadata:{contentType:"application/json"}});
 if(!put){
  const existing=await jsonObject(bucket,target,262144);
  if(!existing||canonical(existing.data)!==body)throw new DomainError("backup segment conflict");
 }
 // Verify the actual stored data before publishing the checkpoint.
 const check=await jsonObject(bucket,target,262144);
 if(!check||await sha(canonical(check.data))!==await sha(body))throw new DomainError("backup readback mismatch");
 const next={seq:proof.events,head_hash:proof.head_hash,segment:target};
 const saved=await bucket.put(CURSOR,canonical(next),{onlyIf:current?{etagMatches:current.etag}:{etagDoesNotMatch:"*"},httpMetadata:{contentType:"application/json"}});
 return saved?{state:"advanced",...next}:{state:"concurrent_checkpoint"};
}
export async function backupStatus(bucket){
 const current=await jsonObject(bucket,CURSOR,2048);
 return current?{state:"checkpoint_present",...current.data,independent_provider:false}:{state:"not_started",independent_provider:false};
}

// Read-only reconstruction. The caller must supply a head independently retained
// outside this bucket. Run in a bounded offline process, not the request handler.
export async function recoverArchive(bucket,anchor){
 if(!anchor||!Number.isSafeInteger(anchor.seq)||anchor.seq<1||anchor.seq>MAX_EVENTS||!digest(anchor.head_hash))throw new DomainError("independent backup anchor required");
 let seq=anchor.seq,hash=anchor.head_hash,expected=key(seq,hash),pages=[],total=0,bytes=0;
 while(seq){
  const object=await jsonObject(bucket,expected,262144);
  if(!object)throw new DomainError("backup segment missing");
  const s=object.data;
  if(s.format!=="cloud-journal-v4"||!Array.isArray(s.rows)||s.rows.length<1||s.rows.length>16||s.head_hash!==hash||!Number.isSafeInteger(s.after)||s.after!==seq-s.rows.length||!digest(s.previous_hash)||s.previous_segment!==(s.after?key(s.after,s.previous_hash):null))throw new DomainError("invalid segment linkage");
  const proof=await verify(s.rows,s.previous_hash,s.after+1);
  if(proof.events!==seq||proof.head_hash!==hash)throw new DomainError("segment integrity mismatch");
  pages.push(s.rows);total+=s.rows.length;bytes+=new TextEncoder().encode(canonical(s)).length;
  if(total>MAX_EVENTS||bytes>512*1024*1024)throw new DomainError("archive capacity exceeded");
  seq=s.after;hash=s.previous_hash;expected=s.previous_segment;
 }
 if(hash!==ZERO||total!==anchor.seq)throw new DomainError("archive does not reach genesis");
 const rows=pages.reverse().flat(),proof=await verify(rows);
 if(proof.head_hash!==anchor.head_hash)throw new DomainError("archive anchor mismatch");
 return {format:"cloud-journal-v4",rows,head_hash:anchor.head_hash};
}

export async function verifyLatestBackup(j,bucket){
 const checkpoint=await backupStatus(bucket);
 if(checkpoint.state!=="checkpoint_present")return {...checkpoint,latest_segment_verified:false};
 const {seq,head_hash,segment}=checkpoint,head=await j.storage.head();
 if(!head||!Number.isSafeInteger(seq)||seq<1||seq>head.seq||!digest(head_hash)||segment!==key(seq,head_hash))throw new DomainError("invalid checkpoint");
 const o=await jsonObject(bucket,segment,262144);if(!o)throw new DomainError("checkpoint segment missing");
 const s=o.data;
 if(s.format!=="cloud-journal-v4"||!Array.isArray(s.rows)||s.rows.length<1||s.rows.length>16||s.after!==seq-s.rows.length||s.head_hash!==head_hash||!digest(s.previous_hash)||s.previous_segment!==(s.after?key(s.after,s.previous_hash):null))throw new DomainError("segment linkage invalid");
 const proof=await verify(s.rows,s.previous_hash,s.after+1);
 if(proof.events!==seq||proof.head_hash!==head_hash||(await j.storage.at(seq))?.hash!==head_hash||(s.after?(await j.storage.at(s.after))?.hash!==s.previous_hash:s.previous_hash!==ZERO))throw new DomainError("backup diverges from journal");
 return {...checkpoint,latest_segment_verified:true,lag_events:head.seq-seq,full_archive_verified:false};
}
