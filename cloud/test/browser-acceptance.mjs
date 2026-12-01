// Real Chromium browser on an isolated SQLite fixture, never the production journal.
import assert from "node:assert/strict";
import {readFileSync,mkdtempSync,rmSync} from "node:fs";
import {tmpdir} from "node:os";
import {join} from "node:path";
import {spawn} from "node:child_process";
import {createServer} from "node:http";
import {DatabaseSync} from "node:sqlite";
import {Journal} from "../core.mjs";
import {D1Storage} from "../d1.mjs";
import worker from "../worker.mjs";
const password="BrowserFixture!2026",db=new DatabaseSync(":memory:");
db.exec(readFileSync(new URL("../schema.sql",import.meta.url),"utf8"));
const binding={prepare(sql){const stmt=db.prepare(sql);return {bind(...args){return {async first(){return stmt.get(...args)??null},async all(){return {results:stmt.all(...args)}},async run(){return {meta:{changes:Number(stmt.run(...args).changes)}}}}}}}};
const j=new Journal(new D1Storage(binding));await j.initialize();
await j.add("schedule",{enabled:true},"fixture-schedule");await j.tick(Math.floor(Date.now()/3600000)*3600000);
const env={HQ2_DB:binding,HQ2_OWNER_TOKEN:password,HQ2_SCHEDULE_ENABLED:"true",HQ2_COST_APPROVED:"true"};
const server=createServer(async(req,res)=>{try{const chunks=[];for await(const c of req)chunks.push(c);
 const body=Buffer.concat(chunks),opts={method:req.method,headers:req.headers};
 if(!["GET","HEAD"].includes(req.method)&&body.length)opts.body=body;
 const out=await worker.fetch(new Request("http://"+req.headers.host+req.url,opts),env);
 res.writeHead(out.status,Object.fromEntries(out.headers));res.end(Buffer.from(await out.arrayBuffer()));
 }catch{res.writeHead(500);res.end("fixture error");}});
