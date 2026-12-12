import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {openPublicManifest,offlinePlan,offlineBytes,readVerifiedShard} from '../src/public-integrity.ts';
import {offlineState,saveOffline,removeOffline,transferBatches,validLevel,selectDownload} from '../src/offline.ts';
import {reusable,storedResponse,downloadFile} from '../src/offline-codec.ts';
import {gzipSync} from 'node:zlib';
const proof=(text:string)=>({bytes:Buffer.byteLength(text),sha256:createHash('sha256').update(text).digest('hex')});
const base='https://example.invalid/dictionary/data/';
function snapshot(version:string,extra='',term='[2]'){
 const data:Record<string,string>={
  'manifest.json':JSON.stringify({mode:'public',snapshot:'1'.repeat(64),version,entries:1,sources:['dictionary']}),
  [version+'/entries/0.json']:'[1]',[version+'/search/0.json']:term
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
  return {active:Object.assign(new EventTarget(),{state:'activated',scriptURL,
   postMessage:({type,id}:{type:string;id:string},[port]:MessagePort[])=>{
    port.postMessage({type,ok:stores.has('jlpt:https://example.invalid/dictionary/:catalog:'+id)});port.close();
   }})};
 }},locks:{request:async(_k:string,_opts:unknown,run:Function)=>run(true)}});
 const v1='1'.repeat(20),v2='2'.repeat(20);
 let data=snapshot(v1);
 const network:string[]=[];
 mock('fetch',async(url:string)=>{network.push(url.slice(base.length));return new Response(data[url.slice(base.length)])});
 const save=async()=>saveOffline(await openPublicManifest(base),new AbortController().signal,()=>{});
 await cacheStorage.open('unrelated');
 await save();
 assert.equal((await offlineState()).active?.version,v1);
 data=snapshot(v2,'','[3]');
 stale=true;
 await assert.rejects(save(),/installation/);
 assert.notEqual(scripts[0],scripts[1]);
 assert.equal(new URL(scripts[1]).pathname,'/dictionary/offline.js');
 assert.deepEqual([...new URL(scripts[1]).searchParams.keys()],['catalog']);
 assert.equal((await offlineState()).active?.version,v1);
 stale=false;
 network.length=0;
 data[v2+'/search/0.json']='[9]';
 await assert.rejects(save(),/校验/);
 assert.equal((await offlineState()).active?.version,v1);
 assert.ok((await offlineState()).partial);
 assert.ok(!network.includes(v2+'/entries/0.json'),'reuse matching bytes across version paths');
 assert.ok(network.includes(v2+'/search/0.json'),'changed bytes must be fetched');
 network.length=0;
 data=snapshot(v2,'','[3]');await save();
 assert.equal((await offlineState()).active?.version,v2);
 assert.ok((await offlineState()).active!.reused!>=1);
 assert.deepEqual(network.filter(path=>path.startsWith(v2)),[v2+'/search/0.json']);
 assert.ok(!(await offlineState()).partial);
 const current=[...stores.entries()].find(([key])=>key.includes(':catalog:'))![1];
 current.set(base+v2+'/entries/0.json',new Response('[9]'));
 data=snapshot('3'.repeat(20),'','[3]');
 network.length=0;
 await save();
 assert.ok(network.some(path=>path.endsWith('/entries/0.json')),'corrupt local bytes must be replaced');
 assert.ok(!network.some(path=>path.endsWith('/search/0.json')));
 await removeOffline();
 assert.deepEqual(await cacheStorage.keys(),['unrelated']);
});

test('large files have an exclusive batch and mobile downloads have two lanes',()=>{
 const sizes=[1,1,1,5,3,1,2,2,1];
 const files=sizes.map(bytes=>({bytes:bytes*1024*1024}));
 for(const lanes of [2,4]){
  const batches=transferBatches(files,lanes);
  assert.deepEqual(batches.flat(),files);
  assert.ok(batches.every(b=>b.length<=lanes&&(b.length===1||b.reduce((n,f)=>n+f.bytes,0)<=4*1024*1024)));
 }
 assert.deepEqual(['N1','N5','N6','n1','N1/../',''].map(validLevel),[true,true,false,false,false,false]);
});

