/// <reference types="vite/client" />
import {smallDevice} from './cache.ts';
import type {Manifest} from './catalog.ts';
import {canCompress,canInflate,downloadFile,reusable,storedResponse} from './offline-codec.ts';
import {openPublicManifest,offlinePlan} from './public-integrity.ts';

import {cacheId,complete,exclusive,inspectPack,names,offlineState,publish,validHash,validLevel,writeCache} from './pack-registry.ts';
import type {Saved} from './pack-registry.ts';
import {currentShell} from './shell-status.ts';
export {offlineState,removeOffline,validLevel} from './pack-registry.ts';
export type {OfflineState} from './pack-registry.ts';

export const available=()=>Boolean(import.meta.env?.PROD&&window.isSecureContext&&
 'serviceWorker' in navigator&&'caches' in window&&'locks' in navigator);

export type Failure='space'|'busy'|'network'|'integrity'|'shell'|'changed'|'storage';
export function failure(e:unknown):Failure{
 if(e instanceof DOMException&&e.name==='QuotaExceededError')return 'space';
 if(e instanceof DOMException&&['SecurityError','InvalidStateError','NotAllowedError'].includes(e.name))return 'storage';
 if(e instanceof Error){
  if(e.message==='storage'||e.message==='busy'||e.message==='changed')return e.message;
  if(e.message==='installation')return 'shell';
  if(e instanceof TypeError||e.name==='TimeoutError'||/^(HTTP |network|Offline download failed)/.test(e.message))return 'network';
 }
 return 'integrity';
}
export async function freeBytes(){
 try{
  const value=await navigator.storage?.estimate?.();
  if(Number.isFinite(value?.quota)&&Number.isFinite(value?.usage))return Math.max(0,value.quota!-value.usage!);
 }catch{/* Estimates are optional. Actual write failures are still handled. */}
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

// Confirm that the active worker can read this exact generation. A window
// read alone did not survive navigation in temporary WebKit contexts.
export function workerReady(worker:ServiceWorker,id:string,signal:AbortSignal){
 return new Promise<void>((resolve,reject)=>{
  const channel=new MessageChannel();
  const finish=(ok:boolean)=>{
   clearTimeout(timer);channel.port1.close();signal.removeEventListener('abort',cancel);
   if(ok)resolve();else reject(signal.aborted?signal.reason:Error('storage'));
  };
  const cancel=()=>finish(false);
  const timer=setTimeout(cancel,10000);
  if(signal.aborted){cancel();return}
  signal.addEventListener('abort',cancel);
  channel.port1.onmessage=e=>finish(e.data?.type==='jlpt-staged'&&e.data.ok===true);
  try{worker.postMessage({type:'jlpt-staged',id},[channel.port2])}catch{cancel()}
 });
}

export async function saveOffline(m:Manifest,signal:AbortSignal,progress:(n:number)=>void){
 const {scope,settings,draft,catalog}=names(),base=scope+'data/',source=sourceBase(m);
 const {files,total,inventory}=await offlinePlan(source,m);
 const hash=m.integrityHash!,compact=canCompress()||!!m.offlineLevel;
 const saved:Saved={version:m.version!,hash,level:m.offlineLevel,sourceInventory:m.sourceInventory,snapshot:m.snapshot,compact};
 return exclusive(async()=>{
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
  if(typeof window!=='undefined'&&!await currentShell())throw Error('installation');
  const state=await offlineState(),previous=state.packs.find(p=>p.level===saved.level);
  // A repair may have exactly the same inventory as the active pack. Never
  // stage any bytes into a committed cache, even during a same-hash repair.
  if(previous&&cacheId(saved)===cacheId(previous))saved.alternate=true;
  if(state.packs.some(p=>cacheId(p)===cacheId(saved)))throw Error('changed');
  const key=catalog+cacheId(saved),resume=await caches.has(key),cache=await caches.open(key);
  const control=await caches.open(settings);
  await writeCache(control,draft+cacheId(saved),Response.json({...saved,bytes:total}));
  const prior=previous&&await caches.has(catalog+cacheId(previous))?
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
   if(!existing)await writeCache(cache,url,storedResponse(payload));
   stored+=payload.data.length;
   done+=file.packedBytes??file.bytes;
   progress(.8*done/total);
  }
  const lanes=smallDevice()||typeof matchMedia==='function'&&matchMedia('(max-width: 760px)').matches?2:4;
  for(const batch of transferBatches(files,lanes)){
   const tasks=batch.map(load);
   try{await Promise.all(tasks)}catch(error){stop.abort();await Promise.allSettled(tasks);throw error}
  }
  signal.throwIfAborted();
  await writeCache(cache,base+'catalog-integrity.json',new Response(inventory,{headers:{'Content-Type':'application/json'}}));
  // Read back each stored block, including the header and inventory, before
  // committing. A write that was lost under storage pressure cannot go live.
  const checked=await inspectPack(saved,signal,n=>progress(.8+.19*n));
  if(!complete(checked))throw Error('integrity');
  signal.throwIfAborted();
  await workerReady(registration.active,cacheId(saved),signal);
  const ready={...saved,bytes:stored,reused,downloaded};
  await publish([...state.packs.filter(p=>p!==previous),ready],ready,signal);
  // Only this scope's superseded generation can be reclaimed.
  if(previous)await caches.delete(catalog+cacheId(previous)).catch(()=>false);
  await control.delete?.(draft+cacheId(saved)).catch(()=>false);
  progress(1);
  return ready;
 });
}
