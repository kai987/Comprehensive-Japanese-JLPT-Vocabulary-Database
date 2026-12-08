import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {createVocabularyClient,japaneseTargetHash,validateJapaneseDefinitions,validateJapaneseIndex,validateJapaneseSources} from '../public/sdk/v1/client.mjs';
import type {Entry,JapaneseDefinition,JapaneseSource,Metadata} from '../public/sdk/v1/client.mjs';

const version='a'.repeat(20),snapshot='b'.repeat(64),base='https://example.invalid/dictionary/';
const pair={form:'甲',reading:'こう'};
const entry:Entry={id:1,forms:['甲','乙'],readings:['こう','おつ'],pairs:[pair,{form:'乙',reading:'おつ'}],senses:[
 {id:1,pos:['n'],glosses:[{lang:'eng',text:'first'}],restrictions:[{type:'stagk',value:'甲'}],notes:['test note']},
 {id:2,pos:[],glosses:[{lang:'eng',text:'second',kind:null}],restrictions:[{type:'stagk',value:'乙'}],notes:[]},
]};
const sources:JapaneseSource[]=['wordnet','wordnet_english','verb_handbook','jmdict_ja_supplement'].map(id=>({id:id as JapaneseSource['id'],name:id,version:'1',url:'https://example.invalid/'+id,license:'test license',licenseUrl:'https://example.invalid/license',licenseText:'test license text',attribution:'test attribution',modifications:'Extracted and matched to JMdict.'}));
function supplementHash(d:JapaneseDefinition){
 const projection={examples:d.examples,method:d.method,source:d.source,sourceEntry:d.sourceEntry,sourceSense:d.sourceSense,targetHash:d.targetHash,text:d.text};
 return createHash('sha256').update(JSON.stringify(projection)).digest('hex');
}
async function fixture(capability=true){
 const targetHash=await japaneseTargetHash(entry,1);
 const reference:JapaneseDefinition={key:'wordnet:reference:1',source:'wordnet',sourceEntry:'reference',sourceSense:'1',sourceHash:'d'.repeat(64),text:'出典の参考説明。',examples:['参考例文。'],pairs:[pair],status:'reference',method:'exact_pair_pos',reviewStatus:'unreviewed'};
 const candidate:JapaneseDefinition={...reference,key:'wordnet:candidate:1',sourceEntry:'candidate',status:'candidate',method:'english_gloss_overlap',candidates:[{sense:1,sharedGlosses:['first'],targetHash}]};
 const supplement:JapaneseDefinition={...reference,key:'jmdict_ja_supplement:1:1',source:'jmdict_ja_supplement',sourceEntry:'1',sourceSense:'1',text:'学習用の補足説明。',status:'supplement',method:'ai_assisted',sense:1,targetHash};
 supplement.sourceHash=supplementHash(supplement);
 const definitions:JapaneseDefinition[]=[supplement,candidate,reference];
 const metadata:Metadata={mode:'public',version,snapshot,created:'2026-12-09',entries:2,sources:['dictionary'],credits:{dictionary:'test'},license:'test'};
 if(capability)Object.assign(metadata,{japaneseIndex:1,japaneseBucketCount:256,japaneseEntryCount:1,japaneseDefinitionCount:3,japaneseCandidateCount:1,japaneseSupplementCount:1,japaneseReviewedCount:0});
 const rows=Array.from({length:256},(_,i)=>[i,i===1?1:0,i===1?3:0]);
 const data=new Map<string,string>();
 const set=(path:string,value:unknown)=>data.set(path,JSON.stringify(value));
 set('manifest.json',metadata);
 set(version+'/search/0.json',[]);
 set(version+'/entries/1.json',[entry]);
 set(version+'/entries/2.json',[{...entry,id:2}]);
 set(version+'/japanese/index.json',rows);
 set(version+'/japanese/sources.json',sources);
 set(version+'/japanese/entries/1.json',[{id:1,definitions}]);
 function seal(){
  const files=Object.fromEntries([...data].filter(([p])=>p!=='catalog-integrity.json').map(([p,s])=>[p,{bytes:Buffer.byteLength(s),sha256:createHash('sha256').update(s).digest('hex')}]));
  set('catalog-integrity.json',{schema:1,producer:'c'.repeat(64),files});
 }
 seal();
 const calls:string[]=[],failed=new Set<string>();
 const fetchImpl:typeof fetch=async input=>{const path=String(input).split('/data/')[1]??'';calls.push(path);return data.has(path)&&!failed.has(path)?new Response(data.get(path)):new Response('',{status:503})};
 return {client:createVocabularyClient({baseUrl:base,fetchImpl}),data,set,seal,calls,failed,definitions,reference,candidate,supplement,metadata,rows};
}

