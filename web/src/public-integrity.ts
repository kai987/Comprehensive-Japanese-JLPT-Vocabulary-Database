/** Bind public browser data to one cryptographically verified catalog inventory.
 * This detects mixed snapshots and corrupt shards; it does not authenticate an
 * untrusted origin. The catalog remains served from the trusted website.
 */
import type {Manifest} from './catalog.ts';
import {createAsyncLru} from './cache.ts';
type Proof={bytes:number;sha256:string};
type Inventory={schema:1;producer:string;files:Record<string,Proof>};
const HASH=/^[a-f0-9]{64}$/,VERSION=/^[a-f0-9]{20}$/;
const MAX_SHARD=32*1024*1024,MAX_INVENTORY=2*1024*1024;
const inventoryCache=createAsyncLru<Inventory>(2);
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
async function checked(raw:Uint8Array,p:Proof|undefined){
 require(p&&raw.byteLength===p.bytes&&await sha(raw)===p.sha256,'词库快照或文件校验不一致，请刷新后重试');
}
function inventoryKey(base:string,hash:string){return base+'|'+hash}
export async function openPublicManifest(base:string):Promise<Manifest>{
 const [raw,rawInventory]=await Promise.all([bytes(base+'manifest.json',65536,'no-store'),bytes(base+'catalog-integrity.json',MAX_INVENTORY,'no-store')]);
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
 if('chineseIndex' in value||'chineseBucketCount' in value)require(value.chineseIndex===1&&value.chineseBucketCount===64&&'chineseReferenceCount' in value&&'chineseSupplementCount' in value,'中文分桶能力标记无效');
 const integrityHash=await sha(rawInventory);
 await inventoryCache.get(inventoryKey(base,integrityHash),async()=>inv);
 return {...value,integrityHash} as unknown as Manifest;
}
export async function readVerifiedShard<T>(base:string,m:Manifest,path:string,missing=false):Promise<T>{
 require(m.mode==='public'&&typeof m.version==='string'&&VERSION.test(m.version)&&typeof m.integrityHash==='string'&&HASH.test(m.integrityHash),'缺少有效词库快照');
 const hash=m.integrityHash;
 const inv=await inventoryCache.get(inventoryKey(base,hash),async()=>{
  const raw=await bytes(base+'catalog-integrity.json',MAX_INVENTORY,'no-store');
  require(await sha(raw)===hash,'词库已更新，请刷新后重试');
  return inventory(raw);
 });
 const key=m.version+'/'+path,p=proof(inv,key);
 if(!p&&missing)return [] as T;
 require(p,'词库清单缺少分片：'+path);
 const raw=await bytes(base+key,Math.min(MAX_SHARD,p.bytes));
 await checked(raw,p);
 const rows=parse(raw);require(Array.isArray(rows),'词库分片格式无效');
 return rows as T;
}
