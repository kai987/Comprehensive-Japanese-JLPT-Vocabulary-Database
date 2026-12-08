import test from 'node:test';
import assert from 'node:assert/strict';
import {browse,detail,kanaPage,POS_OPTIONS} from '../src/catalog.ts';
import type {KanaRow,Manifest,ChineseReference,ChineseSupplement} from '../src/catalog.ts';

let serial=3000;
function manifest(extra:Partial<Manifest>={}):Manifest{return {mode:'public',version:(serial++).toString(16).padStart(20,'0'),snapshot:'b'.repeat(64),created:'2026-12-07',entries:2105,sources:['dictionary'],credits:{},license:'test',kanaIndex:true,posIndex:true,...extra}}
const posKeys=POS_OPTIONS.map(p=>p.id||'all');
function respond(data:Record<string,unknown>,calls:string[]){return async(input:RequestInfo|URL)=>{
 const path=String(input).split('/').slice(3).join('/');calls.push(path);
 return Object.hasOwn(data,path)?new Response(JSON.stringify(data[path])):new Response('',{status:404});
}}
function browseFixture(){
 const rows:KanaRow[]=Array.from({length:2105},(_,i)=>[i+1,'表記'+i,'あ'+i,i%2?'N1':'N2']);
 const groups:Record<string,KanaRow[]>={'all':rows,'12354':rows.slice(0,180),'12394':rows.slice(1000).map(r=>[r[0],r[1],'な'+r[0],r[3]])};
 const members:Record<string,Set<number>>=Object.fromEntries(posKeys.map(p=>[p,new Set(rows.filter(r=>p==='all'||p==='noun'&&r[0]%3!==0||p==='verb'&&r[0]%7===0).map(r=>r[0]))]));
 const data:Record<string,unknown>={};
 for(const [scope,source] of Object.entries(groups))for(const level of ['','N1','N2','N3','N4','N5']){
  const counts=[];
  for(const pos of posKeys){
   const selected=source.filter(r=>(!level||r[3]===level)&&members[pos].has(r[0]));
   counts.push(selected.length<=960?[pos,selected.length,selected]:[pos,selected.length]);
   if(selected.length>960)for(let start=0;start<selected.length;start+=960)data[`browse/${scope}-${level||'all'}-${pos}-${start/960}.json`]=selected.slice(start,start+960);
  }
  data[`browse/${scope}-${level||'all'}.json`]=counts;
 }
 for(const pos of posKeys)data[`pos/${pos}.json`]=rows.filter(r=>members[pos].has(r[0]));
 for(const scope of ['12354','12394'])data[`kana/${scope}.json`]=groups[scope];
 const m=manifest({browseIndex:1,browseBlockSize:960,posCounts:Object.fromEntries(posKeys.map(p=>[p,members[p].size])),kanaCounts:{'あ':180,'な':1105}});
 return {m,data,groups,members};
}

test('paged public browse reproduces every legacy page, filter, display pair and clamp',async()=>{
 const {m,data,groups,members}=browseFixture(),prior=globalThis.fetch,calls:string[]=[];globalThis.fetch=respond(data,calls);
 try{
  for(const [group,scope] of [['all','all'],['あ','12354'],['な','12394']])for(const level of ['','N1','N2','N5'])for(const pos of ['','noun','verb'])for(const page of [1,2,16,17,36,999,-1,NaN]){
   assert.deepEqual(await browse(m,group,level,page,pos),kanaPage(groups[scope],level,page,pos?members[pos]:undefined),JSON.stringify({group,level,pos,page}));
  }
  assert.ok(calls.every(p=>p.startsWith('browse/')));assert.ok(calls.some(p=>p==='browse/all-all-all-1.json'));
  const before=calls.length;await browse(m,'あ','N5',1);assert.equal(calls.length,before);
  const legacy={...m,browseIndex:undefined,browseBlockSize:undefined};
  assert.deepEqual(await browse(legacy,'な','N1',2,'noun'),kanaPage(groups['12394'],'N1',2,members.noun));
  assert.ok(calls.includes('kana/12394.json'));assert.ok(calls.includes('pos/noun.json'));
 }finally{globalThis.fetch=prior}
});

test('paged index cache shares a count/block request and isolates versions',async()=>{
 const {m,data}=browseFixture(),prior=globalThis.fetch,calls:string[]=[];globalThis.fetch=respond(data,calls);
 try{
  await Promise.all([browse(m,'all','',1),browse(m,'all','',2)]);
  assert.deepEqual(calls,['browse/all-all.json','browse/all-all-all-0.json']);
  await browse(m,'all','',16);assert.equal(calls.length,2);
  await browse(m,'all','',17);assert.equal(calls.at(-1),'browse/all-all-all-1.json');
  await browse({...m,version:manifest().version},'all','',1);assert.equal(calls.length,5);
 }finally{globalThis.fetch=prior}
});

