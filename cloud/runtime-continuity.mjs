// Read-only evidence of journal tick continuity. Manual and cron ticks share a writer;
// journal continuity is not independent proof of the invocation transport.
const HOUR=3600000, GRACE=300000, WINDOW=24;
export function runtimeContinuity(schedule,rows,now=Date.now()){
 if(!Number.isSafeInteger(now)||now<0||!Array.isArray(rows)||rows.length>48)throw new TypeError("invalid continuity input");
 const base={window_hours:WINDOW,grace_ms:GRACE,cron_proven:false,production_approved:false};
 if(!schedule)return {...base,state:"not_configured",expected_slots:0,observed_slots:0,missing_slots:[],invalid_records:0};
 let p;try{p=JSON.parse(schedule.payload);}catch{return {...base,state:"invalid_policy"};}
 if(!p||typeof p!=="object"||typeof p.enabled!=="boolean")return {...base,state:"invalid_policy"};
 if(p.enabled!==true)return {...base,state:"disabled",expected_slots:0,observed_slots:0,missing_slots:[],invalid_records:0};
 const activated=Date.parse(schedule.ts);
 if(!Number.isFinite(activated)||activated>now||typeof schedule.event_id!=="string")return {...base,state:"invalid_policy"};
 const last=Math.floor((now-GRACE)/HOUR)*HOUR;
 const first=Math.max(last-(WINDOW-1)*HOUR,Math.ceil(activated/HOUR)*HOUR);
 const expected=[];for(let slot=first;slot<=last;slot+=HOUR)expected.push(slot);
 const expectedSet=new Set(expected),seen=new Set();let invalid=0;
 for(const row of rows){
  let v;try{v=JSON.parse(row.payload);}catch{invalid++;continue;}
  if(v?.policy_id!==schedule.event_id)continue;
  const slot=v.slot,ts=Date.parse(row.ts);
  if(!Number.isSafeInteger(slot)||slot<0||slot%HOUR!==0||!Number.isFinite(ts)||ts<slot||ts>now||row.idempotency_key!=="tick:"+slot||row.kind!=="tick"||row.actor!=="scheduler"){invalid++;continue;}
  if(!expectedSet.has(slot))continue;
  if(seen.has(slot)||ts>=slot+HOUR){invalid++;continue;}
  seen.add(slot);
 }
 const missing=expected.filter(x=>!seen.has(x));
 return {...base,state:invalid?"invalid_records":missing.length?"gaps_detected":expected.length<WINDOW?"collecting_evidence":"continuous_window_observed",expected_slots:expected.length,observed_slots:seen.size,missing_slots:missing,invalid_records:invalid,window_end_ms:expected.length?last:null};
}
