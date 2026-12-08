import test from 'node:test';
import assert from 'node:assert/strict';
import {norm,choose,chooseIndexed,indexSearchRows,kanaPage,KANA_ROWS} from '../src/catalog.ts';
import type {IndexRow} from '../src/catalog.ts';
test('kana and width normalization',()=>assert.equal(norm(' ｶﾀｶﾅ '),'かたかな'));
test('exact first; reading, level and duplicate filters',()=>{
 const rows:IndexRow[]=[['甲乙',2,'甲乙','こうおつ','こうおつ','N2'],['甲',1,'甲','こう','こう','N1'],['甲',1,'甲','こう','こう','N1']];
 assert.deepEqual(choose(rows,'甲').map(x=>x.id),[1,2]);
 assert.deepEqual(choose(rows,'甲','コウ','N1').map(x=>x.id),[1]);
 assert.deepEqual(choose(rows,'甲','','N3'),[]);
});

test('gojuon groups and complete level-filtered pagination',()=>{
 assert.equal(KANA_ROWS.flat().filter(Boolean).length,47);
 const rows=Array.from({length:125},(_,i):[number,string,string,string]=>[i,'あ','あ',i%2?'N1':'N2']);
 const p1=kanaPage(rows,'N1',1),p2=kanaPage(rows,'N1',2);
 assert.equal(p1.total,62);assert.equal(p1.items.length,60);assert.deepEqual(p2.items.map(x=>x.id),[121,123]);
 assert.equal(kanaPage(rows,'',99).page,3);
 assert.equal(kanaPage(rows,'N3',2).total,0);assert.equal(kanaPage(rows,'N3',2).page,1);
});

test('word-type filter applies before search limit and kana pagination',()=>{
 const rows:IndexRow[]=Array.from({length:100},(_,i)=>['か',i,'か','か','か','N1']);
 assert.deepEqual(choose(rows,'か','','N1',2,new Set([70,71,72])).map(x=>x.id),[70,71]);
 const k=rows.map((r):[number,string,string,string]=>[r[1],r[2],r[3],r[5]]);
 assert.equal(kanaPage(k,'N1',1,new Set([61,62])).total,2);
 assert.deepEqual(kanaPage(k,'N1',1,new Set([61,62])).items.map(x=>x.id),[61,62]);
});

test('public detail/search/kana shards reuse promises; local endpoints remain uncached',async()=>{
 const {search,detail,browse}=await import('../src/catalog.ts');
 const prior=globalThis.fetch,calls:string[]=[];
 const version='c'.repeat(20),m={mode:'public' as const,version,snapshot:'d'.repeat(64),created:'2026-12-07',entries:1,sources:[],credits:{},license:'test',kanaIndex:true,posIndex:true};
 globalThis.fetch=async input=>{
  const url=String(input);calls.push(url);
  const value=url.includes('/api/entry/')?{id:1}:url.includes('/entries/')?[{id:1}]:url.includes('/search/')?[['甲',1,'甲','こう','こう','N1']]:[[1,'甲','こう','N1']];
  return new Response(JSON.stringify(value))
 };
 try{
  await Promise.all([detail(m,1),detail(m,1)]);await detail(m,1);
  await search(m,'甲','','N1','noun');await search(m,'甲','こう','N1','noun');
  await browse(m,'か','N1',1,'noun');await browse(m,'か','N1',1,'noun');
  assert.equal(calls.filter(x=>x.includes('/entries/')).length,1);assert.equal(calls.filter(x=>x.includes('/search/')).length,1);
  assert.equal(calls.filter(x=>x.includes('/pos/')).length,1);assert.equal(calls.filter(x=>x.includes('/kana/')).length,1);
  await detail({...m,version:'e'.repeat(20)},1);assert.equal(calls.filter(x=>x.includes('/entries/')).length,2);
  await detail({...m,mode:'local'},1);await detail({...m,mode:'local'},1);assert.equal(calls.filter(x=>x.includes('/api/entry/')).length,2)
 }finally{globalThis.fetch=prior}
});

// The optimized path must reproduce the original scan, including Unicode ordering,
 // duplicates, exact-first ranking, filters and limits.