test('bad count tables or blocks fail closed without loading legacy indexes',async()=>{
 const prior=globalThis.fetch;
 const changes=[
  (data:Record<string,unknown>)=>{(data['browse/12354-N1.json'] as unknown[][])[0][1]=-1},
  (data:Record<string,unknown>)=>{(data['browse/12354-N1.json'] as unknown[][])[1][0]='all'},
  (data:Record<string,unknown>)=>{(data['browse/12354-N1.json'] as unknown[][])[0].pop()},
  (data:Record<string,unknown>)=>{const rows=(data['browse/12354-N1.json'] as [string,number,KanaRow[]][])[0][2];rows[1]=rows[0]},
  (data:Record<string,unknown>)=>{const rows=(data['browse/12354-N1.json'] as [string,number,KanaRow[]][])[0][2];rows[0][3]='N2'},
 ];
 try{
  for(const change of changes){
   const {m,data}=browseFixture(),calls:string[]=[];change(data);globalThis.fetch=respond(data,calls);
   await assert.rejects(browse(m,'あ','N1',1),/分页浏览索引无效/);assert.deepEqual(calls,['browse/12354-N1.json']);
  }
  const {m,data}=browseFixture(),calls:string[]=[];data['browse/all-all-all-0.json']=[];globalThis.fetch=respond(data,calls);
  await assert.rejects(browse(m,'all','',1),/分页浏览索引无效/);
  await assert.rejects(browse({...m,browseBlockSize:60},'all','',1),/分页浏览索引无效/);
  await assert.rejects(browse(m,'all','../N1',1),/分页浏览索引无效/);
 }finally{globalThis.fetch=prior}
});

function chineseFixture(){
 const candidate={sense:1,method:'overlap_review' as const,sharedGlosses:['mutually','together']};
 const references:{id:number;references:ChineseReference[]}[]=[1,2,65].map(id=>({id,references:[{sourceSense:0,status:'unmatched',glosses:['互；相；共；同'],reviewStatus:'ai_revised_unreviewed',candidate}]}));
 const supplements:ChineseSupplement[]=[65,130].map(id=>({id,sense:2,sourceHash:'d'.repeat(64),glosses:['补充'],source:'JMdict',method:'ai_assisted',reviewStatus:'unreviewed'}));
 const data:Record<string,unknown>={'chinese-references.json':references,'chinese-supplements.json':supplements},index=[];
 for(let i=0;i<64;i++){
  const refs=references.filter(r=>r.id%64===i),extra=supplements.filter(r=>r.id%64===i);
  index.push([i,refs.length,extra.length,new Set(extra.map(r=>r.id)).size]);
  data[`chinese/references/${i}.json`]=refs;data[`chinese/supplements/${i}.json`]=extra;
 }
 data['chinese/index.json']=index;
 for(const id of [1,2,64,65,130])data[`entries/${id}.json`]=[{id,forms:['相'],readings:['あい'],senses:[],translations:[]}];
 return {data,references,supplements,m:manifest({entries:5,chineseIndex:1,chineseBucketCount:64,chineseReferenceCount:3,chineseReferenceOnlyCount:0,chineseSupplementCount:2,chineseSupplementEntryCount:2})};
}

test('detail uses only its Chinese bucket and retains full candidate/provenance semantics',async()=>{
 const {m,data,references,supplements}=chineseFixture(),prior=globalThis.fetch,calls:string[]=[];globalThis.fetch=respond(data,calls);
 try{
  const [first]=await Promise.all([detail(m,1),detail(m,1)]);assert.deepEqual(first.chineseReferences,references[0].references);
  const both=await detail(m,65);assert.deepEqual(both.chineseReferences,references[2].references);assert.deepEqual(both.chineseSupplements,[supplements[0]]);
  assert.equal((await detail(m,64)).chineseReferences,undefined);
  assert.equal(calls.filter(p=>p==='chinese/index.json').length,1);assert.equal(calls.filter(p=>p==='chinese/references/1.json').length,1);
  assert.equal(calls.filter(p=>p==='chinese/supplements/1.json').length,1);assert.ok(!calls.some(p=>p.endsWith('/0.json')));
  assert.ok(!calls.includes('chinese-references.json'));assert.ok(!calls.includes('chinese-supplements.json'));
  const legacy=await detail({...m,chineseIndex:undefined,chineseBucketCount:undefined},65);
  assert.deepEqual(legacy,both);assert.ok(calls.includes('chinese-references.json'));assert.ok(calls.includes('chinese-supplements.json'));
  await detail({...m,version:manifest().version},65);assert.equal(calls.filter(p=>p==='chinese/index.json').length,2);
 }finally{globalThis.fetch=prior}
});

test('Chinese bucket headers, membership, duplicate rows and candidate validation remain mandatory',async()=>{
 const prior=globalThis.fetch;
 const changes=[
  (data:Record<string,unknown>)=>(data['chinese/index.json'] as number[][]).pop(),
  (data:Record<string,unknown>)=>{(data['chinese/index.json'] as number[][])[1][1]=1},
  (data:Record<string,unknown>)=>{(data['chinese/references/1.json'] as {id:number}[])[0].id=2},
  (data:Record<string,unknown>)=>{const rows=data['chinese/references/1.json'] as unknown[];rows[1]=rows[0]},
  (data:Record<string,unknown>)=>{const rows=data['chinese/references/1.json'] as {references:ChineseReference[]}[];rows[0].references[0].candidate!.sharedGlosses=[]},
  (data:Record<string,unknown>)=>{const rows=data['chinese/references/1.json'] as {references:ChineseReference[]}[];rows[0].references[0].reviewStatus='reviewed' as never},
  (data:Record<string,unknown>)=>{const rows=data['chinese/supplements/1.json'] as ChineseSupplement[];rows[0].glosses=[]},
 ];
 try{
  for(const change of changes){
   const {m,data}=chineseFixture(),calls:string[]=[];change(data);globalThis.fetch=respond(data,calls);
   await assert.rejects(detail(m,65),/中文/);assert.ok(!calls.includes('chinese-references.json'));
  }
 }finally{globalThis.fetch=prior}
});
