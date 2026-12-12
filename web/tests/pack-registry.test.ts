import test from 'node:test';
import type {TestContext} from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {gzipSync} from 'node:zlib';
import {cacheId,names,offlineState,publish,removeOffline,verifyPack,writeCache} from '../src/pack-registry.ts';
import type {Saved} from '../src/pack-registry.ts';
import {failure,freeBytes,workerReady} from '../src/offline.ts';
import {storedResponse,verifyStored} from '../src/offline-codec.ts';

function mock(t:TestContext,key:string,value:unknown){
 const original=Object.getOwnPropertyDescriptor(globalThis,key);
 Object.defineProperty(globalThis,key,{configurable:true,value});
 t.after(()=>{if(original)Object.defineProperty(globalThis,key,original);else Reflect.deleteProperty(globalThis,key)});
}
function storage(t:TestContext){
 const records=new Map<string,Map<string,Response>>();
 const match=async(path:string,{cacheName}:{cacheName:string})=>records.get(cacheName)?.get(path)?.clone();
 mock(t,'document',{baseURI:'https://example.invalid/app/?q=test#review'});
 mock(t,'navigator',{locks:{request:async(_key:string,_opts:unknown,run:Function)=>run(true)}});
 mock(t,'caches',{
  match,keys:async()=>[...records.keys()],has:async(key:string)=>records.has(key),delete:async(key:string)=>records.delete(key),
  async open(key:string){
   const store=records.get(key)??new Map<string,Response>();records.set(key,store);
   return {match:(path:string)=>match(path,{cacheName:key}),delete:async(path:string)=>store.delete(path),
    put:async(path:string,response:Response)=>{store.set(path,response.clone())}};
  }
 });
 return records;
}
const level:Saved={hash:'a'.repeat(64),version:'b'.repeat(20),level:'N5',sourceInventory:'c'.repeat(64),compact:true};
const full:Saved={hash:'d'.repeat(64),version:'e'.repeat(20)};
test('legacy markers are read in place, and abandoned downloads require a separate exact ID',async t=>{
 const records=storage(t);
 const {settings,pointer,catalog}=names();
 assert.equal(pointer,'https://example.invalid/app/offline-version');
 const legacy=await caches.open(settings);
 await legacy.put(pointer,Response.json(level));
 const key=cacheId(level),other=cacheId(full);
 for(const id of [key,other,'unrecognized'])await caches.open(catalog+id);
 await caches.open('other-app');
 const state=await offlineState();
 assert.deepEqual(state.packs,[level]);assert.deepEqual(state.drafts,[{id:other,identified:false}]);
 assert.deepEqual(await (await legacy.match(pointer))!.json(),level);
 await assert.rejects(removeOffline(key,true),/changed/);
 await assert.rejects(removeOffline(other),/changed/);
 await assert.rejects(removeOffline('unrecognized',true),/changed/);
 await removeOffline(other,true);
 assert.equal((await offlineState()).partial,false);
 assert.ok(records.has(catalog+key)&&records.has(catalog+'unrecognized')&&records.has('other-app'));
});
test('failed activation and selective removal never substitute an unverified pack',async t=>{
 storage(t);
 await publish([level,full],level);
 const handle=new AbortController();
 const report=await verifyPack(cacheId(full),handle.signal,undefined,true);
 assert.equal(report.missing,1);assert.deepEqual((await offlineState()).active,level);
 handle.abort();
 await assert.rejects(publish([full],full,handle.signal),{name:'AbortError'});
 assert.deepEqual((await offlineState()).active,level);
 await removeOffline(cacheId(level));
 const state=await offlineState();
 assert.deepEqual(state.packs,[full]);assert.equal(state.active,undefined);
 await assert.rejects(removeOffline(cacheId(level)),/changed/);
});
test('invalid or duplicate registry rows cannot target cache deletion',async t=>{
 const records=storage(t);
 const {settings,pointer,catalog}=names();
 await caches.open(catalog+cacheId(level));
 const control=await caches.open(settings);
 for(const packs of [[level,level],[{...level,level:'N7'}],[{...level,hash:'../'}],[full]]){
  await control.put(pointer,Response.json({...level,schema:2,packs}));
  await assert.rejects(removeOffline(cacheId(level)),/invalid-registry/);
  assert.ok(records.has(catalog+cacheId(level)));
 }
});
test('stored responses distinguish absent, truncated and same-length altered blocks',async()=>{
 const text='valid data'.repeat(250),data=Uint8Array.from(gzipSync(text));
 const file={bytes:text.length,packedBytes:data.length,sha256:createHash('sha256').update(text).digest('hex')};
 const good=storedResponse({data,gzip:true});
 await verifyStored(good.clone(),file);
 await assert.rejects(verifyStored(undefined,file),/missing/);
 await assert.rejects(verifyStored(new Response(data.slice(0,-1),{headers:good.headers}),file),/truncated/);
 await assert.rejects(verifyStored(new Response(text.replace('v','b')),file),/校验/);
 await assert.rejects(verifyStored(good,{...file,sha256:'0'.repeat(64)}),/校验/);
});
test('storage estimates are advisory and rejected writes stay distinct from network failures',async t=>{
 const storage={estimate:async()=>({usage:23,quota:40})};
 mock(t,'navigator',{storage});
 assert.equal(await freeBytes(),17);
 storage.estimate=async()=>{throw Error('permission')};
 assert.equal(await freeBytes(),undefined);
 assert.equal(failure(TypeError('offline')),'network');
 for(const [error,expected] of [[TypeError('write'),'storage'],[new DOMException('quota','QuotaExceededError'),'space']] as const){
  const store={put:async()=>{throw error}} as unknown as Cache;
  await assert.rejects(writeCache(store,'test',new Response('x')),err=>failure(err)===expected);
 }
});

test('the serving worker must acknowledge a staged generation before activation',async()=>{
 const worker=(ok:boolean)=>({postMessage:({type}:{type:string},[port]:MessagePort[])=>{
  port.postMessage({type,ok});port.close();
 }}) as unknown as ServiceWorker;
 const cancel=new AbortController();
 await workerReady(worker(true),cacheId(level),cancel.signal);
 await assert.rejects(workerReady(worker(false),cacheId(level),cancel.signal),/storage/);
 const pending=workerReady(worker(true),cacheId(level),cancel.signal);
 cancel.abort();await assert.rejects(pending,{name:'AbortError'});
});
