/// <reference types="vite/client" />
import {smallDevice} from './cache.ts';
import type {Manifest} from './catalog.ts';
import {canCompress,canInflate,downloadFile,reusable,storedResponse} from './offline-codec.ts';
import {openPublicManifest,offlinePlan} from './public-integrity.ts';

type Saved={version:string;hash:string;level?:string;sourceInventory?:string;compact?:boolean;bytes?:number;reused?:number;downloaded?:number};
const cacheId=(saved:Saved)=>saved.hash+(saved.compact?':gz':'');
const validHash=(s:unknown)=>typeof s==='string'&&/^[0-9a-f]{64}$/.test(s);
export const validLevel=(s:unknown):s is string=>typeof s==='string'&&/^N[1-5]$/.test(s);

export type OfflineState={active?:Saved;partial:boolean;pending:string[]};
export const available=()=>Boolean(import.meta.env?.PROD&&window.isSecureContext&&
 'serviceWorker' in navigator&&'caches' in window&&'locks' in navigator);
function names(){
 const scope=new URL('./',document.baseURI).href,prefix='jlpt:'+scope+':';
 return {scope,settings:prefix+'settings',pointer:scope+'offline-version',catalog:prefix+'catalog:'};
}
export async function offlineState():Promise<OfflineState>{
 const {settings,pointer,catalog}=names();
 const marker=await caches.match(pointer,{cacheName:settings});
 const active:Saved|undefined=await marker?.json();
 const keys=(await caches.keys()).filter(key=>key.startsWith(catalog));
 const exists=active&&validHash(active.hash)&&/^[0-9a-f]{20}$/.test(active.version)&&keys.includes(catalog+cacheId(active));
 const pending=keys.filter(key=>!active||key!==catalog+cacheId(active)).map(key=>key.slice(catalog.length));
 return {active:exists?active:undefined,partial:!!pending.length,pending};
}
export async function removeOffline(){
 const {settings,catalog}=names();
 return navigator.locks.request(settings,{ifAvailable:true},async lock=>{
  if(!lock)throw Error('busy');
  await caches.delete(settings);
  for(const key of await caches.keys())if(key.startsWith(catalog))await caches.delete(key);
 });
}

function sourceBase(m:Pick<Manifest,'sourceInventory'|'offlineLevel'>){
 const {scope}=names();
 if(m.offlineLevel===undefined)return scope+'data/';
 if(!validLevel(m.offlineLevel)||!validHash(m.sourceInventory))throw Error('Invalid offline level');
 return scope+'offline-levels/'+m.sourceInventory+'/'+m.offlineLevel+'/';
}

export async function selectDownload(m:Manifest,level:string){
 if(m.offlineLevel||!validHash(m.integrityHash))throw Error('Open the full dictionary online');
 let selected=m;
 if(level){
  if(!validLevel(level)||!canInflate())throw Error('Unavailable offline level');
  selected=await openPublicManifest(sourceBase({offlineLevel:level,sourceInventory:m.integrityHash}));
  if(selected.offlineLevel!==level||selected.sourceInventory!==m.integrityHash||selected.snapshot!==m.snapshot||
     selected.entries>m.entries||selected.entries!==selected.levelCount||selected.version===m.version)
   throw Error('Mismatched offline level');
 }
 const {total}=await offlinePlan(sourceBase(selected),selected);
 return {meta:selected,total,id:cacheId({version:selected.version!,hash:selected.integrityHash!,compact:canCompress()||!!level})};
}

// Limit concurrent transfers on small screens. A single oversized shard
// gets its own batch on every device.
export function transferBatches<T extends {bytes:number}>(files:T[],lanes:number){
 const batches:T[][]=[];
 let batch:T[]=[],size=0;
 for(const file of files){
  if(batch.length&&(batch.length>=lanes||size+file.bytes>4*1024*1024)){
   batches.push(batch);batch=[];size=0;
  }
  batch.push(file);size+=file.bytes;
 }
 if(batch.length)batches.push(batch);
 return batches;
}

