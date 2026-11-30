// Owner-only password validation. Reviewer tokens retain their original stronger format.
export function validOwnerPassword(value){
 if(typeof value!=="string"||value.length>256||!value.trim())return false;
 const chars=[...value];
 return chars.length>=10&&chars.length<=128&&!chars.some(c=>{
  const n=c.codePointAt(0);
  return n<32||(n>=127&&n<=159)||(n>=0xd800&&n<=0xdfff)||n===0x2028||n===0x2029;
 });
}
export function ownerAuthorization(password){
 if(!validOwnerPassword(password))throw new Error("Enter the enrolled owner password (10–128 characters)");
 return "HQ2 "+btoa(String.fromCharCode(...new TextEncoder().encode(password)));
}
export function decodeOwnerAuthorization(header){
 // Backward compatibility for previously generated owner tokens only.
 if(/^Bearer [A-Za-z0-9_-]{43,128}$/.test(header))return header.slice(7);
 if(!/^HQ2 [A-Za-z0-9+/]{1,684}={0,2}$/.test(header))return null;
 try{
  const binary=atob(header.slice(4));
  if(btoa(binary)!==header.slice(4))return null;
  const decoded=new TextDecoder("utf-8",{fatal:true,ignoreBOM:true}).decode(Uint8Array.from(binary,c=>c.charCodeAt(0)));
  return validOwnerPassword(decoded)?decoded:null;
 }catch{return null;}
}
