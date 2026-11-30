import {sha,DomainError} from "./core.mjs";
import {validOwnerPassword} from "./auth.mjs";
const NAME="__Host-hq2_session",SECONDS=7*86400,MAX_SESSIONS=16;
const attr="; Path=/; Secure; HttpOnly; SameSite=Strict";
export const clearSessionCookie=()=>NAME+"="+attr+"; Max-Age=0";
export function readSessionCookie(req){
 const raw=req.headers.get("cookie")??"";
 if(raw.length>8192)return null;
 const matches=raw.split(";").map(x=>x.trim()).filter(x=>x.startsWith(NAME+"="));
 if(matches.length!==1)return null;
 const token=matches[0].slice(NAME.length+1);
 return /^[a-f0-9]{64}$/.test(token)?token:null;
}
const digest=(token,password)=>sha("hq2-owner-session-v1:"+token+":"+password);
const stmt=(db,sql,...args)=>db.prepare(sql).bind(...args);
export async function sessionValid(db,req,password,now=Date.now()){
 const token=readSessionCookie(req);
 if(!db||!token||!validOwnerPassword(password))return false;
 const row=await stmt(db,"SELECT expires_ms FROM hq2_owner_sessions_v1 WHERE digest=? AND expires_ms>?",await digest(token,password),now).first();
 return !!row;
}
export async function revokeSession(db,req,password){
 const token=readSessionCookie(req);
 if(db&&token&&validOwnerPassword(password))await stmt(db,"DELETE FROM hq2_owner_sessions_v1 WHERE digest=?",await digest(token,password)).run();
}
export async function issueSession(db,req,password,now=Date.now()){
 if(!db||!validOwnerPassword(password))throw new DomainError("session service unavailable");
 await revokeSession(db,req,password);
 await stmt(db,"DELETE FROM hq2_owner_sessions_v1 WHERE expires_ms<=?",now).run();
 const token=Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>b.toString(16).padStart(2,"0")).join("");
 const expires=now+SECONDS*1000;
 const saved=await stmt(db,"INSERT INTO hq2_owner_sessions_v1(digest,expires_ms) SELECT ?,? WHERE (SELECT count(*) FROM hq2_owner_sessions_v1)<?",await digest(token,password),expires,MAX_SESSIONS).run();
 if(saved.meta.changes!==1)throw new DomainError("session limit reached; sign out of another browser or wait for expiry");
 return {cookie:NAME+"="+token+attr+"; Max-Age="+SECONDS,expires_at:new Date(expires).toISOString()};
}