test('Japanese capability is opt-in and legacy snapshots never request a sidecar',async()=>{
 for(const capability of [false,true]){
  const f=await fixture(capability),s=await f.client.openSnapshot();
  assert.deepEqual(await s.getEntry(1),entry);
  const before=await s.makeReference(1,pair.form,pair.reading);
  assert.equal(f.calls.filter(p=>p.includes('/japanese/')).length,0);
  if(!capability){
   const result=await s.getEntry(1,{japanese:true});
   assert.equal(result?.japaneseStatus,'unsupported');assert.deepEqual(result?.japaneseDefinitions,[]);
   assert.equal(f.calls.filter(p=>p.includes('/japanese/')).length,0);
  }else{
   const result=await s.getEntry(1,{japanese:true});assert.equal(result?.japaneseStatus,'available');
   assert.equal(f.calls.filter(p=>p.includes('/japanese/')).length,3);
  }
  assert.deepEqual(await s.makeReference(1,pair.form,pair.reading),before);
  assert.deepEqual(await s.getEntry(1),entry);
 }
});

test('Japanese evidence shares verified reads, preserves ownership, and distinguishes missing entries',async()=>{
 const f=await fixture(),s=await f.client.openSnapshot();
 const [a,b]=await Promise.all([s.getEntry(1,{japanese:true}),s.getEntry(1,{japanese:true})]);
 assert.equal(f.calls.filter(p=>p.includes('/japanese/')).length,3);
 assert.deepEqual(a?.japaneseDefinitions,f.definitions);assert.deepEqual(a?.japaneseSources,sources);
 a!.japaneseDefinitions![0].text='changed';a!.japaneseSources![0].url='https://changed.invalid/';
 assert.equal(b!.japaneseDefinitions![0].text,'学習用の補足説明。');
 assert.equal((await s.getEntry(1,{japanese:true}))!.japaneseSources![0].url,sources[0].url);
 assert.equal((await s.getEntry(2,{japanese:true}))?.japaneseStatus,'missing');
 assert.equal(await s.getEntry(999,{japanese:true}),null);
 assert.equal(f.calls.filter(p=>p.includes('/japanese/')).length,3);
});

test('source, index and entry failures keep core evidence and permit a retry',async()=>{
 for(const path of ['japanese/index.json','japanese/sources.json','japanese/entries/1.json']){
  const f=await fixture(),s=await f.client.openSnapshot(),key=version+'/'+path;
  f.failed.add(key);
  const result=await s.getEntry(1,{japanese:true});
  assert.equal(result?.japaneseStatus,'error');assert.deepEqual(result?.senses,entry.senses);assert.deepEqual(result?.japaneseDefinitions,[]);
  f.failed.delete(key);
  assert.equal((await s.getEntry(1,{japanese:true}))?.japaneseStatus,'available');
 }
 const f=await fixture(),s=await f.client.openSnapshot();
 f.data.set(version+'/japanese/entries/1.json','[]');
 assert.equal((await s.getEntry(1,{japanese:true}))?.japaneseStatus,'error');
 assert.deepEqual(await s.getEntry(1),entry);
});

test('missing inventory and invalid capability metadata fail closed only for Japanese evidence',async()=>{
 for(const mutate of [
  (f:Awaited<ReturnType<typeof fixture>>)=>f.data.delete(version+'/japanese/sources.json'),
  (f:Awaited<ReturnType<typeof fixture>>)=>f.set('manifest.json',{...f.metadata,japaneseBucketCount:64}),
  (f:Awaited<ReturnType<typeof fixture>>)=>f.set(version+'/japanese/index.json',f.rows.slice(1)),
  (f:Awaited<ReturnType<typeof fixture>>)=>f.set(version+'/japanese/entries/1.json',[{id:257,definitions:f.definitions},{id:257,definitions:f.definitions}]),
 ]){
  const f=await fixture();mutate(f);f.seal();const s=await f.client.openSnapshot();
  assert.equal((await s.getEntry(1,{japanese:true}))?.japaneseStatus,'error');
  assert.deepEqual(await s.getEntry(1),entry);
 }
});

