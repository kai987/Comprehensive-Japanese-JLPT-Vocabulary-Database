import {decodeStored,verifyStored} from './offline-codec.ts';
import {offlinePlan,verifiedManifest} from './public-integrity.ts';
import type {Manifest} from './catalog.ts';

export type Saved={version:string;hash:string;level?:string;sourceInventory?:string;snapshot?:string;compact?:boolean;
 bytes?:number;reused?:number;downloaded?:number;alternate?:boolean};
export type PartialPack={id:string;level?:string;identified:boolean;bytes?:number};
export type OfflineState={active?:Saved;packs:Saved[];partial:boolean;pending:string[];drafts:PartialPack[]};
export const cacheId=(saved:Saved)=>saved.hash+(saved.compact?':gz':'')+(saved.alternate?':copy':'');
export const validHash=(s:unknown)=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s);
export const validLevel=(s:unknown):s is string=>typeof s==='string'&&/^N[1-5]$/.test(s);
const validId=(s:string)=>/^[0-9a-f]{64}(:gz)?(:copy)?$/.test(s);
export const preference='jlpt-selected-offline-pack-v1';
export function names(){
 const scope=new URL('./',document.baseURI).href,prefix='jlpt:'+scope+':';
 return {scope,settings:prefix+'settings',pointer:scope+'offline-version',catalog:prefix+'catalog:',draft:scope+'offline-draft/'};
}
function validSaved(row:Saved){
 return !!row&&validHash(row.hash)&&/^[0-9a-f]{20}$/.test(row.version)&&
  (row.level===undefined||validLevel(row.level)&&validHash(row.sourceInventory))&&
  (row.snapshot===undefined||validHash(row.snapshot))&&
  (row.compact===undefined||typeof row.compact==='boolean')&&
  (row.alternate===undefined||typeof row.alternate==='boolean');
}
// A V2.6 marker describes one committed pack. Its other generation caches
// are only candidates for revalidation, never implicitly trusted or deleted.
export async function offlineState():Promise<OfflineState>{
 const {settings,pointer,catalog,draft}=names();
 const marker=await caches.match(pointer,{cacheName:settings});
 const saved=await marker?.json();
 const packs:Saved[]=saved?.schema===2?saved.packs:!saved?[]:[saved];
 if(!Array.isArray(packs)||packs.length>6||!packs.every(validSaved)||
    new Set(packs.map(p=>p.level)).size!==packs.length||
    new Set(packs.map(cacheId)).size!==packs.length)throw Error('invalid-registry');
 const active=saved?.hash&&packs.find(p=>cacheId(p)===cacheId(saved));
 if(saved?.hash&&!active)throw Error('invalid-registry');
 const installed=new Set(packs.map(cacheId));
 const pending=(await caches.keys()).filter(key=>key.startsWith(catalog)).map(key=>key.slice(catalog.length))
  .filter(id=>validId(id)&&!installed.has(id));
 const drafts=await Promise.all(pending.map(async id=>{
  const response=await caches.match(draft+id,{cacheName:settings});
  const info=await response?.json().catch(()=>undefined);
  return validSaved(info)&&cacheId(info)===id?{id,identified:true,level:info.level,bytes:info.bytes}:{id,identified:false};
 }));
 return {active:active||undefined,packs,partial:!!pending.length,pending,drafts};
}

export async function exclusive<T>(operation:()=>Promise<T>){
 return navigator.locks.request(names().settings,{ifAvailable:true},async lock=>{
  if(!lock)throw Error('busy');
  return operation();
 });
}

// A rejected Cache.put can also surface as a TypeError. Keep it distinct
// from a failed fetch so that the UI gives actionable recovery instructions.
export async function writeCache(cache:Cache,url:string,response:Response){
 try{await cache.put(url,response)}
 catch(e){
  if(e instanceof DOMException&&e.name==='QuotaExceededError')throw e;
  throw Error('storage',{cause:e});
 }
}

