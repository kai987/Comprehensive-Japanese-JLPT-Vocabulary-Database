import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {audioKey,hostedAudio,audioOrigin} from '../src/hosted-audio.ts';
import roots from '../src/morioki-packs.json' with {type:'json'};

const sha=(value:Uint8Array|string)=>createHash('sha256').update(value).digest('hex');
const bytes=new Uint8Array([1,2,3,4,5,6,7]);
const span=bytes.slice(1,5);
const hash=sha(bytes);
const signal=new AbortController().signal;

async function fixture(kind:'reading'|'sentence'|'dictation',text:string){
 const key=await audioKey(kind,text);
 const index=JSON.stringify({pack:hash,size:7,clips:{[key]:[1,4,sha(span)]}});
 const ids=Array(256).fill(sha(index));
 return {index,manifest:{reading:ids,sentence:ids,dictation:ids.slice(0,1)}};
}

test('the correct hosted clip comes from a bounded range without text, cookies or referrer',async t=>{
 const text='この話が父の耳に入る前に、自分で打ち明けよう。';
 const {index,manifest}=await fixture('sentence',text);
 assert.notEqual(await audioKey('sentence',text),await audioKey('reading',text));
 const requests:string[]=[];
 t.mock.method(globalThis,'fetch',async(url:string,options:RequestInit)=>{
  requests.push(url);
  assert.equal(options.credentials,'omit');
  assert.equal(options.referrerPolicy,'no-referrer');
  assert.equal(options.redirect,'error');
  assert.equal(options.body,undefined);
  if(url.endsWith('.json'))return new Response(index);
  assert.equal(new Headers(options.headers).get('Range'),'bytes=1-4');
  return new Response(span,{status:206,headers:{'Content-Range':'bytes 1-4/7'}});
 });
 assert.deepEqual(new Uint8Array((await hostedAudio('sentence',text,signal,manifest))!),span);
 assert.deepEqual(requests,['./morioki/v1/'+sha(index)+'.json',audioOrigin+'/v1/'+hash+'.bin']);
 assert.equal(await hostedAudio('sentence','別の文',signal,manifest),undefined);
 assert.equal(requests.length,2);
});

test('static hosts may return a complete verified pack but never a corrupt or partial substitution',async t=>{
 const {index,manifest}=await fixture('reading','あう');
 let response:Response=new Response(bytes);
 t.mock.method(globalThis,'fetch',async(url:string)=>{
  if(url.endsWith('.json'))return new Response(index);
  assert.equal(url,audioOrigin+'/v1/'+hash+'.bin');
  return response;
 });
 const read=()=>hostedAudio('reading','あう',signal,manifest);
 assert.deepEqual(new Uint8Array((await read())!),span);
 for(response of [new Response(bytes.slice(1)),new Response(new Uint8Array(7)),new Response(null,{status:404}),
                  new Response(span,{status:206,headers:{'Content-Range':'bytes 2-5/7'}}),
                  new Response(new Uint8Array(4),{status:206,headers:{'Content-Range':'bytes 1-4/7'}}),
                  new Response(bytes,{status:206,headers:{'Content-Range':'bytes 1-4/7'}})]){
  await assert.rejects(read());
 }
 const cancelled=new AbortController();cancelled.abort();
 response=new Response(bytes);
 await assert.rejects(hostedAudio('reading','あう',cancelled.signal,manifest),{name:'AbortError'});
});

test('dictation uses its own index and fetches only the verified prompt range from R2',async t=>{
 const {index,manifest}=await fixture('dictation','おはよう。');
 assert.equal(await audioKey('dictation','おはよう。'),await audioKey('reading','おはよう。'));
 const requests:string[]=[];
 t.mock.method(globalThis,'fetch',async(url:string,options:RequestInit)=>{
  requests.push(url);
  if(url.endsWith('.json'))return new Response(index);
  assert.equal(new Headers(options.headers).get('Range'),'bytes=1-4');
  assert.equal(options.credentials,'omit');
  assert.equal(options.referrerPolicy,'no-referrer');
  return new Response(span,{status:206,headers:{'Content-Range':'bytes 1-4/7'}});
 });
 assert.deepEqual(new Uint8Array((await hostedAudio('dictation','おはよう。',signal,manifest))!),span);
 assert.deepEqual(requests,['./morioki/v1/'+sha(index)+'.json',audioOrigin+'/v1/'+hash+'.bin']);
});

test('damaged metadata fails before a clip request and can be retried',async t=>{
 const {index,manifest}=await fixture('reading','やま');
 let count=0;
 t.mock.method(globalThis,'fetch',async()=>new Response(count++===0?'{}':index));
 await assert.rejects(hostedAudio('reading','やま',signal,manifest),/audio-index/);
 assert.equal(count,1);
 assert.equal(await hostedAudio('reading','おか',signal,manifest),undefined);
 assert.equal(count,2);
});

test('all published indexes, R2 object hashes and segment boundaries are pinned',()=>{
 const load=(file:string)=>readFileSync(new URL('../public/morioki/v1/'+file,import.meta.url));
 for(const kind of ['reading','sentence','dictation'] as const){
  let count=0;
  assert.equal(roots[kind].length,{reading:2048,sentence:256,dictation:1}[kind]);
  for(const [i,id] of roots[kind].entries()){
   assert.match(id,/^[0-9a-f]{64}$/);
   const raw=load(id+'.json');
   assert.equal(sha(raw),id);
   const index=JSON.parse(raw.toString());
   assert.ok(raw.length<=65536&&index.size<=4*1024*1024);
   assert.match(index.pack,/^[0-9a-f]{64}$/);
   let next=0;
   for(const [key,[start,length,sum]] of Object.entries(index.clips) as [string,[number,number,string]][]){
    assert.match(key,/^[0-9a-f]{64}$/);
    assert.equal(Math.floor(parseInt(key.slice(0,3),16)*roots[kind].length/4096),i);
    assert.equal(start,next);
    assert.ok(length>0&&length<=262144);
    next+=length;
    assert.match(sum,/^[0-9a-f]{64}$/);
    count++;
   }
   assert.equal(next,index.size);
  }
  assert.equal(count,{reading:237272,sentence:12019,dictation:25}[kind]);
 }
});
