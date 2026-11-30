// No external scripts, script-readable credentials, persistent browser storage or credential logging.
import {validOwnerPassword,ownerAuthorization} from "./auth.mjs";
export const page = `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>YorpHives HQ2 — Staging</title><style>
:root{color-scheme:dark;font:16px system-ui;background:#0e1721;color:#eaf1f7}body{max-width:920px;margin:32px auto;padding:0 20px}h1{margin-bottom:6px}p{line-height:1.5;color:#bdcbd6}section{background:#172432;border:1px solid #344859;border-radius:10px;padding:18px;margin:20px 0}label{display:block;margin:10px 0 4px}input,textarea,select,button{font:inherit;padding:10px;border:1px solid #567084;border-radius:5px;background:#0e1721;color:#fff;box-sizing:border-box}input,textarea,select{width:100%}button{cursor:pointer;background:#255873;margin:8px 8px 0 0}button:disabled{opacity:.5;cursor:not-allowed}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#0e1721;padding:16px;border-radius:6px;max-height:420px;overflow:auto}small{color:#b0c0ce}.warning{color:#f6d49b}fieldset{border:0;padding:0;margin:0} [hidden]{display:none!important}</style>
<h1>YorpHives HQ2.0</h1><p>Private operational staging · founder access</p><p class="warning">Not production-approved. Review live deployment flags before authorizing workloads.</p>
<section><h2>Owner access</h2><div id="loginFields"><p>Use the owner password already saved as HQ2_OWNER_TOKEN in Cloudflare (10–128 characters; special characters and spaces supported). A unique password of at least 15 characters is recommended. Generate a private credential only if you intend to replace the enrolled secret. The generator never sends it anywhere. Login stays active for up to 7 days on this browser unless you sign out or change the owner password.</p><label for="token">Owner password</label><input id="token" type="password" autocomplete="current-password" spellcheck="false"><button id="generate">Generate private credential</button><button id="show">Show / hide</button><button id="connect">Connect</button></div><button id="lock">Sign out</button><p id="auth" role="status">Checking session…</p></section>
<section id="workspace" hidden><h2>Operational status</h2><button id="refresh">Refresh</button><button id="initialize">Initialize empty journal</button><p id="state" role="status"></p><pre id="status">No status loaded.</pre>
<h2>Runtime controls</h2><button id="tick">Run deterministic tick</button><button id="backup">Backup next journal page</button><button id="backupStatus">Read backup status</button><pre id="operation"></pre><h2>Strategic intelligence</h2><p>Read current source health, observations, research questions, corroboration limits and experimental learning. No market demand is assumed.</p><button id="intelligence">Refresh intelligence report</button><label for="sourceId">Research source</label><select id="sourceId"><option value="worldbank-internet">World Bank: internet adoption</option><option value="worldbank-gdp">World Bank: nominal GDP</option><option value="bls-us-unemployment">US BLS: unemployment (new opt-in required)</option></select><button id="collect">Collect authorized source now</button><pre id="intelligenceResult"></pre><h2>Evidence and strategic records</h2><label for="kind">Record type</label><select id="kind"><option value="evidence">Evidence observation</option><option value="review">Owner evidence review</option><option value="worker">Deterministic worker</option><option value="hypothesis">Strategic hypothesis</option><option value="critique">Strategic critique</option><option value="lesson">Organizational lesson</option><option value="projection">Financial projection</option><option value="cash_entry">Cash entry</option><option value="experiment">Experiment plan</option><option value="experiment_result">Experiment result</option><option value="worker_reduction">Pause worker</option><option value="worker_rollback">Restore worker</option><option value="evolution_candidate">Evolution candidate</option><option value="schedule">Schedule policy</option><option value="research_policy">Research source policy</option><option value="ai_policy">Public evidence AI policy</option></select><label for="payload">Record data (JSON)</label><textarea id="payload" rows="7" spellcheck="false"></textarea><small>Review the complete content before submitting. Records are append-only; the submission does not execute external actions.</small><br><button id="record">Record</button><pre id="recordResult"></pre>
<h2>Financial reconciliation preview</h2><p>Compare founder-supplied statement entries with a pinned journal sequence range. No bank connection or independent verification. Amounts are in INR paise. No changes are written.</p><label for="statement">Statement data (JSON)</label><textarea id="statement" rows="7" spellcheck="false"></textarea><button id="reconcile">Compare statement</button><pre id="reconcileResult"></pre><h2>Journal inspection</h2><p>Read a bounded page of private journal records. Page verification is not a complete independently anchored backup.</p><label for="cursor">After event sequence</label><input id="cursor" type="number" min="0" step="1" value="0"><button id="export">Read page</button><pre id="journal"></pre></section>
<script src="/console.js"></script></html>`;
export const script = `"use strict";
${validOwnerPassword.toString()}
${ownerAuthorization.toString()}
const by=id=>document.getElementById(id);
let busy=false,epoch=0,lastSubmission=null;
const examples={
 evidence:{source:"",observation:""},
 review:{evidence_id:"",verdict:"accepted",rationale:""},
 worker:{name:"",role:""},
 hypothesis:{title:"",evidence_id:"",counterargument:"",validation:""},
 critique:{hypothesis_id:"",verdict:"consider",rationale:""},
 lesson:{hypothesis_id:"",observation:"",limitations:""},
 projection:{hypothesis_id:"",evidence_id:"",assumptions:{monthly_units:0,price_paise:0,variable_cost_paise:0,monthly_fixed_paise:0,startup_paise:0,opening_cash_paise:0,months:12}},
 cash_entry:{direction:"in",amount_paise:0,reference:"",evidence_id:""},
 experiment:{hypothesis_id:"",metric:"",direction:"at_least",threshold:0,protocol:""},
 experiment_result:{experiment_id:"",observed:0,evidence_id:"",limitations:""},
 worker_reduction:{worker_id:"",rationale:""},worker_rollback:{reduction_id:"",rationale:""},
 evolution_candidate:{component:"",artifact_sha256:"",rationale:"",evidence_id:""},
 schedule:{enabled:false},research_policy:{source_id:"worldbank-internet",enabled:false},ai_policy:{enabled:false}
};
function clearView(){
 epoch++;lastSubmission=null;by("loginFields").hidden=false;by("token").value="";by("token").type="password";by("workspace").hidden=true;by("auth").textContent="Locked";
 for(const id of ["state","status","recordResult","journal","payload","operation","statement","reconcileResult","intelligenceResult"]) {if(id==="payload"||id==="statement")by(id).value="";else by(id).textContent="";}
 by("cursor").value="0";
}
function setBusy(v){busy=v;for(const id of ["generate","connect","lock","refresh","initialize","record","export","tick","backup","backupStatus","reconcile","intelligence","collect"])by(id).disabled=v;}
async function request(path,method="GET",body,password){
 const mine=epoch;const headers={};
 if(password!==undefined)headers.Authorization=ownerAuthorization(password);
 const options={method,headers,cache:"no-store",credentials:"same-origin",redirect:"error"};
 if(body!==undefined){headers["Content-Type"]="application/json";options.body=JSON.stringify(body);}
 const r=await fetch(path,options);const data=await r.json();
 if(mine!==epoch)throw new Error("Session locked");
 if(r.status===401){clearView();by("auth").textContent=path==="/api/session/login"?"Password not accepted. Check the enrolled Cloudflare secret.":"Signed out. Enter your owner password.";throw new Error("Owner authentication required");}
 if(!r.ok)throw new Error("Request refused ("+r.status+"): "+String(data.error??"Unavailable"));
 return data;
}
async function run(f,target="state"){
 if(busy)return;const mine=epoch;setBusy(true);
 try{await f();}catch(e){if(mine===epoch)by(target).textContent=String(e.message??"Unavailable");}
 finally{setBusy(false);}
}
async function refresh(){
 const s=await request("/api/status");
 by("status").textContent=JSON.stringify(s,null,2);
 by("state").textContent=s.initialized?"Journal initialized":"Database bound; journal not initialized";
 by("initialize").hidden=s.initialized;
}
function example(){by("payload").value=JSON.stringify(examples[by("kind").value],null,2);}
by("generate").onclick=()=>{if(busy)return;const bytes=crypto.getRandomValues(new Uint8Array(32));by("token").value=[...bytes].map(b=>b.toString(16).padStart(2,"0")).join("");by("token").type="text";by("auth").textContent="Generated locally. Save privately; no request made.";};
by("show").onclick=()=>{by("token").type=by("token").type==="password"?"text":"password";};
async function openWorkspace(){
 await refresh();const s=JSON.parse(by("status").textContent);by("statement").value=JSON.stringify({head_hash:s.head_hash,from_seq:1,to_seq:s.events,statement:[]},null,2);by("auth").textContent="Authenticated — remembered on this browser";by("loginFields").hidden=true;by("workspace").hidden=false;example();
}
by("lock").onclick=()=>run(async()=>{
 await request("/api/session/logout","POST");clearView();by("auth").textContent="Signed out";
},"auth");
by("connect").onclick=()=>run(async()=>{
 const entered=by("token").value;if(!validOwnerPassword(entered))throw new Error("Enter the enrolled owner password (10–128 characters)");
 by("token").value="";by("token").type="password";
 await request("/api/session/login","POST",undefined,entered);
 await openWorkspace();
},"auth");
by("token").addEventListener("keydown",e=>{if(e.key==="Enter"){e.preventDefault();by("connect").click();}});
by("refresh").onclick=()=>run(refresh);
by("intelligence").onclick=()=>run(async()=>{by("intelligenceResult").textContent=JSON.stringify(await request("/api/intelligence/report"),null,2);},"intelligenceResult");
by("collect").onclick=()=>run(async()=>{if(!confirm("Collect this authorized public source now, within the daily quota?"))return;by("intelligenceResult").textContent=JSON.stringify(await request("/api/research","POST",{source_id:by("sourceId").value,request_id:crypto.randomUUID()}),null,2);await refresh();},"intelligenceResult");
by("tick").onclick=()=>run(async()=>{if(!confirm("Run deterministic scheduling for the current hourly slot?"))return;by("operation").textContent=JSON.stringify(await request("/api/tick","POST"),null,2);await refresh();},"operation");
by("backup").onclick=()=>run(async()=>{if(!confirm("Copy the next verified journal page into the configured private backup bucket?"))return;by("operation").textContent=JSON.stringify(await request("/api/backup","POST"),null,2);},"operation");
by("backupStatus").onclick=()=>run(async()=>{by("operation").textContent=JSON.stringify(await request("/api/backup/status"),null,2);},"operation");
by("initialize").onclick=()=>run(async()=>{
 if(!confirm("Initialize the new, empty organizational journal? No existing journal will be replaced."))return;
 await request("/api/init","POST");await refresh();
});
by("kind").onchange=example;
by("record").onclick=()=>run(async()=>{
 const kind=by("kind").value,payload=JSON.parse(by("payload").value);
 const signature=JSON.stringify([kind,payload]);
 if(!confirm("Append this record to organizational memory?"))return;
 if(!lastSubmission||lastSubmission.signature!==signature)lastSubmission={signature,key:crypto.randomUUID()};
 const path=["projection","cash_entry","experiment","experiment_result","worker_reduction","worker_rollback","evolution_candidate"].includes(kind)?"/api/business":"/api/record";
 const result=await request(path,"POST",{kind,payload,idempotency_key:lastSubmission.key});
 by("recordResult").textContent=JSON.stringify(result,null,2);lastSubmission=null;await refresh();
},"recordResult");
by("reconcile").onclick=()=>run(async()=>{const input=JSON.parse(by("statement").value);by("reconcileResult").textContent=JSON.stringify(await request("/api/reconcile","POST",input),null,2);},"reconcileResult");
by("export").onclick=()=>run(async()=>{
 const after=Number(by("cursor").value);
 if(!Number.isSafeInteger(after)||after<0)throw new Error("Invalid sequence");
 const data=await request("/api/export?after="+after+"&limit=16");by("journal").textContent=JSON.stringify(data,null,2);
 by("cursor").value=String(data.next_cursor);
},"journal");
window.addEventListener("pagehide",clearView);
window.addEventListener("pageshow",event=>{if(event.persisted)run(openWorkspace,"auth");});
run(openWorkspace,"auth");`;
