import {verify,DomainError,MAX_EVENTS,POLICY,ZERO,exact} from "./core.mjs";
export async function validateArchive(archive,expectedHead){
 exact(archive,["format","rows","head_hash"]);
 if(typeof expectedHead!=="string"||!/^[a-f0-9]{64}$/.test(expectedHead)||archive.head_hash!==expectedHead||archive.format!==POLICY.format||!Array.isArray(archive.rows)||archive.rows.length<1||archive.rows.length>MAX_EVENTS)throw new DomainError("invalid archive or anchor");
 const keys=new Set(),ids=new Set();
 for(const row of archive.rows){
  exact(row,["seq","event_id","ts","kind","actor","payload","previous_hash","hash","idempotency_key"]);
  if(keys.has(row.idempotency_key)||ids.has(row.event_id))throw new DomainError("duplicate archive identity");
  keys.add(row.idempotency_key);ids.add(row.event_id);
 }
 const proof=await verify(archive.rows);
 if(proof.head_hash!==expectedHead)throw new DomainError("archive anchor mismatch");
 return proof;
}
export async function assembleArchive(readPage,anchor){
 exact(anchor,["events","head_hash"]);
 if(!Number.isSafeInteger(anchor.events)||anchor.events<1||anchor.events>MAX_EVENTS||typeof anchor.head_hash!=="string"||!/^[a-f0-9]{64}$/.test(anchor.head_hash))throw new DomainError("invalid fixed anchor");
 let after=0,prev=ZERO;const rows=[];
 while(after<anchor.events){
  const limit=Math.min(32,anchor.events-after),page=await readPage(after,limit);
  if(page.format!==POLICY.format||page.after!==after||page.previous_hash!==prev||!Array.isArray(page.rows)||page.rows.length!==limit)throw new DomainError("inconsistent export page");
  const proof=await verify(page.rows,prev,after+1);
  if(page.next_cursor!==proof.events||page.proof.head_hash!==proof.head_hash)throw new DomainError("invalid export cursor");
  rows.push(...page.rows);after=proof.events;prev=proof.head_hash;
 }
 const archive={format:POLICY.format,rows,head_hash:anchor.head_hash};
 await validateArchive(archive,anchor.head_hash);
 return archive;
}
