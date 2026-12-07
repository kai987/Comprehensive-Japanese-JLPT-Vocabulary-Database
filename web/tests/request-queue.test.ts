import test from 'node:test';
import assert from 'node:assert/strict';
import {createRequestQueue,createLatestRequest} from '../src/request-queue.ts';
test('bounded work, obsolete queued requests never execute, active work keeps its slot',async()=>{
 const q=createRequestQueue(1,2),a=new AbortController(),b=new AbortController();
 let release!:(v:number)=>void,ran=0;
 const first=q.run(()=>new Promise<number>(r=>release=r),a.signal);
 const second=q.run(async()=>{ran++;return 2},b.signal);
 const third=q.run(async()=>{ran++;return 3});
 const fa=assert.rejects(first,{name:'AbortError'}),fb=assert.rejects(second,{name:'AbortError'});
 await Promise.resolve();assert.deepEqual(q.stats(),{active:1,queued:2});
 a.abort();b.abort();await Promise.all([fa,fb]);
 assert.deepEqual(q.stats(),{active:1,queued:1});assert.equal(ran,0);
 release(1);assert.equal(await third,3);assert.equal(ran,1);
});
test('queue overload and failure release slots; latest request cancels previous',async()=>{
 const q=createRequestQueue(1,0);let release!:()=>void;
 const p=q.run(()=>new Promise<void>(r=>release=r));
 await Promise.resolve();await assert.rejects(q.run(async()=>1),/请求过多/);release();await p;
 await Promise.resolve();await assert.rejects(q.run(async()=>{throw Error('retry')}),/retry/);await Promise.resolve();
 assert.equal(await q.run(async()=>4),4);
 const latest=createLatestRequest(),x=latest.start(),y=latest.start();assert.ok(x.aborted);assert.ok(!y.aborted);latest.cancel();assert.ok(y.aborted);
});