await new Promise(resolve=>server.listen(0,"127.0.0.1",resolve));
const origin="http://127.0.0.1:"+server.address().port,profile=mkdtempSync(join(tmpdir(),"hq2-chrome-"));
// Observe the actual DevTools HTTP service rather than assuming its profile marker
// appears promptly on every Chromium build. Keep the fixture local and ephemeral.
const chrome=spawn(process.env.CHROME_BIN||"google-chrome",["--headless=new","--no-sandbox","--disable-dev-shm-usage","--disable-background-networking","--no-first-run","--no-default-browser-check","--remote-debugging-address=127.0.0.1","--remote-debugging-port=0","--user-data-dir="+profile,"about:blank"],{stdio:["ignore","ignore","pipe"]});
let diagnostics="",launchError=null;
chrome.stderr.on("data",b=>{diagnostics=(diagnostics+b.toString("utf8")).slice(-8192);});
chrome.on("error",e=>{launchError=e;});
const delay=ms=>new Promise(r=>setTimeout(r,ms));
async function wait(fn,label,timeout=10000){const until=Date.now()+timeout;while(Date.now()<until){if(launchError||chrome.exitCode!==null)throw Error("Chrome exited during "+label+": "+(launchError?.message??chrome.exitCode)+"\n"+diagnostics);try{const r=await fn();if(r)return r;}catch{}await delay(100);}throw Error("Timed out: "+label+(label==="Chrome DevTools"?"\n"+diagnostics:""));}
let ws;
try{
 const target=await wait(async()=>{
  let port=Number(diagnostics.match(/DevTools listening on ws:\/\/127\.0\.0\.1:(\d+)\//)?.[1]);
  if(!Number.isInteger(port)||port<1){try{port=Number(readFileSync(join(profile,"DevToolsActivePort"),"utf8").split("\n")[0]);}catch{return null;}}
  if(!Number.isInteger(port)||port<1||port>65535)return null;
  const response=await fetch("http://127.0.0.1:"+port+"/json/list",{signal:AbortSignal.timeout(1000)});
  if(!response.ok)return null;
  const pages=await response.json();return pages.find(p=>p.type==="page"&&typeof p.webSocketDebuggerUrl==="string");
 },"Chrome DevTools",30000);
 ws=new WebSocket(target.webSocketDebuggerUrl);await new Promise((resolve,reject)=>{ws.addEventListener("open",resolve,{once:true});ws.addEventListener("error",reject,{once:true});});
 let seq=0;const pending=new Map(),errors=[];
 ws.addEventListener("message",event=>{const m=JSON.parse(event.data);if(m.id){const p=pending.get(m.id);if(p){pending.delete(m.id);m.error?p.reject(Error(m.error.message)):p.resolve(m.result);}}else if(m.method==="Runtime.exceptionThrown")errors.push(m.params.exceptionDetails.text);});
 const cdp=(method,params={})=>new Promise((resolve,reject)=>{const id=++seq;pending.set(id,{resolve,reject});ws.send(JSON.stringify({id,method,params}));});
 const evaluate=async expression=>{const r=await cdp("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.text);return r.result.value;};
 await cdp("Runtime.enable");await cdp("Page.enable");
 await cdp("Emulation.setDeviceMetricsOverride",{width:390,height:844,deviceScaleFactor:2,mobile:true});
 await cdp("Page.navigate",{url:origin+"/"});
 await wait(()=>evaluate("document.getElementById('message')?.textContent.includes('Enter your password')"),"login page");
 await evaluate("document.getElementById('password').value="+JSON.stringify(password)+";document.getElementById('login').click();true");
 await wait(()=>evaluate("location.pathname==='/app'&&document.getElementById('workspace')?.hidden===false"),"authenticated workspace");
 assert.equal(await evaluate("document.querySelector('#briefingRoles').children.length"),10);
 for(const width of [360,390,768,1280]){
  await cdp("Emulation.setDeviceMetricsOverride",{width,height:844,deviceScaleFactor:1,mobile:width<800});
  for(const view of ["overview","research","strategy","finance","workforce","system"]){
   await evaluate("document.querySelector('[data-nav="+view+"]' ).click();true");
   await wait(()=>evaluate("document.getElementById("+JSON.stringify(view)+")?.hidden===false"),view);
   assert.equal(await evaluate("document.documentElement.scrollWidth<=window.innerWidth+1"),true,"horizontal overflow at "+width+" "+view);
  }
 }
 await cdp("Page.reload");await wait(()=>evaluate("location.pathname==='/app'&&document.getElementById('workspace')?.hidden===false"),"session after reload");
 const portable=await evaluate("(async()=>{const s=await fetch('/api/status').then(r=>r.json());const anchor={events:s.events,head_hash:s.head_hash};const password='Browser recovery fixture 2026';const b=await HQ2Portable.createPortableSnapshot((a,l)=>fetch('/api/export?after='+a+'&limit='+l).then(r=>r.json()),anchor,password);const restored=await HQ2Portable.openArchive(b,anchor.head_hash,password);return restored.rows.length===anchor.events&&restored.head_hash===anchor.head_hash&&!JSON.stringify(b).includes('genesis');})()");
 assert.equal(portable,true);
 console.log("Browser encrypted recovery round trip passed.");
 await evaluate("document.getElementById('logout').click();true");await wait(()=>evaluate("location.pathname==='/'&&document.getElementById('password')!==null"),"sign out");
 assert.equal(await evaluate("fetch('/api/status',{cache:'no-store'}).then(r=>r.status)"),401);
 assert.deepEqual(errors,[]);
 console.log("Browser acceptance: Chromium authenticated login, persistent reload, sign-out, ten specialist cards and six views at 360/390/768/1280px passed.");
}finally{if(ws)ws.close();chrome.kill("SIGTERM");await Promise.race([new Promise(r=>chrome.once("exit",r)),delay(1000)]);server.closeAllConnections();await new Promise(r=>server.close(r));db.close();rmSync(profile,{recursive:true,force:true,maxRetries:3,retryDelay:100});}
