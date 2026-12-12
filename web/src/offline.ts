/// <reference types="vite/client" />
import type {Manifest} from './catalog.ts';
import {offlineBytes,offlinePlan} from './public-integrity.ts';

type Saved={version:string;hash:string};
export type OfflineState={active?:Saved;partial:boolean};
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
 const exists=active&&keys.includes(catalog+active.hash);
 return {active:exists?active:undefined,partial:keys.some(key=>key!==catalog+active?.hash)};
}
export async function removeOffline(){
 const {settings,catalog}=names();
 return navigator.locks.request(settings,{ifAvailable:true},async lock=>{
  if(!lock)throw Error('busy');
  await caches.delete(settings);
  for(const key of await caches.keys())if(key.startsWith(catalog))await caches.delete(key);
 });
}
export async function saveOffline(m:Manifest,signal:AbortSignal,progress:(n:number)=>void){
 const {scope,settings,pointer,catalog}=names();
 const base=scope+'data/';
 const {files,total,inventory}=await offlinePlan(base,m);
 const hash=m.integrityHash!;
 return navigator.locks.request(settings,{ifAvailable:true},async lock=>{
  if(!lock)throw Error('busy');
  // Re-registering an unchanged URL can immediately return the previous
  // active worker. Pin the URL to the public inventory so a catalog upgrade
  // also installs the new search UI before we switch the offline pointer.
  const script=new URL('offline.js',scope);
  script.searchParams.set('catalog',hash);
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
  const key=catalog+hash,resume=await caches.has(key),cache=await caches.open(key);
  const headers={'Content-Type':'application/json'};
  let cursor=0,done=0;
  const stop=new AbortController(),cancel=AbortSignal.any([signal,stop.signal]);
  async function load(){
   while(cursor<files.length){
    cancel.throwIfAborted();
    const file=files[cursor++],url=base+file.path;
    const raw=await offlineBytes(url,file,cancel,resume?await cache.match(url):undefined);
    if(raw)await cache.put(url,new Response(raw,{headers}));
    done+=file.bytes;
    progress(done/total);
   }
  }
  const tasks=Array.from({length:6},load);
  try{await Promise.all(tasks)}
  catch(error){stop.abort();await Promise.allSettled(tasks);throw error}
  signal.throwIfAborted();
  await cache.put(base+'catalog-integrity.json',new Response(inventory,{headers}));
  const previous=await offlineState();
  const control=await caches.open(settings);
  signal.throwIfAborted();
  // A single pointer change publishes a complete generation. Interrupted
  // downloads remain resumable and leave the last working snapshot intact.
  await control.put(pointer,Response.json({version:m.version,hash}));
  if(previous.active&&previous.active.hash!==hash)await caches.delete(catalog+previous.active.hash);
  progress(1);
 });
}
