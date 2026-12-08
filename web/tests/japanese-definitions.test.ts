import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {detail} from '../src/catalog.ts';
import type {Entry,Manifest} from '../src/catalog.ts';
import {signature} from '../src/entry-signature.ts';
import {japaneseTargetHash} from '../public/sdk/v1/client.mjs';
import {checkJapaneseCapability,japaneseForSense,japaneseReviewLabel} from '../src/japanese-definitions.ts';
import type {JapaneseDefinition,JapaneseSource} from '../src/japanese-definitions.ts';

const entry:Entry={id:1279700,forms:['構える'],readings:['かまえる'],pairs:[{form:'構える',reading:'かまえる'}],senses:[{id:1,pos:['v1','vt'],glosses:[{lang:'eng',text:'to establish',kind:null}],restrictions:[],notes:[]}]};
const source:JapaneseSource={id:'jmdict_ja_supplement',name:'Project Japanese explanations',version:'1',url:'https://example.invalid/project',license:'CC BY-SA 4.0',licenseUrl:'https://creativecommons.org/licenses/by-sa/4.0/',licenseText:'Test license text',attribution:'JMdict / EDRDG',modifications:'Original Japanese wording.'};
const sources:JapaneseSource[]=[source,...(['wordnet','wordnet_english','verb_handbook'] as const).map(id=>({...source,id,name:id}))];
function canonical(value:unknown):string{
 if(Array.isArray(value))return '['+value.map(canonical).join(',')+']';
 if(value&&typeof value==='object')return '{'+Object.entries(value).sort(([a],[b])=>a<b?-1:1).map(([k,v])=>JSON.stringify(k)+':'+canonical(v)).join(',')+'}';
 return JSON.stringify(value);
}
async function fixture(version:string){
 const targetHash=await japaneseTargetHash({...entry,pairs:entry.pairs!},1);
 const body={source:'jmdict_ja_supplement' as const,sourceEntry:String(entry.id),sourceSense:'1',targetHash,text:'住居や店を設ける。',examples:[],method:'ai_assisted' as const};
 const definition:JapaneseDefinition={...body,key:'jmdict_ja_supplement:1279700:1',sourceHash:createHash('sha256').update(canonical(body)).digest('hex'),pairs:entry.pairs!,status:'supplement',sense:1,reviewStatus:'unreviewed'};
 const m:Manifest={mode:'public',version,snapshot:'a'.repeat(64),created:'2026-12-07',entries:1,sources:['dictionary'],credits:{},license:'test',japaneseIndex:1,japaneseBucketCount:256,japaneseEntryCount:1,japaneseDefinitionCount:1,japaneseCandidateCount:0,japaneseSupplementCount:1,japaneseReviewedCount:0};
 const data:Record<string,unknown>={['entries/'+entry.id%1024+'.json']:[entry],'japanese/index.json':Array.from({length:256},(_,i)=>[i,i===entry.id%256?1:0,i===entry.id%256?1:0]),'japanese/sources.json':sources,['japanese/entries/'+entry.id%256+'.json']:[{id:entry.id,definitions:[definition]}]};
 const calls:string[]=[];
 const fetcher:typeof fetch=async url=>{const path=String(url).split(version+'/')[1];calls.push(path);return path in data?new Response(JSON.stringify(data[path])):new Response('',{status:503})};
 return {m,data,calls,fetcher,definition};
}

test('web detail merges verified Japanese evidence once without changing core or study signatures',async()=>{
 const f=await fixture('f'.repeat(20)),previous=globalThis.fetch;globalThis.fetch=f.fetcher;
 try{
  const [a,b]=await Promise.all([detail(f.m,entry.id),detail(f.m,entry.id)]);
  assert.equal(a.japaneseStatus,'available');assert.deepEqual(a.japaneseDefinitions,[f.definition]);
  assert.equal(f.calls.length,4);assert.deepEqual(b,a);
  assert.equal(await signature(a),await signature(entry));assert.equal(entry.japaneseDefinitions,undefined);
  assert.deepEqual(japaneseForSense(a,1),[f.definition]);assert.deepEqual(japaneseForSense(a,2),[]);
  assert.match(japaneseReviewLabel(f.definition),/AI 辅助整理.*未人工审校/);
 }finally{globalThis.fetch=previous}
});

