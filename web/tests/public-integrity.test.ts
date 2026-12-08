import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {openPublicManifest,readVerifiedShard} from '../src/public-integrity.ts';
const sha=(s:string)=>createHash('sha256').update(s).digest('hex');
const info=(s:string)=>({bytes:Buffer.byteLength(s),sha256:sha(s)});
test('public manifest and shard verification detect mixed snapshots and corruption',async()=>{
 const version='a'.repeat(20),raw=JSON.stringify({mode:'public',version,snapshot:'b'.repeat(64),created:'2026-12-07',entries:1,sources:['dictionary']});
 const path=version+'/entries/1.json',row=JSON.stringify([{id:1}]);
 const inventory=JSON.stringify({schema:1,producer:'c'.repeat(64),files:{'manifest.json':info(raw),[path]:info(row)}});
 const prior=globalThis.fetch;let contents:Record<string,string>={'manifest.json':raw,'catalog-integrity.json':inventory,[path]:row};
 globalThis.fetch=async input=>{const name=String(input).split('/data/')[1]!,value=contents[name];return value===undefined?new Response('',{status:404}):new Response(value)};
 try{
  const base='https://test.invalid/data/',m=await openPublicManifest(base);
  assert.equal(m.integrityHash,sha(inventory));
  assert.deepEqual(await readVerifiedShard(base,m,'entries/1.json'),[{id:1}]);
  assert.deepEqual(await readVerifiedShard(base,m,'search/9.json',true),[]);
  await assert.rejects(readVerifiedShard(base,m,'entries/2.json'),/缺少分片/);
  contents[path]=JSON.stringify([{id:2}]);await assert.rejects(readVerifiedShard(base,m,'entries/1.json'),/校验不一致/);
  contents['manifest.json']=raw.replace('"entries":1','"entries":2');await assert.rejects(openPublicManifest(base),/校验不一致/);
  contents['catalog-integrity.json']=inventory+' ';
  await assert.rejects(readVerifiedShard('https://worker.test/data/',m,'entries/1.json'),/词库已更新/);
 }finally{globalThis.fetch=prior}
});

test('public manifest accepts only complete, supported optional paging capabilities',async()=>{
 const prior=globalThis.fetch,base={mode:'public',version:'d'.repeat(20),snapshot:'e'.repeat(64),entries:1,sources:['dictionary'],kanaIndex:true,posIndex:true,chineseReferenceCount:0,chineseReferenceOnlyCount:0,chineseSupplementCount:0,chineseSupplementEntryCount:0};
 try{
  for(const [extra,valid] of [
   [{},true],[{browseIndex:1,browseBlockSize:960,chineseIndex:1,chineseBucketCount:64},true],
   [{browseIndex:1},false],[{browseBlockSize:960},false],[{browseIndex:true,browseBlockSize:960},false],[{browseIndex:1,browseBlockSize:60},false],
   [{chineseIndex:1},false],[{chineseBucketCount:64},false],[{chineseIndex:2,chineseBucketCount:64},false],[{chineseIndex:1,chineseBucketCount:32},false],
  ] as const){
   const raw=JSON.stringify({...base,...extra}),inv=JSON.stringify({schema:1,producer:'a'.repeat(64),files:{'manifest.json':info(raw)}});
   globalThis.fetch=async url=>new Response(String(url).endsWith('catalog-integrity.json')?inv:raw);
   if(valid)await openPublicManifest('https://paging.invalid/data/');else await assert.rejects(openPublicManifest('https://paging.invalid/data/'),/能力标记无效/);
  }
 }finally{globalThis.fetch=prior}
});
