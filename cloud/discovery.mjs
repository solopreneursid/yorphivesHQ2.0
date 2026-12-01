// Discovery is metadata-only. Never follow catalog-provided URLs or grant collection permissions.
import {DISCOVERY,SOURCES} from "./catalog.mjs";
import {DomainError} from "./core.mjs";
const text=(v,max)=>typeof v==="string"?v.replace(/[\u0000-\u001f\u007f]/g," ").trim().slice(0,max):"";
export function discoverCandidates(id,doc){
 const spec=DISCOVERY[id];if(!Object.hasOwn(DISCOVERY,id))throw new DomainError("unknown discovery catalog");
 const candidates=[];
 if(spec.format==="wdi_catalog"){
  if(!Array.isArray(doc)||!Array.isArray(doc[1])||doc[1].length>5)throw new DomainError("unexpected WDI catalog schema");
  for(const row of doc[1]){
   if(!row||typeof row.id!=="string"||!/^[A-Z0-9_.-]{1,80}$/.test(row.id)||!text(row.name,180)||!text(row.sourceOrganization,180))continue;
   if(String(row.source?.id)!=="2"||Object.values(SOURCES).some(x=>x.series===row.id))continue;
   candidates.push({id:row.id,title:text(row.name,180),origin:text(row.sourceOrganization,180),license:"dataset_terms_unverified",scope:"geographic_coverage_unverified"});
  }
 }else if(spec.format==="ckan_catalog"){
  if(doc?.success!==true||!Array.isArray(doc.result?.results)||doc.result.results.length>3)throw new DomainError("unexpected Canada catalog schema");
  for(const row of doc.result.results){
   if(typeof row?.id!=="string"||!/^[a-f0-9-]{36}$/i.test(row.id)||!text(row.title,180)||!text(row.organization?.title??row.organization?.name,180))continue;
   if(row.private===true||row.state==="deleted")continue;
   candidates.push({id:row.id,title:text(row.title,180),origin:text(row.organization?.title??row.organization?.name,180),license:text(row.license_id,80)||"unverified",scope:"geographic_coverage_unverified"});
  }
 }
 return [...new Map(candidates.map(c=>[c.id,c])).values()].sort((a,b)=>a.id.localeCompare(b.id)).slice(0,5);
}

// Advance within the authorized catalog, never to a URL supplied by a catalog record.
export function catalogPageURL(id,page){
 if(!Object.hasOwn(DISCOVERY,id)||!Number.isSafeInteger(page)||page<1||page>5)throw new DomainError("invalid catalog page");
 const u=DISCOVERY[id].url;if(page===1)return u;
 return DISCOVERY[id].format==="wdi_catalog"?u.replace(/page=1$/,"page="+page):u+"&start="+((page-1)*3);
}
export function catalogPageLimit(id,doc){
 const n=DISCOVERY[id].format==="wdi_catalog"?Number(doc?.[0]?.pages):Math.ceil(Number(doc?.result?.count)/3);
 return Number.isSafeInteger(n)&&n>=1?Math.min(n,5):1;
}
export function nextCatalogPage(finish){
 const p=finish?JSON.parse(finish.payload):null;
 return p?.state==="discovered"&&Number.isSafeInteger(p.catalog_page)&&Number.isSafeInteger(p.catalog_pages)&&p.catalog_page>=1&&p.catalog_pages>=p.catalog_page&&p.catalog_pages<=5?p.catalog_page%p.catalog_pages+1:1;
}
