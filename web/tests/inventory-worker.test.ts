import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {Worker as Thread} from 'node:worker_threads';
import {openPublicManifest,exportPublicInventory,readVerifiedShard,publicInventoryKey} from '../src/public-integrity.ts';
import type {Manifest} from '../src/catalog.ts';
import type {WorkerRequest,WorkerReply} from '../src/catalog-client.ts';

const base='https://inventory.test/app/data/',otherBase='https://inventory.test/other/data/';
const sha=(text:string)=>createHash('sha256').update(text).digest('hex');
const proof=(text:string)=>({bytes:Buffer.byteLength(text),sha256:sha(text)});
function fixture(version='a'.repeat(20)){
 const meta={mode:'public',version,snapshot:'b'.repeat(64),entries:2,sources:['dictionary']} as Manifest;
 const raw=JSON.stringify(meta),files:Record<string,string>={'manifest.json':raw};
 for(const id of [1,2])files[version+'/entries/'+id+'.json']=JSON.stringify([{id,forms:['甲'+id],readings:['こう'],senses:[]}]);
 files['catalog-integrity.json']=JSON.stringify({schema:1,producer:'c'.repeat(64),files:Object.fromEntries(Object.entries(files).map(([path,text])=>[path,proof(text)]))});
 return {meta:{...meta,integrityHash:sha(files['catalog-integrity.json'])},files};
}
let serial=0;
async function freshClient(){return import(new URL('../src/catalog-client.ts?worker-case='+serial++,import.meta.url).href)}
async function freshIntegrity(){return import(new URL('../src/public-integrity.ts?cache-case='+serial++,import.meta.url).href)}
function harness(files:Record<string,string>){
 const threads:Thread[]=[],network:string[]=[],sent:{seed:boolean;before:number;after:number}[]=[];
 const module=new URL('../src/catalog.worker.ts',import.meta.url).href;
 class BrowserWorker{
  onmessage:((event:{data:WorkerReply})=>void)|undefined;
  onerror:(()=>void)|undefined;
  onmessageerror:(()=>void)|undefined;
  thread:Thread;
  constructor(){
   this.thread=new Thread(`
    const {parentPort,workerData}=require('node:worker_threads');
    globalThis.self={postMessage:value=>parentPort.postMessage({kind:'reply',value})};
    globalThis.fetch=async input=>{
     const url=String(input);parentPort.postMessage({kind:'fetch',url});
     const key=url.split('/data/')[1],body=workerData.files[key];
     return new Response(body??'',{status:body===undefined?404:200});
    };
    const ready=import(workerData.module);
    parentPort.on('message',async data=>{await ready;void self.onmessage({data})});
   `,{eval:true,workerData:{files,module}});
   threads.push(this.thread);
   this.thread.on('message',message=>{if(message.kind==='fetch')network.push(message.url);else this.onmessage?.({data:message.value})});
   this.thread.on('error',()=>this.onerror?.());
   this.thread.on('messageerror',()=>this.onmessageerror?.());
  }
  postMessage(message:WorkerRequest,transfers:ArrayBuffer[]=[]){
   const before=message.inventory?.bytes.byteLength??0;this.thread.postMessage(message,transfers);
   sent.push({seed:message.inventory!==undefined,before,after:message.inventory?.bytes.byteLength??0});
  }
  terminate(){void this.thread.terminate()}
 }
 return {BrowserWorker,network,sent,close:()=>Promise.all(threads.map(thread=>thread.terminate()))};
}
function restoreGlobal(name:string,descriptor:PropertyDescriptor|undefined){if(descriptor)Object.defineProperty(globalThis,name,descriptor);else Reflect.deleteProperty(globalThis,name)}

