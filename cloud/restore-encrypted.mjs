// Offline restore to a new directory; no live credentials, no network or existing DB replacement.
import {readFileSync,lstatSync} from "node:fs";
import {openArchive} from "./portable.mjs";
import {restore} from "./restore.mjs";
try{
 const [source,destination,anchor]=process.argv.slice(2);
 if(!source||!destination||!anchor||!lstatSync(source).isFile()||lstatSync(source).size>24*1024*1024)throw Error("invalid restore input");
 const passphrase=readFileSync(0,"utf8").replace(/\r?\n$/,"");
 const archive=await openArchive(JSON.parse(readFileSync(source,"utf8")),anchor,passphrase);
 console.log(JSON.stringify(await restore(archive,destination,anchor)));
}catch{console.error("Encrypted recovery refused. Check the file, passphrase, independent head and unused destination.");process.exitCode=1;}