test('source links, exact pairs, restrictions and sense hashes are checked before exposure',async()=>{
 const f=await fixture();
 assert.throws(()=>validateJapaneseSources(sources.map((s,i)=>i?s:{...s,url:'javascript:alert(1)'})),{code:'schema'});
 assert.throws(()=>validateJapaneseSources(sources.map((s,i)=>i?s:{...s,licenseUrl:'https://user:pass@example.invalid/'})),{code:'schema'});
 assert.throws(()=>validateJapaneseSources([sources[0],sources[0]]),{code:'schema'});
 assert.throws(()=>validateJapaneseSources(sources.slice(0,3)),{code:'schema'});
 for(const patch of [
  {pairs:[{form:'甲',reading:'おつ'}]},
  {pairs:[{form:'乙',reading:'おつ'}]},
  {targetHash:'0'.repeat(64)},
  {sense:99},
  {source:'unknown'},
  {source:'wordnet',key:'wordnet:1:1'},
  {sourceEntry:'2',key:'jmdict_ja_supplement:2:1'},
  {key:'wrong'},
  {text:'Changed supplement wording.'},
  {reviewStatus:'reviewed'},
  {unknown:'field'},
 ])await assert.rejects(validateJapaneseDefinitions([{...f.supplement,...patch}],entry,sources));
 await assert.rejects(validateJapaneseDefinitions([{...f.candidate,candidates:[{sense:2,sharedGlosses:['second'],targetHash:await japaneseTargetHash(entry,2)}]}],entry,sources),{code:'schema'});
 await assert.rejects(validateJapaneseDefinitions([{...f.reference,sense:1,targetHash:await japaneseTargetHash(entry,1)}],entry,sources),{code:'schema'});
 await assert.rejects(validateJapaneseDefinitions([{...f.candidate,candidates:[]}],entry,sources),{code:'schema'});
 await assert.rejects(validateJapaneseDefinitions([{...f.reference,source:'jmdict_ja_supplement',key:'jmdict_ja_supplement:reference:1'}],entry,sources),{code:'schema'});
 const changed=structuredClone(entry);changed.senses[0].glosses[0].text='meaning changed';
 await assert.rejects(validateJapaneseDefinitions([f.supplement],changed,sources),{code:'snapshot'});
});

test('human review requires attribution; reviewed supplements may overlap summary counts',async()=>{
 const f=await fixture(),reviewed={...f.supplement,reviewStatus:'reviewed',reviewer:'test reviewer',reviewDate:'2026-12-09'};
 assert.equal((await validateJapaneseDefinitions([reviewed],entry,sources)).length,1);
 assert.equal((await validateJapaneseDefinitions([{...f.reference,status:'reviewed',method:'human',sense:1,targetHash:await japaneseTargetHash(entry,1),reviewStatus:'reviewed',reviewer:'test reviewer',reviewDate:'2026-12-09'}],entry,sources)).length,1);
 await assert.rejects(validateJapaneseDefinitions([{...reviewed,reviewDate:'2026-02-30'}],entry,sources),{code:'schema'});
 assert.equal(validateJapaneseIndex(f.rows,{...f.metadata,japaneseReviewedCount:2}).length,256);
});

test('candidate evidence is normalized whole English gloss text, with Python-compatible casefold',async()=>{
 const f=await fixture(),unusual=structuredClone(entry);
 unusual.senses[0].glosses=[{lang:'eng',text:'  STRAẞE\u0085Σίσυφος  '},{lang:'eng',text:'first person'}];
 const candidate={...f.candidate,candidates:[{sense:1,sharedGlosses:['strasse σίσυφοσ'],targetHash:await japaneseTargetHash(unusual,1)}]};
 assert.equal((await validateJapaneseDefinitions([candidate],unusual,sources)).length,1);
 for(const sharedGlosses of [['first'],['first PERSON'],['unrelated'],['first person','first person'],['strasse σίσυφοσ','first person']])await assert.rejects(validateJapaneseDefinitions([{...candidate,candidates:[{...candidate.candidates[0],sharedGlosses}]}],unusual,sources),{code:'schema'});
});

test('target hashes preserve original notes and inherited POS, including Unicode pair ordering',async()=>{
 const inherited=structuredClone(entry);inherited.senses[1].pos=['n'];
 assert.equal(await japaneseTargetHash(entry,2),await japaneseTargetHash(inherited,2));
 const changed=structuredClone(entry);changed.senses[0].notes=[];
 assert.notEqual(await japaneseTargetHash(entry,1),await japaneseTargetHash(changed,1));
 const extended={...entry,pairs:[{form:'𠮷',reading:'よし'},{form:'﨑',reading:'さき'}]};
 assert.equal(await japaneseTargetHash(extended,1),await japaneseTargetHash({...extended,pairs:extended.pairs.toReversed()},1));
 // Fixed digest from Python json.dumps(sort_keys=True, ensure_ascii=False,
 // separators=(',', ':')); guards the shared exporter/SDK binding contract.
 assert.equal(await japaneseTargetHash(entry,1),'35dc3117fb60072a17f34edba7bbe7a28f74326a90ef25c4b0cad85e50d47793');
});