test('compressed caches preserve SHA-256 and reject damaged or mis-sized blocks',async()=>{
 const text='[1,'+'2,'.repeat(3000)+'3]',file=proof(text);
 const packed=await reusable(new Response(text),file);
 assert.ok(packed?.gzip&&packed.data.length<file.bytes);
 const saved=storedResponse(packed);
 assert.ok((await reusable(saved.clone(),file))?.gzip);
 assert.equal(await reusable(saved.clone(),{...file,bytes:file.bytes-1}),undefined);
 assert.equal(await reusable(saved.clone(),{...file,sha256:'f'.repeat(64)}),undefined);
 assert.equal(await reusable(new Response('bad',{headers:saved.headers}),file),undefined);
});

test('level downloads bound gzip expansion and validate the decoded content',async t=>{
 const text='["食べる"]',gz=gzipSync(text);
 const old=globalThis.fetch;t.after(()=>{globalThis.fetch=old});
 globalThis.fetch=async url=>{assert.equal(url,base+'block.json.bin');return new Response(gz)};
 const file={...proof(text),packedBytes:gz.length},signal=new AbortController().signal;
 assert.ok((await downloadFile(base+'block.json',file,signal)).gzip);
 await assert.rejects(downloadFile(base+'block.json',{...file,bytes:2},signal),/Oversized/);
 await assert.rejects(downloadFile(base+'block.json',{...file,sha256:'a'.repeat(64)},signal),/校验/);
});

test('low-memory and mobile hints select the tighter cache budget',async()=>{
 const {smallDevice}=await import('../src/cache.ts');
 assert.equal(smallDevice({}),false);
 assert.equal(smallDevice({deviceMemory:8}),false);
 assert.equal(smallDevice({deviceMemory:4}),true);
 assert.equal(smallDevice({deviceMemory:8,userAgentData:{mobile:true}}),true);
});

test('level lookup pins the source inventory and verifies a whole block before selecting a logical shard',async t=>{
 const version='b'.repeat(20),logical='entries/1.json',block=version+'/blocks/0.json';
 const data=snapshot('c'.repeat(20)),source=proof(data['catalog-integrity.json']).sha256;
 const levelBase='https://example.invalid/dictionary/offline-levels/'+source+'/N5/';
 const manifest=JSON.stringify({mode:'public',snapshot:'1'.repeat(64),sourceInventory:source,version,
  entries:1,levelCount:1,sources:['dictionary','levels'],offlineLevel:'N5'});
 const body=JSON.stringify({[logical]:[{id:1}],'search/2.json':[[1]]});
 const inv={schema:1,producer:'4'.repeat(64),groups:{[logical]:0,'search/2.json':0},
  files:{'manifest.json':proof(manifest),[block]:{...proof(body),packedBytes:gzipSync(body).length}}};
 const old=globalThis.fetch,doc=Object.getOwnPropertyDescriptor(globalThis,'document');
 Object.defineProperty(globalThis,'document',{configurable:true,value:{baseURI:'https://example.invalid/dictionary/'}});
 t.after(()=>{globalThis.fetch=old;if(doc)Object.defineProperty(globalThis,'document',doc);else Reflect.deleteProperty(globalThis,'document')});
 let corrupt=true,reads=0;
 globalThis.fetch=async url=>{
  const path=String(url);
  if(path.startsWith(base))return new Response(data[path.slice(base.length)]);
  assert.ok(path.startsWith(levelBase));
  if(path===levelBase+block){reads++;return new Response(corrupt?body.replace('"id":1','"id":2'):body)}
  return new Response(path.endsWith('manifest.json')?manifest:JSON.stringify(inv));
 };
 const current=await openPublicManifest(base);
 await assert.rejects(selectDownload(current,'../N5'),/Unavailable/);
 await assert.rejects(selectDownload({...current,snapshot:'2'.repeat(64)},'N5'),/Mismatched/);
 const {meta,total}=await selectDownload(current,'N5');
 assert.equal(total,proof(manifest).bytes+proof(JSON.stringify(inv)).bytes+gzipSync(body).length);
 await assert.rejects(readVerifiedShard(levelBase,meta,logical),/校验/);
 corrupt=false;
 assert.deepEqual(await readVerifiedShard(levelBase,meta,logical),[{id:1}]);
 assert.deepEqual(await readVerifiedShard(levelBase,meta,'search/2.json'),[[1]]);
 assert.equal(reads,2,'share a verified block but never cache a failed check');
 inv.groups[logical]=123;
 await assert.rejects(openPublicManifest(levelBase),/block index/);
});
