import test from 'node:test';
import assert from 'node:assert/strict';
import {SDK_VERSION,hasJapaneseLearning,validateJapaneseLearning,validateJapaneseLearningCatalog} from '../public/sdk/v1/client.mjs';
import {learningCatalogFixture,learningFixtureEntry,rehashLearning} from './fixtures/japanese-learning.mjs';

test('learning requires double opt-in and legacy/default reads never request it',async()=>{
 assert.equal(SDK_VERSION,'1.4.0');
 for(const capability of [false,true]){
  const f=await learningCatalogFixture({capability}),s=await f.client.openSnapshot();
  const before=f.calls.length;
  await assert.rejects(s.getEntry(f.entry.id,{learning:true}),{code:'input'});
  await assert.rejects(s.getEntry(f.entry.id,{japanese:false,learning:true}),{code:'input'});
  assert.equal(f.calls.length,before,'invalid opt-in must fail before entry IO');
  assert.deepEqual(await s.getEntry(f.entry.id),f.entry);
  await s.getEntry(f.entry.id,{japanese:true});
  assert.equal(f.calls.some(path=>path.endsWith('/japanese-learning.json')),false);
  const result=await s.getEntry(f.entry.id,{japanese:true,learning:true});
  assert.equal(result?.japaneseLearningStatus,capability?'available':'unsupported');
  assert.equal(f.calls.filter(path=>path.endsWith('/japanese-learning.json')).length,capability?1:0);
 }
});

test('flat repeated entry IDs retain both senses, share pending loads and preserve ownership/identity',async()=>{
 const f=await learningCatalogFixture(),s=await f.client.openSnapshot(),pair=f.entry.pairs[0];
 const before=await s.makeReference(f.entry.id,pair.form,pair.reading);
 const [a,b]=await Promise.all([s.getEntry(f.entry.id,{japanese:true,learning:true}),s.getEntry(f.entry.id,{japanese:true,learning:true})]);
 assert.deepEqual(a?.japaneseLearningNotes?.map(note=>note.sense),[1,2]);
 assert.equal(f.calls.filter(path=>path.endsWith('/japanese-learning.json')).length,1);
 a!.japaneseLearningNotes![0].exampleTranslations[0].zh='changed copy';
 a!.japaneseLearningNotes![1].pairs[0].reading='changed copy';
 assert.deepEqual(b?.japaneseLearningNotes,f.notes);
 assert.deepEqual((await s.getEntry(f.entry.id,{japanese:true,learning:true}))?.japaneseLearningNotes,f.notes);
 assert.deepEqual(await s.makeReference(f.entry.id,pair.form,pair.reading),before);
 assert.deepEqual(await s.getEntry(f.entry.id),f.entry);
 assert.equal((await s.getEntry(f.missing.id,{japanese:true,learning:true}))?.japaneseLearningStatus,'missing');
 assert.equal(await s.getEntry(999,{japanese:true,learning:true}),null);
});

test('learning HTTP or integrity failure preserves core and successful Japanese and permits retry',async()=>{
 for(const mode of ['http','checksum']){
  const f=await learningCatalogFixture(),path=f.version+'/japanese-learning.json',original=f.data.get(path),s=await f.client.openSnapshot();
  if(mode==='http')f.failed.add(path);else f.data.set(path,'[]');
  const failed=await s.getEntry(f.entry.id,{japanese:true,learning:true});
  assert.equal(failed?.japaneseStatus,'available');assert.deepEqual(failed?.japaneseDefinitions,f.definitions);
  assert.deepEqual(failed?.senses,f.entry.senses);assert.equal(failed?.japaneseLearningStatus,'error');assert.deepEqual(failed?.japaneseLearningNotes,[]);
  const japaneseCalls=f.calls.filter(path=>path.includes('/japanese/')).length;
  f.failed.delete(path);f.data.set(path,original);
  assert.equal((await s.getEntry(f.entry.id,{japanese:true,learning:true}))?.japaneseLearningStatus,'available');
  assert.equal(f.calls.filter(path=>path.includes('/japanese/')).length,japaneseCalls);
  assert.equal(f.calls.filter(path=>path.endsWith('/japanese-learning.json')).length,2);
 }
});

test('a failed parent layer never exposes orphan learning notes or requests the learning file',async()=>{
 const f=await learningCatalogFixture(),s=await f.client.openSnapshot();
 f.failed.add(f.version+'/japanese/entries/'+f.entry.id%256+'.json');
 const entry=await s.getEntry(f.entry.id,{japanese:true,learning:true});
 assert.equal(entry?.japaneseStatus,'error');assert.equal(entry?.japaneseLearningStatus,'error');
 assert.deepEqual(entry?.senses,f.entry.senses);
 assert.equal(f.calls.some(path=>path.endsWith('/japanese-learning.json')),false);
});

