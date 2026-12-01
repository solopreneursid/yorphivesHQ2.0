// Offline Node/SQLite recovery: new directory only, never changes live state.
import {readFileSync,mkdirSync,chmodSync,rmSync,lstatSync,realpathSync} from "node:fs";
import {resolve,dirname,join} from "node:path";
import {DatabaseSync} from "node:sqlite";
import {pathToFileURL} from "node:url";
import {validateArchive} from "./archive.mjs";
import {verify,FIRST_SEGMENT_LIMIT} from "./core.mjs";
const schema=readFileSync(new URL("./schema.sql",import.meta.url),"utf8");
export async function restore(archive,destination,expectedHead){
 const proof=await validateArchive(archive,expectedHead);
 const root=resolve(destination),parent=dirname(root);
 if(realpathSync(parent)!==parent||!lstatSync(parent).isDirectory())throw new Error("real parent directory required");
 mkdirSync(root,{mode:0o700});let db;
 try{
  const path=join(root,"hq2.sqlite3");db=new DatabaseSync(path);chmodSync(path,0o600);
  db.exec(schema);db.exec("BEGIN IMMEDIATE");
  const stmt=db.prepare("INSERT INTO hq2_events_v4(seq,event_id,ts,kind,actor,payload,previous_hash,hash,idempotency_key) VALUES(?,?,?,?,?,?,?,?,?)");
  const cont=db.prepare("INSERT INTO hq2_events_v4_continuation(seq,event_id,ts,kind,actor,payload,previous_hash,hash,idempotency_key) VALUES(?,?,?,?,?,?,?,?,?)");
  for(const e of archive.rows)(e.seq<=FIRST_SEGMENT_LIMIT?stmt:cont).run(e.seq,e.event_id,e.ts,e.kind,e.actor,e.payload,e.previous_hash,e.hash,e.idempotency_key);
  const checked=await verify(db.prepare("SELECT * FROM hq2_journal_v4 ORDER BY seq").all());
  if(checked.head_hash!==expectedHead||db.prepare("PRAGMA integrity_check").get().integrity_check!=="ok")throw new Error("recovery verification failed");
  db.exec("COMMIT");db.close();db=null;
  return {state:"isolated_recovery_verified",events:proof.events,head_hash:expectedHead,live_database_modified:false};
 }catch(e){if(db)db.close();rmSync(root,{recursive:true,force:true});throw e;}
}
if(process.argv[1]&&import.meta.url===pathToFileURL(resolve(process.argv[1])).href){
 try{
  const [source,destination,anchor]=process.argv.slice(2);
  if(!source||!destination||!anchor||!lstatSync(source).isFile()||lstatSync(source).size>512*1024*1024)throw new Error("archive, new destination and independent head required");
  console.log(JSON.stringify(await restore(JSON.parse(readFileSync(source,"utf8")),destination,anchor)));
 }catch{console.error("Recovery refused.");process.exitCode=1;}
}
