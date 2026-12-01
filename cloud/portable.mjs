// Portable encrypted journal snapshot; the recovery passphrase never leaves the browser.
import {canonical,sha,verify,exact,DomainError,MAX_EVENTS,POLICY,ZERO} from "./core.mjs";
import {assembleArchive,validateArchive} from "./archive.mjs";
const PORTABLE_FORMAT="hq2-encrypted-archive-v1",MAX_SNAPSHOT_EVENTS=1024,MAX_PLAIN=16*1024*1024,ITERATIONS=600000;
const encoder=new TextEncoder();
function toBase64(bytes){let out="";for(let i=0;i<bytes.length;i+=32766)out+=btoa(String.fromCharCode(...bytes.subarray(i,i+32766)));return out;}
function fromBase64(s,max){
 if(typeof s!=="string"||s.length>4*Math.ceil(max/3)||!/^[A-Za-z0-9+/]*={0,2}$/.test(s)||s.length%4!==0)throw new DomainError("invalid encrypted data");
 const b=atob(s),out=Uint8Array.from(b,c=>c.charCodeAt(0));if(out.length>max||toBase64(out)!==s)throw new DomainError("invalid encoded bytes");return out;
}
async function recoveryKey(passphrase,salt){
 if(typeof passphrase!=="string"||passphrase.length<16||passphrase.length>128||!passphrase.trim())throw new DomainError("use a separate recovery passphrase of 16–128 characters");
 const material=await crypto.subtle.importKey("raw",encoder.encode(passphrase),"PBKDF2",false,["deriveKey"]);
 return crypto.subtle.deriveKey({name:"PBKDF2",hash:"SHA-256",salt,iterations:ITERATIONS},material,{name:"AES-GCM",length:256},false,["encrypt","decrypt"]);
}
export async function sealArchive(archive,expectedHead,passphrase){
 if(!archive?.rows||archive.rows.length>MAX_SNAPSHOT_EVENTS)throw new DomainError("browser snapshot limit reached");
 await validateArchive(archive,expectedHead);
 const plain=encoder.encode(canonical(archive));if(plain.length>MAX_PLAIN)throw new DomainError("snapshot too large");
 const salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12)),key=await recoveryKey(passphrase,salt);
 const ciphertext=new Uint8Array(await crypto.subtle.encrypt({name:"AES-GCM",iv,additionalData:encoder.encode(PORTABLE_FORMAT),tagLength:128},key,plain));
 return {format:PORTABLE_FORMAT,salt:toBase64(salt),iv:toBase64(iv),ciphertext:toBase64(ciphertext)};
}
export async function openArchive(bundle,expectedHead,passphrase){
 exact(bundle,["format","salt","iv","ciphertext"]);
 if(bundle.format!==PORTABLE_FORMAT)throw new DomainError("unsupported encrypted archive");
 const salt=fromBase64(bundle.salt,16),iv=fromBase64(bundle.iv,12),ciphertext=fromBase64(bundle.ciphertext,MAX_PLAIN+16);
 if(salt.length!==16||iv.length!==12||ciphertext.length<16)throw new DomainError("invalid encrypted archive");
 const key=await recoveryKey(passphrase,salt);let plain;
 try{plain=await crypto.subtle.decrypt({name:"AES-GCM",iv,additionalData:encoder.encode(PORTABLE_FORMAT),tagLength:128},key,ciphertext);}catch{throw new DomainError("incorrect recovery passphrase or damaged archive");}
 const archive=JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(plain));
 if(!archive?.rows||archive.rows.length>MAX_SNAPSHOT_EVENTS)throw new DomainError("snapshot too large");
 await validateArchive(archive,expectedHead);return archive;
}
export async function createPortableSnapshot(readPage,anchor,passphrase){
 if(!Number.isSafeInteger(anchor?.events)||anchor.events<1||anchor.events>MAX_SNAPSHOT_EVENTS)throw new DomainError("portable browser snapshot supports 1–1024 records; larger journals use offline segmented recovery");
 const archive=await assembleArchive(readPage,anchor);
 return sealArchive(archive,anchor.head_hash,passphrase);
}
export const portableScript='"use strict";\n'+
 "const PORTABLE_FORMAT="+JSON.stringify(PORTABLE_FORMAT)+",MAX_SNAPSHOT_EVENTS="+MAX_SNAPSHOT_EVENTS+",MAX_PLAIN="+MAX_PLAIN+",ITERATIONS="+ITERATIONS+",MAX_EVENTS="+MAX_EVENTS+",POLICY="+JSON.stringify(POLICY)+",ZERO="+JSON.stringify(ZERO)+";const encoder=new TextEncoder();\n"+
 [DomainError,canonical,sha,verify,exact,assembleArchive,validateArchive,toBase64,fromBase64,recoveryKey,sealArchive,openArchive,createPortableSnapshot].map(f=>f.toString()).join("\n")+
 "\nglobalThis.HQ2Portable=Object.freeze({createPortableSnapshot,openArchive});";