test('failed optional Japanese layer is distinguished from missing coverage and does not hide the entry',async()=>{
 const f=await fixture('e'.repeat(19)+'1'),previous=globalThis.fetch;delete f.data['japanese/entries/'+entry.id%256+'.json'];globalThis.fetch=f.fetcher;
 try{
  const found=await detail(f.m,entry.id);assert.equal(found.japaneseStatus,'error');assert.deepEqual(found.senses,entry.senses);assert.equal(found.japaneseDefinitions,undefined);
  f.data['japanese/entries/'+entry.id%256+'.json']=[{id:entry.id,definitions:[f.definition]}];
  assert.equal((await detail(f.m,entry.id)).japaneseStatus,'available');
 }finally{globalThis.fetch=previous}
});

test('Japanese candidate and unassigned references never become assigned sense explanations',async()=>{
 const f=await fixture('e'.repeat(19)+'2');
 const reference:JapaneseDefinition={...f.definition,source:'wordnet',key:'wordnet:a:b',sourceEntry:'a',sourceSense:'b',status:'candidate',method:'english_gloss_overlap',candidates:[{sense:1,sharedGlosses:['to establish'],targetHash:f.definition.targetHash!}]};
 delete reference.sense;delete reference.targetHash;
 assert.deepEqual(japaneseForSense({...entry,japaneseDefinitions:[reference]},1),[]);
 assert.match(japaneseReviewLabel(reference),/候选/);
});

test('partial or contradictory capabilities fail and reviewed supplements may overlap counts',async()=>{
 const f=await fixture('e'.repeat(19)+'3');
 assert.doesNotThrow(()=>checkJapaneseCapability(f.m as unknown as Record<string,unknown>));
 assert.doesNotThrow(()=>checkJapaneseCapability({...f.m,japaneseReviewedCount:1}));
 assert.throws(()=>checkJapaneseCapability({...f.m,japaneseEntryCount:2}));
 assert.throws(()=>checkJapaneseCapability({...f.m,japaneseBucketCount:64}));
 assert.throws(()=>checkJapaneseCapability({japaneseEntryCount:1}));
});

test('invalid optional capability keeps the verified core available and makes no Japanese request',async()=>{
 const f=await fixture('d'.repeat(19)+'4'),previous=globalThis.fetch;globalThis.fetch=f.fetcher;
 try{
  const result=await detail({...f.m,japaneseBucketCount:64},entry.id);
  assert.equal(result.japaneseStatus,'error');assert.deepEqual(result.senses,entry.senses);
  assert.equal(f.calls.some(path=>path.startsWith('japanese/')),false);
 }finally{globalThis.fetch=previous}
});

test('Japanese study answers require assigned, pair-scoped senses and keep unreviewed labels',async()=>{
 const {studyMeaning}=await import('../src/study-meaning.ts');
 const f=await fixture('d'.repeat(20));
 const enriched={...entry,japaneseDefinitions:[f.definition],translations:[{master_sense:1,glosses:[{text:'设立'}],review_status:'source_unreviewed'}]};
 assert.match(studyMeaning(enriched,entry.pairs![0],'ja'),/住居や店を設ける。.*未人工审校/);
 assert.match(studyMeaning(enriched,entry.pairs![0],'ja'),/中文：设立/);
 assert.equal(studyMeaning(enriched,entry.pairs![0],'zh'),'设立');
 assert.equal(studyMeaning(enriched,entry.pairs![0],'en'),'to establish');
 assert.equal(studyMeaning(enriched,{form:'構える',reading:'まちがい'},'ja'),'');
 const candidate={...f.definition,status:'candidate' as const};
 assert.equal(studyMeaning({...enriched,japaneseDefinitions:[candidate]},entry.pairs![0],'ja'),'设立');
 const otherPair={form:'別',reading:'べつ'},scope={...enriched,pairs:[...entry.pairs!,otherPair],senses:[{...entry.senses[0],restrictions:[{type:'stagk',value:'構える'}]}]};
 assert.equal(studyMeaning(scope,otherPair,'ja'),'');
});
