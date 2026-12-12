import test from 'node:test';
import assert from 'node:assert/strict';
import {search} from '../src/catalog.ts';
import type {Manifest} from '../src/catalog.ts';
import {meaningRank} from '../src/chinese-search.ts';
import {navigationUrl,readNavigation} from '../src/dictionary-route.ts';
test('exact, segment, prefix and substring meaning ranks',()=>{
 assert.equal(meaningRank('准备;预备','预备'),0);
 assert.equal(meaningRank('准备工作','准备'),1);
 assert.equal(meaningRank('提前准备','准备'),2);
 assert.equal(meaningRank('提前准备','学习'),-1);
});
test('verified-format reverse search respects provenance, scope, filters and deduplication',async()=>{
 const m:Manifest={mode:'public',version:'98765432101234567890',snapshot:'b'.repeat(64),created:'2026-12-11',entries:3,sources:['dictionary','chinese','levels'],credits:{},license:'test',posIndex:true,chineseSearch:1,chineseSearchTermBuckets:128,chineseSearchEntryBuckets:256};
 const old=globalThis.fetch,calls:string[]=[];
 const termBucket='准'.codePointAt(0)!%128;
 const rows:Record<string,unknown>={
  ['search/'+('准'.codePointAt(0)!%256)+'.json']:[],
  ['zh-search/terms/'+termBucket+'.json']:[['准备',[[1,1,1],[2,0,4]]],['准备工作',[[1,2,3]]],['提前准备',[[3,1,0]]]],
  'zh-search/entries/1.json':[[1,'N1',[['準備','じゅんび'],['準備','べつ']],[[1,1,[0]],[2,3,[1]]]]],
  'zh-search/entries/2.json':[[2,'N2',[['用意','ようい']],[[0,4,[0]]]]],
  'zh-search/entries/3.json':[[3,'N1',[['支度','したく']],[[1,0,[0]]]]],
  'levels/N1.json':[[1,'準備','じゅんび'],[3,'支度','したく']],
  'pos/noun.json':[[1,'準備','じゅんび','N1']],
  ['search/'+('じ'.codePointAt(0)!%256)+'.json']:[['じゅんび',1,'じゅんび','じゅんび','じゅんび','N1']],
  ['search/'+('べ'.codePointAt(0)!%256)+'.json']:[['べつ',1,'べつ','べつ','べつ','N1']],
 };
 globalThis.fetch=async input=>{const path=String(input).split('/').slice(3).join('/');calls.push(path);return Object.hasOwn(rows,path)?new Response(JSON.stringify(rows[path])):new Response('',{status:404})};
 try{
  const all=await search(m,'准备','','','',undefined,{meaning:true});
  assert.deepEqual(all.map(r=>[r.id,r.meaningSource,r.meaningSense]),[[1,1,1],[2,4,0],[3,0,1]]);
  assert.deepEqual((await search(m,'准备','','N1','noun',undefined,{meaning:true})).map(r=>r.id),[1]);
  assert.equal((await search(m,'准备','ベツ','N1','',undefined,{meaning:true}))[0].meaningSense,2);
  assert.deepEqual((await search(m,'准备','','N1')).map(r=>r.id),[1,3]);
  assert.equal(calls.filter(p=>p.startsWith('zh-search/terms/')).length,1);
  assert.equal(calls.some(p=>p.startsWith('entries/')),false,'do not download full entry shards');
 }finally{globalThis.fetch=old}
});
test('explicit meaning mode survives reload and history URL',()=>{
 const route={kind:'search' as const,word:'准备',reading:'じゅんび',level:'N1',pos:'noun',meaning:true as const};
 assert.deepEqual(readNavigation(navigationUrl('https://example.invalid/',route)),route);
 assert.equal(readNavigation('https://example.invalid/?q=準備&meaning=invalid').kind,'invalid');
});

test('short Chinese matches respect word boundaries while retaining valid occurrences',()=>{
 assert.equal(meaningRank('拿好器具或预先备好所需物品,使其能立即使用或应对。','即使'),-1);
 assert.equal(meaningRank('立即使用','即使'),-1);
 assert.equal(meaningRank('立即使用','使用'),2);
 assert.equal(meaningRank('立即使用。即使下雨也能工作。','即使'),1);
 assert.equal(meaningRank('立即使用或即使下雨也可以','即使'),2);
 assert.equal(meaningRank('即使;虽然','即使'),0);
 assert.equal(meaningRank('拿好器具以便立即使用','立即使用'),2);
});

test('revision labels follow the precise source, sense and normalized text without affecting ranking',async()=>{
 const m:Manifest={mode:'public',version:'01234567890123456789',snapshot:'a'.repeat(64),created:'2026-12-07',entries:3,sources:['dictionary','chinese'],credits:{},license:'test',chineseSearch:1,chineseSearchTermBuckets:128,chineseSearchEntryBuckets:256,chineseSearchRevisions:1};
 const old=globalThis.fetch;
 let requests=0;
 const rows:Record<string,unknown>={
  ['zh-search/terms/'+('门'.codePointAt(0)!%128)+'.json']:[
    ['门诊患者',[[1,2,1],[2,0,4],[3,2,0]]],['门诊护理',[[1,1,1],[2,0,4]]]],
  'zh-search/entries/1.json':[[1,'N3',[['外来','がいらい']],[[2,1,[0]],[1,1,[0]]]]],
  'zh-search/entries/2.json':[[2,'',[['参考','さんこう']],[[0,4,[0]]]]],
  'zh-search/entries/3.json':[[3,'',[['別','べつ']],[[2,0,[0]]]]],
  'zh-search/revisions.json':[[1,2,'门诊患者'],[2,0,'门诊患者'],[3,2,'门诊患者']],
 };
 globalThis.fetch=async input=>{
  const path=String(input).split('/').slice(3).join('/');
  if(path.endsWith('/revisions.json'))requests++;
  return new Response(JSON.stringify(rows[path]));
 };
 const lookup=(q:string)=>search(m,q,'','','',undefined,{meaning:true});
 try{
  assert.deepEqual((await lookup('门诊患者')).map(r=>[r.id,r.meaningRevised]),[[3,false],[1,true],[2,true]]);
  assert.deepEqual((await lookup('门诊护理')).map(r=>[r.id,r.meaningRevised]),[[1,false],[2,false]]);
  assert.equal(requests,1);
  m.version='01234567890123456788';
  rows['zh-search/revisions.json']=[[1,-1,'门诊患者']];
  await assert.rejects(lookup('门诊患者'),/修订记录/);
  rows['zh-search/revisions.json']=[[1,1,'门诊患者']];
  assert.equal((await lookup('门诊患者')).find(r=>r.id===1)?.meaningRevised,false);
 }finally{globalThis.fetch=old}
});
