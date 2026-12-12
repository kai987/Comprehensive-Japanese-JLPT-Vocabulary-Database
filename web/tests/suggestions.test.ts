import test from 'node:test';
import assert from 'node:assert/strict';
import {possibleForms,closeSpelling,suggest} from '../src/suggestions.ts';
import {search} from '../src/catalog.ts';
import type {Manifest,IndexRow} from '../src/catalog.ts';

test('common conjugations produce candidates, never confirmed lexical bindings',()=>{
 for(const [word,base] of [['読みました','読む'],['書かなかった','書く'],['飲んでいます','飲む'],
  ['泳いだ','泳ぐ'],['食べなかった','食べる'],['話しました','話す'],['見ている','見る'],
  ['行った','行く'],['高くない','高い'],['美しかった','美しい'],['勉強しませんでした','勉強']]){
  assert.ok(possibleForms(word).has(base),word);
 }
});
test('spelling distance is one edit after the first code point',()=>{
 for(const term of ['あいま','あいまいえ','あえまい','あまいい'])assert.ok(closeSpelling('あいまい',term),term);
 assert.ok(closeSpelling('𠮷のや','𠮷やの'));
 for(const term of ['あいまい','かいまい','あま','あいうう'])assert.equal(closeSpelling('あいまい',term),false);
});
test('suggestions retain level, reading, POS, scope and distinct entry ids',()=>{
 const rows:IndexRow[]=[
  ['読む',2,'読む','よむ','よむ','N5'],['読む',2,'読む','よむ','よむ','N5'],
  ['読む',4,'読む','よむ','よむ','N4'],['読む',7,'読む','よむ','よむ','N5']
 ];
 assert.deepEqual(suggest(rows,'読みました','よむ','N5',new Set([2,4])),[{id:2,form:'読む',reading:'よむ',suggestion:'base'}]);
 assert.deepEqual(suggest(rows,'読みました','よみ','N5'),[]);
 assert.deepEqual(suggest([],'読みました','',''),[]);
});
test('direct prefix matches take precedence, suggestions reuse the original shard and can be disabled',async()=>{
 const prior=globalThis.fetch,meta={mode:'public',version:'12'.repeat(10)} as Manifest;
 let requests=0;
 globalThis.fetch=async()=>{requests++;return Response.json([['食べる',1,'食べる','たべる','たべる','N5']])};
 try{
  assert.deepEqual(await search(meta,'食べました','',''),[]);
  const enabled=(q:string,level='')=>search(meta,q,'',level,'',undefined,{hints:true});
  assert.equal((await enabled('食べました'))[0]?.suggestion,'base');
  assert.equal((await enabled('食べ'))[0]?.suggestion,undefined);
  assert.deepEqual(await enabled('食べました','N2'),[]);
  assert.equal(requests,1);
 }finally{globalThis.fetch=prior}
});
test('loopback suggestions request candidates only for a miss with hints enabled',async()=>{
 const prior=globalThis.fetch,calls:string[]=[];
 globalThis.fetch=async input=>{
  const url=String(input);calls.push(url);
  return Response.json(url.includes('nearby')?[['飲む',4,'飲む','のむ','のむ','N5']]:[]);
 };
 try{
  const a=await search({mode:'local'} as Manifest,'飲んだ','','N5','',undefined,{hints:true});
  assert.equal(a[0].id,4);assert.equal(a[0].suggestion,'base');assert.equal(calls.length,2);
  assert.equal(new URL(calls[1],'http://localhost').searchParams.get('level'),'N5');
 }finally{globalThis.fetch=prior}
});
