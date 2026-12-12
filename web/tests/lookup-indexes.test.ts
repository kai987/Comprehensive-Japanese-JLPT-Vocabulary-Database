import test from 'node:test';
import assert from 'node:assert/strict';
import {detail,search} from '../src/catalog.ts';
import type {Manifest} from '../src/catalog.ts';
import {loadJapaneseLearning} from '../src/japanese-learning.ts';
import {learningCatalogFixture} from './fixtures/japanese-learning.mjs';

async function sharded(version:string){
 const f=await learningCatalogFixture({version});
 const bucket=f.entry.id%127,path=version+'/learning/'+bucket+'.json';
 const learningCounts=Array.from({length:127},(_,i)=>i===bucket?[1,2]:[0,0]);
 const meta={...f.metadata,learningIndex:1,learningCounts} as Manifest;
 f.set(path,f.notes);
 f.set('manifest.json',meta);
 f.seal();
 return {...f,meta,path,bucket};
}

test('sharded learning preserves every sense and shares reads, SDK v1 still reads the flat file',async()=>{
 const f=await sharded('a1'.repeat(10)),previous=globalThis.fetch;
 globalThis.fetch=f.fetchImpl;
 try{
  const [a,b]=await Promise.all([detail(f.meta,f.entry.id),detail(f.meta,f.entry.id)]);
  assert.deepEqual(a,b);
  assert.deepEqual(a.japaneseLearningNotes,f.notes);
  assert.equal(f.calls.filter(p=>p===f.path).length,1);
  assert.equal(f.calls.some(p=>p.endsWith('/japanese-learning.json')),false);
  assert.equal((await detail(f.meta,f.missing.id)).japaneseLearningStatus,'missing');
  assert.deepEqual(f.calls.filter(p=>p.includes('/learning/')),[f.path]);
  const sdk=await f.client.openSnapshot();
  const legacy=await sdk.getEntry(f.entry.id,{japanese:true,learning:true});
  assert.deepEqual(legacy?.japaneseLearningNotes,a.japaneseLearningNotes);
  assert.equal(f.calls.filter(p=>p.endsWith('/japanese-learning.json')).length,1);
 }finally{globalThis.fetch=previous}
});

test('invalid learning counts or misrouted rows fail without using the flat file',async()=>{
 const f=await sharded('a2'.repeat(10));
 for(const changed of [{learningIndex:2},{learningCounts:undefined},{learningCounts:[]},
     {learningCounts:f.meta.learningCounts!.map(([n])=>[n,n])}]){
  await assert.rejects(loadJapaneseLearning({...f.meta,...changed} as Manifest,f.entry.id,async()=>assert.fail()));
 }
 const counts=Array.from({length:127},(_,i)=>i===f.missing.id%127?[1,2]:[0,0]);
 await assert.rejects(loadJapaneseLearning({...f.meta,learningCounts:counts} as Manifest,
  f.missing.id,async()=>f.notes),/分桶编号/);
});

test('a corrupt shard keeps core and Japanese data and retries only that shard',async()=>{
 const f=await sharded('a3'.repeat(10)),previous=globalThis.fetch;
 globalThis.fetch=f.fetchImpl;
 try{
  f.set(f.path,[{...f.notes[0],usageZh:'altered'},f.notes[1]]);
  const failed=await detail(f.meta,f.entry.id);
  assert.equal(failed.japaneseLearningStatus,'error');
  assert.deepEqual(failed.japaneseDefinitions,f.definitions);
  assert.deepEqual(failed.senses,f.entry.senses);
  f.set(f.path,f.notes);
  const before=f.calls.length;
  assert.deepEqual((await detail(f.meta,f.entry.id)).japaneseLearningNotes,f.notes);
  assert.deepEqual(f.calls.slice(before),[f.path]);
 }finally{globalThis.fetch=previous}
});

test('delta membership filters before truncation, preserves order and rejects malformed lists',async()=>{
 const previous=globalThis.fetch,calls:string[]=[];
 const rows=Array.from({length:100},(_,i)=>['か',100-i,'蚊','か','か','N1']);
 let deltas:unknown=[1,1,7];
 globalThis.fetch=async input=>{
  const url=String(input);calls.push(url);
  return Response.json(url.includes('/pos-ids/')?deltas:rows);
 };
 const meta={mode:'public',entries:100,posIndex:true,posMembershipIndex:1,posCounts:{noun:3},version:'ad'.repeat(10)} as Manifest;
 try{
  const get=(m:Manifest)=>search(m,'カ','','N1','noun');
  const [a,b]=await Promise.all([get(meta),get(meta)]);
  assert.deepEqual(a.map(r=>r.id),[9,2,1]);
  assert.deepEqual(a,b);
  assert.equal(calls.filter(p=>p.endsWith('pos-ids/noun.json')).length,1);
  const other={...meta,version:'ae'.repeat(10)};
  for(deltas of [[1,2],[0,2,7],[1,-1,1],[1,true,1],[1,0.5,1],[Number.MAX_SAFE_INTEGER,1,1]]){
   await assert.rejects(get(other),/词性成员/);
  }
  deltas=[1,1,7];
  assert.deepEqual(await get(other),a);
  assert.equal(calls.some(p=>p.includes('/pos/')),false);
 }finally{globalThis.fetch=previous}
});