test('real worker messages reuse one verified inventory, preserve transferred cache and recover in a new worker or direct fallback',async()=>{
 const f=fixture(),h=harness(f.files),calls:string[]=[],prior=globalThis.fetch;
 const worker=Object.getOwnPropertyDescriptor(globalThis,'Worker'),document=Object.getOwnPropertyDescriptor(globalThis,'document');
 Object.defineProperty(globalThis,'Worker',{value:h.BrowserWorker,configurable:true});
 Object.defineProperty(globalThis,'document',{value:{baseURI:'https://inventory.test/app/'},configurable:true});
 globalThis.fetch=async input=>{const url=new URL(String(input),'https://inventory.test/app/');calls.push(url.href);const body=f.files[url.href.slice(base.length)];return new Response(body??'',{status:body===undefined?404:200})};
 try{
  const meta=await openPublicManifest('./data/'),client=await freshClient();
  assert.equal(publicInventoryKey('./data/',meta),publicInventoryKey(base,meta));
  const rows=await Promise.all([client.detail(meta,1),client.detail(meta,2),client.detail(meta,1)]);
  assert.deepEqual(rows.map(row=>row.id),[1,2,1]);
  assert.equal(calls.filter(url=>url.endsWith('catalog-integrity.json')).length,1);
  assert.equal(h.network.filter(url=>url.endsWith('catalog-integrity.json')).length,0);
  assert.equal(h.sent.filter(row=>row.seed).length,1);assert.ok(h.sent[0].before>0);assert.equal(h.sent[0].after,0);
  const copy=await exportPublicInventory(base,meta);assert.equal(copy.bytes.byteLength,Buffer.byteLength(f.files['catalog-integrity.json']));
  assert.equal((await readVerifiedShard<{id:number}[]>(base,meta,'entries/1.json'))[0].id,1);
  // A fresh worker has its own send hints and receives a new independent copy.
  const rebuilt=await freshClient();assert.equal((await rebuilt.detail(meta,2)).id,2);
  assert.equal(h.sent.filter(row=>row.seed).length,2);assert.equal(h.network.filter(url=>url.endsWith('catalog-integrity.json')).length,0);
  Object.defineProperty(globalThis,'Worker',{value:undefined,configurable:true});
  const fallback=await freshClient();assert.equal((await fallback.detail(meta,1)).id,1);
  assert.equal(calls.filter(url=>url.endsWith('catalog-integrity.json')).length,1);
 }finally{globalThis.fetch=prior;restoreGlobal('Worker',worker);restoreGlobal('document',document);await h.close()}
});

test('handoff rejects mismatched identity, malformed bytes and oversized data without poisoning a verified cache',async()=>{
 const f=fixture('d'.repeat(20)),worker=await freshIntegrity(),prior=globalThis.fetch,calls:string[]=[];
 globalThis.fetch=async input=>{const url=String(input);calls.push(url);const body=f.files[url.slice(base.length)];return new Response(body??'',{status:body===undefined?404:200})};
 const transfer=()=>({base,version:f.meta.version!,integrityHash:f.meta.integrityHash!,bytes:new TextEncoder().encode(f.files['catalog-integrity.json'])});
 try{
  const original=transfer(),pending=worker.adoptPublicInventory(base,f.meta,original);original.bytes.fill(0);await pending;
  const rejects=[{...transfer(),base:otherBase},{...transfer(),version:'e'.repeat(20)},{...transfer(),integrityHash:'0'.repeat(64)},
   {...transfer(),bytes:new Uint8Array([0])},{...transfer(),bytes:new Uint8Array(2*1024*1024+1)},
   {...transfer(),bytes:[]},{...transfer(),extra:true},{...transfer(),bytes:new Uint8Array(new SharedArrayBuffer(8))}];
  for(const value of rejects)await assert.rejects(worker.adoptPublicInventory(base,f.meta,value),/交接/);
  assert.deepEqual(await worker.readVerifiedShard(base,f.meta,'entries/1.json'),[{id:1,forms:['甲1'],readings:['こう'],senses:[]}]);
  assert.equal(calls.filter(url=>url.endsWith('catalog-integrity.json')).length,0);
  const invalid='{"schema":1,"producer":"bad","files":{}}',hash=sha(invalid);
  await assert.rejects(worker.adoptPublicInventory(base,{...f.meta,integrityHash:hash},{...transfer(),integrityHash:hash,bytes:new TextEncoder().encode(invalid)}),/清单无效/);
  assert.notEqual(publicInventoryKey(base,f.meta),publicInventoryKey(otherBase,f.meta));
  assert.notEqual(publicInventoryKey(base,f.meta),publicInventoryKey(base,{...f.meta,version:'e'.repeat(20)}));
 }finally{globalThis.fetch=prior}
});

