import test from 'node:test';
import assert from 'node:assert/strict';
import {endpoint,requestAudio} from '../src/morioki.ts';
import exercises from '../src/dictation.json' with {type:'json'};

test('morioki requests contain only the chosen reading and rate and stay on loopback',async t=>{
 assert.equal(endpoint,'http://127.0.0.1:18101/v1/morioki');
 const controller=new AbortController();
 const stub=t.mock.method(globalThis,'fetch',async(url:string,options:RequestInit)=>{
  assert.equal(url,endpoint);
  assert.equal(options.signal,controller.signal);
  assert.equal(options.method,'POST');
  assert.equal(options.cache,'no-store');
  assert.equal(options.redirect,'error');
  assert.equal(options.credentials,'omit');
  assert.equal(options.referrerPolicy,'no-referrer');
  return new Response(new Uint8Array(60),{headers:{'Content-Type':'audio/wav','Content-Length':'60'}});
 });
 for(const reading of ['あるく','カレー・ライス',...exercises.map(x=>x.kana)]){
  for(const rate of [1,.65] as const){
   assert.equal((await requestAudio(reading,rate,controller.signal)).byteLength,60);
   assert.deepEqual(JSON.parse(stub.mock.calls.at(-1)!.arguments[1].body),{reading,rate});
  }
 }
 const count=stub.mock.callCount();
 for(const reading of ['','example?x','あ'.repeat(101)]){
  await assert.rejects(requestAudio(reading,1,controller.signal),/invalid-reading/);
 }
 assert.equal(stub.mock.callCount(),count);
});

test('missing model, stopped engine and invalid or incomplete audio never reach playback',async t=>{
 const signal=new AbortController().signal;
 for(const [status,type,length,expected] of [
  [409,'text/plain',60,'missing-model'],[503,'text/plain',60,'engine-offline'],
  [200,'text/html',60,'invalid-audio'],[200,'audio/wav',44,'invalid-audio'],
  [200,'audio/wav',100000000,'invalid-audio'],[200,'audio/wav',65,'incomplete-audio']
 ] as const){
  const mock=t.mock.method(globalThis,'fetch',async()=>new Response(new Uint8Array(60),
   {status,headers:{'Content-Type':type,'Content-Length':String(length)}}));
  await assert.rejects(requestAudio('あるく',1,signal),new RegExp(expected));
  mock.mock.restore();
 }
});
