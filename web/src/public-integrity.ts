/** Bind public browser data to one cryptographically verified catalog inventory.
 * This detects mixed snapshots and corrupt shards; it does not authenticate an
 * untrusted origin. The catalog remains served from the trusted website.
 */
import type {Manifest} from './catalog.ts';
import {createAsyncLru} from './cache.ts';
export type Proof={bytes:number;sha256:string;packedBytes?:number};
type Inventory={schema:1;producer:string;files:Record<string,Proof>;groups?:Record<string,number>};
type VerifiedInventory={raw:Uint8Array;value:Inventory};
export type PublicInventoryTransfer={base:string;version:string;integrityHash:string;bytes:Uint8Array};
const HASH=/^[a-f0-9]{64}$/,VERSION=/^[a-f0-9]{20}$/;
const MAX_SHARD=32*1024*1024,MAX_INVENTORY=2*1024*1024;
const inventoryCache=createAsyncLru<VerifiedInventory>(2);
const validObject=(x:unknown):x is Record<string,unknown>=>!!x&&typeof x==='object'&&!Array.isArray(x);
function require(ok:unknown,message:string):asserts ok{if(!ok)throw new Error(message)}
async function sha(raw:Uint8Array){return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',raw as Uint8Array<ArrayBuffer>)),b=>b.toString(16).padStart(2,'0')).join('')}
async function bytes(url:string,max:number,cache:RequestCache='default'){
 const r=await fetch(url,{cache,signal:AbortSignal.timeout(30000)});
 require(r.ok,'HTTP '+r.status+' · '+url);
 const length=Number(r.headers.get('content-length')||0);
 require(length<=max,'词库文件超过大小限制');
 const raw=new Uint8Array(await r.arrayBuffer());
 require(raw.byteLength<=max,'词库文件超过大小限制');
 return raw;
}
function parse(raw:Uint8Array):unknown{return JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(raw))}
function inventory(raw:Uint8Array):Inventory{
 const data=parse(raw);
 require(validObject(data)&&data.schema===1&&typeof data.producer==='string'&&HASH.test(data.producer)&&validObject(data.files),'词库完整性清单无效');
 return data as unknown as Inventory;
}
function proof(inv:Inventory,key:string):Proof|undefined{
 if(!Object.hasOwn(inv.files,key))return undefined;
 const p=inv.files[key];
 require(validObject(p)&&Number.isSafeInteger(p.bytes)&&p.bytes>=0&&p.bytes<=MAX_SHARD&&typeof p.sha256==='string'&&HASH.test(p.sha256),'词库分片校验信息无效');
 return p;
}
export async function checked(raw:Uint8Array,p:Proof|undefined){
 require(p&&raw.byteLength===p.bytes&&await sha(raw)===p.sha256,'词库快照或文件校验不一致，请刷新后重试');
}
function canonicalBase(base:string){
 return new URL(base,typeof document!=='undefined'?document.baseURI:typeof location!=='undefined'?location.href:undefined).href;
}
export function publicInventoryKey(base:string,m:Manifest){
 require(m.mode==='public'&&typeof m.version==='string'&&VERSION.test(m.version)&&typeof m.integrityHash==='string'&&HASH.test(m.integrityHash),'缺少有效词库快照');
 return JSON.stringify([canonicalBase(base),m.version,m.integrityHash]);
}
async function verifiedInventory(base:string,m:Manifest){
 const key=publicInventoryKey(base,m),hash=m.integrityHash;
 return inventoryCache.get(key,async()=>{
  const raw=await bytes(base+'catalog-integrity.json',MAX_INVENTORY,'no-store');
  require(await sha(raw)===hash,'词库已更新，请刷新后重试');
  return {raw,value:inventory(raw)};
 });
}
/** The transferred buffer is always a separate copy; the main cache stays usable. */
export async function exportPublicInventory(base:string,m:Manifest):Promise<PublicInventoryTransfer>{
 const canonical=canonicalBase(base),version=m.version,integrityHash=m.integrityHash;
 const cached=await verifiedInventory(base,m);
 return {base:canonical,version:version!,integrityHash:integrityHash!,bytes:new Uint8Array(cached.raw)};
}
/** A worker receives original bytes, never a trusted-looking parsed object. */
export async function adoptPublicInventory(base:string,m:Manifest,input:unknown){
 const key=publicInventoryKey(base,m),hash=m.integrityHash,version=m.version;
 require(validObject(input)&&Object.keys(input).length===4&&['base','version','integrityHash','bytes'].every(name=>Object.hasOwn(input,name))&&input.base===canonicalBase(base)&&input.version===version&&input.integrityHash===hash&&input.bytes instanceof Uint8Array&&input.bytes.buffer instanceof ArrayBuffer&&input.bytes.byteLength>0&&input.bytes.byteLength<=MAX_INVENTORY,'词库完整性清单交接无效');
 // Copy before the first await: a caller cannot change the bytes between their
 // digest check and JSON parsing. Retain at most two verified inventories.
 const raw=new Uint8Array(input.bytes);
 require(await sha(raw)===hash,'词库完整性清单交接校验不一致');
 const value=inventory(raw);
 await inventoryCache.get(key,async()=>({raw,value}));
}
export async function openPublicManifest(base:string):Promise<Manifest>{
 const [raw,rawInventory]=await Promise.all([bytes(base+'manifest.json',65536,'no-store'),bytes(base+'catalog-integrity.json',MAX_INVENTORY,'no-store')]);
 return verifiedManifest(base,raw,rawInventory);
}
// Use the same parser for a downloaded header and for the on-disk pair.
export async function verifiedManifest(base:string,raw:Uint8Array,rawInventory:Uint8Array,expected?:string){
 require(raw.length<=65536&&rawInventory.length<=MAX_INVENTORY,'Invalid catalog header size');
 const integrityHash=await sha(rawInventory);
 require(!expected||expected===integrityHash,'Invalid offline inventory');
 const inv=inventory(rawInventory);
 await checked(raw,proof(inv,'manifest.json'));
 const value=parse(raw);
 require(validObject(value)&&value.mode==='public'&&typeof value.version==='string'&&VERSION.test(value.version)&&typeof value.snapshot==='string'&&HASH.test(value.snapshot)&&typeof value.entries==='number'&&Number.isSafeInteger(value.entries)&&value.entries>0&&Array.isArray(value.sources)&&value.sources.every(s=>['dictionary','examples','chinese','levels'].includes(String(s)))&&value.sources.includes('dictionary'),'公开词库 manifest 无效');
 if('chineseReferenceCount' in value||'chineseReferenceOnlyCount' in value){
  const n=value.chineseReferenceCount,o=value.chineseReferenceOnlyCount;
  require(typeof n==='number'&&Number.isSafeInteger(n)&&n>=0&&n<=Number(value.entries)&&typeof o==='number'&&Number.isSafeInteger(o)&&o>=0&&o<=n,'中文参考释义数量无效');
 }
 if('chineseSupplementCount' in value||'chineseSupplementEntryCount' in value){
  const n=value.chineseSupplementCount,e=value.chineseSupplementEntryCount;
  require(typeof n==='number'&&Number.isSafeInteger(n)&&n>=0&&typeof e==='number'&&Number.isSafeInteger(e)&&e>=0&&e<=n&&e<=Number(value.entries),'中文补充译文数量无效');
 }
 if('browseIndex' in value||'browseBlockSize' in value)require(value.browseIndex===1&&value.browseBlockSize===960&&value.kanaIndex===true&&value.posIndex===true,'分页浏览能力标记无效');
 if('posMembershipIndex' in value)require(value.posMembershipIndex===1&&value.posIndex===true&&validObject(value.posCounts),'词性成员索引标记无效');
 if('chineseIndex' in value||'chineseBucketCount' in value)require(value.chineseIndex===1&&value.chineseBucketCount===64&&'chineseReferenceCount' in value&&'chineseSupplementCount' in value,'中文分桶能力标记无效');
 if('chineseSearch' in value||'chineseSearchTermBuckets' in value||'chineseSearchEntryBuckets' in value)require(value.chineseSearch===1&&value.chineseSearchTermBuckets===128&&value.chineseSearchEntryBuckets===256,'中文检索能力标记无效');
 if('chineseSearchRevisions' in value)require(value.chineseSearch===1&&value.chineseSearchRevisions===1,'中文修订标记无效');
 if('englishSearch' in value||'englishTermBuckets' in value||'englishPairBuckets' in value)
  require(value.englishSearch===1&&value.englishTermBuckets===251&&value.englishPairBuckets===193,'Invalid English search capability');
 // Optional Japanese capability/schema errors are handled by its loader.
 // They must not hide an otherwise verified legacy dictionary entry.
 if('offlineLevel' in value||'sourceInventory' in value||inv.groups!==undefined){
  require(typeof value.offlineLevel==='string'&&/^N[1-5]$/.test(value.offlineLevel)&&typeof value.sourceInventory==='string'&&HASH.test(value.sourceInventory)&&validObject(inv.groups),'Invalid offline level');
  const names=Object.keys(inv.files);
  require(names.length>1&&names.length<=1024&&names.every(name=>{
   if(name==='manifest.json')return true;
   const p=proof(inv,name);
   return name.startsWith(value.version+'/')&&/^[a-f0-9]{20}\/blocks\/(0|[1-9]\d*)\.json$/.test(name)&&
    !!p&&p.bytes<=8*1024*1024&&typeof p.packedBytes==='number'&&Number.isSafeInteger(p.packedBytes)&&p.packedBytes>0&&p.packedBytes<=8*1024*1024;
  }),'Invalid offline block');
  require(Object.values(inv.groups).every(i=>Number.isSafeInteger(i)&&i>=0&&i<names.length-1&&
    Object.hasOwn(inv.files,value.version+'/blocks/'+i+'.json')),'Invalid offline block index');
 }
 const opened={...value,integrityHash} as unknown as Manifest;
 await inventoryCache.get(publicInventoryKey(base,opened),async()=>({raw:rawInventory,value:inv}));
 return opened;
}
// A single level combines many small logical shards. Verify the block before
// selecting a row. Bound retained decoded blocks separately from search LRUs.
const blocks=createAsyncLru<Record<string,unknown>>(2);
export async function readVerifiedShard<T>(base:string,m:Manifest,path:string,missing=false):Promise<T>{
 const {value:inv}=await verifiedInventory(base,m);
 if(m.offlineLevel){
  const id=inv.groups?.[path];
  if(id===undefined&&missing)return [] as T;
  require(typeof id==='number'&&Number.isSafeInteger(id)&&id>=0,'Missing level data');
  const block=m.version+'/blocks/'+id+'.json';
  const rows=await blocks.get(publicInventoryKey(base,m)+'/'+id,async()=>{
   const p=proof(inv,block);
   require(p&&p.bytes<=8*1024*1024,'Invalid offline block');
   const raw=await bytes(base+block,p.bytes);
   await checked(raw,p);
   const value=parse(raw);
   require(validObject(value),'Invalid block contents');
   return value;
  });
  require(Object.hasOwn(rows,path)&&Array.isArray(rows[path]),'Invalid level data');
  return rows[path] as T;
 }
 const key=m.version+'/'+path,p=proof(inv,key);
 if(!p&&missing)return [] as T;
 require(p,'词库清单缺少分片：'+path);
 const raw=await bytes(base+key,Math.min(MAX_SHARD,p.bytes));
 await checked(raw,p);
 const rows=parse(raw);require(Array.isArray(rows),'词库分片格式无效');
 return rows as T;
}