test('two-snapshot cache eviction retains the original checksum-checked network fallback and can be reseeded',async()=>{
 const worker=await freshIntegrity(),fixtures=['1','2','3'].map(char=>fixture(char.repeat(20))),prior=globalThis.fetch,calls:string[]=[];
 const transfer=(f:ReturnType<typeof fixture>)=>({base,version:f.meta.version,integrityHash:f.meta.integrityHash,bytes:new TextEncoder().encode(f.files['catalog-integrity.json'])});
 let current=fixtures[0];
 globalThis.fetch=async input=>{const path=String(input).slice(base.length);calls.push(path);return new Response(current.files[path]??'',{status:current.files[path]===undefined?404:200})};
 try{
  for(const f of fixtures)await worker.adoptPublicInventory(base,f.meta,transfer(f));
  await worker.readVerifiedShard(base,fixtures[0].meta,'entries/1.json');assert.equal(calls.filter(path=>path==='catalog-integrity.json').length,1);
  current=fixtures[1];await worker.adoptPublicInventory(base,current.meta,transfer(current));await worker.readVerifiedShard(base,current.meta,'entries/1.json');
  assert.equal(calls.filter(path=>path==='catalog-integrity.json').length,1);
  // Evict A again, then the server offers C. A must reject instead of accepting
  // the newer inventory under its old snapshot key.
  current=fixtures[2];await worker.adoptPublicInventory(base,current.meta,transfer(current));
  await assert.rejects(worker.readVerifiedShard(base,fixtures[0].meta,'entries/1.json'),/词库已更新/);
 }finally{globalThis.fetch=prior}
});

test('actual worker rejects a bad seed before loading data and keeps separate page bases isolated',async()=>{
 const f=fixture('f'.repeat(20)),h=harness(f.files),worker=new h.BrowserWorker();let sequence=0;
 const transfer=(root:string)=>({base:root,version:f.meta.version!,integrityHash:f.meta.integrityHash,bytes:new TextEncoder().encode(f.files['catalog-integrity.json'])});
 const send=(target:InstanceType<typeof h.BrowserWorker>,root:string,inventory:ReturnType<typeof transfer>)=>new Promise<WorkerReply>((resolve,reject)=>{
  const timer=setTimeout(()=>reject(new Error('test worker reply timed out')),5000);
  target.onerror=()=>{clearTimeout(timer);reject(new Error('test worker failed'))};
  target.onmessage=({data})=>{clearTimeout(timer);resolve(data)};
  target.postMessage({id:++sequence,base:root,request:{kind:'detail',meta:f.meta,id:1},inventory});
 });
 try{
  const bad=transfer(base);bad.bytes[0]^=1;
  const rejected=await send(worker,base,bad);assert.ok('error' in rejected&&rejected.error.includes('交接'));assert.deepEqual(h.network,[]);
  const good=await send(worker,base,transfer(base));assert.ok('value' in good&&'id' in good.value&&good.value.id===1);
  const changed=await send(worker,otherBase,transfer(otherBase));assert.ok('error' in changed&&changed.error.includes('base changed'));
  assert.equal(h.network.filter(url=>url.startsWith(otherBase)).length,0);
  const separate=await send(new h.BrowserWorker(),otherBase,transfer(otherBase));assert.ok('value' in separate&&'id' in separate.value&&separate.value.id===1);
  assert.equal(h.network.filter(url=>url.endsWith('catalog-integrity.json')).length,0);
 }finally{await h.close()}
});