// This is the only commit point. The top-level fields still describe the
// active generation to a worker reading the old one-pack pointer.
export async function publish(packs:Saved[],active?:Saved,signal?:AbortSignal){
 const {settings,pointer}=names();
 const registry=await caches.open(settings);
 signal?.throwIfAborted();
 await writeCache(registry,pointer,Response.json({...active,schema:2,packs}));
}

export type Fault='missing'|'truncated'|'altered';
function reason(e:unknown):Fault{
 return e instanceof Error&&(e.message==='missing'||e.message==='truncated')?e.message:'altered';
}
export type Inspection={missing:number;truncated:number;altered:number;checked:number};
export const complete=(report:Inspection)=>!report.missing&&!report.altered&&!report.truncated;

export async function savedManifest(pack:Saved){
 const {scope,catalog}=names(),key=catalog+cacheId(pack);
 if(!await caches.has(key))throw Error('missing');
 const cache=await caches.open(key);
 const base=scope+'data/';
 const raw=await decodeStored(await cache.match(base+'manifest.json'),65536);
 const inv=await decodeStored(await cache.match(base+'catalog-integrity.json'),2*1024*1024);
 const meta=await verifiedManifest(base,raw,inv,pack.hash);
 if(meta.version!==pack.version||meta.offlineLevel!==pack.level||meta.sourceInventory!==pack.sourceInventory||
   pack.snapshot&&meta.snapshot!==pack.snapshot)throw Error('altered');
 return {meta,base,cache};
}
export async function inspectPack(pack:Saved,signal:AbortSignal,progress:(n:number)=>void=()=>{}){
 const report:Inspection={missing:0,truncated:0,altered:0,checked:0};
 try{
  const {meta,base,cache}=await savedManifest(pack);
  const {files}=await offlinePlan(base,meta);
  for(const file of files){
   signal.throwIfAborted();
   try{await verifyStored(await cache.match(base+file.path),file)}
   catch(e){report[reason(e)]++}
   progress(++report.checked/files.length);
  }
 }catch(e){signal.throwIfAborted();report[reason(e)]++}
 signal.throwIfAborted();
 return report;
}
function current(state:OfflineState,id:string){
 const pack=state.packs.find(p=>cacheId(p)===id);
 if(!pack)throw Error('changed');
 return pack;
}
export function verifyPack(id:string,signal:AbortSignal,progress?:(n:number)=>void,activate=false){
 return exclusive(async()=>{
  const state=await offlineState(),pack=current(state,id);
  const report=await inspectPack(pack,signal,progress);
  signal.throwIfAborted();
  if(activate&&complete(report))await publish(state.packs,pack,signal);
  return report;
 });
}
export function removeOffline(id?:string,partial=false){
 return exclusive(async()=>{
  const state=await offlineState();
  const {catalog,settings,draft}=names();
  const selected=id??(state.active&&cacheId(state.active));
  if(!selected||!validId(selected))throw Error('changed');
  if(partial){
   if(!state.pending.includes(selected))throw Error('changed');
  }else{
   const pack=current(state,selected);
   const rest=state.packs.filter(p=>p!==pack);
   // Do not serve an arbitrary substitute after removing the selected level.
   // Keep other packs selectable even if no dictionary is currently active.
   await publish(rest,state.active===pack?undefined:state.active);
  }
  await caches.delete(catalog+selected);
  if(!state.packs.length||!partial&&state.packs.length===1){
   if(!(await offlineState()).partial)await caches.delete(settings);
  }else{
   const control=await caches.open(settings);
   await control.delete?.(draft+selected);
  }
 });
}
export function useSaved(){
 try{return sessionStorage.getItem(preference)==='yes'}catch{return false}
}
export function preferSaved(value:boolean){
 try{if(value)sessionStorage.setItem(preference,'yes');else sessionStorage.removeItem(preference)}catch{/* Storage may be disabled. */}
}
export async function selectedManifest():Promise<Manifest|undefined>{
 if(typeof caches==='undefined')return;
 const {active}=await offlineState();
 if(!active)return;
 return (await savedManifest(active)).meta;
}
