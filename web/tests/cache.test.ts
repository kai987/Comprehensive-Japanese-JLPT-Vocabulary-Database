import test from 'node:test';
import assert from 'node:assert/strict';
import {createAsyncLru} from '../src/cache.ts';
test('bounded LRU, independent in-flight map and failed load recovery',async()=>{
 const cache=createAsyncLru<number>(1);let calls=0,release!:(v:number)=>void;
 const a=cache.get('a',()=>{calls++;return new Promise<number>(r=>release=r)});
 await Promise.resolve();
 assert.equal(await cache.get('b',async()=>2),2);
 const a2=cache.get('a',async()=>{calls++;return 9});assert.equal(a,a2);release(1);assert.equal(await a2,1);assert.equal(calls,1);
 assert.equal(await cache.get('b',async()=>3),3);
 await assert.rejects(cache.get('bad',async()=>{throw Error('retry')}));
 assert.equal(await cache.get('bad',async()=>4),4);
});