test('binary prefix search is equivalent on sorted and unsorted shards',()=>{
 const keys=['','あ','あい','あいう','か','かき','甲','甲乙','語','\uE000','\uE000甲','𠀀','𠀀語','𠮷'];
 const rows:IndexRow[]=keys.flatMap((key,i)=>Array.from({length:9},(_,j):IndexRow=>[key,(i*7+j)%51,key+'-'+j,j%2?'こう':'か',j%2?'こう':'か',j%3?'N1':'N2']));
 const allowed=new Set(Array.from({length:25},(_,i)=>i*2));
 const old=rows.slice().reverse();
 const sorted=indexSearchRows(rows),unsorted=indexSearchRows(old);
 assert.equal(sorted.sorted,true);assert.equal(unsorted.sorted,false);
 for(const [source,index] of [[rows,sorted],[old,unsorted]] as const){
  for(const q of [...keys,'カ','ｶ','甲丙','𠀀甲','不存在'])for(const reading of ['','コウ','か'])for(const level of ['','N1','N2'])for(const limit of [1,7,60])for(const ids of [undefined,allowed]){
   assert.deepEqual(chooseIndexed(index,q,reading,level,limit,ids),choose(source,q,reading,level,limit,ids));
  }
 }
});
test('cached browse pages preserve filters, clamp bounds and isolate catalog versions',async()=>{
 const {browse}=await import('../src/catalog.ts');
 const rows=Array.from({length:245},(_,i):[number,string,string,string]=>[i,'甲'+i,'こう',i%2?'N1':'N2']);
 const noun=rows.filter(r=>r[0]%3!==0),verb=rows.filter(r=>r[0]%5===0);
 const m={mode:'public' as const,version:'a'.repeat(20),snapshot:'b'.repeat(64),created:'2026-12-07',entries:245,sources:[],credits:{},license:'test',kanaIndex:true,posIndex:true};
 const prior=globalThis.fetch,calls:string[]=[];
 globalThis.fetch=async input=>{const url=String(input);calls.push(url);return new Response(JSON.stringify(url.includes('pos/noun')?noun:url.includes('pos/verb')?verb:rows))};
 try{
  for(const [level,pos] of [['N1','noun'],['N1','noun'],['N2','noun'],['N1','verb'],['',''],['N1','noun']]){
   const ids=pos?new Set((pos==='noun'?noun:verb).map(r=>r[0])):undefined;
   for(const page of [1,2,99,-1])assert.deepEqual(await browse(m,'か',level,page,pos),kanaPage(rows,level,page,ids));
  }
  assert.equal(calls.filter(x=>x.includes('/kana/')).length,1);
  await browse({...m,version:'b'.repeat(20)},'か','N1',1,'noun');
  assert.equal(calls.filter(x=>x.includes('/kana/')).length,2);
 }finally{globalThis.fetch=prior}
});

import {displayNote} from '../src/jmdict-labels.ts';
test('JMdict entity labels are readable without changing raw sense data',()=>{
 assert.equal(displayNote('&form;'),'正式、郑重用语');
 assert.equal(displayNote('&col;'),'口语');
 assert.equal(displayNote('&unmapped;'),'JMdict 用法标记：unmapped');
 assert.equal(displayNote('ordinary note'),'ordinary note');
});
test('entry references remain separate and do not alter cached base entry',async()=>{
 const {detail}=await import('../src/catalog.ts');
 const original=globalThis.fetch,version='f'.repeat(20),base={mode:'public' as const,version,snapshot:'a'.repeat(64),created:'2026-12-07',entries:1,sources:[],credits:{},license:'test'};
 const row={id:1400800,forms:['相'],readings:['あい'],senses:[{id:1,notes:['&form;']}],translations:[]};
 const refs=[{id:1400800,references:[{sourceSense:0,status:'unmatched',glosses:['互；相；共；同'],candidate:{sense:1,method:'overlap_review',sharedGlosses:['mutually','together']}}]}];
 globalThis.fetch=async url=>new Response(JSON.stringify(String(url).includes('chinese-references.json')?refs:[row]));
 try{
  const result=await detail({...base,chineseReferenceCount:1},1400800);
  assert.deepEqual(result.chineseReferences,refs[0].references);
  assert.deepEqual(result.translations,[]);
  assert.equal((await detail(base,1400800)).chineseReferences,undefined);
  assert.deepEqual(result.senses,row.senses);
 }finally{globalThis.fetch=original}
});
test('revised references retain their provenance and reject unsupported review labels',async()=>{
 const {detail}=await import('../src/catalog.ts');
 const original=globalThis.fetch,base={mode:'public' as const,snapshot:'a'.repeat(64),created:'2026-12-07',entries:1,sources:[],credits:{},license:'test',chineseReferenceCount:1};
 const row={id:1400800,forms:['相'],readings:['あい'],senses:[],translations:[]};
 try{
  for(const [index,status] of ['ai_revised_unreviewed','reviewed','human',null].entries()){
   const refs=[{id:1400800,references:[{sourceSense:0,status:'unmatched',glosses:['修订译文'],reviewStatus:status}]}];
   globalThis.fetch=async url=>new Response(JSON.stringify(String(url).includes('chinese-references.json')?refs:[row]));
   const manifest={...base,version:String(index+1).repeat(20)};
   if(status==='ai_revised_unreviewed')assert.equal((await detail(manifest,1400800)).chineseReferences?.[0].reviewStatus,status);
   else await assert.rejects(detail(manifest,1400800),/审校标记无效/);
  }
 }finally{globalThis.fetch=original}
});
