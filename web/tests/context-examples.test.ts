import test from 'node:test';
import assert from 'node:assert/strict';
import {detail} from '../src/catalog.ts';
import type {Entry,Manifest} from '../src/catalog.ts';
import {displayExamples} from '../src/context-examples.ts';
import {contextualMatches} from '../src/context-search.ts';
import {signature} from '../src/entry-signature.ts';
import {learningFixtureEntry,learningCatalogFixture} from './fixtures/japanese-learning.mjs';

test('the verified examples projection retains core examples, target IDs and signatures',async()=>{
 const f=await learningCatalogFixture({version:'ad'.repeat(10)}),previous=globalThis.fetch;
 globalThis.fetch=f.fetchImpl;
 try{
  const data=await detail(f.metadata as Manifest,f.entry.id,undefined,'examples');
  const pair=data.pairs![1],s=data.senses[0],groups=displayExamples(data,s,pair);
  assert.equal(groups.length,1);
  assert.equal(groups[0].reviewed,false);
  assert.equal(groups[0].noteHash,f.notes[0].contentHash);
  assert.deepEqual(groups[0].examples,f.notes[0].exampleTranslations);
  assert.equal(groups[0].source.id,'jmdict_ja_supplement');
  assert.deepEqual(data.examples,f.entry.examples);
  assert.equal(await signature(data),await signature(f.entry as Entry));
  assert.ok(!f.calls.some(x=>/pitch|chinese|search/.test(x)));
  assert.deepEqual(displayExamples(data,s,data.pairs![0]),[]);
 }finally{globalThis.fetch=previous}
});

test('a broader parent definition never expands the spelling or reading scope of a note',async()=>{
 const data=(await learningFixtureEntry()).enriched as Entry;
 const pair=data.pairs![1],sense=data.senses[0];
 for(const patch of [{id:7},{sense:2},{definitionKey:'another'},{targetHash:'b'.repeat(64)},
                     {definitionHash:'e'.repeat(64)},{pairs:[data.pairs![0]]}]){
  const e={...data,japaneseLearningNotes:[{...data.japaneseLearningNotes![0],...patch}]};
  assert.deepEqual(displayExamples(e,sense,pair),[]);
 }
 for(const patch of [{status:'candidate'},{sourceEntry:'2'},{sourceSense:'2'},{pairs:[data.pairs![0]]},
                     {status:'reviewed',method:'human',reviewStatus:'reviewed'}]){
  const e={...data,japaneseDefinitions:[{...data.japaneseDefinitions![0],...patch}]} as Entry;
  assert.deepEqual(displayExamples(e,sense,pair),[]);
 }
 assert.deepEqual(displayExamples({...data,japaneseStatus:'error'},sense,pair),[]);
 assert.deepEqual(displayExamples({...data,japaneseLearningStatus:'error'},sense,pair),[]);
 assert.deepEqual(displayExamples({...data,japaneseSources:[]},sense,pair),[]);
});

test('an exact match in an authored example cannot become a clue or a confident ranking',async()=>{
 const data=(await learningFixtureEntry()).enriched as Entry;
 const hit={id:data.id,...data.pairs![1]};
 const before=structuredClone(data);
 const first=data.japaneseDefinitions![0];
 first.examples=['線を仮項目甲。'];
 data.japaneseLearningNotes![0].exampleTranslations=[{ja:first.examples[0],zh:'合成样例'}];
 const compare=(source:Entry)=>{
  const result=contextualMatches('線を',[hit],new Map([[source.id,source]]));
  assert.equal(result.likely,undefined);
  return result.matches.flatMap(m=>m.senses.map(f=>[f.sense.id,f.reason,f.example?.source_id]));
 };
 assert.deepEqual(compare(data),compare(before));
 assert.deepEqual(compare(data),[[1,undefined,'independent']]);
});

test('corrupt optional data is rejected independently of the core search result',async()=>{
 const f=await learningCatalogFixture({version:'ae'.repeat(10)}),previous=globalThis.fetch;
 globalThis.fetch=f.fetchImpl;
 try{
  const meta=f.metadata as Manifest;
  const core=await detail(meta,f.entry.id,undefined,'practice');
  f.set(f.version+'/japanese-learning.json',f.notes.map(n=>({...n,targetHash:'0'.repeat(64)})));
  await assert.rejects(detail(meta,f.entry.id,undefined,'examples'));
  assert.deepEqual(await detail(meta,f.entry.id,undefined,'practice'),core);
  f.set(f.version+'/japanese-learning.json',f.notes);
  assert.equal((await detail(meta,f.entry.id,undefined,'examples')).japaneseLearningStatus,'available');
 }finally{globalThis.fetch=previous}
});