/** Snapshot-pinned offline export. Never enumerate URLs from the server or
 * follow arbitrary paths from an inventory. Validate every byte before storage. */
export async function offlinePlan(base:string,m:Manifest){
 const {raw,value}=await verifiedInventory(base,m);
 const files=Object.keys(value.files).map(path=>{
  require(path==='manifest.json'||(path.startsWith(m.version+'/')&&/^[a-zA-Z0-9_-]+(?:\/[a-zA-Z0-9_-]+)+\.json$/.test(path)),'Invalid offline path');
  const p=proof(value,path)!;
  return {path,...p};
 });
 const total=files.reduce((n,p)=>n+(p.packedBytes??p.bytes),raw.length);
 require(files.length<=4096&&files.some(p=>p.path==='manifest.json')&&
  files.every(p=>(p.path==='manifest.json'||!m.offlineLevel)?p.packedBytes===undefined:/^[a-f0-9]{20}\/blocks\/\d+\.json$/.test(p.path))&&
  files.reduce((n,p)=>n+p.bytes,raw.length)<=752*1024*1024&&total<=752*1024*1024,'Invalid offline catalog');
 return {files,total,inventory:raw.slice()};
}
export async function offlineBytes(url:string,expected:Proof,signal:AbortSignal,existing?:Response){
 if(existing){
  const raw=new Uint8Array(await existing.arrayBuffer());
  if(raw.length===expected.bytes&&await sha(raw)===expected.sha256)return;
 }
 const response=await fetch(url,{signal:AbortSignal.any([signal,AbortSignal.timeout(45000)]),cache:'no-store',redirect:'error'});
 require(response.ok&&Number(response.headers.get('content-length')||0)<=expected.bytes,'Offline download failed');
 const raw=new Uint8Array(await response.arrayBuffer());
 await checked(raw,expected);
 return raw;
}
