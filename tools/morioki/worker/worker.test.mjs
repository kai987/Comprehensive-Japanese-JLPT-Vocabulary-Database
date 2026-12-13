import test from 'node:test';
import assert from 'node:assert/strict';
import worker from './index.mjs';

const key='v1/'+'a'.repeat(64)+'.bin';
const site='https://kai987.github.io';
const run=(env,path=key,method='GET',headers={})=>worker.fetch(new Request('https://media.example/'+path,{method,headers}),env);

test('read-only Worker restricts paths, origins and byte ranges before accessing R2',async()=>{
 const env={};
 for(const path of ['v1/other','v1/','v2/'+key.slice(3),key+'?text=no']){
  assert.equal((await run(env,path)).status,404);
 }
 for(const verb of ['POST','PUT','PATCH','DELETE'])assert.equal((await run(env,key,verb)).status,405);
 assert.equal((await run(env,key,'GET',{Origin:'https://example.net'})).status,403);
 for(const range of ['bytes=-20','bytes=10-1','bytes=0-9999999','bytes=0-2,4-6']){
  assert.equal((await run(env,key,'GET',{Range:range})).status,416);
 }
 const preflight=await run(env,key,'OPTIONS',{Origin:site});
 assert.equal(preflight.status,204);
 assert.equal(preflight.headers.get('Access-Control-Allow-Origin'),site);
 assert.equal(preflight.headers.get('Access-Control-Allow-Headers'),'Range');
});

test('returns exact immutable bytes, length and range with no list or write API',async()=>{
 const body='abcdefghij',meta={size:body.length,httpEtag:'"test"'};
 const env={AUDIO:{
  head:async()=>meta,
  get:async(path,{range}={})=>{
   assert.equal(path,key);
   return {...meta,body:range?body.slice(range.offset,range.offset+range.length):body};
  }
 }};
 const full=await run(env);
 assert.equal(full.status,200);assert.equal(await full.text(),body);
 assert.equal((await run(env,key,'HEAD')).headers.get('Content-Length'),'10');
 const part=await run(env,key,'GET',{Range:'bytes=2-5',Origin:site});
 assert.equal(part.status,206);assert.equal(part.headers.get('Content-Range'),'bytes 2-5/10');
 assert.equal(part.headers.get('Content-Length'),'4');assert.equal(await part.text(),'cdef');
 assert.equal((await run(env,key,'GET',{Range:'bytes=5-10'})).status,416);
 assert.equal((await run({AUDIO:{get:async()=>null}})).status,404);
});