export async function saveOffline(m:Manifest,signal:AbortSignal,progress:(n:number)=>void){
 const {scope,settings,pointer,catalog}=names(),base=scope+'data/',source=sourceBase(m);
 const {files,total,inventory}=await offlinePlan(source,m);
 const hash=m.integrityHash!,compact=canCompress()||!!m.offlineLevel;
 const saved:Saved={version:m.version!,hash,level:m.offlineLevel,sourceInventory:m.sourceInventory,compact};
 return navigator.locks.request(settings,{ifAvailable:true},async lock=>{
  if(!lock)throw Error('busy');
  signal.throwIfAborted();
  // Re-registering an unchanged URL can immediately return the previous
  // active worker. Pin the URL to the public inventory so a catalog upgrade
  // also installs the new search UI before we switch the offline pointer.
  const script=new URL('offline.js',scope);
  script.searchParams.set('catalog',cacheId(saved));
  const registration=await navigator.serviceWorker.register(script,{scope,updateViaCache:'none'});
  const worker=registration.installing??registration.waiting??registration.active;
  if(worker)await new Promise<void>((resolve,reject)=>{
   const check=()=>{
    if(signal.aborted||worker.state==='redundant'||worker.state==='activated'){
     worker.removeEventListener('statechange',check);
     signal.removeEventListener('abort',check);
     if(worker.state==='activated')resolve();else reject(Error('installation'));
    }
   };
   signal.addEventListener('abort',check);
   worker.addEventListener('statechange',check);check();
  });
  signal.throwIfAborted();
  if(registration.active?.scriptURL!==script.href)throw Error('installation');
  const previous=(await offlineState()).active;
  const key=catalog+cacheId(saved),resume=await caches.has(key),cache=await caches.open(key);
  const prior=previous&&catalog+cacheId(previous)!==key&&previous.level===saved.level?
   await caches.open(catalog+cacheId(previous)):undefined;
  let done=0,stored=inventory.length,reused=0,downloaded=inventory.length;
  const stop=new AbortController(),cancel=AbortSignal.any([signal,stop.signal]);
  async function load(file:typeof files[number]){
   cancel.throwIfAborted();
   const url=base+file.path;
   const existing=resume?await reusable(await cache.match(url),file):undefined;
   let payload=existing;
   if(!payload&&prior&&previous&&(file.path!=='manifest.json'||previous.hash===hash)){
    // Only substitute the version segment. Validate even a byte-identical
    // candidate against the NEW inventory before publishing a generation.
    const oldUrl=file.path==='manifest.json'?url:base+previous.version+file.path.slice(m.version!.length);
    payload=await reusable(await prior.match(oldUrl),file);
   }
   if(payload)reused++;
   else{
    cancel.throwIfAborted();
    payload=await downloadFile(source+file.path,file,cancel);
    downloaded+=file.packedBytes??file.bytes;
   }
   cancel.throwIfAborted();
   if(!existing)await cache.put(url,storedResponse(payload));
   stored+=payload.data.length;
   done+=file.packedBytes??file.bytes;
   progress(done/total);
  }
  const lanes=smallDevice()||typeof matchMedia==='function'&&matchMedia('(max-width: 760px)').matches?2:4;
  for(const batch of transferBatches(files,lanes)){
   const tasks=batch.map(load);
   try{await Promise.all(tasks)}catch(error){stop.abort();await Promise.allSettled(tasks);throw error}
  }
  signal.throwIfAborted();
  await cache.put(base+'catalog-integrity.json',new Response(inventory,{headers:{'Content-Type':'application/json'}}));
  const control=await caches.open(settings);
  signal.throwIfAborted();
  // This single write switches readers only after every file is verified.
  await control.put(pointer,Response.json({...saved,bytes:stored,reused,downloaded}));
  if(previous&&catalog+cacheId(previous)!==key)await caches.delete(catalog+cacheId(previous));
  progress(1);
 });
}