test('capability counts and a declared inventory entry are required without hiding Japanese',async()=>{
 assert.equal(hasJapaneseLearning({}),false);
 for(const changes of [{japaneseLearning:2},{japaneseLearningNoteCount:10001},{japaneseLearningEntryCount:3},{japaneseLearningEntryCount:0}]){
  const f=await learningCatalogFixture();Object.assign(f.metadata,changes);f.set('manifest.json',f.metadata);f.seal();
  const result=await (await f.client.openSnapshot()).getEntry(f.entry.id,{japanese:true,learning:true});
  assert.equal(result?.japaneseStatus,'available');assert.equal(result?.japaneseLearningStatus,'error');
  assert.equal(f.calls.some(path=>path.endsWith('/japanese-learning.json')),false);
 }
 const f=await learningCatalogFixture();f.data.delete(f.version+'/japanese-learning.json');f.seal();
 const result=await (await f.client.openSnapshot()).getEntry(f.entry.id,{japanese:true,learning:true});
 assert.equal(result?.japaneseStatus,'available');assert.equal(result?.japaneseLearningStatus,'error');
 assert.throws(()=>hasJapaneseLearning({japaneseLearningEntryCount:1}),{code:'schema'});
});

test('flat catalog checks exact schema, sorted unique id/sense pairs, counts and content hashes',async()=>{
 const f=await learningCatalogFixture();
 assert.deepEqual([...await validateJapaneseLearningCatalog(f.notes,f.metadata)].map(([id,notes])=>[id,notes.length]),[[f.entry.id,2]]);
 for(const rows of [[f.notes[1],f.notes[0]],[f.notes[0],f.notes[0]],f.notes.slice(0,1),[{...f.notes[0],unknown:'field'},f.notes[1]],[{...f.notes[0],explanationZh:'changed'},f.notes[1]]]){
  await assert.rejects(validateJapaneseLearningCatalog(rows,f.metadata));
 }
 for(const patch of [{collocations:[]},{usageZh:' '},{distinctionZh:''},{pairs:[]},{pairs:[...f.notes[0].pairs,...f.notes[0].pairs]},{exampleTranslations:[{ja:'only Japanese'}]},{method:'human'},{reviewStatus:'reviewed'}]){
  await assert.rejects(validateJapaneseLearningCatalog([rehashLearning({...f.notes[0],...patch}),f.notes[1]],f.metadata));
 }
});

test('learning supports a complete five-level batch above 5000 notes with a finite record budget',async()=>{
 const f=await learningCatalogFixture();
 const rows=Array.from({length:5001},(_,i)=>rehashLearning({...f.notes[0],id:100000+i,
  definitionKey:`jmdict_ja_supplement:${100000+i}:${f.notes[0].sense}`}));
 const metadata={...f.metadata,entries:5001,japaneseEntryCount:5001,japaneseDefinitionCount:5001,japaneseSupplementCount:5001,
  japaneseLearningEntryCount:5001,japaneseLearningNoteCount:5001};
 assert.equal((await validateJapaneseLearningCatalog(rows,metadata)).size,5001);
 assert.throws(()=>hasJapaneseLearning({...metadata,entries:10001,japaneseEntryCount:10001,
  japaneseSupplementCount:10001,japaneseLearningEntryCount:10001,japaneseLearningNoteCount:10001}),{code:'schema'});
 await assert.rejects(validateJapaneseLearningCatalog([...rows,rows[0]],metadata));
});

test('content hashes cannot override exact parent, target, pair or complete example-column binding',async()=>{
 const f=await learningFixtureEntry();
 assert.deepEqual(await validateJapaneseLearning(f.notes,f.enriched),f.notes);
 for(const patch of [
  {id:42},{sense:3},{definitionKey:'wordnet:a:b'},{definitionHash:'0'.repeat(64)},{targetHash:'0'.repeat(64)},
  {pairs:[f.entry.pairs[0]]},
  {pairs:[{...f.notes[0].pairs[0],reading:'different'}]},
  {exampleTranslations:f.notes[0].exampleTranslations.slice(0,2)},
  {exampleTranslations:f.notes[0].exampleTranslations.toReversed()},
  {exampleTranslations:f.notes[0].exampleTranslations.map((e,i)=>i?e:{...e,ja:e.ja+' '})},
 ])await assert.rejects(validateJapaneseLearning([rehashLearning({...f.notes[0],...patch})],f.enriched));
 for(const patch of [{source:'wordnet'},{status:'candidate'},{method:'human'},{reviewStatus:'reviewed'}]){
  const changed=structuredClone(f.enriched);Object.assign(changed.japaneseDefinitions[0],patch);
  await assert.rejects(validateJapaneseLearning([f.notes[0]],changed));
 }
 const changed=structuredClone(f.enriched);changed.senses[0].notes.push('changed target context');
 await assert.rejects(validateJapaneseLearning([f.notes[0]],changed),{code:'snapshot'});
 assert.deepEqual(await validateJapaneseLearning([f.notes[1]],f.enriched),[f.notes[1]],'empty parent example columns are valid');
});

test('a resealed corrupt learning contract remains isolated from the verified Japanese layer',async()=>{
 const f=await learningCatalogFixture();
 f.set(f.version+'/japanese-learning.json',[rehashLearning({...f.notes[0],exampleTranslations:[]}),f.notes[1]]);f.seal();
 const result=await (await f.client.openSnapshot()).getEntry(f.entry.id,{japanese:true,learning:true});
 assert.equal(result?.japaneseLearningStatus,'error');assert.equal(result?.japaneseStatus,'available');
 assert.deepEqual(result?.japaneseDefinitions,f.definitions);assert.deepEqual(result?.senses,f.entry.senses);
});
