import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {openPublicManifest,offlinePlan,offlineBytes} from '../src/public-integrity.ts';
import {offlineState,saveOffline,removeOffline} from '../src/offline.ts';
const proof=(text:string)=>({bytes:Buffer.byteLength(text),sha256:createHash('sha256').update(text).digest('hex')});
const base='https://example.invalid/dictionary/data/';
function snapshot(version:string,extra=''){
 const data:Record<string,string>={
  'manifest.json':JSON.stringify({mode:'public',snapshot:'1'.repeat(64),version,entries:1,sources:['dictionary']}),
  [version+'/entries/0.json']:'[1]',[version+'/search/0.json']:'[2]'
 };
 if(extra)data[extra]='[]';
 data['catalog-integrity.json']=JSON.stringify({schema:1,producer:'2'.repeat(64),files:Object.fromEntries(Object.entries(data).map(([k,v])=>[k,proof(v)]))});
 return data;
}
test('rejects traversal, external, private and wrong-version paths before download',async()=>{
 const prior=globalThis.fetch,v='a'.repeat(20);
 try{
  for(const name of [v+'/../other.json','https://example.invalid/private.json','private.sqlite','b'.repeat(20)+'/entries/0.json']){
   const data=snapshot(v,name);
   globalThis.fetch=async url=>new Response(data[String(url).slice(base.length)]);
   const m=await openPublicManifest(base);
   await assert.rejects(offlinePlan(base,m),/Invalid offline path/);
  }
 }finally{globalThis.fetch=prior}
});
test('resume reuses only matching bytes and rejects a wrong same-size response',async()=>{
 const prior=globalThis.fetch,signal=new AbortController().signal;
 let count=0;
 globalThis.fetch=async()=>{count++;return new Response('[2]')};
 try{
  assert.equal(await offlineBytes(base,proof('[1]'),signal,new Response('[1]')),undefined);
  assert.equal(count,0);
  await assert.rejects(offlineBytes(base,proof('[1]'),signal,new Response('[3]')),/校验/);
  assert.equal(count,1);
 }finally{globalThis.fetch=prior}
});
test('a failed update keeps the prior generation and retry publishes only complete verified data',async t=>{
 const stores=new Map<string,Map<string,Response>>();
 const cacheStorage={
  async open(key:string){
   const store=stores.get(key)??new Map<string,Response>();stores.set(key,store);
   return {match:async(path:string)=>store.get(path)?.clone(),put:async(path:string,r:Response)=>{store.set(path,r.clone())}};
  },
  async keys(){return [...stores.keys()]},
  async has(key:string){return stores.has(key)},
  async delete(key:string){return stores.delete(key)},
  async match(path:string,opts:{cacheName:string}){return stores.get(opts.cacheName)?.get(path)?.clone()}
 };
 const mock=(key:string,value:unknown)=>{
  const d=Object.getOwnPropertyDescriptor(globalThis,key);
  Object.defineProperty(globalThis,key,{configurable:true,value});
  t.after(()=>{if(d)Object.defineProperty(globalThis,key,d);else Reflect.deleteProperty(globalThis,key)});
 };
 mock('caches',cacheStorage);
 mock('document',{baseURI:'https://example.invalid/dictionary/?q=私'});
 const scripts:string[]=[];
 let stale=false;
 mock('navigator',{serviceWorker:{register:async(url:URL)=>{
  scripts.push(url.href);
  const scriptURL=stale?scripts[0]:url.href;
  return {active:Object.assign(new EventTarget(),{state:'activated',scriptURL})};
 }},locks:{request:async(_k:string,_opts:unknown,run:Function)=>run(true)}});
 const v1='1'.repeat(20),v2='2'.repeat(20);
 let data=snapshot(v1);
 mock('fetch',async(url:string)=>new Response(data[url.slice(base.length)]));
 const save=async()=>saveOffline(await openPublicManifest(base),new AbortController().signal,()=>{});
 await cacheStorage.open('unrelated');
 await save();
 assert.equal((await offlineState()).active?.version,v1);
 data=snapshot(v2);
 stale=true;
 await assert.rejects(save(),/installation/);
 assert.notEqual(scripts[0],scripts[1]);
 assert.equal(new URL(scripts[1]).pathname,'/dictionary/offline.js');
 assert.deepEqual([...new URL(scripts[1]).searchParams.keys()],['catalog']);
 assert.equal((await offlineState()).active?.version,v1);
 stale=false;
 data[v2+'/search/0.json']='[9]';
 await assert.rejects(save(),/校验/);
 assert.equal((await offlineState()).active?.version,v1);
 assert.ok((await offlineState()).partial);
 data=snapshot(v2);await save();
 assert.equal((await offlineState()).active?.version,v2);
 assert.ok(!(await offlineState()).partial);
 await removeOffline();
 assert.deepEqual(await cacheStorage.keys(),['unrelated']);
});
